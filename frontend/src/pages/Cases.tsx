import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  useNavigate,
  useLocation,
  useParams,
  useSearchParams,
  Link,
} from "react-router-dom";
import { ArrowLeft, ArrowRight, Plus, RefreshCw, Inbox } from "lucide-react";
import { Button } from "../components/ui/button";
import {
  api,
  cache,
  date,
  label,
  upload,
  useData,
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
export function Queue({ me }: { me: Actor }) {
  const { t } = useTranslation(),
    [status, set] = useState(""),
    [offset, page] = useState(0);
  const citizen = me.role === "citizen";
  const { data, error, isFetching, refetch } = useData<Case[]>(
    "grievances/me?status=" + status + "&offset=" + offset,
  );
  return (
    <>
      <div className="row">
        <h2>{t(citizen ? "My reports" : "Work queue")}</h2>
        {!citizen && (
          <Button
            variant="outline"
            disabled={isFetching}
            onClick={() => refetch()}
          >
            <RefreshCw size={16} />
            Refresh
          </Button>
        )}
        {citizen && (
          <Button asChild>
            <Link to="/new">
              <Plus size={17} />
              {t("New report")}
            </Link>
          </Button>
        )}
      </div>
      {me.role === "officer" && (
        <div className="panel">
          {me.roster ? (
            <>
              <div className="row">
                <h3>{me.roster.department}</h3>
                <span
                  className={
                    "badge" +
                    (!me.roster.available ||
                    me.roster.workload >= me.roster.capacity
                      ? " warn"
                      : "")
                  }
                >
                  {!me.roster.available
                    ? "Unavailable"
                    : me.roster.workload >= me.roster.capacity
                      ? "At capacity"
                      : "Available"}
                </span>
              </div>
              <p className="muted">
                {me.roster.workload} of {me.roster.capacity} active assignments
                ·{" "}
                {me.restricted ? "Cleared for restricted work" : "Routine work"}
              </p>
              <progress
                value={me.roster.workload}
                max={me.roster.capacity}
                aria-label="Workload"
              />
            </>
          ) : (
            <p className="hint warn">
              No department assigned. Ask your administrator to add your officer
              ID to the roster.
            </p>
          )}
          <small>Your officer ID · {me.uid}</small>
        </div>
      )}
      <select
        className="filter"
        aria-label="Status"
        value={status}
        onChange={(e) => {
          set(e.target.value);
          page(0);
        }}
      >
        <option value="">{t("All statuses")}</option>
        {[
          "SUBMITTED",
          "TRIAGE",
          "UNDER_REVIEW",
          "AWAITING_CLARIFICATION",
          "ASSIGNED",
          "IN_PROGRESS",
          "RESOLVED",
          "CLOSED",
          "REOPENED",
        ].map((st) => (
          <option value={st} key={st}>
            {t(label(st))}
          </option>
        ))}
      </select>
      {error?.message ||
        (!data ? (
          t("Loading…")
        ) : data.length ? (
          data.map((g) => (
            <Link
              className="panel row"
              key={g.id}
              state={{ fromPortal: true }}
              to={"/case/" + g.id}
            >
              <div>
                <strong>{g.tracking_id}</strong>
                <p>
                  {g.category || t(label(g.processing_status))} ·{" "}
                  {date(g.created)}
                </p>
              </div>
              <span className="badge">{t(label(g.status))}</span>
              <ArrowRight size={18} />
            </Link>
          ))
        ) : (
          <div className="panel empty-state">
            <Inbox size={32} />
            <h3>
              {status
                ? "No matches for this status"
                : me.role === "officer"
                  ? "No assignments yet"
                  : t("No reports yet")}
            </h3>
            {me.role === "officer" && !status && (
              <>
                <p>
                  Only cases assigned to your officer account appear here.
                  Reports awaiting review stay in the reviewer queue.
                </p>
              </>
            )}
            {status && (
              <Button
                variant="outline"
                onClick={() => {
                  set("");
                  page(0);
                }}
              >
                Clear filter
              </Button>
            )}
          </div>
        ))}
      <Pager count={data?.length || 0} offset={offset} set={page} />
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
  const { data, error } = useData<Notice[]>("notifications?offset=" + offset);
  return (
    <>
      <Back />
      <h2>{t("Notifications")}</h2>
      {readError && <p role="alert">{readError}</p>}
      <Preferences />
      {error?.message ||
        (!data
          ? t("Loading…")
          : !data.length
            ? t("No updates yet")
            : data.map((n) => (
                <button
                  className={"panel notice w-full" + (n.seen ? "" : " unread")}
                  key={n.event}
                  onClick={async () => {
                    try {
                      await api("notifications/" + n.event + "/read", {});
                      cache.invalidateQueries();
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
                    {t(label(n.message))}
                  </strong>
                  {n.simulated && (
                    <small>
                      {n.simulated.email_body ? (
                        <>
                          Simulated email · {n.simulated.email_subject} ·{" "}
                          {n.simulated.email_body}
                          <br />
                          Simulated WhatsApp · {n.simulated.whatsapp_body}
                        </>
                      ) : (
                        <>
                          Simulated email + WhatsApp ·{" "}
                          {t(label(n.simulated.template))}
                        </>
                      )}
                    </small>
                  )}
                  <time>{date(n.created)}</time>
                  <ArrowRight size={17} aria-hidden />
                </button>
              )))}
      <Pager offset={offset} set={page} count={data?.length || 0} />
    </>
  );
}
export function Reviews() {
  const [offset, page] = useState(0),
    { t } = useTranslation();
  const { data, error } = useData<Review[]>("reviews?offset=" + offset);
  return (
    <>
      <h2>{t("Reviews")}</h2>
      {error?.message ||
        (!data
          ? t("Loading…")
          : !data.length
            ? t("No updates yet")
            : data.map((r) => (
                <Link
                  key={r.id}
                  className="panel row"
                  state={{ fromPortal: true }}
                  to={"/case/" + r.gid + "?review=" + r.id}
                >
                  <strong>{r.tracking_id}</strong>
                  {r.reason}
                  <ArrowRight />
                </Link>
              )))}
      <Pager count={data?.length || 0} offset={offset} set={page} />
    </>
  );
}
function Actions({ g, me, review }: { g: Detail; me: Actor; review?: Review }) {
  const { t } = useTranslation();
  const staff = me.role === "admin" || me.role === "reviewer",
    st = g.status;
  const assigning =
    staff && (["SUBMITTED", "TRIAGE", "REOPENED"].includes(st) || !!review);
  const registry = useData<Registry>("departments", assigning);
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
      show("Enter a decision reason of at least 3 characters.");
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
          note,
          version: g.version,
          service_code:
            action === "confirm_service"
              ? g.service_correction?.code
              : undefined,
          route: action === "assign" ? route : null,
          score: action === "feedback" ? score : null,
          evidence: action === "resolve" && proof ? await upload(proof) : null,
        });
      write("");
      show(review ? "Decision queued. Checking assignment…" : "Saved");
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
  if (me.role === "citizen" && g.service_correction)
    return (
      <section className="panel stack">
        <h3>
          {t("Confirm service")} · {g.service_correction.title}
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
        {msg && <p role="status">{msg}</p>}
      </section>
    );
  const actions = review
    ? ["approve", "modify", "reject", "clarify"]
    : assigning
      ? ["assign", "clarify", "retry"]
      : staff && g.incident && ["ASSIGNED", "IN_PROGRESS"].includes(st)
        ? ["unlink"]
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
  return (
    <section className="panel stack">
      <h3>{review ? review.reason : t("Actions")}</h3>
      {review && (
        <>
          <p>{review.evidence.summary}</p>
          <p>
            {review.evidence.department} {review.evidence.decision}{" "}
            {review.evidence.confidence != null
              ? "Category match " +
                Math.round(100 * review.evidence.confidence) +
                "%"
              : ""}
          </p>
          {review.evidence.policy && (
            <p>
              Policy v{review.evidence.policy} · SLA {policy?.hours} h
            </p>
          )}
          <p>{review.evidence.recommendation}</p>
          {chooseDuplicate && (
            <p>
              Check the incident list. Choose an active incident or keep this
              report separate, then select Modify and explain why.
            </p>
          )}
          <p>
            Proposed ·{" "}
            {review.proposal
              ? review.proposal.category +
                " / " +
                review.proposal.priority +
                " / " +
                review.proposal.officer
              : "Needs a route"}
          </p>
          {review.evidence.history?.map((h) => (
            <small key={h.id}>
              {h.outcome} · {h.hours} h · {h.department} · similarity{" "}
              {h.similarity.toFixed(2)} · {h.id}
            </small>
          ))}
          {review.evidence.references?.map((p, i) => (
            <small key={i}>
              v{p.version} · {p.content}
            </small>
          ))}
          {review.evidence.candidates?.map((c) => (
            <p key={c.id}>
              {c.id} · {Math.round(c.distance)} m · score {c.score} · cosine{" "}
              {c.similarity?.toFixed(2) ?? "unavailable"}
            </p>
          ))}
        </>
      )}
      {assigning && (
        <>
          <strong>Assignment</strong>
          <select
            aria-label="Category"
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
            <option value="">Choose category</option>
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
                  {p.category} {p.title} · {p.department} · v{p.version}
                </option>
              ))}
          </select>
          <select
            aria-label="Officer"
            value={validOfficer ? officer : ""}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">Choose officer</option>
            {eligible.map((o) => (
              <option key={o.uid} value={o.uid}>
                {o.uid} · {o.workload}/{o.capacity}
              </option>
            ))}
          </select>
          {registry.error && <p role="alert">{registry.error.message}</p>}
          {registry.data && category && !eligible.length ? (
            <p className="hint warn">
              No eligible officer for {policy?.department || "this service"}.
              Ask an admin to check the roster, clearance and capacity.
            </p>
          ) : (
            review && (
              <p className="hint">
                {!review.proposal
                  ? "Choose a category, officer and priority, then use Modify to assign."
                  : registry.data && !validOfficer
                    ? "The proposed officer is no longer eligible. Select an officer above and use Modify."
                    : changed
                      ? "Use Modify to submit your edited assignment."
                      : "Approve keeps the proposed assignment. Modify applies your changes."}
              </p>
            )
          )}
          <select
            aria-label="Priority"
            value={priority}
            onChange={(e) => set(e.target.value)}
          >
            {["LOW", "MEDIUM", "HIGH", "URGENT", "CRITICAL"].map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
          {!!matches.data?.length && (
            <select
              aria-label="Incident"
              value={incident}
              onChange={(e) => link(e.target.value)}
            >
              <option value="">Separate incident</option>
              {matches.data.map((c) => (
                <option value={c.id} key={c.id}>
                  {c.id} · {c.asset} · {Math.round(c.distance)} m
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
      {actions.includes("resolve") && (
        <label>
          Resolution photo
          <input
            type="file"
            accept="image/png,image/jpeg"
            onChange={(e) => attach(e.target.files?.[0])}
          />
        </label>
      )}
      <textarea
        disabled={busy}
        maxLength={review ? 500 : 1000}
        placeholder={
          review
            ? "Decision reason (required)"
            : t("Note or resolution details")
        }
        value={note}
        onChange={(e) => write(e.target.value)}
      />
      <div className="actions">
        {actions.map((a, i) => (
          <Button
            key={a}
            disabled={
              busy ||
              (a === "feedback" && !score) ||
              (["approve", "modify", "assign"].includes(a) &&
                (!validOfficer || !policy?.active)) ||
              (a === "approve" &&
                (!review?.proposal || chooseDuplicate || !!changed))
            }
            variant={i ? "outline" : "default"}
            onClick={() => act(a)}
          >
            {t(a)}
          </Button>
        ))}
      </div>
      {msg && <p role="status">{msg}</p>}
    </section>
  );
}
export function CaseView({ me }: { me: Actor }) {
  const { id } = useParams(),
    { t } = useTranslation(),
    location = useLocation();
  const { data: g, error } = useData<Detail>("grievances/" + id);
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
  const [message, show] = useState("");
  if (error || !g)
    return (
      <>
        {back}
        <p>{error?.message || t("Loading…")}</p>
      </>
    );
  const e = g.estimate;
  return (
    <>
      {back}
      {location.state?.submitted && (
        <span className="badge">{t("Report registered")}</span>
      )}
      <h2>{g.tracking_id}</h2>
      <section className="panel stack">
        <div className="actions">
          <span className="badge">{t(label(g.status))}</span>
          <span>{t(label(g.processing_status))}</span>
          {g.restricted && t("Restricted handling")}
        </div>
        <h3>
          {g.category} {g.priority}
        </h3>
        <p className="copy">{g.original_text}</p>
        {g.extracted && (
          <div>
            <strong>Confirmed intake</strong>
            <p>
              {g.extracted.category || "Service unspecified"} ·{" "}
              {g.extracted.taluka} {g.extracted.severity} {g.extracted.urgency}{" "}
              {g.extracted.affected &&
                " · People affected " + g.extracted.affected}
            </p>
            {g.extracted.identity_hidden && <p>Identity hidden</p>}
            {g.extracted.conflict && <p>Check the service or jurisdiction.</p>}
            {!!g.extracted.missing.length && (
              <p>Missing {g.extracted.missing.join(", ")}</p>
            )}
          </div>
        )}
        {g.work && (
          <p>
            {g.work.rationale}{" "}
            {g.work.delivery && " · Work order " + g.work.delivery}{" "}
            {g.work.refs?.length
              ? " · Historical references " + g.work.refs.join(", ")
              : ""}
          </p>
        )}
        {g.extracted?.sentiment && (
          <p>Estimated sentiment · {g.extracted.sentiment}</p>
        )}
        {g.extracted?.method && (
          <p>
            Category source · {g.extracted.method}{" "}
            {g.extracted.method === "local" &&
              g.extracted.confidence != null &&
              " · Label overlap " +
                Math.round(g.extracted.confidence * 100) +
                "%"}
          </p>
        )}
        {e?.elapsed_hours != null && (
          <p>
            Last forecast · {e.elapsed_hours} h elapsed ·{" "}
            {e.remaining_sla_hours} h to deadline · Remaining work at upper
            quartile{" "}
            {e.remaining_work_high != null
              ? e.remaining_work_high + " h"
              : "unknown"}{" "}
            {e.overrun_high != null &&
              " · Estimated overrun " + e.overrun_high + " h"}
          </p>
        )}
        {g.location && (
          <p>
            {g.location.address} · {g.location.latitude}, {g.location.longitude}
          </p>
        )}
        {g.officer && <small>Officer · {g.officer}</small>}
        {g.incident && <small>Incident · {g.incident}</small>}
        {g.attachments.map((f) => (
          <Button
            key={f.id}
            variant="outline"
            onClick={async () => {
              try {
                const file = await api<{ url: string }>("uploads/" + f.id);
                window.open(file.url, "_blank", "noopener,noreferrer");
              } catch (e) {
                show(String(e));
              }
            }}
          >
            Open {f.mime}
          </Button>
        ))}
        {message}
        {g.due && (
          <strong>
            Official deadline · {date(g.due)} · Escalation {g.level}
          </strong>
        )}
        {e && (
          <p>
            Estimated risk · {e.risk} {e.low && e.low + "–" + e.high + " h"} ·{" "}
            {e.samples} cases {e.synthetic && "(synthetic)"} ·{" "}
            {Math.round(100 * e.load)}% capacity used
          </p>
        )}
      </section>
      {me.role === "reviewer" && g.status === "UNDER_REVIEW" && !review && (
        <p className="hint" role="status">
          {reviews.error?.message ||
            (reviews.isLoading
              ? "Loading review…"
              : "Decision pending. This page refreshes automatically. Assignment is complete when the status changes to Assigned.")}
        </p>
      )}
      <Actions
        key={id + ":" + (review?.id || g.version)}
        g={g}
        me={me}
        review={review}
      />
      <section className="panel stack">
        <h3>{t("Timeline")}</h3>
        {g.history.map((h, i) => (
          <div className="event" key={i}>
            <strong>{t(label(h.status))}</strong> · {date(h.created)}
            <p>{h.note}</p>
          </div>
        ))}
      </section>
      {g.audit && (
        <details className="panel">
          <summary>Audit history</summary>
          {g.audit.map((a, i) => (
            <p key={i}>
              {a.actor_type} · {a.event} · {date(a.created)}
              <br /> {a.details?.reason} {a.details?.outcome}{" "}
              {a.details?.trace && <small>Trace {a.details.trace}</small>}
            </p>
          ))}
        </details>
      )}
    </>
  );
}

function Preferences() {
  const { data } = useData<{ email: boolean; available: boolean }>(
    "preferences",
  );
  return data?.available ? (
    <label>
      <input
        type="checkbox"
        checked={data.email}
        onChange={async () => {
          await api("preferences?email=" + !data.email, {});
          cache.invalidateQueries();
        }}
      />{" "}
      Send email reminders
    </label>
  ) : null;
}
