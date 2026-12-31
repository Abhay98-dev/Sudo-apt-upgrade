"""One locked grievance, one trigger and one escalation transaction."""

from datetime import timedelta

from app.catalog import rules
from app.core.config import settings
from app.modules.common import audit, emit, sensitive
from app.modules.live_policy import detach
from app.modules.policy import for_case

TIERS = ("Duty officer", "Supervisor", "Senior officer")


def now(s):
    return s.one(
        "select now()+make_interval(secs=>:sec) stamp", sec=settings.app_time_offset_seconds
    )["stamp"]


def owner(s, org, department, level, restricted=False, exclude=None):
    """Lock the chosen profile and recheck capacity before moving the case."""
    for row in s.rows(
        """select p.uid from officer_profiles p join organization_memberships m using(org,uid)
    join departments d on d.org=p.org and d.name=p.department
    where p.org=:o and p.department=:d and d.enabled and p.available and m.active and m.role='officer'
    and p.tier=:tier and (:r=false or m.restricted) and p.uid is distinct from cast(:exclude as uuid)
    order by p.uid""",
        o=org,
        d=department,
        tier=level,
        r=restricted,
        exclude=exclude,
    ):
        key = {"o": org, "uid": row["uid"]}
        profile = s.one(
            """select capacity from officer_profiles where org=:o and uid=:uid
                         and available and department=:d and tier=:tier for update""",
            **key,
            d=department,
            tier=level,
        )
        if (
            profile
            and s.one(
                "select count(*) n from assignments where org=:o and officer=:uid and ended is null",
                **key,
            )["n"]
            < profile["capacity"]
        ):
            return row["uid"]
    return None


def advance(s, g, *, dispute="", actor=None):
    from app.modules.cases import transition
    from app.modules.dispatch import schedule

    o, i = g["org"], g["id"]
    key = {"o": o, "i": i}
    stamp = now(s)
    reason = "dispute" if dispute else "overdue"
    current = g["level"]
    level = min(current + 1, 2)
    trigger = f"{reason}:{g['version']}" if dispute else f"{reason}:{current}:{g['due']}"
    if not dispute and (not g["due"] or stamp < g["due"] or g["human_intervention_required"]):
        return g
    m = rules(s, o).get(g["category"])
    policy = for_case(m, g) if m else None
    hours = policy["escalation_hours"] if policy else [24, 12]
    department = policy["department"] if policy else g["effective_department"]
    if not department:
        rule = s.one(
            "select department from policy_rules where org=:o and category=:c and version=:v",
            o=o,
            c=g["category"],
            v=g["policy_version"],
        )
        department = rule["department"] if rule else None
    restricted = g["restricted"] or sensitive(dispute) or bool(policy and policy["protected"])
    waiting = g["policy_pending"] or bool(policy and policy["missing"])
    # An escalation is not authorization to bypass clarification or human review.
    changed = bool(dispute and m and m["version"] != g["policy_version"])
    review_change = changed and (restricted or policy["require_review"])
    held = (
        waiting or review_change or (not dispute and g["status"] not in ("ASSIGNED", "IN_PROGRESS"))
    )
    top = current >= 2
    new = None if top else owner(s, o, department, level, restricted, g["officer"])
    intervention = top or new is None
    # Preserve ongoing work on a missed deadline. A dispute needs a fresh assignment.
    retain = intervention and not dispute
    responsible = g["officer"] if retain else new
    due = g["due"] if top else stamp + timedelta(hours=hours[level - 1])
    if not s.one(
        """insert into deadline_history(org,gid,trigger_key,reason,note,prior_level,level,
      previous_owner,owner,prior_due,due,created,intervention)
      values(:o,:i,:trigger,:reason,:note,:old,:level,:prev,:owner,:prior,:due,:stamp,:flag)
      on conflict do nothing returning trigger_key""",
        **key,
        trigger=trigger,
        reason=reason,
        note=dispute,
        old=current,
        level=level,
        prev=g["officer"],
        owner=responsible,
        prior=g["due"],
        due=due,
        stamp=stamp,
        flag=intervention,
    ):
        return g
    if g["due"] and not top:
        s.run(
            """insert into escalations(org,gid,level,due) values(:o,:i,:level,:due)
          on conflict do nothing""",
            **key,
            level=level,
            due=g["due"],
        )
    if not retain:
        detach(s, g)
    # An officer following up with the citizen occupies one workload slot.
    awaiting_input = waiting or g["status"] == "AWAITING_CLARIFICATION"
    if new and (not held or awaiting_input):
        s.run("insert into assignments(org,gid,officer) values(:o,:i,:u)", **key, u=new)
    if dispute and g["officer"]:
        emit(s, o, i, "notify", recipient=g["officer"], message="FORMER_REOPENED")
    updated = s.one(
        """update grievances set officer=:u,level=:level,due=:due,
      incident=case when :retain then incident end,
      resolved=null,estimate=null,scanned=null,human_intervention_required=:flag,
      policy_version=:version,
      intake=case when :changed then coalesce(intake,'{}'::jsonb) ||
        jsonb_build_object('revision',cast(:revision as text)) else intake end,
      last_escalation_failure=null,restricted=:restricted,identity_hidden=identity_hidden or :hide,
      effective_department=:dept,policy_pending=:pending,input_version=input_version+:inc
      where org=:o and id=:i returning *""",
        **key,
        u=responsible,
        retain=retain,
        changed=changed,
        version=m["version"] if changed else g["policy_version"],
        revision=m["revision"] if changed else None,
        level=level,
        due=due,
        flag=intervention,
        restricted=restricted,
        hide=sensitive(dispute) or bool(policy and policy["protected"]),
        dept=department,
        pending=waiting,
        inc=int(bool(dispute)),
    )
    if dispute:
        updated = transition(s, updated, "REOPENED", "MANUAL_REQUIRED", actor, dispute)
    if intervention:
        message = (
            "Human intervention required"
            if top
            else f"{TIERS[level]} unavailable · human intervention required"
        )
    else:
        message = f"Escalated to {TIERS[level]}"
    if retain:
        status, processing = g["status"], g["processing_status"]
    elif waiting:
        status, processing = "AWAITING_CLARIFICATION", "WAITING_FOR_INPUT"
    elif review_change:
        status, processing = "REOPENED", "MANUAL_REQUIRED"
    elif held:
        status, processing = g["status"], g["processing_status"]
    elif not new:
        status, processing = "REOPENED", "MANUAL_REQUIRED"
    else:
        status, processing = "ASSIGNED", "SUCCEEDED"
    updated = transition(s, updated, status, processing, None, message)
    if held or retain:
        s.run(
            "update human_reviews set case_version=:v,version=version+1 where org=:o and gid=:i and decision is null",
            **key,
            v=updated["version"],
        )
    if review_change and not waiting:
        from app.modules.live_policy import review

        updated = review(s, updated, "Policy changed while resolved. Confirm the current route.")
    if new and status != "ASSIGNED":
        emit(s, o, i, "notify", message="ESCALATED", recipient=new)
    if not dispute:
        for uid in [g["citizen"], new or g["officer"]]:
            if uid:
                emit(s, o, i, "notify", message="OVERDUE", recipient=uid)
    emit(
        s,
        o,
        i,
        "notify",
        message="MANUAL_REQUIRED" if intervention else "ESCALATED",
        role="reviewer",
    )
    schedule(s, updated, "GRIEVANCE_ESCALATED", level)
    audit(s, o, i, reason, actor, level=level, reason=message, trigger=trigger)
    return updated
