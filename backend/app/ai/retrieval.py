import json
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.ai.guard import screen
from app.ai.providers import embed, space
from app.core.database import db, settings
from app.modules.common import mask, sensitive


class Historical(BaseModel):
    id: UUID
    category: str
    description: str = Field(max_length=1500)
    outcome: str = Field(max_length=500)
    hours: float = Field(gt=0)
    source: Literal["SYNTHETIC", "APPROVED_ANONYMIZED"]


def search(s, org, category, v):
    args = {"o": org, "c": category, "v": str(v), "m": space()}
    cases = s.rows(
        """select h.id,h.hours,h.source,h.outcome,h.description,1-(embedding <=> cast(:v as vector)) similarity
    from historical_cases h join historical_case_embeddings using(org,id) where org=:o and category=:c and model=:m
    order by embedding <=> cast(:v as vector) limit 5""",
        **args,
    )
    policies = s.rows(
        """select section,version,content,1-(embedding <=> cast(:v as vector)) similarity from policy_chunks
    where org=:o and category=:c and model=:m and version=(select max(version) from policy_rules where org=:o and category=:c)
    order by embedding <=> cast(:v as vector) limit 3""",
        **args,
    )
    history, held = screen([dict(r, id=str(r["id"])) for r in cases], "description", "outcome")
    for r in history:
        r.pop("description")
    named = [dict(r, id=f"{category} policy section {r['section']}") for r in policies]
    references, held_rules = screen(named, "content")
    for r in references:
        r.pop("id")
    return {"history": history, "references": references, "withheld": held + held_rules}


def ingest(path, with_vectors):
    org = settings.org_id
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        h = Historical.model_validate_json(line)
        if (
            sensitive(h.description + h.outcome)
            or screen([h.model_dump()], "description", "outcome")[1]
        ):
            continue
        with db.begin() as s:
            policy = s.one(
                "select * from policy_rules where org=:o and category=:c order by version desc limit 1",
                o=org,
                c=h.category,
            )
            if not policy or policy["restricted"] or not policy["active"]:
                continue
            s.one(
                """insert into historical_cases values(:o,:id,:category,:description,:outcome,:hours,:source)
            on conflict do nothing returning id""",
                o=org,
                **h.model_copy(
                    update={"description": mask(h.description), "outcome": mask(h.outcome)}
                ).model_dump(),
            )
            saved = s.one(
                """select description from historical_cases h where org=:o and id=:i and not exists
            (select 1 from historical_case_embeddings where org=:o and id=:i and model=:m)""",
                o=org,
                i=h.id,
                m=space(),
            )
        if with_vectors and saved:
            v = embed(saved["description"], [])
            with db.begin() as s:
                s.run(
                    "insert into historical_case_embeddings values(:o,:i,:m,cast(:v as vector)) on conflict do nothing",
                    o=org,
                    i=h.id,
                    m=space(),
                    v=json.dumps(v),
                )
    if with_vectors:
        index_rules(org)


def index_rules(org):
    with db() as s:
        rules = s.rows(
            """select distinct on(category) p.category,p.version,p.department,hours,p.restricted,p.active from policy_rules p join sla_rules using(org,category,version) where org=:o and priority='MEDIUM' order by category,version desc""",
            o=org,
        )
    for p in rules:
        if p["restricted"] or not p["active"]:
            continue
        text = f"{p['department']} handles {p['category']}. Medium priority deadline in hours {p['hours']}."
        for section, chunk in enumerate(text[i : i + 500] for i in range(0, len(text), 500)):
            v = embed(chunk, [])
            with db.begin() as s:
                s.run(
                    "insert into policy_chunks values(:o,:c,:ver,:n,:text,:m,cast(:v as vector)) on conflict do nothing",
                    o=org,
                    c=p["category"],
                    ver=p["version"],
                    n=section,
                    text=chunk,
                    m=space(),
                    v=str(v),
                )


if __name__ == "__main__":
    import sys

    ingest(sys.argv[1], "--embed" in sys.argv)
