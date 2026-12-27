import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, Lock, Play, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { fmtBytes } from "../lib/format";
import { StatusBadge } from "../components/StatusBadge";
import type { RefreshJob } from "../types";

export function OperatorPage({ onSnapshotUpdated }: { onSnapshotUpdated?: () => void }) {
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
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Operator Console</h1>
          <p className="text-xs text-slate-400">
            Snapshots, 13-step async refresh, quarantine queue, hash-chained audit log &amp; source status matrix
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded border border-[#243248] bg-[#111827] px-3 py-1.5 text-xs text-slate-200 hover:bg-slate-800"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Reload Status
        </button>
      </div>

      {/* Refresh Trigger Card */}
      <section className="rounded-lg border border-[#243248] bg-[#111827] p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              13-Step Async Refresh Orchestrator
            </h2>
            <p className="text-xs text-slate-400">
              Safe offline demo refresh uses SYNTHETIC fixtures. Live API ingestion is gated by Gate 1.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void startSyntheticRefresh()}
              disabled={activeJob?.status === "running" || activeJob?.status === "queued"}
              className="inline-flex items-center gap-1.5 rounded-md bg-amber-500 px-3 py-1.5 text-xs font-semibold text-amber-950 hover:bg-amber-400 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              Run Synthetic Demo Refresh
            </button>
            <button
              type="button"
              disabled
              title="Blocked by Gate 1: set gate_1_approved=true and live_ingestion_enabled=true in config/app.yaml after maintainer sign-off."
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-500 cursor-not-allowed"
            >
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
              Live Refresh (Gate 1 Closed)
            </button>
          </div>
        </div>

        {refreshError && (
          <div className="rounded border border-rose-500/40 bg-rose-950/40 p-2.5 text-xs text-rose-200">
            {refreshError}
          </div>
        )}

        {activeJob && (
          <div className="rounded border border-[#243248] bg-slate-950 p-3 space-y-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="code-mono font-bold text-sky-300">{activeJob.job_id}</span>
                <StatusBadge status={activeJob.status} dark />
                {activeJob.is_synthetic && <StatusBadge status="synthetic" dark />}
              </div>
              <span className="tabular-nums font-semibold text-slate-100">
                {activeJob.progress_pct.toFixed(1)}% ({activeJob.current_step_index}/13)
              </span>
            </div>
            <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
              <div
                className="h-full bg-sky-400 transition-all duration-300"
                style={{ width: `${activeJob.progress_pct}%` }}
              />
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-1.5">
              {activeJob.steps.map((s) => (
                <div
                  key={s.index}
                  className={`rounded border px-2 py-1 text-[10px] code-mono truncate ${
                    s.status === "succeeded"
                      ? "border-emerald-500/40 bg-emerald-950/40 text-emerald-300"
                      : s.status === "running"
                      ? "border-sky-500/50 bg-sky-950/40 text-sky-200"
                      : s.status === "failed"
                      ? "border-rose-500/50 bg-rose-950/40 text-rose-200"
                      : "border-slate-800 bg-slate-900 text-slate-500"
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
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
          <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold flex items-center gap-2">
              <Database className="h-4 w-4 text-sky-700" aria-hidden="true" />
              Retained Snapshots ({snapshots?.snapshots.length ?? 0})
            </h2>
            <span className="code-mono text-[11px] text-slate-600 tabular-nums">
              Disk: {fmtBytes(snapshots?.disk_usage_bytes ?? 0)} / {snapshots?.disk_warning_cap_gb ?? 10} GB
            </span>
          </div>
          <div className="overflow-x-auto max-h-[280px]">
            <table className="w-full text-xs border-collapse">
              <thead className="sticky top-0 bg-slate-100 border-b border-slate-200">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold">Snapshot ID</th>
                  <th className="px-3 py-2 text-left font-semibold">Label</th>
                  <th className="px-3 py-2 text-left font-semibold">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {(snapshots?.snapshots ?? []).map((snap) => {
                  const sid = String(snap.snapshot_id ?? "");
                  const isLastGood = sid === snapshots?.last_good_snapshot_id;
                  return (
                    <tr key={sid} className={isLastGood ? "bg-emerald-50/60" : ""}>
                      <td className="px-3 py-2 code-mono font-medium">
                        {sid}
                        {isLastGood && (
                          <span className="ml-2 inline-flex items-center gap-0.5 rounded bg-emerald-100 border border-emerald-300 px-1.5 py-0.2 text-[10px] text-emerald-900 font-semibold">
                            <CheckCircle2 className="h-2.5 w-2.5" /> last_good
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge status={String(snap.data_label ?? "SYNTHETIC")} />
                      </td>
                      <td className="px-3 py-2 code-mono text-slate-600 text-[11px]">
                        {String(snap.created_ts ?? "—")}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>

        <section className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
          <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-700" aria-hidden="true" />
              Hash-Chained Audit Log ({audit?.total_entries ?? 0})
            </h2>
            {audit && (
              <StatusBadge status={audit.integrity.valid ? "approved" : "error"} />
            )}
          </div>
          <div className="overflow-x-auto max-h-[280px]">
            <table className="w-full text-xs border-collapse">
              <thead className="sticky top-0 bg-slate-100 border-b border-slate-200">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold">Event</th>
                  <th className="px-3 py-2 text-left font-semibold">Actor</th>
                  <th className="px-3 py-2 text-left font-semibold">Entity</th>
                  <th className="px-3 py-2 text-left font-semibold">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {(audit?.entries ?? []).map((e, idx) => (
                  <tr key={idx} className="hover:bg-slate-50">
                    <td className="px-3 py-2 code-mono font-medium">{String(e.event_type ?? "—")}</td>
                    <td className="px-3 py-2 text-slate-600">{String(e.actor ?? "—")}</td>
                    <td className="px-3 py-2 code-mono text-[11px]">{String(e.entity_id ?? "—")}</td>
                    <td className="px-3 py-2 code-mono text-[11px] text-slate-500">
                      {String(e.timestamp_utc ?? e.ts_utc ?? "—")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Quarantine Queue */}
      <section className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
          <h2 className="text-sm font-semibold">
            Quarantine Queue ({quarantine?.quarantine_count ?? 0}) &amp; Validation Issues (
            {quarantine?.issues_count ?? 0})
          </h2>
        </div>
        <div className="overflow-x-auto max-h-[260px]">
          {(quarantine?.quarantine_queue.length ?? 0) === 0 &&
          (quarantine?.validation_issues.length ?? 0) === 0 ? (
            <div className="px-4 py-6 text-center text-xs text-slate-500">
              Quarantine queue and validation issues are empty.
            </div>
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead className="sticky top-0 bg-slate-100 border-b border-slate-200">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold">Rule</th>
                  <th className="px-3 py-2 text-left font-semibold">Severity</th>
                  <th className="px-3 py-2 text-left font-semibold">Source</th>
                  <th className="px-3 py-2 text-left font-semibold">Message</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {[...(quarantine?.quarantine_queue ?? []), ...(quarantine?.validation_issues ?? [])].map(
                  (row, idx) => (
                    <tr key={idx}>
                      <td className="px-3 py-2 code-mono font-bold text-amber-800">
                        {String(row.rule_id ?? "—")}
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge status={String(row.severity ?? "warning")} />
                      </td>
                      <td className="px-3 py-2 code-mono">{String(row.source_id ?? "—")}</td>
                      <td className="px-3 py-2 text-slate-700">{String(row.message ?? "—")}</td>
                    </tr>
                  )
                )}
              </tbody>
            </table>
          )}
        </div>
      </section>

      {/* Source Status Matrix */}
      <section className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">
            Source Status Matrix ({sources?.total_count ?? 0} total • {sources?.blocked_count ?? 0} blocked)
          </h2>
          <span className="code-mono text-[11px] text-amber-800">
            Gate 1: {sources?.gate_1_approved ? "OPEN" : "CLOSED"}
          </span>
        </div>
        <div className="overflow-x-auto max-h-[340px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-slate-100 border-b border-slate-200">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">Source ID</th>
                <th className="px-3 py-2 text-left font-semibold">Module</th>
                <th className="px-3 py-2 text-left font-semibold">Status</th>
                <th className="px-3 py-2 text-left font-semibold">Rights</th>
                <th className="px-3 py-2 text-left font-semibold">Stale</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {(sources?.sources ?? []).map((s) => (
                <tr key={s.source_id} className={s.status === "blocked" ? "bg-rose-50/70" : ""}>
                  <td className="px-3 py-2 code-mono font-medium">{s.source_id}</td>
                  <td className="px-3 py-2 code-mono text-slate-600">{s.module}</td>
                  <td className="px-3 py-2"><StatusBadge status={s.status} /></td>
                  <td className="px-3 py-2"><StatusBadge status={s.rights_decision} /></td>
                  <td className="px-3 py-2 code-mono">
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
