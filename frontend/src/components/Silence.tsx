import { useTranslation } from "react-i18next";
import type { Detail } from "../services/api";
import { date } from "../services/format";

// Extension 05. Shows that a report is waiting for the citizen and what has been sent.
export function Silence({ g }: { g: Detail }) {
  const { t } = useTranslation();
  const wait = g.silence;
  if (!wait) return null;
  return (
    <section className="panel stack">
      <h3>{t("Waiting for the citizen")}</h3>
      <p>
        {t(
          wait.kind === "CONFIRM_REMINDER"
            ? "Waiting for the citizen to confirm the resolution"
            : "Waiting for an answer to a question",
        )}
      </p>
      <small>
        {t("Waiting since")} · {date(wait.since)}
      </small>
      <p>
        {t("Reminders sent")} · {wait.reminders} / {wait.limit}
      </p>
      {wait.flagged && (
        <strong className="hint warn">
          {t("Flagged for a person to review")}
        </strong>
      )}
      <p className="hint">
        {t(
          "Silence is not agreement. This report stays open until the citizen answers.",
        )}
      </p>
    </section>
  );
}
