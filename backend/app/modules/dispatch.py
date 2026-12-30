"""Mock departmental integration. CSV channel IDs are opaque data.

Settings only accept a loopback address or an approved HTTPS host as DISPATCH_URL.
"""

import json
import secrets
import ssl
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Header

from app.ai.telemetry import span
from app.core.auth import DB, User
from app.core.database import db, settings
from app.core.metrics import spent
from app.modules.common import audit, check
from app.modules.schemas import Input

router = APIRouter()


class Delivery(Input):
    trace: UUID
    channel: str
    kind: Literal[
        "WORK_ORDER_CREATED", "GRIEVANCE_ESCALATED", "GRIEVANCE_RESOLVED", "GRIEVANCE_REOPENED"
    ]
    department: str


class Receipt(Input):
    id: UUID
    accepted: Literal[True]


def schedule(s, g, kind, level=None):
    from app.catalog import rules

    m = rules(s, g["org"]).get(g["category"])
    if (
        not m
        or g["restricted"]
        or g["identity_hidden"]
        or m["identity_hiding"]
        or m["sensitive"]
        or m["version"] != g["policy_version"]
    ):
        return
    from app.modules.policy import for_case

    live = for_case(m, g)
    payload = Delivery(
        trace=g["trace_id"],
        channel=live["channel"],
        department=live["department_id"],
        kind=kind,
    )
    # Share delivery across linked citizens, but keep each inbox and timeline independent.
    subject = g["incident"] or g["id"]
    cycle = str(g["due"]) if g["due"] else str(g["version"])
    key = f"{subject}:{cycle}:{kind}:{level}"
    if not s.one(
        """insert into outbox_events(org,gid,kind,payload,dispatch_key)
        values(:o,:i,'department',cast(:p as jsonb),:key) on conflict do nothing returning id""",
        o=g["org"],
        i=g["id"],
        key=key,
        p=json.dumps({"delivery": payload.model_dump(mode="json")}),
    ):
        return
    audit(s, g["org"], g["id"], kind, outcome="queued", trace=g["trace_id"])


@router.post("/mock-api/work-orders")
def receive(s: DB, body: Delivery, authorization: str = Header(), idempotency_key: UUID = Header()):  # noqa: B008
    check(
        len(settings.mock_token) >= 24
        and secrets.compare_digest(
            authorization.encode(), ("Bearer " + settings.mock_token).encode()
        ),
        "Not authorized",
        403,
    )
    data = body.model_dump(mode="json")
    event = s.one(
        """select payload from outbox_events e join grievances g on g.org=e.org and e.gid=g.id
        where e.id=:id and e.kind='department' and not g.restricted and not g.identity_hidden and
        (not e.done or exists(select 1 from mock_receipts r where r.id=e.id)) for share of g""",
        id=idempotency_key,
    )
    check(event and event["payload"]["delivery"] == data, "Unexpected delivery")
    s.run(
        "insert into mock_receipts(id,body) values(:i,cast(:b as jsonb)) on conflict do nothing",
        i=idempotency_key,
        b=json.dumps(data),
    )
    s.commit()
    return Receipt(id=idempotency_key, accepted=True)


def department_client():
    """Ignore proxy and certificate variables of the machine: this client sends MOCK_TOKEN."""
    ca = settings.dispatch_ca_file
    return httpx.Client(
        verify=ssl.create_default_context(cafile=ca) if ca else True,
        trust_env=False,
        timeout=5,
        follow_redirects=False,
    )


def dispatch(event):
    data = Delivery.model_validate(event["payload"]["delivery"])
    with span(data.trace, "department.http") as trace:
        check(len(settings.mock_token) >= 24, "Mock receiver disabled", 503)
        with db() as s:
            g = s.one(
                "select * from grievances where org=:o and id=:i", o=event["org"], i=event["gid"]
            )
            from app.catalog import rules
            from app.modules.policy import for_case

            m = rules(s, g["org"]).get(g["category"])
            if m:
                live = for_case(m, g)
                check(
                    data.department == live["department_id"] and data.channel == live["channel"],
                    "Suppressed obsolete department dispatch",
                    409,
                )
            if g["restricted"] or g["identity_hidden"]:
                trace["result"] = "suppressed"
                check(False, "Suppressed restricted dispatch", 403)
        with department_client() as client, spent("external"):
            r = client.post(
                settings.dispatch_url,
                headers={
                    "Authorization": "Bearer " + settings.mock_token,
                    "Idempotency-Key": str(event["id"]),
                },
                json=data.model_dump(mode="json"),
            )
            r.raise_for_status()
            check(Receipt.model_validate(r.json()).id == event["id"], "Receipt mismatch")


@router.get("/api/v1/deliveries")
def deliveries(s: DB, user: User):
    user.require("admin", "reviewer")
    return s.rows(
        """select e.id,e.created,e.payload->'delivery' delivery,e.attempts,case when r.id is not null then 'received' when e.done then 'failed' else 'pending' end status
    from outbox_events e join grievances g on g.org=e.org and g.id=e.gid left join mock_receipts r on r.id=e.id
    where e.org=:o and e.kind='department' and not g.restricted and not g.identity_hidden order by e.created desc limit 50""",
        o=user.org,
    )
