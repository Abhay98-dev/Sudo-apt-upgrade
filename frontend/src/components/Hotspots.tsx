import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { api, cache, type Registry } from "../services/api";
import { date } from "../services/format";
import { EmptyState, ErrorState, Skeleton } from "./Shared";
import { Button } from "./ui/button";

type Policy = Registry["policies"][number];
type Citation = {
  tracking_id: string;
  created: string;
  latitude: number;
  longitude: number;
  taluka: string | null;
};

function Citations({ rows }: { rows: Citation[] }) {
  return (
    <ul>
      {rows.map((r) => (
        <li key={r.tracking_id}>
          <small>
            {r.tracking_id} · {date(r.created)} · {r.taluka} (
            {r.latitude.toFixed(3)}, {r.longitude.toFixed(3)})
          </small>
        </li>
      ))}
    </ul>
  );
}

export function OfficerHotspots() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <details className="panel" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>{t("Preventive inspections")}</summary>
      {open && (
        <>
          <p className="hint">
            {t(
              "Only your assigned reports are compared. Recommendations do not create work orders.",
            )}
          </p>
          <DuplicateAndHotspots category="" policies={[]} officer />
        </>
      )}
    </details>
  );
}

function Inspection({ id }: { id: string }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false),
    [reason, setReason] = useState(""),
    [error, fail] = useState("");
  async function review(decision: string) {
    setBusy(true);
    fail("");
    try {
      await api("analytics/hotspots/" + id + "/review", { decision, reason });
      await cache.invalidateQueries({
        predicate: (q) =>
          String(q.queryKey[0]).startsWith("analytics/hotspots"),
      });
    } catch (e) {
      fail(String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="stack">
      <label>
        {t("Decision reason (required)")}
        <textarea
          value={reason}
          maxLength={500}
          onChange={(e) => setReason(e.target.value)}
        />
      </label>
      <div className="actions">
        <Button
          disabled={busy || reason.trim().length < 3}
          onClick={() => review("recommended")}
        >
          {t("Recommend inspection")}
        </Button>
        <Button
          variant="outline"
          disabled={busy || reason.trim().length < 3}
          onClick={() => review("declined")}
        >
          {t("Decline inspection")}
        </Button>
      </div>
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
type HotspotResponse = {
  truncated: boolean;
  window_days: number;
  radius_m: number;
  min_gap_days: number;
  duplicate_groups: {
    incident_id: string;
    category: string | null;
    report_count: number;
    tracking_ids: string[];
    reports: Citation[];
    first_reported: string;
    last_reported: string;
    broad_location: {
      latitude: number;
      longitude: number;
      taluka: string | null;
    };
    reason: string;
  }[];
  recurring_hotspots: {
    distinct_incidents: number;
    total_reports: number;
    categories: string[];
    repaired_then_recurred: number;
    span_days: number;
    gaps_days: number[];
    broad_location: {
      latitude: number;
      longitude: number;
      taluka: string | null;
      radius_m: number;
    };
    root_cause_hypothesis: string;
    uncertainty_note: string;
    reason: string;
    cited_cases: {
      incident_id: string | null;
      tracking_ids: string[];
      reports: Citation[];
      category: string | null;
      first_reported: string;
      resolved_at: string | null;
      repaired: boolean;
    }[];
    inspection_proposal: {
      id: string;
      status: string;
      action: string;
      summary: string;
    };
  }[];
  summary: {
    duplicate_group_count: number;
    recurring_hotspot_count: number;
  };
};
export function DuplicateAndHotspots({
  officer = false,
  category,
  policies,
}: {
  officer?: boolean;
  category: string;
  policies: Policy[];
}) {
  const { t } = useTranslation();
  const path =
    "analytics/hotspots?window_days=365&category=" +
    encodeURIComponent(category);
  const hotspots = useQuery({
    queryKey: [path, officer],
    queryFn: () => api<HotspotResponse>(path),
    staleTime: 15000,
  });
  const label = (code: string | null) =>
    code
      ? t(policies.find((p) => p.category === code)?.title || code)
      : t("Unknown");

  return (
    <div className="stack">
      <section className="panel stack">
        <Button
          variant="outline"
          disabled={hotspots.isFetching}
          onClick={() => hotspots.refetch()}
        >
          {t("Refresh")}
        </Button>
        {hotspots.data?.truncated && (
          <p className="hint warn">{t("Showing the latest 5,000 reports.")}</p>
        )}
        <h3>{t("Recurring hotspots vs duplicate reports")}</h3>
        {hotspots.error ? (
          <ErrorState retry={hotspots.refetch} />
        ) : !hotspots.data ? (
          <Skeleton />
        ) : (
          <>
            <p className="hint">
              {t("Window")}: {hotspots.data.window_days} {t("days")} ·{" "}
              {t("Radius")}: {Math.round(hotspots.data.radius_m)} {t("m")} ·{" "}
              {t("Duplicates")}: {hotspots.data.summary.duplicate_group_count} ·{" "}
              {t("Recurring hotspots")}:{" "}
              {hotspots.data.summary.recurring_hotspot_count}
            </p>

            <h4>{t("Duplicate reports of one incident (not recurring)")}</h4>
            {!hotspots.data.duplicate_groups.length ? (
              <EmptyState>{t("No duplicate groups in this window")}</EmptyState>
            ) : (
              hotspots.data.duplicate_groups.map((g) => (
                <div className="hint stack" key={g.incident_id}>
                  <strong>
                    {label(g.category)} · {g.report_count} {t("reports")}
                  </strong>
                  <p>{g.reason}</p>
                  <Citations rows={g.reports} />
                </div>
              ))
            )}

            <h4>
              {t("Recurring incidents over time (root-cause candidates)")}
            </h4>
            {!hotspots.data.recurring_hotspots.length ? (
              <EmptyState>{t("No recurring hotspots detected")}</EmptyState>
            ) : (
              hotspots.data.recurring_hotspots.map((h) => (
                <div className="panel stack" key={h.inspection_proposal.id}>
                  <strong>
                    {h.categories.map(label).join(" + ")} ·{" "}
                    {h.distinct_incidents} {t("incidents")} · {h.span_days}{" "}
                    {t("days")}
                  </strong>
                  <p>{h.reason}</p>
                  <p>
                    <strong>{t("Possible root cause")}:</strong>{" "}
                    {h.root_cause_hypothesis}
                  </p>
                  <p className="hint warn">{h.uncertainty_note}</p>
                  <p>
                    <strong>{t("Proposed action")}:</strong>{" "}
                    {h.inspection_proposal.summary}
                  </p>
                  <strong>{t("Cited cases")}</strong>
                  {h.cited_cases.map((c) => (
                    <div key={c.tracking_ids[0]}>
                      <strong>{label(c.category)}</strong>
                      <Citations rows={c.reports} />
                      {c.repaired && c.resolved_at && (
                        <small>
                          {t("Resolved")} · {date(c.resolved_at)}
                        </small>
                      )}
                    </div>
                  ))}
                  {h.inspection_proposal.status ===
                  "proposed_for_officer_review" ? (
                    officer && <Inspection id={h.inspection_proposal.id} />
                  ) : (
                    <p className="hint">
                      {t(
                        h.inspection_proposal.status === "recommended"
                          ? "Inspection recommended"
                          : "Inspection declined",
                      )}
                    </p>
                  )}
                </div>
              ))
            )}
          </>
        )}
      </section>
    </div>
  );
}
