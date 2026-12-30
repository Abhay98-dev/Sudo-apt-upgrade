"""Measures the portal's requests with the delay of a hosted database.

Run from `backend` with the variables of `infrastructure/check.sh`:

    python ../tests/load/bench.py --rtt 208 --out before.json [--code PATH] [--activate V2]

`--code` points to another checkout's `backend` folder, so that two versions run the same work
on the same data. The database must be a disposable local `civic_test`: the script empties it.
No provider is called.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
from latency import Proxy

sys.path.insert(0, os.getcwd())
HERE = Path(__file__).parent
ORG_CASES = 200


def prepare():
    """Loads the V1 policies, one officer for each department, and 200 reports."""
    from app.catalog import install, read, rules
    from app.core.database import db, settings
    from app.modules.registry import Roster, roster
    from app.seed import demo_id, seed

    assert settings.database_url.split("?")[0].endswith("/civic_test")
    assert "@127.0.0.1:" in settings.database_url and os.environ["CIVIC_TEST"] == "1"
    org = settings.org_id
    with db.begin() as s:
        s.run("truncate civic.organizations cascade")
        seed(s, org, True)
        install(s, org, read())
        found = s.rows(
            "select distinct department name from policy_rules where org=:o order by 1", o=org
        )
        staff = {}
        for d in (r["name"] for r in found):
            staff[d] = uid = demo_id("bench " + d)
            s.run("insert into users(id) values(:u) on conflict do nothing", u=uid)
            s.run(
                "insert into organization_memberships(org,uid,role) values(:o,:u,'officer') on conflict do nothing",
                o=org,
                u=uid,
            )
            roster(s, org, Roster(uid=uid, department=d, capacity=100))
        owner = {
            r["category"]: r["department"]
            for r in s.rows("select category,department from policy_rules where org=:o", o=org)
        }
        codes = [c for c, m in rules(s, org).items() if not m["sensitive"]]
        cases = []
        for n in range(ORG_CASES):
            code = codes[n % len(codes)]
            opened = n % 10 == 0
            status = ("ASSIGNED", "CLOSED", "UNDER_REVIEW")[0 if opened else 1 + (n % 2)]
            cases.append(
                {
                    "o": org,
                    "t": f"CIV-BENCH-{n:05}",
                    "u": demo_id("citizen"),
                    "x": f"The street service near house {n} has not worked for days.",
                    "c": code if status != "UNDER_REVIEW" else None,
                    "s": status,
                    "f": staff.get(owner[code]) if opened else None,
                    "d": owner[code],
                }
            )
        from sqlalchemy import text

        s.execute(
            text(
                """insert into grievances(org,tracking_id,citizen,original_text,language,restricted,category,status,
            processing_status,officer,effective_department,created,due)
            values(:o,:t,:u,:x,'en',false,:c,:s,'SUCCEEDED',:f,:d,now()-interval '1 day',now()+interval '3 days')"""
            ),
            cases,
        )
        s.run(
            """insert into assignments(org,gid,officer) select org,id,officer from grievances
            where org=:o and officer is not null""",
            o=org,
        )
        one = s.one(
            "select id,officer from grievances where org=:o and status='ASSIGNED' limit 1", o=org
        )
        return {
            "case": str(one["id"]),
            "officer": str(one["officer"]),
            **{r: str(demo_id(r)) for r in ("citizen", "admin", "reviewer")},
        }


def spread(values):
    values = sorted(values)
    at = lambda q: round(values[min(len(values) - 1, int(q * len(values)))])
    return {"p50": round(statistics.median(values)), "p95": at(0.95), "p99": at(0.99)}


def work(ids):
    c = ids["case"]
    return {
        "me": ("citizen", "GET", "/api/v1/me", None),
        "citizen list": ("citizen", "GET", "/api/v1/grievances/me", None),
        "officer list": ("officer", "GET", "/api/v1/officers/assignments", None),
        "case details": ("officer", "GET", f"/api/v1/grievances/{c}", None),
        "case timeline": ("officer", "GET", f"/api/v1/grievances/{c}/timeline", None),
        "notifications": ("citizen", "GET", "/api/v1/notifications", None),
        "service list": ("citizen", "GET", "/api/v1/catalog", None),
        "review queue": ("reviewer", "GET", "/api/v1/reviews", None),
        "departments": ("admin", "GET", "/api/v1/departments", None),
        "admin overview": ("admin", "GET", "/api/v1/analytics/overview", None),
        "hotspots": ("admin", "GET", "/api/v1/analytics/hotspots", None),
        "policy versions": ("admin", "GET", "/api/v1/admin/policy-updates", None),
        "deliveries": ("admin", "GET", "/api/v1/deliveries", None),
        "save draft": (
            "citizen",
            "POST",
            "/api/v1/drafts",
            {
                "report": {"text": "The street light near the bus stand is broken."},
                "allow_ai": False,
            },
        ),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rtt", type=float, default=208)
    p.add_argument("--code", default=os.getcwd())
    p.add_argument("--port", type=int, default=55551)
    p.add_argument("--db", type=int, required=True)
    p.add_argument("--repeat", type=int, default=8)
    p.add_argument("--users", type=int, nargs="*", default=[10])
    p.add_argument("--activate", default="")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    ids = prepare()
    proxy = Proxy(a.port, a.db, a.rtt).start()
    env = {
        **os.environ,
        "DATABASE_URL": os.environ["DATABASE_URL"].replace(f":{a.db}/", f":{a.port}/"),
        "PYTHONPATH": os.pathsep.join([a.code, str(HERE)]),
    }
    web = a.port + 1000
    log = open(a.out + ".log", "w", encoding="utf8")  # noqa: SIM115 (the server writes to it)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "bench_app:app", "--port", str(web), "--no-access-log"],
        cwd=a.code,
        env=env,
        stdout=log,
        stderr=log,
    )
    result = {"rtt_ms": a.rtt, "single": {}, "concurrent": {}}
    try:
        client = httpx.Client(base_url=f"http://127.0.0.1:{web}", timeout=400, trust_env=False)
        for _ in range(120):
            try:
                client.get("/health/live")
                break
            except httpx.TransportError:
                time.sleep(0.5)
        todo = work(ids)

        def call(name):
            role, method, path, body = todo[name]
            key = {"X-Bench-User": ids[role]}
            if method == "POST":
                key["Idempotency-Key"] = str(uuid4())
            t = time.perf_counter()
            r = client.request(method, path, json=body, headers=key)
            return (time.perf_counter() - t) * 1000, r.status_code, len(r.content), r

        t = time.perf_counter()
        client.get("/health/ready")
        result["cold_ready_ms"] = round((time.perf_counter() - t) * 1000)
        for name in todo:
            call(name)
            ms, trips = [], proxy.trips
            for _ in range(a.repeat):
                took, status, size, _ = call(name)
                ms.append(took)
            result["single"][name] = {
                **spread(ms),
                "status": status,
                "bytes": size,
                "round_trips": round((proxy.trips - trips) / a.repeat, 1),
            }
            print(name, result["single"][name], flush=True)
        reads = [n for n in todo if todo[n][1] == "GET"]
        for users in a.users:
            t = time.perf_counter()
            with ThreadPoolExecutor(users) as pool:
                got = list(pool.map(call, [reads[i % len(reads)] for i in range(users * 5)]))
            took = time.perf_counter() - t
            result["concurrent"][users] = {
                **spread([g[0] for g in got]),
                "requests": len(got),
                "failed": sum(g[1] != 200 for g in got),
                "per_second": round(len(got) / took, 1),
                "database_connections_peak": proxy.peak,
            }
            print(users, "users", result["concurrent"][users], flush=True)
        if a.activate:
            trips, t = proxy.trips, time.perf_counter()
            r = client.post(
                "/api/v1/admin/policy-updates",
                json={"version": a.activate},
                headers={"X-Bench-User": ids["admin"]},
            )
            result["activation"] = {
                "version": a.activate,
                "status": r.status_code,
                "seconds": round(time.perf_counter() - t, 1),
                "round_trips": proxy.trips - trips,
            }
            print("activation", result["activation"], flush=True)
    finally:
        server.terminate()
        server.wait(10)
        log.close()
    Path(a.out).write_text(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
