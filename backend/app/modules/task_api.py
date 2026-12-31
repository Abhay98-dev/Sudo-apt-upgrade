"""Ext 03: linked department tasks under one grievance.

The rules (dependencies, hand-off loops) are the pure functions in app.modules.tasks.
This module stores their result, decides who may act and exposes the API.
"""

from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException

from app.core.auth import DB, User
from app.modules import cases
from app.modules import tasks as rules
from app.modules.common import audit, check, check_member, emit, read_master
from app.modules.schemas import TaskAction, TaskPlan

router = APIRouter(prefix="/api/v1")

STAFF = ("officer", "reviewer", "admin")
SUPERVISORS = ("reviewer", "admin")
LIMIT = 12
ACTIONS = {
    "BLOCKED": ["start", "transfer"],
    "READY": ["start", "progress", "transfer"],
    "IN_PROGRESS": ["progress", "complete", "transfer"],
    "ESCALATED": ["start", "progress", "complete", "reassign"],
    "DONE": [],
}
STOPPED = "Transfers are stopped for this task. A senior officer is responsible."


def text(value):
    return None if value is None else str(value)


def clock(s):
    from app.modules.ladder import now

    return now(s)


def load(s, org, gids, locked=False):
    """Tasks of the given grievances in creation order, with dependencies and transfers."""
    gids = list(gids)
    if not gids:
        return [], {}, []
    rows = s.rows(
        "select * from grievance_tasks where org=:o and gid=any(:g) order by seq"
        + (" for update" if locked else ""),
        o=org,
        g=gids,
    )
    ids = [r["id"] for r in rows]
    if not ids:
        return rows, {}, []
    deps = {}
    for d in s.rows(
        "select task,needs from task_dependencies where org=:o and task=any(:i)", o=org, i=ids
    ):
        deps.setdefault(d["task"], []).append(d["needs"])
    moves = s.rows(
        "select * from task_transfers where org=:o and task=any(:i) order by id", o=org, i=ids
    )
    return rows, deps, moves


def model(rows, deps):
    return [
        rules.LinkedTask(
            id=str(r["id"]),
            gid=str(r["gid"]),
            title=r["title"],
            department=r["department"],
            owner=text(r["owner"]),
            status=r["status"],
            required=r["required"],
            depends_on=[str(n) for n in deps.get(r["id"], [])],
            progress_version=r["progress_version"],
            transfer_count=r["transfer_count"],
            escalated_to=text(r["escalated_to"]),
            escalation_reason=r["escalation_reason"],
        )
        for r in rows
    ]


def past(moves, tid):
    return [
        rules.TransferRecord(
            task_id=str(m["task"]),
            from_dept=m["from_department"],
            to_dept=m["to_department"],
            from_owner=text(m["from_owner"]),
            to_owner=text(m["to_owner"]),
            reason=m["reason"],
            progress_version=m["progress_version"],
        )
        for m in moves
        if m["task"] == tid
    ]


def save(s, org, rows, items):
    """Persist only the tasks the rules changed."""
    old = {str(r["id"]): r for r in rows}
    for t in items:
        r = old[t.id]
        before = (
            r["department"],
            text(r["owner"]),
            r["status"],
            r["progress_version"],
            r["transfer_count"],
            text(r["escalated_to"]),
            r["escalation_reason"],
        )
        after = (
            t.department,
            t.owner,
            t.status,
            t.progress_version,
            t.transfer_count,
            t.escalated_to,
            t.escalation_reason,
        )
        if before == after:
            continue
        s.run(
            """update grievance_tasks set department=:d,owner=cast(:w as uuid),status=:st,
               progress_version=:p,transfer_count=:n,escalated_to=cast(:e as uuid),escalation_reason=:why,
               completed=case when :done then coalesce(completed,now()) end
               where org=:o and id=cast(:i as uuid)""",
            o=org,
            i=t.id,
            d=t.department,
            w=t.owner,
            st=t.status,
            p=t.progress_version,
            n=t.transfer_count,
            e=t.escalated_to,
            why=t.escalation_reason,
            done=t.status == "DONE",
        )


def people(s, org, ids):
    ids = list({i for i in ids if i})
    if not ids:
        return {}
    return {
        r["uid"]: r
        for r in s.rows(
            """select m.uid,m.role,u.email,p.tier,p.department from organization_memberships m
               left join users u on u.id=m.uid
               left join officer_profiles p on p.org=m.org and p.uid=m.uid
               where m.org=:o and m.uid=any(:i)""",
            o=org,
            i=ids,
        )
    }


def level(found):
    from app.modules.ladder import TIERS

    if not found:
        return "Unassigned"
    if found["role"] == "officer":
        return TIERS[found["tier"]] if found["tier"] is not None else "Officer"
    return {"reviewer": "Reviewer", "admin": "Administrator"}.get(found["role"], "Officer")


def person(who, uid, actor):
    """Who holds a task. Citizens see the level only, never an email address."""
    if uid is None:
        return None
    found = who.get(uid)
    shown = {"level": level(found), "you": uid == actor.uid}
    if actor.role in STAFF:
        shown["email"] = found["email"] if found else None
        shown["department"] = found["department"] if found else None
    return shown


def pick(s, org, department, restricted, prefer=None, exclude=None):
    """An available officer of the department: the case officer first, then the least loaded."""
    row = s.one(
        """select p.uid from officer_profiles p join organization_memberships m using(org,uid)
           join departments d on d.org=p.org and d.name=p.department
           where p.org=:o and p.department=:d and d.enabled and p.available and m.active
           and m.role='officer' and (:r=false or m.restricted)
           and p.uid is distinct from cast(:x as uuid)
           order by (p.uid is not distinct from cast(:prefer as uuid)) desc,p.tier,
           (select count(*) from grievance_tasks t where t.org=p.org and t.owner=p.uid and t.status<>'DONE'),
           p.uid limit 1""",
        o=org,
        d=department,
        r=restricted,
        x=text(exclude),
        prefer=text(prefer),
    )
    return row["uid"] if row else None


def senior(s, org, here, there, restricted, current):
    """Who takes responsibility when a hand-off loop stops.

    The most senior available officer of the two departments involved, then a reviewer,
    then an administrator. The current owner keeps the task only if nobody else exists.
    """
    for tier in (2, 1):
        for department in (here, there):
            row = s.one(
                """select p.uid from officer_profiles p join organization_memberships m using(org,uid)
                   where p.org=:o and p.department=:d and p.tier=:t and p.available and m.active
                   and m.role='officer' and (:r=false or m.restricted)
                   and p.uid is distinct from cast(:x as uuid) order by p.uid limit 1""",
                o=org,
                d=department,
                t=tier,
                r=restricted,
                x=text(current),
            )
            if row:
                return row["uid"]
    for role in SUPERVISORS:
        row = s.one(
            """select uid from organization_memberships where org=:o and role=:role and active
               and (:r=false or restricted) and uid is distinct from cast(:x as uuid)
               order by uid limit 1""",
            o=org,
            role=role,
            r=restricted,
            x=text(current),
        )
        if row:
            return row["uid"]
    return current


def may_act(actor, g, row):
    """The task owner acts on a task; reviewers and admins may step in (audited)."""
    return (
        actor.role in STAFF
        and g["status"] != "CLOSED"
        and (not g["restricted"] or actor.restricted)
        and (actor.role in SUPERVISORS or row["owner"] == actor.uid)
    )


def card(actor, g, r, by, deps, moves, who, stamp):
    staff = actor.role in STAFF
    needs = [n for n in deps.get(r["id"], []) if n in by]
    waiting = [{"id": n, "title": by[n]["title"]} for n in needs if by[n]["status"] != "DONE"]
    stopped = r["status"] == "ESCALATED"
    transfers = []
    for m in moves:
        if m["task"] != r["id"]:
            continue
        move = {
            "from_department": m["from_department"],
            "to_department": m["to_department"],
            "loop_stopped": m["loop_stopped"],
            "created": m["created"],
        }
        if staff:
            move["reason"] = m["reason"]
            move["from_owner"] = person(who, m["from_owner"], actor)
            move["to_owner"] = person(who, m["to_owner"], actor)
            move["by"] = person(who, m["actor"], actor)
        transfers.append(move)
    return {
        "id": r["id"],
        "gid": r["gid"],
        "title": r["title"],
        "note": r["note"] if staff else "",
        "department": r["department"],
        "status": r["status"],
        "required": r["required"],
        "deadline": r["deadline"],
        "overdue": r["status"] != "DONE" and r["deadline"] < stamp,
        "completed": r["completed"],
        "owner": person(who, r["owner"], actor),
        "can_start": r["status"] in ("READY", "ESCALATED") and not waiting,
        "waiting_on": waiting,
        "needs": [{"id": n, "title": by[n]["title"]} for n in needs],
        "progress_version": r["progress_version"],
        "transfer_count": r["transfer_count"],
        "loop_stopped": stopped,
        "responsible": person(who, r["escalated_to"], actor) if stopped else None,
        "transfers": transfers,
        "actions": ACTIONS[r["status"]] if may_act(actor, g, r) else [],
    }


def cards(s, actor, cases_by_id, rows, deps, moves, only=None):
    ids = [r["owner"] for r in rows] + [r["escalated_to"] for r in rows]
    for m in moves:
        ids += [m["from_owner"], m["to_owner"], m["actor"]]
    who = people(s, actor.org, ids)
    by = {r["id"]: r for r in rows}
    stamp = clock(s)
    return [
        card(actor, cases_by_id[r["gid"]], r, by, deps, moves, who, stamp)
        for r in rows
        if only is None or only(r)
    ]


def departments(s, org):
    return [
        d["name"]
        for d in s.rows(
            "select name from departments where org=:o and enabled order by name", o=org
        )
    ]


@router.get("/grievances/{gid}/tasks")
def listing(s: DB, user: User, gid: UUID):
    g = cases.get(s, user, gid)
    rows, deps, moves = load(s, user.org, [gid])
    staff = user.role in STAFF
    return {
        "tasks": cards(s, user, {gid: g}, rows, deps, moves),
        "open_required": sum(1 for r in rows if r["required"] and r["status"] != "DONE"),
        "can_add": staff and g["status"] not in ("RESOLVED", "CLOSED") and len(rows) < LIMIT,
        "departments": departments(s, user.org) if staff else [],
    }


@router.get("/tasks")
def mine(s: DB, user: User):
    """Tasks the caller owns. Returns task data and a case reference, never complaint text."""
    user.require(*STAFF)
    found = s.rows(
        """select g.id,g.tracking_id,g.category,g.status,g.restricted,g.officer from grievances g
           where g.org=:o and (not g.restricted or :allowed) and exists(
             select 1 from grievance_tasks t where t.org=g.org and t.gid=g.id and t.owner=:u
             and (t.status<>'DONE' or t.completed>now()-interval '7 days'))
           order by g.created desc limit 50""",
        o=user.org,
        u=user.uid,
        allowed=user.restricted,
    )
    by = {g["id"]: g for g in found}
    rows, deps, moves = load(s, user.org, by)
    shown = cards(s, user, by, rows, deps, moves, lambda r: r["owner"] == user.uid)
    for t in shown:
        g = by[t["gid"]]
        t["case"] = {
            "tracking_id": g["tracking_id"],
            "category": g["category"],
            "status": g["status"],
            "open": user.role in SUPERVISORS or g["officer"] == user.uid,
        }
    shown.sort(key=lambda t: (t["status"] == "DONE", t["deadline"]))
    return {"tasks": shown, "departments": departments(s, user.org)}


@router.post("/grievances/{gid}/tasks")
def create(s: DB, user: User, gid: UUID, body: TaskPlan):
    """Add linked tasks. Reviewers, admins and the case's assigned officer may plan work."""
    user.require(*STAFF)
    check_member(s, user)
    read_master(s, user.org)
    g = cases.get(s, user, gid, locked=True)
    check(g["status"] not in ("RESOLVED", "CLOSED"), "Case is already resolved")
    rows, deps, _ = load(s, user.org, [gid], locked=True)
    drafts = body.tasks
    check(len(rows) + len(drafts) <= LIMIT, f"A case can have at most {LIMIT} tasks", 422)
    known = {r["id"] for r in rows}
    enabled = set(departments(s, user.org))
    keys = {(d.title.lower(), d.department) for d in drafts}
    check(len(keys) == len(drafts), "The same task is listed twice", 422)
    for n, d in enumerate(drafts):
        check(d.department in enabled, "Check department", 422)
        check(all(0 <= k < len(drafts) and k != n for k in d.needs), "Check task order", 422)
        check(all(a in known for a in d.after), "Check linked tasks", 422)
    # A retried request must not create the same open task twice.
    check(
        not any(
            r["status"] != "DONE" and (r["title"].lower(), r["department"]) in keys for r in rows
        ),
        "This task already exists on the case",
    )
    ids = [uuid4() for _ in drafts]
    items = model(rows, deps)
    for n, d in enumerate(drafts):
        items.append(
            rules.LinkedTask(
                id=str(ids[n]),
                gid=str(gid),
                title=d.title,
                department=d.department,
                required=d.required,
                depends_on=[str(ids[k]) for k in dict.fromkeys(d.needs)]
                + [str(a) for a in dict.fromkeys(d.after)],
            )
        )
    try:
        rules.refresh_task_states(items)
    except ValueError:
        raise HTTPException(422, "Tasks cannot wait on each other in a circle") from None
    stamp = clock(s)
    fresh = items[len(rows) :]
    for n, (d, t) in enumerate(zip(drafts, fresh, strict=True)):
        owner = pick(s, user.org, d.department, g["restricted"], prefer=g["officer"])
        check(owner, f"No available officer in {d.department}")
        s.run(
            """insert into grievance_tasks(org,id,gid,title,note,department,owner,deadline,status,required,created_by)
               values(:o,:i,:g,:title,:note,:d,:w,:due,:st,:req,:u)""",
            o=user.org,
            i=ids[n],
            g=gid,
            title=d.title,
            note=d.note,
            d=d.department,
            w=owner,
            due=stamp + timedelta(hours=d.hours),
            st=t.status,
            req=d.required,
            u=user.uid,
        )
        audit(
            s,
            user.org,
            gid,
            "task_created",
            user.uid,
            task=t.id,
            title=d.title,
            department=d.department,
            status=t.status,
            required=d.required,
        )
        emit(s, user.org, gid, "notify", message="TASK_ASSIGNED", recipient=str(owner))
    for t in fresh:
        for need in t.depends_on:
            s.run(
                "insert into task_dependencies(org,task,needs) values(:o,cast(:t as uuid),cast(:n as uuid))",
                o=user.org,
                t=t.id,
                n=need,
            )
    s.commit()
    return {"created": ids}


def change(s, user, tid, found, body):
    user.require(*STAFF)
    check_member(s, user)
    read_master(s, user.org)
    check(found, "Task unavailable", 404)
    gid = found["gid"]
    g = s.one("select * from grievances where org=:o and id=:g for update", o=user.org, g=gid)
    rows, deps, moves = load(s, user.org, [gid], locked=True)
    row = next((r for r in rows if r["id"] == tid), None)
    check(row, "Task unavailable", 404)
    cleared = not g["restricted"] or user.restricted
    if not cleared or not (user.role in SUPERVISORS or row["owner"] == user.uid):
        # Only someone who can already see the case learns that the task exists.
        seen = cleared and (user.role in SUPERVISORS or g["officer"] == user.uid)
        raise HTTPException(
            403 if seen else 404, "Permission denied" if seen else "Task unavailable"
        )
    check(g["status"] != "CLOSED", "Case is closed")

    items = model(rows, deps)
    by = {t.id: t for t in items}
    t = by[str(tid)]
    unmet = [by[n].title for n in t.depends_on if by[n].status != "DONE"]
    wait = "This task must wait until these are complete: " + ", ".join(unmet)
    action, note, org = body.action, body.note, user.org
    result = {"id": tid, "loop_stopped": False, "unblocked": []}

    check(t.status != "DONE", "Task is already complete")
    if action == "transfer":
        check(t.status != "ESCALATED", STOPPED)
    if action in ("start", "progress", "complete"):
        check(not unmet, wait)
    check(action in ACTIONS[t.status], "This step is not available for the task right now")

    try:
        if action == "start":
            rules.start_task(items, t.id)
            audit(s, org, gid, "task_started", user.uid, task=t.id, title=t.title)
        elif action == "progress":
            check(len(note) >= 5, "Describe the progress made", 422)
            rules.record_progress(items, t.id)
            audit(s, org, gid, "task_progress", user.uid, task=t.id, title=t.title, note=note)
        elif action == "complete":
            check(len(note) >= 5, "Describe what was done", 422)
            ready = rules.complete_task(items, t.id)
            result["unblocked"] = [by[i].title for i in ready]
            audit(
                s,
                org,
                gid,
                "task_completed",
                user.uid,
                task=t.id,
                title=t.title,
                note=note,
                unblocked=result["unblocked"],
            )
            for owner in dict.fromkeys(by[i].owner for i in ready if by[i].owner):
                emit(s, org, gid, "notify", message="TASK_READY", recipient=owner)
        else:
            check(len(note) >= 5, "Give a reason", 422)
            target = body.department
            check(target and target in set(departments(s, org)), "Check department", 422)
            source, holder = t.department, row["owner"]
            if action == "transfer":
                check(target != source, "The task is already with that department")
                to_owner = pick(s, org, target, g["restricted"], exclude=holder)
                boss = senior(s, org, source, target, g["restricted"], holder)
                stopped, record = rules.transfer_task(
                    t,
                    past(moves, tid),
                    to_dept=target,
                    to_owner=text(to_owner),
                    reason=note,
                    senior_officer=text(boss),
                )
                if not stopped:
                    check(to_owner, f"No available officer in {target}")
                    if t.status == "IN_PROGRESS":
                        t.status = "READY"
            else:
                to_owner = pick(s, org, target, g["restricted"], exclude=holder)
                check(to_owner, f"No available officer in {target}")
                stopped = False
                record = rules.reassign_escalated(
                    t, past(moves, tid), to_dept=target, to_owner=text(to_owner), reason=note
                )
            rules.refresh_task_states(items)
            s.run(
                """insert into task_transfers(org,task,from_department,to_department,from_owner,to_owner,
                   reason,progress_version,loop_stopped,actor)
                   values(:o,:t,:fd,:td,cast(:fo as uuid),cast(:tw as uuid),:why,:p,:stopped,:u)""",
                o=org,
                t=tid,
                fd=record.from_dept,
                td=record.to_dept,
                fo=record.from_owner,
                tw=record.to_owner,
                why=note,
                p=record.progress_version,
                stopped=stopped,
                u=user.uid,
            )
            who = people(s, org, [UUID(t.owner)])
            audit(
                s,
                org,
                gid,
                "task_loop_stopped"
                if stopped
                else ("task_transferred" if action == "transfer" else "task_reassigned"),
                user.uid,
                task=t.id,
                title=t.title,
                from_department=source,
                to_department=target,
                owner_level=level(who.get(UUID(t.owner))),
                reason=note,
                progress_version=record.progress_version,
            )
            if stopped:
                result["loop_stopped"] = True
                result["responsible"] = person(who, UUID(t.owner), user)
                emit(s, org, gid, "notify", message="TASK_LOOP", recipient=t.owner, role="reviewer")
            else:
                emit(s, org, gid, "notify", message="TASK_ASSIGNED", recipient=t.owner)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    save(s, org, rows, items)
    s.commit()
    result.update(status=t.status, department=t.department)
    return result


@router.post("/tasks/{tid}/actions")
def act(s: DB, user: User, tid: UUID, body: TaskAction):
    found = s.one("select gid from grievance_tasks where org=:o and id=:t", o=user.org, t=tid)
    try:
        return change(s, user, tid, found, body)
    except HTTPException:
        s.rollback()
        if found:
            audit(s, user.org, found["gid"], "denied", user.uid, action=f"task:{body.action}")
            s.commit()
        raise
