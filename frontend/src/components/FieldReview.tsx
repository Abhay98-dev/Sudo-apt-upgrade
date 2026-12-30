import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { api, cache, useData, type Actor, type Detail } from "../services/api";
import { date } from "../services/format";
import { Button } from "./ui/button";
import { ErrorState } from "./Shared";
import { PhotoVerificationCard, EvidenceFile } from "./CaseParts";

export function PhotoQueue() {
  const { t } = useTranslation();
  const [offset, page] = useState(0);
  const q = useData<{ id: string; tracking_id: string; created: string }[]>(
    "evidence-reviews?offset=" + offset,
  );
  if (q.error) return <ErrorState retry={q.refetch} />;
  if (!q.data || (!offset && !q.data.length)) return null;
  return (
    <section className="panel stack">
      <h3>{t("Repair photos awaiting review")}</h3>
      {q.data.map((r) => (
        <Link
          key={r.id}
          to={"/case/" + r.id}
          state={{ fromPortal: true }}
          onClick={() =>
            cache.invalidateQueries({ queryKey: ["grievances/" + r.id] })
          }
        >
          {r.tracking_id} · {date(r.created)}
        </Link>
      ))}
      <div className="actions">
        {!!offset && (
          <Button variant="outline" onClick={() => page(offset - 25)}>
            {t("Previous")}
          </Button>
        )}
        {q.data.length === 25 && (
          <Button onClick={() => page(offset + 25)}>{t("Next")}</Button>
        )}
      </div>
    </section>
  );
}

export function FieldReview({ g, me }: { g: Detail; me: Actor }) {
  const { t } = useTranslation();
  const [reason, setReason] = useState(""),
    [busy, setBusy] = useState(false),
    [error, fail] = useState("");
  async function decide(id: string, approve: boolean) {
    setBusy(true);
    fail("");
    try {
      await api("grievances/" + g.id + "/evidence/" + id, {
        approve,
        reason,
        version: g.version,
      });
      setReason("");
      await cache.invalidateQueries();
    } catch (e) {
      fail(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {g.evidence_checks?.map((e, i) => {
        const current = e.version === g.version && g.status === "IN_PROGRESS";
        const before = g.attachments.find((a) => a.id === e.before_id);
        const after = g.attachments.find((a) => a.id === e.attachment);
        return (
          <details key={e.attachment} open={i === 0} className="panel">
            <summary>
              <strong>
                {t("Photo evidence check")} · {date(e.created)}
              </strong>
            </summary>
            <div className="stack">
              <p>
                <strong>{t("Officer")}</strong> · {e.note}
              </p>
              <div className="actions">
                {before && (
                  <div className="stack">
                    <strong>{t("Before photo")}</strong>
                    <EvidenceFile file={before} />
                  </div>
                )}
                {after && (
                  <div className="stack">
                    <strong>{t("After photo")}</strong>
                    <EvidenceFile file={after} />
                  </div>
                )}
              </div>
              <PhotoVerificationCard report={e.report} />
              <strong>
                {t(
                  e.decision === "approved"
                    ? "Evidence approved"
                    : e.decision === "rejected"
                      ? "Replacement requested"
                      : current
                        ? "Awaiting evidence review"
                        : "Previous case version",
                )}
              </strong>
              {e.reason && <p>{e.reason}</p>}
              {current && !e.decision && me.role === "reviewer" && (
                <>
                  <label>
                    {t("Decision reason (required)")}
                    <textarea
                      maxLength={500}
                      disabled={busy}
                      value={reason}
                      onChange={(event) => setReason(event.target.value)}
                    />
                  </label>
                  <div className="actions">
                    <Button
                      disabled={busy || reason.trim().length < 3}
                      onClick={() => decide(e.attachment, true)}
                    >
                      {t("Approve evidence")}
                    </Button>
                    <Button
                      variant="outline"
                      disabled={busy || reason.trim().length < 3}
                      onClick={() => decide(e.attachment, false)}
                    >
                      {t("Request another photo")}
                    </Button>
                  </div>
                  {error && <p role="alert">{error}</p>}
                </>
              )}
            </div>
          </details>
        );
      })}
    </>
  );
}
