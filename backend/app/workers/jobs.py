import json
import time

import structlog
from celery import Celery
from kombu.exceptions import OperationalError

from app.ai.graph import process
from app.core.database import db, settings
from app.modules.common import emit
from app.modules.sla import scan

log = structlog.get_logger()
app = Celery("civic", broker=settings.redis_url.replace("unix://", "redis+socket://"))
app.conf.update(
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_soft_time_limit=100,
    task_time_limit=120,
    broker_transport_options={"visibility_timeout": 180, "max_retries": 1},
    broker_connection_retry_on_startup=True,
    beat_schedule={
        "deadlines": {"task": "civic.scan", "schedule": 60, "options": {"queue": "maintenance"}}
    },
)
app.task(name="civic.scan")(scan)


def publish():
    with db.begin() as s:
        events = s.rows("""update outbox_events set lease=null,next_at=now()+interval '30 seconds' where id in
        (select id from outbox_events where not done and next_at<=now() order by next_at limit 30 for update skip locked) returning id,kind""")
    for e in events:
        try:
            deliver.apply_async(
                args=[str(e["id"])],
                task_id=str(e["id"]),
                queue="notifications" if e["kind"] in ("notify", "email") else "ai",
                retry=False,
            )
        except (OperationalError, OSError):
            log.warning("broker unavailable", event_id=str(e["id"]))
            break
        with db.begin() as s:
            s.run("update outbox_events set published=now() where id=:id", id=e["id"])


def notify(s, e):
    p = e["payload"]
    recipients = s.rows(
        """insert into notifications(org,uid,event,gid,message)
    select m.org,m.uid,:id,:g,:message from organization_memberships m join grievances g on m.org=g.org and g.id=:g
    where m.org=:o and active and (m.uid=:recipient or m.role=:role)
    and (g.citizen=m.uid or ((not g.restricted or m.restricted) and (m.role='reviewer' or g.officer=m.uid)))
    on conflict do nothing returning uid""",
        o=e["org"],
        id=e["id"],
        g=e["gid"],
        message=p["message"],
        recipient=p.get("recipient"),
        role=p.get("role"),
    )

    if settings.smtp_host:
        for r in recipients:
            emit(s, e["org"], e["gid"], "email", uid=r["uid"])


def claim(s, eid):
    event = s.one(
        """update outbox_events set lease=gen_random_uuid(),next_at=now()+interval '150 seconds',attempts=attempts+1
    where id=:id and not done and (lease is null or next_at<=now()) returning *""",
        id=eid,
    )
    if not event:
        return
    if s.one("select 1 from processed_actions where id=:id", id=eid):
        s.run("update outbox_events set done=true,lease=null where id=:id", id=eid)
        s.run("update ai_runs set state='SUCCEEDED' where event=:id and state='RUNNING'", id=eid)
        return
    if event["kind"] in ("analyze", "resume", "speech"):
        s.run("""update ai_runs set state='EXPIRED' where event=:id and state='RUNNING'""", id=eid)
        s.run(
            "insert into ai_runs(event,attempt,state) values(:id,:n,'RUNNING')",
            id=eid,
            n=event["attempts"],
        )
        if event["kind"] == "analyze":
            s.run(
                """update grievances set processing_status='RUNNING' where org=:o and id=:i and version=:v""",
                o=event["org"],
                i=event["gid"],
                v=event["payload"]["version"],
            )
    return event


def finish(s, e, usage, error=None):
    terminal = e["attempts"] >= 3
    done = not error or terminal
    if not s.one(
        """update outbox_events set done=:done,next_at=now()+make_interval(secs=>:delay),lease=null
        where id=:id and lease=:lease returning id""",
        id=e["id"],
        lease=e["lease"],
        done=done,
        delay=5 * 2 ** min(e["attempts"], 5),
    ):
        return
    if not error:
        s.run("insert into processed_actions values(:id) on conflict do nothing", id=e["id"])
    if e["kind"] in ("analyze", "resume", "speech"):
        state = ("FAILED" if terminal else "RETRYING") if error else "SUCCEEDED"
        s.run(
            "update ai_runs set state=:st,error=:err,usage=cast(:usage as jsonb) where event=:id and attempt=:n",
            id=e["id"],
            n=e["attempts"],
            st=state,
            err=error,
            usage=json.dumps(usage),
        )
        if error and e["kind"] in ("analyze", "resume"):
            updated = s.one(
                """update grievances set processing_status=:p,status=case when :terminal and status='UNDER_REVIEW' then 'TRIAGE' else status end
            where org=:o and id=:g and version=:v returning id""",
                o=e["org"],
                g=e["gid"],
                p="MANUAL_REQUIRED" if terminal else "RETRYING",
                v=e["payload"]["version"],
                terminal=terminal,
            )
            if updated and terminal:
                emit(s, e["org"], e["gid"], "notify", role="reviewer", message="MANUAL_REQUIRED")


@app.task(name="civic.deliver")
def deliver(eid):
    with db.begin() as s:
        event = claim(s, eid)
        if not event:
            return
        if event["kind"] == "notify":
            notify(s, event)
            finish(s, event, [])
            return
    log.info(
        "claimed",
        event_id=str(eid),
        gid=str(event["gid"]),
        attempt=event["attempts"],
        kind=event["kind"],
    )
    usage = []
    error = None
    try:
        if event["attempts"] > 3:
            raise TimeoutError()
        if event["kind"] == "email":
            from app.modules.mail import mail

            mail(event)
        elif event["kind"] == "speech":
            from app.modules.media import transcribe

            transcribe(event, usage)
        else:
            process(event, usage)
    except Exception as exc:  # noqa: BLE001 - final failure boundary records a safe error code
        error = type(exc).__name__
        log.warning("processing failed", event_id=str(eid), gid=str(event["gid"]), error=error)
    with db.begin() as s:
        finish(s, event, usage, error)


if __name__ == "__main__":
    from sqlalchemy.exc import SQLAlchemyError

    while True:
        try:
            publish()
        except SQLAlchemyError:
            log.warning("outbox database unavailable")
        time.sleep(3)
