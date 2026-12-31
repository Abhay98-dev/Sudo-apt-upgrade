import { useState, useEffect, useRef, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowDownUp,
  Check,
  Copy,
  Inbox,
  RotateCw,
  Clock3,
  X,
  type LucideIcon,
} from "lucide-react";
import { date, relative, label, plain, short } from "../services/format";
import { Button } from "./ui/button";

export function PageHeader({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        <h2>{title}</h2>
        {subtitle && <div className="subtitle">{subtitle}</div>}
      </div>
      {children}
    </div>
  );
}
export function StatCard({
  title,
  value,
  icon: Icon,
  tone = "success",
}: {
  title: string;
  value: ReactNode;
  icon: LucideIcon;
  tone?: string;
}) {
  return (
    <article className="panel stat">
      <span className={"tile " + tone}>
        <Icon size={20} aria-hidden />
      </span>
      <div>
        <p>{title}</p>
        <strong>{value}</strong>
      </div>
    </article>
  );
}
export function StatusBadge({ status }: { status: string }) {
  const { t } = useTranslation();
  const tone = ["RESOLVED", "CLOSED"].includes(status)
    ? "success"
    : ["REOPENED", "AWAITING_CLARIFICATION", "UNDER_REVIEW"].includes(status)
      ? "warning"
      : "info";
  return <span className={"pill " + tone}>{t(label(status))}</span>;
}
export function PriorityBadge({ priority }: { priority?: string | null }) {
  const { t } = useTranslation();
  if (!priority) return null;
  return (
    <span
      className={
        "pill " +
        (["URGENT", "HIGH", "CRITICAL"].includes(priority)
          ? "danger"
          : "neutral")
      }
    >
      {plain(priority)} {t("priority")}
    </span>
  );
}
export function DueIndicator({ due }: { due?: string | null }) {
  const [exact, toggle] = useState(false);
  return due ? (
    <button
      type="button"
      className={"due " + (Date.parse(due) < Date.now() ? "late" : "")}
      onClick={() => toggle(!exact)}
      title={date(due)}
    >
      <Clock3 aria-hidden size={15} />
      <time dateTime={due}>{exact ? date(due) : relative(due)}</time>
    </button>
  ) : null;
}
export function EmptyState({ children }: { children: ReactNode }) {
  return (
    <div className="empty-state">
      <Inbox aria-hidden />
      <div>{children}</div>
    </div>
  );
}
export function ErrorState({ retry }: { retry: () => unknown }) {
  const { t } = useTranslation();
  return (
    <div className="hint actions" role="alert">
      {t("Could not load data.")}
      <Button variant="outline" onClick={() => retry()} type="button">
        <RotateCw size={16} />
        {t("Retry")}
      </Button>
    </div>
  );
}
export function Skeleton() {
  const { t } = useTranslation();
  return (
    <div className="skeleton" role="status">
      <span className="sr-only">{t("Loading…")}</span>
      <i />
      <i />
      <i />
    </div>
  );
}
export function Toast({
  message,
  error = false,
}: {
  message: string;
  error?: boolean;
}) {
  return (
    <div
      role={error ? "alert" : "status"}
      className={"toast " + (error ? "danger" : "success")}
    >
      {message}
    </div>
  );
}
export function CopyID({ id, full = false }: { id: string; full?: boolean }) {
  const { t } = useTranslation();
  const [state, set] = useState("");
  useEffect(() => {
    if (state) {
      const timer = setTimeout(() => set(""), 3000);
      return () => clearTimeout(timer);
    }
  }, [state]);
  return (
    <span className="identifier">
      {full ? id : short(id)}
      <button
        type="button"
        className="icon-action"
        aria-label={t("Copy identifier")}
        title={t("Copy identifier")}
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(id);
            set("Copied");
          } catch {
            set("Copy failed");
          }
        }}
      >
        {state === "Copied" ? <Check size={16} /> : <Copy size={16} />}
      </button>
      {state && <span role="status">{t(state)}</span>}
    </span>
  );
}
export function Dialog({
  title,
  close,
  children,
  drawer = false,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  drawer?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const { t } = useTranslation();
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={drawer ? "drawer" : ""}
      onCancel={close}
    >
      <div className="row">
        <h3>{title}</h3>
        <button className="icon-action" aria-label={t("close")} onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}
type Column<T> = {
  name: string;
  value: (row: T) => string | number;
  render?: (row: T) => ReactNode;
};
export function DataTable<T>({
  rows,
  columns,
  rowKey,
  filter,
}: {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  filter?: (row: T) => string;
}) {
  const { t, i18n } = useTranslation();
  const [q, search] = useState(""),
    [dept, select] = useState(""),
    [index, sort] = useState(0),
    [reverse, flip] = useState(false),
    [offset, page] = useState(0);
  const options = filter ? [...new Set(rows.map(filter))].sort() : [];
  const shown = rows
    .filter(
      (r) =>
        (!filter || !dept || !options.includes(dept) || filter(r) === dept) &&
        columns.some((c) =>
          String(c.value(r)).toLowerCase().includes(q.toLowerCase().trim()),
        ),
    )
    .sort(
      (a, b) =>
        (reverse ? -1 : 1) *
        String(columns[index].value(a)).localeCompare(
          String(columns[index].value(b)),
          i18n.language,
          { numeric: true },
        ),
    );
  const start = Math.min(
    offset,
    Math.max(0, Math.floor((shown.length - 1) / 10) * 10),
  );
  return (
    <>
      <div className="tools">
        <input
          type="search"
          aria-label={t("Search")}
          placeholder={t("Search")}
          value={q}
          onChange={(e) => {
            search(e.target.value);
            page(0);
          }}
        />
        {filter && (
          <select
            aria-label={t("Department")}
            value={options.includes(dept) ? dept : ""}
            onChange={(e) => {
              select(e.target.value);
              page(0);
            }}
          >
            <option value="">{t("All departments")}</option>
            {options.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        )}
        <label className="mobile-sort">
          {t("Sort by")}
          <select
            value={index}
            onChange={(e) => {
              sort(Number(e.target.value));
              flip(false);
              page(0);
            }}
          >
            {columns.map(
              (c, i) =>
                c.name !== "Actions" && (
                  <option key={c.name} value={i}>
                    {t(c.name)}
                  </option>
                ),
            )}
          </select>
        </label>
        <Button
          className="mobile-sort"
          variant="outline"
          onClick={() => {
            flip(!reverse);
            page(0);
          }}
        >
          <ArrowDownUp size={16} />
          {t(reverse ? "Descending" : "Ascending")}
        </Button>
      </div>
      {!shown.length ? (
        <EmptyState>{t("No results")}</EmptyState>
      ) : (
        <>
          <div
            className="table-wrap"
            role="region"
            aria-label={t("Results")}
            tabIndex={0}
          >
            <table>
              <thead>
                <tr>
                  {columns.map((c, i) => (
                    <th
                      key={c.name}
                      scope="col"
                      aria-sort={
                        i !== index
                          ? "none"
                          : reverse
                            ? "descending"
                            : "ascending"
                      }
                    >
                      {c.name === "Actions" ? (
                        t(c.name)
                      ) : (
                        <button
                          onClick={() => {
                            flip(index === i && !reverse);
                            sort(i);
                            page(0);
                          }}
                        >
                          {t(c.name)}
                          <ArrowDownUp size={13} />
                        </button>
                      )}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.slice(start, start + 10).map((r) => (
                  <tr key={rowKey(r)}>
                    {columns.map((c) => (
                      <td key={c.name}>
                        <span className="cell-heading" aria-hidden>
                          {t(c.name)}
                        </span>
                        <div>{c.render ? c.render(r) : c.value(r)}</div>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="row">
            <small>
              {start + 1}–{Math.min(shown.length, start + 10)} / {shown.length}
            </small>
            {shown.length > 10 && (
              <div className="actions">
                <Button
                  variant="outline"
                  disabled={!start}
                  onClick={() => page(start - 10)}
                >
                  {t("Previous")}
                </Button>
                <Button
                  disabled={start + 10 >= shown.length}
                  onClick={() => page(start + 10)}
                >
                  {t("Next")}
                </Button>
              </div>
            )}
          </div>
        </>
      )}
    </>
  );
}
