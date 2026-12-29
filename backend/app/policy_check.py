"""Read-only check against independent CSV lookups. No database or provider calls."""

import argparse
import csv
import json
from collections import Counter
from datetime import date, timedelta
from io import TextIOWrapper
from pathlib import Path
from zipfile import ZipFile

from app.catalog import ROOT, read
from app.modules.policy import resolve


def compare(pack, version):
    def rows(name):
        with pack.open(f"{version}/{name}.csv") as stream:
            yield from csv.DictReader(TextIOWrapper(stream, encoding="utf-8-sig", newline=""))

    master = {m["category_id"]: m for m in rows("grievance_category_master")}
    local = {(r["category_id"], r["taluka"]): r for r in rows("local_rules")}
    definitions = {r["field_id"]: r for r in rows("fields")}
    rules = read(ROOT.parent / "policy" / version)[2]
    counts = Counter()
    for r in rows("policy_cases"):
        t, k = r["taluka"], r["category_id"]
        m = master[k]
        override = local.get((k, t), {})
        day = date.fromisoformat(r["submitted_on"])
        answers = json.loads(r["answers_json"])
        actual = resolve(rules[k], t, day, answers)
        missing = []
        for name in filter(None, m["required_fields"].split("|")):
            definition = definitions[name]
            value = answers.get(name)
            constraint = definition["constraint"]
            match definition["type"]:
                case "integer":
                    lo, hi = map(int, constraint.split(".."))
                    ok = type(value) is int and lo <= value <= hi
                case "enum":
                    ok = value in constraint.split("|")
                case "boolean":
                    ok = isinstance(value, bool)
                case "text":
                    ok = isinstance(value, str) and value.strip()
                case _:
                    raise ValueError("Unsupported field")
            if not ok:
                missing.append(name)
        protected = "True" in (m["sensitive"], m["identity_hiding"])
        review = (
            protected
            or m["auto_resolution_allowed"] == "False"
            or override.get("require_review") == "True"
        )
        expected = {
            "department_id": override.get("department_id", m["responsible_department_id"]),
            "due": day + timedelta(days=int(override.get("sla_days", m["sla_days"]))),
            "protected": protected,
            "require_review": review,
            "evidence_mode": m.get("evidence_mode", "original"),
            "escalation_hours": [int(h) for h in m.get("escalation_hours", "24|12").split("|")],
            "missing": missing,
        }
        actual["missing"] = [q["field_id"] for q in actual["missing"]]
        for field, value in expected.items():
            if actual[field] != value:
                raise ValueError(f"{r['test_id']}: {field} differs")
        counts[r["state"]] += 1
        counts["review"] += review
        counts["follow_up"] += bool(missing)
        counts["overdue"] += actual["due"] < date(2026, 12, 29)
    if counts["NEW"] + counts["OPEN"] != 8000:
        raise ValueError("Incomplete test file")
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("zip", type=Path)
    with ZipFile(parser.parse_args().zip) as pack:
        for version in ["V2", "V3", "V4"]:
            print(version, compare(pack, version))
