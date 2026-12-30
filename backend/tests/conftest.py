import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core.auth import identity
from app.core.database import db, settings
from app.main import app
from app.seed import demo_id, seed


@pytest.fixture
def portal(monkeypatch):
    if (
        not settings.database_url.split("?")[0].endswith("/civic_test")
        or os.getenv("CIVIC_TEST") != "1"
    ):
        pytest.skip("Requires isolated civic_test database")
    monkeypatch.setattr(settings, "ai_enabled", False)
    # Every test client has the same address. Give each test its own request counter, so that
    # a fast run of the whole suite does not use up one shared limit. The limit still applies.
    count, run = main.limit, uuid4().hex
    monkeypatch.setattr(main, "limit", lambda key, maximum: count(f"{run}:{key}", maximum))
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, settings.org_id, True)
    with TestClient(app) as client:

        def login(role="citizen"):
            app.dependency_overrides[identity] = lambda: (demo_id(role), None)
            return client

        yield login
    app.dependency_overrides.clear()
