import { useState, type FormEvent } from "react";
import { useLocation } from "react-router-dom";
import { MapContainer, TileLayer, CircleMarker } from "react-leaflet";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  LabelList,
} from "recharts";
import { api, cache, useData, type Registry } from "../services/api";
import { useTranslation } from "react-i18next";
import {
  Activity,
  AlertTriangle,
  Clock3,
  FolderOpen,
  Hourglass,
  Pencil,
  Users,
} from "lucide-react";
import {
  CopyID,
  DataTable,
  Dialog,
  EmptyState,
  ErrorState,
  PageHeader,
  Skeleton,
  StatCard,
  Toast,
} from "../components/Shared";
import {
  department,
  finished,
  plain,
  short,
  workflow,
} from "../services/format";
import { Button } from "../components/ui/button";
type Stats = {
  learning?: { indexed: number; pending: number; failed: number };
  judge_trace?: string;
  provider_activity: {
    provider: string;
    attempts: number;
    failures: number;
    timeouts: number;
  }[];

  catalog?: {
    revision: string;
    categories: number;
    departments: number;
    records: number;
  };
  processing: { state: string; attempts: number }[];
  departments: {
    department: string;
    reports: number;
    jobs: number;
    overdue: number;
    capacity: number;
    high_risk: number;
    max_overrun?: number;
    breach_percent?: number;
  }[];
  recurring: { category: string; total: number }[];
  counts: { status: string; total: number; overdue: number; hours: number }[];
  points: { latitude: number; longitude: number; total: number }[];
  backlog: { kind: string; total: number }[];
  officers: Registry["officers"];
};
type Officer = Registry["officers"][number];
type Policy = Registry["policies"][number];
type Delivery = {
  id: string;
  status: string;
  attempts: number;
  delivery: { kind: string; department: string };
};
type IncidentSummary = {
  id: string;
  category: string;
  status: string;
  created: string;
};
type IncidentMember = {
  id: string;
  tracking_id: string;
  status: string;
  category: string;
};
type HotspotResponse = {
  window_days: number;
  radius_m: number;
  min_gap_days: number;
  duplicate_groups: {
    incident_id: string;
    category: string | null;
    report_count: number;
    tracking_ids: string[];
    first_reported: string;
    last_reported: string;
    broad_location: {
      latitude: number;
      longitude: number;
      taluka: string | null;
    };
    reason: string;
  }[];
  recurring_hotspots: {
    distinct_incidents: number;
    total_reports: number;
    categories: string[];
    repaired_then_recurred: number;
    span_days: number;
    gaps_days: number[];
    broad_location: {
      latitude: number;
      longitude: number;
      taluka: string | null;
      radius_m: number;
    };
    root_cause_hypothesis: string;
    uncertainty_note: string;
    reason: string;
    cited_cases: {
      incident_id: string | null;
      tracking_ids: string[];
      category: string | null;
      first_reported: string;
      resolved_at: string | null;
      repaired: boolean;
    }[];
    inspection_proposal: {
      status: string;
      action: string;
      summary: string;
    };
  }[];
  summary: {
    duplicate_group_count: number;
    recurring_hotspot_count: number;
  };
};
const tabs = [
  "Overview",
  "Duplicates & Hotspots",
  "Categories & SLA",
  "Officers",
  "System",
] as const;
type Tab = (typeof tabs)[number];

export function Load({ used, max }: { used: number; max: number }) {
  const { t } = useTranslation();
  const pct = max ? used / max : 0;
  return (
    <div className={"load " + (pct >= 1 ? "full" : pct >= 0.8 ? "near" : "")}>
      <div className="row">
        <strong>
          {used} / {max}
        </strong>
        <small>
          {t(
            !max
              ? "No capacity"
              : pct >= 1
                ? "At capacity"
                : pct >= 0.8
                  ? "Near capacity"
                  : "Workload",
          )}
        </small>
      </div>
      {max > 0 && (
        <progress
          aria-label={t("Workload")}
          max={max}
          value={Math.min(max, used)}
        />
      )}
    </div>
  );
}

function Overview({
  data,
  policies,
  change,
  deliveries,
}: {
  data: Stats;
  policies: Policy[];
  change: (v: Tab) => void;
  deliveries: number | undefined;
}) {
  const { t } = useTranslation();
  const chart = workflow.map((status) => ({
    status: plain(status),
    total: data.counts.find((c) => c.status === status)?.total || 0,
  }));
  return (
    <div className="stack">
      <div className="overview">
        <section className="panel stack">
          <h3>{t("Reports by status")}</h3>
          {chart.some((r) => r.total) ? (
            <div className="chart">
              <ResponsiveContainer width="100%" height={338}>
                <BarChart
                  layout="vertical"
                  data={chart}
                  margin={{ right: 32, left: 0, top: 0, bottom: 12 }}
                >
                  <XAxis
                    type="number"
                    allowDecimals={false}
                    fontSize={12}
                    tick={{ fill: "#425954" }}
                    label={{
                      value: t("Reports"),
                      position: "insideBottom",
                      offset: -8,
                      fill: "#425954",
                    }}
                  />
                  <YAxis
                    type="category"
                    dataKey="status"
                    width={125}
                    interval={0}
                    fontSize={12}
                    tick={{ fill: "#234940" }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip cursor={{ fill: "#eff6f2" }} />
                  <Bar
                    dataKey="total"
                    name={t("Reports")}
                    fill="#08705b"
                    radius={[0, 5, 5, 0]}
                    barSize={18}
                    isAnimationActive={false}
                  >
                    <LabelList
                      dataKey="total"
                      position="right"
                      fill="#143d36"
                      fontSize={13}
                    />
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
              <ul className="sr-only">
                {chart.map((x) => (
                  <li key={x.status}>
                    {x.status} {x.total}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <EmptyState>{t("No results")}</EmptyState>
          )}
        </section>
        <section className="panel stack">
          <h3>{t("Department capacity")}</h3>
          <p>
            {t(
              "Only assigned and in-progress jobs count toward capacity. Legacy and catalog departments are listed separately.",
            )}
          </p>
          {!data.departments.length && (
            <EmptyState>{t("No results")}</EmptyState>
          )}
          {data.departments.map((d) => (
            <div className="capacity" key={d.department}>
              <h4>{department(d.department)}</h4>
              <Load used={d.jobs} max={d.capacity} />
              <small>
                {t("Active reports")} {d.reports} · {t("Overdue")} {d.overdue} ·{" "}
                {t("High risk")} {d.high_risk}
              </small>
              {d.max_overrun != null && d.jobs > 0 && (
                <p>
                  {t("Estimated overrun")} {d.max_overrun.toFixed(1)} {t("h")}
                </p>
              )}
              {d.breach_percent != null && (
                <p>
                  {t("Resolved late")} {d.breach_percent}%
                </p>
              )}
            </div>
          ))}
        </section>
      </div>
      <section className="panel stack">
        <div className="row">
          <h3>{t("Officer workload")}</h3>
          <Button variant="outline" onClick={() => change("Officers")}>
            <Users size={16} />
            {t("Manage roster")}
          </Button>
        </div>
        {!data.officers.length && (
          <EmptyState>{t("No officers on the roster")}</EmptyState>
        )}
        <div className="workloads">
          {data.officers.map((o) => (
            <div key={o.uid}>
              <h4>{department(o.department)}</h4>
              <CopyID id={o.uid} />
              {!o.available && (
                <strong className="late">{t("Unavailable")}</strong>
              )}
              <Load used={o.workload} max={o.capacity} />
            </div>
          ))}
        </div>
      </section>
      <div className="shortcuts">
        {data.catalog && (
          <button onClick={() => change("Categories & SLA")}>
            {t("Official policies")} · {data.catalog.categories}
          </button>
        )}
        {data.learning && (
          <button onClick={() => change("System")}>
            {t("Citizen-confirmed examples")} · {data.learning.indexed}
          </button>
        )}
        <button onClick={() => change("System")}>
          <span>{t("Simulated department deliveries")}</span> ·{" "}
          {deliveries ?? "—"}
        </button>
      </div>
      {!!data.recurring.length && (
        <section className="panel stack">
          <h3>{t("Recurring incidents · 30 days")}</h3>
          {data.recurring.map((r, i) => (
            <p key={i}>
              {t(
                policies.find((x) => x.category === r.category)?.title ||
                  r.category,
              )}{" "}
              · {r.total}
            </p>
          ))}
        </section>
      )}
      {!!data.points.length && (
        <MapContainer
          center={[data.points[0].latitude, data.points[0].longitude]}
          zoom={12}
        >
          <TileLayer
            attribution="© OpenStreetMap contributors"
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {data.points.map((p, i) => (
            <CircleMarker
              key={i}
              center={[p.latitude, p.longitude]}
              radius={Math.min(p.total, 40)}
            />
          ))}
        </MapContainer>
      )}
    </div>
  );
}

function IncidentMembers({ id }: { id: string }) {
  const { t } = useTranslation();
  const members = useData<IncidentMember[]>("incidents/" + id);
  if (members.error) return <ErrorState retry={members.refetch} />;
  if (!members.data) return <Skeleton />;
  return (
    <div className="stack">
      <p>
        {t(
          "Each citizen keeps an individual tracking ID and status history.",
        )}
      </p>
      {members.data.map((m) => (
        <div className="row" key={m.id}>
          <CopyID id={m.tracking_id} />
          <span>{plain(m.status)}</span>
        </div>
      ))}
    </div>
  );
}

function DuplicateAndHotspots({
  category,
  policies,
}: {
  category: string;
  policies: Policy[];
}) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState<string | null>(null);
  const incidents = useData<IncidentSummary[]>("incidents?offset=0");
  const hotspots = useData<HotspotResponse>(
    "analytics/hotspots?window_days=365&category=" +
      encodeURIComponent(category),
  );
  const label = (code: string | null) =>
    code
      ? t(policies.find((p) => p.category === code)?.title || code)
      : t("Unknown");

  return (
    <div className="stack">
      <section className="panel stack">
        <h3>{t("Duplicate groups (shared incidents)")}</h3>
        <p className="hint">
          {t(
            "Multiple reports linked to one physical incident share work while keeping separate citizen records.",
          )}
        </p>
        {incidents.error ? (
          <ErrorState retry={incidents.refetch} />
        ) : !incidents.data ? (
          <Skeleton />
        ) : !incidents.data.length ? (
          <EmptyState>{t("No shared incidents yet")}</EmptyState>
        ) : (
          incidents.data.map((inc) => (
            <div className="panel stack" key={inc.id}>
              <div className="row">
                <div>
                  <strong>{label(inc.category)}</strong>{" "}
                  <span>· {plain(inc.status)}</span>
                  <div>
                    <CopyID id={inc.id} />
                  </div>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() =>
                    setExpanded(expanded === inc.id ? null : inc.id)
                  }
                >
                  {t(expanded === inc.id ? "Hide reports" : "Show reports")}
                </Button>
              </div>
              {expanded === inc.id && <IncidentMembers id={inc.id} />}
            </div>
          ))
        )}
      </section>

      <section className="panel stack">
        <h3>{t("Recurring hotspots vs duplicate reports")}</h3>
        {hotspots.error ? (
          <ErrorState retry={hotspots.refetch} />
        ) : !hotspots.data ? (
          <Skeleton />
        ) : (
          <>
            <p className="hint">
              {t("Window")}: {hotspots.data.window_days} {t("days")} ·{" "}
              {t("Radius")}: {Math.round(hotspots.data.radius_m)} {t("m")} ·{" "}
              {t("Duplicates")}: {hotspots.data.summary.duplicate_group_count} ·{" "}
              {t("Recurring hotspots")}:{" "}
              {hotspots.data.summary.recurring_hotspot_count}
            </p>

            <h4>{t("Duplicate reports of one incident (not recurring)")}</h4>
            {!hotspots.data.duplicate_groups.length ? (
              <EmptyState>{t("No duplicate groups in this window")}</EmptyState>
            ) : (
              hotspots.data.duplicate_groups.map((g) => (
                <div className="hint stack" key={g.incident_id}>
                  <strong>
                    {label(g.category)} · {g.report_count} {t("reports")}
                  </strong>
                  <p>{g.reason}</p>
                  <small>
                    {t("Tracking IDs")}: {g.tracking_ids.join(", ")}
                  </small>
                </div>
              ))
            )}

            <h4>{t("Recurring incidents over time (root-cause candidates)")}</h4>
            {!hotspots.data.recurring_hotspots.length ? (
              <EmptyState>{t("No recurring hotspots detected")}</EmptyState>
            ) : (
              hotspots.data.recurring_hotspots.map((h, i) => (
                <div className="panel stack" key={i}>
                  <strong>
                    {h.categories.map(label).join(" + ")} ·{" "}
                    {h.distinct_incidents} {t("incidents")} · {h.span_days}{" "}
                    {t("days")}
                  </strong>
                  <p>{h.reason}</p>
                  <p>
                    <strong>{t("Possible root cause")}:</strong>{" "}
                    {h.root_cause_hypothesis}
                  </p>
                  <p className="hint warn">{h.uncertainty_note}</p>
                  <p>
                    <strong>{t("Proposed action")}:</strong>{" "}
                    {h.inspection_proposal.summary}
                  </p>
                  <small>
                    {t("Cited cases")}:{" "}
                    {h.cited_cases
                      .map((c) => c.tracking_ids.join("/"))
                      .join(", ")}
                  </small>
                </div>
              ))
            )}
          </>
        )}
      </section>
    </div>
  );
}

function Roster({ registry }: { registry: Registry }) {
  const { t } = useTranslation();
  const [editing, edit] = useState<Officer | null>(null),
    [busy, wait] = useState(false),
    [message, show] = useState(""),
    [error, fail] = useState("");
  const [filter, setFilter] = useState("");
  const officers = registry.officers;
  const options = officers.filter((o) =>
    [o.uid, department(o.department)].some((v) =>
      v.toLowerCase().includes(filter.trim().toLowerCase()),
    ),
  );
  const selectedVisible =
    !editing?.uid || options.some((o) => o.uid === editing.uid);
  const departments = [
    ...new Set(
      registry.policies.filter((p) => p.active).map((p) => p.department),
    ),
  ].sort();
  function choose(o: Officer | null) {
    edit(o);
    setFilter("");
    fail("");
    show("");
  }
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!editing || busy || !selectedVisible) return;
    const f = new FormData(e.currentTarget);
    const capacity = Number(f.get("capacity"));
    if (!Number.isInteger(capacity) || capacity < 1 || capacity > 500) {
      fail(t("Use a whole number from 1 to 500."));
      return;
    }
    wait(true);
    fail("");
    try {
      await api("admin/officers", {
        uid: editing.uid || f.get("uid"),
        department: f.get("department"),
        available: f.has("available"),
        capacity,
      });
      await cache.invalidateQueries();
      edit(null);
      show(t("Roster updated"));
    } catch (e) {
      fail(t("Update failed") + " · " + String(e));
    } finally {
      wait(false);
    }
  }
  return (
    <section className="panel stack">
      <div className="row">
        <h3>{t("Officer roster")}</h3>
        <Button
          onClick={() =>
            choose({
              uid: "",
              department: "",
              available: true,
              workload: 0,
              capacity: 0,
              restricted: false,
            })
          }
        >
          <Users size={17} />
          {t("Add officer")}
        </Button>
      </div>
      {message && <Toast message={message} />}
      <DataTable
        rows={officers}
        rowKey={(o) => o.uid}
        filter={(o) => department(o.department)}
        columns={[
          {
            name: "Officer",
            value: (o) => o.uid,
            render: (o) => <CopyID id={o.uid} />,
          },
          { name: "Department", value: (o) => department(o.department) },
          {
            name: "Workload",
            value: (o) => o.workload,
            render: (o) => <Load used={o.workload} max={o.capacity} />,
          },
          {
            name: "Status",
            value: (o) => t(o.available ? "Available" : "Unavailable"),
          },
          {
            name: "Actions",
            value: () => "",
            render: (o) => (
              <Button variant="outline" onClick={() => choose(o)}>
                <Pencil size={15} />
                {t("Edit")}
              </Button>
            ),
          },
        ]}
      />
      {editing && (
        <Dialog
          drawer
          title={t(editing.uid ? "Edit officer" : "Add officer")}
          close={() => edit(null)}
        >
          <div className="stack">
            <label>
              {t("Search officers")}
              <input
                type="search"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
            </label>
            <label>
              {t("Officer")}
              <select
                value={selectedVisible ? editing.uid : ""}
                onChange={(e) => {
                  const o = officers.find((o) => o.uid === e.target.value);
                  if (o) choose(o);
                }}
              >
                <option disabled value="">
                  {t("Choose officer")}
                </option>
                {options.map((o) => (
                  <option key={o.uid} value={o.uid}>
                    {short(o.uid)} · {department(o.department)}
                  </option>
                ))}
              </select>
            </label>
            {!options.length && <p>{t("No results")}</p>}
            <form key={editing.uid} className="stack" onSubmit={save}>
              {!editing.uid && (
                <label>
                  {t("New officer ID")}
                  <input
                    name="uid"
                    required
                    pattern="[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12}"
                  />
                  <small>
                    {t(
                      "Only rostered officers can be searched. For a new officer, paste their account ID.",
                    )}
                  </small>
                </label>
              )}
              <label>
                {t("Department")}
                <select
                  required
                  name="department"
                  defaultValue={
                    departments.includes(editing.department)
                      ? editing.department
                      : ""
                  }
                >
                  <option value="" disabled>
                    {t("Choose department")}
                  </option>
                  {departments.map((d) => (
                    <option key={d} value={d}>
                      {department(d)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {t("Maximum active assignments")}
                <input
                  type="number"
                  min="1"
                  max="500"
                  name="capacity"
                  required
                  defaultValue={editing.capacity || ""}
                />
              </label>
              <label>
                <input
                  type="checkbox"
                  name="available"
                  defaultChecked={editing.available}
                />
                {t("Available")}
              </label>
              {error && <Toast error message={error} />}
              <Button disabled={busy || !selectedVisible}>
                {t("Update roster")}
              </Button>
            </form>
          </div>
        </Dialog>
      )}
    </section>
  );
}

function Categories({
  policies,
  official,
}: {
  policies: Policy[];
  official: boolean;
}) {
  const { t } = useTranslation();
  const [message, show] = useState("");
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    try {
      await api("admin/policies", {
        ...Object.fromEntries(f),
        active: f.has("active"),
        review: f.has("review"),
        restricted: f.has("restricted"),
      });
      show(t("Saved"));
      cache.invalidateQueries();
    } catch (err) {
      show(String(err));
    }
  }
  return (
    <section className="panel stack">
      <h3>{t("Categories & SLA")}</h3>
      {official && <p>{t("Managed by catalog import")}</p>}
      <DataTable
        rows={policies}
        rowKey={(p) => p.category}
        filter={(p) => department(p.department)}
        columns={[
          {
            name: "Category",
            value: (p) => (p.title ? t(p.title) : plain(p.category)),
          },
          { name: "Code", value: (p) => p.category },
          { name: "Department", value: (p) => department(p.department) },
          {
            name: "SLA",
            value: (p) => p.hours,
            render: (p) => p.hours + " " + t("h"),
          },
          {
            name: "Duplicate search radius",
            value: (p) => p.radius,
            render: (p) => p.radius + " " + t("m"),
          },
          { name: "Version", value: (p) => p.version },
          { name: "Status", value: (p) => t(p.active ? "Active" : "Disabled") },
        ]}
      />
      {!official && (
        <form className="stack" onSubmit={save}>
          <label>
            {t("Code")}
            <input name="category" required />
          </label>
          <label>
            {t("Department")}
            <input name="department" required />
          </label>
          <label>
            {t("Duplicate search radius")} ({t("m")})
            <input name="radius" type="number" defaultValue={0} />
          </label>
          <label>
            {t("SLA")} ({t("h")})
            <input name="hours" type="number" defaultValue={48} />
          </label>
          {["review", "restricted", "active"].map((k) => (
            <label key={k}>
              <input
                name={k}
                type="checkbox"
                defaultChecked={k !== "restricted"}
              />
              {plain(k)}
            </label>
          ))}
          <Button>{t("Save new version")}</Button>
          {message && (
            <Toast message={message} error={message !== t("Saved")} />
          )}
        </form>
      )}
    </section>
  );
}
export default function Admin() {
  const { t } = useTranslation();
  const location = useLocation();
  const [tab, change] = useState<Tab>(
      location.state?.roster ? "Officers" : "Overview",
    ),
    [category, set] = useState("");
  const stats = useData<Stats>(
      "analytics/overview?category=" +
        encodeURIComponent(tab === "Overview" ? category : ""),
    ),
    registry = useData<Registry>("departments"),
    deliveries = useData<Delivery[]>("deliveries");
  const data = stats.data,
    policies = registry.data?.policies || [];
  const counts = data?.counts || [],
    active = counts.filter((c) => !finished(c.status)),
    resolved = counts.filter((c) => finished(c.status) && c.hours != null);
  const total = resolved.reduce((n, c) => n + c.total, 0);
  const mean = total
    ? (resolved.reduce((n, c) => n + c.total * c.hours, 0) / total).toFixed(1) +
      " " +
      t("h")
    : "—";
  return (
    <>
      <PageHeader title={t("Operations")} subtitle={t("Routine cases only")}>
        <Button onClick={() => change("Officers")}>
          <Users size={17} />
          {t("Manage roster")}
        </Button>
      </PageHeader>
      {stats.error ? (
        <ErrorState retry={stats.refetch} />
      ) : !data ? (
        <Skeleton />
      ) : (
        <div className="stats admin-stats">
          <StatCard
            title={t("Open cases")}
            value={active.reduce((n, c) => n + c.total, 0)}
            icon={FolderOpen}
          />
          <StatCard
            title={t("Overdue")}
            value={active.reduce((n, c) => n + c.overdue, 0)}
            icon={Clock3}
            tone="danger"
          />
          <StatCard
            title={t("High risk")}
            value={data.departments.reduce((n, d) => n + d.high_risk, 0)}
            icon={AlertTriangle}
            tone="warning"
          />
          <StatCard
            title={t("Mean resolution")}
            value={mean}
            icon={Hourglass}
            tone="info"
          />
          <StatCard
            title={t("Failed AI calls · 24 h")}
            value={data.provider_activity.reduce((n, p) => n + p.failures, 0)}
            icon={Activity}
            tone="neutral"
          />
        </div>
      )}
      <div className="tabbar" role="group" aria-label={t("Operations")}>
        {tabs.map((name) => (
          <button
            key={name}
            aria-pressed={name === tab}
            onClick={() => change(name)}
          >
            {t(name)}
          </button>
        ))}
      </div>
      {registry.error ? (
        <ErrorState retry={registry.refetch} />
      ) : !registry.data ? (
        <Skeleton />
      ) : (
        <>
          {tab === "Overview" && (
            <>
              <select
                className="filter"
                value={category}
                aria-label={t("Category")}
                onChange={(e) => set(e.target.value)}
              >
                <option value="">{t("All routine reports")}</option>
                {policies
                  .filter((p) => !p.restricted)
                  .map((p) => (
                    <option key={p.category} value={p.category}>
                      {p.title ? t(p.title) : plain(p.category)}
                    </option>
                  ))}
              </select>
              {data && (
                <>
                  {data.departments.some(
                    (d) => d.overdue > 0 || d.high_risk > 0,
                  ) && (
                    <section className="panel stack">
                      <h3>{t("Deadline & escalation alerts")}</h3>
                      {data.departments
                        .filter((d) => d.overdue > 0 || d.high_risk > 0)
                        .map((d) => (
                          <div className="row" key={d.department}>
                            <strong>{department(d.department)}</strong>
                            <span>
                              {t("Overdue")} {d.overdue} · {t("High risk")}{" "}
                              {d.high_risk}
                            </span>
                          </div>
                        ))}
                    </section>
                  )}
                  <Overview
                    data={data}
                    policies={policies}
                    change={change}
                    deliveries={deliveries.data?.length}
                  />
                </>
              )}
            </>
          )}
          {tab === "Duplicates & Hotspots" && (
            <>
              <select
                className="filter"
                value={category}
                aria-label={t("Category")}
                onChange={(e) => set(e.target.value)}
              >
                <option value="">
                  {t("All routine categories (shows cross-category causes)")}
                </option>
                {policies
                  .filter((p) => !p.restricted)
                  .map((p) => (
                    <option key={p.category} value={p.category}>
                      {p.title ? t(p.title) : plain(p.category)}
                    </option>
                  ))}
              </select>
              <DuplicateAndHotspots category={category} policies={policies} />
            </>
          )}
          {tab === "Categories & SLA" && (
            <Categories
              policies={policies}
              official={!!data?.catalog || policies.some((p) => !!p.title)}
            />
          )}
          {tab === "Officers" && <Roster registry={registry.data} />}
          {tab === "System" && data && (
            <div className="stack">
              <section className="panel stack">
                <h3>{t("AI calls · 24 h")}</h3>
                {!data.provider_activity.length && (
                  <EmptyState>{t("No recorded calls")}</EmptyState>
                )}
                {data.provider_activity.map((p) => (
                  <div className="row" key={p.provider}>
                    <strong>{plain(p.provider)}</strong>
                    <span>
                      {t("Attempts")} {p.attempts} · {t("Failures")}{" "}
                      {p.failures} · {t("Timeouts")} {p.timeouts}
                    </span>
                  </div>
                ))}
                {data.judge_trace && (
                  <a
                    href={data.judge_trace}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {t("Open reviewed synthetic trace")}
                  </a>
                )}
              </section>
              <section className="panel stack">
                <h3>{t("System")}</h3>
                {data.catalog ? (
                  <p>
                    {t("Catalog version")} · {data.catalog.revision} ·{" "}
                    {t("Categories")} {data.catalog.categories} ·{" "}
                    {t("Departments")} {data.catalog.departments} ·{" "}
                    {t("Historical references")} {data.catalog.records}
                  </p>
                ) : (
                  <p>{t("Local policies are active")}</p>
                )}
                {data.learning && (
                  <p>
                    {t("Citizen-confirmed examples")} · {t("Indexed")}{" "}
                    {data.learning.indexed} · {t("queued")}{" "}
                    {data.learning.pending} · {t("Failures")}{" "}
                    {data.learning.failed}
                  </p>
                )}
                <h4>{t("Processing attempts · 24 h")}</h4>
                {data.processing.map((p) => (
                  <p key={p.state}>
                    {plain(p.state)} · {p.attempts}
                  </p>
                ))}
                {!data.processing.length && <p>{t("No results")}</p>}
                {data.backlog.map((b) => (
                  <p key={b.kind}>
                    {plain(b.kind)} · {t("Pending")} {b.total}
                  </p>
                ))}
              </section>
              <section className="panel stack">
                <h3>{t("Simulated department deliveries")}</h3>
                {deliveries.error ? (
                  <ErrorState retry={deliveries.refetch} />
                ) : !deliveries.data ? (
                  <Skeleton />
                ) : (
                  <DataTable
                    rows={deliveries.data}
                    rowKey={(d) => d.id}
                    columns={[
                      {
                        name: "Department",
                        value: (d) => department(d.delivery.department),
                      },
                      { name: "Event", value: (d) => plain(d.delivery.kind) },
                      { name: "Status", value: (d) => plain(d.status) },
                      { name: "Attempts", value: (d) => d.attempts },
                    ]}
                  />
                )}
              </section>
            </div>
          )}
        </>
      )}
    </>
  );
}
