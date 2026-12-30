from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


def connect(url):
    return create_engine(
        url.replace("postgresql://", "postgresql+psycopg://", 1),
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


def session():
    with db() as s:
        yield s
