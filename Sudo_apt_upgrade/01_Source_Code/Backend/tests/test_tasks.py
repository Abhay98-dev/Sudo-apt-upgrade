"""Extension 03. One complaint, several teams: linked tasks, waiting order, hand-off loops.
A case must stay open until every required task is complete.
"""

from test_cases import act, base, route, send

from app.core.database import db, settings
from app.modules.registry import Roster, roster
from app.modules.task_gate import has_open_required_tasks
from app.seed import demo_id

TASKS = "/api/v1/tasks"
PIPE, LIGHT, ROAD = "Repair burst water pipe", "Inspect streetlight", "Repair road surface"
BURST = {
    "tasks": [
        {"title": PIPE, "department": "Water supply", "note": "Close the valve first"},
        {"title": LIGHT, "department": "Electrical"},
        {"title": ROAD, "department": "Public works", "needs": [0]},
    ]
}
ONE = {"tasks": [{"title": PIPE, "department": "Water supply"}]}


def case(portal):
    g = send(portal()).json()
    return act(portal("reviewer"), g, "assign", route=route).json()


def plan(portal, g, body=BURST, who="reviewer"):
    return portal(who).post(f"{base}/{g['id']}/tasks", json=body)


def board(portal, g, who="reviewer"):
    return portal(who).get(f"{base}/{g['id']}/tasks").json()


def find(portal, g, title, who="reviewer"):
    return next(t for t in board(portal, g, who)["tasks"] if t["title"] == title)


def step(portal, who, task, action, **kw):
    return portal(who).post(f"{TASKS}/{task['id']}/actions", json=dict(action=action, **kw))


def events(gid, like="task_%"):
    with db() as s:
        rows = s.rows(
            "select event from audit_logs where target=:g and event like :e order by id",
            g=gid,
            e=like,
        )
    return [r["event"] for r in rows]


def notices(gid, message):
    with db() as s:
        rows = s.rows(
            """select payload->>'recipient' recipient from outbox_events
            where gid=:g and kind='notify' and payload->>'message'=:m""",
            g=gid,
            m=message,
        )
    return [r["recipient"] for r in rows]


def waits(task):
    return [w["title"] for w in task["waiting_on"]]


def message(response):
    return response.json()["error"]["message"]


def test_road_waits_until_pipe_is_fixed(portal):
    g = case(portal)
    assert len(plan(portal, g).json()["created"]) == 3
    seen = {t["title"]: t for t in board(portal, g)["tasks"]}
    assert seen[PIPE]["status"] == "READY" and seen[PIPE]["can_start"]
    assert seen[LIGHT]["status"] == "READY" and seen[LIGHT]["can_start"], "Runs in parallel"
    assert seen[ROAD]["status"] == "BLOCKED" and not seen[ROAD]["can_start"]
    assert waits(seen[ROAD]) == [PIPE]
    assert all(t["owner"]["level"] == "Duty officer" and t["deadline"] for t in seen.values())
    early = step(portal, "ROADS", seen[ROAD], "start")
    assert early.status_code == 409 and PIPE in message(early)
    assert step(portal, "ELECTRICITY", seen[LIGHT], "start").status_code == 200
    assert find(portal, g, ROAD)["status"] == "BLOCKED", "The light does not unblock the road"
    assert step(portal, "WATER", seen[PIPE], "start").status_code == 200
    assert step(portal, "WATER", seen[PIPE], "complete").status_code == 422, "Needs a note"
    done = step(portal, "WATER", seen[PIPE], "complete", note="Pipe replaced and tested")
    assert done.status_code == 200 and done.json()["unblocked"] == [ROAD]
    road = find(portal, g, ROAD)
    assert road["status"] == "READY" and road["can_start"] and waits(road) == []
    assert notices(g["id"], "TASK_READY") == [str(demo_id("ROADS"))]
    assert step(portal, "ROADS", road, "start").status_code == 200
    assert events(g["id"]).count("task_created") == 3


def test_case_stays_open_until_required_tasks_are_done(portal):
    g = case(portal)
    plan(portal, g)
    active = act(portal("ROADS"), g, "start").json()
    refused = act(portal("ROADS"), active, "resolve", note="Repaired surface")
    assert refused.status_code == 409 and message(refused) == "Required tasks are still open"
    with db() as s:
        assert has_open_required_tasks(s, settings.org_id, g["id"])
    for who, title in (("WATER", PIPE), ("ELECTRICITY", LIGHT), ("ROADS", ROAD)):
        task = find(portal, g, title)
        assert step(portal, who, task, "start").status_code == 200
        assert step(portal, who, task, "complete", note="Work finished").status_code == 200
    summary = board(portal, g)
    assert summary["open_required"] == 0
    with db() as s:
        assert not has_open_required_tasks(s, settings.org_id, g["id"])
    active = portal("ROADS").get(f"{base}/{g['id']}").json()
    resolved = act(portal("ROADS"), active, "resolve", note="Repaired surface")
    assert resolved.status_code == 200 and resolved.json()["status"] == "RESOLVED"
    late = plan(portal, g, {"tasks": [{"title": "Repaint markings", "department": "Public works"}]})
    assert late.status_code == 409
    closed = act(portal(), resolved.json(), "close")
    assert closed.status_code == 200 and closed.json()["status"] == "CLOSED"


def test_optional_task_does_not_hold_the_case(portal):
    g = case(portal)
    body = {
        "tasks": [{"title": "Repaint markings", "department": "Public works", "required": False}]
    }
    assert plan(portal, g, body).status_code == 200
    active = act(portal("ROADS"), g, "start").json()
    assert act(portal("ROADS"), active, "resolve", note="Repaired surface").status_code == 200


def test_unchanged_loop_stops_and_a_senior_officer_takes_over(portal):
    g = case(portal)
    plan(portal, g, ONE)
    with db.begin() as s:
        roster(
            s,
            settings.org_id,
            Roster(uid=demo_id("GARBAGE"), department="Water supply", tier=2, capacity=100),
        )
    task = find(portal, g, PIPE)
    assert step(portal, "WATER", task, "transfer", department="Electrical").status_code == 422
    out = step(portal, "WATER", task, "transfer", department="Electrical", note="Not a pipe fault")
    assert out.status_code == 200 and not out.json()["loop_stopped"]
    assert out.json()["department"] == "Electrical"
    assert step(portal, "WATER", task, "start").status_code in (403, 404), "No longer the owner"
    back = step(
        portal, "ELECTRICITY", task, "transfer", department="Water supply", note="Not electrical"
    )
    assert back.status_code == 200 and back.json()["loop_stopped"]
    assert back.json()["responsible"]["level"] == "Senior officer"
    seen = find(portal, g, PIPE)
    assert seen["status"] == "ESCALATED" and seen["loop_stopped"]
    assert seen["responsible"]["level"] == "Senior officer"
    assert seen["owner"]["level"] == "Senior officer"
    history = seen["transfers"]
    assert [(h["from_department"], h["to_department"]) for h in history] == [
        ("Water supply", "Electrical"),
        ("Electrical", "Water supply"),
    ]
    assert [h["loop_stopped"] for h in history] == [False, True]
    assert [h["reason"] for h in history] == ["Not a pipe fault", "Not electrical"]
    again = step(portal, "reviewer", seen, "transfer", department="Public works", note="Try roads")
    assert again.status_code == 409 and "senior officer" in message(again)
    assert step(portal, "ELECTRICITY", seen, "start").status_code in (403, 404)
    assert "task_loop_stopped" in events(g["id"])
    assert notices(g["id"], "TASK_LOOP") == [str(demo_id("GARBAGE"))]
    assert find(portal, g, PIPE, "citizen")["loop_stopped"], "The citizen can see the stop"
    fixed = step(
        portal, "GARBAGE", seen, "reassign", department="Water supply", note="Water owns it"
    )
    assert fixed.status_code == 200 and fixed.json()["status"] == "READY"
    final = find(portal, g, PIPE)
    assert final["department"] == "Water supply" and len(final["transfers"]) == 3
    assert final["responsible"] is None


def test_loop_without_senior_officer_goes_to_a_reviewer(portal):
    g = case(portal)
    plan(portal, g, ONE)
    task = find(portal, g, PIPE)
    step(portal, "WATER", task, "transfer", department="Electrical", note="Not a pipe fault")
    back = step(
        portal, "ELECTRICITY", task, "transfer", department="Water supply", note="Not electrical"
    )
    assert back.json()["loop_stopped"] and back.json()["responsible"]["level"] == "Reviewer"
    assert find(portal, g, PIPE)["status"] == "ESCALATED"


def test_progress_between_transfers_is_not_a_loop(portal):
    g = case(portal)
    plan(portal, g, ONE)
    task = find(portal, g, PIPE)
    step(portal, "WATER", task, "transfer", department="Electrical", note="Check the cable first")
    noted = step(portal, "ELECTRICITY", task, "progress", note="Cable isolated and made safe")
    assert noted.status_code == 200
    back = step(
        portal, "ELECTRICITY", task, "transfer", department="Water supply", note="Safe to dig now"
    )
    assert back.status_code == 200 and not back.json()["loop_stopped"]
    seen = find(portal, g, PIPE)
    assert seen["status"] == "READY" and seen["department"] == "Water supply"
    assert len(seen["transfers"]) == 2 and not seen["loop_stopped"]


def test_only_the_right_people_can_see_and_act(portal):
    g = case(portal)
    assert plan(portal, g, who="citizen").status_code == 403
    assert plan(portal, g, who="GARBAGE").status_code == 404, "Not this officer's case"
    plan(portal, g)
    task = find(portal, g, PIPE)
    assert step(portal, "citizen", task, "start").status_code == 403
    assert step(portal, "GARBAGE", task, "start").status_code in (403, 404)
    assert "denied" in events(g["id"], "denied")
    assert portal("other").get(f"{base}/{g['id']}/tasks").status_code == 404
    assert portal("GARBAGE").get(f"{base}/{g['id']}/tasks").status_code == 404
    assert portal("citizen").get(TASKS).status_code == 403
    mine = find(portal, g, PIPE, "citizen")
    assert mine["actions"] == [] and mine["note"] == "" and "email" not in mine["owner"]
    assert find(portal, g, PIPE)["note"] == "Close the valve first"
    listed = portal("WATER").get(TASKS)
    assert listed.status_code == 200 and "Large pothole" not in listed.text
    rows = listed.json()["tasks"]
    assert [t["title"] for t in rows] == [PIPE] and rows[0]["case"]["tracking_id"]
    assert "start" in rows[0]["actions"]
    assert find(portal, g, PIPE, "ROADS")["actions"] == [], "Case officer does not own this task"


def test_restricted_case_needs_clearance(portal):
    g = case(portal)
    plan(portal, g, ONE)
    task = find(portal, g, PIPE)
    with db.begin() as s:
        s.run("update grievances set restricted=true,incident=null where id=:g", g=g["id"])
    assert step(portal, "WATER", task, "start").status_code in (403, 404)
    assert step(portal, "general", task, "start").status_code in (403, 404)
    assert portal("WATER").get(TASKS).json()["tasks"] == []
    assert step(portal, "reviewer", task, "start").status_code == 200


def test_bad_plans_are_refused(portal):
    g = case(portal)
    circle = {
        "tasks": [
            {"title": PIPE, "department": "Water supply", "needs": [1]},
            {"title": ROAD, "department": "Public works", "needs": [0]},
        ]
    }
    assert plan(portal, g, circle).status_code == 422
    unknown = {"tasks": [{"title": PIPE, "department": "No such department"}]}
    assert plan(portal, g, unknown).status_code == 422
    assert board(portal, g)["tasks"] == []
    assert plan(portal, g, ONE).status_code == 200
    assert plan(portal, g, ONE).status_code == 409, "A retry must not add the task twice"
    assert len(board(portal, g)["tasks"]) == 1
    later = {
        "tasks": [
            {
                "title": ROAD,
                "department": "Public works",
                "after": [board(portal, g)["tasks"][0]["id"]],
            }
        ]
    }
    assert plan(portal, g, later).status_code == 200
    assert waits(find(portal, g, ROAD)) == [PIPE]
