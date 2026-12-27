"""Validate complete CSV snapshots before opening a write transaction."""

import argparse
import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from app.core.database import db, settings
from app.modules.common import lock, mask, sensitive
from app.modules.registry import configure
from app.modules.schemas import Policy

ROOT = Path(__file__).resolve().parents[2] / "datasets/official"


def read(root=ROOT):
    def table(name, key, required, flags):
        data = {}
        with (root / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
            for n, row in enumerate(csv.DictReader(f), 2):
                try:
                    if None in row or any(not row[k].strip() for k in [key, *required.split()]):
                        raise ValueError()
                    if not re.fullmatch("[a-zA-Z0-9_-]{1,60}", row[key]) or row[key] in data:
                        raise ValueError()
                    for flag in flags.split():
                        row[flag] = {"true": True, "false": False, "0": False, "1": True}[
                            row[flag].strip().lower()
                        ]
                    if "sla_days" in row:
                        row["sla_days"] = int(row["sla_days"])
                        if not 1 <= row["sla_days"] <= 365:
                            raise ValueError()
                    data[row[key]] = row
                except (KeyError, ValueError, AttributeError) as err:
                    raise ValueError(f"{name} invalid row {n}") from err
        if not data:
            raise ValueError(f"empty {name}")
        return data

    departments = table(
        "department_directory",
        "department_id",
        "department_name service_scope jurisdiction_mapping mock_webhook_id contact_channel",
        "is_real_contact",
    )
    master = table(
        "grievance_category_master",
        "category_id",
        "category subcategory responsible_department_id responsible_department default_assignee default_priority sla_days policy_note",
        "sensitive identity_hiding auto_resolution_allowed",
    )
    history = table(
        "mock_grievance_history",
        "grievance_id",
        "complaint_text category_id department_id submission_date status broad_location_taluka data_origin sla_days",
        "sensitive identity_hiding ai_auto_closed",
    )
    for d in departments.values():
        if d["is_real_contact"]:
            raise ValueError("Only mock departments allowed")
        d["talukas"] = [
            t.strip() for t in d["jurisdiction_mapping"].split(":")[-1].split(";") if t.strip()
        ]
    if any(not d["talukas"] for d in departments.values()):
        raise ValueError("Missing jurisdiction")
    for k, m in master.items():
        if (
            departments.get(m["responsible_department_id"], {}).get("department_name")
            != m["responsible_department"]
            or m["default_priority"] not in ("LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL")
            or ((m["sensitive"] or m["identity_hiding"]) and m["auto_resolution_allowed"])
        ):
            raise ValueError(f"Invalid policy {k}")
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
    return s.one("select revision from catalogs where org=:o and active", o=o)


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
    if s.one("select 1 from catalogs where org=:o and revision=:v", o=o, v=rev):
        return False
    s.run(
        "insert into organizations values(:o,'HackFusion synthetic district') on conflict do nothing",
        o=o,
    )
    s.run("update catalogs set active=false where org=:o", o=o)
    s.run("insert into catalogs(org,revision) values(:o,:v)", o=o, v=rev)
    for k, d in depts.items():
        s.run(
            "insert into directory values(:o,:v,:k,cast(:d as jsonb))",
            o=o,
            v=rev,
            k=k,
            d=json.dumps(d),
        )
    for k, m in cats.items():
        protected = m["sensitive"] or m["identity_hiding"]
        version = configure(
            s,
            o,
            Policy(
                category=k,
                department=m["responsible_department"],
                hours=m["sla_days"] * 24,
                review=protected,
                restricted=protected,
                radius=0 if protected else settings.search_radius,
            ),
            official=True,
        )
        s.run(
            "insert into master values(:o,:v,:k,:dept,:version,cast(:d as jsonb))",
            o=o,
            v=rev,
            k=k,
            dept=m["responsible_department_id"],
            version=version,
            d=json.dumps(m),
        )
    for k, h in history.items():
        c = h["category_id"]
        private = any(x["sensitive"] or x["identity_hiding"] for x in [cats[c], h]) or sensitive(
            h["complaint_text"] + h["resolution_text"]
        )
        i = None
        if not private and h.get("hours") and h["status"] in ("Resolved", "Closed"):
            i = uuid5(NAMESPACE_URL, rev + k)
            s.run(
                "insert into historical_cases values(:o,:i,:c,:t,:r,:hours,'SYNTHETIC')",
                o=o,
                i=i,
                c=c,
                t=mask(h["complaint_text"]),
                r=mask(h["resolution_text"]),
                hours=h["hours"],
            )
        safe = {
            key: val
            for key, val in h.items()
            if key not in ("complaint_text", "resolution_text", "citizen_feedback")
        }
        s.run(
            "insert into precedents values(:o,:v,:k,:c,cast(:d as jsonb),:i)",
            o=o,
            v=rev,
            k=k,
            c=c,
            d=json.dumps(safe),
            i=i,
        )
    return True


def index(limit):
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
    args = parser.parse_args()
    if args.action == "embed":
        index(max(1, min(args.limit, 100)))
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
