"""Decision confidence: how sure the AI is, blended with how past cases voted."""

from app.core.config import settings

VOTES = 5


def neighbours(s, org, revision, category, vector, model):
    """Read the similarity of the closest curated case in this category, and how
    many of the closest five curated cases, over all categories, are in it.

    Only imported cases vote. Cases learned from citizens stay advisory.
    """
    if not vector or not model:
        return {"best": 0.0, "agree": 0}
    row = s.one(
        """with near as materialized (
          select p.category,p.case_id,e.embedding <=> cast(:v as vector) distance
          from precedents p join historical_case_embeddings e
            on e.org=p.org and e.id=p.case_id and e.model=:m
          where p.org=:o and p.revision=:r),
        top as (select category from near order by distance,case_id limit :n)
        select (select count(*) from top where category=:c) agree,
          (select 1-min(distance) from near where category=:c) best""",
        o=org,
        r=revision,
        c=category,
        v=str(vector),
        m=model,
        n=VOTES,
    )
    return {"best": float(row["best"] or 0), "agree": row["agree"]}


def blend(ai, agree):
    """Weigh the two parts. A vote that is missing counts as a vote against."""
    ai = min(max(float(ai or 0), 0), 1)
    total = settings.ai_weight * ai + settings.history_weight * agree / VOTES
    return {"ai": round(ai, 4), "agree": agree, "of": VOTES, "total": round(total, 4)}


def enough(score):
    return bool(score) and score["total"] >= settings.decision_threshold
