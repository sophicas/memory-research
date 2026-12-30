import { useI18n } from "../i18n";
import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Database, Lock, Play, RefreshCw, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { fmtBytes, fmtCompactUtc } from "../lib/format";
import { StatusBadge } from "../components/StatusBadge";
import type { RefreshJob } from "../types";

export function OperatorPage({ onSnapshotUpdated }: { onSnapshotUpdated?: () => void }) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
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
  } | null>(null);

  const [activeJob, setActiveJob] = useState<RefreshJob | null>(null);
  const [refreshError, setRefreshError] = useState<string | null>(null);
  const [loadErrors, setLoadErrors] = useState<Record<string, string>>({});

  const loadAll = useCallback(() => {
    setLoadErrors({});
    const track = <T,>(
      key: string,
      promise: Promise<T>,
      setter: (value: T) => void
    ) => {
      void promise
        .then((data) => {
          setter(data);
        })
        .catch((err) => {
          const msg = err instanceof Error ? err.message : String(err);
          setLoadErrors((prev) => ({ ...prev, [key]: msg }));
        });
    };
    track("snapshots", api.operatorSnapshots(), setSnapshots);
    track("quarantine", api.operatorQuarantine(), setQuarantine);
    track("audit", api.operatorAudit(), setAudit);
    track("sources", api.operatorSources(), setSources);
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const activeJobId = activeJob?.job_id;
  const activeJobStatus = activeJob?.status;

  useEffect(() => {
    if (!activeJobId || activeJobStatus === "succeeded" || activeJobStatus === "failed") {
      return;
    }
    const timer = window.setInterval(() => {
      api
        .pollRefresh(activeJobId)
        .then((updated) => {
          setActiveJob(updated);
          if (updated.status === "succeeded" || updated.status === "failed") {
            loadAll();
            onSnapshotUpdated?.();
          }
        })
        .catch((err) =>
          setRefreshError(err instanceof Error ? err.message : (chinese ? "轮询错误" : "Poll error"))
        );
    }, 350);
    return () => window.clearInterval(timer);
  }, [activeJobId, activeJobStatus, loadAll, onSnapshotUpdated, chinese]);

  const startSyntheticRefresh = async () => {
    setRefreshError(null);
    try {
      const started = await api.triggerRefresh(true);
      const initial = await api.pollRefresh(started.job_id);
      setActiveJob(initial);
    } catch (err) {
      setRefreshError(err instanceof Error ? err.message : tr("Failed to start refresh", "启动刷新失败"));
    }
  };

  const loadErrorEntries = Object.entries(loadErrors);

  return (
    <div className="space-y-6">
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {tr("Pipeline Operations & Audit", "流水线运维与审计")}
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">{tr("Operator Console", "操作台")}</h1>
          <p className="text-xs text-[#486581] mt-1">
            {tr(
              "Snapshots, 13-step async refresh, quarantine queue, hash-chained audit log & source status matrix",
              "快照管理、13 步异步刷新、隔离队列、哈希链审计日志与数据源状态矩阵"
            )}
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-3 py-1.5 text-xs text-[#132a42] hover:bg-[#f7f8fa]"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          {tr("Reload Status", "重新加载状态")}
        </button>
      </div>

      {loadErrorEntries.length > 0 && (
        <div
          role="alert"
          className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] px-4 py-3 text-xs text-[#b42318] space-y-1"
        >
          <div className="font-semibold">
            {tr("Failed to load some operator sections:", "部分操作台数据加载失败：")}
          </div>
          <ul className="list-disc pl-4 space-y-0.5">
            {loadErrorEntries.map(([key, msg]) => (
              <li key={key}>
                <span className="code-mono font-semibold">{key}</span>: {msg}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Refresh Trigger Card */}
      <section className="rounded-sm border border-[#dde2e8] bg-white p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-editorial text-base text-[#051c2c]">
              {tr("13-Step Async Refresh Orchestrator", "13 步异步刷新编排器")}
            </h2>
            <p className="text-xs text-[#64748b] mt-0.5">
              {tr(
                "Safe offline demo refresh uses SYNTHETIC fixtures. Live API ingestion is gated by Gate 1.",
                "安全离线演示刷新使用合成（SYNTHETIC）测试夹具。实时 API 采集受 Gate 1 门禁管控。"
              )}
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
              {tr("Run Synthetic Demo Refresh", "运行合成演示刷新")}
            </button>
            <button
              type="button"
              disabled
              title={tr(
                "Blocked by Gate 1: set gate_1_approved=true and live_ingestion_enabled=true in config/app.yaml after maintainer sign-off.",
                "受 Gate 1 拦截：需维护者签核后在 config/app.yaml 中设置 gate_1_approved=true 且 live_ingestion_enabled=true。"
              )}
              className="inline-flex items-center gap-1.5 rounded-sm border border-[#dde2e8] bg-[#f4f6f8] px-3.5 py-2 text-xs font-medium text-[#64748b] cursor-not-allowed"
            >
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
              {tr("Live Refresh (Gate 1 Closed)", "实时刷新（Gate 1 已关闭）")}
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
              {tr(
                `Retained Snapshots (${snapshots?.snapshots.length ?? 0})`,
                `保留快照（${snapshots?.snapshots.length ?? 0}）`
              )}
            </h2>
            <span className="code-mono text-[10px] text-[#64748b] tabular-nums">
              {tr("Disk:", "磁盘占用：")} {fmtBytes(snapshots?.disk_usage_bytes ?? 0)} / {snapshots?.disk_warning_cap_gb ?? 10} GB
            </span>
          </div>
          <div className="overflow-x-auto max-h-[280px]">
            <table className="w-full text-[11px] border-collapse">
              <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
                <tr>
                  <th className="px-2.5 py-1.5 text-left font-semibold">{tr("Snapshot ID", "快照 ID")}</th>
                  <th className="px-2.5 py-1.5 text-left font-semibold">{tr("Label", "标签")}</th>
                  <th className="px-2.5 py-1.5 text-left font-semibold whitespace-nowrap">{tr("Created", "创建时间")}</th>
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
              {tr(
                `Hash-Chained Audit Log (${audit?.total_entries ?? 0})`,
                `哈希链审计日志（${audit?.total_entries ?? 0}）`
              )}
            </h2>
            {audit && (
              <StatusBadge status={audit.integrity.valid ? "approved" : "error"} />
            )}
          </div>
          <div className="overflow-x-auto max-h-[280px]">
            <table className="w-full text-[11px] border-collapse">
              <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
                <tr>
                  <th className="px-2 py-1.5 text-left font-semibold">{tr("Event", "事件")}</th>
                  <th className="px-2 py-1.5 text-left font-semibold">{tr("Actor", "操作者")}</th>
                  <th className="px-2 py-1.5 text-left font-semibold">{tr("Entity", "实体")}</th>
                  <th className="px-2 py-1.5 text-left font-semibold whitespace-nowrap">{tr("Timestamp", "时间戳")}</th>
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
            {tr(
              `Quarantine Queue (${quarantine?.quarantine_count ?? 0}) & Validation Issues (${quarantine?.issues_count ?? 0})`,
              `隔离队列（${quarantine?.quarantine_count ?? 0}）与校验问题（${quarantine?.issues_count ?? 0}）`
            )}
          </h2>
        </div>
        <div className="overflow-x-auto max-h-[260px]">
          {(quarantine?.quarantine_queue.length ?? 0) === 0 &&
          (quarantine?.validation_issues.length ?? 0) === 0 ? (
            <div className="px-4 py-6 text-center text-xs text-[#64748b]">
              {tr("Quarantine queue and validation issues are empty.", "隔离队列与校验问题为空。")}
            </div>
          ) : (
            <table className="w-full text-xs border-collapse">
              <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
                <tr>
                  <th className="px-3 py-2 text-left font-semibold">{tr("Rule", "规则")}</th>
                  <th className="px-3 py-2 text-left font-semibold">{tr("Severity", "严重级别")}</th>
                  <th className="px-3 py-2 text-left font-semibold">{tr("Source", "数据源")}</th>
                  <th className="px-3 py-2 text-left font-semibold">{tr("Message", "说明")}</th>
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

      {/* Active Snapshot Versions & Observability */}
      {sources?.active_snapshot && (
        <section className="rounded-sm border border-[#dde2e8] bg-white p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[#edf0f4] pb-2">
            <h2 className="font-editorial text-base text-[#051c2c]">
              {tr("Active Snapshot Versions & Row Counts", "当前快照版本与行数统计")}
            </h2>
            <span className="code-mono text-[11px] text-[#486581]">
              {sources.active_snapshot.snapshot_id ?? "—"} · {sources.active_snapshot.created_ts ?? "—"}
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2.5">
            {[
              ["software", sources.active_snapshot.software_version],
              ["schema", sources.active_snapshot.schema_version],
              ["methodology", sources.active_snapshot.methodology_version],
              ["calculation", sources.active_snapshot.calculation_version],
              ["taxonomy", sources.active_snapshot.taxonomy_version],
              ["geo_map", sources.active_snapshot.geo_map_version],
            ].map(([k, v]) => (
              <div key={String(k)} className="rounded-sm border border-[#edf0f4] bg-[#fafbfc] px-2.5 py-2">
                <div className="text-[10px] uppercase tracking-[0.08em] text-[#64748b]">{k}</div>
                <div className="code-mono font-semibold text-[#051c2c] mt-0.5">{v ?? "—"}</div>
              </div>
            ))}
          </div>
          {sources.active_snapshot.row_counts && Object.keys(sources.active_snapshot.row_counts).length > 0 && (
            <div className="flex flex-wrap gap-2 pt-1">
              {Object.entries(sources.active_snapshot.row_counts).map(([table, count]) => (
                <span key={table} className="code-mono text-[11px] px-2 py-1 rounded-sm border border-[#dde2e8] bg-[#f7f8fa] text-[#334e68]">
                  {table}: <strong className="text-[#051c2c]">{count.toLocaleString()}</strong>
                </span>
              ))}
            </div>
          )}
          {sources.active_snapshot.warnings && sources.active_snapshot.warnings.length > 0 && (
            <div className="rounded-sm border border-[#e5cfa0] bg-[#fdf6e7] px-3 py-2 text-[11px] text-[#5c3d00]">
              <strong>{tr("Snapshot Warnings:", "快照提示：")}</strong>{" "}
              {sources.active_snapshot.warnings.join(" · ")}
            </div>
          )}
        </section>
      )}

      {/* Source Status Matrix */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex items-center justify-between gap-2">
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr(
              `Source Status Matrix (${sources?.total_count ?? 0} total · ${sources?.blocked_count ?? 0} blocked)`,
              `数据源状态矩阵（共 ${sources?.total_count ?? 0} 个 · 已屏蔽 ${sources?.blocked_count ?? 0} 个）`
            )}
          </h2>
          <span className="code-mono text-[11px] text-[#9a6700]">
            Gate 1: {sources?.gate_1_approved ? tr("OPEN", "已开启") : tr("CLOSED", "已关闭")}
          </span>
        </div>
        <div className="overflow-x-auto max-h-[380px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">{tr("Source ID", "数据源 ID")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Module", "模块")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Status", "状态")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Rights", "权利")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Last Vintage", "最近版本")}</th>
                <th className="px-3 py-2 text-right font-semibold">{tr("Rows", "行数")}</th>
                <th className="px-3 py-2 text-right font-semibold">{tr("Lag (d)", "滞后(天)")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Licence Review", "许可复核")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Stale", "过期状态")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {(sources?.sources ?? []).map((s) => (
                <tr key={s.source_id} className={s.status === "blocked" ? "bg-[#fef3f2]/50" : ""}>
                  <td className="px-3 py-2 code-mono font-medium text-[#051c2c]">{s.source_id}</td>
                  <td className="px-3 py-2 code-mono text-[#64748b]">{s.module}</td>
                  <td className="px-3 py-2"><StatusBadge status={s.status} /></td>
                  <td className="px-3 py-2"><StatusBadge status={s.rights_decision} /></td>
                  <td className="px-3 py-2 code-mono text-[#486581]">{s.last_vintage ?? "—"}</td>
                  <td className="px-3 py-2 text-right code-mono tabular-nums text-[#051c2c]">
                    {s.row_count ? s.row_count.toLocaleString() : "0"}
                  </td>
                  <td className="px-3 py-2 text-right code-mono tabular-nums text-[#64748b]">
                    {s.expected_lag_days ?? "—"}
                  </td>
                  <td className="px-3 py-2 code-mono text-[#64748b]">{s.last_review_date ?? "—"}</td>
                  <td className="px-3 py-2 code-mono text-[#486581]">
                    {s.is_stale ? <StatusBadge status="stale" /> : tr("Fresh / N/A", "正常 / 不适用")}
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
