"""Extension 03: multi-department linked tasks, dependencies & loop stopping.

Pure domain module (no DB migration required yet; plugs straight into migration
011 after Ext 07 merges). Exposes `has_open_required_tasks` as the agreed
hand-off contract for Person A's closing check in `cases.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

TaskStatus = Literal["READY", "BLOCKED", "IN_PROGRESS", "DONE", "ESCALATED"]


@dataclass
class TransferRecord:
    task_id: str
    from_dept: str
    to_dept: str
    from_owner: str | None
    to_owner: str | None
    reason: str
    progress_version: int
    created: str = field(default_factory=lambda: datetime.now(UTC).isoformat())


@dataclass
class LinkedTask:
    id: str
    gid: str
    title: str
    department: str
    owner: str | None = None
    deadline: str | None = None
    status: TaskStatus = "READY"
    required: bool = True
    depends_on: list[str] = field(default_factory=list)
    progress_version: int = 0
    transfer_count: int = 0
    escalated_to: str | None = None
    escalation_reason: str | None = None


def validate_task_dag(tasks: list[LinkedTask]) -> None:
    """Validate unique IDs, existing dependencies, and acyclicity (DFS)."""
    by_id: dict[str, LinkedTask] = {}
    for t in tasks:
        if t.id in by_id:
            raise ValueError(f"Duplicate task id: {t.id}")
        by_id[t.id] = t
    for t in tasks:
        for dep in t.depends_on:
            if dep not in by_id:
                raise ValueError(f"Task {t.id} depends on unknown task {dep}")
            if dep == t.id:
                raise ValueError(f"Task {t.id} cannot depend on itself")

    visiting: set[str] = set()
    visited: set[str] = set()

    def dfs(tid: str) -> None:
        if tid in visited:
            return
        if tid in visiting:
            raise ValueError(f"Circular task dependency involving {tid}")
        visiting.add(tid)
        for dep in by_id[tid].depends_on:
            dfs(dep)
        visiting.remove(tid)
        visited.add(tid)

    for tid in by_id:
        dfs(tid)


def refresh_task_states(tasks: list[LinkedTask]) -> list[LinkedTask]:
    """Recompute READY vs BLOCKED strictly from prerequisite DONE statuses."""
    validate_task_dag(tasks)
    status_by_id = {t.id: t.status for t in tasks}
    for t in tasks:
        if t.status in ("DONE", "IN_PROGRESS", "ESCALATED"):
            continue
        unmet = [dep for dep in t.depends_on if status_by_id[dep] != "DONE"]
        t.status = "BLOCKED" if unmet else "READY"
    return tasks


def start_task(tasks: list[LinkedTask], task_id: str) -> LinkedTask:
    """Start a READY or ESCALATED task once prerequisites are DONE; refuse BLOCKED."""
    refresh_task_states(tasks)
    task = _find(tasks, task_id)
    if task.status == "BLOCKED":
        unmet = [d for d in task.depends_on if _find(tasks, d).status != "DONE"]
        raise ValueError(f"Task {task_id} is BLOCKED until {', '.join(unmet)} complete.")
    if task.status == "ESCALATED":
        unmet = [d for d in task.depends_on if _find(tasks, d).status != "DONE"]
        if unmet:
            raise ValueError(f"Task {task_id} is waiting on {', '.join(unmet)}.")
        task.status = "IN_PROGRESS"
        return task
    if task.status != "READY":
        raise ValueError(f"Task {task_id} cannot be started from status {task.status}.")
    task.status = "IN_PROGRESS"
    return task


def complete_task(tasks: list[LinkedTask], task_id: str) -> list[str]:
    """Mark a task DONE and return IDs of newly unlocked downstream tasks."""
    refresh_task_states(tasks)
    before = {t.id: t.status for t in tasks}
    task = _find(tasks, task_id)
    if task.status not in ("READY", "IN_PROGRESS", "ESCALATED"):
        raise ValueError(f"Task {task_id} cannot be completed from status {task.status}.")
    unmet = [d for d in task.depends_on if _find(tasks, d).status != "DONE"]
    if unmet:
        raise ValueError(f"Task {task_id} cannot complete until {', '.join(unmet)} complete.")
    task.status = "DONE"
    task.progress_version += 1
    refresh_task_states(tasks)
    return [t.id for t in tasks if before[t.id] == "BLOCKED" and t.status == "READY"]


def reassign_escalated(
    task: LinkedTask,
    history: list[TransferRecord],
    *,
    to_dept: str,
    to_owner: str,
    reason: str,
) -> TransferRecord:
    """Allow senior owner to explicitly reassign an ESCALATED task without looping."""
    if task.status != "ESCALATED":
        raise ValueError(f"Task {task.id} is not ESCALATED.")
    if not reason.strip():
        raise ValueError("Reassignment reason is required.")
    record = TransferRecord(
        task_id=task.id,
        from_dept=task.department,
        to_dept=to_dept,
        from_owner=task.owner,
        to_owner=to_owner,
        reason=reason.strip(),
        progress_version=task.progress_version + 1,
    )
    history.append(record)
    task.department = to_dept
    task.owner = to_owner
    task.progress_version += 1
    task.transfer_count += 1
    task.status = "READY"
    return record


def record_progress(tasks: list[LinkedTask], task_id: str) -> LinkedTask:
    """Advance progress_version when real work occurs so legitimate transfers aren't flagged."""
    task = _find(tasks, task_id)
    if task.status == "DONE":
        raise ValueError(f"Task {task_id} is already DONE.")
    task.progress_version += 1
    return task


def transfer_task(
    task: LinkedTask,
    history: list[TransferRecord],
    *,
    to_dept: str,
    to_owner: str | None,
    reason: str,
    senior_officer: str,
) -> tuple[bool, TransferRecord]:
    """Transfer a task and stop unchanged A -> B -> A ping-pong loops.

    Returns `(loop_stopped, record)`. When a loop is detected at the same
    `progress_version`, transfers stop, `task.status` becomes `ESCALATED`, and
    explicit responsibility is assigned to `senior_officer`.
    """
    if not reason.strip():
        raise ValueError("Transfer reason is required.")
    if task.status in ("DONE", "ESCALATED"):
        raise ValueError(f"Task {task.id} cannot be transferred in status {task.status}.")
    if to_dept == task.department and to_owner == task.owner:
        raise ValueError("Task is already assigned to that department and owner.")

    relevant = [
        h for h in history if h.task_id == task.id and h.progress_version == task.progress_version
    ]
    # Intra-department reassignment (same dept, different officer) is NOT a hand-off loop.
    # Only flag when moving to a DIFFERENT department that the task already left.
    inter_dept = [h for h in relevant if h.from_dept != h.to_dept]
    previously_left_depts = {h.from_dept for h in inter_dept}
    loop_detected = to_dept != task.department and to_dept in previously_left_depts

    record = TransferRecord(
        task_id=task.id,
        from_dept=task.department,
        to_dept=to_dept,
        from_owner=task.owner,
        to_owner=senior_officer if loop_detected else to_owner,
        reason=reason.strip(),
        progress_version=task.progress_version,
    )
    history.append(record)
    task.transfer_count += 1

    if loop_detected:
        task.status = "ESCALATED"
        task.owner = senior_officer
        task.escalated_to = senior_officer
        task.escalation_reason = (
            f"Hand-off loop stopped: task returned to {to_dept} with no progress "
            f"(progress_version={task.progress_version}). Assigned to senior officer."
        )
        return True, record

    task.department = to_dept
    task.owner = to_owner
    return False, record


def has_open_required_tasks(tasks: list[LinkedTask]) -> bool:
    """Hand-off contract for Person A's closing check in `cases.py`.

    Returns True if ANY required task under the grievance is not yet DONE.
    """
    return any(t.required and t.status != "DONE" for t in tasks)


def burst_pipe_template(
    gid: str,
    *,
    water_owner: str | None = None,
    electricity_owner: str | None = None,
    road_owner: str | None = None,
) -> list[LinkedTask]:
    """Build the Ext 03 demo DAG: Water || Electricity -> Road (blocked until pipe fixed)."""
    tasks = [
        LinkedTask(
            id="task-water",
            gid=gid,
            title="Repair burst water pipe",
            department="D002",
            owner=water_owner,
            status="READY",
        ),
        LinkedTask(
            id="task-electricity",
            gid=gid,
            title="Inspect damaged streetlight",
            department="D005",
            owner=electricity_owner,
            status="READY",
        ),
        LinkedTask(
            id="task-road",
            gid=gid,
            title="Restore damaged road surface",
            department="D001",
            owner=road_owner,
            status="BLOCKED",
            depends_on=["task-water"],
        ),
    ]
    return refresh_task_states(tasks)


def _find(tasks: list[LinkedTask], task_id: str) -> LinkedTask:
    for t in tasks:
        if t.id == task_id:
            return t
    raise KeyError(f"Unknown task: {task_id}")
