from uuid import UUID

from fastapi import APIRouter, Query

from app.core.auth import DB, User
from app.modules.common import check
from app.modules.registry import officers

router = APIRouter(prefix="/api/v1")


@router.get("/notifications")
def inbox(s: DB, user: User, offset: int = Query(0, ge=0)):
    return s.rows(
        """select event,gid,message,seen,n.created,count(*) filter(where not seen) over() unread
     from notifications n join grievances g on n.org=g.org and n.gid=g.id
     where n.org=:o and n.uid=:u and (g.citizen=:u or
       ((not g.restricted or :allowed) and (:reviewer or (:officer and g.officer=:u))))
     order by n.created desc limit 25 offset :n""",
        o=user.org,
        u=user.uid,
        n=offset,
        allowed=user.restricted,
        reviewer=user.role == "reviewer",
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
        "points": points,
        "backlog": backlog,
        "officers": [r for r in officers(s, user.org) if not r["restricted"]],
    }


@router.get("/preferences")
def preferences(s: DB, user: User):
    from app.core.config import settings

    return {
        "available": bool(settings.smtp_host),
        "email": s.one("select email_opt_in from users where id=:u", u=user.uid)["email_opt_in"],
    }


@router.post("/preferences")
def update(s: DB, user: User, email: bool):
    s.run("update users set email_opt_in=:e where id=:u", u=user.uid, e=email)
    s.commit()
    return {"saved": True}
