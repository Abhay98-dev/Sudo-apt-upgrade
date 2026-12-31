import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  CheckCheck,
  Clock3,
  ClipboardCheck,
  FileText,
  MapPin,
  MessageCircle,
  UserCheck,
} from "lucide-react";
import { api, type Detail, type Review } from "../services/api";
import {
  date,
  day,
  department,
  finished,
  plain,
  short,
} from "../services/format";
import { CopyID, Dialog, EmptyState, ErrorState, Skeleton } from "./Shared";

export function Timeline({ history }: { history: Detail["history"] }) {
  const { t } = useTranslation();
  return (
    <section className="panel stack">
      <h3>{t("Timeline")}</h3>
      {!history.length && <EmptyState>{t("No updates yet")}</EmptyState>}
      {history.map((h, i) => {
        const Icon = finished(h.status)
          ? CheckCheck
          : h.status === "ASSIGNED"
            ? UserCheck
            : h.status === "AWAITING_CLARIFICATION"
              ? MessageCircle
              : h.status === "UNDER_REVIEW"
                ? ClipboardCheck
                : h.status === "SUBMITTED"
                  ? FileText
                  : Clock3;
        return (
          <div key={i}>
            {(!i || day(h.created) !== day(history[i - 1].created)) && (
              <h4 className="day">{day(h.created)}</h4>
            )}
            <div
              className="timeline-entry"
              aria-current={!i ? "step" : undefined}
            >
              <span className={"tile " + (!i ? "success" : "neutral")}>
                <Icon size={17} />
              </span>
              <div>
                <strong>{plain(h.status)}</strong>
                {h.note && (
                  <p className="copy" dir="auto">
                    {h.note}
                  </p>
                )}
              </div>
              <time dateTime={h.created}>
                {new Date(h.created).toLocaleTimeString(
                  document.documentElement.lang,
                  { timeStyle: "short" },
                )}
              </time>
            </div>
          </div>
        );
      })}
    </section>
  );
}
export function EvidenceFile({
  file,
}: {
  file: Detail["attachments"][number];
}) {
  const { t } = useTranslation();
  const [preview, open] = useState(false),
    [failed, fail] = useState(false);
  const image = file.mime.startsWith("image/");
  const signed = useQuery({
    queryKey: ["uploads/" + file.id],
    queryFn: () => api<{ url: string }>("uploads/" + file.id),
    staleTime: 45000,
    gcTime: 0,
  });
  if (signed.error || failed)
    return (
      <ErrorState
        retry={() => {
          fail(false);
          signed.refetch();
        }}
      />
    );
  if (!signed.data) return <Skeleton />;
  const url = signed.data.url;
  return image ? (
    <>
      <button
        className="thumbnail"
        onClick={() => open(true)}
        aria-label={t("Preview photo")}
      >
        <img
          src={url}
          alt={t("Report photo")}
          referrerPolicy="no-referrer"
          onError={() => fail(true)}
        />
      </button>
      {preview && (
        <Dialog title={t("Report photo")} close={() => open(false)}>
          <img src={url} referrerPolicy="no-referrer" alt={t("Report photo")} />
        </Dialog>
      )}
    </>
  ) : (
    <audio
      aria-label={t("Recording")}
      controls
      src={url}
      preload="metadata"
      onError={() => fail(true)}
    />
  );
}
export function ReportBody({ g }: { g: Detail }) {
  const { t } = useTranslation();
  const loc = g.location;
  const lang = g.extracted?.language || g.language;
  const language = ["mr", "hi", "en"].includes(lang) ? lang : undefined;
  const coords = loc && [loc.latitude, loc.longitude].join("/");
  return (
    <section className="panel stack">
      <h3>{t("Report details")}</h3>
      <p className="copy" lang={language} dir="auto">
        {g.original_text.startsWith("[Protected identity ·")
          ? t(
              "Details hidden for privacy. Ask the citizen to clarify the service.",
            )
          : g.original_text}
      </p>
      {!!g.attachments.length && (
        <div className="actions">
          {g.attachments.map((f) => (
            <EvidenceFile key={f.id} file={f} />
          ))}
        </div>
      )}
      {loc && (
        <div className="place">
          <MapPin size={20} />
          <div>
            <strong>{loc.address || t("Confirmed pin")}</strong>
            {!g.restricted && (
              <a
                href={"https://www.openstreetmap.org/#map=17/" + coords}
                target="_blank"
                rel="noopener noreferrer"
              >
                {t("View on map")} ↗
              </a>
            )}
          </div>
        </div>
      )}
      {g.extracted && (
        <div className="actions">
          {g.extracted.taluka && (
            <span>
              {t("Taluka")} · {g.extracted.taluka}
            </span>
          )}
          {g.extracted.affected && (
            <span>
              {t("People affected")} · {g.extracted.affected}
            </span>
          )}
          {g.extracted.urgency && <strong>{t("Urgent")}</strong>}
          {g.extracted.conflict && (
            <p className="hint warn">
              {t("Check the service or jurisdiction.")}
            </p>
          )}
          {!!g.extracted.missing.length && (
            <p>
              {t("Missing")} ·{" "}
              {g.extracted.missing
                .map((k) => t(k === "category" ? "Category" : "Taluka"))
                .join(", ")}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
export function Technical({ g, review }: { g: Detail; review?: Review }) {
  const { t } = useTranslation();
  const e = g.estimate,
    x = g.extracted,
    evidence = review?.evidence,
    history = evidence?.history || [];
  const metrics = [
    ["Elapsed", e?.elapsed_hours],
    ["Time to deadline", e?.remaining_sla_hours],
    ["Remaining work", e?.remaining_work_high],
    ["Estimated overrun", e?.overrun_high],
  ] as const;
  return (
    <details className="panel technical">
      <summary>{t("Technical details")}</summary>
      <div className="stack">
        <p>
          {t("Processing")} · {plain(g.processing_status)}
        </p>
        {x?.method && (
          <p>
            {t("Category source")} · {plain(x.method)}{" "}
            {x.method === "local" && x.confidence != null && (
              <>
                {" "}
                · {t("Label overlap")} {Math.round(x.confidence * 100)}%
              </>
            )}
          </p>
        )}
        {x?.sentiment && (
          <p>
            {t("Estimated sentiment")} · {plain(x.sentiment)}
          </p>
        )}
        {g.incident && (
          <p>
            {t("Incident")} · <CopyID id={g.incident} />
          </p>
        )}
        {g.work && (
          <div>
            {g.work.rationale && <p>{g.work.rationale}</p>}
            {g.work.delivery && (
              <p>
                {t("Work order")} · {plain(g.work.delivery)}
              </p>
            )}
            {!!g.work.refs?.length && (
              <p>
                {t("Historical references")} ·{" "}
                {g.work.refs.map(short).join(", ")}
              </p>
            )}
          </div>
        )}
        {e && !finished(g.status) && (
          <div>
            <h4>{t("Last forecast")}</h4>
            <p>
              {t("Samples")} · {e.samples} · {t("Capacity used")}{" "}
              {Math.round(e.load * 100)}%
            </p>
            {e.low != null && e.high != null && (
              <p>
                {t("Estimated duration")} · {e.low}–{e.high} {t("h")}
              </p>
            )}
            {metrics.map(
              ([key, n]) =>
                n != null && (
                  <p key={key}>
                    {t(key)} · {n.toFixed(1)} {t("h")}
                  </p>
                ),
            )}
          </div>
        )}
        {evidence && (
          <>
            <p>{evidence.summary}</p>
            <p>{evidence.recommendation}</p>
            {evidence.policy && (
              <p>
                {t("Policy version")} · {evidence.policy}
              </p>
            )}
            {evidence.score && (
              <p>
                {t("Combined confidence")} ·{" "}
                {Math.round(evidence.score.total * 100)}% · {t("AI confidence")}{" "}
                {Math.round(evidence.score.ai * 100)}% ·{" "}
                {t("Past cases that agree")} {evidence.score.agree}/
                {evidence.score.of}
              </p>
            )}
            {!!history.length && (
              <section>
                <h4>{t("Historical references")}</h4>
                <div className="actions">
                  {history.map((h, i) => (
                    <a key={h.id} href={"#reference-" + i}>
                      {short(h.id)}
                    </a>
                  ))}
                </div>
                {history.map((h, i) => (
                  <p key={h.id} id={"reference-" + i} tabIndex={-1}>
                    <strong>{short(h.id)}</strong> · {h.outcome} · {h.hours}{" "}
                    {t("h")} · {h.department && department(h.department)} ·{" "}
                    {t("Similarity")} {h.similarity.toFixed(2)}
                  </p>
                ))}
              </section>
            )}
            {evidence.references?.map((r, i) => (
              <p key={i}>
                v{r.version} · {r.content}
              </p>
            ))}
            {evidence.candidates?.map((c) => (
              <p key={c.id}>
                {short(c.id)} · {Math.round(c.distance)} {t("m")} ·{" "}
                {t("Match score")} {c.score.toFixed(2)} · {t("Similarity")}{" "}
                {c.similarity?.toFixed(2) ?? "—"}
              </p>
            ))}
          </>
        )}
        {!!g.audit?.length && (
          <>
            <h4>{t("Audit history")}</h4>
            {g.audit.map((a, i) => (
              <p key={i}>
                <strong>{a.actor}</strong> ·{" "}
                {plain(a.event.replaceAll(".", " "))} ·{" "}
                <time dateTime={a.timestamp}>{date(a.timestamp)}</time>
                {a.actor === "AI_SYSTEM" && (
                  <>
                    <br />
                    {t("Model")} · {a.model || "—"} · {t("Confidence")} ·{" "}
                    {a.confidence == null
                      ? "—"
                      : (a.confidence * 100).toFixed(1) + "%"}
                    {a.details?.confidence_basis &&
                      " (" + t(a.details.confidence_basis) + ")"}
                    {a.details?.threshold != null &&
                      " · " +
                        (100 * a.details.threshold).toFixed(0) +
                        "% " +
                        t("Threshold")}
                    {a.details?.policy != null && (
                      <>
                        <br />
                        {t("Policy version")} · {a.details.category} v
                        {a.details.policy}
                      </>
                    )}
                    {!!a.details?.refs?.length && (
                      <>
                        <br />
                        {t("Historical references")} ·{" "}
                        {a.details.refs.join(", ")}
                      </>
                    )}
                  </>
                )}
                <br />
                {a.reasoning} {a.details?.outcome && plain(a.details.outcome)}{" "}
                {a.details?.trace && <CopyID id={a.details.trace} />}
              </p>
            ))}
          </>
        )}
      </div>
    </details>
  );
}

export type PhotoVerification = {
  matched: string[];
  suspicious: string[];
  uncertain: string[];
  needs_human_review: boolean;
  ai_confirms_repair: boolean;
  summary: string;
  gps_distance_m?: number | null;
  details?: { archive_scope?: string };
};

/** Ext 04: staff-only evidence breakdown. Missing EXIF / blur never proves wrongdoing. */
export function PhotoVerificationCard({
  report,
}: {
  report: PhotoVerification;
}) {
  const { t } = useTranslation();
  return (
    <section className="panel stack">
      <h3>{t("Photo evidence check")}</h3>
      <p>{report.summary}</p>
      {report.details?.archive_scope && (
        <small>{report.details.archive_scope}</small>
      )}
      {report.gps_distance_m != null && (
        <small>
          {t("Distance from incident pin")}: {Math.round(report.gps_distance_m)}{" "}
          {t("m")}
        </small>
      )}
      {!!report.matched.length && (
        <div className="stack">
          <h4>{t("Matched")}</h4>
          {report.matched.map((item, i) => (
            <p key={i}>✓ {item}</p>
          ))}
        </div>
      )}
      {!!report.suspicious.length && (
        <div className="hint warn stack">
          <h4>{t("Suspicious — human review required")}</h4>
          {report.suspicious.map((item, i) => (
            <p key={i}>! {item}</p>
          ))}
        </div>
      )}
      {!!report.uncertain.length && (
        <div className="hint stack">
          <h4>{t("Uncertain — request more evidence")}</h4>
          {report.uncertain.map((item, i) => (
            <p key={i}>? {item}</p>
          ))}
        </div>
      )}
      <small>
        {t(
          "Automated checks are supporting evidence only. Missing metadata or unclear images do not prove wrongdoing, and AI alone cannot confirm a repair.",
        )}
      </small>
    </section>
  );
}

export type LinkedTaskItem = {
  id: string;
  title: string;
  department: string;
  owner?: string | null;
  deadline?: string | null;
  status: "READY" | "BLOCKED" | "IN_PROGRESS" | "DONE" | "ESCALATED";
  depends_on: string[];
  escalation_reason?: string | null;
};

/** Ext 03: multi-department linked task DAG and loop-stop status card. */
export function LinkedTasksCard({ tasks }: { tasks: LinkedTaskItem[] }) {
  const { t } = useTranslation();
  if (!tasks.length) return null;
  return (
    <section className="panel stack">
      <h3>{t("Linked department tasks")}</h3>
      {tasks.map((task) => (
        <div className="hint stack" key={task.id}>
          <div className="row">
            <strong>{task.title}</strong>
            <span>{plain(task.status)}</span>
          </div>
          <small>
            {department(task.department)}
            {task.owner ? " · " + short(task.owner) : ""}
            {task.deadline ? " · " + date(task.deadline) : ""}
          </small>
          {!!task.depends_on.length && (
            <small>
              {t("Waits for")}: {task.depends_on.join(", ")}
            </small>
          )}
          {task.escalation_reason && (
            <p className="hint warn">{task.escalation_reason}</p>
          )}
        </div>
      ))}
    </section>
  );
}
