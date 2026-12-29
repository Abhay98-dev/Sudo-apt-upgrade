import structlog

from app.core.database import db
from app.modules.common import audit, emit


def estimate(s, org, category, priority, load):
    row = s.one(
        """select count(*) n,percentile_cont(.25) within group(order by hours) low,
        percentile_cont(.75) within group(order by hours) high,bool_or(source='SYNTHETIC') synthetic from historical_cases where org=:o and category=:c and (not exists(select 1 from catalogs where org=:o and active) or exists(select 1 from precedents p join catalogs c using(org,revision) where p.org=:o and c.active and p.case_id=historical_cases.id))""",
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


def escalate(s, g):
    from app.modules.dispatch import schedule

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
            schedule(s, g, "GRIEVANCE_ESCALATED", level)
            emit(s, o, i, "notify", message="OVERDUE", recipient=g["officer"])
            emit(s, o, i, "notify", message="OVERDUE", recipient=g["citizen"])
            emit(s, o, i, "notify", message="ESCALATED", role="reviewer")
    s.run("update grievances set level=:l where org=:o and id=:g", o=o, g=i, l=g["target"])


def scan():
    from app.ai.monitor import monitor

    with db.begin() as s:
        pending = s.rows(
            """select g.*,r.hours sla_hours,extract(epoch from due-now())/3600 remaining,1-extract(epoch from due-now())/(r.hours*3600) elapsed from grievances g join sla_rules r on r.org=g.org and r.category=g.category and r.priority=g.priority and r.version=g.policy_version where g.due>now() and (scanned is null or scanned<now()-interval '5 minutes') and status in ('ASSIGNED','IN_PROGRESS') order by scanned nulls first,due limit 50 for update of g skip locked"""
        )
        for g in pending:
            try:
                with s.begin_nested():
                    monitor(s, g)
            except Exception as error:  # noqa: BLE001 - one failed case must not stop the scan
                s.run(
                    "update grievances set scanned=now() where org=:o and id=:i",
                    o=g["org"],
                    i=g["id"],
                )
                structlog.get_logger().error(
                    "monitor failed", gid=str(g["id"]), error=type(error).__name__
                )
        rows = s.rows(
            """select *,case when due<now()-interval '1 day' then 2 else 1 end target from grievances where resolved is null and due<=now() and status in ('ASSIGNED','IN_PROGRESS') and level<case when due<now()-interval '1 day' then 2 else 1 end order by due limit 100 for update skip locked"""
        )
        escalated = 0
        for g in rows:
            try:
                with s.begin_nested():
                    escalate(s, g)
                escalated += 1
            except Exception as error:  # noqa: BLE001 - the unchanged level makes the next scan retry
                structlog.get_logger().error(
                    "escalation failed", gid=str(g["id"]), error=type(error).__name__
                )
        return escalated
