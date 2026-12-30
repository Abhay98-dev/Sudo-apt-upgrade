from time import monotonic
from types import SimpleNamespace

import psycopg
import pytest
from sqlalchemy.exc import OperationalError
from structlog.testing import capture_logs
from test_agents import confirm, draft

from app.core import database
from app.core.metrics import begin

pytest_plugins = ["test_agents"]


def warm():
    """Leave one connection that was used a moment ago in the pool."""
    with database.reads() as s:
        s.one("select 1")


def test_read_costs_one_round_trip(portal):
    warm()
    work = begin()
    with database.reads() as s:
        s.one("select 1")
        s.one("select 2")
    fields = work.fields()
    assert fields["queries"] == 2
    assert fields["db_trips"] == 2


def test_transaction_still_begins_and_commits(portal):
    warm()
    work = begin()
    with database.db.begin() as s:
        s.one("select 1")
    assert work.fields()["db_trips"] == 3  # BEGIN, the query and COMMIT
    with database.db() as s:
        level = s.connection().get_isolation_level()
    assert level == "READ COMMITTED"


@pytest.mark.parametrize(
    "query",
    [
        "insert into users values(1)",
        "update grievances set version=1",
        "delete from users",
        "select 1 from grievances for update",
        "select 1 from grievances for no key update",
        "select 1 from grievances for share",
        "select pg_advisory_xact_lock(1)",
    ],
)
def test_read_session_refuses_writes_and_locks(query):
    with database.reads() as s, pytest.raises(RuntimeError):
        s.run(query)


def test_idle_connection_is_tested_and_busy_one_is_not(monkeypatch):
    calls = []
    monkeypatch.setattr(
        type(database.engine.dialect), "do_ping", lambda self, c: calls.append(c) or True
    )
    ping = database.connect("postgresql://nobody@127.0.0.1:1/none").dialect.do_ping
    busy = SimpleNamespace(closed=False, last_used=monotonic())
    idle = SimpleNamespace(closed=False, last_used=monotonic() - database.FRESH_SECONDS - 1)
    assert ping(busy) and calls == []
    assert ping(idle) and calls == [idle]
    assert ping(SimpleNamespace(closed=True, last_used=monotonic())) is False


def test_dropped_connection_does_not_poison_the_pool(portal):
    database.engine.dispose()
    with database.reads() as s:
        pid = s.one("select pg_backend_pid() pid")["pid"]
    # Something else, such as the pooler, closes the connection while it waits in the pool.
    with psycopg.connect(database.settings.database_url, autocommit=True) as other:
        other.execute("select pg_terminate_backend(%s, 2000)", (pid,))
    with pytest.raises(OperationalError), database.reads() as s:
        s.one("select 1")
    with database.reads() as s:
        assert s.one("select 1 n")["n"] == 1


def test_request_log_has_route_template_and_no_private_values(portal):
    client = portal("citizen")
    with capture_logs() as logs:
        r = client.get("/api/v1/grievances/11111111-1111-1111-1111-111111111111?note=private-words")
    assert r.status_code == 404
    entry = next(x for x in logs if x["event"] == "request")
    assert entry["route"].endswith("/grievances/{gid}")
    assert entry["method"] == "GET"
    assert entry["queries"] >= 1
    assert "private-words" not in str(logs) and "11111111-1111" not in str(logs)


def test_request_log_counts_every_queued_job(master):
    def queued():
        with database.reads() as s:
            return s.one("select count(*) n from outbox_events")["n"]

    citizen = master()
    report = draft(citizen)
    before = queued()
    with capture_logs() as logs:
        assert confirm(citizen, report).is_success
    added = queued() - before
    assert added >= 1
    assert sum(x.get("jobs", 0) for x in logs if x["event"] == "request") == added
