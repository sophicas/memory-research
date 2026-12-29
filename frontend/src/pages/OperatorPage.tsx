import { useI18n } from "../i18n";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, Lock, Play, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { fmtBytes, fmtCompactUtc } from "../lib/format";
import { StatusBadge } from "../components/StatusBadge";
import type { RefreshJob } from "../types";

export function OperatorPage({ onSnapshotUpdated }: { onSnapshotUpdated?: () => void }) {
  const { chinese } = useI18n();
  const [snapshots, setSnapshots] = useState<{
    last_good_snapshot_id: string | null;
    snapshots: Array<Record<string, unknown>>;
    disk_usage_bytes: number;
    disk_warning_cap_gb: number;
    disk_warning: boolean;
  } | null>(null);
  const [quarantine, setQuarantine] = useState<{
    quarantine_queue: Array<Record<string, unknown>>;
    validation_issues: Array<Record<string, unknown>>;
    quarantine_count: number;
    issues_count: number;
  } | null>(null);
  const [audit, setAudit] = useState<{
    entries: Array<Record<string, unknown>>;
    total_entries: number;
    integrity: { valid: boolean; checked_count: number; errors: string[] };
  } | null>(null);
  const [sources, setSources] = useState<{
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
  } | null>(null);

  const [activeJob, setActiveJob] = useState<RefreshJob | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);

  const loadAll = useCallback(() => {
    void api.operatorSnapshots().then(setSnapshots);
    void api.operatorQuarantine().then(setQuarantine);
    void api.operatorAudit().then(setAudit);
    void api.operatorSources().then(setSources);
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!activeJob || activeJob.status === "succeeded" || activeJob.status === "failed") {
      return;
    }
    const timer = window.setInterval(() => {
      api
        .pollRefresh(activeJob.job_id)
        .then((updated) => {
          setActiveJob(updated);
          if (updated.status === "succeeded" || updated.status === "failed") {
            loadAll();
            onSnapshotUpdated?.();
          }
        })
        .catch((err) => setRefreshError(err instanceof Error ? err.message : "Poll error"));
    }, 350);
    return () => window.clearInterval(timer);
  }, [activeJob, loadAll, onSnapshotUpdated]);

  const startSyntheticRefresh = async () => {
    setRefreshError(null);
    try {
      const started = await api.triggerRefresh(true);
      const initial = await api.pollRefresh(started.job_id);
      setActiveJob(initial);
    } catch (err) {
      setRefreshError(err instanceof Error ? err.message : "Failed to start refresh");
    }
  };

  return (
    <div className="space-y-6">
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {chinese ? "流水线运维与审计" : "Pipeline Operations & Audit"}
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">{chinese ? "操作台" : <>Operator Console</>}</h1>
          <p className="text-xs text-[#486581] mt-1">
            {chinese
              ? "快照管理、13 步异步刷新、隔离队列、哈希链审计日志与数据源状态矩阵"
              : "Snapshots, 13-step async refresh, quarantine queue, hash-chained audit log & source status matrix"}
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-3 py-1.5 text-xs text-[#132a42] hover:bg-[#f7f8fa]"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          {chinese ? "重新加载状态" : "Reload Status"}
        </button>
      </div>

      {/* Refresh Trigger Card */}
      <section className="rounded-sm border border-[#dde2e8] bg-white p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-editorial text-base text-[#051c2c]">
              13-Step Async Refresh Orchestrator
            </h2>
            <p className="text-xs text-[#64748b] mt-0.5">
              Safe offline demo refresh uses SYNTHETIC fixtures. Live API ingestion is gated by Gate 1.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void startSyntheticRefresh()}
              disabled={activeJob?.status === "running" || activeJob?.status === "queued"}
              className="inline-flex items-center gap-1.5 rounded-sm bg-[#051c2c] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#132a42] disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              Run Synthetic Demo Refresh
            </button>
            <button
              type="button"
              disabled
              title="Blocked by Gate 1: set gate_1_approved=true and live_ingestion_enabled=true in config/app.yaml after maintainer sign-off."
              className="inline-flex items-center gap-1.5 rounded-sm border border-[#dde2e8] bg-[#f4f6f8] px-3.5 py-2 text-xs font-medium text-[#64748b] cursor-not-allowed"
            >
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
              Live Refresh (Gate 1 Closed)
            </button>
          </div>
        </div>

        {refreshError && (
          <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-2.5 text-xs text-[#b42318]">
            {refreshError}
          </div>
        )}

        {activeJob && (
          <div className="rounded-sm border border-[#dde2e8] bg-[#f7f8fa] p-3.5 space-y-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="code-mono font-semibold text-[#051c2c]">{activeJob.job_id}</span>
                <StatusBadge status={activeJob.status} />
                {activeJob.is_synthetic && <StatusBadge status="synthetic" />}
              </div>
              <span className="tabular-nums font-semibold text-[#051c2c]">
                {activeJob.progress_pct.toFixed(1)}% ({activeJob.current_step_index}/13)
              </span>
            </div>
            <div className="w-full h-1.5 rounded-sm bg-[#dde2e8] overflow-hidden">
              <div
                className="h-full bg-[#2251ff] transition-all duration-300"
                style={{ width: `${activeJob.progress_pct}%` }}
              />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-1.5">
              {activeJob.steps.map((s) => (
                <div
                  key={s.index}
                  className={`rounded-sm border px-2 py-1 text-[10px] code-mono truncate ${
                    s.status === "succeeded"
                      ? "border-[#b8dcd8] bg-[#f0f7f6] text-[#0f766e]"
                      : s.status === "running"
                      ? "border-[#2251ff] bg-white text-[#2251ff]"
                      : s.status === "failed"
                      ? "border-[#f3c6c2] bg-[#fef3f2] text-[#b42318]"
                      : "border-[#dde2e8] bg-white text-[#64748b]"
                  }`}
                >
                  {s.index}. {s.name}
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Snapshots & Audit Integrity Row */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
          <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex items-center justify-between gap-2">
            <h2 className="font-editorial text-sm text-[#051c2c] flex items-center gap-2">
              <Database className="h-4 w-4 text-[#334e68]" aria-hidden="true" />
              Retained Snapshots ({snapshots?.snapshots.length ?? 0})
            </h2>
            <span className="code-mono text-[10px] text-[#64748b] tabular-nums">
              Disk: {fmtBytes(snapshots?.disk_usage_bytes ?? 0)} / {snapshots?.disk_warning_cap_gb ?? 10} GB
            </span>
          </div>
          <div className="overflow-x-auto max-h-[280px]">
            <table className="w-full text-[11px] border-collapse">
              <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
                <tr>
                  <th className="px-2.5 py-1.5 text-left font-semibold">Snapshot ID</th>
                  <th className="px-2.5 py-1.5 text-left font-semibold">Label</th>
                  <th className="px-2.5 py-1.5 text-left font-semibold whitespace-nowrap">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#edf0f4]">
                {(snapshots?.snapshots ?? []).map((snap) => {
                  const sid = String(snap.snapshot_id ?? "");
                  const isLastGood = sid === snapshots?.last_good_snapshot_id;
                  return (
                    <tr key={sid} className={isLastGood ? "bg-[#f0f7f6]/60" : ""}>
                      <td className="px-2.5 py-1.5 code-mono font-medium text-[#051c2c]">
                        {sid}
                        {isLastGood && (
                          <span className="ml-1.5 inline-flex items-center gap-0.5 rounded-sm bg-[#f0f7f6] border border-[#b8dcd8] px-1 py-0.2 text-[9px] text-[#0f766e] font-semibold">
                            <CheckCircle2 className="h-2.5 w-2.5" /> last_good
                          </span>
                        )}
                      </td>
                      <td className="px-2.5 py-1.5">
                        <StatusBadge status={String(snap.data_label ?? "NO_SNAPSHOT")} />
                      </td>
                      <td className="px-2.5 py-1.5 code-mono text-[#64748b] whitespace-nowrap">
                        {fmtCompactUtc(snap.created_ts)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
          <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex items-center justify-between gap-2">
            <h2 className="font-editorial text-sm text-[#051c2c] flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#0f766e]" aria-hidden="true" />
              Hash-Chained Audit Log ({audit?.total_entries ?? 0})
            </h2>
            {audit && (
              <StatusBadge status={audit.integrity.valid ? "approved" : "error"} />
            )}
          </div>
          <div className="overflow-x-auto max-h-[280px]">
            <table className="w-full text-[11px] border-collapse">
              <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
                <tr>
                  <th className="px-2 py-1.5 text-left font-semibold">Event</th>
                  <th className="px-2 py-1.5 text-left font-semibold">Actor</th>
                  <th className="px-2 py-1.5 text-left font-semibold">Entity</th>
                  <th className="px-2 py-1.5 text-left font-semibold whitespace-nowrap">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#edf0f4]">
                {(audit?.entries ?? []).map((e, idx) => (
                  <tr key={idx} className="hover:bg-[#f7f8fa]">
                    <td className="px-2 py-1.5 code-mono font-medium text-[#051c2c]">
                      {String(e.event_type ?? "—")}
                    </td>
                    <td className="px-2 py-1.5 text-[#486581]">{String(e.actor ?? "—")}</td>
                    <td className="px-2 py-1.5 code-mono text-[#334e68] break-all">
                      {String(e.entity_id ?? "—")}
                    </td>
                    <td className="px-2 py-1.5 code-mono text-[#64748b] whitespace-nowrap">
                      {fmtCompactUtc(e.timestamp_utc ?? e.ts_utc)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Quarantine Queue */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex items-center justify-between">
          <h2 className="font-editorial text-base text-[#051c2c]">
            Quarantine Queue ({quarantine?.quarantine_count ?? 0}) &amp; Validation Issues (
            {quarantine?.issues_count ?? 0})
          </h2>
        </div>
        <div className="overflow-x-auto max-h-[260px]">
          {(quarantine?.quarantine_queue.length ?? 0) === 0 &&
          (quarantine?.validation_issues.length ?? 0) === 0 ? (
            <div className="px-4 py-6 text-center text-xs text-[#64748b]">
              Quarantine queue and validation issues are empty.
            </div>
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold">Rule</th>
                  <th className="px-3 py-2 text-left font-semibold">Severity</th>
                  <th className="px-3 py-2 text-left font-semibold">Source</th>
                  <th className="px-3 py-2 text-left font-semibold">Message</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#edf0f4]">
                {[...(quarantine?.quarantine_queue ?? []), ...(quarantine?.validation_issues ?? [])].map(
                  (row, idx) => (
                    <tr key={idx}>
                      <td className="px-3 py-2 code-mono font-semibold text-[#9a6700]">
                        {String(row.rule_id ?? "—")}
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge status={String(row.severity ?? "warning")} />
                      </td>
                      <td className="px-3 py-2 code-mono text-[#334e68]">
                        {String(row.source_id ?? "—")}
                      </td>
                      <td className="px-3 py-2 text-[#486581]">{String(row.message ?? "—")}</td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          )}
        </div>
      </section>

      {/* Source Status Matrix */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex items-center justify-between gap-2">
          <h2 className="font-editorial text-base text-[#051c2c]">
            Source Status Matrix ({sources?.total_count ?? 0} total · {sources?.blocked_count ?? 0} blocked)
          </h2>
          <span className="code-mono text-[11px] text-[#9a6700]">
            Gate 1: {sources?.gate_1_approved ? "OPEN" : "CLOSED"}
          </span>
        </div>
        <div className="overflow-x-auto max-h-[340px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">Source ID</th>
                <th className="px-3 py-2 text-left font-semibold">Module</th>
                <th className="px-3 py-2 text-left font-semibold">Status</th>
                <th className="px-3 py-2 text-left font-semibold">Rights</th>
                <th className="px-3 py-2 text-left font-semibold">Stale</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {(sources?.sources ?? []).map((s) => (
                <tr key={s.source_id} className={s.status === "blocked" ? "bg-[#fef3f2]/50" : ""}>
                  <td className="px-3 py-2 code-mono font-medium text-[#051c2c]">{s.source_id}</td>
                  <td className="px-3 py-2 code-mono text-[#64748b]">{s.module}</td>
                  <td className="px-3 py-2"><StatusBadge status={s.status} /></td>
                  <td className="px-3 py-2"><StatusBadge status={s.rights_decision} /></td>
                  <td className="px-3 py-2 code-mono text-[#486581]">
                    {s.is_stale ? <StatusBadge status="stale" /> : "Fresh / N/A"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
