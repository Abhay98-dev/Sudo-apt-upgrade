"""Where the time of one request or one background job goes.

Only counts, milliseconds and fixed names are recorded. Complaint text, identities,
tokens and query parameters never reach this module: SQL is logged with its
placeholders, and routes are logged as templates such as /grievances/{gid}.
"""

import re
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

import structlog
from sqlalchemy import event
from sqlalchemy.pool import QueuePool

log = structlog.get_logger()
current = ContextVar("work", default=None)
PARTS = ("auth", "pool", "db", "external", "redis")


class Work:
    """Shared by every thread that serves one request, because contexts are copied."""

    __slots__ = ("jobs", "ms", "queries", "started", "trips")

    def __init__(self):
        self.started = perf_counter()
        self.queries = self.trips = self.jobs = 0
        self.ms = dict.fromkeys(PARTS, 0.0)

    def fields(self):
        """`auth` contains its own share of `db` and `pool`; the other parts do not overlap."""
        total = 1000 * (perf_counter() - self.started)
        spent = {part + "_ms": round(self.ms[part], 1) for part in PARTS}
        return {
            "ms": round(total),
            "queries": self.queries,
            "db_trips": self.trips,
            "jobs": self.jobs,
            **spent,
        }


def begin():
    work = Work()
    current.set(work)
    return work


@contextmanager
def spent(part):
    start = perf_counter()
    try:
        yield
    finally:
        if work := current.get():
            work.ms[part] += 1000 * (perf_counter() - start)


def trip():
    if work := current.get():
        work.trips += 1


def shape(statement):
    return re.sub(r"\s+", " ", statement).strip()[:160]


class TimedPool(QueuePool):
    """Counts the wait for a free connection, including opening or checking it."""

    def connect(self):
        with spent("pool"):
            return super().connect()


def watch(engine, slow_ms):
    """Count every statement and every extra round trip made on this engine."""

    def before(conn, cursor, statement, parameters, context, many):
        raw = conn.connection.driver_connection
        # psycopg sends BEGIN on its own before the first statement of a transaction.
        if not raw.autocommit and raw.info.transaction_status == 0:
            trip()
        conn.info["query_started"] = perf_counter()

    def after(conn, cursor, statement, parameters, context, many):
        finish(conn.info.pop("query_started", None), statement)
        if "insert into outbox_events" in statement and (work := current.get()):
            work.jobs += len(parameters) if many else 1

    def failed(context):
        if context.connection is not None:
            finish(
                context.connection.info.pop("query_started", None), context.statement or "", True
            )

    def finish(start, statement, error=False):
        if start is None:
            return
        ms = 1000 * (perf_counter() - start)
        if work := current.get():
            work.queries += 1
            work.trips += 1
            work.ms["db"] += ms
        if ms >= slow_ms:
            log.warning("slow_query", ms=round(ms), failed=error, statement=shape(statement))

    event.listen(engine, "before_cursor_execute", before)
    event.listen(engine, "after_cursor_execute", after)
    event.listen(engine, "handle_error", failed)

    def counted(method):
        def call(connection):
            raw = getattr(connection, "driver_connection", connection)
            # psycopg answers from memory when no transaction is open.
            sent = raw.info.transaction_status != 0
            start = perf_counter()
            try:
                return method(connection)
            finally:
                if sent and (work := current.get()):
                    work.trips += 1
                    work.ms["db"] += 1000 * (perf_counter() - start)

        return call

    engine.dialect.do_commit = counted(engine.dialect.do_commit)
    engine.dialect.do_rollback = counted(engine.dialect.do_rollback)
