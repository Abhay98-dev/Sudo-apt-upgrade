import pytest
from sqlalchemy import event
from test_agents import confirm, draft, master  # noqa: F401
from test_cases import base
from test_policy import URL, activate

from app.catalog import current
from app.core.database import db, engine, settings


def listing(master):  # noqa: F811
    r = master("admin").get(URL)
    assert r.status_code == 200, r.text
    return r.json()


def test_every_version_is_listed(master):  # noqa: F811
    assert master().get(URL).status_code == 403
    rows = listing(master)
    assert [r["generation"] for r in rows] == [1, 2, 3, 4]
    assert [r["status"] for r in rows] == ["active", "available", "locked", "locked"]
    assert [r["categories"] for r in rows] == [30, 40, 50, 60]
    assert rows[0]["created"] and not rows[1]["created"]
    assert not any(r["error"] or r["files_changed"] for r in rows)
    v2 = rows[1]["changes"]
    assert v2["departments"][0] == {
        "code": "C001",
        "title": "Potholes / damaged roads",
        "before": "D001 Public Works Department",
        "after": "D021 Road Inspection Cell",
    }
    # The supplied files give potholes 5, 4, 2 and 3 days.
    sla = [
        next(c for c in r["changes"]["sla"] if c["code"] == "C001") for r in rows if r["changes"]
    ]
    assert [(c["before"], c["after"]) for c in sla] == [(5, 4), (4, 2), (2, 3)]
    assert next(c for c in rows[3]["changes"]["fields"] if c["code"] == "C001")["after"] == [
        "landmark",
        "access_blocked",
        "days_seen",
    ]
    assert len(rows[1]["changes"]["added"]) == 10

    for n in (2, 3, 4):
        assert activate(master, n)
        rows = listing(master)
        assert [r["status"] for r in rows[:n]] == ["superseded"] * (n - 1) + ["active"]
        assert rows[n - 1]["created"]
        assert [r["status"] for r in rows[n:]] == ["available", "locked"][: 4 - n]


def test_changed_files_are_flagged(master):  # noqa: F811
    with db() as s:
        # An installed revision that no longer matches the files on disk.
        s.run(
            """insert into catalogs(org,revision,generation,active)
            values(:o,'other-files',2,false)""",
            o=settings.org_id,
        )
        s.commit()
    row = listing(master)[1]
    assert row["status"] == "superseded" and row["files_changed"]


def test_invalid_files_are_refused(master):  # noqa: F811
    url = URL + "/rejected"
    assert master().get(url).status_code == 403
    rows = master("admin").get(url).json()
    assert [r["fixture"] for r in rows] == [
        "duplicate_id",
        "unknown_department",
        "unknown_field",
        "unsafe_closure",
    ]
    assert all(r["rejected"] and "row" in r["reason"] for r in rows)
    with db() as s:
        assert current(s, settings.org_id)["generation"] == 1


def test_failed_activation_changes_nothing(master, monkeypatch):  # noqa: F811
    gid = confirm(master(), draft(master(), "C001", "Potholes / damaged roads")).json()["id"]
    before = master().get(f"{base}/{gid}").json()

    from app.modules import live_policy

    real = live_policy.refresh

    def fail(*args):
        real(*args)
        raise ValueError("Stopped after every write")

    with monkeypatch.context() as m:
        m.setattr(live_policy, "refresh", fail)
        assert master("admin").post(URL, json={"version": "V2"}).status_code == 422
    assert [r["status"] for r in listing(master)][:2] == ["active", "available"]
    after = master().get(f"{base}/{gid}").json()
    assert (after["due"], after["version"], after["policy"]) == (
        before["due"],
        before["version"],
        before["policy"],
    )
    assert activate(master, 2)


@pytest.mark.parametrize("cases", [1, 6])
def test_activation_round_trips_do_not_grow(master, cases):  # noqa: F811
    for n in range(cases):
        confirm(master(), draft(master(), "C001", f"Potholes / damaged roads {n}"))
    count = []

    def seen(*args):
        count.append(1)

    event.listen(engine, "before_cursor_execute", seen)
    try:
        assert activate(master, 2)
    finally:
        event.remove(engine, "before_cursor_execute", seen)
    assert len(count) <= 45
