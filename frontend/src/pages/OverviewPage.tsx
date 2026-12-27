import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type * as echarts from "echarts";
import { AlertTriangle, ArrowRight, Layers, ShieldAlert, TrendingUp } from "lucide-react";
import { api } from "../lib/api";
import { fmtPct, fmtUsd, fmtUsdMillions } from "../lib/format";
import { EChartBox } from "../components/EChartBox";
import { WorldMap } from "../components/WorldMap";
import type { OverviewResponse } from "../types";

function KpiCard({
  label,
  value,
  sub,
  accent = "text-slate-100",
}: {
  label: string;
  value: string;
  sub?: string;
  accent?: string;
}) {
  return (
    <div className="rounded-lg border border-[#243248] bg-[#111827] px-4 py-3.5">
      <div className="text-[11px] uppercase tracking-wider text-slate-400 font-medium">{label}</div>
      <div className={`mt-1 text-xl sm:text-2xl font-bold tabular-nums ${accent}`}>{value}</div>
      {sub && <div className="mt-1 text-[11px] text-slate-400 tabular-nums">{sub}</div>}
    </div>
  );
}

export function OverviewPage() {
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .overview()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load overview"));
  }, []);

  const trendOption = useMemo<echarts.EChartsOption>(() => {
    const pts = data?.monthly_trend ?? [];
    return {
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: "#0f172a",
        borderColor: "#334155",
        textStyle: { color: "#f8fafc", fontSize: 12 },
      },
      legend: {
        data: ["Exports (USD)", "Imports (USD)", "Total (USD)"],
        textStyle: { color: "#94a3b8", fontSize: 11 },
        top: 0,
      },
      grid: { left: 56, right: 20, top: 34, bottom: 28 },
      xAxis: {
        type: "category",
        data: pts.map((p) => p.period_key),
        axisLabel: { color: "#94a3b8", fontSize: 11 },
        axisLine: { lineStyle: { color: "#334155" } },
      },
      yAxis: {
        type: "value",
        axisLabel: {
          color: "#94a3b8",
          fontSize: 11,
          formatter: (val: number) => `$${(val / 1_000_000).toFixed(1)}M`,
        },
        splitLine: { lineStyle: { color: "#1e293b" } },
      },
      series: [
        {
          name: "Exports (USD)",
          type: "bar",
          data: pts.map((p) => p.export_usd),
          itemStyle: { color: "#2dd4bf", borderRadius: [3, 3, 0, 0] },
          barMaxWidth: 28,
        },
        {
          name: "Imports (USD)",
          type: "bar",
          data: pts.map((p) => p.import_usd),
          itemStyle: { color: "#818cf8", borderRadius: [3, 3, 0, 0] },
          barMaxWidth: 28,
        },
        {
          name: "Total (USD)",
          type: "line",
          data: pts.map((p) => p.total_usd),
          smooth: true,
          symbolSize: 6,
          lineStyle: { color: "#38bdf8", width: 2 },
          itemStyle: { color: "#38bdf8" },
        },
      ],
    };
  }, [data]);

  if (error) {
    return (
      <div className="rounded-lg border border-rose-500/40 bg-rose-950/30 p-6 text-rose-200 text-sm">
        Failed to load Executive Overview: {error}
      </div>
    );
  }

  if (!data) {
    return <div className="py-12 text-center text-slate-400 text-sm">Loading overview…</div>;
  }

  const { kpis } = data;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-slate-50">Executive Overview</h1>
          <p className="text-xs text-slate-400 mt-0.5">
            HS 2022 baseline (<span className="code-mono">854232</span> Memory ICs;{" "}
            <span className="code-mono">852351</span> SSD separate) • Latest period:{" "}
            <span className="code-mono text-slate-200">{kpis.latest_period ?? "N/A"}</span>
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/trade"
            className="inline-flex items-center gap-1.5 rounded-md bg-sky-500/20 border border-sky-400/40 px-3 py-1.5 text-xs font-medium text-sky-200 hover:bg-sky-500/30"
          >
            Open Trade Explorer
            <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
          </Link>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <KpiCard
          label="Observed Trade Total"
          value={fmtUsdMillions(kpis.total_trade_usd)}
          sub={fmtUsd(kpis.total_trade_usd)}
          accent="text-sky-300"
        />
        <KpiCard
          label="Exports (USD)"
          value={fmtUsdMillions(kpis.export_usd)}
          sub={`Net: ${fmtUsdMillions(kpis.net_balance_usd)}`}
          accent="text-teal-300"
        />
        <KpiCard
          label="Imports (USD)"
          value={fmtUsdMillions(kpis.import_usd)}
          sub={`${kpis.observation_count} total rows`}
          accent="text-indigo-300"
        />
        <KpiCard
          label="Reporter HHI"
          value={kpis.hhi !== null ? String(kpis.hhi) : "—"}
          sub={`Top-3: ${fmtPct(kpis.top3_share_pct)} • ${kpis.hhi_classification}`}
        />
        <KpiCard
          label="Mirror Triggers"
          value={String(kpis.mirror_triggers_count)}
          sub={`of ${kpis.mirror_pairs_count} 8-key pairs (>=10%)`}
          accent={kpis.mirror_triggers_count > 0 ? "text-amber-300" : "text-slate-100"}
        />
        <KpiCard
          label="Issues / Stale"
          value={`${kpis.validation_issues_count} / ${kpis.stale_sources_count}`}
          sub={`Quarantined: ${kpis.quarantine_count}`}
          accent={kpis.validation_issues_count > 0 ? "text-amber-300" : "text-emerald-300"}
        />
      </div>

      {/* Dominant Natural Earth 1:50m Map + Non-Mappable Side Rail */}
      <WorldMap values={data.country_map_values} nonMappable={data.non_mappable_rail} />

      {/* Monthly Trend + Corridors + Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 rounded-lg border border-[#243248] bg-[#111827] p-4">
          <div className="flex items-center gap-2 mb-3">
            <TrendingUp className="h-4 w-4 text-sky-400" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-slate-100">Monthly Trade Trend (USD)</h2>
          </div>
          <EChartBox option={trendOption} height={260} />
        </div>

        <div className="space-y-4">
          {/* Top Corridors */}
          <div className="rounded-lg border border-[#243248] bg-[#111827] p-4">
            <h2 className="text-sm font-semibold text-slate-100 mb-2.5">Top Bilateral Corridors</h2>
            {data.top_corridors.length === 0 ? (
              <div className="text-xs text-slate-400">No corridors available.</div>
            ) : (
              <ul className="space-y-2 text-xs">
                {data.top_corridors.slice(0, 5).map((c, idx) => (
                  <li
                    key={`${c.reporter}-${c.partner}-${c.flow_code}-${idx}`}
                    className="flex items-center justify-between gap-2 pb-1.5 border-b border-slate-800 last:border-b-0 last:pb-0"
                  >
                    <div className="min-w-0">
                      <div className="text-slate-100 font-medium truncate">
                        {c.reporter} → {c.partner}
                      </div>
                      <div className="code-mono text-[10px] text-slate-400 uppercase">
                        {c.flow_code} • {c.obs_count} row(s)
                      </div>
                    </div>
                    <span className="tabular-nums font-semibold text-sky-300 shrink-0">
                      {fmtUsdMillions(c.value_usd)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Alerts / Validation Pills */}
          <div className="rounded-lg border border-[#243248] bg-[#111827] p-4">
            <div className="flex items-center gap-2 mb-2.5">
              <ShieldAlert className="h-4 w-4 text-amber-400" aria-hidden="true" />
              <h2 className="text-sm font-semibold text-slate-100">Validation &amp; Stale Alerts</h2>
            </div>
            {data.alerts.length === 0 && kpis.stale_sources_count === 0 ? (
              <div className="text-xs text-emerald-300">No active alerts in current snapshot.</div>
            ) : (
              <div className="space-y-2">
                {data.alerts.slice(0, 4).map((a, idx) => (
                  <div
                    key={`${a.rule_id}-${idx}`}
                    className="rounded border border-amber-500/30 bg-amber-500/10 px-2.5 py-1.5 text-[11px] flex items-start gap-2"
                  >
                    <AlertTriangle className="h-3.5 w-3.5 text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
                    <div className="min-w-0">
                      <span className="code-mono font-semibold text-amber-300 mr-1.5">{a.rule_id}</span>
                      <span className="text-slate-200">{a.message}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Deferred Modules Strip */}
      <div className="rounded-lg border border-[#243248] bg-[#111827] p-4">
        <div className="flex items-center gap-2 mb-2.5">
          <Layers className="h-4 w-4 text-slate-400" aria-hidden="true" />
          <h2 className="text-sm font-semibold text-slate-200">
            Deferred Modules (Phase 8 — Not Yet Available in V1)
          </h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          {data.deferred_modules.slice(0, 8).map((mod) => (
            <div
              key={mod.id}
              className="rounded border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-200 truncate">{mod.name}</span>
                <span className="code-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 shrink-0">
                  {mod.target_phase}
                </span>
              </div>
              <p className="text-[11px] text-slate-400 mt-1 line-clamp-2">{mod.scope}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
