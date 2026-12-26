import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useLocation, useParams, Link } from "react-router-dom";
import { ArrowRight, Plus } from "lucide-react";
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
  const { data, error } = useData<Case[]>(
    "grievances/me?status=" + status + "&offset=" + offset,
  );
  return (
    <>
      <div className="row">
        <h2>{t(citizen ? "My reports" : "Work queue")}</h2>
        {citizen && (
          <Button asChild>
            <Link to="/new">
              <Plus size={17} />
              {t("New report")}
            </Link>
          </Button>
        )}
      </div>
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
            <Link className="panel row" key={g.id} to={"/case/" + g.id}>
              <div>
                <strong>{g.tracking_id}</strong>
                <p>
                  {g.category} · {date(g.created)}
                </p>
              </div>
              <span className="badge">{t(label(g.status))}</span>
              <ArrowRight size={18} />
            </Link>
          ))
        ) : (
          <div className="panel">{t("No reports yet")}</div>
        ))}
      <Pager count={data?.length || 0} offset={offset} set={page} />
    </>
  );
}
export function InboxPage() {
  const navigate = useNavigate(),
    { t } = useTranslation(),
    [offset, page] = useState(0);
  const { data, error } = useData<Notice[]>("notifications?offset=" + offset);
  return (
    <>
      <h2>{t("Notifications")}</h2>
      <Preferences />
      {error?.message ||
        (!data
          ? t("Loading…")
          : !data.length
            ? t("No updates yet")
            : data.map((n) => (
                <button
                  className="panel row w-full"
                  key={n.event}
                  onClick={async () => {
                    await api("notifications/" + n.event + "/read", {});
                    cache.invalidateQueries();
                    navigate("/case/" + n.gid);
                  }}
                >
                  <strong>
                    {!n.seen && "● "}
                    {t(label(n.message))}
                  </strong>
                  {date(n.created)}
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
  const registry = useData<Registry>("departments", staff);
  const [category, select] = useState(review?.proposal?.category || ""),
    [priority, set] = useState(review?.proposal?.priority || "MEDIUM"),
    [officer, choose] = useState(review?.proposal?.officer || ""),
    [incident, link] = useState("");
  const [note, write] = useState(""),
    [score, rate] = useState(5),
    [msg, show] = useState(""),
    [busy, wait] = useState(false),
    [proof, attach] = useState<File>();
  const policy = registry.data?.policies.find((p) => p.category === category);
  const assigning =
    staff && (["SUBMITTED", "TRIAGE", "REOPENED"].includes(st) || !!review);
  const matches = useData<Match[]>(
    "grievances/" +
      g.id +
      "/candidates?category=" +
      encodeURIComponent(category),
    assigning && !!policy?.radius,
  );
  const route = {
    category,
    priority,
    officer,
    incident: incident || null,
    policy_version: policy?.version,
  };
  async function act(action: string) {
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
          route: action === "assign" ? route : null,
          score: action === "feedback" ? score : null,
          evidence: action === "resolve" && proof ? await upload(proof) : null,
        });
      write("");
      show("Saved");
      cache.invalidateQueries();
    } catch (e) {
      show(String(e));
    } finally {
      wait(false);
    }
  }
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
              {h.outcome} · {h.similarity.toFixed(2)} · {h.id}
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
          <select
            aria-label="Category"
            value={category}
            onChange={(e) => {
              select(e.target.value);
              choose("");
              link("");
            }}
          >
            <option value="">Choose category</option>
            {registry.data?.policies
              .filter((p) => p.active && p.restricted === g.restricted)
              .map((p) => (
                <option key={p.category} value={p.category}>
                  {p.category} · {p.department} · v{p.version}
                </option>
              ))}
          </select>
          <select
            aria-label="Officer"
            value={officer}
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">Choose officer</option>
            {registry.data?.officers
              .filter(
                (o) =>
                  o.available &&
                  o.department === policy?.department &&
                  (!g.restricted || o.restricted),
              )
              .map((o) => (
                <option key={o.uid} value={o.uid}>
                  {o.uid} · {o.workload}/{o.capacity}
                </option>
              ))}
          </select>
          <select
            aria-label="Priority"
            value={priority}
            onChange={(e) => set(e.target.value)}
          >
            {["LOW", "MEDIUM", "HIGH", "URGENT"].map((p) => (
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
        <label>
          Rating
          <select value={score} onChange={(e) => rate(+e.target.value)}>
            {[1, 2, 3, 4, 5].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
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
            disabled={busy}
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
  const review = reviews.data?.find((r) => r.gid === id);
  const [message, show] = useState("");
  if (!g) return <p>{error?.message || t("Loading…")}</p>;
  const e = g.estimate;
  return (
    <>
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
              {a.event} · {date(a.created)}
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
