import { useTranslation } from "react-i18next";
import type { Detail } from "../services/api";
import { date } from "../services/format";

export function DeadlineHistory({ g }: { g: Detail }) {
  const { t } = useTranslation();
  const names = ["Duty officer", "Supervisor", "Senior officer"];
  if (!g.deadlines?.length) return null;
  return (
    <section className="panel stack">
      <h3>{t("Escalation history")}</h3>
      {g.human_intervention_required && (
        <strong className="hint warn">
          {t("Human intervention required")}
        </strong>
      )}
      {[...g.deadlines].reverse().map((item, i) => (
        <div key={i} className="stack">
          <strong>
            {t(item.reason === "dispute" ? "Disputed" : "Overdue")} ·{" "}
            {t(names[item.prior_level])} →{" "}
            {t(
              item.intervention
                ? "Human intervention required"
                : names[item.level],
            )}
          </strong>
          <small>{date(item.created)}</small>
          {item.prior_due && (
            <p>
              {t("Previous deadline")} · {date(item.prior_due)}
            </p>
          )}
          {item.due && item.due !== item.prior_due && (
            <p>
              {t("Deadline")} · {date(item.due)}
            </p>
          )}
        </div>
      ))}
    </section>
  );
}
