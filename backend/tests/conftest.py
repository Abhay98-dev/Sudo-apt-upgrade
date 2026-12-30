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
    # All tests call from one address. Without an allowance for each test, a fast run sends
    # more than 600 requests in a minute and the real limit answers 429 to unrelated tests.
    limit, test = main.limit, uuid4()
    monkeypatch.setattr(main, "limit", lambda key, most: limit(f"{test}:{key}", most))
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, settings.org_id, True)
    with TestClient(app) as client:

        def login(role="citizen"):
            app.dependency_overrides[identity] = lambda: (demo_id(role), None)
            return client

        yield login
    app.dependency_overrides.clear()
