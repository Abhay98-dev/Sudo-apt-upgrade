"""Prepare an isolated local V1 rehearsal without changing the original database."""

import argparse
import os

from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.ai.providers import space
from app.catalog import current, install, read
from app.core.database import Store, connect, db, settings
from app.modules.common import lock


def local_name(url):
    target = make_url(url)
    if target.host not in {"localhost", "127.0.0.1", "::1"} or target.query or not target.database:
        raise ValueError("Use an explicit local PostgreSQL URL without query parameters")
    return target.database


def prepare(source, target, org, model):
    snapshot = read()
    rev, _, master, _ = snapshot
    lock(target, f"master:{org}")
    previous = current(target, org)
    if previous and previous["revision"] != rev:
        raise ValueError("Target already has a different policy. Use a separate V1 database.")
    install(target, org, snapshot)
    if not source:
        return
    if not source.one(
        "select 1 from catalogs where org=:o and revision=:r and generation=1", o=org, r=rev
    ):
        raise ValueError("Source has no matching official V1 revision")
    # Only copy identical synthetic inputs. Never move citizens, auth, live cases or learned data.
    args = {"o": org, "r": rev, "m": model}
    labels = source.rows(
        """select e.code,l.data,e.embedding::text vec from category_embeddings e
        join master l using(org,revision,code) where e.org=:o and e.revision=:r and e.model=:m
        and vector_dims(e.embedding)=768 and vector_norm(e.embedding)>0""",
        **args,
    )
    target.many(
        """insert into category_embeddings(org,revision,code,model,embedding)
        values(:o,:r,:c,:m,cast(:v as vector)) on conflict do nothing""",
        [
            dict(args, c=row["code"], v=row["vec"])
            for row in labels
            if master.get(row["code"]) == row["data"]
        ],
    )
    history = source.rows(
        """select p.ref,h.description,h.category,e.embedding::text vec from precedents p
        join historical_cases h on h.org=p.org and h.id=p.case_id
        join historical_case_embeddings e on e.org=h.org and e.id=h.id
        where p.org=:o and p.revision=:r and e.model=:m and h.source='SYNTHETIC'
        and vector_dims(e.embedding)=768 and vector_norm(e.embedding)>0""",
        **args,
    )
    target.many(
        """insert into historical_case_embeddings(org,id,model,embedding)
        select h.org,h.id,:m,cast(:v as vector) from precedents p
        join historical_cases h on h.org=p.org and h.id=p.case_id
        where p.org=:o and p.revision=:r and p.ref=:ref and h.source='SYNTHETIC'
        and h.category=:c and h.description=:q on conflict do nothing""",
        [
            dict(args, ref=row["ref"], c=row["category"], q=row["description"], v=row["vec"])
            for row in history
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--reuse-local-vectors",
        action="store_true",
        help="Read existing vectors from CIVIC_SOURCE_DATABASE_URL",
    )
    args = parser.parse_args()
    if settings.app_env != "demo" or not local_name(settings.database_url).endswith("_demo"):
        parser.error("Requires APP_ENV=demo and a local target database ending in _demo")
    with db.begin() as target:
        if args.reuse_local_vectors:
            url = os.environ.get("CIVIC_SOURCE_DATABASE_URL")
            if (
                not settings.embedding_model
                or not url
                or local_name(url) == local_name(settings.database_url)
            ):
                parser.error(
                    "Configure EMBEDDING_MODEL and a different local CIVIC_SOURCE_DATABASE_URL"
                )
            engine = connect(url)
            try:
                with sessionmaker(engine, class_=Store)() as source:
                    source.run("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                    prepare(source, target, settings.org_id, space())
            finally:
                engine.dispose()
        else:
            prepare(None, target, settings.org_id, space())
    print("V1 ready. Run python -m app.preflight --judge to verify coverage.")


if __name__ == "__main__":
    main()
