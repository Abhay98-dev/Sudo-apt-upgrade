from typing import TypedDict

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg.rows import dict_row

from app.ai import providers
from app.ai.retrieval import search
from app.core.database import db, settings
from app.modules.common import mask, sensitive
from app.modules.registry import officers, rule
from app.modules.reviews import execute
from app.modules.routing import candidates
from app.modules.sla import estimate


class State(TypedDict, total=False):
    thread: str
    category: str
    priority: str
    restricted: bool
    reason: str
    vector: list[float]
    model: str
    proposal: dict
    evidence: dict
    estimate: dict
    outcome: str


def checkpoint():
    return psycopg.connect(
        settings.database_url,
        autocommit=True,
        prepare_threshold=None,
        row_factory=dict_row,
        options="-c search_path=civic -c statement_timeout=10000",
        connect_timeout=5,
    )


def workflow(event, usage):
    org, gid = event["org"], event["gid"]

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
            answers = s.rows(
                "select note from status_history where org=:o and gid=:i and actor=:u and status='TRIAGE' order by id desc limit 4",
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
        evidence = {"thread": state["thread"], "input_version": g["input_version"]}
        text = g["original_text"] + " " + " ".join(a["note"] for a in answers)
        if g["restricted"] or sensitive(text):
            return {"restricted": True, "reason": "Restricted intake", "evidence": evidence}
        result = providers.analyze(mask(text), categories, usage)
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
        try:
            vector = providers.embed(mask(result.summary), usage)
        except providers.Unavailable:
            vector = []
            reason = reason or "Semantic lookup unavailable"
        return {
            "reason": reason,
            "evidence": evidence,
            "category": result.category,
            "priority": result.severity,
            "vector": vector,
            "model": providers.space(),
        }

    def retrieve(state):
        with db() as s:
            c = state["category"]
            p = rule(s, org, c)
            if not p or not p["active"] or p["restricted"]:
                return {
                    "reason": "Unknown or restricted policy",
                    "restricted": bool(p and p["restricted"]),
                }
            g = s.one("select * from grievances where org=:o and id=:i", o=org, i=gid)
            evidence = dict(state["evidence"], policy=p["version"], department=p["department"])
            v = state["vector"]
            if v:
                evidence.update(search(s, org, c, v))
            matches = candidates(s, g, p, v, state["model"])
            evidence["candidates"] = [dict(r, id=str(r["id"])) for r in matches]
            reason = state["reason"]
            if matches:
                reason = "Possible duplicate"
            if p["review"] or not p["enabled"]:
                reason = reason or "Policy review"
            if not any(row["similarity"] > 0.65 for row in evidence.get("history", [])):
                reason = reason or "Insufficient historical support"
            return {"reason": reason, "evidence": evidence}

    def propose(state):
        e = state["evidence"]
        if "department" not in e:
            return {}
        with db() as s:
            eligible = [
                r
                for r in officers(s, org)
                if r["department"] == e["department"]
                and r["available"]
                and r["workload"] < r["capacity"]
            ]
            if not eligible or state["priority"] == "UNKNOWN":
                return {"reason": state["reason"] or "Officer or priority unavailable"}
            officer = eligible[0]
            proposal = {
                "category": state["category"],
                "priority": state["priority"],
                "officer": str(officer["uid"]),
                "policy_version": e["policy"],
            }
            return {
                "proposal": proposal,
                "estimate": estimate(
                    s,
                    org,
                    state["category"],
                    state["priority"],
                    officer["workload"] / officer["capacity"],
                ),
            }

    def gate(state):
        with db.begin() as s:
            return {"outcome": execute(s, event, state)}

    def wait_review(state):
        interrupt({"reason": state.get("reason", "review")})
        return {}

    graph = StateGraph(State)
    for name, node in [
        ("understand", understand),
        ("retrieve", retrieve),
        ("propose", propose),
        ("gate", gate),
        ("human", wait_review),
    ]:
        graph.add_node(name, node)
    graph.add_edge(START, "understand")
    graph.add_conditional_edges(
        "understand", lambda st: "gate" if st.get("restricted") else "retrieve"
    )
    graph.add_edge("retrieve", "propose")
    graph.add_edge("propose", "gate")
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
