from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query

from app.core.auth import DB, User
from app.modules.common import check
from app.modules.privacy import record
from app.modules.registry import officers

router = APIRouter(prefix="/api/v1")


@router.get("/notifications")
def inbox(s: DB, user: User, offset: int = Query(0, ge=0, le=100000)):
    return s.rows(
        """select event,case when message='FORMER_REOPENED' or (:officer and g.officer is distinct from :u) then null else gid end gid,message,case when not g.restricted then simulated end simulated,seen,n.created,count(*) filter(where not seen) over() unread
     from notifications n join grievances g on n.org=g.org and n.gid=g.id
     where n.org=:o and n.uid=:u and ((:citizen and g.citizen=:u) or
       ((not g.restricted or :allowed) and (:reviewer or (:officer and (g.officer=:u or message in ('FORMER_REOPENED','TASK_ASSIGNED','TASK_READY','TASK_LOOP'))))))
     order by n.created desc limit 25 offset :n""",
        o=user.org,
        u=user.uid,
        n=offset,
        allowed=user.restricted,
        reviewer=user.role == "reviewer",
        citizen=user.role == "citizen",
        officer=user.role == "officer",
    )


@router.post("/notifications/{eid}/read")
def read(s: DB, user: User, eid: UUID):
    check(
        s.one(
            "update notifications set seen=true where org=:o and uid=:u and event=:e returning event",
            o=user.org,
            u=user.uid,
            e=eid,
        ),
        "Unavailable",
        404,
    )
    s.commit()
    return {"read": True}


@router.get("/analytics/overview")
def analytics(s: DB, user: User, category: str = ""):
    user.require("admin")
    from app.ai.providers import space
    from app.core.config import settings
    from app.preflight import public_trace

    counts = s.rows(
        """select status,count(*) total,count(*) filter(where due<now() and resolved is null) overdue,
      round(avg(extract(epoch from resolved-created)/3600),1) hours from grievances where org=:o and not restricted and (:c='' or category=:c) group by status""",
        o=user.org,
        c=category,
    )
    points = s.rows(
        """select round(st_x(i.point::geometry)::numeric,2) longitude,round(st_y(i.point::geometry)::numeric,2) latitude,count(*) total from incidents i where org=:o and (:c='' or category=:c) group by 1,2 having count(*)>=5 limit 100""",
        o=user.org,
        c=category,
    )
    backlog = s.rows(
        """select kind,count(*) total from outbox_events e join grievances g on e.org=g.org and e.gid=g.id where e.org=:o and not g.restricted and not done group by kind""",
        o=user.org,
    )
    return {
        "counts": counts,
        "judge_trace": public_trace(settings),
        "provider_activity": s.rows(
            """select u.item->>'provider' provider,count(*) attempts,
          count(*) filter(where u.item ? 'error') failures,
          count(*) filter(where u.item->>'error' like '%Timeout%') timeouts
          from ai_runs a join outbox_events e on e.id=a.event join grievances g on g.org=e.org and g.id=e.gid
          cross join lateral jsonb_array_elements(a.usage) u(item)
          where e.org=:o and not g.restricted and not g.identity_hidden and a.created>=now()-interval '24 hours'
          and u.item->>'provider' in ('gemini','embedding','fallback') group by 1 order by 1""",
            o=user.org,
        ),
        "learning": s.one(
            """select count(*) filter(where state='ready' and model=:m) indexed,
          count(*) filter(where state='queued') pending,count(*) filter(where state='failed') failed
          from learned_cases join catalogs using(org,revision) where org=:o and active""",
            o=user.org,
            m=space(),
        ),
        "catalog": s.one(
            """select left(c.revision,12) revision,c.created,
            (select count(*) from master where org=c.org and revision=c.revision) categories,
            (select count(*) from directory where org=c.org and revision=c.revision) departments,
            (select count(*) from precedents where org=c.org and revision=c.revision) records
            from catalogs c where c.org=:o and c.active""",
            o=user.org,
        ),
        "processing": s.rows(
            """select a.state,count(*) attempts from ai_runs a
            join outbox_events e on e.id=a.event join grievances g on e.org=g.org and e.gid=g.id
            where e.org=:o and not g.restricted and a.created>=now()-interval '24 hours' group by a.state""",
            o=user.org,
        ),
        "departments": s.rows(
            """with staff as (
        select department,sum(capacity) filter(where available) capacity from officer_profiles
        join organization_memberships using(org,uid) where org=:o and active and role='officer' and not restricted group by department)
        select coalesce(g.effective_department,p.department) department, count(*) filter(where g.status in ('ASSIGNED','IN_PROGRESS')) as reports,
        count(distinct coalesce(g.incident,g.id)) filter(where g.status in ('ASSIGNED','IN_PROGRESS')) as jobs,
        count(*) filter(where g.status in ('ASSIGNED','IN_PROGRESS') and g.due<now()) as overdue,
        count(*) filter(where g.status in ('ASSIGNED','IN_PROGRESS') and g.estimate->>'risk'='high') as high_risk,
        max((g.estimate->>'overrun_high')::float) filter(where g.status in ('ASSIGNED','IN_PROGRESS')) as max_overrun,
        round(100*avg((g.resolved>g.due)::int) filter(where g.resolved is not null and g.due is not null),1) as breach_percent,
        coalesce(max(staff.capacity),0) as capacity
        from grievances g join policy_rules p on g.org=p.org and g.category=p.category and g.policy_version=p.version
        left join staff on staff.department=coalesce(g.effective_department,p.department) where g.org=:o and not g.restricted and (:c='' or g.category=:c)
        group by coalesce(g.effective_department,p.department) order by overdue desc,jobs desc limit 100""",
            o=user.org,
            c=category,
        ),
        "recurring": s.rows(
            """select category,count(*) total from incidents where org=:o and created>=now()-interval '30 days' and (:c='' or category=:c) group by category,round(st_x(point::geometry)::numeric,2),round(st_y(point::geometry)::numeric,2) having count(*)>=3 order by count(*) desc limit 20""",
            o=user.org,
            c=category,
        ),
        "points": points,
        "backlog": backlog,
        "officers": [r for r in officers(s, user.org) if not r["restricted"]],
    }


@router.get("/analytics/hotspots")
def hotspots(
    s: DB,
    user: User,
    category: str = "",
    window_days: int = Query(365, ge=30, le=730),
    radius_m: float = Query(200.0, ge=25.0, le=2000.0),
    min_gap_days: int = Query(7, ge=1, le=365),
):
    """Ext 06: separate duplicate reports of one incident from recurring hotspots."""
    user.require("admin", "reviewer")
    from app.modules.hotspots import HotspotConfig, analyze_hotspots

    rows = s.rows(
        """select g.tracking_id, g.category, g.status, g.created, g.resolved,
        g.incident as incident_id, g.restricted, g.identity_hidden,
        g.intake->>'taluka' as taluka,
        st_y(l.point::geometry) as latitude,
        st_x(l.point::geometry) as longitude
        from grievances g
        join grievance_locations l on l.org=g.org and l.gid=g.id
        where g.org=:o and not g.restricted and not g.identity_hidden
          and g.created >= now() - make_interval(days => :days)
          and (:c = '' or g.category = :c)
        order by g.created desc limit 5000""",
        o=user.org,
        days=window_days,
        c=category,
    )
    return analyze_hotspots(
        [dict(r) for r in rows],
        config=HotspotConfig(
            radius_m=radius_m,
            window_days=window_days,
            min_gap_days=min_gap_days,
        ),
    )


@router.get("/preferences")
def preferences(s: DB, user: User):
    from app.core.config import settings

    return {
        "available": bool(settings.smtp_host),
        "email": s.one("select email_opt_in from users where id=:u", u=user.uid)["email_opt_in"],
    }


@router.post("/preferences")
def update(s: DB, user: User, email: bool, language: Literal["en", "hi", "mr"] = "en"):
    changed = s.one(
        """update users set email_opt_in=cast(:e as boolean)
        where id=:u and email_opt_in is distinct from cast(:e as boolean) returning id""",
        u=user.uid,
        e=email,
    )
    if changed:
        # The switch and its ledger row commit together: no consent change without a record.
        record(s, user.org, user.uid, "email_updates", email, language, was=not email)
    s.commit()
    return {"saved": True}
