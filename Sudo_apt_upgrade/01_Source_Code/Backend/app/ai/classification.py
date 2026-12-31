"""Opt-in retrieval of category labels from a complete active snapshot."""

from functools import lru_cache

from app.ai import providers
from app.ai.telemetry import span
from app.core.database import db, settings


def accepted(hits):
    """Trust the best label only when it is close enough and clearly ahead."""
    if not hits or hits[0]["score"] < settings.category_threshold:
        return False
    return len(hits) == 1 or hits[0]["score"] - hits[1]["score"] >= settings.category_margin


def rank(org, revision, text, correlation, cache):
    """Return the accepted category code with its measured score, or None."""
    from app.ai import embedding_backup

    for provider in (providers, embedding_backup):
        if provider is embedding_backup and not settings.local_embedding_model:
            break
        hit = _rank(org, revision, text, correlation, cache, provider)
        if hit or "vector" in cache:
            return hit
    return None


def _rank(org, revision, text, correlation, cache, provider):
    args = {"o": org, "r": revision, "m": provider.space()}
    with db() as s:
        missing = s.one(
            """select 1 from master m where org=:o and revision=:r and not exists
            (select 1 from category_embeddings e where e.org=m.org and e.revision=m.revision and e.code=m.code and model=:m) limit 1""",
            **args,
        )
    if missing:
        return None
    with span(correlation, "category.search") as metadata:
        try:
            usage = []
            with span(correlation, "embedding", usage):
                vector = provider.embed(text, usage)
        except providers.Unavailable:
            metadata["result"] = "unavailable"
            return None
        with db() as s:
            hits = s.rows(
                """select code,1-(embedding <=> cast(:v as vector)) score
                from category_embeddings where org=:o and revision=:r and model=:m
                order by score desc,code limit 2""",
                v=str(vector),
                **args,
            )
        cache["vector"] = vector
        cache["space"] = provider.space()
        cache["classifier"] = (
            settings.embedding_model if provider is providers else settings.local_embedding_model
        )
        if not hits:
            return None
        metadata["confidence"] = hits[0]["score"]
        if accepted(hits):
            return hits[0]["code"], min(1, hits[0]["score"])
    return None


def suggest(text, examples):
    """Require corroboration from a single category. Never authorize an action."""
    from rapidfuzz.fuzz import token_sort_ratio

    words = text.casefold()
    if len(words.split()) < 4:
        return None
    best = {}
    for category, description in examples:
        score = token_sort_ratio(words, description.casefold(), score_cutoff=68)
        best[category] = max(best.get(category, 0), score)
    top = sorted(((v, k) for k, v in best.items()), reverse=True)[:2]
    if top and top[0][0] >= 82 and (len(top) == 1 or top[0][0] - top[1][0] >= 10):
        return top[0][1]
    return None


@lru_cache(maxsize=4)
def examples_for(org, revision):
    """Only cache immutable synthetic reference descriptions. Scope to one catalog."""
    from app.modules.common import sensitive

    with db() as s:
        rows = s.rows(
            """select h.category,h.description from precedents p
        join historical_cases h on h.org=p.org and h.id=p.case_id
        join catalogs c on c.org=p.org and c.revision=p.revision
        where c.active and p.org=:o and p.revision=:r and h.source='SYNTHETIC'
        order by p.ref limit 2000""",
            o=org,
            r=revision,
        )
        return tuple(
            (r["category"], r["description"]) for r in rows if not sensitive(r["description"])
        )
