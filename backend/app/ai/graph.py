import json
from typing import TypedDict

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg.rows import dict_row

from app.ai import guard, providers
from app.ai.agents import (
    ActionExecution,
    CaseMemory,
    Context,
    DecisionPolicy,
    DuplicateIntelligence,
    Evidence,
    Forecast,
    Plan,
    PredictiveIntelligence,
)
from app.ai.telemetry import span
from app.catalog import rules
from app.core.database import db, settings
from app.modules.common import mask, sensitive
from app.modules.confidence import blend, neighbours
from app.modules.registry import effective, rule


class State(TypedDict, total=False):
    thread: str
    category: str
    priority: str
    restricted: bool
    # Stop for a person without marking the case private.
    hold: bool
    reason: str
    vector: list[float]
    model: str
    proposal: dict
    evidence: dict
    estimate: dict
    outcome: str
    plan: dict


def checkpoint():
    return psycopg.connect(
        settings.database_url,
        autocommit=True,
        prepare_threshold=None,
        row_factory=dict_row,
        options="-c search_path=civic -c statement_timeout=10000",
        connect_timeout=5,
    )


STEPS = ["understand", "memory", "duplicates", "policy", "predict", "authorize", "gate"]


def observation(name, state, result, final):
    """Describe one finished step. The telemetry module decides what may leave."""
    e = state.get("evidence", {}) if name == "gate" else result.get("evidence", {})
    plan = result.get("plan", {})
    restricted = bool(state.get("restricted") or result.get("restricted"))
    reason = final if name == "gate" else plan.get("reason") or result.get("reason")
    history = e.get("history", []) if name == "memory" else []
    fields = {
        "result": result.get("outcome", "ok"),
        "reason": reason,
        "outcome": e.get("decision") if name == "duplicates" else result.get("outcome"),
        "confidence": e.get("confidence"),
        "agreement": (e.get("score") or {}).get("agree"),
        "combined": (e.get("score") or {}).get("total"),
        "threshold": settings.decision_threshold if e.get("score") else None,
        "review": result.get("outcome") == "review" if name == "gate" else bool(reason),
        "policy": e.get("policy"),
        "refs": [r["id"] for r in history],
        "similarity": max((r["similarity"] for r in history), default=None),
        "count": len(e.get("candidates", [])) if name == "duplicates" else None,
        "risk": result.get("estimate", {}).get("risk"),
    }
    if name == "gate":
        fields["handoff"] = "human" if fields["review"] else None
    else:
        stopped = restricted or state.get("hold") or result.get("hold")
        fields["handoff"] = "gate" if stopped else STEPS[STEPS.index(name) + 1]
    # A protected case never names its service in a trace.
    if not restricted and name != "understand":
        fields["policy_rule"] = state.get("category")
    if name in ("policy", "authorize"):
        route = plan.get("route") or result.get("proposal")
        fields["action"] = (
            "review" if reason or not route else "link" if route.get("incident") else "assign"
        )
    return fields


def workflow(event, usage):
    org, gid = event["org"], event["gid"]
    final = {}  # The reason behind the last action, for the trace only.

    with db() as s:
        correlation = s.one("select trace_id from grievances where org=:o and id=:i", o=org, i=gid)[
            "trace_id"
        ]

    def understand(state):
        with db() as s:
            g = s.one("select * from grievances where org=:o and id=:i", o=org, i=gid)
            if g["version"] != event["payload"]["version"] or g["status"] not in (
                "TRIAGE",
                "SUBMITTED",
            ):
                return {
                    "restricted": True,
                    "reason": "Stale request",
                    "evidence": {"thread": state["thread"]},
                }
            # A service confirmation also enters TRIAGE, without a free-text reply.
            answers = s.rows(
                "select note from status_history where org=:o and gid=:i and actor=:u and status='TRIAGE' and note<>'' order by id desc limit 4",
                o=org,
                i=gid,
                u=g["citizen"],
            )
            categories = [
                p["category"]
                for p in s.rows(
                    "select distinct category from policy_rules where org=:o limit 100", o=org
                )
            ]
            master = rules(s, org)
            cached = (
                s.one(
                    "select embedding::text vec,embedding_model from drafts where org=:o and gid=:g and id=:i and embedding is not null",
                    o=org,
                    g=gid,
                    i=correlation,
                )
                if g["intake"] and g["input_version"] == 1
                else None
            )
        evidence = {"thread": state["thread"], "input_version": g["input_version"]}
        text = g["original_text"] + " " + " ".join(a["note"] for a in answers)
        # The complaint carries on as normal. Only the order inside it is set aside.
        parts = [g["original_text"], *(a["note"] for a in answers)]
        found = [guard.injection(p) for p in parts]
        kinds = [k for k in guard.REASONS if any(k in f for f in found)]
        if kinds:
            evidence["instructions"] = kinds
            with db.begin() as s:
                guard.note(s, org, gid, kinds, "complaint")
        d = g["intake"]
        if d and d.get("category"):
            evidence.update(
                category=d["category"],
                language=d["language"],
                confidence=d["confidence"],
                classifier=d.get("classifier"),
                method=d["method"],
            )
        if g["restricted"] or g["identity_hidden"] or sensitive(text):
            if (
                d
                and not d["category"]
                and not (d["sensitive"] or d["identity_hidden"] or sensitive(text))
            ):
                return {
                    "restricted": True,
                    "reason": "Service unconfirmed. Ask the citizen to clarify the service.",
                    "evidence": evidence,
                }
            return {"restricted": True, "reason": "Restricted intake", "evidence": evidence}
        if master:
            known = master.get(d["category"]) if d else None
            if not known or d["revision"] != known["revision"]:
                # An unknown service may be a protected one, so it stays private. A
                # known, unprotected service with a stale revision only needs a person.
                private = not known or known["identity_hiding"] or known["sensitive"]
                return {
                    "restricted" if private else "hold": True,
                    "reason": "Unconfirmed or outdated master",
                    "evidence": evidence,
                }
            m = master[d["category"]]
            if m["identity_hiding"] or m["sensitive"]:
                return {"restricted": True, "reason": "Protected policy", "evidence": evidence}
            from app.ai.intake import DUMPED_WASTE, clean, named

            summary = clean(text)[:600] or "Unknown"
            # The curated descriptions are English. Keep the original Marathi
            # in evidence and add a translation only to the retrieval query.
            summary_for_search = summary
            if (
                d["method"] == "local"
                and d["category"] == "C007"
                and (match := DUMPED_WASTE.search(summary))
            ):
                translation = (
                    "Litter is accumulating."
                    if match["accumulated"]
                    else "Garbage has been dumped."
                )
                summary_for_search = f"{translation} {summary}"
            elif d["method"] == "local" and named(summary, m["subcategory"]):
                # Marathi or Hindi in Latin letters: lead the query with the service it means.
                summary_for_search = f"{m['subcategory']}. {summary}"
            result = providers.Analysis(
                language=d["language"],
                summary=summary,
                category=d["category"],
                severity="URGENT" if m["default_priority"] == "CRITICAL" else m["default_priority"],
                sensitivity_flags=[],
                missing_fields=d["missing"],
                uncertain=bool(answers)
                or d["conflict"]
                or d["confidence"] < settings.match_threshold,
            )
        else:
            with span(correlation, "classification", usage):
                result = providers.analyze(mask(text), categories, usage)
                summary_for_search = result.summary
                evidence.update(
                    classifier=usage[-1]["model"] if usage else None,
                    confidence=result.confidence,
                    method="provider",
                )
        if result.sensitivity_flags or sensitive(result.summary) or result.category == "SENSITIVE":
            return {"restricted": True, "reason": "Sensitivity flag", "evidence": evidence}
        evidence.update(
            language=result.language,
            summary=mask(result.summary),
            category=result.category,
            severity=result.severity,
        )
        reason = ""
        if (
            result.missing_fields
            or result.uncertain
            or result.severity not in ("LOW", "MEDIUM")
            or result.language == "unknown"
        ):
            reason = "Unclear, missing facts or elevated severity"
        elif kinds and not master:
            # Here a model chose the category from this text, so a person confirms it.
            reason = "Complaint contains an instruction to the system"
        model = providers.space()
        primary_cache = cached and cached["embedding_model"] == model
        try:
            with span(correlation, "embedding", usage) as measurement:
                vector = (
                    json.loads(cached["vec"])
                    if primary_cache
                    else providers.embed(mask(summary_for_search), usage)
                )
                if primary_cache:
                    measurement["result"] = "reused"
        except providers.Unavailable:
            from app.ai.embedding_backup import recover

            try:
                if not master:
                    raise providers.Unavailable("No catalog")
                with span(correlation, "embedding", usage) as measurement:
                    vector, model = recover(
                        org, d["revision"], mask(summary_for_search), usage, cached
                    )
                    measurement["result"] = "reused" if model == providers.space() else "ok"
                    measurement["model"] = (
                        settings.embedding_model
                        if model == providers.space()
                        else settings.local_embedding_model
                    )
            except providers.Unavailable:
                vector = []
                reason = reason or "Semantic lookup unavailable"
        return {
            "reason": reason,
            "evidence": evidence,
            "category": result.category,
            "priority": result.severity,
            "vector": vector,
            "model": model,
        }

    def context(state):
        return Context(
            org=org,
            gid=gid,
            category=state["category"],
            trace=correlation,
            vector=state.get("vector", []),
            model=state.get("model", ""),
            summary=state["evidence"].get("summary", ""),
        )

    def memory(state):
        c = context(state)
        with db.begin() as s:
            p = effective(
                s,
                org,
                c.category,
                s.one("select * from grievances where org=:o and id=:i", o=org, i=gid),
            )
            master = rules(s, org)
            if not p or not p["active"] or p["restricted"] or (master and c.category not in master):
                # A known, unrestricted policy that was only retired needs a person,
                # not a private case. Anything unknown stays private.
                private = not p or p["restricted"] or (master and c.category not in master)
                return {
                    "restricted" if private else "hold": True,
                    "reason": "Unknown or restricted policy",
                }
            observed = CaseMemory().run(s, c, bool(master))
            if master:
                near = neighbours(
                    s, org, master[c.category]["revision"], c.category, c.vector, c.model
                )
                observed.score = blend(state["evidence"].get("confidence"), near["agree"])
            for row in observed.withheld:
                guard.note(s, org, gid, row["kinds"], "retrieved", row["id"])
            return {
                "evidence": dict(
                    state["evidence"],
                    **observed.model_dump(),
                    policy=p["version"],
                    department=p["department"],
                )
            }

    def duplicate(state):
        c = context(state)
        with db() as s:
            g = s.one("select * from grievances where org=:o and id=:i", o=org, i=gid)
            p = rule(s, org, c.category)
            match = DuplicateIntelligence().run(s, c, g, p)
        return {
            "evidence": dict(
                state["evidence"], candidates=match.candidates, decision=match.decision
            )
        }

    def policy(state):
        c = context(state)
        with db() as s:
            g = s.one("select * from grievances where org=:o and id=:i", o=org, i=gid)
            p = effective(s, org, c.category, g)
            plan = DecisionPolicy().plan(
                s,
                c,
                state["priority"],
                p,
                rules(s, org),
                g["intake"],
                Evidence(**state["evidence"]),
                state["reason"],
            )
        return {"plan": plan.model_dump(mode="json")}

    def predict(state):
        plan = Plan.model_validate(state["plan"])
        if not plan.route:
            return {}
        with db() as s:
            return {
                "estimate": PredictiveIntelligence()
                .forecast(s, context(state), plan)
                .model_dump(exclude_none=True)
            }

    def authorize(state):
        plan = DecisionPolicy().finalize(
            Plan.model_validate(state["plan"]),
            Forecast(**state["estimate"]) if state.get("estimate") else None,
        )
        return {
            "evidence": dict(
                state["evidence"], forecast=state.get("estimate"), priority=plan.priority
            ),
            "reason": plan.reason,
            "proposal": plan.route.model_dump(mode="json") if plan.route else None,
        }

    def gate(state):
        with db.begin() as s:
            result = ActionExecution().run(s, event, state)
            final["reason"] = result.reason
            return {"outcome": result.outcome}

    def wait_review(state):
        with span(correlation, "review.wait") as metadata:
            metadata["review"] = True
        interrupt({"reason": state.get("reason", "review")})
        with span(correlation, "review.resume") as metadata:
            metadata["result"] = "resumed"
        return {}

    def observed(name, node):
        def invoke(state):
            with span(correlation, name) as metadata:
                result = node(state)
                metadata.update(observation(name, state, result, final.get("reason")))
                return result

        return invoke

    graph = StateGraph(State)
    for name, node in [
        ("understand", understand),
        ("memory", memory),
        ("duplicates", duplicate),
        ("policy", policy),
        ("predict", predict),
        ("authorize", authorize),
        ("gate", gate),
        ("human", wait_review),
    ]:
        graph.add_node(name, observed(name, node) if name != "human" else node)
    graph.add_edge(START, "understand")
    graph.add_conditional_edges(
        "understand", lambda st: "gate" if st.get("restricted") or st.get("hold") else "memory"
    )
    graph.add_conditional_edges(
        "memory", lambda st: "gate" if st.get("restricted") or st.get("hold") else "duplicates"
    )
    graph.add_edge("duplicates", "policy")
    graph.add_edge("policy", "predict")
    graph.add_edge("predict", "authorize")
    graph.add_edge("authorize", "gate")
    graph.add_conditional_edges("gate", lambda st: "human" if st["outcome"] == "review" else END)
    graph.add_edge("human", "gate")
    return graph


def process(event, usage):
    thread = event["payload"].get("thread") or f"{event['org']}:{event['gid']}:{event['id']}"
    config = {"configurable": {"thread_id": thread}, "recursion_limit": 15}
    with checkpoint() as conn:
        graph = workflow(event, usage).compile(checkpointer=PostgresSaver(conn))
        saved = graph.get_state(config)
        if event["kind"] == "resume" and not saved.interrupts and saved.next == ("human",):
            # A crash can happen between committing the review and recording the interrupt.
            graph.invoke(None, config, durability="sync")
            saved = graph.get_state(config)
        if saved.interrupts:
            if event["kind"] != "resume":
                return
            value = Command(resume=event["payload"]["review"])
        elif saved.next:
            value = None
        elif saved.values:
            return
        else:
            if event["kind"] == "resume":
                raise ValueError("Missing checkpoint")
            value = {"thread": thread}
        graph.invoke(value, config, durability="sync")


if __name__ == "__main__":
    with checkpoint() as conn:
        PostgresSaver(conn).setup()
