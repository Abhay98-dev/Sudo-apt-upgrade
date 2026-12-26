import json

from app.core.config import settings
from app.modules.cases import transition
from app.modules.common import audit, check, lock
from app.modules.registry import rule
from app.modules.sla import estimate


def candidates(s, g, policy, vector=None, model=""):
    if not policy["radius"] or g["restricted"] or policy["restricted"]:
        return []
    rows = s.rows(
        """select i.id,i.status,i.asset,st_distance(i.point,l.point) distance,
    extract(epoch from (now()-i.created))/86400 age,l.accuracy,
    1-(e.embedding <=> cast(:v as vector)) similarity
    from incidents i join grievance_locations l on i.org=l.org and l.gid=:g
    left join incident_embeddings e on e.org=i.org and e.id=i.id and e.model=:model
    where i.org=:o and i.category=:c and i.status in ('ASSIGNED','IN_PROGRESS') and
    i.created>now()-interval '30 days' and (i.asset is null or cast(:asset as text) is null or i.asset=:asset)
    and st_dwithin(i.point,l.point,:r)
    order by similarity desc nulls last,distance limit 10""",
        o=g["org"],
        g=g["id"],
        asset=g["asset"],
        c=policy["category"],
        r=policy["radius"],
        v=str(vector) if vector else None,
        model=model,
    )
    return [
        dict(
            r,
            age=float(r["age"]),
            review=True,
            score=round(
                0.55 * max(0, r["similarity"] or 0)
                + 0.25 * (1 - r["distance"] / policy["radius"])
                + 0.1
                + 0.1 * (1 - float(r["age"]) / 30),
                3,
            ),
        )
        for r in rows
    ]


def assign(s, g, route, actor=None, vector=None, model="", reviewed=False):
    o, i = g["org"], g["id"]
    uid = actor.uid if actor else None
    check(g["status"] in ("TRIAGE", "UNDER_REVIEW"))
    if actor:
        actor.require("reviewer", "admin")
    lock(s, f"{o}:{route.category}")
    p = rule(s, o, route.category, True)
    check(
        p and p["enabled"] and p["active"] and p["version"] == route.policy_version,
        "Policy changed",
    )
    check(g["restricted"] == p["restricted"], "Restricted handling required")
    if g["restricted"]:
        check(
            actor and actor.role == "reviewer" and actor.restricted,
            "Restricted reviewer required",
            403,
        )
    if not actor:
        check(
            settings.auto_route
            and not p["review"]
            and not route.incident
            and route.priority in ("LOW", "MEDIUM"),
            "Review required",
        )
    if p["review"]:
        check(actor and actor.role == "reviewer", "Reviewer required", 403)
    inc = route.incident
    shared = None
    if inc:
        check(actor and inc in [r["id"] for r in candidates(s, g, p)], "Incompatible incident")
        shared = s.one(
            """select * from grievances where org=:o and incident=:k and status in ('ASSIGNED','IN_PROGRESS') limit 1 for update""",
            o=o,
            k=inc,
        )
        check(
            shared
            and shared["officer"] == route.officer
            and shared["policy_version"] == p["version"],
            "Choose the active incident officer",
        )
    officer = s.one(
        """select p.* from officer_profiles p join organization_memberships m using(org,uid)
    where org=:o and uid=:u and m.active and role='officer' and department=:d and (not :r or m.restricted) for update""",
        o=o,
        u=route.officer,
        d=p["department"],
        r=g["restricted"],
    )
    check(officer, "Officer ineligible")
    if not shared:
        count = s.one(
            "select count(*) n from assignments where org=:o and officer=:u and ended is null",
            o=o,
            u=route.officer,
        )["n"]
        check(officer["available"] and officer["capacity"] > count, "Officer unavailable")
        if p["radius"]:
            point = s.one("select point from grievance_locations where org=:o and gid=:i", o=o, i=i)
            if not actor:
                check(point and not candidates(s, g, p), "Location or duplicate requires review")
            if point:
                inc = s.one(
                    """insert into incidents(org,category,point,asset) select org,:c,point,:a from grievance_locations where org=:o and gid=:i returning id""",
                    o=o,
                    i=i,
                    c=route.category,
                    a=g["asset"],
                )["id"]
                if vector:
                    s.run(
                        "insert into incident_embeddings values(:o,:k,:m,cast(:v as vector))",
                        o=o,
                        k=inc,
                        m=model,
                        v=str(vector),
                    )
        s.run(
            "insert into assignments(org,gid,incident,officer) values(:o,:g,:k,:u)",
            o=o,
            g=None if inc else i,
            k=inc,
            u=route.officer,
        )
    forecast = (
        shared["estimate"]
        if shared
        else estimate(s, o, route.category, route.priority, count / officer["capacity"])
    )
    s.run(
        """update grievances set incident=:k,officer=:u,category=:c,priority=:p,policy_version=:v,estimate=cast(:forecast as jsonb),
    due=coalesce(cast(:due as timestamptz),now()+make_interval(hours=>r.hours))
    from sla_rules r where grievances.org=:o and grievances.id=:i and r.org=:o and r.category=:c and r.priority=:p and r.version=:v""",
        o=o,
        i=i,
        k=inc,
        u=route.officer,
        c=route.category,
        p=shared["priority"] if shared else route.priority,
        v=p["version"],
        forecast=json.dumps(forecast),
        due=shared["due"] if shared else None,
    )
    audit(
        s,
        o,
        i,
        "route",
        uid,
        policy=p["version"],
        category=route.category,
        incident=inc,
        reviewed=reviewed,
    )
    updated = transition(s, g, "ASSIGNED", "SUCCEEDED", uid)
    if shared and shared["status"] == "IN_PROGRESS":
        transition(s, updated, "IN_PROGRESS", "SUCCEEDED", uid)


def progress(s, g, actor, body):
    resolving = body.action == "resolve"
    check(g["status"] == ("IN_PROGRESS" if resolving else "ASSIGNED"))
    o, i, k = g["org"], g["id"], g["incident"]
    if resolving:
        check(body.note, "Resolution evidence required", 422)
        if body.evidence:
            check(
                s.one(
                    """update attachments set gid=:i where org=:o and owner_id=:u and id=:a and verified and gid is null returning id""",
                    o=o,
                    i=i,
                    u=actor.uid,
                    a=body.evidence,
                )
            )
    status = "RESOLVED" if resolving else "IN_PROGRESS"
    if k:
        lock(s, f"{o}:{g['category']}")
        s.run("update incidents set status=:st where org=:o and id=:k", o=o, k=k, st=status)
    if resolving:
        s.run(
            "update assignments set ended=now() where org=:o and (gid=:i or incident=:k) and ended is null",
            o=o,
            i=i,
            k=k,
        )
    rows = s.rows(
        """update grievances set resolved=case when :resolve then now() end where org=:o and (id=:i or incident=:k) and officer=:u returning *""",
        o=o,
        i=i,
        k=k,
        u=actor.uid,
        resolve=resolving,
    )
    for row in rows:
        transition(s, row, status, "SUCCEEDED", actor.uid, body.note if row["id"] == i else "")


def unlink(s, g, uid):
    k = g["incident"]
    check(k and g["status"] in ("ASSIGNED", "IN_PROGRESS"))
    o = g["org"]
    lock(s, f"{o}:{g['category']}")
    check(
        s.one(
            "select 1 from grievances where org=:o and incident=:k and id<>:i", o=o, k=k, i=g["id"]
        ),
        "Only shared reports can be detached",
    )
    s.run(
        "update grievances set incident=null,officer=null,due=null,level=0,estimate=null where org=:o and id=:i",
        o=o,
        i=g["id"],
    )
    audit(s, o, g["id"], "unlink", uid, incident=k)
    transition(s, g, "TRIAGE", "MANUAL_REQUIRED", uid)
