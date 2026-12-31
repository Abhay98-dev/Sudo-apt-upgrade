"""Validate complete CSV snapshots before opening a write transaction."""

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from app.core.database import db, settings
from app.modules.common import lock, mask, sensitive
from app.modules.registry import configure_all
from app.modules.schemas import Policy

ROOT = Path(__file__).resolve().parents[2] / "datasets/official"


def read(root=ROOT):
    from app.modules.policy import read_policy, table

    root = Path(root)
    generation = {"V2": 2, "V3": 3, "V4": 4}.get(root.name, 1)
    departments, master = read_policy(root, generation)
    # Updates carry no new historical observations. V1 owns their original references.
    if generation > 1:
        rev = hashlib.sha256(
            json.dumps([generation, departments, master], sort_keys=True).encode()
        ).hexdigest()
        return rev, departments, master, {}
    history = table(
        root,
        "mock_grievance_history",
        "grievance_id",
        "complaint_text category_id department_id submission_date status broad_location_taluka data_origin sla_days",
        "sensitive identity_hiding ai_auto_closed",
    )
    for k, h in history.items():
        if (
            h["category_id"] not in master
            or h["department_id"] not in departments
            or h["department_id"] != master[h["category_id"]]["responsible_department_id"]
            or h["data_origin"] != "SYNTHETIC_DEMO"
        ):
            raise ValueError(f"Invalid reference {k}")
        submitted = date.fromisoformat(h["submission_date"])
        if h["resolution_date"]:
            h["hours"] = (date.fromisoformat(h["resolution_date"]) - submitted).days * 24
            if h["hours"] < 0 or not h["resolution_text"]:
                raise ValueError(f"Invalid resolution {k}")
        elif h["status"] in ("Resolved", "Closed"):
            raise ValueError(f"Missing resolution {k}")
    rev = hashlib.sha256(
        json.dumps([departments, master, history], sort_keys=True).encode()
    ).hexdigest()
    return rev, departments, master, history


def current(s, o):
    return s.one("select revision,generation from catalogs where org=:o and active", o=o)


def rules(s, o):
    return {
        r["code"]: {
            **r["data"],
            "version": r["version"],
            "revision": r["revision"],
            "talukas": r["talukas"],
            "channel": r["channel"],
        }
        for r in s.rows(
            """select m.*,d.data->'talukas' talukas,d.data->>'mock_webhook_id' channel from master m join catalogs using(org,revision) join directory d on d.org=m.org and d.revision=m.revision and d.code=m.dept where m.org=:o and active""",
            o=o,
        )
    }


def install(s, o, snapshot):
    rev, depts, cats, history = snapshot
    lock(s, f"master:{o}")
    generation = next(iter(cats.values())).get("generation", 1)
    previous = current(s, o)
    if previous and previous["revision"] == rev:
        return False
    prior = previous["generation"] if previous else 0
    if generation != prior + 1 and not (generation == prior == 1):
        raise ValueError(f"Expected V{prior + 1}, received V{generation}")
    if generation > 1 and not set(rules(s, o)) <= set(cats):
        raise ValueError("Snapshot drops existing categories")
    if s.one("select 1 from catalogs where org=:o and revision=:v", o=o, v=rev):
        raise ValueError("Cannot reactivate a retired snapshot")
    s.run(
        "insert into organizations values(:o,'HackFusion synthetic district') on conflict do nothing",
        o=o,
    )
    s.run("update catalogs set active=false where org=:o", o=o)
    s.run(
        "insert into catalogs(org,revision,generation) values(:o,:v,:n)", o=o, v=rev, n=generation
    )
    s.many(
        "insert into departments(org,name) values(:o,:d) on conflict do nothing",
        [{"o": o, "d": d["department_name"]} for d in depts.values()],
    )
    s.many(
        "insert into directory values(:o,:v,:k,cast(:d as jsonb))",
        [{"o": o, "v": rev, "k": k, "d": json.dumps(d)} for k, d in depts.items()],
    )
    versions = configure_all(
        s,
        o,
        [
            Policy(
                category=k,
                department=m["responsible_department"],
                hours=m["sla_days"] * 24,
                review=m["sensitive"] or m["identity_hiding"] or not m["auto_resolution_allowed"],
                restricted=m["sensitive"] or m["identity_hiding"],
                radius=0 if m["sensitive"] or m["identity_hiding"] else settings.search_radius,
            )
            for k, m in cats.items()
        ],
    )
    s.many(
        "insert into master values(:o,:v,:k,:dept,:version,cast(:d as jsonb))",
        [
            {
                "o": o,
                "v": rev,
                "k": k,
                "dept": m["responsible_department_id"],
                "version": versions[k],
                "d": json.dumps(m),
            }
            for k, m in cats.items()
        ],
    )
    if generation > 1:
        # Preserve the original reference and department. Never re-ingest or re-embed V1.
        s.run(
            """insert into precedents(org,revision,ref,category,data,case_id)
            select p.org,:rev,p.ref,p.category,p.data,
                case when (m.data->>'sensitive')::boolean or (m.data->>'identity_hiding')::boolean
                then null else p.case_id end
            from precedents p join master m on m.org=p.org and m.code=p.category and m.revision=:rev
            where p.org=:o and p.revision=:prev""",
            o=o,
            rev=rev,
            prev=previous["revision"],
        )
        from app.modules.live_policy import refresh

        refresh(s, o, rules(s, o))
    references, precedents = [], []
    for k, h in history.items():
        c = h["category_id"]
        private = any(x["sensitive"] or x["identity_hiding"] for x in [cats[c], h]) or sensitive(
            h["complaint_text"] + h["resolution_text"]
        )
        i = None
        if not private and h.get("hours") and h["status"] in ("Resolved", "Closed"):
            i = uuid5(NAMESPACE_URL, rev + k)
            references.append(
                {
                    "o": o,
                    "i": i,
                    "c": c,
                    "t": mask(h["complaint_text"]),
                    "r": mask(h["resolution_text"]),
                    "hours": h["hours"],
                }
            )
        safe = {
            key: val
            for key, val in h.items()
            if key not in ("complaint_text", "resolution_text", "citizen_feedback")
        }
        precedents.append({"o": o, "v": rev, "k": k, "c": c, "d": json.dumps(safe), "i": i})
    s.many(
        "insert into historical_cases values(:o,:i,:c,:t,:r,:hours,'SYNTHETIC')",
        references,
    )
    s.many("insert into precedents values(:o,:v,:k,:c,cast(:d as jsonb),:i)", precedents)
    return True


def index(limit, local=False):
    if local:
        from app.ai.embedding_backup import embed, space
    else:
        from app.ai.providers import embed, space

    with db() as s:
        labels = s.rows(
            """select m.org,m.revision,m.code,m.data from master m join catalogs using(org,revision)
            where active and m.org=:o and not exists(select 1 from category_embeddings e
            where e.org=m.org and e.revision=m.revision and e.code=m.code and model=:m)
            order by code limit :n""",
            o=settings.org_id,
            m=space(),
            n=limit,
        )
        rows = s.rows(
            """select h.* from historical_cases h join precedents p on p.org=h.org and p.case_id=h.id join catalogs c on c.org=p.org and c.revision=p.revision and c.active where h.org=:o and not exists(select 1 from historical_case_embeddings e where e.org=h.org and e.id=h.id and model=:m) order by h.id limit :n""",
            o=settings.org_id,
            m=space(),
            n=limit - len(labels),
        )
    for label in labels:
        d = label["data"]
        v = embed(d["category"] + " / " + d["subcategory"], [])
        with db.begin() as s:
            s.run(
                "insert into category_embeddings values(:org,:revision,:code,:model,cast(:v as vector)) on conflict do nothing",
                **label,
                model=space(),
                v=str(v),
            )
    for r in rows:
        v = embed(r["description"], [])
        with db.begin() as s:
            s.run(
                "insert into historical_case_embeddings values(:o,:i,:m,cast(:v as vector)) on conflict do nothing",
                o=r["org"],
                i=r["id"],
                m=space(),
                v=str(v),
            )
    print("Indexed", len(labels) + len(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["validate", "import", "embed"])
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument(
        "--local", action="store_true", help="Index only the separate local fallback space"
    )
    args = parser.parse_args()
    if args.action == "embed":
        index(max(1, min(args.limit, 100)), local=args.local)
    else:
        snapshot = read(args.root)
        print(
            "Revision, departments, categories, history",
            snapshot[0],
            *[len(t) for t in snapshot[1:]],
        )
        if args.action == "import":
            with db.begin() as session:
                print(
                    "Imported"
                    if install(session, settings.org_id, snapshot)
                    else "Already imported"
                )
