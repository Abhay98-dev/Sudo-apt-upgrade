"""Apply policy under the organization master lock. No model or network calls."""

import csv
import json
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import Field

from app.catalog import ROOT, install, read, rules
from app.core.auth import DB, User
from app.core.config import settings
from app.modules import cases
from app.modules.common import audit, check, check_member, emit, read_master, sensitive
from app.modules.policy import for_case, resolve
from app.modules.priority import LEVELS, floor
from app.modules.schemas import Input

router = APIRouter(prefix="/api/v1")


def detach(s, g):
    """Retire shared work only when this is its last active member."""
    key = {"o": g["org"], "i": g["id"], "k": g["incident"]}
    if g["incident"]:
        if s.one(
            """select 1 from grievances where org=:o and incident=:k and id<>:i
                   and status in ('ASSIGNED','IN_PROGRESS')""",
            **key,
        ):
            return
        s.run("update incidents set status='RESOLVED' where org=:o and id=:k", **key)
    s.run(
        "update assignments set ended=now() where org=:o and (gid=:i or incident=:k) and ended is null",
        **key,
    )


def bind(s, g, m, answers, *, refreshing=False):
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
        and s.one(
            "select 1 from officer_profiles where org=:o and uid=:u and department=:d",
            o=o,
            u=g["officer"],
            d=policy["department"],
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
            detach(s, g)
    # A running escalation has its own timer. Its recorded base SLA still changes.
    updated = s.one(
        """update grievances set category=:c,priority=:p,policy_version=:v,
       due=case when level>0 and due is not null then due else :due end,
       scanned=null, effective_department=:dept, policy_pending=:pending,
       policy_answers=cast(:answers as jsonb),intake=cast(:intake as jsonb),
       restricted=:r,identity_hidden=identity_hidden or :hidden,
       officer=case when :keep then officer end,incident=case when :keep then incident end,
       estimate=null where org=:o and id=:i returning *""",
        **key,
        c=code,
        p=priority,
        v=m["version"],
        due=policy["due"],
        dept=policy["department"],
        pending=bool(missing),
        answers=json.dumps(answers),
        intake=json.dumps(intake),
        r=restricted,
        hidden=policy["protected"] or confidential,
        keep=keep,
    )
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
        updated = cases.transition(
            s,
            updated,
            "AWAITING_CLARIFICATION",
            "WAITING_FOR_INPUT",
            None,
            f"Policy V{policy['generation']} · "
            + " · ".join(q["prompt"] for q in policy["missing"]),
        )
        if restricted or policy["require_review"] or priority in ("HIGH", "URGENT", "CRITICAL"):
            emit(s, o, i, "notify", role="reviewer", message="REVIEW")
    elif refreshing:
        if keep:
            return cases.transition(s, updated, g["status"], "SUCCEEDED", None, "Policy updated")
        return review(s, updated, "Policy updated. Confirm the current route.")
    return updated


def review(s, g, reason):
    updated = cases.transition(s, g, "UNDER_REVIEW", "WAITING_FOR_REVIEW", None, reason)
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
    for g in s.rows(
        """select * from grievances where org=:o and status not in ('CLOSED','RESOLVED')
                  order by id for update""",
        o=o,
    ):
        code = g["category"] or (g["intake"] or {}).get("category")
        if code in master:
            bind(s, g, master[code], g["policy_answers"], refreshing=True)
        elif code:
            # Retired local-demo codes predate V1 and cannot be guessed from a new master.
            detach(s, g)
            s.run(
                "update human_reviews set decision='superseded',version=version+1 where org=:o and gid=:i and decision is null",
                o=o,
                i=g["id"],
            )
            s.run(
                "update grievances set officer=null,incident=null,estimate=null where org=:o and id=:i",
                o=o,
                i=g["id"],
            )
            review(s, g, "Previous service retired. Select a current service.")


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
    user.require("admin")
    return s.rows(
        "select generation,revision,active,created from catalogs where org=:o order by created",
        o=user.org,
    )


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
