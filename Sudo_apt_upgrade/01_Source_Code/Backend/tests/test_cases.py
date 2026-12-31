from concurrent.futures import ThreadPoolExecutor

from app.seed import demo_id

base = "/api/v1/grievances"
pin = {"latitude": 18.52, "longitude": 73.85, "source": "MANUAL", "confirmed_by_user": True}
route = {
    "category": "ROADS",
    "priority": "MEDIUM",
    "officer": str(demo_id("ROADS")),
    "policy_version": 1,
}


def send(c, k="demo-key", text="Large pothole in the street", **kwargs):
    return c.post(
        base, headers={"Idempotency-Key": k}, json=dict(text=text, incident_location=pin, **kwargs)
    )


def act(c, g, a, **kw):
    return c.post(
        base + "/" + g["id"] + "/actions", json=dict(version=g["version"], action=a, **kw)
    )


def test_manual(portal):
    c = portal()
    assert send(c, text="  ").status_code == 422
    assert send(c, role="admin").status_code == 422
    r = send(c)
    assert r.status_code == 201, r.text
    g = r.json()
    assert send(c).json() == g
    assert send(c, text="Something different").status_code == 409
    path = base + "/" + g["id"]
    assert act(c, g, "assign", route=route).status_code == 403
    for who in ["other", "ROADS"]:
        assert portal(who).get(path).status_code == 404
    r = act(portal("reviewer"), g, "assign", route=route)
    assert r.status_code == 200, r.text
    assigned = r.json()
    assert act(portal("ROADS"), assigned, "resolve", note="Proof").status_code == 409
    active = act(c, assigned, "start").json()
    assert act(c, active, "resolve", note="Repaired surface").json()["status"] == "RESOLVED"
    resolved = portal().get(path).json()
    assert len(resolved["history"]) == 5
    assert act(c, resolved, "close").json()["status"] == "CLOSED"


def test_protection(portal):
    g = send(portal(), text="Report of harassment").json()
    for label in ("admin", "other", "general", "ROADS"):
        assert portal(label).get(base + "/" + g["id"]).status_code == 404
    assert portal("reviewer").get(base + "/" + g["id"]).status_code == 200
    assert act(portal("reviewer"), g, "assign", route=route).status_code == 409


def test_concurrent(portal):
    c = portal()
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: send(c).json(), range(4)))
        assert len({g["id"] for g in results}) == 1
        portal("reviewer")
        codes = list(
            pool.map(lambda _: act(c, results[0], "assign", route=route).status_code, range(2))
        )
        assert sorted(codes) == [200, 409]


def test_shared_incident(portal):
    g = send(portal()).json()
    other = send(portal("other")).json()
    start = act(portal("reviewer"), g, "assign", route=route).json()
    linked = act(
        portal("reviewer"), other, "assign", route={**route, "incident": start["incident"]}
    )
    assert linked.json()["incident"] == start["incident"]
    active = act(portal("ROADS"), start, "start").json()
    assert act(portal("ROADS"), active, "resolve", note="Completed repair").status_code == 200
    updated = portal("other").get(base + "/" + other["id"]).json()
    assert updated["status"] == "RESOLVED"
    assert all(h["note"] != "Completed repair" for h in updated["history"])
    assert portal("other").get(base + "/" + g["id"]).status_code == 404


def test_far_and_asset(portal):
    g = send(portal(), asset="pole-1").json()
    act(portal("reviewer"), g, "assign", route=route)
    other = send(portal("other"), asset="pole-2").json()

    def matches(g):
        return portal("reviewer").get(base + "/" + g["id"] + "/candidates?category=ROADS").json()

    assert matches(other) == []
    far = portal("other").post(
        base,
        headers={"Idempotency-Key": "distant-key"},
        json={"text": "Pothole near market", "incident_location": {**pin, "latitude": 19.52}},
    )
    assert matches(far.json()) == []


def test_clarification_restricts_case(portal):
    g = send(portal()).json()
    waiting = act(portal("reviewer"), g, "clarify", note="Which area?").json()
    answer = act(portal(), waiting, "reply", note="Near school involving a minor").json()
    assert answer["restricted"] and answer["status"] == "TRIAGE"
    assert portal("general").get(base + "/" + g["id"]).status_code == 404


def test_admin_metrics(portal):
    send(portal())
    send(portal("other"), text="Report of harassment")
    assert portal().get("/api/v1/analytics/overview").status_code == 403
    response = portal("admin").get("/api/v1/analytics/overview")
    assert response.status_code == 200
    assert sum(r["total"] for r in response.json()["counts"]) == 1


def test_reopen_and_feedback(portal):
    g = send(portal()).json()
    assigned = act(portal("reviewer"), g, "assign", route=route).json()
    active = act(portal("ROADS"), assigned, "start").json()
    resolved = act(portal("ROADS"), active, "resolve", note="Test repair").json()
    assert act(portal("other"), resolved, "reopen", note="Unrelated").status_code == 404
    assert act(portal(), resolved, "feedback", note="Incomplete", score=2).status_code == 200
    reopened = act(portal(), resolved, "reopen", note="Still a problem").json()
    assert reopened["status"] == "REOPENED" and reopened["incident"] is None
