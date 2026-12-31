"""An officer submits proof, a reviewer responds and the officer completes the repair."""

import json
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import Field

from app.core.auth import DB, User
from app.modules.common import audit, check, check_member, emit, read_master
from app.modules.evidence_verify import (
    ImageEvidence,
    VerificationReport,
    verify_resolution_evidence,
)
from app.modules.schemas import Input

router = APIRouter(prefix="/api/v1")


def compare(s, g, after, before, mode, attachment):
    if not after:
        return VerificationReport(
            uncertain=["Image details are unavailable. Request corroborating evidence."],
            summary="Manual comparison required.",
        )
    key = {"o": g["org"], "i": g["id"]}
    point = s.one(
        "select st_y(point::geometry) lat,st_x(point::geometry) lon from grievance_locations where org=:o and gid=:i",
        **key,
    )
    # Exact matches cover the archive. Bound the more expensive perceptual comparison.
    # Never reveal another case's ID, location or capture time in this case.
    # Include other citizen photos and earlier submissions on this case too.
    key.update(a=attachment, b=before["id"] if before else attachment)
    eligible = """ from attachments a join grievances g on (g.org,g.id)=(a.org,a.gid)
        where a.org=:o and a.gid is not null and a.id not in (:a,:b)
        and a.verified and a.photo is not null
        and (a.gid=:i or (not g.restricted and not g.identity_hidden))"""
    exact = s.one(
        "select 1" + eligible + " and a.photo->>'sha256'=:sha limit 1", **key, sha=after["sha256"]
    )
    archive = (
        []
        if exact
        else s.rows(
            """select jsonb_build_object('dhash',a.photo->'dhash','crop_hashes',a.photo->'crop_hashes') as photo"""
            + eligible
            + " order by a.created desc limit 500",
            **key,
        )
    )
    report = verify_resolution_evidence(
        after=ImageEvidence(**after),
        before=ImageEvidence(**before["photo"]) if before and before["photo"] else None,
        complaint_created=g["created"],
        checked_at=datetime.now(UTC),
        incident_pin=(point["lat"], point["lon"]) if point else None,
        archive=[after] if exact else [r["photo"] for r in archive],
        evidence_mode=mode,
    )
    report.details["archive_scope"] = (
        "Exact matches across accessible case photos. Visual similarity covers up to 500 recent photos."
    )
    return report


def inspect(s, g, actor, body, paired):
    """Called under the case and shared work locks. False leaves the repair in progress."""
    key = {"o": g["org"], "i": g["id"], "a": body.evidence, "u": actor.uid, "v": g["version"]}
    if g["incident"]:
        check(
            not s.one(
                """select 1 from grievances g join evidence_checks e
            on (e.org,e.gid,e.version)=(g.org,g.id,g.version)
            where g.org=:o and g.incident=:k and g.id<>:i and g.status='IN_PROGRESS'""",
                **key,
                k=g["incident"],
            ),
            "Complete the linked report that submitted the repair photo first",
        )
    old = s.one(
        """select e.decision,e.note,e.attachment=:a and f.owner_id=:u as same
        from evidence_checks e join attachments f on f.org=e.org and f.id=e.attachment
        where e.org=:o and e.gid=:i and e.version=:v order by e.created desc limit 1""",
        **key,
    )
    if old and old["decision"] != "rejected":
        check(
            old["decision"] == "approved" and old["same"] and old["note"] == body.note,
            "Wait for review or use the approved photo and repair note",
        )
        return True
    if not body.evidence:
        check(not paired and not old, "Resolution photo required", 422)
        return True
    check(not g["identity_hidden"], "Private case photos cannot be reviewed here", 403)
    before = s.one(
        """select id,photo from attachments where org=:o and gid=:i and owner_id=:citizen
        and verified and mime like 'image/%' order by created,id limit 1""",
        **key,
        citizen=g["citizen"],
    )
    check(not paired or before, "Before and after photos required", 422)
    after = s.one(
        """update attachments set gid=:i where org=:o and id=:a and owner_id=:u
        and verified and gid is null and mime like 'image/%' returning photo""",
        **key,
    )
    check(after, "Invalid resolution photo", 422)
    report = compare(
        s, g, after["photo"], before, "before_after" if paired else "officer_note", body.evidence
    )
    s.run(
        """insert into evidence_checks(org,gid,attachment,version,before_id,note,report)
        values(:o,:i,:a,:v,:b,:n,cast(:report as jsonb))""",
        **key,
        b=before["id"] if before else None,
        n=body.note,
        report=json.dumps(report.to_staff_dict()),
    )
    emit(s, g["org"], g["id"], "notify", role="reviewer", message="REVIEW")
    audit(
        s,
        g["org"],
        g["id"],
        "evidence.review_requested",
        actor.uid,
        suspicious=len(report.suspicious),
        uncertain=len(report.uncertain),
    )
    return False


@router.get("/evidence-reviews")
def pending(s: DB, user: User, offset: int = Query(0, ge=0)):
    user.require("reviewer")
    return s.rows(
        """select g.id,g.tracking_id,g.category,e.created from evidence_checks e
        join grievances g on (g.org,g.id,g.version)=(e.org,e.gid,e.version)
        where e.org=:o and e.decision is null and g.status='IN_PROGRESS'
        and not g.identity_hidden and (not g.restricted or :allowed)
        order by e.created,g.id limit 25 offset :offset""",
        o=user.org,
        allowed=user.restricted,
        offset=offset,
    )


class Verdict(Input):
    approve: bool = Field(strict=True)
    reason: str = Field(min_length=3, max_length=500)
    version: int


@router.post("/grievances/{gid}/evidence/{aid}")
def decide(s: DB, user: User, gid: UUID, aid: UUID, body: Verdict):
    from app.modules.cases import get

    user.require("reviewer")
    check_member(s, user)
    read_master(s, user.org)
    g = get(s, user, gid, True)
    check(
        g["version"] == body.version
        and g["status"] == "IN_PROGRESS"
        and not g["identity_hidden"]
        and not g["policy_pending"]
        and g["officer"] != user.uid,
        "Review unavailable",
    )
    decision = "approved" if body.approve else "rejected"
    check(
        s.one(
            """update evidence_checks set decision=:d,reviewer=:u,reason=:r,decided_at=now()
        where org=:o and gid=:i and attachment=:a and version=:v and decision is null returning attachment""",
            o=user.org,
            i=gid,
            a=aid,
            u=user.uid,
            v=body.version,
            d=decision,
            r=body.reason,
        ),
        "Refresh evidence",
    )
    audit(s, user.org, gid, "evidence." + decision, user.uid)
    emit(s, user.org, gid, "notify", recipient=g["officer"], message="REVIEW")
    s.commit()
    return {"decision": decision}
