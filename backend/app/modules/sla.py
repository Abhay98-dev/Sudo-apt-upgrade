from app.core.database import db
from app.modules.common import audit, emit


def estimate(s, org, category, priority, load):
    row = s.one(
        """select count(*) n,percentile_cont(.25) within group(order by hours) low,
        percentile_cont(.75) within group(order by hours) high,bool_or(source='SYNTHETIC') synthetic from historical_cases where org=:o and category=:c""",
        o=org,
        c=category,
    )
    rule = s.one(
        "select hours from sla_rules where org=:o and category=:c and priority=:p order by version desc limit 1",
        o=org,
        c=category,
        p=priority,
    )
    result = {
        "samples": row["n"],
        "synthetic": row["synthetic"],
        "load": round(load, 2),
        "risk": "insufficient data",
    }
    if row["n"] >= 5 and rule:
        low, high = [round(row[k] * (1 + load * 0.5), 1) for k in ("low", "high")]
        result.update(low=low, high=high, risk="high" if high > rule["hours"] else "lower")
    return result


def scan():
    with db.begin() as s:
        rows = s.rows(
            """select *,case when due<now()-interval '1 day' then 2 else 1 end target from grievances where resolved is null and due<=now() and status in ('ASSIGNED','IN_PROGRESS') and level<case when due<now()-interval '1 day' then 2 else 1 end order by due limit 100 for update skip locked"""
        )
        for g in rows:
            o, i = g["org"], g["id"]
            for level in range(g["level"] + 1, g["target"] + 1):
                if s.one(
                    "insert into escalations(org,gid,level,due) values(:o,:g,:l,:d) on conflict do nothing returning level",
                    o=o,
                    g=i,
                    l=level,
                    d=g["due"],
                ):
                    audit(s, o, i, "overdue", level=level)
                    emit(s, o, i, "notify", message="OVERDUE", recipient=g["officer"])
                    emit(s, o, i, "notify", message="OVERDUE", recipient=g["citizen"])
                    emit(s, o, i, "notify", message="ESCALATED", role="reviewer")
            s.run("update grievances set level=:l where org=:o and id=:g", o=o, g=i, l=g["target"])
        return len(rows)
