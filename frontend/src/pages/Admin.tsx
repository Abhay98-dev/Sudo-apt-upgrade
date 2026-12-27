import { useState, type FormEvent } from "react";
import { MapContainer, TileLayer, CircleMarker } from "react-leaflet";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import { api, cache, useData, type Registry } from "../services/api";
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
export default function Admin() {
  const [msg, show] = useState(""),
    [category, set] = useState("");
  const { data, error } = useData<Stats>(
    "analytics/overview?category=" + category,
  );
  const deliveries = useData<
    {
      id: string;
      status: string;
      attempts: number;
      delivery: { kind: string; department: string };
    }[]
  >("deliveries");
  const registry = useData<Registry>("departments");
  async function save(e: FormEvent<HTMLFormElement>, path: string) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    try {
      await api("admin/" + path, {
        ...Object.fromEntries(form),
        ...(path === "policies"
          ? {
              restricted: form.has("restricted"),
              review: form.has("review"),
              active: form.has("active"),
            }
          : { available: form.has("available") }),
      });
      show("Saved");
      cache.invalidateQueries();
    } catch (e) {
      show(String(e));
    }
  }
  return (
    <>
      <h2>Operations</h2>
      {data && (
        <section className="panel">
          <h3>Background AI calls over 24 hours</h3>
          <p className="muted">
            Each attempt is counted separately. A fallback can finish a case
            after a primary provider times out.
          </p>
          {data.provider_activity.length ? (
            data.provider_activity.map((r) => (
              <div key={r.provider} className="provider-row">
                <strong>{r.provider}</strong>
                <span>
                  {r.attempts - r.failures} / {r.attempts} succeeded
                </span>
                <span className={r.failures ? "badge warn" : "badge"}>
                  {r.failures} failed
                  {r.timeouts > 0 && " · " + r.timeouts + " timed out"}
                </span>
              </div>
            ))
          ) : (
            <p>No recorded calls for routine cases</p>
          )}
          {data.judge_trace && (
            <a
              href={data.judge_trace}
              target="_blank"
              referrerPolicy="no-referrer"
              rel="noopener noreferrer"
            >
              Open reviewed synthetic trace
            </a>
          )}
        </section>
      )}
      {data && !data.catalog && (
        <p className="hint warn">
          Local policies are active. The official grievance catalog has not been
          imported.
        </p>
      )}
      {data?.catalog && (
        <section className="panel">
          <strong>Active catalog · {data.catalog.revision}</strong>
          <p>
            {data.catalog.categories} categories · {data.catalog.departments}{" "}
            departments · {data.catalog.records} historical records
          </p>
          <p>
            {data.learning && (
              <>
                Citizen-confirmed examples · {data.learning.indexed} indexed ·{" "}
                {data.learning.pending} queued · {data.learning.failed} failed
                <br />
              </>
            )}
            Routine processing attempts over 24 hours ·{" "}
            {data.processing
              .map((x) => x.state + " " + x.attempts)
              .join(" · ") || "None"}
          </p>
        </section>
      )}
      <section className="panel stack">
        <select
          aria-label="Filter category"
          value={category}
          onChange={(e) => set(e.target.value)}
        >
          <option value="">All routine reports</option>
          {registry.data?.policies
            .filter((p) => !p.restricted)
            .map((p) => (
              <option key={p.category}>{p.category}</option>
            ))}
        </select>
        {error?.message ||
          (!data ? (
            "Loading…"
          ) : data.counts.length ? (
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={data.counts}>
                <XAxis dataKey="status" fontSize={10} />
                <YAxis allowDecimals={false} />
                <Tooltip />
                <Bar dataKey="total" fill="#126c57" />
                <Bar dataKey="overdue" fill="#ce6c2c" />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            "No cases in this selection"
          ))}
        {data?.counts.map(
          (c) =>
            c.hours && (
              <p key={c.status}>
                {c.status} · mean resolution {c.hours} h
              </p>
            ),
        )}
        {data?.backlog.map((b) => (
          <p key={b.kind}>
            {b.kind} · {b.total} pending
          </p>
        ))}
        {data?.recurring.map((r, i) => (
          <p key={i}>
            {r.category} · {r.total} incidents in one area over 30 days. Inspect
            for repeat failures before scheduling maintenance.
          </p>
        ))}
        <h3>Department capacity</h3>
        {data?.departments.map((d) => (
          <p key={d.department}>
            <strong>{d.department}</strong> · {d.reports} reports · {d.jobs}/
            {d.capacity} jobs · {d.overdue} overdue · {d.high_risk} high risk{" "}
            {d.max_overrun != null &&
              " · Upper delay estimate " + d.max_overrun + " h"}
            {d.breach_percent != null &&
              " · Previously resolved late " + d.breach_percent + "%"}
            {d.jobs > 0 && d.jobs >= d.capacity && " · Capacity reached"}
          </p>
        ))}
        <h4>Officer workload</h4>
        {data?.officers.length === 0 && (
          <p>No routine officers on the roster.</p>
        )}
        {data?.officers.map((o) => (
          <p key={o.uid}>
            {o.workload >= o.capacity ? "At capacity · " : ""}
            {o.department} · {o.uid} · {o.workload}/{o.capacity}
          </p>
        ))}
        {!!data?.points.length && (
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
      </section>
      <form className="panel stack" onSubmit={(e) => save(e, "policies")}>
        <h3>Category, department & SLA</h3>
        {registry.data?.policies.map((p) => (
          <small key={p.category}>
            {p.category} · {p.department} · v{p.version} · {p.hours} h ·{" "}
            {p.radius} m · {p.active ? "active" : "disabled"}
          </small>
        ))}
        {registry.data?.policies.some((p) => p.title) ? (
          <p>Official policies are managed by catalog import.</p>
        ) : (
          <>
            <input required name="category" placeholder="CATEGORY_CODE" />
            <input required name="department" placeholder="Department" />
            <label>
              Radius (metres)
              <input name="radius" type="number" defaultValue="0" />
            </label>
            <label>
              Medium priority hours
              <input name="hours" type="number" defaultValue="48" />
            </label>
            {["review", "restricted", "active"].map((k) => (
              <label key={k}>
                <input
                  type="checkbox"
                  name={k}
                  defaultChecked={k !== "restricted"}
                />{" "}
                {k}
              </label>
            ))}
            <Button>Save new version</Button>
          </>
        )}
      </form>
      <section className="panel">
        <h3>Simulated department deliveries</h3>
        {deliveries.data?.map((d) => (
          <p key={d.id}>
            {d.delivery.department} · {d.delivery.kind} · {d.status} · attempts{" "}
            {d.attempts}
          </p>
        ))}
      </section>
      {msg && <p role="status">{msg}</p>}
      <form className="panel stack" onSubmit={(e) => save(e, "officers")}>
        <h3>Officer roster</h3>
        <input name="uid" required placeholder="Officer UUID" />
        <label>
          Department
          <select required name="department" defaultValue="">
            <option value="" disabled>
              Select department
            </option>
            {[
              ...new Set(
                registry.data?.policies
                  .filter((p) => p.active)
                  .map((p) => p.department),
              ),
            ]
              .sort()
              .map((d) => (
                <option key={d}>{d}</option>
              ))}
          </select>
        </label>
        <label>
          Maximum active assignments
          <input
            type="number"
            min={1}
            max={500}
            name="capacity"
            required
            placeholder="Capacity"
          />
        </label>
        <label>
          <input name="available" type="checkbox" defaultChecked /> Available
        </label>
        <Button>Update roster</Button>
      </form>
    </>
  );
}
