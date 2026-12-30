import json

from app.core.config import settings
from app.modules.cases import transition
from app.modules.common import audit, check, lock, read_master
from app.modules.confidence import blend, enough, neighbours
from app.modules.priority import LEVELS, floor
from app.modules.registry import effective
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


def linkable(matches, asset, radius):
    if not settings.auto_link or len(matches) != 1 or not asset or not asset.strip():
        return False
    r = matches[0]
    return (
        r["asset"] == asset
        and r["score"] >= settings.duplicate_threshold
        and (r["similarity"] or 0) >= 0.9
        and r["distance"] <= min(radius / 4, 15)
        and r["age"] <= 3
        and (r["accuracy"] or 0) <= 15
    )


def officer_load(s, o, route, p, restricted, level=0, *, any_level=False):
    """Check the current roster before queuing a decision and again at execution."""
    officer = s.one(
        """select p.* from officer_profiles p join organization_memberships m using(org,uid)
    where org=:o and uid=:u and m.active and role='officer' and (:any_level or tier=:level)
    and department=:d and (not :r or m.restricted) for update of p""",
        o=o,
        u=route.officer,
        d=p["department"],
        r=restricted,
        level=level,
        any_level=any_level,
    )
    check(
        officer and officer["available"],
        "Officer ineligible. Check department, availability and clearance."
        + ("" if any_level else f" This route requires officer level {level}."),
    )
    if not route.incident:
        count = s.one(
            "select count(*) n from assignments where org=:o and officer=:u and ended is null",
            o=o,
            u=route.officer,
        )["n"]
        check(
            officer["available"] and officer["capacity"] > count,
            "Officer at capacity. Choose a different officer.",
        )
        return count / officer["capacity"]
    return 0.0


def assign(s, g, route, actor=None, vector=None, model="", reviewed=False, approving=False):
    o, i = g["org"], g["id"]
    uid = actor.uid if actor else None
    check(g["status"] in ("TRIAGE", "UNDER_REVIEW"))
    if actor:
        actor.require("reviewer", "admin")
    from app.catalog import rules

    s.run("select pg_advisory_xact_lock_shared(hashtextextended(:key,0))", key=f"roles:{o}")
    read_master(s, o)
    catalog = rules(s, o)
    deadline = None
    check(not g["policy_pending"], "Missing policy details")
    if catalog:
        m = catalog.get(route.category)
        check(m and m["version"] == route.policy_version, "Master changed")
        check(
            not g["intake"]
            or not g["intake"]["category"]
            or route.category == g["intake"]["category"]
            or (actor and actor.role == "reviewer"),
            "Reviewer required",
        )
        from app.modules.policy import for_case

        live = for_case(m, g)
        if live["missing"] and actor and actor.role == "reviewer":
            from app.modules.live_policy import bind

            check(not live["protected"] or actor.restricted, "Restricted reviewer required", 403)
            bind(s, g, m, g["policy_answers"])
            return
        check(not live["missing"], "Missing policy details")
        deadline = live["due"]
        if m["identity_hiding"] or m["sensitive"]:
            check(
                actor and actor.role == "reviewer" and actor.restricted,
                "Restricted reviewer required",
                403,
            )
            g = s.one(
                "update grievances set restricted=true,identity_hidden=identity_hidden or :hidden where org=:o and id=:i returning *",
                o=o,
                i=i,
                hidden=m["identity_hiding"],
            )
        minimum = floor(m, g["intake"], settings.crowd_threshold)
        check(
            LEVELS.index(route.priority) >= LEVELS.index(minimum), "Priority below policy minimum"
        )
        if g["intake"] and g["intake"]["taluka"]:
            check(g["intake"]["taluka"] in m["talukas"], "Outside department jurisdiction")
        if not actor:
            check(
                g["input_version"] == 1
                and g["intake"]
                and not g["intake"]["conflict"]
                and g["intake"]["confidence"] >= settings.match_threshold
                and g["intake"]["category"] == route.category
                and route.priority == minimum,
                "Human review required",
            )
            check(
                g["intake"]
                and g["intake"]["revision"] == m["revision"]
                and g["intake"]["taluka"] in m["talukas"],
                "Check jurisdiction",
            )
            near = neighbours(s, o, m["revision"], route.category, vector, model)
            check(near["best"] > settings.match_threshold, "Historical support changed")
            check(
                enough(blend(g["intake"]["confidence"], near["agree"])),
                "Combined confidence is too low",
            )
    lock(s, f"{o}:{route.category}")
    p = effective(s, o, route.category, g, True)
    check(
        p and p["enabled"] and p["active"] and p["version"] == route.policy_version,
        "Policy changed",
    )
    check(
        g["restricted"] == p["restricted"] or (catalog and g["restricted"] and not route.incident),
        "Restricted handling required",
    )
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
            and (not route.incident or (catalog and settings.auto_link))
            and route.priority in ("LOW", "MEDIUM"),
            "Review required",
        )
    if p["review"]:
        check(actor and actor.role == "reviewer", "Reviewer required", 403)
    inc = route.incident
    shared = None
    if inc:
        matches = candidates(s, g, p, vector, model)
        check(
            (actor or linkable(matches, g["asset"], p["radius"]))
            and inc in [r["id"] for r in matches],
            "Incompatible incident",
        )
        shared = s.one(
            """select * from grievances where org=:o and incident=:k and status in ('ASSIGNED','IN_PROGRESS') limit 1 for update""",
            o=o,
            k=inc,
        )
        check(
            shared
            and (
                actor
                or (
                    not shared["restricted"]
                    and shared["intake"]
                    and shared["priority"] == route.priority
                    and shared["intake"]["taluka"] == g["intake"]["taluka"]
                )
            )
            and not shared["restricted"]
            and (
                not catalog
                or (
                    shared["intake"]
                    and g["intake"]
                    and shared["intake"]["taluka"]
                    and shared["intake"]["taluka"] == g["intake"]["taluka"]
                    and LEVELS.index(shared["priority"]) >= LEVELS.index(route.priority)
                )
            )
            and shared["officer"] == route.officer
            and shared["policy_version"] == p["version"],
            "Choose the active incident officer",
        )
    load = officer_load(
        s,
        o,
        route,
        p,
        g["restricted"],
        g["level"],
        any_level=actor is not None and actor.role == "reviewer",
    )
    if not shared:
        if p["radius"] and not g["restricted"]:
            point = s.one("select point from grievance_locations where org=:o and gid=:i", o=o, i=i)
            if approving:
                check(not candidates(s, g, p), "New duplicate candidate needs review")
            if not actor:
                lookup = (
                    not point
                    and g["input_version"] == 1
                    and route.priority == "LOW"
                    and settings.auto_resolution
                    and route.category in settings.information_categories
                    and catalog.get(route.category, {}).get("auto_resolution_allowed")
                    and s.one(
                        "select 1 from verified_answers where org=:o and gid=:i and category=:c and version=:v and input_version=1 and source='authorized_status_lookup' and length(trim(answer))>0",
                        o=o,
                        i=i,
                        c=route.category,
                        v=p["version"],
                    )
                )
                check(
                    lookup or (point and not candidates(s, g, p)),
                    "Location or duplicate requires review",
                )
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
    if g["level"]:
        check(actor and actor.role == "reviewer", "Escalations require a reviewer")
        from datetime import timedelta

        from app.modules.ladder import now

        hours = live["escalation_hours"] if catalog else [24, 12]
        if g["human_intervention_required"] and (not g["due"] or g["due"] <= now(s)):
            deadline = now(s) + timedelta(hours=hours[g["level"] - 1])
        else:
            deadline = g["due"]
    forecast = (
        shared["estimate"] if shared else estimate(s, o, route.category, route.priority, load)
    )
    s.run(
        """update grievances set incident=:k,officer=:u,category=:c,priority=:p,policy_version=:v,estimate=cast(:forecast as jsonb),
    human_intervention_required=false,effective_department=:dept,scanned=null,due=coalesce(cast(:due as timestamptz),now()+make_interval(hours=>r.hours))
    from sla_rules r where grievances.org=:o and grievances.id=:i and r.org=:o and r.category=:c and r.priority=:p and r.version=:v""",
        o=o,
        i=i,
        k=inc,
        u=route.officer,
        c=route.category,
        p=shared["priority"] if shared else route.priority,
        v=p["version"],
        forecast=json.dumps(forecast),
        dept=p["department"],
        due=deadline or (shared["due"] if shared else None),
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
    if not shared:
        from app.modules.dispatch import schedule

        schedule(s, updated, "WORK_ORDER_CREATED")
    if shared and shared["status"] == "IN_PROGRESS":
        transition(s, updated, "IN_PROGRESS", "SUCCEEDED", uid)


def progress(s, g, actor, body):
    resolving = body.action == "resolve"
    check(g["status"] == ("IN_PROGRESS" if resolving else "ASSIGNED"))
    o, i, k = g["org"], g["id"], g["incident"]
    if resolving:
        check(body.note, "Resolution evidence required", 422)
        check(
            not s.one(
                """select 1 from grievance_tasks t join grievances g on g.org=t.org and g.id=t.gid
                where t.org=:o and (g.id=:i or (g.incident=:k and g.officer=:u))
                and t.required and t.status<>'DONE' limit 1""",
                o=o,
                i=i,
                k=k,
                u=actor.uid,
            ),
            "Required tasks are still open",
        )
        from app.catalog import rules

        m = rules(s, o).get(g["category"])
        paired = m and m.get("evidence_mode") == "before_after"
        if paired:
            check(
                body.evidence
                and s.one(
                    """select 1 from attachments where org=:o and gid=:i and owner_id=:u
            and verified and mime like 'image/%'""",
                    o=o,
                    i=i,
                    u=g["citizen"],
                ),
                "Before and after photos required",
                422,
            )
        if body.evidence:
            check(
                s.one(
                    """update attachments set gid=:i where org=:o and owner_id=:u and id=:a and verified and gid is null and mime like 'image/%' returning id""",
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
