import json
import time

import structlog
from celery import Celery
from celery.signals import worker_process_init
from kombu.exceptions import OperationalError

from app.ai.graph import process
from app.ai.telemetry import span
from app.core.database import db, engine, settings
from app.core.metrics import begin
from app.modules.common import audit, emit
from app.modules.silence import remind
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
        "deadlines": {
            "task": "civic.scan",
            "schedule": settings.scan_seconds,
            "options": {"queue": "maintenance"},
        },
        # Extension 05. A demo with a short wait checks as often as the deadline scan.
        "reminders": {
            "task": "civic.remind",
            "schedule": max(settings.scan_seconds, min(settings.reminder_seconds // 4, 900)),
            "options": {"queue": "maintenance"},
        },
        "whatsapp_purge": {
            "task": "civic.whatsapp_purge",
            "schedule": 86400,
            "options": {"queue": "maintenance"},
        },
    },
)
app.task(name="civic.scan")(scan)
app.task(name="civic.remind")(remind)


@worker_process_init.connect
def own_connections(**_):
    """A forked worker must open its own connections and leave those of its parent alone."""
    engine.dispose(close=False)


def publish():
    with db.begin() as s:
        events = s.rows("""update outbox_events set lease=null,next_at=now()+interval '30 seconds' where id in
        (select id from outbox_events where not done and next_at<=now() order by next_at limit 30 for update skip locked) returning id,kind""")
    sent = []
    for e in events:
        try:
            deliver.apply_async(
                args=[str(e["id"])],
                task_id=str(e["id"]),
                queue="notifications"
                if e["kind"] in ("notify", "email", "whatsapp", "simulated_delivery")
                else "ai",
                retry=False,
                headers={"queued": time.time()},
            )
            sent.append(e["id"])
        except (OperationalError, OSError):
            log.warning("broker unavailable", event_id=str(e["id"]))
            break
    if sent:
        with db.begin() as s:
            s.run("update outbox_events set published=now() where id=any(:ids)", ids=sent)


def notify(s, e):
    from app.modules.templates import simulate

    p = e["payload"]
    row = s.one(
        "select restricted,identity_hidden,language,intake->>'language' detected from grievances where org=:o and id=:i for share",
        o=e["org"],
        i=e["gid"],
    )
    language = row["detected"] if row["language"] == "auto" else row["language"]
    recipients = s.rows(
        """insert into notifications(org,uid,event,gid,message,simulated)
    select m.org,m.uid,:id,:g,:message,case when not g.restricted and not g.identity_hidden then cast(:preview as jsonb) end from organization_memberships m join grievances g on m.org=g.org and g.id=:g
    where m.org=:o and active and (m.uid=:recipient or m.role=:role)
    and (g.citizen=m.uid or ((not g.restricted or m.restricted) and (m.role='reviewer' or g.officer=m.uid or (m.role='officer' and :message in ('FORMER_REOPENED','TASK_ASSIGNED','TASK_READY','TASK_LOOP','OVERDUE')))))
    on conflict do nothing returning uid""",
        o=e["org"],
        id=e["id"],
        g=e["gid"],
        message=p["message"],
        preview=json.dumps(simulate(p["message"], language)),
        recipient=p.get("recipient"),
        role=p.get("role"),
    )

    # Private cases never leave by e-mail or the demo gateway. WhatsApp sends its own masked line.
    private = row["restricted"] or row["identity_hidden"]
    for r in [] if private else recipients:
        if settings.simulation_gateway:
            for channel in ("email", "whatsapp"):
                emit(
                    s,
                    e["org"],
                    e["gid"],
                    "simulated_delivery",
                    notification=e["id"],
                    uid=r["uid"],
                    channel=channel,
                )
        if settings.smtp_host:
            emit(s, e["org"], e["gid"], "email", uid=r["uid"])
    if settings.whatsapp_enabled:
        # Only the citizen who filed the case, and only if they wrote to us on WhatsApp.
        target = s.one(
            """select g.citizen uid from grievances g join whatsapp_sessions w on w.org=g.org and w.uid=g.citizen
            where g.org=:o and g.id=:g and not w.opted_out and starts_with(w.wa_id,'whatsapp:') limit 1""",
            o=e["org"],
            g=e["gid"],
        )
        if target and any(r["uid"] == target["uid"] for r in recipients):
            emit(s, e["org"], e["gid"], "whatsapp", uid=str(target["uid"]), message=p["message"])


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
    if event["kind"] in ("analyze", "resume", "speech", "learn"):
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
        delay=65 if e["kind"] == "learn" else 5 * 2 ** min(e["attempts"], 5),
    ):
        return
    if error and e["kind"] in ("analyze", "resume"):
        audit(
            s,
            e["org"],
            e["gid"],
            "workflow.failure",
            outcome="manual" if terminal else "retry",
            reason=error,
            attempt=e["attempts"],
            review=e["payload"].get("review"),
        )
    if e["kind"] == "department":
        audit(
            s,
            e["org"],
            e["gid"],
            "department_delivery",
            trace=e["payload"]["delivery"]["trace"],
            outcome=error or "received",
            attempt=e["attempts"],
        )
    if not error:
        s.run("insert into processed_actions values(:id) on conflict do nothing", id=e["id"])
    if e["kind"] in ("analyze", "resume", "speech", "learn"):
        state = ("FAILED" if terminal else "RETRYING") if error else "SUCCEEDED"
        s.run(
            "update ai_runs set state=:st,error=:err,usage=cast(:usage as jsonb) where event=:id and attempt=:n",
            id=e["id"],
            n=e["attempts"],
            st=state,
            err=error,
            usage=json.dumps(usage),
        )
        if (
            error
            and terminal
            and e["kind"] == "learn"
            and s.one(
                "UPDATE learned_cases SET state='failed',updated=now() WHERE event=:e AND state='queued' RETURNING gid",
                e=e["id"],
            )
        ):
            audit(
                s,
                e["org"],
                e["gid"],
                "learning.failed",
                agent="memory",
                reason=error,
                outcome="failed",
            )
        if error and e["kind"] in ("analyze", "resume"):
            keep_in_review = bool(terminal and e["kind"] == "resume")
            updated = s.one(
                """update grievances set processing_status=:p,
                status=case when :terminal and status='UNDER_REVIEW' and not :keep then 'TRIAGE' else status end
            where org=:o and id=:g and version=:v returning id, status""",
                o=e["org"],
                g=e["gid"],
                p="MANUAL_REQUIRED" if terminal else "RETRYING",
                v=e["payload"]["version"],
                terminal=terminal,
                keep=keep_in_review,
            )
            if updated and keep_in_review and updated["status"] == "UNDER_REVIEW":
                # B11: keep failed resume visible in /reviews in the same transaction.
                prior = s.one(
                    "select proposal, evidence from human_reviews where org=:o and id=:r",
                    o=e["org"],
                    r=e["payload"].get("review"),
                )
                prior_ev = (
                    prior["evidence"] if prior and isinstance(prior["evidence"], dict) else {}
                )
                s.run(
                    """insert into human_reviews(org,gid,case_version,proposal,reason,evidence)
                    values(:o,:g,:v,cast(:p as jsonb),:reason,cast(:ev as jsonb))
                    on conflict do nothing""",
                    o=e["org"],
                    g=e["gid"],
                    v=e["payload"]["version"],
                    p=json.dumps(prior["proposal"]) if prior else "null",
                    reason=f"Resume failed ({error}); manual review required",
                    ev=json.dumps(prior_ev, default=str),
                )
            if updated and terminal:
                emit(s, e["org"], e["gid"], "notify", role="reviewer", message="MANUAL_REQUIRED")


@app.task(name="civic.deliver")
def deliver(eid):
    work = begin()
    queued = getattr(deliver.request, "queued", None)
    waited = round(1000 * (time.time() - queued)) if queued else None
    with db.begin() as s:
        event = claim(s, eid)
        if not event:
            return
        if event["kind"] == "notify":
            trace_id = s.one(
                "select trace_id from grievances where org=:o and id=:i",
                o=event["org"],
                i=event["gid"],
            )["trace_id"]
            with span(trace_id, "notifications"):
                notify(s, event)
            finish(s, event, [])
            log.info(
                "attempt finished",
                event_id=str(eid),
                kind="notify",
                attempt=event["attempts"],
                queue_ms=waited,
                outcome="done",
                **work.fields(),
            )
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
        if event["kind"] == "department":
            from app.modules.dispatch import dispatch

            dispatch(event)
        elif event["kind"] == "simulated_delivery":
            from app.modules.dispatch import simulate_delivery

            simulate_delivery(event)
        elif event["kind"] == "email":
            from app.modules.mail import mail

            mail(event)
        elif event["kind"] == "whatsapp":
            from app.modules.whatsapp_flow import send_whatsapp_update

            send_whatsapp_update(event)
        elif event["kind"] == "learn":
            from app.ai.learning import learn

            learn(event, usage)
        elif event["kind"] == "speech":
            from app.modules.media import transcribe

            with span(event["id"], "speech") as fields:
                transcribe(event, usage)
                fields.update(attempt=event["attempts"])
        else:
            process(event, usage)
    except Exception as exc:  # noqa: BLE001 - final failure boundary records a safe error code
        error = type(exc).__name__
        log.warning("processing failed", event_id=str(eid), gid=str(event["gid"]), error=error)
    with db.begin() as s:
        finish(s, event, usage, error)
    log.info(
        "attempt finished",
        event_id=str(eid),
        kind=event["kind"],
        attempt=event["attempts"],
        queue_ms=waited,
        outcome="done" if not error else "failed" if event["attempts"] >= 3 else "retry",
        error=error,
        **work.fields(),
        provider_attempts=[
            {key: item.get(key) for key in ("provider", "status", "error", "ms")} for item in usage
        ],
    )


@app.task(name="civic.whatsapp_inbound", bind=True, max_retries=4)
def process_whatsapp_message(self, payload):
    """One inbound WhatsApp message. The claim row makes a redelivered message harmless."""
    from sqlalchemy.exc import SQLAlchemyError

    from app.modules.whatsapp_flow import handle_inbound_message

    try:
        outcome = handle_inbound_message(payload)
    except SQLAlchemyError as exc:
        raise self.retry(countdown=30, exc=exc) from None
    if outcome == "busy":
        # Another worker holds this message. Come back in case that worker died.
        raise self.retry(countdown=60)


@app.task(name="civic.whatsapp_purge")
def purge_whatsapp_messages():
    """Message ids are only needed while Twilio may still redeliver them."""
    with db.begin() as s:
        s.run("delete from whatsapp_processed_messages where created < now() - interval '7 days'")


if __name__ == "__main__":
    from sqlalchemy.exc import SQLAlchemyError

    while True:
        try:
            publish()
        except SQLAlchemyError:
            log.warning("outbox database unavailable")
        except Exception as exc:  # noqa: BLE001 - the publisher must outlive one bad pass
            log.error("outbox publish failed", error=type(exc).__name__)
        time.sleep(3)
