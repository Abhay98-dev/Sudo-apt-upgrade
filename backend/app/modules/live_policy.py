"""Apply policy under the organization master lock. No model or network calls."""

import csv
import json
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import Field

from app.catalog import ROOT, install, read, rules
from app.core.auth import DB, User
from app.core.config import settings
from app.core.database import Batch
from app.modules import cases, policy_versions
from app.modules.common import audit, check, check_member, emit, history, read_master, sensitive
from app.modules.policy import for_case, resolve
from app.modules.priority import LEVELS, floor
from app.modules.schemas import Input

router = APIRouter(prefix="/api/v1")


class Roll:
    """What a policy change needs to know about the locked cases, read once."""

    def __init__(self, s, o, cases):
        self.departments = {
            r["uid"]: r["department"]
            for r in s.rows("select uid,department from officer_profiles where org=:o", o=o)
        }
        self.crews = {}
        for g in cases:
            if g["incident"] and g["status"] in ("ASSIGNED", "IN_PROGRESS"):
                self.crews.setdefault(g["incident"], set()).add(g["id"])

    def leave(self, g):
        """Take a case off its shared incident. True when others still work on it."""
        crew = self.crews.get(g["incident"], set())
        crew.discard(g["id"])
        return bool(crew)


def detach(s, g, roll=None):
    """Retire shared work only when this is its last active member."""
    key = {"o": g["org"], "i": g["id"], "k": g["incident"]}
    if g["incident"]:
        if (
            roll.leave(g)
            if roll
            else s.one(
                """select 1 from grievances where org=:o and incident=:k and id<>:i
                   and status in ('ASSIGNED','IN_PROGRESS')""",
                **key,
            )
        ):
            return
        s.run("update incidents set status='RESOLVED' where org=:o and id=:k", **key)
    s.run(
        "update assignments set ended=now() where org=:o and (gid=:i or incident=:k) and ended is null",
        **key,
    )


def move(s, g, status, processing, note):
    """Like cases.transition for a row the caller has locked, without reading it back."""
    s.run(
        """update grievances set status=:st,processing_status=:p,version=version+1
        where org=:o and id=:i""",
        st=status,
        p=processing,
        o=g["org"],
        i=g["id"],
    )
    updated = {**g, "status": status, "processing_status": processing, "version": g["version"] + 1}
    history(s, updated, None, note)
    return updated


def bind(s, g, m, answers, *, roll=None):
    """Apply the current policy to a case whose row is locked. `roll` marks a policy change;
    `s` may then be a Batch."""
    refreshing = roll is not None
    o, i = g["org"], g["id"]
    code = m["category_id"]
    intake = dict(g["intake"] or {})
    intake.update(category=code, revision=m["revision"])
    policy = resolve(m, intake.get("taluka"), g["created"], answers)
    confidential = any(sensitive(v) for v in answers.values() if isinstance(v, str))
    restricted = g["restricted"] or policy["protected"] or confidential
    missing = [q["field_id"] for q in policy["missing"]]
    minimum = floor(m, intake, settings.crowd_threshold)
    priority = max(minimum, g["priority"] or minimum, key=LEVELS.index)
    key = {"o": o, "i": i}
    keep = bool(
        g["officer"]
        and g["status"] in ("ASSIGNED", "IN_PROGRESS")
        and not missing
        and not restricted
        and not policy["require_review"]
        and (
            roll.departments.get(g["officer"]) == policy["department"]
            if refreshing
            else s.one(
                "select 1 from officer_profiles where org=:o and uid=:u and department=:d",
                o=o,
                u=g["officer"],
                d=policy["department"],
            )
        )
    )
    if g["officer"] and g["status"] == "AWAITING_CLARIFICATION" and not refreshing:
        # Retain the follow-up slot across partial answers only while access is safe.
        keep = bool(missing and not (restricted and not g["restricted"]))
        if not keep:
            detach(s, g)
    if refreshing:
        s.run(
            """insert into policy_changes(org,gid,revision,prior_due,due,prior_officer,department,missing)
        values(:o,:i,:v,:old,:due,:off,:dept,cast(:missing as jsonb))""",
            **key,
            v=m["revision"],
            old=g["due"],
            due=policy["due"],
            off=g["officer"],
            dept=policy["department"],
            missing=json.dumps(missing),
        )
        s.run(
            "update human_reviews set decision='superseded',version=version+1 where org=:o and gid=:i and decision is null",
            **key,
        )
        if not keep:
            detach(s, g, roll)
    fields = {
        "category": code,
        "priority": priority,
        "policy_version": m["version"],
        # A running escalation has its own timer. Its recorded base SLA still changes.
        "due": g["due"] if g["level"] > 0 and g["due"] is not None else policy["due"],
        "scanned": None,
        "effective_department": policy["department"],
        "policy_pending": bool(missing),
        "policy_answers": answers,
        "intake": intake,
        "restricted": restricted,
        "identity_hidden": g["identity_hidden"] or policy["protected"] or confidential,
        "officer": g["officer"] if keep else None,
        "incident": g["incident"] if keep else None,
        "estimate": None,
    }
    s.run(
        """update grievances set category=:category,priority=:priority,
       policy_version=:policy_version,due=:due,scanned=:scanned,
       effective_department=:effective_department,policy_pending=:policy_pending,
       policy_answers=cast(:policy_answers as jsonb),intake=cast(:intake as jsonb),
       restricted=:restricted,identity_hidden=:identity_hidden,officer=:officer,
       incident=:incident,estimate=:estimate where org=:o and id=:i""",
        **key,
        **{**fields, "policy_answers": json.dumps(answers), "intake": json.dumps(intake)},
    )
    updated = {**g, **fields}
    if refreshing:
        audit(
            s,
            o,
            i,
            "policy.updated",
            revision=m["revision"],
            department=policy["department_id"],
            missing=missing,
        )
    if missing:
        updated = move(
            s,
            updated,
            "AWAITING_CLARIFICATION",
            "WAITING_FOR_INPUT",
            f"Policy V{policy['generation']} · "
            + " · ".join(q["prompt"] for q in policy["missing"]),
        )
        if restricted or policy["require_review"] or priority in ("HIGH", "URGENT", "CRITICAL"):
            emit(s, o, i, "notify", role="reviewer", message="REVIEW")
    elif refreshing:
        if keep:
            return move(s, updated, g["status"], "SUCCEEDED", "Policy updated")
        return review(s, updated, "Policy updated. Confirm the current route.")
    return updated


def review(s, g, reason):
    updated = move(s, g, "UNDER_REVIEW", "WAITING_FOR_REVIEW", reason)
    s.run(
        """insert into human_reviews(org,gid,case_version,proposal,reason,evidence)
       values(:o,:i,:v,'null'::jsonb,:r,jsonb_build_object('policy_review',true))""",
        o=g["org"],
        i=g["id"],
        v=updated["version"],
        r=reason,
    )
    emit(s, g["org"], g["id"], "notify", role="reviewer", message="REVIEW")
    return updated


def refresh(s, o, master):
    """Apply a new policy to every open case. The writes are sent together at the end, so
    the time does not grow by several network round trips for each case."""
    open_cases = s.rows(
        """select * from grievances where org=:o and status not in ('CLOSED','RESOLVED')
                  order by id for update""",
        o=o,
    )
    roll = Roll(s, o, open_cases)
    writes = Batch(s)
    for g in open_cases:
        code = g["category"] or (g["intake"] or {}).get("category")
        if code in master:
            bind(writes, g, master[code], g["policy_answers"], roll=roll)
        elif code:
            # Retired local-demo codes predate V1 and cannot be guessed from a new master.
            detach(writes, g, roll)
            writes.run(
                "update human_reviews set decision='superseded',version=version+1 where org=:o and gid=:i and decision is null",
                o=o,
                i=g["id"],
            )
            writes.run(
                "update grievances set officer=null,incident=null,estimate=null where org=:o and id=:i",
                o=o,
                i=g["id"],
            )
            review(writes, g, "Previous service retired. Select a current service.")
    writes.flush()


def public_policy(p):
    return {k: v for k, v in p.items() if k != "channel"}


@router.get("/policies/{code}")
def preview(s: DB, user: User, code: str, taluka: str = ""):
    m = rules(s, user.org).get(code)
    check(m, "Unknown service", 404)
    return public_policy(resolve(m, taluka, None, {}))


class Answers(Input):
    version: int
    answers: dict = Field(max_length=32)


@router.post("/grievances/{gid}/policy-answers")
def answer(s: DB, user: User, gid: UUID, body: Answers):
    user.require("citizen")
    check_member(s, user)
    read_master(s, user.org)
    g = cases.get(s, user, gid, True)
    check(g["version"] == body.version and g["policy_pending"], "Refresh this case")
    m = rules(s, user.org)[g["category"]]
    allowed = {q["field_id"] for q in for_case(m, g)["missing"]}
    check(body.answers and body.answers.keys() <= allowed, "Only answer outstanding questions", 422)
    merged = {**g["policy_answers"], **body.answers}
    p = resolve(m, g["intake"].get("taluka"), g["created"], merged)
    check(not any(q["field_id"] in body.answers for q in p["missing"]), "Check your answers", 422)
    updated = bind(s, g, m, merged)
    if not updated["policy_pending"]:
        if (
            updated["restricted"]
            or p["require_review"]
            or updated["level"]
            or not settings.ai_enabled
        ):
            review(s, updated, "Policy details supplied. Review required.")
        else:
            updated = cases.transition(s, updated, "TRIAGE", "QUEUED", user.uid)
            emit(s, user.org, gid, "analyze", version=updated["version"])
    audit(s, user.org, gid, "policy.answered", user.uid, fields=list(body.answers))
    s.commit()
    return {"saved": True}


class Activation(Input):
    version: str = Field(pattern="^V[234]$")


@router.post("/admin/policy-updates")
def activate(s: DB, user: User, body: Activation):
    user.require("admin")
    check_member(s, user)
    check(
        s.one(
            "select has_table_privilege('catalogs', 'INSERT') and has_table_privilege('catalogs', 'UPDATE') ok"
        )["ok"],
        "Policy activation requires the catalog operator CLI on this installation",
        403,
    )
    try:
        snapshot = read(ROOT.parent / "policy" / body.version)
        changed = install(s, user.org, snapshot)
    except OSError:
        raise HTTPException(503, "Policy files unavailable. Check the datasets mount.") from None
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, str(exc)) from None
    if changed:
        audit(s, user.org, None, "policy.activated", user.uid, revision=snapshot[0])
    s.commit()
    return {"changed": changed, "revision": snapshot[0]}


@router.get("/admin/policy-updates")
def versions(s: DB, user: User):
    """List V1 to V4 with their status, validation result and changes."""
    user.require("admin")
    installed = s.rows(
        "select generation,revision,active,created from catalogs where org=:o order by created",
        o=user.org,
    )
    return policy_versions.describe(installed)


@router.get("/admin/policy-updates/rejected")
def rejected_versions(user: User):
    """Show how the supplied invalid files are refused. This never changes a policy."""
    user.require("admin")
    try:
        return policy_versions.rejected()
    except OSError:
        raise HTTPException(503, "Policy files unavailable. Check the datasets mount.") from None


def needs_photo(s, g):
    return g["status"] not in ("RESOLVED", "CLOSED") and not s.one(
        """select 1 from attachments where org=:o and gid=:i and owner_id=:uid
        and verified and mime like 'image/%'""",
        o=g["org"],
        i=g["id"],
        uid=g["citizen"],
    )


class BeforePhoto(Input):
    version: int
    attachment: UUID


@router.post("/grievances/{gid}/before-photo")
def before_photo(s: DB, user: User, gid: UUID, body: BeforePhoto):
    """Collect missing evidence without invalidating in-flight triage or review."""
    user.require("citizen")
    check_member(s, user)
    read_master(s, user.org)
    g = cases.get(s, user, gid, True)
    m = rules(s, user.org).get(g["category"])
    check(
        g["version"] == body.version
        and m
        and m["version"] == g["policy_version"]
        and m.get("evidence_mode") == "before_after"
        and needs_photo(s, g),
        "Refresh this case",
    )
    check(
        s.one(
            """update attachments set gid=:i where org=:o and owner_id=:uid and id=:a
        and verified and gid is null and mime like 'image/%' returning id""",
            o=user.org,
            i=gid,
            uid=user.uid,
            a=body.attachment,
        ),
        "Verified photo required",
        422,
    )
    audit(s, user.org, gid, "policy.before_photo", user.uid)
    s.commit()
    return {"saved": True}
