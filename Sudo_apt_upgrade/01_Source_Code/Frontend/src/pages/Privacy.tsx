import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Bell, Download, FileText, Inbox, Paperclip } from "lucide-react";
import { api, cache, useData, type Actor } from "../services/api";
import { date } from "../services/format";
import { Button } from "../components/ui/button";
import {
  EmptyState,
  ErrorState,
  PageHeader,
  Skeleton,
  StatCard,
  Toast,
} from "../components/Shared";

type Consent = {
  purpose: string;
  granted: boolean;
  language: string;
  source: string;
  created: string;
};
type Ask = {
  id: string;
  uid?: string;
  kind: string;
  status: string;
  note: string | null;
  reply: string | null;
  created: string;
};
type Overview = {
  officer: { name: string; contact: string };
  email: { granted: boolean; available: boolean; changed: string | null };
  history: Consent[];
  requests: Ask[];
  held: {
    grievances: number;
    drafts: number;
    attachments: number;
    notifications: number;
  };
};
type Note = { text: string; bad?: boolean };

// Values are translation keys.
const PURPOSE: Record<string, string> = {
  email_updates: "Email updates about my reports",
  ai_processing: "AI help while writing a report",
  voice_transcription: "Turning a voice note into text",
  whatsapp_updates: "WhatsApp updates",
};
const KIND: Record<string, string> = {
  erasure: "Delete my data that is not part of a registered report",
  correction: "Correct my data",
};
const STATE: Record<string, string> = {
  OPEN: "Waiting for the officer",
  DONE: "Completed",
  REFUSED: "Refused",
};
const SOURCE: Record<string, string> = { web: "Web", whatsapp: "WhatsApp" };
const TONGUE: Record<string, string> = {
  en: "English",
  hi: "हिन्दी",
  mr: "मराठी",
};
const reason = (e: unknown) => (e instanceof Error ? e.message : String(e));

function Held({ held }: { held: Overview["held"] }) {
  const { t } = useTranslation();
  const [issue, show] = useState("");
  const [busy, hold] = useState(false);
  const download = async () => {
    hold(true);
    try {
      const body = await api<unknown>("privacy/export");
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(body, null, 2)], { type: "application/json" }),
      );
      const link = document.createElement("a");
      link.href = url;
      link.download = "my-data.json";
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      show("");
    } catch {
      show(t("Could not download. Try again."));
    } finally {
      hold(false);
    }
  };
  return (
    <section className="stack">
      <h3>{t("What we hold about you")}</h3>
      <div className="stats">
        <StatCard
          title={t("Registered reports")}
          value={held.grievances}
          icon={Inbox}
        />
        <StatCard
          title={t("Unfinished drafts")}
          value={held.drafts}
          icon={FileText}
        />
        <StatCard
          title={t("Uploaded files")}
          value={held.attachments}
          icon={Paperclip}
        />
        <StatCard
          title={t("Notifications")}
          value={held.notifications}
          icon={Bell}
        />
      </div>
      <div className="panel stack">
        <div className="row">
          <div>
            <strong>{t("Download my data")}</strong>
            <p>
              {t(
                "One JSON file with your reports, drafts, list of files, notifications, consent history and requests.",
              )}
            </p>
          </div>
          <Button
            variant="outline"
            type="button"
            disabled={busy}
            onClick={download}
          >
            <Download size={16} />
            {t("Download my data")}
          </Button>
        </div>
        {issue && <Toast error message={issue} />}
      </div>
    </section>
  );
}

function Choices({ email, history }: Pick<Overview, "email" | "history">) {
  const { t, i18n } = useTranslation();
  const [issue, show] = useState("");
  const [busy, hold] = useState(false);
  // The ledger records which language the notice was shown in.
  const shown = ["hi", "mr"].includes(i18n.language) ? i18n.language : "en";
  const flip = async () => {
    hold(true);
    try {
      await api(
        "preferences?email=" + !email.granted + "&language=" + shown,
        {},
      );
      show("");
      await cache.invalidateQueries();
    } catch (e) {
      show(t(reason(e)));
    } finally {
      hold(false);
    }
  };
  return (
    <section className="panel stack">
      <h3>{t("Your choices")}</h3>
      {email.available ? (
        <label>
          <input
            type="checkbox"
            checked={email.granted}
            disabled={busy}
            onChange={flip}
          />{" "}
          {t("Email updates about my reports")}
          {email.changed && (
            <small>
              {" "}
              · {t("Last changed")}: {date(email.changed)}
            </small>
          )}
        </label>
      ) : (
        <p className="hint">
          {t("Email is not set up on this server, so no email is sent.")}
        </p>
      )}
      {issue && <Toast error message={issue} />}
      <p className="muted">
        {t(
          "AI help and voice-to-text are asked for each time you use them. To stop WhatsApp updates, send STOP on WhatsApp.",
        )}
      </p>
      <h3>{t("Consent history")}</h3>
      {history.length ? (
        <div className="stack">
          {history.map((c, i) => (
            <div className="row" key={c.created + c.purpose + i}>
              <div>
                <strong>{t(PURPOSE[c.purpose] || c.purpose)}</strong>
                <p>
                  {date(c.created)} · {t(SOURCE[c.source] || c.source)} ·{" "}
                  {t("Notice language")}: {TONGUE[c.language] || c.language}
                </p>
              </div>
              <span className="badge">
                {t(c.granted ? "Agreed" : "Withdrawn")}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <p className="muted">{t("No consent decisions recorded yet.")}</p>
      )}
    </section>
  );
}

function AskForm() {
  const { t } = useTranslation();
  const [kind, pick] = useState("erasure");
  const [note, write] = useState("");
  const [msg, say] = useState<Note>();
  const [busy, hold] = useState(false);
  const correction = kind === "correction";
  const send = async () => {
    const text = note.trim();
    if (correction && text.length < 5) {
      say({
        text: t("Say what should be corrected (at least five characters)."),
        bad: true,
      });
      return;
    }
    hold(true);
    try {
      await api("privacy/requests", { kind, note: text });
      write("");
      say({ text: t("Request sent.") });
      await cache.invalidateQueries();
    } catch (e) {
      say({ text: t(reason(e)), bad: true });
    } finally {
      hold(false);
    }
  };
  return (
    <section className="panel stack">
      <h3>{t("Ask the Grievance Officer")}</h3>
      <form
        className="stack"
        onSubmit={(e) => {
          e.preventDefault();
          void send();
        }}
      >
        <label>
          {t("Request type")}
          <select value={kind} onChange={(e) => pick(e.target.value)}>
            <option value="erasure">{t(KIND.erasure)}</option>
            <option value="correction">{t(KIND.correction)}</option>
          </select>
        </label>
        <p className="hint">
          {correction
            ? t(
                "A correction is read by the officer, who replies here. Nothing is changed automatically.",
              )
            : t(
                "Deletion removes drafts you have not submitted and the text of voice notes not attached to a report, and turns email updates off. Registered reports stay as official records, and uploaded files are not removed by this request.",
              )}
        </p>
        <label>
          {correction
            ? t("What should be corrected?")
            : t("Anything the officer should know (optional)")}
          <textarea
            value={note}
            rows={3}
            maxLength={500}
            onChange={(e) => write(e.target.value)}
          />
        </label>
        {msg && <Toast message={msg.text} error={msg.bad} />}
        <div className="actions">
          <Button type="submit" disabled={busy}>
            {t("Send request")}
          </Button>
        </div>
      </form>
    </section>
  );
}

function Requests({ list }: { list: Ask[] }) {
  const { t } = useTranslation();
  if (!list.length) return null;
  return (
    <section className="panel stack">
      <h3>{t("Your requests")}</h3>
      {list.map((r) => (
        <article className="stack" key={r.id}>
          <div className="row">
            <div>
              <strong>{t(KIND[r.kind] || r.kind)}</strong>
              <p>{date(r.created)}</p>
            </div>
            <span className="badge">{t(STATE[r.status] || r.status)}</span>
          </div>
          {r.note && <p>{r.note}</p>}
          {r.reply && (
            <p className="hint">
              <strong>{t("Officer's reply")}:</strong> {r.reply}
            </p>
          )}
        </article>
      ))}
    </section>
  );
}

function Decide({ ask, say }: { ask: Ask; say: (note: Note) => void }) {
  const { t } = useTranslation();
  const [reply, write] = useState("");
  const [busy, hold] = useState(false);
  const erasure = ask.kind === "erasure";
  const decide = async (decision: "done" | "refused") => {
    const text = reply.trim();
    if (text.length < 3) {
      say({
        text: t("Write a reply of at least three characters."),
        bad: true,
      });
      return;
    }
    // Approving an erasure deletes at once and cannot be reversed.
    if (
      decision === "done" &&
      erasure &&
      !window.confirm(
        t(
          "Delete this person's unsubmitted drafts and voice-note text now? This cannot be undone.",
        ),
      )
    )
      return;
    hold(true);
    try {
      const { removed } = await api<{
        removed: { drafts?: number; transcripts?: number };
      }>("admin/privacy/requests/" + ask.id, { decision, reply: text });
      const counts =
        removed.drafts === undefined
          ? ""
          : " " +
            t(
              "Removed {{drafts}} drafts and {{transcripts}} voice-note texts.",
              {
                drafts: removed.drafts,
                transcripts: removed.transcripts ?? 0,
              },
            );
      say({ text: t("Decision saved.") + counts });
      await cache.invalidateQueries();
    } catch (e) {
      say({ text: t(reason(e)), bad: true });
    } finally {
      hold(false);
    }
  };
  return (
    <article className="stack">
      <div>
        <strong>{t(KIND[ask.kind] || ask.kind)}</strong>
        <p>
          {date(ask.created)} · {t("Account")}: <code>{ask.uid}</code>
        </p>
      </div>
      {ask.note && <p>{ask.note}</p>}
      <label>
        {t("Reply to the citizen (required)")}
        <textarea
          value={reply}
          rows={2}
          maxLength={500}
          onChange={(e) => write(e.target.value)}
        />
      </label>
      <div className="actions">
        <Button type="button" disabled={busy} onClick={() => decide("done")}>
          {t(erasure ? "Approve and delete" : "Mark as done")}
        </Button>
        <Button
          variant="outline"
          type="button"
          disabled={busy}
          onClick={() => decide("refused")}
        >
          {t("Refuse")}
        </Button>
      </div>
    </article>
  );
}

function Desk() {
  const { t } = useTranslation();
  const [msg, say] = useState<Note>();
  const { data, error, refetch } = useData<Ask[]>(
    "admin/privacy/requests?status=OPEN&offset=0",
  );
  return (
    <section className="panel stack">
      <h3>{t("Open privacy requests")}</h3>
      {msg && <Toast message={msg.text} error={msg.bad} />}
      {error ? (
        <ErrorState retry={refetch} />
      ) : !data ? (
        <Skeleton />
      ) : data.length ? (
        data.map((r) => <Decide key={r.id} ask={r} say={say} />)
      ) : (
        <EmptyState>{t("No open requests.")}</EmptyState>
      )}
    </section>
  );
}

export default function Privacy({ me }: { me: Actor }) {
  const { t } = useTranslation();
  const { data, error, refetch } = useData<Overview>("privacy");
  if (error) return <ErrorState retry={refetch} />;
  if (!data) return <Skeleton />;
  return (
    <div className="stack">
      <PageHeader
        title={t("My data & privacy")}
        subtitle={t(
          "See what this service holds about you, what you agreed to, and ask the Grievance Officer for changes.",
        )}
      />
      {me.role === "admin" && <Desk />}
      <section className="panel stack">
        <h3>{t("Grievance Officer")}</h3>
        <p>
          <strong>{data.officer.name}</strong>
          {data.officer.contact && <> · {data.officer.contact}</>}
        </p>
      </section>
      <Held held={data.held} />
      <Choices email={data.email} history={data.history} />
      {me.role === "citizen" && <AskForm />}
      <Requests list={data.requests} />
    </div>
  );
}
