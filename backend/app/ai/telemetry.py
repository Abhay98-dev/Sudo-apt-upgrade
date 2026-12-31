"""Emit only fixed codes, numbers and references, never raw state or exceptions.

A trace may be shown to people outside the team. Every value is therefore checked
against a closed list or a strict shape here, whatever a caller passes in.
"""

import math
import re
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from uuid import UUID

import structlog

from app.core.config import settings

# How the trace viewer draws each step. Anything else is a plain span.
KINDS = {
    "intake": "agent",
    "understand": "agent",
    "memory": "retriever",
    "duplicates": "agent",
    "policy": "agent",
    "predict": "agent",
    "authorize": "guardrail",
    "gate": "tool",
    "monitor": "agent",
    "category.search": "retriever",
    "classification": "generation",
    "draft.classification": "generation",
    "speech": "generation",
    "embedding": "embedding",
    "memory.learn": "embedding",
    "department.http": "tool",
    "notifications": "tool",
}

# The application writes these sentences itself. A sentence missing here leaves as
# "other". The three protected ones share a code, so a trace does not say which.
REASONS = {
    "Stale request": "stale",
    "Already processed or stale": "stale",
    "Service unconfirmed. Ask the citizen to clarify the service.": "service_unconfirmed",
    "Restricted intake": "protected",
    "Protected policy": "protected",
    "Sensitivity flag": "protected",
    "Unknown or restricted policy": "policy_unavailable",
    "Unknown or disabled policy": "policy_unavailable",
    "Unconfirmed or outdated master": "catalog_outdated",
    "Unclear, missing facts or elevated severity": "unclear_or_severe",
    "Complaint contains an instruction to the system": "instruction_in_text",
    "Semantic lookup unavailable": "search_unavailable",
    "Jurisdiction or category requires verification": "jurisdiction",
    "Public impact needs review": "public_impact",
    "Policy or severity requires review": "policy_review",
    "Insufficient historical support": "no_precedent",
    "Combined confidence is too low": "low_confidence",
    "Possible duplicate": "possible_duplicate",
    "No available officer": "no_officer",
    "No eligible officer": "no_officer",
    "Predicted delay and near-capacity officer": "delay_risk",
    "Automatic assignment disabled": "automation_off",
    "Reviewer access changed": "reviewer_changed",
    "Validated route and capacity": "route_validated",
    "Verified information from authorized status lookup": "status_verified",
    "Reviewed decision revalidated": "review_applied",
}

OUTCOMES = {
    "stale": "stale",
    "assigned": "assigned",
    "review": "review",
    "manual": "manual",
    "clarification": "clarification",
    "resolution_proposed": "resolution_proposed",
    "separate": "separate",
    "ambiguous · review": "ambiguous",
    "likely · verify asset": "likely_duplicate",
}


def same(*values):
    return {value: value for value in values}


CODES = {
    "result": OUTCOMES
    | same("ok", "unavailable", "reused", "superseded", "resumed", "suppressed")
    | same("approve", "modify", "reject", "clarify", "watch", "warned", "previously warned"),
    "reason": REASONS,
    "outcome": OUTCOMES,
    "action": same("assign", "link", "review"),
    "handoff": same("memory", "duplicates", "policy", "predict", "authorize", "gate", "human"),
    "language": same("en", "hi", "mr", "mixed", "unknown"),
    "provider": same("gemini", "fallback", "embedding", "local_embedding", "speech"),
    "risk": {"high": "high", "lower": "lower", "insufficient data": "insufficient_data"},
}
COUNTS = {"missing", "count", "agreement", "tokens", "policy", "attempt", "ms"}
SCORES = {"confidence", "similarity", "combined", "threshold"}
UID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
CASE = re.compile(rf"GRV-[0-9]{{1,9}}|(?:LOCAL-)?{UID}")
RULE = re.compile(r"C[0-9]{3}")


def number(value, kinds):
    return isinstance(value, kinds) and not isinstance(value, bool) and math.isfinite(value)


def safe(key, value):
    """Return the exportable form of one field, or None to leave it out."""
    if value is None or value == "":
        return None
    if key in CODES:
        return CODES[key].get(value, "other") if isinstance(value, str) else "other"
    if key in COUNTS:
        return value if number(value, int) else None
    if key in SCORES:
        return round(float(value), 4) if number(value, (int, float)) else None
    if key == "review":
        return value if isinstance(value, bool) else None
    if key == "model":
        known = {
            settings.gemini_model,
            settings.gemini_backup_model,
            settings.embedding_model,
            settings.local_embedding_model,
            settings.fallback_ai_model,
            settings.speech_model,
        }
        return value if isinstance(value, str) and value in known else "other"
    if key == "policy_rule":
        return value if isinstance(value, str) and RULE.fullmatch(value) else "other"
    if key == "refs" and isinstance(value, list):
        return [r for r in value if isinstance(r, str) and CASE.fullmatch(r)] or None
    return None


def calls(records):
    """Summarize the provider calls made inside one step."""
    if not records:
        return {}
    tokens = [r["tokens"] for r in records if number(r.get("tokens"), int)]
    return {
        "provider": records[-1].get("provider"),
        "model": records[-1].get("model"),
        "attempt": len(records),
        "tokens": sum(tokens) if tokens else None,
    }


@lru_cache
def client():
    from langfuse import Langfuse

    if not all(
        (settings.langfuse_public_key, settings.langfuse_secret_key, settings.langfuse_base_url)
    ):
        raise ValueError("Missing trace configuration")
    return Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_base_url,
        # A worker can be recycled soon after a task, so do not hold finished steps back.
        flush_interval=1,
    )


running = ContextVar("running_observation", default=None)


def begin(trace, name):
    kind = KINDS.get(name, "span")
    parent = running.get()
    # A step of another case never hangs under this one.
    if parent and parent[0] == trace:
        return parent[1].start_observation(name=name, as_type=kind)
    return client().start_observation(name=name, as_type=kind, trace_context={"trace_id": trace})


@contextmanager
def span(correlation, name, usage=None):
    """Record one step. Pass the usage list to measure provider calls made inside it."""
    fields = {}
    error = None
    observation = token = None
    start = len(usage) if usage is not None else 0
    if settings.langfuse_enabled:
        try:
            trace = UUID(str(correlation)).hex
            observation = begin(trace, name)
            token = running.set((trace, observation))
        except Exception as exc:  # noqa: BLE001
            structlog.get_logger().warning("telemetry unavailable", kind=type(exc).__name__)
    try:
        yield fields
        fields.setdefault("result", "ok")
    except Exception as exc:
        error = type(exc).__name__
        raise
    finally:
        if token is not None:
            running.reset(token)
        if observation is not None:
            try:
                fields.update(calls(usage[start:]) if usage is not None else {})
                output = {k: v for k, raw in fields.items() if (v := safe(k, raw)) is not None}
                if error:
                    output["error"] = error
                extra = {}
                if "model" in output:
                    extra["model"] = output["model"]
                if "tokens" in output:
                    extra["usage_details"] = {"total": output["tokens"]}
                observation.update(output=output, **extra)
                observation.end()
            except Exception as exc:  # noqa: BLE001
                structlog.get_logger().warning("trace export failed", kind=type(exc).__name__)
