"""Extension 05. A citizen who never replies is reminded, then a person is told.
Nothing in these tests may close a case or move it forward without a person.
"""

from test_cases import act, base, route, send
from test_graph import run

from app.core.database import db, settings
from app.modules.silence import remind

HOUR = 3600


def clock(monkeypatch, hours):
    monkeypatch.setattr(settings, "app_time_offset_seconds", int(hours * HOUR))


def setup(monkeypatch, limit=2):
    monkeypatch.setattr(settings, "reminder_seconds", HOUR)
    monkeypatch.setattr(settings, "reminder_limit", limit)
    clock(monkeypatch, 0)


def events(gid):
    with db() as s:
        rows = s.rows(
            """select event from audit_logs where target=:g and event like 'silence.%'
            order by id""",
            g=gid,
        )
    return [r["event"] for r in rows]


def messages(gid, text):
    with db() as s:
        return s.one(
            "select count(*) n from notifications where gid=:g and message=:m", g=gid, m=text
        )["n"]


def resolved(portal):
    g = send(portal()).json()
    assigned = act(portal("reviewer"), g, "assign", route=route).json()
    active = act(portal("ROADS"), assigned, "start").json()
    return act(portal("ROADS"), active, "resolve", note="Repaired surface").json()


def test_missing_reply_is_reminded_then_flagged(portal, monkeypatch):
    setup(monkeypatch)
    g = send(portal()).json()
    waiting = act(portal("reviewer"), g, "clarify", note="Which street?").json()
    path = base + "/" + g["id"]
    assert remind() == 0 and events(g["id"]) == []
    seen = portal().get(path).json()["silence"]
    assert seen["kind"] == "REPLY_REMINDER" and seen["reminders"] == 0 and not seen["flagged"]
    clock(monkeypatch, 1.1)
    assert remind() == 1
    assert remind() == 0, "The same wait must not send a second reminder"
    assert events(g["id"]) == ["silence.reminder"]
    clock(monkeypatch, 2.2)
    assert remind() == 1 and remind() == 0
    assert events(g["id"]) == ["silence.reminder"] * 2
    clock(monkeypatch, 3.3)
    assert remind() == 1
    assert events(g["id"]) == ["silence.reminder"] * 2 + ["silence.flagged"]
    clock(monkeypatch, 48)
    assert remind() == 0, "A flagged case is not reminded for ever"
    run("notify")
    assert messages(g["id"], "REPLY_REMINDER") == 2
    assert messages(g["id"], "SILENT_CITIZEN") >= 1
    with db() as s:
        only = s.rows(
            "select distinct uid from notifications where gid=:g and message='REPLY_REMINDER'",
            g=g["id"],
        )
    assert len(only) == 1, "Only the citizen is reminded"
    now = portal().get(path).json()
    assert now["status"] == "AWAITING_CLARIFICATION" and now["version"] == waiting["version"]
    assert now["silence"]["reminders"] == 2 and now["silence"]["flagged"]


def test_silence_never_closes_a_resolved_case(portal, monkeypatch):
    setup(monkeypatch)
    done = resolved(portal)
    path = base + "/" + done["id"]
    assert portal().get(path).json()["silence"]["kind"] == "CONFIRM_REMINDER"
    for hours in (1.1, 2.2, 3.3, 500):
        clock(monkeypatch, hours)
        remind()
    assert events(done["id"]) == ["silence.reminder"] * 2 + ["silence.flagged"]
    run("notify")
    assert messages(done["id"], "CONFIRM_REMINDER") == 2
    now = portal().get(path).json()
    assert now["status"] == "RESOLVED" and now["version"] == done["version"]
    with db() as s:
        assert s.one("select resolved from grievances where id=:g", g=done["id"])["resolved"]
    assert act(portal(), now, "reopen", note="Still broken").json()["status"] == "REOPENED"
    assert portal().get(path).json()["silence"] is None


def test_urgent_case_is_flagged_at_the_first_missed_reply(portal, monkeypatch):
    setup(monkeypatch)
    g = send(portal()).json()
    act(portal("reviewer"), g, "clarify", note="Is anyone hurt?")
    with db.begin() as s:
        s.run("update grievances set priority='CRITICAL' where id=:g", g=g["id"])
    clock(monkeypatch, 1.1)
    assert remind() == 1
    assert events(g["id"]) == ["silence.reminder", "silence.flagged"]
    clock(monkeypatch, 2.2)
    assert remind() == 1
    clock(monkeypatch, 9)
    assert remind() == 0
    assert events(g["id"]) == ["silence.reminder", "silence.flagged", "silence.reminder"]
    assert portal().get(base + "/" + g["id"]).json()["status"] == "AWAITING_CLARIFICATION"


def test_a_reply_ends_the_wait_and_a_new_question_starts_again(portal, monkeypatch):
    setup(monkeypatch)
    g = send(portal()).json()
    waiting = act(portal("reviewer"), g, "clarify", note="Which street?").json()
    clock(monkeypatch, 1.1)
    assert remind() == 1
    answered = act(portal(), waiting, "reply", note="Main road near the gate").json()
    assert answered["status"] == "TRIAGE"
    assert portal().get(base + "/" + g["id"]).json()["silence"] is None
    clock(monkeypatch, 30)
    assert remind() == 0
    again = act(portal("reviewer"), answered, "clarify", note="Which side?").json()
    seen = portal().get(base + "/" + g["id"]).json()["silence"]
    assert seen["reminders"] == 0 and not seen["flagged"], "Old reminders belong to the old wait"
    assert again["status"] == "AWAITING_CLARIFICATION"


def test_a_person_may_stop_waiting(portal, monkeypatch):
    setup(monkeypatch)
    g = send(portal()).json()
    waiting = act(portal("reviewer"), g, "clarify", note="Which street?").json()
    assert act(portal(), waiting, "proceed", note="No answer").status_code == 403
    assert act(portal("ROADS"), waiting, "proceed", note="No answer").status_code in (403, 404)
    assert act(portal("reviewer"), waiting, "proceed").status_code == 422
    moved = act(portal("reviewer"), waiting, "proceed", note="No answer after two reminders")
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "TRIAGE"
    assert act(portal("reviewer"), moved.json(), "proceed", note="Again").status_code == 409
    assert act(portal("reviewer"), moved.json(), "assign", route=route).status_code == 200


def test_a_retry_makes_one_grievance(portal):
    c = portal()
    first = send(c, k="offline-retry").json()
    again = [send(c, k="offline-retry").json() for _ in range(3)]
    assert all(g["id"] == first["id"] for g in again)
    with db() as s:
        assert s.one("select count(*) n from grievances")["n"] == 1
