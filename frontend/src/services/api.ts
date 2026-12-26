import { createClient } from "@supabase/supabase-js";
import { QueryClient, useQuery } from "@tanstack/react-query";
export const cache = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: true } },
});
const env = import.meta.env;
export const auth =
  env.VITE_SUPABASE_URL && env.VITE_SUPABASE_PUBLIC_KEY
    ? createClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_PUBLIC_KEY).auth
    : null;
export type Actor = {
  role: "citizen" | "admin" | "officer" | "reviewer";
  uid: string;
  restricted: boolean;
};
export type Case = {
  id: string;
  tracking_id: string;
  status: string;
  processing_status: string;
  category: string | null;
  created: string;
  priority: string | null;
  restricted: boolean;
  level: number;
  due: string | null;
};
export type Detail = Case & {
  original_text: string;
  version: number;
  officer?: string;
  incident?: string;
  attachments: { id: string; mime: string }[];
  location?: { latitude: number; longitude: number; address: string };
  history: { status: string; created: string; note: string }[];
  estimate?: {
    samples: number;
    risk: string;
    synthetic: boolean;
    low: number;
    high: number;
    load: number;
  };
  audit?: { event: string; created: string }[];
};
export type Registry = {
  policies: {
    category: string;
    department: string;
    version: number;
    hours: number;
    active: boolean;
    review: boolean;
    restricted: boolean;
    radius: number;
  }[];
  officers: {
    department: string;
    uid: string;
    workload: number;
    capacity: number;
    available: boolean;
    restricted: boolean;
  }[];
};
export type Notice = {
  event: string;
  created: string;
  gid: string;
  seen: boolean;
  message: string;
  unread: number;
};
export type Match = {
  id: string;
  distance: number;
  score: number;
  similarity: number | null;
  asset?: string;
};
export type Review = {
  id: string;
  gid: string;
  version: number;
  tracking_id: string;
  reason: string;
  proposal?: { category: string; priority: string; officer: string };
  evidence: {
    summary?: string;
    candidates?: Match[];
    history?: { id: string; outcome: string; similarity: number }[];
    references?: { content: string; version: number }[];
  };
};
export async function api<T>(
  path: string,
  body?: unknown,
  key?: string,
): Promise<T> {
  if (!auth) throw Error("Supabase is not configured");
  const { data } = await auth.getSession();
  if (!data.session) throw Error("Sign in again");
  const file = body instanceof Blob;
  const res = await fetch(
    (env.VITE_API_URL || "http://localhost:8000") + "/api/v1/" + path,
    {
      method: file ? "PUT" : body ? "POST" : "GET",
      headers: {
        Authorization: "Bearer " + data.session.access_token,
        ...(key ? { "Idempotency-Key": key } : {}),
        "Content-Type": file ? "application/octet-stream" : "application/json",
      },
      body: file ? body : body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(25000),
    },
  );
  if (res.status === 401) {
    cache.clear();
    await auth.signOut({ scope: "local" });
  }
  const json = await res.json();
  if (!res.ok) throw Error(json.error?.message || "Request failed");
  return json;
}
export function useData<T>(path: string, enabled = true) {
  return useQuery({
    queryKey: [path],
    queryFn: () => api<T>(path),
    enabled,
    refetchInterval: 10000,
  });
}
export async function upload(file: Blob, consent = false) {
  const { id } = await api<{ id: string }>("uploads/sign", {
    mime: file.type.split(";")[0],
    size: file.size,
    consent,
  });
  await api("uploads/" + id, file);
  return id;
}
export const date = (timestamp: string) =>
  new Date(timestamp).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
export const label = (value: string) =>
  value.replaceAll("_", " ").toLowerCase();
