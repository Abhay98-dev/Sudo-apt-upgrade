"""Rehearse the judge paths without external services or mutations to a shared database."""

import json
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_agents import confirm, draft, run, topic
from test_agents import master as master  # noqa: PLC0414
from test_cases import base

from app import demo_gateway
from app.ai import embedding_backup, providers
from app.core.config import DemoStatus, Settings
from app.core.database import db, settings
from app.modules import dispatch
from app.modules.common import audit
from app.preflight import inspect_database
from app.prepare_v1 import local_name, prepare


def unavailable(*args):
    raise providers.Unavailable("offline")


def test_demo_register_and_audit(master, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "demo")
    monkeypatch.setattr(settings, "information_categories", ["C013"])
    monkeypatch.setattr(settings, "auto_resolution", True)
    text = "Delayed certificate / record service"
    fixture = DemoStatus(
        category="C013", question=text, taluka="Nanded", answer="Certificate ready for collection"
    )
    monkeypatch.setattr(settings, "demo_status_register", {"DEMO-42": fixture})
    for asset, state in [("DEMO-42", "RESOLVED"), ("DEMO-43", "UNDER_REVIEW")]:
        gid = confirm(master(), draft(master(), "C013", text, False, asset)).json()["id"]
        run("analyze")
        detail = master("reviewer").get(base + "/" + gid).json()
        assert detail["status"] == state, detail
        assert "audit" not in master().get(base + "/" + gid).json()
        if state == "RESOLVED":
            row = next(x for x in detail["audit"] if x["event"] == "workflow.resolution_proposed")
            assert row["actor"] == "AI_SYSTEM" and row["timestamp"]
            assert (
                row["reasoning"]
                and row["model"]
                and row["confidence"] >= settings.decision_threshold
            )
            assert row["details"]["refs"]
    with db.begin() as s:
        for name in (
            "operator.demo_login_linked",
            "operator_role_change",
            "policy.updated",
            "department_delivery",
        ):
            audit(s, settings.org_id, None, name)
        rows = s.rows(
            "select actor from decision_audit where target is null order by id desc limit 4"
        )
        assert [r["actor"] for r in rows] == ["SYSTEM", "ADMIN", "ADMIN", "ADMIN"]
        with pytest.raises(ValueError):
            audit(s, settings.org_id, None, "workflow.assigned", decision_actor="AI_SYSTEM")
        assert inspect_database(s)["activity"]["auto_proposed"] == 1


def test_fixture_cannot_run_in_production():
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            demo_status_register={
                "DEMO-42": {
                    "category": "C013",
                    "question": "Status?",
                    "taluka": "Nanded",
                    "answer": "Ready",
                }
            },
        )
    with pytest.raises(ValueError):
        local_name("postgresql://remote.example.org/demo")


def test_local_embedding_isolation(master, monkeypatch):
    monkeypatch.setattr(settings, "local_embedding_model", "fixture-v1")
    monkeypatch.setattr(providers, "embed", unavailable)
    monkeypatch.setattr(embedding_backup, "embed", topic)
    with db.begin() as s:
        rev = s.one("select revision from catalogs where active")["revision"]
        with pytest.raises(providers.Unavailable):
            embedding_backup.recover(settings.org_id, rev, "Irregular water supply", [])
        s.run(
            """insert into historical_case_embeddings select org,id,:m,
              case when category='C004' then cast(:v as vector) else cast(:other as vector) end
              from historical_cases""",
            m=embedding_backup.space(),
            v=str(topic("water")),
            other=str(topic("certificate")),
        )
        s.run("delete from historical_case_embeddings where model=:m", m=providers.space())
    gid = confirm(master(), draft(master())).json()["id"]
    run("analyze")
    data = master("reviewer").get(base + "/" + gid).json()
    assert data["status"] == "ASSIGNED"
    event = next(row for row in data["audit"] if row["event"] == "workflow.assigned")
    assert event["model"] == "fixture-v1"
    assert event["details"]["embedding_model"] == embedding_backup.space()


def test_exact_cache_and_reuse(master):
    with db.begin() as s:
        row = s.one(
            """select h.description,p.revision from historical_cases h join precedents p on p.case_id=h.id where h.category='C004' limit 1"""
        )
        vector, model = embedding_backup.recover(
            settings.org_id, row["revision"], row["description"], []
        )
        assert model == providers.space() and vector == topic("water")
        with pytest.raises(providers.Unavailable):
            embedding_backup.recover(uuid4(), row["revision"], row["description"], [])
        count = s.one("select count(*) n from historical_case_embeddings")["n"]
        prepare(s, s, settings.org_id, providers.space())
        assert s.one("select count(*) n from historical_case_embeddings")["n"] == count


def test_channels_separate_and_idempotent(master, monkeypatch, tmp_path):
    token = uuid4().hex
    monkeypatch.setenv("MOCK_TOKEN", token)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(settings, "mock_token", token)
    monkeypatch.setattr(settings, "dispatch_url", "http://127.0.0.1:8011/work-orders")
    monkeypatch.setattr(settings, "dispatch_by_channel", True)
    monkeypatch.setattr(settings, "simulation_gateway", True)
    monkeypatch.setattr(dispatch, "department_client", lambda: TestClient(demo_gateway.app))
    confirm(master(), draft(master()))
    run("analyze")
    run("department")
    run("notify")
    run("simulated_delivery")
    assert master("admin").get("/api/v1/deliveries").json()[0]["status"] == "received"
    message = master().get("/api/v1/notifications").json()[0]["simulated"]
    assert message["email_receipt"] and message["whatsapp_receipt"]
    with sqlite3.connect(tmp_path / ".local/state/civicai-demo/deliveries.sqlite3") as conn:
        rows = conn.execute("select channel,body from deliveries").fetchall()
    channels = {row[0] for row in rows}
    assert {"email", "whatsapp"} <= channels
    assert any(c.startswith("MOCK-WEBHOOK-") for c in channels)
    assert "Irregular water supply" not in str(rows)
    c, body = next(r for r in rows if r[0] == "email")
    with TestClient(demo_gateway.app) as client:
        headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
        for _ in range(2):
            assert (
                client.post(
                    "/notifications/" + c, json=json.loads(body), headers=headers
                ).status_code
                == 200
            )
        assert (
            client.post(
                "/notifications/" + c, json=dict(json.loads(body), body="Changed"), headers=headers
            ).status_code
            == 409
        )


def test_confirmed_provider_classification_names_successful_model(master, monkeypatch):
    def classify(text, categories, usage):
        usage.extend(
            [
                {"model": "failed-first", "error": "Timeout"},
                {"model": "working-fallback", "provider": "fallback"},
            ]
        )
        return providers.Analysis(
            language="en",
            summary="Water service problem",
            category="C004",
            severity="MEDIUM",
            sensitivity_flags=[],
            missing_fields=[],
            uncertain=False,
            confidence=0.92,
        )

    monkeypatch.setattr(providers, "analyze", classify)
    d = (
        master()
        .post(
            "/api/v1/drafts",
            json={
                "report": {"text": "The taps keep going dry for days at a time"},
                "taluka": "Nanded",
                "allow_ai": True,
            },
        )
        .json()
    )
    assert d["analysis"]["method"] == "provider"
    gid = confirm(master(), d).json()["id"]
    run("analyze")
    data = master("reviewer").get(base + "/" + gid).json()
    record = next(r for r in data["audit"] if r["event"] == "intake.classified")
    assert record["actor"] == "AI_SYSTEM" and record["model"] == "working-fallback"
    assert record["confidence"] == 0.92 and record["reasoning"]


def test_documented_demo_without_remote_calls(master, monkeypatch):
    text = "Revenue and Land Records / Delayed certificate / record service"
    monkeypatch.setattr(settings, "app_env", "demo")
    monkeypatch.setattr(
        settings,
        "demo_status_register",
        {
            "DEMO-42": DemoStatus(
                category="C013",
                question=text,
                taluka="Nanded",
                answer="Sample certificate 42 is ready for collection at the demonstration desk.",
            )
        },
    )
    monkeypatch.setattr(settings, "information_categories", ["C013"])
    monkeypatch.setattr(settings, "auto_resolution", True)
    monkeypatch.setattr(providers, "embed", unavailable)
    with db.begin() as s:
        s.run(
            """insert into category_embeddings select org,revision,code,:m,cast(:v as vector) from master where code='C013'""",
            m=providers.space(),
            v=str(topic(text)),
        )
    gid = confirm(master(), draft(master(), None, text, False, "DEMO-42")).json()["id"]
    run("analyze")
    assert master().get(base + "/" + gid).json()["status"] == "RESOLVED"


def test_trace_probe_requires_anonymous_html(monkeypatch):
    from types import SimpleNamespace

    import httpx
    import respx

    from app.ai import telemetry
    from app.preflight import verify_trace

    cfg = Settings(
        _env_file=None,
        langfuse_enabled=True,
        langfuse_base_url="https://example.invalid",
        langfuse_public_key="public",
        langfuse_secret_key="private",
        judge_trace_url="https://example.invalid/public/test",
    )
    monkeypatch.setattr(telemetry, "client", lambda: SimpleNamespace(auth_check=lambda: True))
    with respx.mock:
        page = respx.get(cfg.judge_trace_url).mock(
            return_value=httpx.Response(302, headers={"location": "/login"})
        )
        assert not verify_trace(cfg)
        page.respond(200, headers={"content-type": "text/html"})
        assert verify_trace(cfg)
        assert "authorization" not in page.calls.last.request.headers
