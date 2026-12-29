import shutil
from datetime import datetime, timedelta

import pytest
from test_agents import confirm, draft, master  # noqa: F401
from test_cases import base

from app.catalog import ROOT, current, read
from app.core.database import db, settings
from app.modules.policy import resolve

PACK = ROOT.parent / "policy"
URL = "/api/v1/admin/policy-updates"


def activate(master, n):  # noqa: F811
    r = master("admin").post(URL, json={"version": f"V{n}"})
    assert r.status_code == 200, r.text
    return r.json()["changed"]


def test_live_pothole(master, tmp_path):  # noqa: F811
    g = confirm(master(), draft(master(), "C001", "Potholes / damaged roads")).json()
    gid = g["id"]
    path = f"{base}/{gid}"
    assert master().post(URL, json={"version": "V2"}).status_code == 403
    assert master("admin").post(URL, json={"version": "V3"}).status_code == 422
    for v, (department, days, names) in enumerate(
        [
            ("D001", 5, []),
            ("D021", 4, ["landmark"]),
            ("D021", 2, ["landmark", "access_blocked"]),
            ("D021", 3, ["landmark", "access_blocked", "days_seen"]),
        ],
        1,
    ):
        if v > 1:
            assert activate(master, v)
            assert not activate(master, v)
        r = master().get(path).json()
        assert r["id"] == gid and datetime.fromisoformat(r["created"]) == datetime.fromisoformat(
            g["created"]
        )
        p = r["policy"]
        assert p["department_id"] == department
        assert datetime.fromisoformat(r["due"]) - datetime.fromisoformat(g["created"]) == timedelta(
            days=days
        )
        assert [q["field_id"] for q in p["missing"]] == names
        if v == 2:
            dest = tmp_path / "V3"
            shutil.copytree(PACK / "V3", dest)
            for file, match in [
                ("duplicate_id", "row 52.*duplicate"),
                ("unknown_field", "row 8.*floor_number"),
                ("unknown_department", "row 9.*D999"),
                ("unsafe_closure", "row 18.*protected"),
            ]:
                shutil.copyfile(
                    PACK / "invalid_V3" / (file + ".csv"), dest / "grievance_category_master.csv"
                )
                with pytest.raises(ValueError, match=match):
                    read(dest)
                with db() as s:
                    assert current(s, settings.org_id)["generation"] == 2
    assert master("admin").post(URL, json={"version": "V2"}).status_code == 422
    answers = path + "/policy-answers"
    assert (
        master()
        .post(answers, json={"version": r["version"], "answers": {"days_seen": True}})
        .status_code
        == 422
    )
    assert (
        master()
        .post(
            answers,
            json={
                "version": r["version"],
                "answers": {"landmark": "Square", "access_blocked": False},
            },
        )
        .is_success
    )
    r = master().get(path).json()
    assert [q["field_id"] for q in r["policy"]["missing"]] == ["days_seen"]
    assert (
        master()
        .post(answers, json={"version": r["version"], "answers": {"days_seen": 3}})
        .is_success
    )
    with db() as s:
        assert s.one("select count(*) n from historical_cases")["n"] < 801
        assert s.one("select count(*) n from policy_changes")["n"] == 3
        assert (
            s.one(
                "select count(*) n from precedents join catalogs using(org,revision) where active"
            )["n"]
            == 800
        )
        assert s.one("select count(*) n from grievances")["n"] == 1


def test_local_policy(master):  # noqa: F811
    activate(master, 2)
    g = confirm(master(), draft(master())).json()
    p = master().get(base + "/" + g["id"]).json()["policy"]
    assert p["require_review"] and p["department_id"] == "D022" and p["sla_days"] == 4
    assert g["status"] == "AWAITING_CLARIFICATION"


def test_policy_validation():
    for v, n in [(2, 11), (3, 17), (4, 21)]:
        cats = read(PACK / f"V{v}")[2]
        assert sum(resolve(m, "", None, {})["protected"] for m in cats.values()) == n
        for m in cats.values():
            for taluka in m["local_rules"]:
                p = resolve(m, taluka, None, {})
                assert p["require_review"] or (not p["protected"] and m["auto_resolution_allowed"])
    p = resolve(
        cats["C001"], "Nanded", None, {"access_blocked": "maybe", "days_seen": -1, "landmark": " "}
    )
    assert len(p["missing"]) == 3 and p["escalation_hours"] == [12, 6]


def test_overdue_assignment_transfer(master, monkeypatch):  # noqa: F811
    from test_cases import act

    from app.modules.registry import Roster, roster
    from app.seed import demo_id

    o = settings.org_id
    with db.begin() as s:
        roster(s, o, Roster(uid=demo_id("WATER"), department="Public Works Department", capacity=5))
    g = confirm(master(), draft(master(), "C001", "Potholes / damaged roads")).json()
    route = {
        "category": "C001",
        "priority": "HIGH",
        "policy_version": 1,
        "officer": str(demo_id("WATER")),
    }
    result = act(master("reviewer"), g, "assign", route=route)
    assert result.is_success, result.text
    with db.begin() as s:
        s.run("update grievances set created=now()-interval '9 days',due=now()-interval '4 days'")
        before = s.one("select count(*) n from historical_cases")["n"]
    assert activate(master, 2)
    assert not activate(master, 2)
    with db() as s:
        r = s.one("select * from grievances")
        assert r["due"] < datetime.now(r["due"].tzinfo)
        assert r["due"] == r["created"] + timedelta(days=4)
        assert r["effective_department"] == "Road Inspection Cell" and r["officer"] is None
        assert s.one("select count(*) n from assignments where ended is null")["n"] == 0
        assert s.one("select count(*) n from outbox_events where kind='department'")["n"] == 1
        assert s.one("select count(*) n from historical_cases")["n"] == before
        assert s.one("select count(*) n from policy_changes")["n"] == 1
        event = s.one("select * from outbox_events where kind='department'")
    assert master("WATER").get(base + "/" + g["id"]).status_code == 404
    from fastapi import HTTPException

    from app.modules import dispatch

    monkeypatch.setattr(settings, "mock_token", "x" * 32)
    monkeypatch.setattr(dispatch, "department_client", lambda: pytest.fail("Obsolete webhook"))
    with pytest.raises(HTTPException, match="obsolete department"):
        dispatch.dispatch(event)


def test_protection_update(master):  # noqa: F811
    old = read()[2]
    later = read(PACK / "V2")[2]
    code = next(
        k
        for k, m in old.items()
        if not m["sensitive"]
        and not m["identity_hiding"]
        and (later[k]["sensitive"] or later[k]["identity_hiding"])
    )
    g = confirm(master(), draft(master(), code, "The service has stopped")).json()
    assert not g["restricted"]
    assert activate(master, 2)
    path = base + "/" + g["id"]
    assert master("admin").get(path).status_code == 404
    assert "The service has stopped" not in master("reviewer").get(path).text
    assert master().get(path).json()["original_text"] == "The service has stopped"


def test_moved_history_and_missing_photo(master):  # noqa: F811
    from uuid import uuid4

    from app.ai.agents import CaseMemory, Context

    g = confirm(master(), draft(master(), "C001", "Potholes / damaged roads")).json()
    activate(master, 2)
    activate(master, 3)
    path = base + "/" + g["id"]
    case = master().get(path).json()
    assert case["policy"]["needs_photo"]
    aid = (
        master().post("/api/v1/uploads/sign", json={"mime": "image/png", "size": 456}).json()["id"]
    )
    payload = {"version": case["version"], "attachment": aid}
    assert master().post(path + "/before-photo", json=payload).status_code == 422
    with db.begin() as s:
        s.run("update attachments set verified=true where id=:id", id=aid)
        sample = s.one("select description from historical_cases where category='C001' limit 1")
        context = Context(
            org=settings.org_id,
            gid=g["id"],
            trace=uuid4(),
            category="C001",
            summary=sample["description"],
        )
        assert CaseMemory().run(s, context, True).history
        assert not s.one("""select 1 from precedents p join catalogs using(org,revision)
        join master m on m.org=p.org and m.revision=p.revision and m.code=p.category
        where active and p.case_id is not null and ((m.data->>'sensitive')::boolean or (m.data->>'identity_hiding')::boolean)""")
    assert master().post(path + "/before-photo", json=payload).is_success
    assert master().post(path + "/before-photo", json=payload).status_code == 409
    assert not master().get(path).json()["policy"]["needs_photo"]
