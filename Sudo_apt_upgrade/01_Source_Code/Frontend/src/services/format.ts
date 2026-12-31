import i18n from "i18next";
import { useData } from "./api";
import { departmentNames } from "./departments";

export const workflow = [
  "SUBMITTED",
  "TRIAGE",
  "UNDER_REVIEW",
  "AWAITING_CLARIFICATION",
  "ASSIGNED",
  "IN_PROGRESS",
  "RESOLVED",
  "CLOSED",
  "REOPENED",
];
export const finished = (status: string) =>
  ["RESOLVED", "CLOSED"].includes(status);
export const short = (id: string) =>
  id.length > 14 ? id.slice(0, 8) + "…" + id.slice(-4) : id;
export const label = (value: string) =>
  value.replaceAll("_", " ").toLowerCase();
export const plain = (value: string) => {
  const text = i18n.t(label(value));
  return text.charAt(0).toUpperCase() + text.slice(1);
};
export const department = (id: string) => i18n.t(departmentNames[id] || id);
export const date = (stamp: string) =>
  new Date(stamp).toLocaleString(i18n.language, {
    dateStyle: "medium",
    timeStyle: "short",
  });
export const day = (stamp: string) =>
  new Date(stamp).toLocaleDateString(i18n.language, { dateStyle: "medium" });
export function relative(stamp: string) {
  const ms = Date.parse(stamp) - Date.now();
  const [scale, unit] =
    Math.abs(ms) >= 86400000
      ? ([86400000, "day"] as const)
      : Math.abs(ms) >= 3600000
        ? ([3600000, "hour"] as const)
        : ([60000, "minute"] as const);
  const n = Math.sign(ms) * Math.max(1, Math.round(Math.abs(ms) / scale));
  const duration = new Intl.RelativeTimeFormat(i18n.language).format(n, unit);
  return i18n.t(ms < 0 ? "Overdue · {{duration}}" : "Due {{duration}}", {
    duration,
  });
}
export function useCatalog() {
  const query = useData<{ code: string; name: string }[]>("catalog");
  function title(code?: string | null) {
    if (!code) return i18n.t("Service pending");
    const name = query.data?.find((x) => x.code === code)?.name;
    return name
      ? i18n.t(name)
      : /^[A-Z][0-9]{3}$/.test(code)
        ? code
        : plain(code);
  }
  return { title, query };
}
