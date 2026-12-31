import json
from uuid import UUID

from fastapi import APIRouter, Query

from app.ai.telemetry import span
from app.core.auth import DB, Actor, User
from app.core.database import settings
from app.modules.cases import get, transition, triage
from app.modules.common import audit, check, emit
from app.modules.registry import effective
from app.modules.routing import assign, officer_load
from app.modules.schemas import Decision, Route

router = APIRouter(prefix="/api/v1")


def decide(s, user, rid, body):
    from app.modules.common import check_member

    check_member(s, user)
    user.require("reviewer")
    from app.modules.common import read_master

    read_master(s, user.org)
    row = s.one("select * from human_reviews where org=:o and id=:i for update", o=user.org, i=rid)
    check(row, "Review unavailable", 404)
    g = get(s, user, row["gid"], True)
    check(
        g["status"] == "UNDER_REVIEW"
        and row["case_version"] == g["version"]
        and not row["decision"]
        and row["version"] == body.version
    )
    proposal = row["proposal"]
    if body.decision == "modify":
        check(body.route, "Select a new route", 422)
        proposal = body.route.model_dump(mode="json")
    if body.decision == "approve":
        check(
            not row["evidence"].get("candidates") or (proposal and proposal.get("incident")),
            "Choose a linked or separate incident using Modify",
            422,
        )
        check(proposal, "Modify the proposal to supply a route", 422)
    if body.decision in ("modify", "approve"):
        route = Route.model_validate(proposal)
        policy = effective(s, user.org, route.category, g)
        check(
            policy
            and policy["active"]
            and policy["enabled"]
            and policy["version"] == route.policy_version,
            "Policy changed. Reload and use Modify to select a current route.",
        )
        check(not policy["restricted"] or user.restricted, "Restricted reviewer required", 403)
        officer_load(
            s,
            user.org,
            route,
            policy,
            g["restricted"] or policy["restricted"],
            g["level"],
            any_level=True,
        )
    s.run(
        """update human_reviews set decision=:d,reviewer=:u,comment=:c,proposal=cast(:p as jsonb),version=version+1 where org=:o and id=:i""",
        d=body.decision,
        u=user.uid,
        c=body.comment,
        p=json.dumps(proposal),
        o=user.org,
        i=rid,
    )
    if row["evidence"].get("policy_review"):
        if body.decision == "modify":
            assign(s, g, route, user, reviewed=True)
        elif body.decision == "clarify":
            transition(s, g, "AWAITING_CLARIFICATION", "WAITING_FOR_INPUT", user.uid, body.comment)
        else:
            transition(s, g, "TRIAGE", "MANUAL_REQUIRED", user.uid)
        audit(s, user.org, g["id"], "decision", user.uid, decision=body.decision)
        s.commit()
        return {"queued": False}
    emit(
        s,
        user.org,
        g["id"],
        "resume",
        version=g["version"],
        review=rid,
        thread=row["evidence"]["thread"],
    )
    audit(s, user.org, g["id"], "decision", user.uid, decision=body.decision)
    s.commit()
    with span(g["trace_id"], "human.decision") as fields:
        fields["result"] = body.decision
    return {"queued": True}


@router.post("/reviews/{rid}/decision")
def decision(s: DB, user: User, rid: UUID, body: Decision):
    return decide(s, user, rid, body)


@router.get("/reviews")
def reviews(s: DB, user: User, gid: UUID | None = None, offset: int = Query(0, ge=0, le=100000)):
    user.require("reviewer")
    return s.rows(
        """select r.*,g.tracking_id from human_reviews r join grievances g on r.org=g.org and r.gid=g.id
    where r.org=:o and (cast(:gid as uuid) is null or g.id=:gid) and decision is null and (not restricted or :allowed) order by r.created limit 25 offset :n""",
        o=user.org,
        allowed=user.restricted,
        gid=gid,
        n=offset,
    )


def execute(s, event, state):
    """Only a live, claimed outbox event may initiate an AI mutation."""
    o, i = event["org"], event["gid"]
    check(event["kind"] in ("analyze", "resume"), "Invalid action")
    check(
        s.one(
            "select 1 from outbox_events where id=:id and org=:o and gid=:g and kind=:kind and payload=cast(:body as jsonb) and lease=:lease and next_at>now() and not done for update",
            id=event["id"],
            o=o,
            g=i,
            kind=event["kind"],
            body=json.dumps(event["payload"], default=str),
            lease=event["lease"],
        )
    )
    if not s.one(
        "insert into processed_actions(id) values(:id) on conflict do nothing returning id",
        id=event["id"],
    ):
        return "stale"
    g = s.one("select * from grievances where org=:o and id=:g for update", o=o, g=i)
    if g["version"] != event["payload"]["version"]:
        return "stale"
    g = triage(s, g, None)
    evidence = state["evidence"]
    proposal = state.get("proposal")
    reason = state.get("reason")
    if state.get("restricted") and not g["restricted"]:
        g = s.one(
            "update grievances set restricted=true,identity_hidden=true where org=:o and id=:i returning *",
            o=o,
            i=i,
        )
    if state.get("estimate"):
        s.run(
            "update grievances set estimate=cast(:e as jsonb) where org=:o and id=:i",
            o=o,
            i=i,
            e=json.dumps(state["estimate"]),
        )
    actor = None
    if event["kind"] == "resume":
        s.run("select pg_advisory_xact_lock_shared(hashtextextended(:key,0))", key=f"roles:{o}")
        review = s.one(
            """select r.*,m.active,m.role,m.restricted from human_reviews r join organization_memberships m on m.org=r.org and r.reviewer=m.uid
        where r.org=:o and r.id=:r and gid=:g for share of r""",
            o=o,
            r=event["payload"]["review"],
            g=i,
        )
        check(
            review
            and review["evidence"]["thread"] == state["thread"]
            and review["case_version"] == g["version"]
            and g["status"] == "UNDER_REVIEW"
        )
        if (
            not review["active"]
            or review["role"] != "reviewer"
            or (g["restricted"] and not review["restricted"])
        ):
            reason = "Reviewer access changed"
        else:
            actor = Actor(
                org=o, uid=review["reviewer"], role="reviewer", restricted=review["restricted"]
            )
            if review["decision"] == "reject":
                transition(s, g, "TRIAGE", "MANUAL_REQUIRED", actor.uid)
                return "manual"
            if review["decision"] == "clarify":
                transition(
                    s,
                    g,
                    "AWAITING_CLARIFICATION",
                    "WAITING_FOR_INPUT",
                    actor.uid,
                    review["comment"],
                )
                return "clarification"
            check(review["decision"] in ("approve", "modify"))
            proposal = review["proposal"]
            reason = None
    else:
        check(g["status"] == "TRIAGE")
        if not settings.auto_route:
            reason = reason or "Automatic assignment disabled"
    if not reason and proposal:
        from fastapi import HTTPException

        try:
            with s.begin_nested():
                assign(
                    s,
                    g,
                    Route.model_validate(proposal),
                    actor,
                    state.get("vector") if state.get("category") == proposal["category"] else None,
                    state.get("model", ""),
                    bool(actor),
                    approving=bool(actor and review["decision"] == "approve"),
                )
            if s.one("select policy_pending from grievances where org=:o and id=:i", o=o, i=i)[
                "policy_pending"
            ]:
                return "clarification"
            audit(s, o, i, "executed", evidence=evidence)
            return "assigned"
        except HTTPException as exc:
            reason = exc.detail
    g = transition(s, g, "UNDER_REVIEW", "WAITING_FOR_REVIEW", None)
    s.run(
        """insert into human_reviews(org,gid,case_version,proposal,reason,evidence)
    values(:o,:i,:v,cast(:p as jsonb),:r,cast(:e as jsonb))""",
        o=o,
        i=i,
        v=g["version"],
        p=json.dumps(proposal),
        r=reason or "No eligible officer",
        e=json.dumps(evidence, default=str),
    )
    emit(s, o, i, "notify", role="reviewer", message="REVIEW")
    return "review"
