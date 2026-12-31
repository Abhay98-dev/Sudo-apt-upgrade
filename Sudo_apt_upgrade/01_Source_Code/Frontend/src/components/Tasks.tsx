import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import {
  api,
  cache,
  useData,
  type Detail,
  type Task,
  type TaskBoard,
} from "../services/api";
import { date, department } from "../services/format";
import { EmptyState, ErrorState, PageHeader, Skeleton } from "./Shared";

// Extension 03. Linked tasks of one report: who owns each, what can start and what must wait.
const STATE: Record<string, [string, string]> = {
  READY: ["Can start now", "info"],
  BLOCKED: ["Must wait", "warning"],
  IN_PROGRESS: ["In progress", "info"],
  DONE: ["Done", "success"],
  ESCALATED: ["With a senior officer", "warning"],
};
const STEP: Record<string, string> = {
  start: "Start task",
  progress: "Record progress",
  complete: "Mark task complete",
  transfer: "Transfer task",
  reassign: "Assign to a department",
};
const said = (e: unknown) => (e instanceof Error ? e.message : String(e));
// Two refusals end in a name the server fills in; translate only the fixed part.
const OPENING = [
  "This task must wait until these are complete:",
  "No available officer in",
];
function told(t: (key: string) => string, message: string) {
  const start = OPENING.find((o) => message.startsWith(o));
  if (!start) return t(message);
  const rest = message.slice(start.length).trim();
  return t(start) + " " + (start === OPENING[1] ? department(rest) : rest);
}

function Holder({ who }: { who: Task["owner"] }) {
  const { t } = useTranslation();
  if (!who) return <>{t("Unassigned")}</>;
  return (
    <>
      {t(who.level)}
      {who.you ? " (" + t("you") + ")" : who.email ? " · " + who.email : ""}
    </>
  );
}

function TaskCard({
  task,
  departments,
}: {
  task: Task;
  departments: string[];
}) {
  const { t } = useTranslation();
  const [note, write] = useState(""),
    [target, pick] = useState(""),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  const [state, tone] = STATE[task.status] || [task.status, "neutral"];
  const moves = task.actions.some((a) => a === "transfer" || a === "reassign");
  async function run(action: string) {
    wait(true);
    fail("");
    try {
      await api("tasks/" + task.id + "/actions", {
        action,
        note: note.trim(),
        department:
          action === "transfer" || action === "reassign" ? target : null,
      });
      write("");
      pick("");
    } catch (e) {
      fail(said(e));
    } finally {
      await cache.invalidateQueries();
      wait(false);
    }
  }
  return (
    <div className="task stack">
      <div className="row">
        <strong>{task.title}</strong>
        <span className={"pill " + tone}>{t(state)}</span>
      </div>
      {task.case && (
        <small>
          {t("Report")} ·{" "}
          {task.case.open ? (
            <Link to={"/case/" + task.gid}>{task.case.tracking_id}</Link>
          ) : (
            task.case.tracking_id
          )}
        </small>
      )}
      <small>
        {department(task.department)} · {t("Owner")}:{" "}
        <Holder who={task.owner} /> ·{" "}
        {task.completed
          ? t("Completed") + " " + date(task.completed)
          : t("Deadline") + " " + date(task.deadline)}
        {task.overdue && " · " + t("Overdue")}
        {!task.required && " · " + t("Optional")}
      </small>
      {task.note && <p>{task.note}</p>}
      {task.waiting_on.length > 0 && (
        <p className="hint warn">
          {t("Must wait until this is complete")}:{" "}
          {task.waiting_on.map((w) => w.title).join(", ")}
        </p>
      )}
      {task.loop_stopped && (
        <p className="hint warn">
          <strong>
            {t(
              "Transfers are stopped. This task was sent back without any progress.",
            )}
          </strong>{" "}
          {t("Responsible now")}: <Holder who={task.responsible} />
        </p>
      )}
      {task.transfers.length > 0 && (
        <details>
          <summary>
            {t("Transfer history")} · {task.transfers.length}
          </summary>
          <ol className="stack">
            {task.transfers.map((m, n) => (
              <li key={n}>
                {date(m.created)} · {department(m.from_department)} →{" "}
                {department(m.to_department)}
                {m.reason && " · " + m.reason}
                {m.by && (
                  <>
                    {" "}
                    · {t("By")}: <Holder who={m.by} />
                  </>
                )}
                {m.loop_stopped && <strong> · {t("Loop stopped here")}</strong>}
              </li>
            ))}
          </ol>
        </details>
      )}
      {task.actions.length > 0 && (
        <>
          <input
            aria-label={t("Note")}
            placeholder={t("Note: what was done, or why it is being moved")}
            value={note}
            maxLength={500}
            onChange={(e) => write(e.target.value)}
          />
          {moves && (
            <select
              aria-label={t("Department")}
              value={target}
              onChange={(e) => pick(e.target.value)}
            >
              <option value="">{t("Choose a department")}</option>
              {departments
                .filter((d) => d !== task.department || task.loop_stopped)
                .map((d) => (
                  <option key={d} value={d}>
                    {department(d)}
                  </option>
                ))}
            </select>
          )}
          <div className="actions">
            {task.actions.map((a) => (
              <button key={a} disabled={busy} onClick={() => run(a)}>
                {t(STEP[a] || a)}
              </button>
            ))}
          </div>
        </>
      )}
      {error && <p role="alert">{told(t, error)}</p>}
    </div>
  );
}

type Draft = {
  title: string;
  department: string;
  hours: number;
  required: boolean;
  wait: string;
};
const blank: Draft = {
  title: "",
  department: "",
  hours: 48,
  required: true,
  wait: "",
};

function AddTasks({ g, board }: { g: Detail; board: TaskBoard }) {
  const { t } = useTranslation();
  const [drafts, set] = useState<Draft[]>([]),
    [busy, wait] = useState(false),
    [error, fail] = useState("");
  const find = (p: RegExp) => board.departments.find((d) => p.test(d)) || "";
  const change = (n: number, next: Partial<Draft>) =>
    set(drafts.map((d, i) => (i === n ? { ...d, ...next } : d)));
  // Later rows point at earlier rows by position, so keep those positions right.
  const remove = (n: number) =>
    set(
      drafts
        .filter((_, i) => i !== n)
        .map((d) => {
          if (!d.wait.startsWith("n:")) return d;
          const k = Number(d.wait.slice(2));
          return { ...d, wait: k === n ? "" : k > n ? "n:" + (k - 1) : d.wait };
        }),
    );
  const example = () =>
    set([
      {
        ...blank,
        title: "Repair burst water pipe",
        department: find(/water/i),
        hours: 24,
      },
      {
        ...blank,
        title: "Inspect streetlight",
        department: find(/electric/i),
        hours: 24,
      },
      {
        ...blank,
        title: "Repair road surface",
        department: find(/public works|road/i),
        hours: 72,
        wait: "n:0",
      },
    ]);
  async function save() {
    wait(true);
    fail("");
    try {
      await api("grievances/" + g.id + "/tasks", {
        tasks: drafts.map((d) => ({
          title: d.title.trim(),
          department: d.department,
          hours: d.hours,
          required: d.required,
          needs: d.wait.startsWith("n:") ? [Number(d.wait.slice(2))] : [],
          after: d.wait.startsWith("t:") ? [d.wait.slice(2)] : [],
        })),
      });
      set([]);
    } catch (e) {
      fail(said(e));
    } finally {
      await cache.invalidateQueries();
      wait(false);
    }
  }
  const open = board.tasks.filter((x) => x.status !== "DONE");
  return (
    <div className="stack">
      {drafts.map((d, n) => (
        <div className="task stack" key={n}>
          <input
            aria-label={t("Task")}
            placeholder={t("What needs to be done")}
            value={d.title}
            maxLength={120}
            onChange={(e) => change(n, { title: e.target.value })}
          />
          <select
            aria-label={t("Department")}
            value={d.department}
            onChange={(e) => change(n, { department: e.target.value })}
          >
            <option value="">{t("Choose a department")}</option>
            {board.departments.map((x) => (
              <option key={x} value={x}>
                {department(x)}
              </option>
            ))}
          </select>
          <select
            aria-label={t("Must wait for")}
            value={d.wait}
            onChange={(e) => change(n, { wait: e.target.value })}
          >
            <option value="">{t("Can start now")}</option>
            {drafts.map(
              (x, i) =>
                i !== n &&
                x.title.trim() && (
                  <option key={"n" + i} value={"n:" + i}>
                    {t("Must wait for")}: {x.title}
                  </option>
                ),
            )}
            {open.map((x) => (
              <option key={x.id} value={"t:" + x.id}>
                {t("Must wait for")}: {x.title}
              </option>
            ))}
          </select>
          <div className="actions">
            <label>
              {t("Hours to finish")}{" "}
              <input
                type="number"
                min={1}
                max={720}
                value={d.hours}
                onChange={(e) =>
                  change(n, { hours: Number(e.target.value) || 1 })
                }
              />
            </label>
            <label>
              <input
                type="checkbox"
                checked={d.required}
                onChange={(e) => change(n, { required: e.target.checked })}
              />{" "}
              {t("Required to resolve the report")}
            </label>
            <button className="text-button" onClick={() => remove(n)}>
              {t("Remove")}
            </button>
          </div>
        </div>
      ))}
      <div className="actions">
        <button onClick={() => set([...drafts, blank])}>
          {t("Add a task")}
        </button>
        {!drafts.length && !board.tasks.length && (
          <button onClick={example}>{t("Burst pipe example")}</button>
        )}
        {drafts.length > 0 && (
          <button
            disabled={
              busy ||
              drafts.some((d) => d.title.trim().length < 3 || !d.department)
            }
            onClick={save}
          >
            {t("Save tasks")}
          </button>
        )}
      </div>
      {error && <p role="alert">{told(t, error)}</p>}
    </div>
  );
}

export function Tasks({ g }: { g: Detail }) {
  const { t } = useTranslation();
  const { data } = useData<TaskBoard>("grievances/" + g.id + "/tasks");
  if (!data || (!data.tasks.length && !data.can_add)) return null;
  return (
    <section className="panel stack">
      <h3>{t("Linked tasks")}</h3>
      {data.tasks.length > 0 && (
        <p className={"hint" + (data.open_required ? " warn" : "")}>
          {data.open_required
            ? t(
                "This report stays open until every required task is complete.",
              ) +
              " " +
              t("Required tasks still open") +
              ": " +
              data.open_required
            : t("All required tasks are complete.")}
        </p>
      )}
      {data.tasks.map((task) => (
        <TaskCard key={task.id} task={task} departments={data.departments} />
      ))}
      {data.can_add && <AddTasks g={g} board={data} />}
    </section>
  );
}

export function MyTasks() {
  const { t } = useTranslation();
  const { data, error, refetch } = useData<TaskBoard>("tasks");
  return (
    <>
      <PageHeader title={t("My tasks")} />
      <div className="panel stack">
        {error ? (
          <ErrorState retry={refetch} />
        ) : !data ? (
          <Skeleton />
        ) : !data.tasks.length ? (
          <EmptyState>{t("No tasks are assigned to you")}</EmptyState>
        ) : (
          data.tasks.map((task) => (
            <TaskCard
              key={task.id}
              task={task}
              departments={data.departments}
            />
          ))
        )}
      </div>
    </>
  );
}
