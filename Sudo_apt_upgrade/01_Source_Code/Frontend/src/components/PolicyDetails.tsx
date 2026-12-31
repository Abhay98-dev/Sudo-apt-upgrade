import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api, cache, upload, type Detail } from "../services/api";
import { department } from "../services/format";
import { Button } from "./ui/button";

type Field = {
  field_id: string;
  prompt: string;
  type: "enum" | "boolean" | "integer" | "text";
  constraint: string;
};
export type Policy = {
  sla_days: number;
  department: string;
  department_id: string;
  generation: number;
  missing: Field[];
  required_fields: Field[];
  require_review: boolean;
  protected: boolean;
  needs_photo?: boolean;
  evidence_mode: string;
  escalation_hours: number[];
  answers?: Record<string, string | number | boolean>;
};

export function Questions({ fields }: { fields: Field[] }) {
  const { t } = useTranslation();
  return fields.map((q) => {
    const [min, max] = q.constraint.split("..");
    const options =
      q.type === "boolean" ? ["true", "false"] : q.constraint.split("|");
    return (
      <label className="stack" key={q.field_id}>
        {t(q.prompt)}
        {q.type === "enum" || q.type === "boolean" ? (
          <select
            aria-label={t(q.prompt)}
            name={q.field_id}
            required
            defaultValue=""
          >
            <option value="" disabled>
              {t("Select")}
            </option>
            {options.map((v) => (
              <option key={v} value={v}>
                {t(v === "true" ? "Yes" : v === "false" ? "No" : v)}
              </option>
            ))}
          </select>
        ) : q.type === "integer" ? (
          <input
            name={q.field_id}
            type="number"
            required
            min={min}
            max={max}
            step="1"
          />
        ) : (
          <input name={q.field_id} required maxLength={240} pattern=".*\S.*" />
        )}
      </label>
    );
  });
}
export function readAnswers(fields: Field[], data: FormData) {
  return Object.fromEntries(
    fields.map((q) => {
      const value = String(data.get(q.field_id) ?? "").trim();
      return [
        q.field_id,
        q.type === "boolean"
          ? value === "true"
          : q.type === "integer"
            ? Number(value)
            : value,
      ];
    }),
  );
}
export function PolicyDetails({ g, citizen }: { g: Detail; citizen: boolean }) {
  const { t } = useTranslation(),
    p = g.policy;
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  if (!p || p.generation === 1) return null;
  async function addPhoto(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const file = new FormData(e.currentTarget).get("before");
    if (busy || !(file instanceof File) || !file.size) return;
    setBusy(true);
    setError("");
    try {
      await api("grievances/" + g.id + "/before-photo", {
        version: g.version,
        attachment: await upload(file),
      });
      await cache.invalidateQueries();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!p || busy) return;
    const answers = readAnswers(p.missing, new FormData(e.currentTarget));
    setBusy(true);
    setError("");
    try {
      await api("grievances/" + g.id + "/policy-answers", {
        version: g.version,
        answers,
      });
      await cache.invalidateQueries();
    } catch (err) {
      setError(String(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel stack">
      <h3>
        {department(p.department)} · V{p.generation}
      </h3>
      {p.require_review && <p className="hint">{t("Human review required")}</p>}
      {p.evidence_mode !== "original" && (
        <p>
          {t(
            p.evidence_mode === "before_after"
              ? "Before and after photos required"
              : "Officer note required",
          )}
        </p>
      )}
      {citizen && p.needs_photo && (
        <form className="stack" onSubmit={addPhoto}>
          <label className="stack">
            {t("Before photo")}
            <input
              required
              name="before"
              type="file"
              accept="image/png,image/jpeg"
            />
          </label>
          <Button disabled={busy}>{t("Add before photo")}</Button>
        </form>
      )}
      {error && <p role="alert">{error}</p>}
      {!citizen &&
        p.required_fields.map((q) => (
          <p key={q.field_id}>
            {t(q.prompt)} · {String(p.answers?.[q.field_id] ?? "—")}
          </p>
        ))}
      {citizen &&
        g.status === "AWAITING_CLARIFICATION" &&
        p.missing.length > 0 && (
          <form className="stack" onSubmit={save}>
            <Questions fields={p.missing} />
            <Button disabled={busy}>{t("Send answers")}</Button>
          </form>
        )}
    </section>
  );
}
