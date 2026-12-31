"""Operator-only synthetic demo tools. No Auth credentials or external calls."""

import argparse

from app.catalog import current
from app.core.database import db, settings
from app.modules.registry import Roster, roster
from app.modules.sla import scan
from app.seed import demo_id


def seed_ladder(s, org):
    snapshot = current(s, org)
    if not snapshot:
        raise ValueError("Import V1 first")
    departments = s.rows(
        "select code,data->>'department_name' department from directory where org=:o and revision=:v order by code",
        o=org,
        v=snapshot["revision"],
    )
    for dept in departments:
        for tier in range(3):
            uid = demo_id(f"ladder-{dept['code']}-{tier}")
            s.run("insert into users(id) values(:u) on conflict do nothing", u=uid)
            s.run(
                "insert into organization_memberships(org,uid,role) values(:o,:u,'officer') on conflict do nothing",
                o=org,
                u=uid,
            )
            roster(s, org, Roster(uid=uid, department=dept["department"], tier=tier, capacity=100))
    return len(departments) * 3


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["officers", "scan"])
    args = parser.parse_args()
    if settings.app_env != "demo":
        parser.error("Synthetic demo tools require APP_ENV=demo")
    if args.action == "officers":
        with db.begin() as s:
            print("Synthetic profiles", seed_ladder(s, settings.org_id))
    else:
        print("Escalations", scan())
