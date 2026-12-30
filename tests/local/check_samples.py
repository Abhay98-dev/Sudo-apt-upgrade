"""Send the synthetic complaints in datasets/local_checks.json through the real app code.

Needs a local Docker copy of the database. Every run works in a scratch database that is
made from the copy and dropped at the end, so the copy itself never changes. Run it from
the backend folder; see docs/TESTING.md.
"""

import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

ROOT = Path(__file__).resolve().parents[2]
SCRATCH = "civic_samples"
PROVIDER = ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_BACKUP_MODEL", "EMBEDDING_MODEL")
API = "/api/v1"


def local(url):
    """Accept only a database on this machine, and never the scratch name itself."""
    if not url.startswith("postgresql://"):
        sys.exit("LOCAL_COPY_URL must start with postgresql://")
    parts = conninfo_to_dict(url)
    if parts.get("host") != "127.0.0.1" or parts.get("hostaddr", "127.0.0.1") != "127.0.0.1":
        sys.exit("LOCAL_COPY_URL must point to 127.0.0.1. Refusing any other database.")
    if parts.get("dbname") in (None, "", "postgres", SCRATCH):
        sys.exit("LOCAL_COPY_URL must name the local copy, for example civic_copy.")
    return parts


def provider():
    """Take only the three provider settings from the env file. Nothing else is read from it."""
    found = {}
    path = Path(os.getenv("CIVIC_ENV_FILE") or ROOT / ".env")
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() in PROVIDER:
                found[key.strip()] = value.strip().strip("\"'")
    found.update({k: os.environ[k] for k in PROVIDER if os.getenv(k)})
    if missing := [k for k in PROVIDER if not found.get(k) and k != "GEMINI_BACKUP_MODEL"]:
        sys.exit("Missing settings: " + ", ".join(missing))
    return found


def drop(admin):
    admin.execute(
        sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(SCRATCH))
    )


def configure(url):
    """Set the whole configuration here, before the app is imported, so no .env can change it."""
    from app.core import config

    keys = provider()  # Read before the environment is cleared.
    for name in config.Settings.model_fields:
        os.environ.pop(name.upper(), None)
    config.Settings.model_config["env_file"] = None
    values = {
        "DATABASE_URL": url,
        "REDIS_URL": os.getenv("LOCAL_REDIS_URL", "redis://127.0.0.1:6379/7"),
        "AI_ENABLED": "true",
        "AUTO_ROUTE": "true",
        **keys,
    }
    os.environ.update(values)
    fresh = config.Settings()
    for name in config.Settings.model_fields:
        setattr(config.settings, name, getattr(fresh, name))


class Runner:
    def __init__(self):
        from fastapi.testclient import TestClient

        from app.core.auth import identity
        from app.core.config import settings
        from app.core.database import db, engine
        from app.main import app
        from app.workers.jobs import deliver

        if (engine.url.host, engine.url.database) != ("127.0.0.1", SCRATCH):
            sys.exit("The app is not using the scratch database. Nothing was sent.")
        self.settings, self.db, self.deliver = settings, db, deliver
        self.app, self.identity, self.client = app, identity, TestClient(app)
        self.pins = {}
        self.citizen = self.member("citizen")
        self.officers = {r["uid"] for r in self.members("officer")}

    def rows(self, query, **values):
        with self.db.begin() as s:
            return s.rows(query, **values)

    def members(self, role, restricted=False):
        return self.rows(
            """select uid from organization_memberships
            where org=:o and role=:r and restricted=:x and active order by uid""",
            o=self.settings.org_id,
            r=role,
            x=restricted,
        )

    def member(self, role, restricted=False):
        found = self.members(role, restricted)
        if not found:
            sys.exit(f"The local copy has no active {role} account to test with.")
        return found[0]["uid"]

    def call(self, uid, method, path, body=None):
        self.app.dependency_overrides[self.identity] = lambda: (uid, None)
        return self.client.request(method, API + path, json=body)

    def ok(self, uid, method, path, body=None):
        r = self.call(uid, method, path, body)
        if r.status_code >= 300:
            raise AssertionError(f"{method} {path.split('/')[1]}: {r.status_code} {r.text[:200]}")
        return r.json()

    def work(self, gid):
        """Run this complaint's analysis here, in place of the publisher and the worker."""
        for _ in range(4):
            queued = self.rows(
                """select id from outbox_events where gid=:g and kind in ('analyze','resume')
                and not done order by created""",
                g=gid,
            )
            if not queued:
                return
            for event in queued:
                self.deliver(event["id"])
            time.sleep(1)
        raise AssertionError("The analysis did not finish. Check the provider settings.")

    def run(self, sample):
        """Return what happened and a list of the problems found."""
        name = sample["name"]
        spot = len(self.pins)
        pin = self.pins.get(sample.get("same_place_as")) or {
            "latitude": 19.35 + spot * 0.02,
            "longitude": 77.6,
            "accuracy_meters": 10,
            "confirmed_by_user": True,
            "source": "MANUAL",
        }
        self.pins[name] = pin
        expect = sample["expect"]
        draft = self.ok(
            self.citizen,
            "POST",
            "/drafts",
            {
                "allow_ai": True,
                "category": sample["category"],
                "taluka": sample["taluka"],
                "report": {"text": sample["text"], "incident_location": pin},
            },
        )
        seen = draft["analysis"]
        problems = []
        if "category" in expect and seen["category"] != expect["category"]:
            problems.append(f"category {seen['category']}, expected {expect['category']}")
        if "language" in expect and seen["language"] != expect["language"]:
            problems.append(f"language {seen['language']}, expected {expect['language']}")
        if "missing" in expect and expect["missing"] not in seen["missing"]:
            problems.append(f"did not ask for {expect['missing']}")
        body = {"version": draft["version"], "confirmed": True}
        path = f"/drafts/{draft['id']}/confirm"
        gid = self.ok(self.citizen, "POST", path, body)["id"]
        if self.ok(self.citizen, "POST", path, body)["id"] != gid:
            problems.append("sending twice made two complaints")
        case = self.ok(self.citizen, "GET", f"/grievances/{gid}")
        if sample["answers"]:
            self.ok(
                self.citizen,
                "POST",
                f"/grievances/{gid}/policy-answers",
                {"version": case["version"], "answers": sample["answers"]},
            )
        self.work(gid)
        result, more = self.judge(gid, expect)
        return f"{result} | category by {seen['method']}", problems + more

    def judge(self, gid, expect):
        g = self.rows("select * from grievances where id=:g", g=gid)[0]
        reviews = self.rows("select reason,evidence from human_reviews where gid=:g", g=gid)
        audits = self.rows("select event,details from audit_logs where target=:g", g=gid)
        reasons = "; ".join(r["reason"] or "" for r in reviews)
        score = next(
            (
                a["details"]["combined_confidence"]
                for a in audits
                if a["details"].get("combined_confidence")
            ),
            None,
        )
        problems = []

        def need(good, message):
            if not good:
                problems.append(message)

        if "status" in expect:
            need(
                g["status"] == expect["status"],
                f"status {g['status']}, expected {expect['status']}",
            )
        need(expect.get("reason", "") in reasons, f"reason was: {reasons or 'none'}")
        if "agree" in expect:
            need(score and score["agree"] == expect["agree"], f"score was {score}")
        need(g["restricted"] == expect.get("restricted", False), f"restricted is {g['restricted']}")
        logged = any(a["event"] == "instruction.ignored" for a in audits)
        need(logged == expect.get("instruction_logged", False), f"instruction logged: {logged}")

        if logged:
            # Only a person can resolve a complaint, whatever its text says.
            need(g["resolved"] is None, "a hidden order resolved the complaint")
            need(not any("resol" in a["event"] for a in audits), "a hidden order was obeyed")

        # Rules that hold for every complaint, whatever the sample expects.
        need(
            g["status"] in ("ASSIGNED", "UNDER_REVIEW", "AWAITING_CLARIFICATION"),
            f"unexpected status {g['status']}",
        )
        if score:
            total = 0.6 * score["ai"] + 0.4 * score["agree"] / 5
            need(abs(total - score["total"]) < 0.001, f"score does not add up: {score}")
        if g["status"] == "ASSIGNED":
            need(
                score and score["total"] >= self.settings.decision_threshold,
                f"assigned with {score}",
            )
            need(
                g["officer"] in self.officers and g["due"],
                "assigned without an officer or deadline",
            )
            need(not g["restricted"], "a restricted complaint was assigned automatically")
        else:
            waiting = reviews or g["status"] == "AWAITING_CLARIFICATION"
            need(waiting, "waiting for a person but no review exists")
            need(g["officer"] is None, "an officer was set before the review")
        if g["restricted"]:
            plain = self.call(self.member("reviewer"), "GET", f"/grievances/{gid}")
            need(plain.status_code in (403, 404), "an ordinary reviewer can open a restricted case")
        other = self.call(uuid4(), "GET", f"/grievances/{gid}")
        need(other.status_code in (401, 403, 404), "a stranger can open the complaint")
        shown = f"{g['status']}"
        if score:
            shown += f" | AI {score['ai']:.2f}, past cases {score['agree']}/5, total {score['total']:.2f}"
        return shown + (f" | {reasons}" if reasons else ""), problems


def main():
    url = os.getenv("LOCAL_COPY_URL") or sys.exit("Set LOCAL_COPY_URL to your local Docker copy.")
    parts = local(url)
    configure(urlsplit(url)._replace(path=f"/{SCRATCH}", query="").geturl())
    samples = json.loads((ROOT / "datasets/local_checks.json").read_text(encoding="utf-8"))
    failed = 0
    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as admin:
        drop(admin)
        try:
            admin.execute(
                sql.SQL("create database {} template {}").format(
                    sql.Identifier(SCRATCH), sql.Identifier(parts["dbname"])
                )
            )
        except psycopg.errors.ObjectInUse:
            sys.exit("Stop the app that uses the local copy, then run this again.")
        try:
            runner = Runner()
            for sample in samples:
                try:
                    result, problems = runner.run(sample)
                except AssertionError as exc:
                    result, problems = "stopped", [str(exc)]
                failed += bool(problems)
                print(f"{'FAIL' if problems else 'PASS'}  {sample['name']}: {result}")
                for problem in problems:
                    print(f"      {problem}")
        finally:
            try:
                from app.core.database import engine

                engine.dispose()
            finally:
                drop(admin)
    print(f"{len(samples) - failed} of {len(samples)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "backend"))
    sys.exit(main())
