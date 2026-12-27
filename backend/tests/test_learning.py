from uuid import uuid4

import pytest
from test_agents import confirm, draft
from test_cases import act, base
from test_graph import run, v

from app.ai import providers
from app.ai.agents import CaseMemory, Context
from app.core.database import db, settings
from app.preflight import inspect_database

pytest_plugins = ["test_agents"]


def resolved(login, note="Valve repaired by Jane, jane@example.invalid", asset=None):
    c = login()
    g = confirm(c, draft(c, asset=asset)).json()
    run("analyze")
    officer = login("ROADS")
    current = officer.get(base + "/" + g["id"]).json()
    working = act(officer, current, "start").json()
    r = act(officer, working, "resolve", note=note)
    assert r.is_success, r.text
    return r.json()


def lookup(s, **changes):
    org = settings.org_id
    args = {
        "org": org,
        "gid": uuid4(),
        "trace": uuid4(),
        "category": "C004",
        "vector": v,
        "model": providers.space(),
    }
    args.update(changes)
    history = CaseMemory().run(s, Context(**args), True).history
    return [h for h in history if h["source"] == "CITIZEN_CONFIRMED"]


def test_feedback_after_close(master, monkeypatch):
    g = resolved(master)
    c = master()
    closed = act(c, g, "close").json()
    with db() as s:
        assert not s.one("select * from learned_cases")
    calls = []
    monkeypatch.setattr(providers, "embed", lambda text, usage: calls.append(text) or v)
    for _ in range(2):
        assert act(c, closed, "feedback", score=5, note="Thanks Jane 9876543210").is_success
    run("learn")
    assert calls == ["Water Supply / Irregular water supply · intermittent"]
    with db() as s:
        assert s.one("select count(*) n from outbox_events where kind='learn'").n == 1
        item = lookup(s)[0]
        assert item["id"].startswith("LOCAL-") and item["hours"] > 0
        assert "valve" in item["outcome"] and "repair" in item["outcome"]
        assert "Jane" not in str(item) and "example.invalid" not in str(item)
        assert not lookup(s, gid=g["id"]) and not lookup(s, model="different")
        assert not lookup(s, org=uuid4()) and not lookup(s, category="C013")
        assert inspect_database(s)["catalog"]["learned_vectors"] == 1
    assert master("admin").get("/api/v1/analytics/overview").json()["learning"]["indexed"] == 1
    c = master()
    assert act(c, closed, "feedback", score=2).is_success
    with db() as s:
        assert not lookup(s)
        assert (
            s.one("select state,embedding,description,outcome from learned_cases").state
            == "withdrawn"
        )


def test_learn_before_close_and_dispute(master):
    g = resolved(master)
    c = master()
    assert act(c, g, "feedback", score=4).is_success
    with db() as s:
        assert not s.one("select 1 from learned_cases")
    closed = act(c, g, "close").json()
    run("learn")
    with db() as s:
        assert lookup(s)
    # A new case can cite learned examples, but they alone cannot authorize assignment.
    with db.begin() as s:
        s.run("delete from historical_case_embeddings")
    other = master("other")
    confirm(other, draft(other))
    run("analyze")
    review = master("reviewer").get("/api/v1/reviews").json()[0]
    assert review["reason"] == "Insufficient historical support"
    assert review["evidence"]["history"][0]["id"].startswith("LOCAL-")
    assert act(master(), closed, "reopen", note="Issue returned").is_success
    with db() as s:
        assert not lookup(s)
        assert s.one("select 1 from learned_cases where state='withdrawn' and embedding is null")


@pytest.mark.parametrize(
    "why", ["officer", "feedback", "restricted", "identity", "disabled", "rating", "stale"]
)
def test_ineligible(master, monkeypatch, why):
    g = resolved(master, "confidential medical record" if why == "officer" else "Repaired")
    c = master()
    monkeypatch.setattr(providers, "embed", lambda *_: pytest.fail("unexpected disclosure"))
    if why == "disabled":
        monkeypatch.setattr(settings, "learn_from_closures", False)
    if why in ("restricted", "identity"):
        with db.begin() as s:
            s.run(
                "update grievances set incident=null,restricted=true"
                if why == "restricted"
                else "update grievances set identity_hidden=true"
            )
    assert act(
        c,
        g,
        "feedback",
        score=3 if why == "rating" else 5,
        note="threat" if why == "feedback" else "",
    ).is_success
    if why == "stale":
        with db.begin() as s:
            s.run("update feedback set resolution_version=resolution_version-1")
    assert act(c, g, "close").is_success
    with db() as s:
        assert not s.one("select 1 from outbox_events where kind='learn'")


def test_reopen_during_embedding(master, monkeypatch):
    g = resolved(master)
    c = master()
    closed = act(c, g, "close").json()
    assert act(c, closed, "feedback", score=4).is_success

    def interrupt(*args):
        assert act(c, closed, "reopen", note="Reappeared").is_success
        return v

    monkeypatch.setattr(providers, "embed", interrupt)
    run("learn")
    with db() as s:
        assert not lookup(s)
        assert s.one("select 1 from learned_cases where state='withdrawn' and embedding is null")
        assert not s.one("select 1 from audit_logs where event='learning.indexed'")


def test_exhausted_retries_and_recovery(master, monkeypatch):
    g = resolved(master)
    c = master()
    closed = act(c, g, "close").json()
    assert act(c, closed, "feedback", score=4).is_success

    def outage(*args):
        raise providers.Unavailable()

    monkeypatch.setattr(providers, "embed", outage)
    for _ in range(3):
        run("learn")
    assert c.get(base + "/" + g["id"]).json()["status"] == "CLOSED"
    with db() as s:
        assert s.one("select state from learned_cases").state == "failed"
        assert not lookup(s)
    monkeypatch.setattr(providers, "embed", lambda *_: v)
    assert act(c, closed, "feedback", score=5).is_success
    run("learn")
    with db() as s:
        assert len(lookup(s)) == 1


def test_provider_input_is_bounded():
    from app.ai.learning import ISSUES, tags

    assert (
        tags("Alice at 87 Example Road, 9123456789. Pump leaking again", ISSUES)
        == "leak, recurring"
    )
    assert tags("रात्री पाणी अनियमित", ISSUES) == "intermittent, night"


def test_same_safe_description_reuses_vector(master, monkeypatch):
    calls = []
    for asset in ("A", "B", "C"):
        g = resolved(master, asset=asset)
        c = master()
        assert act(c, g, "feedback", score=4).is_success
        assert act(c, g, "close").is_success
        with monkeypatch.context() as patch:
            patch.setattr(providers, "embed", lambda text, usage: calls.append(text) or v)
            run("learn")
    assert len(calls) == 1
    with db() as s:
        assert s.one("select count(*) n from learned_cases where state='ready'").n == 3
        assert len(lookup(s)) == 2


def test_revision_change_while_queued(master, monkeypatch):
    g = resolved(master)
    c = master()
    assert act(c, g, "feedback", score=5).is_success
    assert act(c, g, "close").is_success
    with db.begin() as s:
        s.run("update catalogs set active=false")
    monkeypatch.setattr(providers, "embed", lambda *_: pytest.fail("inactive catalog"))
    run("learn")
    with db() as s:
        assert s.one("select state from learned_cases").state == "withdrawn"
