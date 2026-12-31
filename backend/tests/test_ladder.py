from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError
from test_agents import confirm, draft, master, run  # noqa: F401
from test_cases import act, base, send
from test_cases import route as roads_route
from test_policy import activate

from app.core.config import Settings
from app.core.database import db, settings
from app.member_demo import seed_ladder
from app.modules.registry import Roster, roster
from app.modules.sla import scan
from app.seed import demo_id


def test_production_clock():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", app_time_offset_seconds=10)
    assert (
        Settings(_env_file=None, app_env="demo", app_time_offset_seconds=10).app_time_offset_seconds
        == 10
    )


def test_dispute_sla(master, monkeypatch):  # noqa: F811
    for n in (2, 3, 4):
        activate(master, n)
    org = settings.org_id
    with db.begin() as s:
        for level, label in enumerate(["ROADS", "WATER", "GARBAGE"]):
            roster(
                s,
                org,
                Roster(
                    uid=demo_id(label), tier=level, department="Road Inspection Cell", capacity=5
                ),
            )
    g = confirm(master(), draft(master(), "C001", "Potholes / damaged roads")).json()
    path = base + "/" + g["id"]
    monkeypatch.setattr(settings, "ai_enabled", False)
    r = master().post(
        path + "/policy-answers",
        json={
            "version": g["version"],
            "answers": {"access_blocked": False, "landmark": "Town square", "days_seen": 1},
        },
    )
    assert r.is_success, r.text
    rev = master("reviewer").get("/api/v1/reviews").json()[0]
    r = master("reviewer").post(
        "/api/v1/reviews/" + rev["id"] + "/decision",
        json={
            "version": 1,
            "comment": "Confirmed policy",
            "decision": "modify",
            "route": {
                "category": "C001",
                "officer": str(demo_id("ROADS")),
                "priority": "HIGH",
                "policy_version": 4,
            },
        },
    )
    assert r.is_success, r.text
    c = master("ROADS")
    active = act(c, c.get(path).json(), "start").json()
    assert act(c, active, "resolve", note="No photos").status_code == 422
    with db.begin() as s:
        for user, gid in [("citizen", g["id"]), ("ROADS", None)]:
            proof = s.one(
                """insert into attachments(org,owner_id,gid,mime,size,verified)
            values(:o,:u,:i,'image/png',64,true) returning id""",
                o=org,
                u=demo_id(user),
                i=gid,
            )["id"]
    submitted = act(c, active, "resolve", note="Repaired", evidence=str(proof)).json()
    assert submitted["status"] == "IN_PROGRESS"
    assert (
        master("reviewer")
        .post(
            path + "/evidence/" + str(proof),
            json={
                "version": active["version"],
                "approve": True,
                "reason": "Site checked in person",
            },
        )
        .is_success
    )
    resolved = act(master("ROADS"), active, "resolve", note="Repaired", evidence=str(proof)).json()
    assert resolved["status"] == "RESOLVED"
    reply = act(master(), resolved, "reopen", note="Still broken")
    assert reply.is_success, reply.text
    assert act(master(), resolved, "reopen", note="Repeat").status_code == 409
    run("notify")
    assert any(
        n["message"] == "FORMER_REOPENED" and not n["gid"]
        for n in master("ROADS").get("/api/v1/notifications").json()
    )
    assert master("ROADS").get(path).status_code == 404
    assert master("WATER").get(path).json()["status"] == "ASSIGNED"
    assert scan() == 0
    monkeypatch.setattr(settings, "app_time_offset_seconds", 13 * 3600)
    assert scan() == 1 and scan() == 0
    current = master("GARBAGE").get(path).json()
    assert current["tracking_id"] == g["tracking_id"] and current["level"] == 2
    assert len(current["attachments"]) == 2
    assert [a["reason"] for a in current["deadlines"]] == ["dispute", "overdue"]
    with db() as s:
        rows = s.rows("select * from deadline_history order by created")
        assert rows[0]["note"] == "Still broken"
        assert rows[0]["due"] - rows[0]["created"] == timedelta(hours=12)
        assert rows[1]["due"] - rows[1]["created"] == timedelta(hours=6)
        assert s.one("select count(*) n from assignments where ended is null")["n"] == 1
    monkeypatch.setattr(settings, "app_time_offset_seconds", 20 * 3600)
    assert scan() == 1 and scan() == 0
    retained = master("GARBAGE").get(path).json()
    assert retained["human_intervention_required"] and retained["status"] == "ASSIGNED"
    assert act(master("GARBAGE"), retained, "start").is_success


def test_pending_overdue(master):  # noqa: F811
    activate(master, 2)
    g = confirm(master(), draft(master(), "C001", "Potholes / damaged roads")).json()
    with db.begin() as s:
        assert seed_ladder(s, settings.org_id) == 84
        s.run("update grievances set due=now()-interval '3 days'")
    assert scan() == 1 and scan() == 0
    r = master().get(base + "/" + g["id"]).json()
    assert r["status"] == "AWAITING_CLARIFICATION" and r["level"] == 1
    supervisor = demo_id("ladder-D021-1")
    with db() as s:
        assert s.one("select officer from assignments where ended is null")["officer"] == supervisor
    path = base + "/" + g["id"]
    response = master().post(
        path + "/policy-answers",
        json={"version": r["version"], "answers": {"landmark": "Town square"}},
    )
    assert response.is_success, response.text
    with db() as s:
        assert not s.one("select 1 from assignments where ended is null")
        assert s.one("select officer from grievances")["officer"] is None
    rev = master("reviewer").get("/api/v1/reviews").json()[0]
    route = dict(
        roads_route,
        category="C001",
        policy_version=2,
        priority="HIGH",
        officer=str(demo_id("ladder-D021-0")),
    )
    r = master("reviewer").post(
        "/api/v1/reviews/" + rev["id"] + "/decision",
        json={
            "version": rev["version"],
            "comment": "Checked the report",
            "decision": "modify",
            "route": route,
        },
    )
    assert r.is_success, r.text
    assigned = master("reviewer").get(path).json()
    assert assigned["level"] == 1 and assigned["officer"] == route["officer"]


def test_reopen_after_policy_change(master, monkeypatch):  # noqa: F811
    from app.modules import task_gate

    with db.begin() as s:
        roster(
            s,
            settings.org_id,
            Roster(uid=demo_id("ROADS"), department="Public Works Department", capacity=5),
        )
    c = master()
    g = confirm(c, draft(c, "C001", "Potholes / damaged roads")).json()
    route = {
        "category": "C001",
        "officer": str(demo_id("ROADS")),
        "priority": "HIGH",
        "policy_version": 1,
    }
    assigned = act(master("reviewer"), g, "assign", route=route).json()
    officer = master("ROADS")
    active = act(officer, assigned, "start").json()
    resolved = act(officer, active, "resolve", note="Completed").json()
    c = master()
    with monkeypatch.context() as mp:
        mp.setattr(task_gate, "has_open_required_tasks", lambda s, org, gid: True)
        assert act(c, resolved, "close").status_code == 409
    closed = act(c, resolved, "close").json()
    activate(master, 2)
    with db.begin() as s:
        seed_ladder(s, settings.org_id)
    reopened = act(master(), closed, "reopen", note="Still broken")
    assert reopened.is_success, reopened.text
    r = c.get(base + "/" + g["id"]).json()
    assert r["status"] == "AWAITING_CLARIFICATION"
    assert r["policy"]["generation"] == 2 and r["policy"]["missing"][0]["field_id"] == "landmark"
    assert datetime.fromisoformat(r["deadlines"][0]["prior_due"]) == datetime.fromisoformat(
        resolved["due"]
    )


def start_road_work(portal):
    case = send(portal()).json()
    assigned = act(portal("reviewer"), case, "assign", route=roads_route).json()
    return act(portal("ROADS"), assigned, "start").json()


@pytest.mark.parametrize("level", [0, 1, 2])
def test_no_handoff_keeps_work_in_progress(portal, level):
    active = start_road_work(portal)
    with db.begin() as s:
        s.run("update grievances set due=now()-interval '1 hour',level=:n", n=level)
        original = s.one("select id from assignments where ended is null")
    assert scan() == 1 and scan() == 0
    c = portal("ROADS")
    r = c.get(base + "/" + active["id"])
    assert r.is_success, r.text
    g = r.json()
    assert g["status"] == "IN_PROGRESS" and g["incident"] == active["incident"]
    assert g["level"] == min(2, level + 1) and g["human_intervention_required"]
    with db() as s:
        assert s.rows("select id from assignments where ended is null") == [original]
        row = s.one("select * from deadline_history")
        assert row["previous_owner"] == row["owner"] == demo_id("ROADS")
        assert row["due"] == (
            row["prior_due"] if level == 2 else row["created"] + timedelta(hours=[24, 12][level])
        )
        assert (
            s.one("""select count(*) n from outbox_events where kind='notify'
          and payload->>'role'='reviewer' and payload->>'message'='MANUAL_REQUIRED'""")["n"]
            == 1
        )
    assert act(c, g, "resolve", note="Repaired").json()["status"] == "RESOLVED"


def test_review_can_route_dispute_without_supervisor(portal):
    active = start_road_work(portal)
    resolved = act(portal("ROADS"), active, "resolve", note="Repaired").json()
    g = act(portal(), resolved, "reopen", note="Still broken").json()
    assert g["status"] == "REOPENED" and g["level"] == 1
    assert act(portal("admin"), g, "assign", route=roads_route).status_code == 409
    reviewer = portal("reviewer")
    wrong = dict(roads_route, officer=str(demo_id("WATER")))
    assert act(reviewer, g, "assign", route=wrong).status_code == 409
    r = act(reviewer, g, "assign", route=roads_route)
    assert r.is_success, r.text
    assigned = portal("ROADS").get(base + "/" + g["id"]).json()
    assert assigned["status"] == "ASSIGNED" and assigned["level"] == 1
    assert not assigned["human_intervention_required"]
    assert act(portal("ROADS"), assigned, "start").is_success


def test_partial_answers_hold_one_slot_until_handoff(master):  # noqa: F811
    activate(master, 2)
    activate(master, 3)
    g = confirm(master(), draft(master(), "C001", "Potholes / damaged roads")).json()
    path = base + "/" + g["id"]
    with db.begin() as s:
        seed_ladder(s, settings.org_id)
        s.run("update grievances set due=now()-interval '1 hour'")
    for tier, answers in [(1, {"landmark": "Town square"}), (2, {"access_blocked": False})]:
        assert scan() == 1 and scan() == 0
        g = master().get(path).json()
        assert g["level"] == tier and g["status"] == "AWAITING_CLARIFICATION"
        with db() as s:
            rows = s.rows("select officer from assignments where ended is null")
            assert [r["officer"] for r in rows] == [demo_id(f"ladder-D021-{tier}")]
        assert (
            master()
            .post(path + "/policy-answers", json={"version": g["version"], "answers": answers})
            .is_success
        )
        with db.begin() as s:
            assert s.one("select count(*) n from assignments where ended is null")["n"] == 2 - tier
            s.run("update grievances set due=now()-interval '1 hour'")


def test_free_text_clarification_releases_follow_up_slot(master):  # noqa: F811
    portal = master
    active = confirm(portal(), draft(portal(), "C001", "Potholes / damaged roads")).json()
    with db.begin() as s:
        roster(
            s,
            settings.org_id,
            Roster(uid=demo_id("WATER"), department="Public Works Department", capacity=1, tier=1),
        )
    waiting = act(portal("reviewer"), active, "clarify", note="Where?").json()
    assert waiting["status"] == "AWAITING_CLARIFICATION"
    with db.begin() as s:
        s.run("update grievances set due=now()-interval '1 hour'")
    assert scan() == 1
    assert portal("WATER").get("/api/v1/me").json()["roster"]["workload"] == 1
    from app.modules.ladder import owner

    with db.begin() as s:
        assert owner(s, settings.org_id, "Public Works Department", 1) is None
    g = portal().get(base + "/" + active["id"]).json()
    assert act(portal(), g, "reply", note="At the square").is_success
    assert portal("WATER").get("/api/v1/me").json()["roster"]["workload"] == 0
    assert portal("WATER").get(base + "/" + active["id"]).status_code == 404


def test_escalated_case_may_stop_waiting(master):  # noqa: F811
    portal = master
    active = confirm(portal(), draft(portal(), "C001", "Potholes / damaged roads")).json()
    with db.begin() as s:
        roster(
            s,
            settings.org_id,
            Roster(uid=demo_id("WATER"), department="Public Works Department", capacity=1, tier=1),
        )
    act(portal("reviewer"), active, "clarify", note="Where?")
    with db.begin() as s:
        s.run("update grievances set due=now()-interval '1 hour'")
    assert scan() == 1
    assert portal("WATER").get("/api/v1/me").json()["roster"]["workload"] == 1
    held = portal("reviewer").get(base + "/" + active["id"]).json()
    moved = act(portal("reviewer"), held, "proceed", note="No answer")
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "TRIAGE"
    # The senior officer's slot is free again, and the case keeps its level and its clock.
    assert portal("WATER").get("/api/v1/me").json()["roster"]["workload"] == 0
    assert portal("WATER").get(base + "/" + active["id"]).status_code == 404
    with db.begin() as s:
        row = s.one("select officer, level, due from grievances where id=:i", i=active["id"])
    assert row["officer"] is None and row["level"] == 1 and row["due"] is not None
    route = {
        "category": "C001",
        "officer": str(demo_id("WATER")),
        "priority": "HIGH",
        "policy_version": 1,
    }
    again = act(portal("reviewer"), moved.json(), "assign", route=route)
    assert again.status_code == 200, again.text
    assert again.json()["status"] == "ASSIGNED"
    with db.begin() as s:
        kept = s.one("select level, due from grievances where id=:i", i=active["id"])
    assert kept["level"] == 1 and kept["due"] == row["due"]
