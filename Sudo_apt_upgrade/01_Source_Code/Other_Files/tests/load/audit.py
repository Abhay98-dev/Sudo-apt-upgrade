"""Local-only exercise. Run with pytest from backend, using the isolated civic_test service."""

import json
import os
import resource
import time
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from statistics import median

from fastapi.testclient import TestClient
from test_graph import enable, v
from test_security import issuer

from app.ai import providers
from app.catalog import install, read
from app.core.database import db, settings
from app.main import app, broker
from app.seed import seed
from app.workers.jobs import deliver


def test_load(monkeypatch):
    assert (
        os.getenv("CIVIC_TEST") == "1"
        and settings.database_url.startswith("postgresql://civic_test:")
        and settings.database_url.endswith("@127.0.0.1:55439/civic_test")
    )
    monkeypatch.setattr(settings, "auto_route", False)
    enable(monkeypatch)
    calls = []
    monkeypatch.setattr(providers, "embed", lambda *_: calls.append("vector") or v)
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, settings.org_id, True)
        install(s, settings.org_id, read())
    jwt = issuer(monkeypatch)
    tokens = [jwt(f"audit-{i}") for i in range(8)]

    def stats(values):
        return [round(median(values), 2), round(sorted(values)[ceil(0.95 * len(values)) - 1], 2)]

    with TestClient(app) as client:

        def cycle(n):
            headers = {"Authorization": "Bearer " + tokens[n % 8]}
            t = time.monotonic()
            d = client.post(
                "/api/v1/drafts",
                headers=headers,
                json={"report": {"text": "Irregular water supply in Nanded"}, "category": "C004"},
            )
            assert d.is_success, d.status_code
            a = time.monotonic()
            r = client.post(
                "/api/v1/drafts/" + d.json()["id"] + "/confirm",
                headers=headers,
                json={"version": 1, "confirmed": True},
            )
            assert r.status_code == 201, r.status_code
            b = time.monotonic()
            status = client.get("/api/v1/grievances/" + r.json()["id"], headers=headers)
            assert status.is_success, status.status_code
            return [(a - t) * 1000, (b - a) * 1000, (time.monotonic() - b) * 1000]

        cpu = time.process_time()
        start = time.monotonic()
        sustained = os.getenv("SUSTAINED") == "1"
        durations = []
        jobs = []
        peaks = []

        def drain():
            with db() as s:
                events = s.rows(
                    "select id from outbox_events where kind='analyze' and not done order by created"
                )
            peaks.append(len(events))
            with ThreadPoolExecutor(2) as pool:
                jobs.extend(pool.map(work, events))

        def work(e):
            t = time.monotonic()
            deliver(str(e["id"]))
            return (time.monotonic() - t) * 1000

        with ThreadPoolExecutor(8) as pool:
            if sustained:
                for i in range(20):
                    time.sleep(max(0, start + 3.1 * i - time.monotonic()))
                    durations.extend(pool.map(cycle, range(8)))
                    drain()
            else:
                durations = list(pool.map(cycle, range(64)))
        api_time = time.monotonic() - start
        with db() as s:
            connections = s.one(
                "select count(*) n from pg_stat_activity where datname=current_database()"
            )["n"]

        if not sustained:
            drain()
        with db() as s:
            assert s.one("select count(*) n from grievances where status='UNDER_REVIEW'")[
                "n"
            ] == len(durations)
            waits = [
                float(r["ms"])
                for r in s.rows(
                    "select extract(epoch from a.created-e.created)*1000 ms from ai_runs a join outbox_events e on e.id=a.event"
                )
            ]
        result = {
            "api_seconds": api_time,
            "cpu_seconds": time.process_time() - cpu,
            "peak_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            "redis_bytes": broker.info("memory")["used_memory"],
            "connections": connections,
            "requests": 3 * len(durations),
            "draft": stats([r[0] for r in durations]),
            "confirmation": stats([r[1] for r in durations]),
            "detail": stats([r[2] for r in durations]),
            "queue": max(peaks),
            "worker": stats(jobs),
            "wait": stats(waits),
            "embedding_calls": len(calls),
        }
        print("AUDIT_LOAD", json.dumps(result))
