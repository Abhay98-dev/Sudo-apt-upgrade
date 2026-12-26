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
