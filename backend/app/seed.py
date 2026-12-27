from uuid import NAMESPACE_DNS, uuid5

from app.core.database import db, settings
from app.modules.registry import Policy, Roster, configure, roster

categories = {
    "ROADS": ("Public works", 50),
    "GARBAGE": ("Sanitation", 65),
    "WATER": ("Water supply", 60),
    "ELECTRICITY": ("Electrical", 25),
    "DRAINAGE": ("Sanitation", 90),
    "CAMPUS": ("Facilities", 50),
    "ADMIN": ("Administration", 0),
    "SENSITIVE": ("Restricted cell", 0),
}


def demo_id(label):
    return uuid5(NAMESPACE_DNS, "synthetic.civic.invalid." + label)


def seed(s, org, demo=False):
    s.run(
        "insert into organizations values(:o,'CivicAI · Demonstration municipality') on conflict do nothing",
        o=org,
    )
    if s.one("select 1 from catalogs where org=:o and active", o=org):
        return
    for c, (department, radius) in categories.items():
        if not s.one("select 1 from policy_rules where org=:o and category=:c", o=org, c=c):
            configure(
                s,
                org,
                Policy(
                    category=c,
                    department=department,
                    radius=radius,
                    hours=48,
                    restricted=c == "SENSITIVE",
                    review=c in ("ADMIN", "SENSITIVE"),
                ),
            )
    if demo:
        for label in ["citizen", "other", "admin", "reviewer", "general", *categories]:
            uid = demo_id(label)
            role = (
                "officer"
                if label in categories
                else {"other": "citizen", "general": "reviewer"}.get(label, label)
            )
            s.run("insert into users(id) values(:u) on conflict do nothing", u=uid)
            s.run(
                "insert into organization_memberships(org,uid,role,restricted) values(:o,:u,:r,:v) on conflict do nothing",
                o=org,
                u=uid,
                r=role,
                v=label in ("reviewer", "SENSITIVE"),
            )
            if role == "officer":
                roster(s, org, Roster(uid=uid, department=categories[label][0], capacity=100))


if __name__ == "__main__":
    import sys

    with db.begin() as s:
        seed(s, settings.org_id, "--demo" in sys.argv)
