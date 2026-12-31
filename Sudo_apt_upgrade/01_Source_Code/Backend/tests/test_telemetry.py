import ast
import json
from pathlib import Path
from uuid import uuid4

import pytest
from test_agents import confirm, draft, master, run  # noqa: F401

from app.ai import providers, telemetry
from app.core.database import db, settings

PRIVATE = "Asha Patil 9876543210 near the temple"


@pytest.fixture(autouse=True)
def models(monkeypatch):
    for name in ("gemini_model", "embedding_model", "fallback_ai_model", "speech_model"):
        monkeypatch.setattr(settings, name, "fixture-" + name.replace("_", "-"))


@pytest.fixture
def sink(monkeypatch):
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    sink = InMemorySpanExporter()
    sdk = Langfuse(
        public_key="pk-lf-" + uuid4().hex,
        secret_key="local-fixture",
        base_url="http://127.0.0.1:1",
        tracer_provider=TracerProvider(),
        span_exporter=sink,
    )
    monkeypatch.setattr(telemetry, "client", lambda: sdk)
    monkeypatch.setattr(settings, "langfuse_enabled", True)

    def read():
        sdk.flush()
        return sink.get_finished_spans()

    yield read
    sdk.shutdown()


def output(step):
    return json.loads(step.attributes["langfuse.observation.output"])


def named(steps, name):
    return [s for s in steps if s.name == name]


@pytest.mark.parametrize(
    "key",
    sorted(telemetry.CODES)
    + sorted(telemetry.COUNTS | telemetry.SCORES)
    + ["review", "model", "policy_rule", "refs", "text", "error"],
)
@pytest.mark.parametrize("value", [PRIVATE, [PRIVATE], {"id": PRIVATE}])
def test_no_field_carries_text(key, value):
    assert PRIVATE not in str(telemetry.safe(key, value))


def test_values_become_codes():
    safe = telemetry.safe
    assert safe("reason", "Possible duplicate") == "possible_duplicate"
    assert safe("reason", "Reviewer wrote something") == "other"
    assert safe("policy_rule", "C009") == "C009"
    assert safe("policy_rule", "SENSITIVE") == "other"
    assert safe("model", settings.gemini_model) == settings.gemini_model
    assert safe("model", "secret-model") == "other"
    refs = ["GRV-00012", str(uuid4()), "LOCAL-" + str(uuid4())]
    assert safe("refs", [*refs, "GRV-1 Asha", PRIVATE]) == refs
    assert safe("confidence", float("nan")) is None
    assert safe("tokens", True) is None
    assert safe("confidence", 0.876543) == 0.8765


def test_protection_kind_is_not_named():
    reasons = ("Restricted intake", "Protected policy", "Sensitivity flag")
    assert {telemetry.safe("reason", r) for r in reasons} == {"protected"}


def sentences(path):
    """Find every fixed reason the agents can give."""
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        pairs = []
        if isinstance(node, ast.keyword):
            pairs = [(node.arg, node.value)]
        elif isinstance(node, ast.Assign):
            pairs = [(getattr(node.targets[0], "id", ""), node.value)]
        elif isinstance(node, ast.Dict):
            pairs = [
                (getattr(k, "value", ""), v) for k, v in zip(node.keys, node.values, strict=True)
            ]
        for name, value in pairs:
            if name == "reason":
                yield from texts(value)


def texts(node):
    for part in ast.walk(node):
        # A reason starts with a capital. This leaves out queries and column names.
        if (
            isinstance(part, ast.Constant)
            and isinstance(part.value, str)
            and " " in part.value
            and part.value[0].isupper()
        ):
            yield part.value


def test_every_agent_reason_has_a_code():
    root = Path(telemetry.__file__).parent
    found = {r for name in ("graph.py", "agents.py") for r in sentences(root / name)}
    assert len(found) > 12
    assert found - set(telemetry.REASONS) == set()


def test_steps_nest_only_inside_their_own_case(sink):
    case, other = uuid4(), uuid4()
    with telemetry.span(case, "outer"):
        with telemetry.span(case, "inner"):
            pass
        with telemetry.span(other, "elsewhere"):
            pass
    with telemetry.span(case, "after"):
        pass
    steps = {s.name: s for s in sink()}
    assert steps["inner"].parent.span_id == steps["outer"].context.span_id
    assert steps["elsewhere"].context.trace_id == other.int
    assert steps["after"].parent.span_id != steps["outer"].context.span_id
    assert {steps[n].context.trace_id for n in ("outer", "inner", "after")} == {case.int}


def test_model_call_is_measured(sink):
    usage = [{"provider": "gemini", "model": "earlier", "tokens": 999}]
    with telemetry.span(uuid4(), "classification", usage):
        usage.append({"provider": "gemini", "model": settings.gemini_model, "error": "Timeout"})
        usage.append({"provider": "fallback", "model": settings.gemini_model, "tokens": 40})
    step = sink()[0]
    assert step.attributes["langfuse.observation.type"] == "generation"
    assert step.attributes["langfuse.observation.model.name"] == settings.gemini_model
    assert json.loads(step.attributes["langfuse.observation.usage_details"]) == {"total": 40}
    assert output(step) == {
        "result": "ok",
        "provider": "fallback",
        "model": settings.gemini_model,
        "attempt": 2,
        "tokens": 40,
    }


def test_no_model_is_claimed_without_a_call(sink):
    with telemetry.span(uuid4(), "embedding", [{"provider": "gemini", "model": "x"}]) as fields:
        fields["result"] = "reused"
    assert output(sink()[0]) == {"result": "reused"}


def test_failure_records_only_its_kind(sink):
    with pytest.raises(ValueError), telemetry.span(uuid4(), "policy"):
        raise ValueError(PRIVATE)
    step = sink()[0]
    assert output(step) == {"error": "ValueError"}
    assert PRIVATE not in str((step.attributes, step.events, step.status.description))


def test_broken_tracing_never_stops_the_work(monkeypatch):
    def broken():
        raise RuntimeError

    monkeypatch.setattr(settings, "langfuse_enabled", True)
    monkeypatch.setattr(telemetry, "client", broken)
    with telemetry.span(uuid4(), "outer"), telemetry.span("not a uuid", "inner") as fields:
        fields["count"] = 1


def test_ordinary_case_explains_itself(master, sink):  # noqa: F811
    d = draft(master(), text="Irregular water supply. My name is Asha Patil")
    assert confirm(master(), d).is_success
    run("analyze")
    steps = sink()
    with db() as s:
        assert s.one("select status from grievances")["status"] == "ASSIGNED"
    gate = output(named(steps, "gate")[0])
    assert gate["outcome"] == gate["result"] == "assigned"
    assert gate["reason"] == "route_validated"
    assert gate["review"] is False and "handoff" not in gate
    assert gate["policy_rule"] == "C004"
    assert output(named(steps, "authorize")[0])["action"] == "assign"
    assert output(named(steps, "duplicates")[0])["outcome"] == "separate"
    memory = output(named(steps, "memory")[0])
    assert memory["handoff"] == "duplicates"
    assert memory["refs"] and 0 < memory["similarity"] <= 1
    assert "Asha" not in str([s.attributes for s in steps])
    assert "other" not in str([output(s) for s in steps])


def test_review_says_why(master, sink, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings, "auto_route", False)
    assert confirm(master(), draft(master())).is_success
    run("analyze")
    gate = output(named(sink(), "gate")[0])
    assert gate["outcome"] == "review"
    assert gate["reason"] == "automation_off"
    assert gate["handoff"] == "human" and gate["review"] is True


def test_protected_case_hides_its_service(master, sink):  # noqa: F811
    d = draft(master(), category="C026", text="Officer asked for money to clear my file")
    assert confirm(master(), d).is_success
    run("analyze")
    steps = sink()
    gate = output(named(steps, "gate")[0])
    assert gate["reason"] == "protected"
    assert gate["outcome"] == "review"
    assert not named(steps, "memory")
    assert "C026" not in str([s.attributes for s in steps])
    assert "policy_rule" not in str([output(s) for s in steps])


def test_unavailable_provider_is_visible(master, sink, monkeypatch):  # noqa: F811
    def unavailable(text, usage):
        usage.append(
            {
                "provider": "embedding",
                "model": settings.embedding_model,
                "status": "failed",
                "tokens": None,
                "error": PRIVATE,
                "ms": 5,
            }
        )
        raise providers.Unavailable

    monkeypatch.setattr(providers, "embed", unavailable)
    d = draft(master())
    assert confirm(master(), d).is_success
    run("analyze")
    steps = sink()
    call = next(s for s in named(steps, "embedding") if "error" in output(s))
    assert output(call)["error"] == "Unavailable"
    assert output(call)["model"] == settings.embedding_model
    assert PRIVATE not in str([s.attributes for s in steps])
