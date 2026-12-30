"""Describe the supplied policy versions and prove that invalid ones are refused."""

import csv
import shutil
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from app.catalog import ROOT, read

PACK = ROOT.parent / "policy"
FOLDERS = {1: ROOT, 2: PACK / "V2", 3: PACK / "V3", 4: PACK / "V4"}
FIXTURES = ("duplicate_id", "unknown_department", "unknown_field", "unsafe_closure")


def stamp(folder):
    """Change whenever a policy file changes, so a cached check is never stale."""
    files = sorted(Path(folder).glob("*.csv"))
    return tuple((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in files)


@lru_cache(maxsize=16)
def load(folder, stamped):
    try:
        revision, departments, master, _ = read(folder)
    except OSError:
        return None, None, None, "Policy files unavailable. Check the datasets mount."
    except (ValueError, csv.Error) as exc:
        return None, None, None, str(exc)
    return revision, departments, master, None


def fields(m):
    return m["required_fields"].split("|") if m.get("required_fields") else []


def changes(old, new):
    """List what a version changes for the categories that both versions define."""
    rows = {"departments": [], "sla": [], "fields": []}
    for code, m in sorted(new.items()):
        before = old.get(code)
        if not before:
            continue
        row = {"code": code, "title": m["subcategory"]}
        pairs = [
            (
                "departments",
                [before[k] for k in ("responsible_department_id", "responsible_department")],
                [m[k] for k in ("responsible_department_id", "responsible_department")],
            ),
            ("sla", before["sla_days"], m["sla_days"]),
            ("fields", fields(before), fields(m)),
        ]
        for name, was, now in pairs:
            if was != now:
                text = " ".join if name == "departments" else lambda value: value
                rows[name].append(row | {"before": text(was), "after": text(now)})
    return rows | {"added": sorted(set(new) - set(old))}


def describe(installed):
    """Combine the installed versions with the version files that ship with the app."""
    active = next((r["generation"] for r in installed if r["active"]), 0)
    # V1 can be imported more than once. Its active or newest import represents it.
    latest = {
        r["generation"]: r for r in sorted(installed, key=lambda r: (r["active"], r["created"]))
    }
    result, previous = [], None
    for generation, folder in FOLDERS.items():
        revision, departments, master, error = load(folder, stamp(folder))
        row = latest.get(generation)
        if row:
            status = "active" if row["active"] else "superseded"
        elif error:
            status = "invalid"
        else:
            status = "available" if active and generation == active + 1 else "locked"
        result.append(
            {
                "generation": generation,
                "revision": row["revision"] if row else revision,
                "active": bool(row and row["active"]),
                "created": row and row["created"],
                "status": status,
                "error": error,
                "files_changed": bool(row and revision and revision != row["revision"]),
                "categories": len(master or ()),
                "departments": len(departments or ()),
                "changes": changes(previous, master) if previous and master else None,
            }
        )
        previous = master
    return result


@lru_cache(maxsize=4)
def rehearse(stamped, fixtures):
    """Check each supplied broken file in a private copy of V3. Nothing is installed."""
    result = []
    for name in FIXTURES:
        with TemporaryDirectory() as folder:
            copy = Path(folder) / "V3"
            shutil.copytree(FOLDERS[3], copy)
            shutil.copyfile(
                PACK / "invalid_V3" / f"{name}.csv", copy / "grievance_category_master.csv"
            )
            try:
                read(copy)
                reason = None
            except (ValueError, csv.Error) as exc:
                reason = str(exc)
        result.append({"fixture": name, "rejected": reason is not None, "reason": reason})
    return result


def rejected():
    return rehearse(stamp(FOLDERS[3]), stamp(PACK / "invalid_V3"))
