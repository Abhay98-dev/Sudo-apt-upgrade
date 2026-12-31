"""Optional local 768-dimensional model with an independent retrieval space."""

import json

import httpx

from app.ai import providers
from app.core.database import db, settings


def space():
    if not settings.local_embedding_model:
        raise providers.Unavailable("Local embedding model disabled")
    return "ollama:" + settings.local_embedding_model + ":768:v1"


def embed(text, usage):
    space()
    record = {"provider": "local_embedding", "model": settings.local_embedding_model}
    usage.append(record)
    try:
        with httpx.Client(
            trust_env=False, follow_redirects=False, timeout=settings.provider_timeout
        ) as client:
            reply = client.post(
                f"http://127.0.0.1:{settings.local_embedding_port}/api/embed",
                json={
                    "model": settings.local_embedding_model,
                    "input": text[:3000],
                    "truncate": False,
                },
            )
            record["status"] = reply.status_code
            reply.raise_for_status()
            return providers.vector({"embedding": {"values": reply.json()["embeddings"][0]}})
    except (httpx.HTTPError, KeyError, ValueError, TypeError, IndexError) as exc:
        record["error"] = type(exc).__name__
        raise providers.Unavailable("Local embedding unavailable") from None


def recover(org, revision, text, usage, cached=None):
    # Only an exact match to the original indexed input can reuse a vector.
    # Never use the nearest case's vector as if it were the query embedding.
    with db() as s:
        existing = s.one(
            """select e.embedding::text vec from catalogs c
            join precedents p using(org,revision)
            join historical_cases h on h.org=p.org and h.id=p.case_id
            join historical_case_embeddings e on e.org=h.org and e.id=h.id
            where c.active and c.org=:o and c.revision=:r and h.source='SYNTHETIC'
            and e.model=:m and h.description=:q
            union all
            select e.embedding::text from catalogs c join master l using(org,revision)
            join category_embeddings e using(org,revision,code)
            where c.active and c.org=:o and c.revision=:r and e.model=:m
            and (l.data->>'category')||' / '||(l.data->>'subcategory')=:q
            and not (l.data->>'sensitive')::boolean and not (l.data->>'identity_hiding')::boolean
            limit 1""",
            o=org,
            r=revision,
            m=providers.space(),
            q=text,
        )
        if existing:
            try:
                return providers.vector(
                    {"embedding": {"values": json.loads(existing["vec"])}}
                ), providers.space()
            except ValueError:
                pass
        model = space()
        ready = s.one(
            """select count(*) total, count(e.id) indexed
          from precedents p join catalogs c using(org,revision)
          left join historical_case_embeddings e on e.org=p.org and e.id=p.case_id and e.model=:m
          where c.active and p.org=:o and p.revision=:r and p.case_id is not null""",
            o=org,
            r=revision,
            m=model,
        )
    if not ready["total"] or ready["total"] != ready["indexed"]:
        raise providers.Unavailable("Incomplete local index")
    if cached and cached["embedding_model"] == model and cached["vec"]:
        try:
            return providers.vector({"embedding": {"values": json.loads(cached["vec"])}}), model
        except ValueError:
            pass
    return embed(text, usage), model
