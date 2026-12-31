import time
from types import SimpleNamespace
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from test_cases import base, send

from app.core import auth
from app.core.database import db, settings
from app.main import app
from app.seed import demo_id, seed


def issuer(monkeypatch):
    private = ec.generate_private_key(ec.SECP256R1())
    monkeypatch.setattr(settings, "supabase_url", "https://fixture.invalid")
    monkeypatch.setattr(
        auth,
        "keys",
        lambda: SimpleNamespace(
            get_signing_key_from_jwt=lambda _token: SimpleNamespace(key=private.public_key())
        ),
    )

    def token(label, **kw):
        claims = {
            "sub": str(demo_id(label)),
            "iss": settings.supabase_url + "/auth/v1",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
            "aud": "authenticated",
            "role": "admin",
            **kw,
        }
        return jwt.encode(claims, private, algorithm="ES256")

    return token


def test_jwt(portal, monkeypatch):
    c = portal()
    app.dependency_overrides.clear()
    create = issuer(monkeypatch)

    def check(token):
        return c.get("/api/v1/me", headers={"Authorization": "Bearer " + token})

    assert check(create("citizen")).json()["role"] == "citizen"
    assert c.get("/api/v1/me").status_code == 401
    for token in [
        create("citizen", aud="untrusted"),
        create("citizen", exp=1),
        create("citizen", iss="other"),
        create("citizen")[:-10] + "aaaaaaaaaa",
    ]:
        assert check(token).status_code == 401


def test_other_org(portal, monkeypatch):
    g = send(portal()).json()
    org = uuid4()
    with db.begin() as s:
        seed(s, org, True)
    monkeypatch.setattr(settings, "org_id", org)
    for who in ("reviewer", "citizen", "admin"):
        assert portal(who).get(base + "/" + g["id"]).status_code == 404
        assert portal(who).get(base + "/me").json() == []


def test_redis_down(portal, monkeypatch):
    from app import main

    def fail():
        raise main.redis.ConnectionError()

    monkeypatch.setattr(main.broker, "pipeline", fail)
    assert send(portal()).status_code == 201


def test_database_down(portal, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from app.core.database import Store

    def fail(*args):
        raise OperationalError("fixture", {}, ValueError())

    monkeypatch.setattr(Store, "commit", fail)
    assert send(portal()).status_code == 503
    with db() as s:
        assert not s.one("select id from grievances")
