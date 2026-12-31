from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query

from app.core.auth import DB, User
from app.modules import cases, registry, routing
from app.modules.common import audit, check
from app.modules.schemas import Action, Detail, Policy, Receipt, Roster, Submit, Summary

router = APIRouter(prefix="/api/v1")


@router.get("/me")
def profile(s: DB, user: User):
    if user.role != "officer":
        return user
    roster = s.one(
        """select department,available,capacity,
        (select count(*) from assignments where org=:o and officer=:u and ended is null) workload
        from officer_profiles where org=:o and uid=:u""",
        o=user.org,
        u=user.uid,
    )
    return {**user.model_dump(), "roster": roster}


@router.post(
    "/grievances", status_code=201, response_model=Receipt, response_model_exclude_unset=True
)
def register(
    s: DB, user: User, body: Submit, idempotency_key: str = Header(min_length=8, max_length=120)
):
    return cases.submit(s, user, body, idempotency_key)


@router.get("/grievances/me", response_model=list[Summary])
@router.get("/officers/assignments", response_model=list[Summary])
def queue(
    s: DB,
    user: User,
    status: str = "",
    tracking: str = Query("", max_length=80),
    offset: int = Query(0, ge=0, le=100000),
):
    return s.rows(
        """select id, tracking_id,status,processing_status,created,category,priority,level,due,restricted from grievances where org=:o and (:st='' or status=:st) and (:tracking='' or tracking_id=:tracking) and """
        + cases.scope(user)
        + " order by created desc limit 25 offset :n",
        st=status,
        tracking=tracking.strip().upper(),
        n=offset,
        **cases.params(user),
    )


@router.get("/grievances/{gid}", response_model=Detail, response_model_exclude_unset=True)
def detail(s: DB, user: User, gid: UUID):
    return cases.detail(s, user, gid)


@router.get("/grievances/{gid}/timeline")
def timeline(s: DB, user: User, gid: UUID, offset: int = Query(0, ge=0, le=100000)):
    return cases.timeline(s, user, gid, offset)


@router.post("/grievances/{gid}/actions")
def act(s: DB, user: User, gid: UUID, body: Action):
    try:
        return cases.change(s, user, gid, body)
    except HTTPException:
        s.rollback()
        if s.one("select 1 from grievances where org=:o and id=:g", o=user.org, g=gid):
            audit(s, user.org, gid, "denied", user.uid, action=body.action)
            s.commit()
        raise


@router.get("/grievances/{gid}/candidates")
def matches(s: DB, user: User, gid: UUID, category: str):
    user.require("admin", "reviewer")
    g = cases.get(s, user, gid)
    p = registry.rule(s, user.org, category)
    check(p, "Unknown category", 422)
    return routing.candidates(s, g, p)


@router.get("/incidents")
def incidents(s: DB, user: User, offset: int = Query(0, ge=0, le=100000)):
    user.require("admin", "reviewer", "officer")
    return s.rows(
        "select distinct i.id,i.category,i.status,i.created from incidents i"
        " join grievances g on i.org=g.org and i.id=g.incident where i.org=:o and "
        + cases.scope(user)
        + " order by i.created desc,i.id limit 25 offset :n",
        n=offset,
        **cases.params(user),
    )


@router.get("/incidents/{iid}")
def incident(s: DB, user: User, iid: UUID):
    rows = s.rows(
        "select id,tracking_id,status,category from grievances where org=:o and incident=:i and "
        + cases.scope(user)
        + " limit 50",
        i=iid,
        **cases.params(user),
    )
    check(rows, "Incident unavailable", 404)
    return rows


@router.get("/departments")
def registry_data(s: DB, user: User, gid: UUID | None = None):
    user.require("admin", "reviewer")
    from app.catalog import rules

    master = rules(s, user.org)
    result = {
        "policies": s.rows(
            """select distinct on(category) p.*,hours from policy_rules p join sla_rules using(org,category,version) where org=:o and priority='MEDIUM' order by category,version desc limit 200""",
            o=user.org,
        ),
        "officers": [
            r for r in registry.officers(s, user.org) if not r["restricted"] or user.restricted
        ],
    }

    if master:
        result["policies"] = [
            dict(
                p,
                title=master[p["category"]]["subcategory"],
                default_priority=master[p["category"]]["default_priority"],
            )
            for p in result["policies"]
            if p["category"] in master
        ]
    if gid and master:
        g = cases.get(s, user, gid)
        from app.modules.policy import for_case

        for p in result["policies"]:
            live = for_case(master[p["category"]], g)
            p.update(
                department=live["department"],
                hours=live["sla_days"] * 24,
                review=live["require_review"],
            )
    return result


@router.post("/admin/policies")
def configure(s: DB, user: User, body: Policy):
    user.require("admin")
    registry.configure(s, user.org, body, user.uid)
    audit(s, user.org, None, "policy", user.uid, category=body.category)
    s.commit()
    return {"saved": True}


@router.post("/admin/officers")
def roster(s: DB, user: User, body: Roster):
    user.require("admin")
    registry.roster(s, user.org, body)
    audit(s, user.org, body.uid, "roster", user.uid)
    s.commit()
    return {"saved": True}
