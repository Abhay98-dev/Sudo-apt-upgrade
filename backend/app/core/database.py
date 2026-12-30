import re
from time import monotonic

from fastapi import Request
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.metrics import TimedPool, trip, watch

# A connection used this recently is not tested again before the next use.
FRESH_SECONDS = 20
CHANGES = re.compile(
    r"\b(insert\s+into|update\s+\w+\s+set|delete\s+from|truncate|nextval"
    r"|for\s+(no\s+key\s+)?update|for\s+(key\s+)?share|pg_\w*advisory\w*)\b",
    re.IGNORECASE,
)


def test_idle_only(engine):
    """Skip the pre-use test of a busy connection: it costs one network round trip."""
    test = engine.dialect.do_ping

    def used(connection, record):
        if connection is not None:
            connection.last_used = monotonic()

    def ping(connection):
        if connection.closed:
            return False
        if monotonic() - getattr(connection, "last_used", 0) < FRESH_SECONDS:
            return True
        trip()
        return test(connection)

    event.listen(engine, "checkin", used)
    engine.dialect.do_ping = ping


def connect(url):
    engine = create_engine(
        url.replace("postgresql://", "postgresql+psycopg://", 1),
        poolclass=TimedPool,
        pool_size=4,
        max_overflow=2,
        # Allow queued dashboard reads to drain without opening more connections.
        pool_timeout=10,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={
            "connect_timeout": 4,
            "prepare_threshold": None,
            "options": "-c search_path=civic,extensions,public -c statement_timeout=10000 -c lock_timeout=5000",
        },
    )
    test_idle_only(engine)
    watch(engine, settings.slow_query_ms)
    return engine


engine = connect(settings.database_url)


class Store(Session):
    def run(self, query, **params):
        return self.execute(text(query), params)

    def one(self, query, **params):
        return self.run(query, **params).mappings().first()

    def rows(self, query, **params):
        return self.run(query, **params).mappings().all()

    def many(self, query, rows):
        """Run one write for many rows. The driver pipelines them, so the network cost is
        a couple of round trips however many rows there are."""
        if rows:
            self.execute(text(query), rows)


class Batch:
    """Collect writes that do not read each other's results, then send them together.

    Statements with the same SQL keep their order. Different statements run in the order
    in which each SQL text was first used.
    """

    def __init__(self, s):
        self.s = s
        self.writes = {}

    def run(self, query, **params):
        self.writes.setdefault(query, []).append(params)

    def flush(self):
        writes, self.writes = self.writes, {}
        for query, rows in writes.items():
            self.s.many(query, rows)


db = sessionmaker(engine, class_=Store)


class ReadStore(Store):
    """Reads without BEGIN and ROLLBACK, which each cost a network round trip.

    PostgreSQL already gives every statement its own snapshot at READ COMMITTED, so
    results do not change. A write or a lock here would not be atomic, so it is refused.
    """

    def run(self, query, **params):
        if CHANGES.search(query):
            raise RuntimeError("Use a transaction for writes and locks")
        return super().run(query, **params)


# These share the pool above; only the transaction mode differs.
instant = engine.execution_options(isolation_level="AUTOCOMMIT")
reads = sessionmaker(instant, class_=ReadStore)
# For a write that is one single statement. PostgreSQL makes one statement atomic and keeps
# its row locks until it ends, so BEGIN and COMMIT would only add two network round trips.
# Every statement is saved at once: use `db` when two statements must succeed together.
single = sessionmaker(instant, class_=Store)


def session(request: Request):
    with (reads if request.method in ("GET", "HEAD") else db)() as s:
        yield s
