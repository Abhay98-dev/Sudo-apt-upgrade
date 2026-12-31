"""Consent ledger and "My data & privacy" (Digital Personal Data Protection Act, 2023).

Every purpose in the ledger maps to a real switch: email updates, AI help on a draft, voice
transcription, and WhatsApp updates. The ledger is append-only, so a withdrawal is a new row.
"""

from typing import Literal
from uuid import UUID

import structlog
from fastapi import APIRouter, Query
from pydantic import Field, model_validator

from app.core.auth import DB, User
from app.core.config import settings
from app.modules.common import audit, check, lock
from app.modules.schemas import Input

router = APIRouter(prefix="/api/v1")
log = structlog.get_logger()

LANGUAGES = ("en", "hi", "mr")

# One statement, so a repeated call with the same answer adds no row. `was` is the state to
# assume when the ledger has no row yet for this purpose and reference.
RECORD = """insert into consent_events(org,uid,purpose,granted,language,source,reference)
select cast(:o as uuid),cast(:u as uuid),cast(:p as text),cast(:g as boolean),cast(:l as text),
cast(:src as text),cast(:r as uuid)
where coalesce((select granted from consent_events
    where org=cast(:o as uuid) and uid=cast(:u as uuid) and purpose=cast(:p as text)
    and reference is not distinct from cast(:r as uuid)
    order by id desc limit 1), cast(:was as boolean)) is distinct from cast(:g as boolean)"""


def record(s, org, uid, purpose, granted, language="en", source="web", reference=None, was=False):
    """Appends one consent decision, unless it repeats the latest one."""
    s.run(
        RECORD,
        o=str(org),
        u=str(uid),
        p=purpose,
        g=bool(granted),
        l=language if language in LANGUAGES else "en",
        src=source,
        r=str(reference) if reference else None,
        was=bool(was),
    )


def note(s, org, uid, purpose, granted, language="en", reference=None):
    """Ledger write on a filing path.

    A ledger fault must never stop a citizen from filing. The consent itself is still stored
    with the upload or sent with the draft, so the fault is logged and the request goes on.
    """
    try:
        with s.begin_nested():
            record(s, org, uid, purpose, granted, language, reference=reference)
    except Exception as error:  # noqa: BLE001
        log.warning("consent_ledger_failed", purpose=purpose, error=type(error).__name__)


def erase(s, org, uid) -> dict:
    """What an approved erasure removes. Registered grievances stay: they are official records."""
    args = {"o": org, "u": uid}
    # The draft is emptied and cut from the account, so a browser that still holds it gets a
    # clean refusal and nothing of it can be read or filed again.
    drafts = s.rows(
        """update drafts set body=jsonb_build_object('text','[deleted on request]'),
        analysis=cast('{}' as jsonb), embedding=null, embedding_model=null, owner_id=null
        where org=:o and owner_id=:u and gid is null returning id""",
        **args,
    )
    transcripts = s.rows(
        """update attachments set transcript=null
        where org=:o and owner_id=:u and gid is null and transcript is not null returning id""",
        **args,
    )
    # Capture time and GPS of photos that never became part of a grievance.
    s.run(
        """update attachments set photo=null
        where org=:o and owner_id=:u and gid is null and photo is not null""",
        **args,
    )
    email = s.one(
        "update users set email_opt_in=false where id=:u and email_opt_in returning id", u=uid
    )
    if email:
        record(s, org, uid, "email_updates", False, was=True)
    return {"drafts": len(drafts), "transcripts": len(transcripts), "email": bool(email)}


@router.get("/privacy")
def overview(s: DB, user: User):
    args = {"o": user.org, "u": user.uid}
    email = s.one("select email_opt_in from users where id=:u", u=user.uid)
    changed = s.one(
        """select created from consent_events
        where org=:o and uid=:u and purpose='email_updates' order by id desc limit 1""",
        **args,
    )
    held = s.one(
        """select (select count(*) from grievances where org=:o and citizen=:u) grievances,
        (select count(*) from drafts where org=:o and owner_id=:u and gid is null) drafts,
        (select count(*) from attachments where org=:o and owner_id=:u) attachments,
        (select count(*) from notifications where org=:o and uid=:u) notifications""",
        **args,
    )
    history = s.rows(
        """select purpose,granted,language,source,reference,created from consent_events
        where org=:o and uid=:u order by id desc limit 50""",
        **args,
    )
    requests = s.rows(
        """select id,kind,status,note,reply,created,resolved from privacy_requests
        where org=:o and uid=:u order by created desc limit 20""",
        **args,
    )
    return {
        "officer": {
            "name": settings.grievance_officer_name,
            "contact": settings.grievance_officer_contact,
        },
        "email": {
            "granted": bool(email and email["email_opt_in"]),
            "available": bool(settings.smtp_host),
            "changed": changed["created"] if changed else None,
        },
        "history": [dict(r) for r in history],
        "requests": [dict(r) for r in requests],
        "held": dict(held),
    }


@router.get("/privacy/export")
def export(s: DB, user: User):
    """Everything this account gave us, as one document. Never another person's data."""
    args = {"o": user.org, "u": user.uid}

    def rows(query):
        return [dict(r) for r in s.rows(query, **args)]

    account = s.one(
        """select u.id,u.email,u.email_opt_in,m.role from users u
        join organization_memberships m on m.uid=u.id where m.org=:o and u.id=:u""",
        **args,
    )
    return {
        "generated": s.one("select now() at_time")["at_time"],
        "account": dict(account) if account else None,
        "grievances": rows(
            """select g.id,g.tracking_id,g.status,g.created,g.language,g.original_text,
            g.category,g.priority,g.due,g.resolved,l.address,l.source location_source,
            st_y(cast(l.point as geometry)) latitude,st_x(cast(l.point as geometry)) longitude
            from grievances g left join grievance_locations l on l.org=g.org and l.gid=g.id
            where g.org=:o and g.citizen=:u order by g.created desc limit 500"""
        ),
        "status_history": rows(
            """select h.gid,h.status,h.note,h.created from status_history h
            join grievances g on g.org=h.org and g.id=h.gid
            where g.org=:o and g.citizen=:u order by h.id limit 5000"""
        ),
        "feedback": rows(
            """select f.gid,f.score,f.note from feedback f
            join grievances g on g.org=f.org and g.id=f.gid
            where g.org=:o and g.citizen=:u limit 500"""
        ),
        "drafts": rows(
            """select id,created,body from drafts
            where org=:o and owner_id=:u and gid is null order by created desc limit 100"""
        ),
        "attachments": rows(
            """select id,gid,mime,size,created,transcript,consent,photo from attachments
            where org=:o and owner_id=:u order by created desc limit 500"""
        ),
        "notifications": rows(
            """select gid,message,created,seen from notifications
            where org=:o and uid=:u order by created desc limit 500"""
        ),
        "consent": rows(
            """select purpose,granted,language,source,reference,created from consent_events
            where org=:o and uid=:u order by id limit 2000"""
        ),
        "requests": rows(
            """select id,kind,status,note,reply,created,resolved from privacy_requests
            where org=:o and uid=:u order by created limit 500"""
        ),
    }


class Ask(Input):
    kind: Literal["erasure", "correction"]
    note: str = Field("", max_length=500)

    @model_validator(mode="after")
    def reason(self):
        if self.kind == "correction" and len(self.note) < 5:
            raise ValueError("Say what should be corrected")
        return self


@router.post("/privacy/requests", status_code=201)
def ask(s: DB, user: User, body: Ask):
    user.require("citizen")
    lock(s, f"privacy:{user.org}:{user.uid}")
    seen = s.one(
        """select count(*) filter (where status='OPEN' and kind=cast(:k as text)) opened,
        count(*) filter (where created>now()-interval '1 day') recent
        from privacy_requests where org=:o and uid=:u""",
        o=user.org,
        u=user.uid,
        k=body.kind,
    )
    check(not seen["opened"], "A request of this kind is already open")
    check(seen["recent"] < 5, "Daily request limit", 429)
    row = s.one(
        """insert into privacy_requests(org,uid,kind,note)
        values(:o,:u,cast(:k as text),cast(:n as text)) returning id,status""",
        o=user.org,
        u=user.uid,
        k=body.kind,
        n=body.note,
    )
    audit(s, user.org, None, "privacy.request", user.uid, request=str(row["id"]), kind=body.kind)
    s.commit()
    return {"id": row["id"], "status": row["status"]}


@router.get("/admin/privacy/requests")
def queue(
    s: DB,
    user: User,
    status: Literal["OPEN", "DONE", "REFUSED"] = "OPEN",
    offset: int = Query(0, ge=0, le=100000),
):
    user.require("admin")
    found = s.rows(
        """select id,uid,kind,status,note,reply,created,resolved from privacy_requests
        where org=:o and status=cast(:st as text) order by created limit 50 offset :off""",
        o=user.org,
        st=status,
        off=offset,
    )
    return [dict(r) for r in found]


class Verdict(Input):
    decision: Literal["done", "refused"]
    reply: str = Field(min_length=3, max_length=500)


@router.post("/admin/privacy/requests/{i}")
def decide(s: DB, user: User, i: UUID, body: Verdict):
    user.require("admin")
    row = s.one(
        "select uid,kind,status from privacy_requests where org=:o and id=:i for update",
        o=user.org,
        i=i,
    )
    check(row, "Request not found", 404)
    check(row["status"] == "OPEN", "Request already decided")
    approved = body.decision == "done"
    removed = erase(s, user.org, row["uid"]) if approved and row["kind"] == "erasure" else {}
    status = "DONE" if approved else "REFUSED"
    s.run(
        """update privacy_requests set status=cast(:st as text),reply=cast(:r as text),
        resolved=now(),decided_by=:a where org=:o and id=:i""",
        st=status,
        r=body.reply,
        a=user.uid,
        o=user.org,
        i=i,
    )
    audit(
        s,
        user.org,
        None,
        "privacy.decision",
        user.uid,
        request=str(i),
        kind=row["kind"],
        decision=body.decision,
        **removed,
    )
    s.commit()
    return {"status": status, "removed": removed}
