import { OfficerLevels } from "../components/OfficerLevels";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, cache, useData } from "../services/api";
import { date, department, useCatalog } from "../services/format";
import { Button } from "../components/ui/button";
import { ErrorState, Skeleton } from "../components/Shared";
import type { Policy } from "../components/PolicyDetails";

type Version = {
  active: boolean;
  generation: number;
  created: string;
  revision: string;
};
export default function Policies() {
  const { t } = useTranslation();
  const versions = useData<Version[]>("admin/policy-updates");
  const [busy, wait] = useState(false),
    [message, show] = useState("");
  const [code, change] = useState("C001"),
    [area, setArea] = useState("Nanded");
  const catalog = useCatalog();
  const active = versions.data?.find((r) => r.active)?.generation;
  const areas = useData<{ code: string; talukas: string[] }[]>("catalog");
  const policy = useData<Policy>(
    "policies/" + code + "?taluka=" + encodeURIComponent(area),
    !!active,
  );
  async function activate() {
    if (
      !active ||
      !window.confirm(t("Recheck every open report under the next version?"))
    )
      return;
    wait(true);
    show("");
    try {
      await api("admin/policy-updates", { version: "V" + (active + 1) });
      await cache.invalidateQueries();
      show(t("Saved"));
    } catch (e) {
      show(String(e));
    } finally {
      wait(false);
    }
  }
  if (versions.error) return <ErrorState retry={versions.refetch} />;
  if (!versions.data) return <Skeleton />;
  const p = policy.data;
  return (
    <div className="stack">
      <h1>{t("Live policies")}</h1>
      <section className="panel stack">
        {versions.data.map((r) => (
          <p key={r.revision}>
            <strong>
              V{r.generation} · {r.active ? t("Active") : t("Previous")}
            </strong>{" "}
            · {date(r.created)} · {r.revision.slice(0, 12)}
          </p>
        ))}
        {!active ? (
          <p>{t("Import V1 before activating updates.")}</p>
        ) : (
          active < 4 && (
            <Button onClick={activate} disabled={busy}>
              {t("Activate")} V{active + 1}
            </Button>
          )
        )}
        {message && <p role="status">{message}</p>}
      </section>
      {active && (
        <section className="panel stack">
          <h3>{t("Check the current rules")}</h3>
          <label>
            {t("Service")}
            <select value={code} onChange={(e) => change(e.target.value)}>
              {catalog.query.data?.map((c) => (
                <option key={c.code} value={c.code}>
                  {c.code} · {catalog.title(c.code)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("Taluka")}
            <select value={area} onChange={(e) => setArea(e.target.value)}>
              {areas.data
                ?.find((c) => c.code === code)
                ?.talukas.map((a) => (
                  <option key={a}>{a}</option>
                ))}
            </select>
          </label>
          {policy.error ? (
            <ErrorState retry={policy.refetch} />
          ) : !p ? (
            <Skeleton />
          ) : (
            <>
              <strong>
                {p.department_id} · {department(p.department)} · {p.sla_days}{" "}
                {t("days")}
              </strong>
              <p>
                {p.require_review
                  ? t("Human review required")
                  : t("Standard routing checks apply")}{" "}
                · {t(p.evidence_mode)} · {t("Escalation hours")}{" "}
                {p.escalation_hours.join(" / ")}
              </p>
              {p.required_fields.map((q) => (
                <p key={q.field_id}>
                  {t(q.prompt)} · {q.constraint || q.type}
                </p>
              ))}
            </>
          )}
        </section>
      )}
      <OfficerLevels />
    </div>
  );
}
