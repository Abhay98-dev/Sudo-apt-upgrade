"""Pure interpretation of the organizer's four-file policy snapshots."""

import csv
import re
from datetime import timedelta

PRIORITIES = {"LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL"}


def table(root, name, keys, required, flags="", optional=""):
    result = {}
    with (root / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        cols = (keys + " " + required + " " + flags).split()
        headers = reader.fieldnames or []
        if len(set(headers)) != len(headers) or not set(cols + optional.split()) <= set(headers):
            raise ValueError(f"{name} row 1: missing or duplicate column")
        for n, row in enumerate(reader, 2):
            where = f"{name} row {n}"
            if None in row or None in row.values() or any(not row[k].strip() for k in cols):
                raise ValueError(f"{where}: missing or extra value")
            key = tuple(row[k] for k in keys.split())
            if not re.fullmatch("[a-zA-Z0-9_-]{1,60}", key[0]):
                raise ValueError(f"{where}: invalid ID")
            key = key[0] if len(key) == 1 else key
            if key in result:
                raise ValueError(f"{where}: duplicate key {key}")
            for flag in flags.split():
                if row[flag] not in ("True", "False"):
                    raise ValueError(f"{where}: invalid boolean {flag}")
                row[flag] = row[flag] == "True"
            if "sla_days" in row:
                if (
                    not re.fullmatch(r"[0-9]{1,3}", row["sla_days"])
                    or not 1 <= int(row["sla_days"]) <= 365
                ):
                    raise ValueError(f"{where}: invalid sla_days")
                row["sla_days"] = int(row["sla_days"])
            result[key] = row
    if not result:
        raise ValueError(f"Empty {name}")
    return result


def read_policy(root, generation):
    depts = table(
        root,
        "department_directory",
        "department_id",
        "department_name service_scope jurisdiction_mapping mock_webhook_id contact_channel",
        "is_real_contact",
    )
    for n, d in enumerate(depts.values(), 2):
        d["talukas"] = [
            t.strip() for t in d["jurisdiction_mapping"].split(":")[-1].split(";") if t.strip()
        ]
        if d["is_real_contact"] or not d["talukas"] or len(d["department_name"]) > 80:
            raise ValueError(
                f"department_directory row {n}: invalid mock department or jurisdiction"
            )
    extra = " ".join(["required_fields", "evidence_mode", "escalation_hours"][: generation - 1])
    cats = table(
        root,
        "grievance_category_master",
        "category_id",
        "category subcategory responsible_department_id responsible_department default_assignee default_priority sla_days policy_note",
        "sensitive identity_hiding auto_resolution_allowed",
        extra,
    )
    fields = {}
    if generation > 1:
        fields = table(root, "fields", "field_id", "type prompt", optional="constraint")
        for n, f in enumerate(fields.values(), 2):
            t, c = f["type"], f["constraint"]
            bounds = re.fullmatch(r"(-?\d+)\.\.(-?\d+)", c)
            if not (
                (t == "integer" and bounds and int(bounds[1]) <= int(bounds[2]))
                or (
                    t == "enum"
                    and all(c.split("|"))
                    and len(set(c.split("|"))) == len(c.split("|"))
                )
                or (t in ("boolean", "text") and not c)
            ):
                raise ValueError(f"fields row {n}: invalid type or constraint")
    for n, (k, m) in enumerate(cats.items(), 2):
        where = f"grievance_category_master row {n} {k}"
        dept = m["responsible_department_id"]
        if dept not in depts:
            raise ValueError(f"{where}: unknown department {dept}")
        if (
            depts[dept]["department_name"] != m["responsible_department"]
            or m["default_priority"] not in PRIORITIES
            or len(k) < 2
        ):
            raise ValueError(f"{where}: invalid department name, category or priority")
        if (m["sensitive"] or m["identity_hiding"]) and m["auto_resolution_allowed"]:
            raise ValueError(f"{where}: protected category cannot allow automatic closure")
        if generation == 1:
            continue
        ids = m["required_fields"].split("|") if m["required_fields"] else []
        for key in ids:
            if key not in fields or ids.count(key) != 1:
                raise ValueError(f"{where}: unknown or repeated field {key}")
        if generation >= 3 and m["evidence_mode"] not in ("before_after", "officer_note"):
            raise ValueError(f"{where}: invalid evidence_mode")
        if generation >= 4 and not re.fullmatch(
            r"[1-9]\d{0,3}\|[1-9]\d{0,3}", m["escalation_hours"]
        ):
            raise ValueError(f"{where}: invalid escalation_hours")
        m.update(questions=[fields[key] for key in ids], local_rules={}, generation=generation)
    if generation > 1:
        local = table(
            root, "local_rules", "category_id taluka", "department_id sla_days", "require_review"
        )
        for n, ((k, t), r) in enumerate(local.items(), 2):
            d = depts.get(r["department_id"])
            if k not in cats or not d or t not in d["talukas"]:
                raise ValueError(f"local_rules row {n}: unknown category, department or taluka")
            cats[k]["local_rules"][t] = dict(
                r, department=d["department_name"], channel=d["mock_webhook_id"]
            )
        expected = {2: (40, 160, 4), 3: (50, 200, 6), 4: (60, 240, 8)}
        if len(depts) != 28 or (len(cats), len(local), len(fields)) != expected[generation]:
            raise ValueError(f"Incomplete V{generation} policy snapshot")
    return depts, cats


def valid(field, value):
    t, c = field["type"], field["constraint"]
    if t == "integer":
        lo, hi = map(int, c.split(".."))
        return type(value) is int and lo <= value <= hi
    if t == "boolean":
        return type(value) is bool
    if t == "enum":
        return value in c.split("|")
    return isinstance(value, str) and bool(value.strip())


def resolve(m, taluka, submitted, answers):
    local = m.get("local_rules", {}).get(taluka, {})
    protected = m["sensitive"] or m["identity_hiding"]
    days = local.get("sla_days", m["sla_days"])
    questions = m.get("questions", [])
    missing = [q for q in questions if not valid(q, answers.get(q["field_id"]))]
    return {
        "generation": m.get("generation", 1),
        "department_id": local.get("department_id", m["responsible_department_id"]),
        "department": local.get("department", m["responsible_department"]),
        "channel": local.get("channel", m.get("channel")),
        "sla_days": days,
        "due": submitted + timedelta(days=days) if submitted else None,
        "require_review": protected
        or not m["auto_resolution_allowed"]
        or local.get("require_review", False),
        "protected": protected,
        "auto_resolution_allowed": m["auto_resolution_allowed"],
        "required_fields": questions,
        "missing": missing,
        "evidence_mode": m.get("evidence_mode", "original"),
        "escalation_hours": list(map(int, m.get("escalation_hours", "24|12").split("|"))),
    }


def for_case(m, g):
    return resolve(m, (g["intake"] or {}).get("taluka"), g["created"], g["policy_answers"])
