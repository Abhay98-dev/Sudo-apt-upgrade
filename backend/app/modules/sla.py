import time
import traceback
from pathlib import Path

import structlog
from celery.exceptions import SoftTimeLimitExceeded

from app.core.database import db
from app.modules.common import audit, emit

# Two loops per scan must end before the worker's 100 second soft limit in jobs.py.
LOOP_SECONDS = 40
WATCHED = """from grievances g join sla_rules r on r.org=g.org and r.category=g.category and r.priority=g.priority and r.version=g.policy_version
    where g.due>now() and (scanned is null or scanned<now()-interval '5 minutes') and status in ('ASSIGNED','IN_PROGRESS')"""
TARGET = "case when due<now()-interval '1 day' then 2 else 1 end"
OVERDUE = f"from grievances g where resolved is null and due<=now() and status in ('ASSIGNED','IN_PROGRESS') and level<{TARGET}"


class ScanFailed(RuntimeError):
    pass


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


def describe(error):
    """Say what failed and where. The message is left out: database errors can quote case text."""
    frames = [f for f in traceback.extract_tb(error.__traceback__) if f.filename != __file__]
    own = [f for f in frames if "app" in Path(f.filename).parts] or frames
    return {
        "error": type(error).__name__,
        "sqlstate": getattr(getattr(error, "orig", None), "sqlstate", None),
        "where": f"{Path(own[-1].filename).name}:{own[-1].lineno}" if own else None,
    }


def each_case(name, cases, load, handle, failed=None):
    """Handle each case in its own transaction, so finished cases stay saved whatever happens next."""
    log = structlog.get_logger()
    with db() as s:
        found = s.rows(cases)
    end = time.monotonic() + LOOP_SECONDS
    done = errors = 0
    for n, case in enumerate(found):
        if time.monotonic() >= end:
            log.warning(f"{name} ran out of time", waiting=len(found) - n)
            break
        key = {"o": case["org"], "i": case["id"]}
        try:
            with db.begin() as s:
                # Read again under a lock: another scan or a user may have changed the case.
                g = s.one(load, **key)
                if g:
                    handle(s, g)
            done += bool(g)
        except SoftTimeLimitExceeded:
            raise
        except Exception as error:  # noqa: BLE001 - one failed case must not stop the scan
            errors += 1
            log.error(f"{name} failed", gid=str(case["id"]), **describe(error))
            if failed:
                with db.begin() as s:
                    s.run(failed, **key)
    return done, errors


def scan():
    from app.ai.monitor import monitor

    _, unwatched = each_case(
        "monitor",
        f"select g.org,g.id {WATCHED} order by scanned nulls first,due limit 50",
        f"""select g.*,r.hours sla_hours,extract(epoch from due-now())/3600 remaining,1-extract(epoch from due-now())/(r.hours*3600) elapsed
        {WATCHED} and g.org=:o and g.id=:i for update of g skip locked""",
        monitor,
        # Move a failing case to the back of the queue. The next attempt is in five minutes.
        """update grievances set scanned=now() where (org,id) in
        (select org,id from grievances where org=:o and id=:i for update skip locked)""",
    )
    # A failed escalation keeps its level, so the next scan retries it.
    escalated, missed = each_case(
        "escalation",
        f"select g.org,g.id {OVERDUE} order by due limit 100",
        f"select g.*,{TARGET} target {OVERDUE} and g.org=:o and g.id=:i for update skip locked",
        escalate,
    )
    if unwatched or missed:
        # Every case has been tried and saved by now. Raising marks the job itself as failed.
        raise ScanFailed(
            f"{unwatched} monitoring and {missed} escalation failures, {escalated} escalated"
        )
    return escalated
