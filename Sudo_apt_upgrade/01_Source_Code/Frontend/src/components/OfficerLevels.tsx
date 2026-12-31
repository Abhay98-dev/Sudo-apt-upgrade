import { useState } from "react";
import { useTranslation } from "react-i18next";
import { api, cache, useData, type Registry } from "../services/api";
import { department, short } from "../services/format";
import { Button } from "./ui/button";
import { ErrorState, Skeleton } from "./Shared";

export function OfficerLevels() {
  const { t } = useTranslation();
  const request = useData<Registry>("departments");
  const [uid, select] = useState(""),
    [tier, level] = useState(0),
    [busy, wait] = useState(false),
    [message, show] = useState("");
  const officers = request.data?.officers ?? [];
  const o = officers.find((r) => r.uid === uid);
  const names = ["Duty officer", "Supervisor", "Senior officer"];
  async function change() {
    if (!o || busy) return;
    wait(true);
    show("");
    try {
      await api("admin/officers", {
        uid,
        department: o.department,
        capacity: o.capacity,
        available: o.available,
        tier,
      });
      await cache.invalidateQueries();
      show(t("Saved"));
    } catch (err) {
      show(String(err));
    } finally {
      wait(false);
    }
  }
  if (request.error) return <ErrorState retry={request.refetch} />;
  if (!request.data) return <Skeleton />;
  return (
    <section className="panel stack">
      <h3>{t("Escalation roster")}</h3>
      <label>
        {t("Officer")}
        <select
          value={uid}
          onChange={(e) => {
            select(e.target.value);
            level(officers.find((r) => r.uid === e.target.value)?.tier ?? 0);
            show("");
          }}
        >
          <option value="">{t("Select")}</option>
          {officers.map((r) => (
            <option key={r.uid} value={r.uid}>
              {department(r.department)} · {short(r.uid)} · {t(names[r.tier ?? 0])}
            </option>
          ))}
        </select>
      </label>
      {o && (
        <>
          <label>
            {t("Escalation level")}
            <select
              value={tier}
              onChange={(e) => level(Number(e.target.value))}
            >
              {names.map((name, i) => (
                <option key={name} value={i}>
                  {t(name)}
                </option>
              ))}
            </select>
          </label>
          <Button
            disabled={busy || o.tier === tier || o.workload > 0}
            onClick={change}
          >
            {t("Update roster")}
          </Button>
          {o.workload > 0 && (
            <small>
              {t("Finish active assignments before changing levels.")}
            </small>
          )}
        </>
      )}
      {message && <p role="status">{message}</p>}
    </section>
  );
}
