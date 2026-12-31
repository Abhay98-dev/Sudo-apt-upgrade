import type { PhotoVerification } from "../components/CaseParts";
import type { Policy } from "../components/PolicyDetails";
import { createClient } from "@supabase/supabase-js";
import { QueryClient, useQuery } from "@tanstack/react-query";
import i18n from "i18next";
// The language a consent notice was shown in; the consent record keeps it.
export const tongue = () =>
  ["hi", "mr"].includes(i18n.language) ? i18n.language : "en";
export const cache = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: true } },
});
const env = import.meta.env;
export const auth =
  env.VITE_SUPABASE_URL && env.VITE_SUPABASE_PUBLIC_KEY
    ? createClient(env.VITE_SUPABASE_URL, env.VITE_SUPABASE_PUBLIC_KEY).auth
    : null;
export type Actor = {
  roster?: {
    department: string;
    available: boolean;
    workload: number;
    capacity: number;
  } | null;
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
  human_intervention_required: boolean;
  deadlines: {
    reason: string;
    prior_level: number;
    level: number;
    prior_due: string | null;
    due: string | null;
    created: string;
    intervention: boolean;
  }[];
  silence?: {
    kind: string;
    since: string;
    reminders: number;
    limit: number;
    flagged: boolean;
  } | null;
  policy?: Policy;
  service_correction?: { code: string; title: string };
  work?: { rationale?: string; refs?: string[]; delivery?: string };
  extracted?: {
    language?: string;
    method?: string;
    sentiment?: string;
    confidence?: number;
    category?: string;
    taluka?: string;
    severity?: string;
    urgency?: string;
    affected?: number;
    missing: string[];
    identity_hidden: boolean;
    conflict: boolean;
  };
  language: string;
  resolved?: string | null;
  original_text: string;
  version: number;
  officer?: string;
  incident?: string;
  evidence_checks?: {
    attachment: string;
    before_id: string | null;
    version: number;
    report: PhotoVerification;
    created: string;
    note: string;
    decision: "approved" | "rejected" | null;
    reason: string | null;
  }[];
  attachments: { id: string; mime: string }[];
  location?: { latitude: number; longitude: number; address: string };
  history: { status: string; created: string; note: string }[];
  estimate?: {
    samples: number;
    elapsed_hours?: number;
    remaining_sla_hours?: number;
    remaining_work_high?: number;
    overrun_high?: number;
    risk: string;
    synthetic: boolean;
    low: number;
    high: number;
    load: number;
  };
  audit?: {
    event: string;
    created: string;
    actor_type: string;
    actor: string;
    timestamp: string;
    model?: string | null;
    confidence?: number | null;
    reasoning?: string | null;
    details: {
      reason?: string;
      outcome?: string;
      trace?: string;
      category?: string;
      policy?: number;
      threshold?: number;
      refs?: string[];
      confidence_basis?: string;
      embedding_model?: string;
    };
  }[];
};
export type Registry = {
  policies: {
    title?: string;
    default_priority?: string;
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
    tier?: number;
    department: string;
    uid: string;
    workload: number;
    capacity: number;
    available: boolean;
    restricted: boolean;
  }[];
};
export type Notice = {
  simulated?: {
    email_subject?: string;
    email_body?: string;
    whatsapp_body?: string;
    email_receipt?: string;
    whatsapp_receipt?: string;
    email: string;
    WhatsApp: string;
    template: string;
  };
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
  case_version: number;
  proposal?: {
    policy_version: number;
    incident?: string;
    category: string;
    priority: string;
    officer: string;
  };
  evidence: {
    priority?: string;
    category?: string;
    policy?: number;
    recommendation?: string;
    department?: string;
    confidence?: number;
    score?: { ai: number; agree: number; of: number; total: number } | null;
    decision?: string;
    summary?: string;
    candidates?: Match[];
    history?: {
      id: string;
      outcome: string;
      similarity: number;
      hours: number;
      department?: string;
    }[];
    references?: { content: string; version: number }[];
  };
};
class Unavailable extends Error {}
// Activating a policy rechecks every open report in one transaction.
const LIMITS: Record<string, number> = {
  drafts: 85000,
  "admin/policy-updates": 120000,
};
// Photos and voice need longer on a slow connection.
const UPLOAD_LIMIT = 90000;
// The service answered and said no. Any other failure leaves the outcome unknown.
export class Refused extends Error {}
// No complete answer arrived, so the service may still be working on the request.
export const unanswered = (e: unknown) =>
  e instanceof TypeError ||
  e instanceof DOMException ||
  e instanceof SyntaxError;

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
      signal: AbortSignal.timeout(
        file ? UPLOAD_LIMIT : body ? (LIMITS[path] ?? 25000) : 25000,
      ),
    },
  );
  if (res.status === 401) {
    cache.clear();
    await auth.signOut({ scope: "local" });
  }
  const json = await res.json();
  if (res.status === 503)
    throw new Unavailable(json.error?.message || "Service unavailable");
  if (!res.ok) {
    const unknown = [401, 408, 429].includes(res.status) || res.status > 499;
    throw new (unknown ? Error : Refused)(
      json.error?.message || "Request failed",
    );
  }
  return json;
}
export function useData<T>(path: string, enabled = true) {
  // Keep the active case fresh without polling all support data in lockstep.
  const interval =
    path === "catalog" || path === "me"
      ? 60000
      : path === "departments" || path.includes("/candidates?")
        ? 31000
        : path.startsWith("notifications")
          ? 17000
          : 10000;
  return useQuery({
    queryKey: [path === "notifications?offset=0" ? "notifications" : path],
    queryFn: () => api<T>(path),
    enabled,
    staleTime: 3000,
    refetchOnMount: path === "notifications?offset=0" ? "always" : true,
    refetchInterval: interval,
    // Only idempotent reads use this hook. Never replay a write on 503.
    retry: (count, error) => count === 0 && error instanceof Unavailable,
    retryDelay: () => 2000 + Math.random() * 1000,
  });
}
export async function upload(file: Blob, consent = false) {
  const { id } = await api<{ id: string }>("uploads/sign", {
    mime: file.type.split(";")[0],
    size: file.size,
    consent,
    language: tongue(),
  });
  await api("uploads/" + id, file);
  return id;
}

// Extension 03. One linked task of a report, as the task endpoints return it.
export type TaskPerson = {
  level: string;
  you: boolean;
  email?: string;
  department?: string;
} | null;
export type Task = {
  id: string;
  gid: string;
  title: string;
  note: string;
  department: string;
  status: string;
  required: boolean;
  deadline: string;
  overdue: boolean;
  completed: string | null;
  owner: TaskPerson;
  can_start: boolean;
  waiting_on: { id: string; title: string }[];
  needs: { id: string; title: string }[];
  transfer_count: number;
  loop_stopped: boolean;
  responsible: TaskPerson;
  transfers: {
    from_department: string;
    to_department: string;
    loop_stopped: boolean;
    created: string;
    reason?: string;
    by?: TaskPerson;
  }[];
  actions: string[];
  case?: {
    tracking_id: string;
    category: string;
    status: string;
    open: boolean;
  };
};
export type TaskBoard = {
  tasks: Task[];
  departments: string[];
  open_required?: number;
  can_add?: boolean;
};
