from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health/live").json()["status"] == "live"
    r = client.get("/missing")
    assert r.json()["error"]["request_id"] == r.headers["X-Request-ID"]
    assert (
        "access-control-allow-origin"
        not in client.get("/health", headers={"origin": "https://unknown.invalid"}).headers
    )


def test_contract():
    import json
    from pathlib import Path

    assert app.openapi() == json.loads(
        (Path(__file__).parents[2] / "contracts/openapi.json").read_text()
    )


def test_pool_timeout(portal, monkeypatch):
    from sqlalchemy.exc import TimeoutError

    from app.core.database import Store

    def busy(*args):
        raise TimeoutError("sensitive diagnostics")

    monkeypatch.setattr(Store, "get", busy)
    r = portal().get("/api/v1/me")
    assert r.status_code == 503 and r.headers["Retry-After"] == "2"
    assert r.json()["error"]["request_id"] == r.headers["X-Request-ID"]
    assert "sensitive diagnostics" not in r.text
