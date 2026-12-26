import os
import time

import pytest
from celery.contrib.testing.worker import start_worker
from test_cases import send

from app.core.database import db
from app.workers.jobs import app, publish


@pytest.mark.skipif(os.getenv("LIVE_BROKER") != "1", reason="Requires isolated Redis")
def test_broker(portal):
    send(portal())
    with start_worker(
        app,
        queues=["notifications", "ai", "maintenance"],
        pool="solo",
        perform_ping_check=False,
        shutdown_timeout=20,
    ):
        publish()
        for _ in range(50):
            with db() as s:
                if s.one("select 1 from notifications"):
                    return
            time.sleep(0.1)
        pytest.fail("No notification delivered")


def test_opt_in_mail(portal, monkeypatch):
    from test_graph import run

    from app.core.database import settings
    from app.modules import mail

    monkeypatch.setattr(settings, "smtp_host", "fixture.invalid")
    monkeypatch.setattr(settings, "smtp_from", "alerts@example.invalid")
    out = []

    class Transport:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def send_message(self, message):
            out.append(message)

    monkeypatch.setattr(mail.smtplib, "SMTP_SSL", Transport)
    c = portal()
    with db.begin() as s:
        s.run("update users set email='synthetic@example.invalid'")
    c.post("/api/v1/preferences?email=true")
    send(c)
    run("notify")
    run("email")
    assert len(out) == 1 and "pothole" not in str(out[0])
    c.post("/api/v1/preferences?email=false")
    send(c, k="other-demo")
    run("notify")
    run("email")
    assert len(out) == 1
