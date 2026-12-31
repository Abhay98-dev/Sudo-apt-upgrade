import { FieldReview, PhotoQueue } from "../components/FieldReview";
import { OfficerHotspots } from "../components/Hotspots";
import { DeadlineHistory } from "../components/DeadlineHistory";
import { Silence } from "../components/Silence";
import { Tasks } from "../components/Tasks";
import { PolicyDetails } from "../components/PolicyDetails";
import { Timeline, Technical, ReportBody } from "../components/CaseParts";
import {
  EmptyState,
  StatCard,
  CopyID,
  DueIndicator,
  ErrorState,
  PageHeader,
  PriorityBadge,
  Skeleton,
  StatusBadge,
  Toast,
} from "../components/Shared";
import {
  date,
  day,
  workflow,
  short,
  plain,
  department,
  useCatalog,
  finished,
} from "../services/format";
import { useState, useRef, useEffect } from "react";
import { useTranslation } from "react-i18next";
import {
  useNavigate,
  useLocation,
  useParams,
  useSearchParams,
  Link,
} from "react-router-dom";
import {
  ArrowLeft,
  ArrowRight,
  Plus,
  RefreshCw,
  AlertTriangle,
  CalendarDays,
  CheckCheck,
  Clock3,
  FileText,
  FolderOpen,
  MessageCircle,
  Users,
} from "lucide-react";
import { Button } from "../components/ui/button";
import {
  api,
  cache,
  upload,
  useData,
  tongue,
  type Actor,
  type Case,
  type Detail,
  type Registry,
  type Notice,
  type Match,
  type Review,
} from "../services/api";
function Back({ fallback = "/" }: { fallback?: string }) {
  const { t } = useTranslation(),
    navigate = useNavigate(),
    location = useLocation();
  return (
    <button
      type="button"
      className="back-link"
      onClick={() =>
        location.state?.fromPortal && window.history.state?.idx > 0
          ? navigate(-1)
          : navigate(fallback, { replace: true })
      }
    >
      <ArrowLeft size={18} aria-hidden />
      {t("Back")}
    </button>
  );
}
function Pager({
  offset,
  set,
  count,
}: {
  offset: number;
  set: (v: number) => void;
  count: number;
}) {
  const { t } = useTranslation();
  return offset || count === 25 ? (
    <div className="actions">
      <Button
        variant="outline"
        disabled={!offset}
        onClick={() => set(offset - 25)}
      >
        {t("Previous")}
      </Button>
      <Button disabled={count < 25} onClick={() => set(offset + 25)}>
        {t("Next")}
      </Button>
    </div>
  ) : null;
}
function Progress({ status }: { status: string }) {
  const { t } = useTranslation();
  const step =
    status === "CLOSED"
      ? 3
      : status === "RESOLVED"
        ? 2
        : ["ASSIGNED", "IN_PROGRESS"].includes(status)
          ? 1
          : 0;
  return (
    <ol className="steps" aria-label={t("Progress")}>
      {["submitted", "assigned", "resolved", "closed"].map((s, i) => (
        <li
          key={s}
          className={i <= step ? "complete" : ""}
          aria-current={i === step ? "step" : undefined}
        >
          {plain(s)}
        </li>
      ))}
    </ol>
  );
}

function RiskCheck({ active }: { active: Case[] }) {
  const { t } = useTranslation();
  const [risk, set] = useState<number | null>(null),
    [busy, wait] = useState(false),
    [failed, fail] = useState(false);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  async function check() {
    const token = new AbortController();
    controller.current = token;
    wait(true);
    fail(false);
    try {
      let n = 0;
      // The queue has no forecast field. Read only this officer's open
      // cases on demand, sequentially, to avoid exhausting the SQL pool.
      for (const c of active) {
        if (token.signal.aborted) return;
        const detail = await api<Detail>("grievances/" + c.id);
        if (!finished(detail.status) && detail.estimate?.risk === "high") n++;
      }
      set(n);
    } catch {
      fail(true);
    } finally {
      wait(false);
    }
  }
  return (
    <StatCard
      title={t("High risk")}
      icon={AlertTriangle}
      tone="warning"
      value={
        !active.length ? (
          0
        ) : (
          <button className="text-button" disabled={busy} onClick={check}>
            {busy
              ? t("Loading…")
              : failed
                ? t("Retry")
                : risk === null
                  ? t("Check risk")
                  : risk + " · " + t("Refresh")}
          </button>
        )
      }
    />
  );
}

function Start({ g }: { g: Case }) {
  const { t } = useTranslation();
  const [busy, wait] = useState(false),
    [error, fail] = useState("");
  async function start() {
    wait(true);
    fail("");
    try {
      const detail = await api<Detail>("grievances/" + g.id);
      if (detail.status !== "ASSIGNED") throw Error(t("Refresh this case"));
      await api("grievances/" + g.id + "/actions", {
        version: detail.version,
        action: "start",
      });
      await cache.invalidateQueries();
    } catch (err) {
      fail(String(err));
    } finally {
      wait(false);
    }
  }
  return (
    <div>
      <Button disabled={busy} onClick={start}>
        {t("start")}
      </Button>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

function order(a: Case, b: Case) {
  const rank = (c: Case) =>
    finished(c.status) ? 2 : c.due && Date.parse(c.due) < Date.now() ? 0 : 1;
  const priority = (c: Case) =>
    ["LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL"].indexOf(c.priority || "");
  return (
    rank(a) - rank(b) ||
    priority(b) - priority(a) ||
    (a.due ? Date.parse(a.due) : Infinity) -
      (b.due ? Date.parse(b.due) : Infinity)
  );
}

export function Queue({ me }: { me: Actor }) {
  const { t } = useTranslation(),
    [status, set] = useState(""),
    [offset, page] = useState(0);
  const citizen = me.role === "citizen",
    officer = me.role === "officer",
    reviewer = me.role === "reviewer";
  const q = useData<Case[]>(
    "grievances/me?status=" + status + "&offset=" + offset,
  );
  const catalog = useCatalog(),
    team = useData<Registry>("departments", reviewer);
  const rows = q.data || [],
    active = rows.filter((c) => !finished(c.status));
  const overdue = active.filter(
    (c) => c.due && Date.parse(c.due) < Date.now(),
  ).length;
  const roster = team.data?.officers || [];
  const pending = [
    "SUBMITTED",
    "TRIAGE",
    "UNDER_REVIEW",
    "REOPENED",
    "AWAITING_CLARIFICATION",
  ];
  const action = citizen
    ? "New report"
    : reviewer
      ? "Review case"
      : "Manage roster";
  const title = t(citizen ? "My reports" : "Work queue");
  const sorted = officer
    ? [...rows].sort(order)
    : reviewer
      ? [...rows].sort(
          (a, b) =>
            Number(pending.includes(b.status)) -
              Number(pending.includes(a.status)) || order(a, b),
        )
      : rows;
  return (
    <>
      <PageHeader
        title={title}
        subtitle={t(
          officer
            ? "Most urgent work first"
            : reviewer
              ? "Review pending reports and route cases."
              : citizen
                ? "Track updates and respond to requests."
                : "Monitor cases or manage operations.",
        )}
      >
        {officer ? (
          <Button
            variant="outline"
            disabled={q.isFetching}
            onClick={() => q.refetch()}
          >
            <RefreshCw size={16} />
            {t("Refresh")}
          </Button>
        ) : (
          <Button asChild>
            <Link
              to={citizen ? "/new" : reviewer ? "/reviews" : "/admin"}
              state={me.role === "admin" ? { roster: true } : undefined}
            >
              {citizen ? <Plus size={18} /> : <ArrowRight size={18} />}
              {t(action)}
            </Link>
          </Button>
        )}
      </PageHeader>
      {catalog.query.error && <ErrorState retry={catalog.query.refetch} />}
      {officer && <OfficerHotspots />}
      {reviewer && team.error && <ErrorState retry={team.refetch} />}
      {q.error ? (
        <ErrorState retry={q.refetch} />
      ) : !q.data ? (
        <Skeleton />
      ) : (
        <>
          {(offset > 0 || rows.length === 25 || status) && (
            <p className="scope">
              {t("Case counts and sorting apply to this page.")}
            </p>
          )}
          <div className="stats">
            {!officer && (
              <StatCard
                title={t(reviewer ? "Unassigned" : "Open cases")}
                value={
                  reviewer
                    ? active.filter((g) => pending.includes(g.status)).length
                    : active.length
                }
                icon={FolderOpen}
              />
            )}
            {citizen ? (
              <>
                <StatCard
                  title={t("Resolved or closed")}
                  value={rows.length - active.length}
                  icon={CheckCheck}
                  tone="info"
                />
                <StatCard
                  title={t("Reply needed")}
                  value={
                    rows.filter((g) => g.status === "AWAITING_CLARIFICATION")
                      .length
                  }
                  icon={MessageCircle}
                  tone="warning"
                />
              </>
            ) : (
              <StatCard
                title={t("Overdue")}
                value={overdue}
                icon={Clock3}
                tone="danger"
              />
            )}
            {officer && (
              <>
                <StatCard
                  title={t("Due today")}
                  value={
                    active.filter(
                      (g) =>
                        g.due &&
                        new Date(g.due).toDateString() ===
                          new Date().toDateString(),
                    ).length
                  }
                  icon={CalendarDays}
                  tone="info"
                />
                <RiskCheck
                  active={active}
                  key={active.map((c) => c.id + c.status).join()}
                />
              </>
            )}
            {reviewer && (
              <StatCard
                title={t("Team load")}
                value={
                  team.data
                    ? roster.reduce((n, r) => n + r.workload, 0) +
                      " / " +
                      roster.reduce((n, r) => n + r.capacity, 0)
                    : "—"
                }
                icon={Users}
                tone="info"
              />
            )}
          </div>
          {officer && (
            <section className="panel roster-summary">
              {me.roster ? (
                <>
                  <div className="row">
                    <h3>{department(me.roster.department)}</h3>
                    <span className="pill neutral">
                      {t(
                        !me.roster.available
                          ? "Unavailable"
                          : me.roster.workload >= me.roster.capacity
                            ? "At capacity"
                            : "Available",
                      )}
                    </span>
                  </div>
                  <p>
                    {t("{{used}} of {{max}} active assignments", {
                      used: me.roster.workload,
                      max: me.roster.capacity,
                    })}{" "}
                    ·{" "}
                    {t(
                      me.restricted
                        ? "Cleared for restricted work"
                        : "Routine work",
                    )}
                  </p>
                  <progress
                    value={me.roster.workload}
                    max={me.roster.capacity}
                    aria-label={t("Workload")}
                  />
                </>
              ) : (
                <p className="hint warn">
                  {t(
                    "No department assigned. Ask an administrator to add you to the roster.",
                  )}
                </p>
              )}
              <small>
                {t("Officer")} · <CopyID id={me.uid} />
              </small>
            </section>
          )}
          <section className="panel queue">
            <div className="row queue-head">
              <h3>{t(citizen ? "Report activity" : "Cases")}</h3>
              <select
                aria-label={t("Status")}
                value={status}
                onChange={(e) => {
                  set(e.target.value);
                  page(0);
                }}
              >
                <option value="">{t("All statuses")}</option>
                {workflow.map((st) => (
                  <option key={st} value={st}>
                    {plain(st)}
                  </option>
                ))}
              </select>
            </div>
            {sorted.map((g) => {
              const path = "/case/" + g.id;
              return (
                <article className="case-row" key={g.id}>
                  <Link
                    to={path}
                    state={{ fromPortal: true }}
                    className="case-link"
                  >
                    <span className="tile success">
                      {finished(g.status) ? (
                        <CheckCheck size={20} />
                      ) : (
                        <FileText size={20} />
                      )}
                    </span>
                    <div>
                      <h4>{catalog.title(g.category)}</h4>
                      <small>
                        {g.tracking_id} · {day(g.created)}
                        {!citizen && g.category && " · " + g.category}
                      </small>
                    </div>
                    <StatusBadge status={g.status} />
                    {citizen && <Progress status={g.status} />}
                  </Link>
                  <div className="case-next">
                    {!citizen && <PriorityBadge priority={g.priority} />}
                    {!finished(g.status) && <DueIndicator due={g.due} />}
                    {officer && g.status === "ASSIGNED" ? (
                      <Start g={g} />
                    ) : (
                      <Link
                        className="next-link"
                        state={{ fromPortal: true }}
                        to={path}
                      >
                        {t(
                          citizen && g.status === "AWAITING_CLARIFICATION"
                            ? "reply"
                            : officer && g.status === "IN_PROGRESS"
                              ? "resolve"
                              : reviewer && g.status === "UNDER_REVIEW"
                                ? "Review case"
                                : "View",
                        )}
                        <ArrowRight size={16} />
                      </Link>
                    )}
                  </div>
                </article>
              );
            })}
            {!rows.length && (
              <EmptyState>
                <h3>
                  {t(
                    status
                      ? "No matches for this status"
                      : officer
                        ? "No assignments yet"
                        : "No reports yet",
                  )}
                </h3>
                {officer && !status && (
                  <p>{t("Only cases assigned to you appear here.")}</p>
                )}
                {status && (
                  <Button
                    variant="outline"
                    onClick={() => {
                      set("");
                      page(0);
                    }}
                  >
                    {t("Clear filter")}
                  </Button>
                )}
              </EmptyState>
            )}
            <Pager count={rows.length} offset={offset} set={page} />
          </section>
        </>
      )}
    </>
  );
}
export function InboxPage() {
  const navigate = useNavigate(),
    { t } = useTranslation(),
    [params, setParams] = useSearchParams(),
    location = useLocation(),
    offset = Number(params.get("offset")) || 0;
  const page = (n: number) =>
    setParams({ offset: String(n) }, { replace: true, state: location.state });
  const [readError, showReadError] = useState("");
  const { data, error, refetch } = useData<Notice[]>(
    "notifications?offset=" + offset,
  );
  return (
    <>
      <Back />
      <PageHeader title={t("Notifications")} />
      {readError && <p role="alert">{readError}</p>}
      <Preferences />
      <div className="stack">
        {error ? (
          <ErrorState retry={refetch} />
        ) : !data ? (
          <Skeleton />
        ) : !data.length ? (
          <EmptyState>{t("No updates yet")}</EmptyState>
        ) : (
          data.map((n) => (
            <button
              className={"panel notice w-full" + (n.seen ? "" : " unread")}
              key={n.event}
              onClick={async () => {
                try {
                  await api("notifications/" + n.event + "/read", {});
                  cache.invalidateQueries();
                  if (!n.gid) {
                    // A task notice for someone who cannot open the report itself.
                    if (n.message.startsWith("TASK_")) navigate("/tasks");
                    return;
                  }
                  navigate("/case/" + n.gid, {
                    state: { fromPortal: true, inbox: true },
                  });
                } catch (e) {
                  showReadError(String(e));
                }
              }}
            >
              <strong>
                {!n.seen && "● "}
                {plain(n.message)}
              </strong>
              {n.simulated && (
                <small>
                  {n.simulated.email_body ? (
                    <>
                      {t("Simulated email")} · {n.simulated.email_subject} ·{" "}
                      {n.simulated.email_body}
                      {n.simulated.email_receipt && (
                        <span>
                          {" "}
                          · {t("Simulator receipt")}{" "}
                          {short(n.simulated.email_receipt)}
                        </span>
                      )}
                      <br />
                      {t("Simulated WhatsApp")} · {n.simulated.whatsapp_body}
                      {n.simulated.whatsapp_receipt && (
                        <span>
                          {" "}
                          · {t("Simulator receipt")}{" "}
                          {short(n.simulated.whatsapp_receipt)}
                        </span>
                      )}
                    </>
                  ) : (
                    <>
                      {t("Simulated email")} + WhatsApp ·{" "}
                      {plain(n.simulated.template)}
                    </>
                  )}
                </small>
              )}
              <time>{date(n.created)}</time>
              <ArrowRight size={17} aria-hidden />
            </button>
          ))
        )}
        <Pager offset={offset} set={page} count={data?.length || 0} />
      </div>
    </>
  );
}
export function Reviews() {
  const [offset, page] = useState(0),
    { t } = useTranslation(),
    catalog = useCatalog();
  const q = useData<Review[]>("reviews?offset=" + offset);
  return (
    <>
      <PageHeader
        title={t("Reviews")}
        subtitle={t("Review the oldest requests first.")}
      />
      <PhotoQueue />
      {catalog.query.error && <ErrorState retry={catalog.query.refetch} />}
      {q.error ? (
        <ErrorState retry={q.refetch} />
      ) : !q.data ? (
        <Skeleton />
      ) : (
        <div className="stack">
          {!q.data.length && <EmptyState>{t("No pending reviews")}</EmptyState>}
          {q.data.map((r) => (
            <Link
              className="panel row"
              key={r.id}
              state={{ fromPortal: true }}
              to={"/case/" + r.gid + "?review=" + r.id}
            >
              <div>
                <h3>
                  {catalog.title(r.proposal?.category || r.evidence.category)}
                </h3>
                <small>{r.tracking_id}</small>
                <p>{t(r.reason)}</p>
              </div>
              <span className="next-link">
                {t("Review case")} <ArrowRight size={16} />
              </span>
            </Link>
          ))}
          <Pager offset={offset} set={page} count={q.data.length} />
        </div>
      )}
    </>
  );
}
function Actions({ g, me, review }: { g: Detail; me: Actor; review?: Review }) {
  const { t } = useTranslation();
  const catalog = useCatalog();
  const staff = me.role === "admin" || me.role === "reviewer",
    st = g.status;
  const assigning =
    staff &&
    (!g.restricted || me.role === "reviewer") &&
    (["SUBMITTED", "TRIAGE", "REOPENED"].includes(st) || !!review);
  const registry = useData<Registry>("departments?gid=" + g.id, assigning);
  const [category, select] = useState(
      review?.proposal?.category || g.extracted?.category || "",
    ),
    [priority, set] = useState(
      [
        review?.proposal?.priority,
        review?.evidence.priority,
        g.extracted?.severity,
      ].find(
        (v) => v && ["LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL"].includes(v),
      ) || "MEDIUM",
    ),
    [officer, choose] = useState(review?.proposal?.officer || ""),
    [incident, link] = useState(review?.proposal?.incident || "");
  const [note, write] = useState(""),
    [score, rate] = useState(0),
    [msg, show] = useState(""),
    [busy, wait] = useState(false),
    [proof, attach] = useState<File>();
  const evidence = g.evidence_checks?.find((e) => e.version === g.version);
  const approved = evidence?.decision === "approved" ? evidence : undefined;
  const needsPhoto =
    g.policy?.evidence_mode === "before_after" ||
    evidence?.decision === "rejected";
  const policy = registry.data?.policies.find((p) => p.category === category);
  const matches = useData<Match[]>(
    "grievances/" +
      g.id +
      "/candidates?category=" +
      encodeURIComponent(category),
    assigning && !!policy?.radius,
  );
  const eligible =
    registry.data?.officers.filter(
      (o) =>
        o.available &&
        (me.role === "reviewer" || (o.tier ?? 0) === g.level) &&
        o.department === policy?.department &&
        (!(g.restricted || policy?.restricted) || o.restricted) &&
        (incident || o.workload < o.capacity),
    ) || [];
  const validOfficer = eligible.some((o) => o.uid === officer);
  const changed =
    review?.proposal &&
    (category !== review.proposal.category ||
      priority !== review.proposal.priority ||
      officer !== review.proposal.officer ||
      incident !== (review.proposal.incident || "") ||
      policy?.version !== review.proposal.policy_version);
  const route = {
    category,
    priority,
    officer,
    incident: incident || null,
    policy_version: policy?.version,
  };
  async function act(action: string) {
    if (review && note.trim().length < 3) {
      show(t("Enter a decision reason of at least 3 characters."));
      return;
    }
    wait(true);
    try {
      if (review)
        await api("reviews/" + review.id + "/decision", {
          decision: action,
          comment: note,
          version: review.version,
          route: action === "modify" ? route : null,
        });
      else
        await api("grievances/" + g.id + "/actions", {
          action,
          note: action === "resolve" && approved ? approved.note : note,
          version: g.version,
          service_code:
            action === "confirm_service"
              ? g.service_correction?.code
              : undefined,
          route: action === "assign" ? route : null,
          score: action === "feedback" ? score : null,
          evidence:
            action === "resolve"
              ? (approved?.attachment ?? (proof ? await upload(proof) : null))
              : null,
        });
      write("");
      attach(undefined);
      show(t(review ? "Decision queued. Checking assignment…" : "Saved"));
      await cache.invalidateQueries();
    } catch (e) {
      show(String(e));
      if (review) cache.invalidateQueries({ queryKey: ["departments"] });
    } finally {
      wait(false);
    }
  }
  const chooseDuplicate =
    !!review?.evidence.candidates?.length && !review.proposal?.incident;
  if (g.status === "AWAITING_CLARIFICATION" && g.policy?.missing.length)
    return null;
  if (me.role === "citizen" && g.service_correction)
    return (
      <section className="panel stack">
        <h3>
          {t("Confirm service")} · {t(g.service_correction.title)}
        </h3>
        <p>
          {t(
            "The service was unclear when you submitted this report. Confirm only if the service is correct and the report is safe to share with staff, including its location and attachments.",
          )}
        </p>
        <p>
          {t(
            "Routine reports may use masked text for external similarity search after confirmation.",
          )}
        </p>
        <Button disabled={busy} onClick={() => act("confirm_service")}>
          {t("Confirm and retry assignment")}
        </Button>
        {msg && <Toast message={msg} error={msg.startsWith("Error")} />}
      </section>
    );
  const actions = review
    ? ["approve", "modify", "reject", "clarify"]
    : assigning
      ? [
          "assign",
          "clarify",
          ...(["MANUAL_REQUIRED", "FAILED"].includes(g.processing_status)
            ? ["retry"]
            : []),
        ]
      : staff && g.incident && ["ASSIGNED", "IN_PROGRESS"].includes(st)
        ? ["unlink"]
        : staff &&
            st === "AWAITING_CLARIFICATION" &&
            !g.officer &&
            (!g.restricted || me.role === "reviewer")
          ? ["proceed"]
          : me.role === "officer"
            ? st === "ASSIGNED"
              ? ["start"]
              : st === "IN_PROGRESS"
                ? ["resolve"]
                : []
            : me.role === "citizen"
              ? st === "AWAITING_CLARIFICATION"
                ? ["reply"]
                : st === "RESOLVED"
                  ? ["close", "feedback", "reopen"]
                  : st === "CLOSED"
                    ? ["feedback", "reopen"]
                    : []
              : [];
  if (!actions.length) return null;
  if (actions.includes("resolve") && evidence?.decision === null)
    return (
      <p className="hint" role="status">
        {t("Awaiting evidence review")}
      </p>
    );
  return (
    <section className="panel stack">
      <h3>{review ? t(review.reason) : t("Actions")}</h3>
      {review && (
        <>
          {review.proposal ? (
            <div className="hint">
              <strong>{t("Proposed assignment")}</strong>
              <p>
                {catalog.title(review.proposal.category)} ·{" "}
                {plain(review.proposal.priority)}
              </p>
              <p>
                {t("Officer")} · <CopyID id={review.proposal.officer} />
              </p>
            </div>
          ) : (
            <p>{t("Needs a route")}</p>
          )}
          {chooseDuplicate && (
            <p className="hint warn">
              {t("Check the incident list before choosing Modify.")}
            </p>
          )}
        </>
      )}
      {assigning && (
        <>
          <strong>{t("Assignment")}</strong>
          {registry.isLoading && <Skeleton />}
          <select
            aria-label={t("Category")}
            value={category}
            onChange={(e) => {
              select(e.target.value);
              const selected = registry.data?.policies.find(
                (p) => p.category === e.target.value,
              );
              if (selected?.default_priority) set(selected.default_priority);
              choose("");
              link("");
            }}
          >
            <option value="">{t("Choose category")}</option>
            {registry.data?.policies
              .filter(
                (p) =>
                  p.active &&
                  (p.restricted === g.restricted ||
                    (p.title &&
                      (g.restricted ||
                        (me.role === "reviewer" && me.restricted)))),
              )
              .map((p) => (
                <option key={p.category} value={p.category}>
                  {p.title ? t(p.title) : plain(p.category)} · {p.category} ·{" "}
                  {department(p.department)}
                </option>
              ))}
          </select>
          <select
            aria-label={t("Officer")}
            value={validOfficer ? officer : ""}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">{t("Choose officer")}</option>
            {eligible.map((o) => (
              <option key={o.uid} value={o.uid}>
                {short(o.uid)} ·{" "}
                {t(
                  ["Duty officer", "Supervisor", "Senior officer"][o.tier ?? 0],
                )}{" "}
                · {o.workload}/{o.capacity}
              </option>
            ))}
          </select>
          {matches.error && <ErrorState retry={matches.refetch} />}
          {registry.data && category && !eligible.length ? (
            <p className="hint warn">
              {t(
                "No eligible officer. Check department, clearance and capacity.",
              )}{" "}
            </p>
          ) : (
            review && (
              <p className="hint">
                {!review.proposal
                  ? t(
                      "Choose a category, officer and priority, then use Modify to assign.",
                    )
                  : registry.data && !validOfficer
                    ? t(
                        "The proposed officer is no longer eligible. Select an officer above and use Modify.",
                      )
                    : changed
                      ? t("Use Modify to submit your edited assignment.")
                      : t(
                          "Approve keeps the proposed assignment. Modify applies your changes.",
                        )}
              </p>
            )
          )}
          <select
            aria-label={t("Priority")}
            value={priority}
            onChange={(e) => set(e.target.value)}
          >
            {["LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL"].map((p) => (
              <option key={p} value={p}>
                {plain(p)}
              </option>
            ))}
          </select>
          {!!matches.data?.length && (
            <select
              aria-label={t("Incident")}
              value={incident}
              onChange={(e) => link(e.target.value)}
            >
              <option value="">{t("Separate incident")}</option>
              {matches.data.map((c) => (
                <option value={c.id} key={c.id}>
                  {short(c.id)} · {c.asset} · {Math.round(c.distance)} {t("m")}
                </option>
              ))}
            </select>
          )}
        </>
      )}
      {actions.includes("feedback") && (
        <>
          <label>
            {t("Rating")}
            <select
              aria-label={t("Rating")}
              value={score}
              onChange={(e) => rate(+e.target.value)}
            >
              <option value={0} disabled>
                {t("Select a rating")}
              </option>
              {[1, 2, 3, 4, 5].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          </label>
          <p className="hint">
            {t(
              "Use Feedback to save your rating separately from closing the case.",
            )}{" "}
            {!g.restricted &&
              t(
                "Closed cases rated 4 or 5 may help future reviewers. Only service labels and selected issue terms may be sent for embedding.",
              )}
          </p>
        </>
      )}
      {actions.includes("resolve") && !approved && (
        <label>
          {t("Resolution photo")} {needsPhoto && "*"}
          <small>
            {t(
              "A reviewer checks submitted photos before you can resolve this case.",
            )}
          </small>
          <input
            type="file"
            accept="image/png,image/jpeg"
            onChange={(e) => attach(e.target.files?.[0])}
          />
        </label>
      )}
      <textarea
        aria-label={t(
          review ? "Decision reason (required)" : "Note or resolution details",
        )}
        readOnly={!!approved && actions.includes("resolve")}
        disabled={busy}
        maxLength={review ? 500 : 1000}
        placeholder={
          review
            ? t("Decision reason (required)")
            : t("Note or resolution details")
        }
        value={approved && actions.includes("resolve") ? approved.note : note}
        onChange={(e) => write(e.target.value)}
      />
      <div className="actions">
        {actions.map((a, i) => (
          <Button
            key={a}
            disabled={
              busy ||
              (a === "resolve" &&
                !approved &&
                (!note.trim() || (needsPhoto && !proof))) ||
              (a === "feedback" && !score) ||
              (["approve", "modify", "assign"].includes(a) &&
                (!validOfficer || !policy?.active)) ||
              (a === "approve" &&
                (!review?.proposal || chooseDuplicate || !!changed))
            }
            variant={i ? "outline" : "default"}
            onClick={() => act(a)}
          >
            {t(
              a === "resolve" && proof && !approved
                ? "Send photo for review"
                : a === "proceed"
                  ? "Proceed without reply"
                  : a,
            )}
          </Button>
        ))}
      </div>
      {msg && <Toast message={msg} error={msg.startsWith("Error")} />}
    </section>
  );
}
export function CaseView({ me }: { me: Actor }) {
  const { id } = useParams(),
    { t } = useTranslation(),
    location = useLocation();
  const request = useData<Detail>("grievances/" + id);
  const g = request.data;
  const catalog = useCatalog();
  const staff = me.role === "admin" || me.role === "reviewer";
  const registry = useData<Registry>("departments?gid=" + id, staff);
  const reviews = useData<Review[]>(
    "reviews?gid=" + id,
    me.role === "reviewer" && g?.status === "UNDER_REVIEW",
  );
  const review =
    g?.status === "UNDER_REVIEW"
      ? reviews.data?.find((r) => r.gid === id && r.case_version === g.version)
      : undefined;
  const back = (
    <Back fallback={location.state?.inbox ? "/notifications" : "/"} />
  );
  const receipt = me.role === "citizen" && location.state?.submitted && (
    <Toast message={t("Report registered")} />
  );
  if (request.error || !g)
    return (
      <>
        {back}
        {receipt}
        {receipt && <CopyID id={location.state.submitted} full />}
        {request.error ? <ErrorState retry={request.refetch} /> : <Skeleton />}
      </>
    );
  const citizen = me.role === "citizen",
    done = finished(g.status);
  const code =
    g.category ||
    g.extracted?.category ||
    review?.proposal?.category ||
    review?.evidence.category;
  const dept =
    registry.data?.policies.find((p) => p.category === code)?.department ||
    review?.evidence.department ||
    me.roster?.department;
  const risk = g.estimate?.risk;
  return (
    <>
      {back}
      {receipt}
      <PageHeader
        title={catalog.title(code)}
        subtitle={
          <>
            <CopyID id={g.tracking_id} full />
            {!citizen && code && <small> · {code}</small>}
          </>
        }
      >
        <div className="actions">
          <StatusBadge status={g.status} />
          <PriorityBadge priority={g.priority} />
          {!done && <DueIndicator due={g.due} />}
        </div>
      </PageHeader>
      {catalog.query.error && <ErrorState retry={catalog.query.refetch} />}
      <div className="case-grid">
        <div className="stack">
          <ReportBody g={g} />
          {!citizen && <FieldReview key={g.id + g.version} g={g} me={me} />}
          <PolicyDetails key={g.version} g={g} citizen={citizen} />
          <DeadlineHistory g={g} />
          <Silence g={g} />
          <Tasks g={g} />
          <Timeline history={g.history} />
          {!citizen && <Technical g={g} review={review} />}
        </div>
        <aside className="stack">
          <section className="panel stack">
            <h3>{t(done ? "Resolution" : "Case status")}</h3>
            {g.restricted && (
              <strong className="hint warn">{t("Restricted handling")}</strong>
            )}
            <dl className="facts">
              {dept && (
                <>
                  <dt>{t("Department")}</dt>
                  <dd>{department(dept)}</dd>
                </>
              )}
              {!citizen && g.officer && (
                <>
                  <dt>{t("Officer")}</dt>
                  <dd>
                    <CopyID id={g.officer} />
                  </dd>
                </>
              )}
              <dt>{t("Submitted")}</dt>
              <dd>{date(g.created)}</dd>
              {g.due && (
                <>
                  <dt>{t("Deadline")}</dt>
                  <dd>{date(g.due)}</dd>
                </>
              )}
              {done && g.resolved && (
                <>
                  <dt>{t("Resolved")}</dt>
                  <dd>{date(g.resolved)}</dd>
                </>
              )}
              {!citizen && (
                <>
                  <dt>{t("Escalation level")}</dt>
                  <dd>{g.level}</dd>
                </>
              )}
            </dl>
            {staff && registry.error && <ErrorState retry={registry.refetch} />}
            {!citizen && !done && risk && (
              <div className={"hint " + (risk === "high" ? "warn" : "")}>
                <strong>
                  {t(
                    risk === "high"
                      ? "Likely to miss the deadline"
                      : risk === "lower"
                        ? "Lower risk of delay"
                        : "Not enough history to estimate delay",
                  )}
                </strong>
                {g.estimate?.synthetic && (
                  <p>{t("Estimate based on synthetic data")}</p>
                )}
              </div>
            )}
            {citizen && !done && (
              <p className="hint">
                {t(
                  g.status === "AWAITING_CLARIFICATION"
                    ? "Reply to the question in your timeline."
                    : g.status === "UNDER_REVIEW"
                      ? "A reviewer is checking your report."
                      : "We will notify you when the status changes.",
                )}
              </p>
            )}
          </section>
          {me.role === "reviewer" &&
            g.status === "UNDER_REVIEW" &&
            !review &&
            (reviews.error ? (
              <ErrorState retry={reviews.refetch} />
            ) : reviews.isLoading ? (
              <Skeleton />
            ) : (
              <p role="status" className="hint">
                {t(
                  "Decision pending. Assignment is complete when the status changes to Assigned.",
                )}
              </p>
            ))}
          <Actions
            key={id + ":" + (review?.id || g.version)}
            g={g}
            me={me}
            review={review}
          />
        </aside>
      </div>
    </>
  );
}
function Preferences() {
  const { t } = useTranslation();
  const [issue, show] = useState("");
  const { data, error, refetch } = useData<{
    email: boolean;
    available: boolean;
  }>("preferences");
  if (error) return <ErrorState retry={refetch} />;
  if (!data) return <Skeleton />;
  return data.available ? (
    <label>
      <input
        type="checkbox"
        checked={data.email}
        onChange={async () => {
          try {
            await api(
              "preferences?email=" + !data.email + "&language=" + tongue(),
              {},
            );
            show("");
          } catch (e) {
            show(String(e));
            return;
          }
          cache.invalidateQueries();
        }}
      />{" "}
      {t("Send email reminders")}
      {issue && <span role="alert">{issue}</span>}
    </label>
  ) : null;
}
