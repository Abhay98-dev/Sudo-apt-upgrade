from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from test_cases import base, send

from app import main
from app.core.database import db
from app.seed import demo_id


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


@pytest.mark.parametrize("run", [1, 2])
def test_request_limit_blocks_and_starts_fresh(portal, monkeypatch, run):
    # Keep one minute, so the count cannot restart between the requests.
    monkeypatch.setattr(main, "time", SimpleNamespace(time=lambda: 60))
    monkeypatch.setattr(main.settings, "ai_request_rpm", 2)
    c = portal()
    codes = [c.post("/api/v1/drafts", json={"allow_ai": True}).status_code for _ in range(3)]
    assert 429 not in codes[:2]
    assert codes[2] == 429


def test_reference_lookup_is_scoped(portal):
    g = send(portal()).json()
    query = base + "/me?tracking=" + g["tracking_id"].lower()
    assert portal().get(query).json()[0]["id"] == g["id"]
    assert portal("other").get(query).json() == []
    assert portal().get(query + "404").json() == []


def test_incident_list_shows_officers_only_their_own_work(portal):
    org = main.settings.org_id
    seen = {}
    with db.begin() as s:
        for category in ("ROADS", "WATER"):
            k = s.one(
                """insert into incidents(org,category,point) values(:o,:c,ST_SetSRID(ST_MakePoint(77,19),4326))
                returning id""",
                o=org,
                c=category,
            )["id"]
            s.run(
                """insert into grievances(org,tracking_id,citizen,original_text,restricted,incident,officer,status,processing_status)
                values(:o,:t,:u,'Synthetic report',false,:k,:f,'ASSIGNED','SUCCEEDED')""",
                o=org,
                t="GRV-" + category,
                u=demo_id("citizen"),
                k=k,
                f=demo_id(category),
            )
            seen[str(k)] = category

    def listed(role, query=""):
        r = portal(role).get("/api/v1/incidents" + query)
        assert r.status_code == 200
        return {seen[i["id"]] for i in r.json()}

    assert listed("reviewer") == {"ROADS", "WATER"}
    assert listed("general") == {"ROADS", "WATER"}
    assert listed("ROADS") == {"ROADS"}
    assert listed("reviewer", "?offset=2") == set()
    assert portal().get("/api/v1/incidents").status_code == 403


def test_nearby_incidents_always_share_a_hotspot():
    from datetime import UTC, datetime
    from random import Random

    from app.modules.hotspots import _cluster_incidents, haversine_m

    pick, start = Random(1), datetime(2026, 1, 1, tzinfo=UTC)
    for _ in range(5000):
        a = pick.uniform(19.5, 20.5), pick.uniform(74.5, 76)
        b = a[0] + pick.uniform(-0.002, 0.002), a[1] + pick.uniform(-0.002, 0.002)
        pair = [{"latitude": x, "longitude": y, "_created": start} for x, y in (a, b)]
        together = len(_cluster_incidents(pair, 200.0)) == 1
        assert together == (haversine_m(*a, *b) <= 200), pair
