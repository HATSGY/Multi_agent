export type Fields = Record<string, string | null>;
export type Dataset = { id: number; rows: number; columns: string[]; mapping: Fields;
  preview: Record<string, unknown>[] };
export type RunSummary = { id: number; question: string; status: string; error: string;
  tokens: number; created_at: string };
export type Run = RunSummary & {
  cost: number | null;
  decision: "pending" | "approved" | "rejected" | "not_required";
  decision_comment: string;
  steps: { agent: string; status: string; seconds: number; error: string; tokens: number;
    detail: string }[];
  result: null | {
    report: string; approved: boolean; review: string; mode: string;
    facts: Record<string, { label: string; value: string }>;
    recommendations?: { problem: string; action: string; evidence: string[]; impact: string;
      priority: string; confidence: string; confidence_basis: string; expected_outcome: string;
      risks: string[]; verification: string; sources: string[] }[];
    sources?: { fact_id: string; url: string; title: string; domain: string;
      published: string | null; retrieved: string; relevance: string }[];
    research_note?: string;
    // older saved runs have none of the optional fields
    quality?: null | { score: number; penalties: Record<string, number> };
    customers?: null | { month: string; top_fifth_share: number | null;
      segments: { segment: string; customers: number; revenue: number }[] };
    anomalies: { segment: string; severity: string; reason: string; score: number }[];
    analytics: { trend: string; seasonality: string;
      year_on_year?: null | { compared_with: string; change: number; pct: number | null };
      change_point?: null | { month: string; pct: number };
      monthly?: { month: string; revenue: number; profit?: number }[];
      forecast: null | { next: number; model: string };
      regions: { region: string; revenue: number; change: number }[] };
  };
};

export type Metrics = { runs: number; succeeded: number; tokens: number; cost: number | null;
  agents: { agent: string; calls: number; failed: number; avg_seconds: number; tokens: number }[] };

export type Role = "viewer" | "analyst" | "admin";
export type Member = { id: number; username: string; role: Role; active: boolean };
export type Me = Member & { organisation: string };
export type StoredFile = { id: number; filename: string; created_at: string };

export const token = {
  get: () => sessionStorage.getItem("token"),
  set: (t: string) => sessionStorage.setItem("token", t),
  clear: () => sessionStorage.removeItem("token"),
};

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const saved = token.get();
  if (saved) headers.set("Authorization", `Bearer ${saved}`);
  if (typeof init.body === "string") headers.set("Content-Type", "application/json");
  const res = await fetch(`/api/v1${path}`, { ...init, headers });
  const data = await res.json().catch(() => null);
  if (res.status === 401 && saved) {
    token.clear();
    location.reload();
  }
  if (!res.ok) {
    const d = data?.detail;
    throw new Error(Array.isArray(d) ? d[0].msg : d ?? `Request failed (${res.status}). Is the API running?`);
  }
  return data as T;
}

export async function downloadFile(path: string, filename: string) {
  const res = await fetch(`/api/v1${path}`, { headers: { Authorization: `Bearer ${token.get()}` } });
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(await res.blob());
  link.download = filename;
  link.click();
  URL.revokeObjectURL(link.href);
}
