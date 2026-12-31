import pytest
from test_cases import base, route, send

from app.ai import providers
from app.ai.graph import PostgresSaver, checkpoint
from app.ai.retrieval import search
from app.core.database import db, settings
from app.modules.sla import scan
from app.workers.jobs import deliver

v = [1.0] + [0.0] * 767


def enable(monkeypatch):
    monkeypatch.setattr(settings, "ai_enabled", True)
    with checkpoint() as conn:
        PostgresSaver(conn).setup()
    monkeypatch.setattr(
        providers,
        "analyze",
        lambda *a: providers.Analysis(
            language="mr",
            summary="Pothole",
            category="ROADS",
            severity="MEDIUM",
            uncertain=False,
            missing_fields=[],
            sensitivity_flags=[],
        ),
    )
    monkeypatch.setattr(providers, "embed", lambda *a: v)


def run(kind):
    with db() as s:
        ids = s.rows("select id from outbox_events where kind=:k and not done", k=kind)
    for item in ids:
        deliver(str(item["id"]))
        deliver(str(item["id"]))


@pytest.mark.parametrize("decision", ["approve", "modify", "reject", "clarify"])
def test_review(portal, monkeypatch, decision):
    enable(monkeypatch)
    g = send(portal()).json()
    run("analyze")
    c = portal("reviewer")
    reviews = c.get("/api/v1/reviews").json()
    assert len(reviews) == 1, reviews
    r = reviews[0]
    url = "/api/v1/reviews/" + r["id"] + "/decision"
    payload = {"version": 1, "decision": decision, "comment": "Reviewed report", "route": route}
    assert portal("admin").post(url, json=payload).status_code == 403
    assert portal("reviewer").post(url, json=payload).status_code == 200
    assert c.post(url, json=payload).status_code == 409
    run("resume")
    updated = portal().get(base + "/" + g["id"]).json()
    assert updated["status"] == {"clarify": "AWAITING_CLARIFICATION", "reject": "TRIAGE"}.get(
        decision, "ASSIGNED"
    ), updated
    if decision == "approve":
        with db.begin() as s:
            s.run("update grievances set due=now()-interval '2 hours'")
        assert scan() == 1
        assert scan() == 0
        run("notify")
        with db() as s:
            assert s.one("select count(*) n from notifications where message='OVERDUE'")["n"] == 2


def test_restricted(portal, monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(
        providers, "analyze", lambda *args: pytest.fail("restricted data left system")
    )
    send(portal(), text="Harassment of minor")
    run("analyze")
    assert not portal("general").get("/api/v1/reviews").json()
    assert len(portal("reviewer").get("/api/v1/reviews").json()) == 1
    run("notify")
    assert len(portal("reviewer").get("/api/v1/notifications").json()) == 1
    with db.begin() as s:
        s.run("update organization_memberships set restricted=false where role='reviewer'")
    assert portal("reviewer").get("/api/v1/notifications").json() == []


def test_automatic(portal, monkeypatch):
    enable(monkeypatch)
    monkeypatch.setattr(settings, "auto_route", True)
    with db.begin() as s:
        h = s.one(
            "insert into historical_cases values(:o,gen_random_uuid(),'ROADS','Pothole','Repaired',48,'SYNTHETIC') returning id",
            o=settings.org_id,
        )
        s.run(
            "insert into historical_case_embeddings values(:o,:i,:m,cast(:v as vector))",
            o=settings.org_id,
            i=h["id"],
            m=providers.space(),
            v=str(v),
        )
        assert search(s, settings.org_id, "ROADS", v)["history"]
    g = send(portal()).json()
    run("analyze")
    assert portal().get(base + "/" + g["id"]).json()["status"] == "ASSIGNED"
    send(portal("other"))
    run("analyze")
    review = portal("reviewer").get("/api/v1/reviews").json()[0]
    assert review["reason"] == "Possible duplicate"
    match = review["evidence"]["candidates"][0]
    assert match["similarity"] == 1 and match["distance"] == 0


def test_policy_change_after_decision(portal, monkeypatch):
    from app.modules.registry import Policy, configure

    enable(monkeypatch)
    g = send(portal()).json()
    run("analyze")
    c = portal("reviewer")
    r = c.get("/api/v1/reviews").json()[0]
    assert (
        c.post(
            "/api/v1/reviews/" + r["id"] + "/decision",
            json={"decision": "approve", "version": 1, "comment": "Confirmed"},
        ).status_code
        == 200
    )
    with db.begin() as s:
        configure(
            s,
            settings.org_id,
            Policy(category="ROADS", department="New works", hours=24, radius=30),
        )
    run("resume")
    assert c.get(base + "/" + g["id"]).json()["status"] == "UNDER_REVIEW"
    assert c.get("/api/v1/reviews").json()[0]["reason"] == "Policy changed"


def test_changed_officer_requires_modify(portal, monkeypatch):
    from app.seed import demo_id

    enable(monkeypatch)
    g = send(portal()).json()
    run("analyze")
    c = portal("reviewer")
    r = c.get("/api/v1/reviews").json()[0]
    url = "/api/v1/reviews/" + r["id"] + "/decision"
    with db.begin() as s:
        s.run(
            "update organization_memberships set role='reviewer' where uid=:u", u=demo_id("ROADS")
        )
        s.run(
            "update officer_profiles set department='Public works' where uid=:u", u=demo_id("WATER")
        )
    payload = {"version": 1, "comment": "Verified route", "decision": "approve"}
    rejected = c.post(url, json=payload)
    assert rejected.status_code == 409 and "Officer ineligible" in rejected.text
    assert c.get("/api/v1/reviews").json()[0]["id"] == r["id"]
    assert c.post(
        url, json=dict(payload, decision="modify", route=dict(route, officer=str(demo_id("WATER"))))
    ).is_success
    run("resume")
    assert portal("WATER").get(base + "/me").json()[0]["id"] == g["id"]
