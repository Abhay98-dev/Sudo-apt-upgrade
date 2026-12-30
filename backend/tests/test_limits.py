from types import SimpleNamespace

from fastapi import HTTPException
from test_cases import base, send

from app import main


def test_separate_ai_limit_and_health(portal, monkeypatch):
    keys = []

    def throttle(key, n):
        keys.append((key, n))
        if key.startswith("ai:"):
            raise HTTPException(429, "AI quota")

    monkeypatch.setattr(main, "limit", throttle)
    c = portal()
    assert (
        c.post(
            "/api/v1/drafts", json={"allow_ai": True}, headers={"X-Forwarded-For": "untrusted"}
        ).status_code
        == 429
    )
    assert c.post("/api/v1/uploads/sign", json={"consent": True}).status_code == 429
    assert c.get("/api/v1/me").is_success
    assert keys == [("ai:testclient", main.settings.ai_request_rpm)] * 2 + [("testclient", 600)]
    for route in ("/health", "/health/live", "/health/ready"):
        assert c.get(route).status_code == 200
    assert len(keys) == 3


def test_request_limit_blocks_the_next_request(portal, monkeypatch):
    c, limit = portal(), main.limit
    monkeypatch.setattr(main, "limit", lambda key, most: limit(key, 2))
    # One fixed minute, so the count cannot start again halfway through the test.
    monkeypatch.setattr(main, "time", SimpleNamespace(time=lambda: 1_800_000_000))
    assert [c.get("/api/v1/me").status_code for _ in range(3)] == [200, 200, 429]


def test_reference_lookup_is_scoped(portal):
    g = send(portal()).json()
    query = base + "/me?tracking=" + g["tracking_id"].lower()
    assert portal().get(query).json()[0]["id"] == g["id"]
    assert portal("other").get(query).json() == []
    assert portal().get(query + "404").json() == []
