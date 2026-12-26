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
        {data?.officers.map((o) => (
          <p key={o.uid}>
            {o.department} · {o.uid.slice(0, 8)} · {o.workload}/{o.capacity}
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
      </form>
      {msg && <p role="status">{msg}</p>}
      <form className="panel stack" onSubmit={(e) => save(e, "officers")}>
        <h3>Officer roster</h3>
        <input name="uid" required placeholder="Officer UUID" />
        <input name="department" required placeholder="Department" />
        <input type="number" name="capacity" required placeholder="Capacity" />
        <label>
          <input name="available" type="checkbox" defaultChecked /> Available
        </label>
        <Button>Update roster</Button>
      </form>
    </>
  );
}
