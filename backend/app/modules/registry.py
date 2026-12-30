from fastapi import HTTPException

from app.modules.common import lock
from app.modules.schemas import Policy, Roster


def effective(s, org, category, g, lock=False):
    p = rule(s, org, category, lock)
    if not p or not g or not g["intake"]:
        return p
    from app.catalog import rules
    from app.modules.policy import for_case

    m = rules(s, org).get(category)
    if not m:
        return p
    live = for_case(m, g)
    department = s.one(
        "select enabled from departments where org=:o and name=:d", o=org, d=live["department"]
    )
    return dict(
        p,
        department=live["department"],
        enabled=bool(department and department["enabled"]),
        review=p["review"] or live["require_review"],
        hours=live["sla_days"] * 24,
    )


def rule(s, org, category, lock=False):
    return s.one(
        """select p.*,d.enabled from policy_rules p join departments d on p.org=d.org and p.department=d.name
    where p.org=:o and category=:c order by version desc limit 1"""
        + (" for share" if lock else ""),
        o=org,
        c=category,
    )


PRIORITIES = ["LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL"]
INSERT_RULE = """insert into policy_rules(org,category,version,department,radius,restricted,review,active,author)
    values(:o,:category,:v,:department,:radius,:restricted,:review,:active,:a)"""
INSERT_SLA = "insert into sla_rules values(:o,:c,:v,:p,:h)"


def validate(old, p: Policy):
    if p.restricted and (not p.review or p.radius):
        raise HTTPException(422, "Restricted policies require review and zero radius")
    if old and old["restricted"] and not p.restricted:
        raise HTTPException(409, "Cannot downgrade restricted policy")


def configure_all(s, org, policies):
    """Write a whole official snapshot in a fixed number of statements. The caller holds
    the master lock and has added the departments. Every priority has the same limit."""
    s.run(
        """select pg_advisory_xact_lock(hashtextextended(k,0))
        from unnest(cast(:keys as text[])) k""",
        keys=sorted(f"{org}:{p.category}" for p in policies),
    )
    latest = {
        r["category"]: r
        for r in s.rows(
            """select distinct on (category) category,version,restricted from policy_rules
            where org=:o order by category,version desc""",
            o=org,
        )
    }
    versions = {}
    for p in policies:
        old = latest.get(p.category)
        validate(old, p)
        versions[p.category] = old["version"] + 1 if old else 1
    s.many(
        INSERT_RULE,
        [{"o": org, "v": versions[p.category], "a": None, **p.model_dump()} for p in policies],
    )
    s.many(
        INSERT_SLA,
        [
            {"o": org, "c": p.category, "v": versions[p.category], "p": level, "h": p.hours}
            for p in policies
            for level in PRIORITIES
        ],
    )
    return versions


def configure(s, org, p: Policy, author=None):
    lock(s, f"master:{org}")
    if s.one("select 1 from catalogs where org=:o and active", o=org):
        raise HTTPException(409, "Import a new Category Master revision")
    lock(s, f"{org}:{p.category}")
    s.run(
        "insert into departments(org,name) values(:o,:d) on conflict do nothing",
        o=org,
        d=p.department,
    )
    old = rule(s, org, p.category)
    validate(old, p)
    version = 1 if not old else old["version"] + 1
    s.run(INSERT_RULE, o=org, v=version, a=author, **p.model_dump())
    for priority, factor in zip(PRIORITIES, [2, 1, 0.5, 0.25, 0.25]):
        s.run(
            INSERT_SLA,
            o=org,
            c=p.category,
            v=version,
            p=priority,
            h=max(1, int(factor * p.hours)),
        )

    return version


def roster(s, org, r: Roster):
    current = s.one(
        "select tier,department from officer_profiles where org=:o and uid=:u for update",
        o=org,
        u=r.uid,
    )
    if (
        current
        and (
            (r.tier is not None and r.tier != current["tier"])
            or r.department != current["department"]
        )
        and s.one(
            "select 1 from assignments where org=:o and officer=:u and ended is null",
            o=org,
            u=r.uid,
        )
    ):
        raise HTTPException(409, "Finish active assignments before changing levels or departments")
    if not s.one(
        """select 1 from organization_memberships m join departments d using(org)
    where org=:o and m.uid=:uid and role='officer' and active and d.name=:department and enabled""",
        o=org,
        **r.model_dump(),
    ):
        raise HTTPException(422, "Check officer and department")
    s.run(
        """insert into officer_profiles(org,uid,department,available,capacity,tier) values(:o,:uid,:department,:available,:capacity,coalesce(:tier,0))
    on conflict(org,uid) do update set department=:department,available=:available,capacity=:capacity,tier=coalesce(:tier,officer_profiles.tier)""",
        o=org,
        **r.model_dump(),
    )


def officers(s, org):
    return s.rows(
        """select p.uid,p.tier,p.department,p.capacity,p.available,m.restricted,count(a.id) as workload from officer_profiles p
    join organization_memberships m using(org,uid) left join assignments a on p.org=a.org and p.uid=a.officer and a.ended is null
    where p.org=:o and m.active and m.role='officer' group by p.org,p.uid,m.restricted order by count(a.id),p.uid limit 200""",
        o=org,
    )
