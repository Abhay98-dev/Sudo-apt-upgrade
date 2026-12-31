"""Ext 03 gate: a grievance stays open while a required linked task is not done."""


def has_open_required_tasks(s, org, gid):
    # Caller holds the grievance row lock.
    return bool(
        s.one(
            "select 1 from grievance_tasks where org=:o and gid=:g and required and status<>'DONE' limit 1",
            o=org,
            g=gid,
        )
    )
