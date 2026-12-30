"""Build revocable, advisory examples without exporting citizen or officer prose."""

import json
import re
from dataclasses import dataclass

from app.ai import providers
from app.ai.guard import injection
from app.ai.telemetry import span
from app.core.database import db, settings
from app.modules.common import audit, emit, read_master, sensitive

# Emit only fixed vocabulary, in canonical order. No arbitrary tokens, names,
# identifiers, dates, addresses, coordinates, attachments or quoted excerpts.
ISSUES = {
    "intermittent": r"irregular|intermittent|sporadic|अनियमित",
    "outage": r"outage|no supply|no water|बंद",
    "low pressure": r"low pressure|कम दबाव|कमी दाब",
    "leak": r"leak(?:ing|age)?|गळती|रिसाव",
    "overflow": r"overflow(?:ing)?|flood(?:ing|ed)?|जलभराव",
    "blockage": r"block(?:ed|age)|clogged|जाम",
    "broken": r"broken|damaged|टूटा|तुटलेला",
    "delay": r"delay(?:ed)?|late|देरी|विलंब",
    "recurring": r"again|repeated|recurring|बार बार|वारंवार",
    "night": r"night|midnight|रात|रात्री",
    "noise": r"noise|alarm|शोर|आवाज",
}
WORK = {
    "valve": r"valves?|व्हॉल्व",
    "pump": r"pumps?|पंप",
    "pipe": r"pipes?|pipeline|पाइप",
    "drain": r"drains?|नाली",
    "surface": r"surface|asphalt|डांबर",
    "inspection": r"inspected|inspection|checked|जांच|तपासणी",
    "repair": r"repaired|fixed|patched|दुरुस्ती|मरम्मत",
    "replacement": r"replaced|replacement|बदला|बदलले",
    "cleaning": r"cleaned|cleared|सफाई|साफ",
    "collection": r"collected|removed|उठाया",
    "restoration": r"restored|resumed|पूर्ववत|बहाल",
}


def tags(text, choices):
    return ", ".join(
        label
        for label, pattern in choices.items()
        if re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", text.casefold())
    )


@dataclass(frozen=True)
class Example:
    revision: str
    category: str
    description: str
    outcome: str
    hours: float


def eligible(s, org, gid):
    # The current resolution must be independently confirmed by the citizen.
    # For shared work only the primary report has an officer's resolution note.
    row = s.one(
        """
        SELECT g.original_text, g.category, m.revision, m.data,
          extract(epoch from (g.resolved-g.created))/3600 hours,
          r.note resolution, f.note feedback
        FROM grievances g JOIN feedback f ON f.org=g.org AND f.gid=g.id
        JOIN master m ON m.org=g.org AND m.code=g.category AND m.version=g.policy_version
        JOIN catalogs c ON c.org=m.org AND c.revision=m.revision AND c.active
        JOIN status_history r ON r.org=g.org AND r.gid=g.id AND r.status='RESOLVED'
           AND r.actor=g.officer AND r.created=g.resolved
        JOIN status_history h ON h.org=g.org AND h.gid=g.id AND h.status='CLOSED'
           AND h.actor=g.citizen AND h.id>r.id
        WHERE g.org=:o AND g.id=:g AND g.status='CLOSED' AND g.resolved>g.created
          AND g.officer<>g.citizen AND NOT g.restricted AND NOT g.identity_hidden
          AND f.resolution_version=g.version-1 AND f.score>=4
          AND length(trim(r.note))>=3 ORDER BY h.id DESC LIMIT 1""",
        o=org,
        g=gid,
    )
    if not row or row.data["sensitive"] or row.data["identity_hiding"]:
        return None
    if any(
        sensitive(t or "") or injection(t)
        for t in (row.original_text, row.resolution, row.feedback)
    ):
        return None
    label = row.data["category"] + " / " + row.data["subcategory"]
    detail = tags(row.original_text, ISSUES)
    work = tags(row.resolution, WORK)
    return Example(
        row.revision,
        row.category,
        label + (" · " + detail if detail else ""),
        "Citizen confirmed resolution" + (" · Officer note topics: " + work if work else ""),
        float(row.hours),
    )


def withdraw(s, org, gid):
    if s.one(
        """UPDATE learned_cases SET state='withdrawn',description=NULL,outcome=NULL,
            embedding=NULL,hours=NULL,updated=now() WHERE org=:o AND gid=:g AND state<>'withdrawn'
            RETURNING ref""",
        o=org,
        g=gid,
    ):
        audit(
            s,
            org,
            gid,
            "learning.withdrawn",
            agent="memory",
            reason="Eligibility changed",
            outcome="withdrawn",
        )


def reconcile(s, g):
    """Run under the grievance row lock, in the citizen's action transaction."""
    org, gid = g["org"], g["id"]
    if g["status"] != "CLOSED":
        return withdraw(s, org, gid)
    example = eligible(s, org, gid)
    if not example:
        return withdraw(s, org, gid)
    if not settings.ai_enabled or not settings.learn_from_closures:
        return
    model = providers.space()
    if s.one(
        """SELECT 1 FROM learned_cases WHERE org=:o AND gid=:g AND state IN ('ready','queued')
              AND closure_version=:v AND revision=:r AND model=:m""",
        o=org,
        g=gid,
        v=g["version"],
        r=example.revision,
        m=model,
    ):
        return
    event = emit(s, org, gid, "learn", version=g["version"])
    s.run(
        """INSERT INTO learned_cases(org,gid,revision,category,closure_version,event,state,model)
           VALUES(:o,:g,:r,:c,:v,:e,'queued',:m)
           ON CONFLICT(org,gid) DO UPDATE SET ref=excluded.ref,revision=excluded.revision,
           category=excluded.category,closure_version=excluded.closure_version,event=excluded.event,
           state='queued',model=excluded.model,description=NULL,outcome=NULL,hours=NULL,embedding=NULL,updated=now()""",
        o=org,
        g=gid,
        r=example.revision,
        c=example.category,
        v=g["version"],
        e=event,
        m=model,
    )
    audit(
        s,
        org,
        gid,
        "learning.queued",
        agent="memory",
        reason="Confirmed closure and positive feedback",
        outcome="queued",
    )


def snapshot(s, event):
    org, gid = event["org"], event["gid"]
    live = s.one(
        """SELECT 1 FROM outbox_events WHERE id=:e AND org=:o AND gid=:g AND kind='learn'
           AND lease=:l AND NOT done AND next_at>now() FOR UPDATE""",
        e=event["id"],
        o=org,
        g=gid,
        l=event["lease"],
    )
    if not live:
        return None
    g = s.one(
        "SELECT version,trace_id FROM grievances WHERE org=:o AND id=:g FOR UPDATE", o=org, g=gid
    )
    if not s.one(
        """SELECT 1 FROM learned_cases WHERE org=:o AND gid=:g AND event=:e
                   AND state='queued' AND closure_version=:v FOR UPDATE""",
        o=org,
        g=gid,
        e=event["id"],
        v=g.version,
    ):
        return None
    read_master(s, org)
    example = eligible(s, org, gid)
    if (
        not settings.ai_enabled
        or not settings.learn_from_closures
        or not example
        or not s.one(
            "SELECT 1 FROM learned_cases WHERE event=:e AND revision=:r AND model=:m",
            e=event["id"],
            r=example.revision,
            m=providers.space(),
        )
    ):
        withdraw(s, org, gid)
        return None
    return g.trace_id, example


def learn(event, usage):
    # Release every database lock before the external call. A dispute or
    # feedback change can invalidate this event while the provider is running.
    with db.begin() as s:
        before = snapshot(s, event)
        if not before:
            return
        trace, example = before
        cached = s.one(
            """SELECT embedding::text AS vec FROM learned_cases
            WHERE org=:o AND revision=:r AND category=:c AND model=:m AND state='ready'
            AND description=:d LIMIT 1""",
            o=event["org"],
            r=example.revision,
            c=example.category,
            m=providers.space(),
            d=example.description,
        )
    with span(trace, "memory.learn", usage) as metadata:
        if cached:
            vector = json.loads(cached.vec)
            metadata["result"] = "reused"
        else:
            vector = providers.embed(example.description, usage)
        with db.begin() as s:
            if snapshot(s, event) != before:
                metadata["result"] = "superseded"
                return
            s.run(
                """UPDATE learned_cases SET state='ready',updated=now(),description=:d,
                outcome=:outcome,hours=:hours,embedding=cast(:vec as vector) WHERE event=:e""",
                e=event["id"],
                d=example.description,
                outcome=example.outcome,
                hours=example.hours,
                vec=str(vector),
            )
            audit(
                s,
                event["org"],
                event["gid"],
                "learning.indexed",
                agent="memory",
                model=providers.space(),
                reason="Revalidated citizen-confirmed resolution",
                outcome="indexed",
            )
            metadata["count"] = 1
