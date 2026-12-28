import type {
  BriefingResponse,
  EvidenceResponse,
  HealthResponse,
  MethodologyResponse,
  MirrorResponse,
  OverviewResponse,
  RefreshJob,
  TradeResponse,
} from "../types";

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const err = (await res.json()) as { detail?: string };
      if (err?.detail) detail = err.detail;
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => fetchJson<HealthResponse>("/api/health"),
  overview: (hs6 = "") => fetchJson<OverviewResponse>(hs6 ? "/api/overview?hs6=" + encodeURIComponent(hs6) : "/api/overview"),
  trade: (params: URLSearchParams) => fetchJson<TradeResponse>(`/api/trade?${params.toString()}`),
  mirror: (params?: { discrepancy_only?: boolean; period?: string; search?: string }) => {
    const sp = new URLSearchParams();
    if (params?.discrepancy_only) sp.set("discrepancy_only", "true");
    if (params?.period) sp.set("period", params.period);
    if (params?.search) sp.set("search", params.search);
    const qs = sp.toString();
    return fetchJson<MirrorResponse>(`/api/mirror${qs ? `?${qs}` : ""}`);
  },
  evidence: () => fetchJson<EvidenceResponse>("/api/evidence"),
  methodology: () => fetchJson<MethodologyResponse>("/api/methodology"),
  briefing: () => fetchJson<BriefingResponse>("/api/briefing"),
  geoWorld: () => fetchJson<Record<string, unknown>>("/api/geo/world"),
  operatorSnapshots: () =>
    fetchJson<{
      last_good_snapshot_id: string | null;
      snapshots: Array<Record<string, unknown>>;
      count: number;
      disk_usage_bytes: number;
      disk_warning_cap_gb: number;
      disk_warning: boolean;
    }>("/api/operator/snapshots"),
  operatorQuarantine: () =>
    fetchJson<{
      quarantine_queue: Array<Record<string, unknown>>;
      validation_issues: Array<Record<string, unknown>>;
      quarantine_count: number;
      issues_count: number;
    }>("/api/operator/quarantine"),
  operatorAudit: () =>
    fetchJson<{
      entries: Array<Record<string, unknown>>;
      total_entries: number;
      integrity: { valid: boolean; checked_count: number; errors: string[] };
    }>("/api/operator/audit"),
  operatorSources: () =>
    fetchJson<{
      gate_1_approved: boolean;
      live_ingestion_enabled: boolean;
      total_count: number;
      blocked_count: number;
      sources: Array<{
        source_id: string;
        module: string;
        authority_tier: number | null;
        status: string;
        publisher: string;
        rights_decision: string;
        api_key_requirements?: string;
        is_stale?: boolean;
      }>;
    }>("/api/operator/sources"),
  triggerRefresh: (syntheticFixtures: boolean) =>
    fetchJson<{ accepted: boolean; job_id: string; status: string; is_synthetic: boolean }>(
      "/api/operator/refresh",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ synthetic_fixtures: syntheticFixtures }),
      }
    ),
  pollRefresh: (jobId: string) => fetchJson<RefreshJob>(`/api/operator/refresh/${jobId}`),
};
