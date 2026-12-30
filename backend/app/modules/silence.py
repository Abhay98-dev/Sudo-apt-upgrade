"""Extension 05. Reminders for a citizen who has not replied.

Silence never counts as agreement: nothing here changes the status of a case.
A reminder goes to the citizen. An urgent case is flagged for a reviewer at the
first missed reply, any other case once the reminders are used up.
"""

import structlog

from app.core.database import settings
from app.modules.common import audit, emit
from app.modules.sla import each_case

# The status a citizen is expected to answer, and the fixed message that reminds them.
WAITING = {"AWAITING_CLARIFICATION": "REPLY_REMINDER", "RESOLVED": "CONFIRM_REMINDER"}
URGENT = ("URGENT", "CRITICAL")
# A wait starts at the first history row of the unbroken run in the current status,
# so a reply followed by a new question starts a new wait with its own reminders.
# 'at' is the scan clock, the same clock the next reminder is measured on.
STATE = """from grievances g
    cross join lateral (select min(h.created) since from status_history h
        where h.org=g.org and h.gid=g.id and h.status=g.status and h.id>coalesce((
            select max(x.id) from status_history x
            where x.org=g.org and x.gid=g.id and x.status<>g.status),0)) e
    cross join lateral (select count(*) filter(where a.event='silence.reminder') reminders,
        coalesce(bool_or(a.event='silence.flagged'),false) flagged,
        max((a.details->>'at')::timestamptz) filter(where a.event='silence.reminder') last
        from audit_logs a where a.org=g.org and a.target=g.id
        and a.event in ('silence.reminder','silence.flagged') and a.created>=e.since) r
    where g.status in ('AWAITING_CLARIFICATION','RESOLVED') and e.since is not null"""


class RemindFailed(RuntimeError):
    pass


def state(s, g):
    """What the case page shows while the citizen is expected to answer."""
    if g["status"] not in WAITING:
        return None
    row = s.one(
        f"select e.since,r.reminders,r.flagged {STATE} and g.org=:o and g.id=:i",
        o=g["org"],
        i=g["id"],
    )
    return row and {
        "kind": WAITING[g["status"]],
        "since": row["since"],
        "reminders": row["reminders"],
        "limit": settings.reminder_limit,
        "flagged": row["flagged"],
    }


def handle(s, g):
    org, gid, sent = g["org"], g["id"], g["reminders"]
    kind = WAITING[g["status"]]
    wait = {"kind": kind, "since": g["since"], "at": g["scan_time"]}
    if sent < settings.reminder_limit:
        sent += 1
        emit(s, org, gid, "notify", message=kind, recipient=g["citizen"])
        audit(s, org, gid, "silence.reminder", number=sent, limit=settings.reminder_limit, **wait)
        if g["priority"] not in URGENT:
            return
    if not g["flagged"]:
        # A person looks at the case. The case itself stays exactly where it is.
        emit(s, org, gid, "notify", message="SILENT_CITIZEN", role="reviewer")
        audit(s, org, gid, "silence.flagged", reminders=sent, priority=g["priority"], **wait)


def remind():
    # Both settings are validated integers, so they are safe to place in the query.
    due = f"""and :stamp>=coalesce(r.last,e.since)+make_interval(secs=>{settings.reminder_seconds})
    and (r.reminders<{settings.reminder_limit} or not r.flagged)"""
    handled, failed = each_case(
        "reminder",
        f"select g.org,g.id {STATE} {due} order by e.since limit 200",
        f"""select g.*,:stamp as scan_time,e.since,r.reminders,r.flagged {STATE} {due}
        and g.org=:o and g.id=:i for update of g skip locked""",
        handle,
    )
    if failed:
        # Every case has been tried and saved by now. Raising marks the job itself as failed.
        raise RemindFailed(f"{failed} reminder failures, {handled} handled")
    if handled:
        structlog.get_logger().info("reminders", handled=handled)
    return handled
