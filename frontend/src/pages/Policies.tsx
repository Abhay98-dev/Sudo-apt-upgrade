import { OfficerLevels } from "../components/OfficerLevels";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { api, cache, Refused, unanswered, useData } from "../services/api";
import { date, department, useCatalog } from "../services/format";
import { Button } from "../components/ui/button";
import { ErrorState, Skeleton } from "../components/Shared";
import type { Policy } from "../components/PolicyDetails";

type Change<T> = { code: string; title: string; before: T; after: T };
type Version = {
  active: boolean;
  generation: number;
  created: string | null;
  revision: string | null;
  status: "active" | "superseded" | "available" | "locked" | "invalid";
  error: string | null;
  files_changed: boolean;
  categories: number;
  changes: {
    added: string[];
    departments: Change<string>[];
    sla: Change<number>[];
    fields: Change<string[]>[];
  } | null;
};
type Refusal = { fixture: string; rejected: boolean; reason: string | null };
type Step =
  "Validating" | "Activating" | "Activated" | "Failed" | "Not confirmed yet";
const STATUS = {
  active: "Active",
  superseded: "Superseded",
  available: "Ready to activate",
  locked: "Activate the previous version first",
  invalid: "Invalid files",
};
// A new policy moves reports, deadlines and questions. Support data stays cached.
const AFFECTED =
  /^(admin\/|policies\/|catalog|departments|grievances|officers|reviews|notifications|analytics|incidents)/;
const refresh = () =>
  cache.invalidateQueries({
    predicate: (q) => AFFECTED.test(String(q.queryKey[0])),
  });
const installed = (rows: Version[] | undefined, version: number) =>
  !!rows?.some(
    (r) =>
      r.generation === version &&
      (r.status === "active" || r.status === "superseded"),
  );

function Changes<T>({
  title,
  rows,
  text,
}: {
  title: string;
  rows: Change<T>[];
  text: (value: T) => string;
}) {
  const { t } = useTranslation();
  if (!rows.length) return null;
  return (
    <details>
      <summary>
        {t(title)} ({rows.length})
      </summary>
      <ul>
        {rows.map((r) => (
          <li key={r.code}>
            {r.code} · {t(r.title)}: {text(r.before)} → {text(r.after)}
          </li>
        ))}
      </ul>
    </details>
  );
}

function VersionCard({ row }: { row: Version }) {
  const { t } = useTranslation();
  const c = row.changes;
  return (
    <article className="stack" aria-label={"V" + row.generation}>
      <p>
        <strong>
          V{row.generation} · {t(STATUS[row.status])}
        </strong>{" "}
        · {row.categories} {t("services")}
        {row.created && (
          <>
            {" "}
            · {t("Activated")} {date(row.created)}
          </>
        )}
        {row.revision && <> · {row.revision.slice(0, 12)}</>}
      </p>
      <p>
        {row.error ? (
          <span role="alert">{row.error}</span>
        ) : (
          t("The version files passed every check.")
        )}
      </p>
      {row.files_changed && (
        <p role="alert">
          {t("The files on disk differ from the installed version.")}
        </p>
      )}
      {c && (
        <>
          {!!c.added.length && (
            <p>
              {t("New services")} ({c.added.length}): {c.added.join(", ")}
            </p>
          )}
          <Changes
            title="Department changes"
            rows={c.departments}
            text={(v) => v}
          />
          <Changes
            title="Deadline changes"
            rows={c.sla}
            text={(v) => v + " " + t("days")}
          />
          <Changes
            title="Required answer changes"
            rows={c.fields}
            text={(v) => v.map((k) => t(k)).join(", ") || t("None")}
          />
        </>
      )}
    </article>
  );
}

function RefusedFiles() {
  const { t } = useTranslation();
  const [open, show] = useState(false);
  const checks = useData<Refusal[]>("admin/policy-updates/rejected", open);
  return (
    <section className="panel stack">
      <h3>{t("Test invalid policy files")}</h3>
      <p>
        {t("This checks four broken sample files. The active policy is safe.")}
      </p>
      {!open ? (
        <Button onClick={() => show(true)}>{t("Run the check")}</Button>
      ) : checks.error ? (
        <ErrorState retry={checks.refetch} />
      ) : !checks.data ? (
        <Skeleton />
      ) : (
        <ul>
          {checks.data.map((r) => (
            <li key={r.fixture}>
              <strong>{r.fixture}</strong> ·{" "}
              {r.rejected ? t("Refused") : t("Accepted by mistake")}
              {r.reason && <> · {r.reason}</>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function Policies() {
  const { t } = useTranslation();
  const versions = useData<Version[]>("admin/policy-updates");
  const [step, go] = useState<{ name: Step; version: number; note?: string }>();
  const busy = step?.name === "Validating" || step?.name === "Activating";
  const unsure = step?.name === "Not confirmed yet";
  // The list keeps reloading, so a late or unseen success corrects the message.
  const landed = !!step && !busy && installed(versions.data, step.version);
  useEffect(() => {
    if (landed) void refresh();
  }, [landed]);
  const [code, change] = useState("C001"),
    [area, setArea] = useState("Nanded");
  const catalog = useCatalog();
  const active = versions.data?.find((r) => r.active)?.generation;
  const areas = useData<{ code: string; talukas: string[] }[]>("catalog");
  const policy = useData<Policy>(
    "policies/" + code + "?taluka=" + encodeURIComponent(area),
    !!active,
  );
  const next = versions.data?.find((r) => r.status === "available");
  async function activate(version: number) {
    if (!window.confirm(t("Recheck every open report under the next version?")))
      return;
    go({ name: "Validating", version });
    const check = await versions.refetch();
    const checked = check.data?.find((r) => r.generation === version);
    // This try sent nothing, but an earlier one may still be unconfirmed.
    if (check.isError || checked?.status !== "available") {
      go({
        name: checked?.active
          ? "Activated"
          : check.isError && unsure
            ? "Not confirmed yet"
            : "Failed",
        version,
        note: check.error?.message || checked?.error || undefined,
      });
      return;
    }
    go({ name: "Activating", version });
    let failure: unknown;
    try {
      await api("admin/policy-updates", { version: "V" + version });
    } catch (e) {
      failure = e;
    }
    // The answer can be lost after the commit, so the saved state decides.
    const saved = await versions.refetch();
    if (!failure || installed(saved.data, version))
      go({ name: "Activated", version });
    else if (
      failure instanceof Refused ||
      (!unanswered(failure) && !saved.isError)
    )
      go({
        name: "Failed",
        version,
        note: failure instanceof Error ? failure.message : String(failure),
      });
    else go({ name: "Not confirmed yet", version });
  }
  // Keep the activation message on screen while the connection is down.
  if (versions.error && !(versions.data && (busy || unsure)))
    return <ErrorState retry={versions.refetch} />;
  if (!versions.data) return <Skeleton />;
  const p = policy.data;
  return (
    <div className="stack">
      <h1>{t("Live policies")}</h1>
      <section className="panel stack">
        {versions.data.map((r) => (
          <VersionCard key={r.generation} row={r} />
        ))}
        {!active ? (
          <p>{t("Import V1 before activating updates.")}</p>
        ) : (
          next && (
            <Button onClick={() => activate(next.generation)} disabled={busy}>
              {t("Activate")} V{next.generation}
            </Button>
          )
        )}
        {step && (
          <p role="status">
            V{step.version} · {t(landed ? "Activated" : step.name)}
            {step.note && !landed && <> · {t(step.note)}</>}
          </p>
        )}
        {step?.name === "Failed" && !landed && (
          <p>{t("The previous policy is still active.")}</p>
        )}
        {unsure && !landed && (
          <p>
            {t(
              "The connection was lost, so the update may already be saved. This page keeps checking. Activating again is safe.",
            )}
          </p>
        )}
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
      <RefusedFiles />
      <OfficerLevels />
    </div>
  );
}
