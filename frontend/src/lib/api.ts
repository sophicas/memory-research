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
  overview: (hs6 = "", period = "") => {
    const sp = new URLSearchParams();
    if (hs6) sp.set("hs6", hs6);
    if (period) sp.set("period", period);
    const qs = sp.toString();
    return fetchJson<OverviewResponse>(`/api/overview${qs ? `?${qs}` : ""}`);
  },
  overviewHistory: (hs6 = "", dateFrom = "", dateTo = "", counting = "routes") => {
    const sp = new URLSearchParams();
    if (hs6) sp.set("hs6", hs6);
    if (dateFrom) sp.set("date_from", dateFrom);
    if (dateTo) sp.set("date_to", dateTo);
    sp.set("compact", "true");
    sp.set("leaders_only", "true");
    sp.set("counting", counting);
    const qs = sp.toString();
    return fetchJson<OverviewResponse>(`/api/overview/history${qs ? `?${qs}` : ""}`);
  },
  trade: (params: URLSearchParams) => fetchJson<TradeResponse>(`/api/trade/history?${params.toString()}`),
  mirror: (params?: { discrepancy_only?: boolean; period?: string; search?: string; page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    if (params?.discrepancy_only) sp.set("discrepancy_only", "true");
    if (params?.period) sp.set("period", params.period);
    if (params?.search) sp.set("search", params.search);
    if (params?.page) sp.set("page", String(params.page));
    if (params?.page_size) sp.set("page_size", String(params.page_size));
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
  exportCsvUrl: (params: URLSearchParams, bom = true) => {
    const sp = new URLSearchParams(params.toString());
    sp.set("bom", bom ? "true" : "false");
    sp.set("include_caveats_header", "true");
    sp.delete("page");
    sp.delete("page_size");
    sp.delete("sort_by");
    sp.delete("sort_dir");
    return `/api/exports/csv?${sp.toString()}`;
  },
  exportJsonUrl: (params: URLSearchParams) => {
    const sp = new URLSearchParams(params.toString());
    sp.delete("page");
    sp.delete("page_size");
    sp.delete("sort_by");
    sp.delete("sort_dir");
    return `/api/exports/json?${sp.toString()}`;
  },
  operatorSources: () =>
    fetchJson<{
      gate_1_approved: boolean;
      live_ingestion_enabled: boolean;
      refresh_available: boolean;
      total_count: number;
      blocked_count: number;
      active_snapshot?: {
        snapshot_id: string | null;
        created_ts?: string;
        data_label?: string;
        software_version?: string;
        schema_version?: string;
        methodology_version?: string;
        calculation_version?: string;
        taxonomy_version?: string;
        geo_map_version?: string;
        row_counts?: Record<string, number>;
        coverage_summary?: Record<string, unknown>;
        validation_summary?: Record<string, unknown>;
        warnings?: string[];
      };
      sources: Array<{
        source_id: string;
        module: string;
        authority_tier: number | null;
        status: string;
        publisher: string;
        rights_decision: string;
        api_key_requirements?: string;
        last_review_date?: string;
        expected_lag_days?: number;
        last_vintage?: string | null;
        row_count?: number;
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
