import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useTranslation } from "react-i18next";
import { MessageCircle, Send, RotateCcw, ArrowRight } from "lucide-react";
import { api, cache, useData, type Case } from "../services/api";
import { date } from "../services/format";
import { Button } from "../components/ui/button";
import {
  CopyID,
  ErrorState,
  Skeleton,
  StatusBadge,
} from "../components/Shared";
import {
  Questions,
  readAnswers,
  type Policy,
} from "../components/PolicyDetails";
import "./chat.css";

type Service = {
  code: string;
  name: string;
  talukas: string[];
  protected: boolean;
};
type Draft = {
  id: string;
  version: number;
  analysis: {
    category: string | null;
    taluka: string | null;
    conflict: boolean;
    sensitive: boolean;
    identity_hidden: boolean;
  };
};
type Step = "start" | "details" | "confirm" | "result";

export default function Chat() {
  const { t } = useTranslation();
  const catalog = useData<Service[]>("catalog");
  const [step, go] = useState<Step>("start"),
    [text, write] = useState(""),
    [message, show] = useState(""),
    [busy, wait] = useState(false);
  const [draft, save] = useState<Draft>(),
    [code, choose] = useState(""),
    [area, locate] = useState(""),
    [restricted, protect] = useState(false);
  const [result, setResult] = useState<Case>(),
    [registered, register] = useState(false);
  const item = catalog.data?.find((c) => c.code === code);
  const policy = useData<Policy>(
    "policies/" + code + "?taluka=" + encodeURIComponent(area),
    step === "details" && !!item && !!area,
  );
  const official = !!catalog.data?.length;
  const current = useData<Case[]>(
    "grievances/me?tracking=" + encodeURIComponent(result?.tracking_id ?? ""),
    step === "result" && !!result,
  );
  const receipt = current.data?.[0] ?? result;
  function reset() {
    go("start");
    write("");
    save(undefined);
    choose("");
    locate("");
    show("");
    setResult(undefined);
    register(false);
    protect(false);
  }
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const form = new FormData(e.currentTarget);
    const input = text.trim();
    show("");
    wait(true);
    try {
      if (step === "start" && /^GRV-/i.test(input)) {
        const [found] = await api<Case[]>(
          "grievances/me?tracking=" + encodeURIComponent(input),
        );
        if (!found) {
          show(t("No matching report in your account."));
          return;
        }
        setResult(found);
        go("result");
        return;
      }
      if (step === "start" || step === "details") {
        if (input.length < 5) {
          show(t("Please describe the issue in at least five characters."));
          return;
        }
        if (!official) {
          go("confirm");
          return;
        }
        const details = step === "details";
        const answers = details
          ? readAnswers(policy.data?.required_fields ?? [], form)
          : {};
        const d = await api<Draft>("drafts", {
          report: {
            text: input,
            sensitive: restricted,
            policy_answers: answers,
          },
          allow_ai: false,
          category: details ? code : null,
          taluka: details ? area : null,
          draft_id: draft?.id,
          version: draft?.version,
        });
        save(d);
        choose(d.analysis.category ?? "");
        locate(d.analysis.taluka ?? "");
        if (d.analysis.sensitive || d.analysis.identity_hidden) protect(true);
        go(details ? "confirm" : "details");
      } else if (step === "confirm") {
        const created = draft
          ? await api<Case>("drafts/" + draft.id + "/confirm", {
              version: draft.version,
              confirmed: true,
            })
          : await api<Case>(
              "grievances",
              { text: input, sensitive: restricted },
              key,
            );
        register(true);
        setResult(created);
        go("result");
        void cache.invalidateQueries({
          predicate: (q) => String(q.queryKey[0]).startsWith("grievances/me"),
        });
      }
    } catch (err) {
      show(String(err));
    } finally {
      wait(false);
    }
  }
  const [key, rekey] = useState(() => crypto.randomUUID());
  if (catalog.error) return <ErrorState retry={catalog.refetch} />;
  if (!catalog.data) return <Skeleton />;
  return (
    <div className="chat-page stack">
      <div className="chat-title">
        <MessageCircle aria-hidden />
        <h1>{t("Report assistant")}</h1>
        {step !== "start" && (
          <Button
            variant="outline"
            disabled={busy}
            onClick={() => {
              reset();
              rekey(crypto.randomUUID());
            }}
          >
            <RotateCcw size={16} />
            {t("Start over")}
          </Button>
        )}
      </div>
      <div className="panel stack">
        <div className="chat-log" role="log" aria-live="polite">
          <p className="chat-prompt">
            {t(
              "What needs attention? Describe the problem or enter your GRV tracking number.",
            )}
          </p>
          {step !== "start" && (
            <p className="chat-answer" dir="auto">
              {text}
            </p>
          )}
          {step === "details" && (
            <p className="chat-prompt">
              {t(
                "Which service and taluka should we use? Check the suggested details.",
              )}
            </p>
          )}
          {step === "confirm" && (
            <>
              <p className="chat-prompt">
                {t("Check your report before registration")}
              </p>
              {item && (
                <p className="chat-answer">
                  {t(item.name)} · {area}
                </p>
              )}
              {draft?.analysis.conflict && (
                <p className="hint warn">
                  {t("Service mismatch flagged for review.")}
                </p>
              )}
              {restricted && <p className="hint">{t("Restricted handling")}</p>}
            </>
          )}
          {step === "result" && receipt && (
            <>
              <p className="chat-prompt">
                {registered ? t("Report registered") : t("Case status")}
              </p>
              <div className="stack">
                <CopyID id={receipt.tracking_id} full />
                <StatusBadge status={receipt.status} />
                {receipt.due && (
                  <p>
                    {t("Deadline")} · {date(receipt.due)}
                  </p>
                )}
                {current.error && <ErrorState retry={current.refetch} />}
                <Button asChild>
                  <Link to={"/case/" + receipt.id} state={{ fromPortal: true }}>
                    {t("Open report")} <ArrowRight size={16} />
                  </Link>
                </Button>
              </div>
            </>
          )}
        </div>
        {step !== "result" && (
          <form onSubmit={submit} className="stack">
            {step === "start" && (
              <>
                <label className="stack">
                  {t("Description or tracking number")}
                  <textarea
                    rows={4}
                    value={text}
                    maxLength={5000}
                    required
                    onChange={(e) => write(e.target.value)}
                  />
                </label>
                <label className="chat-check">
                  <input
                    type="checkbox"
                    checked={restricted}
                    onChange={(e) => protect(e.target.checked)}
                  />
                  {t("Restricted handling")}
                </label>
                <small>
                  {t(
                    "Use synthetic details only. For a map, photos or voice, use the report form.",
                  )}{" "}
                  <Link to="/new">{t("New report")}</Link>
                </small>
              </>
            )}
            {step === "details" && (
              <>
                <label>
                  {t("Service")}
                  <select
                    required
                    aria-label={t("Service")}
                    value={code}
                    onChange={(e) => choose(e.target.value)}
                  >
                    <option value="">{t("Select")}</option>
                    {catalog.data.map((c) => (
                      <option key={c.code} value={c.code}>
                        {c.code} · {t(c.name)}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {t("Taluka")}
                  <select
                    required
                    aria-label={t("Taluka")}
                    value={area}
                    onChange={(e) => locate(e.target.value)}
                  >
                    <option value="">{t("Select")}</option>
                    {(item ?? catalog.data[0]).talukas.map((a) => (
                      <option key={a}>{a}</option>
                    ))}
                  </select>
                </label>
                {policy.error ? (
                  <ErrorState retry={policy.refetch} />
                ) : (
                  policy.data && (
                    <Questions
                      key={code}
                      fields={policy.data.required_fields}
                    />
                  )
                )}
              </>
            )}
            {message && <p role="alert">{message}</p>}
            <Button disabled={busy || (step === "details" && !policy.data)}>
              {t(
                step === "confirm"
                  ? "Confirm and register"
                  : step === "details"
                    ? "Review draft"
                    : "Send",
              )}{" "}
              <Send size={16} />
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
