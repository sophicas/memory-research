import { useI18n } from "../i18n";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type * as echarts from "echarts";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { api } from "../lib/api";
import { fmtPct, fmtUsd, fmtUsdMillions } from "../lib/format";
import { EChartBox } from "../components/EChartBox";
import { WorldMap } from "../components/WorldMap";
import type { OverviewResponse } from "../types";

function KpiCard({
  label,
  value,
  sub,
  accent = "text-[#051c2c]",
}: {
  label: string;
  value: string;
  sub?: string;
  accent?: string;
}) {
  return (
    <div className="bg-white border border-[#dde2e8] rounded-sm px-4 py-3.5">
      <div className="text-[10px] uppercase tracking-[0.09em] text-[#64748b] font-semibold">
        {label}
      </div>
      <div className={`mt-1.5 font-editorial text-2xl leading-none tabular-nums ${accent}`}>
        {value}
      </div>
      {sub && <div className="mt-2 text-[11px] text-[#486581] tabular-nums">{sub}</div>}
    </div>
  );
}

export function OverviewPage() {
  const { chinese } = useI18n();
  const [hs6, setHs6] = useState("");
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    api.overview(hs6)
      .then(result => { if (current) setData(result); })
      .catch(err => { if (current) setError(err instanceof Error ? err.message : "Failed to load overview"); });
    return () => { current = false; };
  }, [hs6]);

  const trendOption = useMemo<echarts.EChartsOption>(() => {
    const pts = data?.monthly_trend ?? [];
    return {
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        backgroundColor: "#ffffff",
        borderColor: "#c2cbd6",
        borderWidth: 1,
        textStyle: { color: "#051c2c", fontSize: 12 },
      },
      legend: {
        data: ["Exports (USD)", "Imports (USD)", "Total (USD)"],
        textStyle: { color: "#486581", fontSize: 11 },
        top: 0,
        right: 0,
        icon: "rect",
        itemWidth: 10,
        itemHeight: 8,
      },
      grid: { left: 56, right: 16, top: 36, bottom: 28 },
      xAxis: {
        type: "category",
        data: pts.map((p) => p.period_key),
        axisLabel: { color: "#486581", fontSize: 11 },
        axisLine: { lineStyle: { color: "#cbd5e1" } },
        axisTick: { show: false },
      },
      yAxis: {
        type: "value",
        axisLabel: {
          color: "#64748b",
          fontSize: 11,
          formatter: (val: number) => fmtUsdMillions(val),
        },
        splitLine: { lineStyle: { color: "#edf0f4" } },
      },
      series: [
        {
          name: "Exports (USD)",
          type: "bar",
          data: pts.map((p) => p.export_usd),
          itemStyle: { color: "#0f766e", borderRadius: [1, 1, 0, 0] },
          barMaxWidth: 28,
        },
        {
          name: "Imports (USD)",
          type: "bar",
          data: pts.map((p) => p.import_usd),
          itemStyle: { color: "#334e68", borderRadius: [1, 1, 0, 0] },
          barMaxWidth: 28,
        },
        {
          name: "Total (USD)",
          type: "line",
          data: pts.map((p) => p.total_usd),
          smooth: false,
          symbolSize: 6,
          lineStyle: { color: "#2251ff", width: 2 },
          itemStyle: { color: "#2251ff" },
        },
      ],
    };
  }, [data]);

  if (error) {
    return (
      <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-6 text-[#b42318] text-sm">
        Failed to load Executive Overview: {error}
      </div>
    );
  }

  if (!data) {
    return <div className="py-12 text-center text-[#64748b] text-sm">Loading overview…</div>;
  }

  const { kpis } = data;
  const lead = data.top_corridors[0];
  const latest = data.monthly_trend.at(-1);
  const prior = data.monthly_trend.at(-2);
  const change = latest && prior && prior.total_usd > 0 ? (latest.total_usd / prior.total_usd - 1) * 100 : null;

  return (
    <div className="space-y-6">
      {/* Editorial Title Row */}
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            Executive Briefing Dashboard
          </div>
          <h1 className="font-editorial text-2xl sm:text-[28px] text-[#051c2c] tracking-tight leading-tight">{chinese ? "全球存储贸易情报" : <>
            Global Memory Trade Intelligence
          </>}</h1>
          <p className="text-xs text-[#486581] mt-1">
            HS 2022 baseline (<span className="code-mono text-[#051c2c]">854232</span> Memory ICs;{" "}
            <span className="code-mono text-[#051c2c]">852351</span> SSD separate) · 847330 includes non-memory computer parts · Direct flows exclude re-exports by default · Latest period:{" "}
            <span className="code-mono font-semibold text-[#051c2c]">{kpis.latest_period ?? "N/A"}</span>
          </p>
        </div>
        <Link
          to="/trade"
          className="inline-flex items-center gap-1.5 rounded-sm bg-[#051c2c] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#132a42] transition-colors"
        >
          Open Trade Explorer
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>

      <div className="flex flex-wrap gap-2 items-center text-xs">
        <strong>{chinese ? "产品范围" : "Product scope"}</strong>
        {[["", "All HS6", "全部"], ["core","ICs + storage","芯片与存储"],
          ["854232","854232 · Memory ICs","854232 · 存储芯片"], ["852351","852351 · Storage","852351 · 存储设备"],
          ["847330","847330 · Computer parts","847330 · 计算机零件"]].map(([code,en,zh]) =>
          <button type="button" key={code} aria-pressed={hs6===code} onClick={() => {
            if (code!==hs6) {setData(null);setHs6(code);}
          }} className={`border rounded-sm px-3 py-2 ${hs6===code?"bg-[#102a43] text-white":"bg-white"}`}>{chinese ? zh : en}</button>)}
      </div>
      {/* Restrained Scope, Source Vintages & Warning Strip */}
      {(() => {
        const meta = data.snapshot_meta;
        const vintageEntries = Object.entries(meta.source_vintages ?? {}).sort(([a], [b]) =>
          a.localeCompare(b),
        );
        const failedSources = meta.coverage_summary?.sources_failed ?? [];
        const isRealPartial = !meta.is_synthetic && meta.data_label.toUpperCase() === "REAL_PARTIAL";
        const hasDetails =
          isRealPartial ||
          vintageEntries.length > 0 ||
          meta.warnings.length > 0 ||
          meta.stale_sources.length > 0 ||
          failedSources.length > 0;
        if (!hasDetails) return null;
        return (
          <div
            className={`rounded-sm border px-4 py-2.5 text-[11px] flex flex-wrap items-start justify-between gap-x-6 gap-y-2 ${
              isRealPartial
                ? "border-[#b8c4d0] border-l-4 border-l-[#1d4ed8] bg-[#eef3f8] text-[#132a42]"
                : "border-[#dde2e8] bg-white text-[#334e68]"
            }`}
          >
            <div className="space-y-1 min-w-0">
              <div className="font-medium text-[#051c2c]">{meta.banner_text}</div>
              {meta.coverage_summary?.scope_note && (
                <div className="text-[#486581]">{meta.coverage_summary.scope_note}</div>
              )}
              {(failedSources.length > 0 || meta.stale_sources.length > 0 || meta.warnings.length > 0) && (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[#5c3d00]">
                  {failedSources.length > 0 && (
                    <span>
                      <strong className="uppercase tracking-wider text-[10px]">Failed / Missing:</strong>{" "}
                      <span className="code-mono">{failedSources.join(", ")}</span>
                    </span>
                  )}
                  {meta.stale_sources.length > 0 && (
                    <span>
                      <strong className="uppercase tracking-wider text-[10px]">Stale:</strong>{" "}
                      <span className="code-mono">{meta.stale_sources.join(", ")}</span>
                    </span>
                  )}
                  {meta.warnings.map((w, idx) => (
                    <span key={idx} className="text-[#6b4a0e]">
                      {w}
                    </span>
                  ))}
                </div>
              )}
            </div>
            {vintageEntries.length > 0 && (
              <div className="min-w-0 max-w-full flex flex-wrap items-center gap-1.5">
                <span className="text-[10px] uppercase tracking-wider text-[#64748b] font-semibold mr-1">
                  Vintages
                </span>
                {vintageEntries.map(([src, vint]) => (
                  <span
                    key={src}
                    className="code-mono text-[10px] rounded-sm bg-white border border-[#cbd5e1] px-1.5 py-0.5 text-[#051c2c]"
                  >
                    {src}: {vint}
                  </span>
                ))}
              </div>
            )}
          </div>
        );
      })()}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <KpiCard
          label={kpis.gross_total_label ?? "Gross reported values, both sides"}
          value={fmtUsdMillions(kpis.total_trade_usd)}
          sub={fmtUsd(kpis.total_trade_usd)}
          accent="text-[#051c2c]"
        />
        <KpiCard
          label="Exports (USD)"
          value={fmtUsdMillions(kpis.export_usd)}
          sub={
            kpis.net_balance_usd !== null
              ? `Net: ${fmtUsdMillions(kpis.net_balance_usd)}`
              : "Net: Unavailable (mirror ≠ balance)"
          }
          accent="text-[#0f766e]"
        />
        <KpiCard
          label="Imports (USD)"
          value={fmtUsdMillions(kpis.import_usd)}
          sub={
            kpis.observed_status_count !== undefined && kpis.usd_coverage_count !== undefined
              ? `Obs ${kpis.observed_status_count}/${kpis.observation_count} · USD ${kpis.usd_coverage_count}/${kpis.observation_count}`
              : `${kpis.observation_count} total rows`
          }
          accent="text-[#334e68]"
        />
        <KpiCard
          label="Exporter HHI"
          value={kpis.hhi !== null ? String(kpis.hhi) : "—"}
          sub={
            kpis.hhi_entity_count !== undefined
              ? `n=${kpis.hhi_entity_count} · ${kpis.hhi_classification}`
              : `Top-3: ${fmtPct(kpis.top3_share_pct)} · ${kpis.hhi_classification}`
          }
        />
        <KpiCard
          label="Mirror Triggers"
          value={String(kpis.mirror_triggers_count)}
          sub={`of ${kpis.mirror_eligible_trigger_count ?? 0} eligible · ${kpis.mirror_valid_count ?? kpis.mirror_pairs_count} valid (${kpis.mirror_unmatched_count ?? 0} unmatched · ≥${kpis.mirror_trigger_threshold_pct ?? 10}%)`}
          accent={kpis.mirror_triggers_count > 0 ? "text-[#b42318]" : "text-[#051c2c]"}
        />
        <KpiCard
          label="Issues / Stale"
          value={`${kpis.validation_issues_count} / ${kpis.stale_sources_count}`}
          sub={`Quarantined: ${kpis.quarantine_count}`}
          accent={kpis.validation_issues_count > 0 ? "text-[#9a6700]" : "text-[#0f766e]"}
        />
      </div>

      {lead && <section className="grid md:grid-cols-2 gap-4 border-l-4 border-teal-600 bg-white p-4 text-sm">
        <div><div className="text-xs text-slate-500">{chinese ? "最大双边流向" : "Largest reported corridor"} · {lead.periods.length}M</div>
          <strong>{lead.flow_code === "import" ? lead.partner : lead.reporter} → {lead.flow_code === "import" ? lead.reporter : lead.partner} · {fmtUsdMillions(lead.value_usd)}</strong>
          <div className="text-xs text-slate-500">{lead.reporter} · {lead.flow_code}</div>
        </div>
        {change !== null && <div><div className="text-xs text-slate-500">{prior?.period_key} → {latest?.period_key}</div>
          <strong>{change > 0 ? "+" : ""}{change.toFixed(1)}% · {chinese ? "申报总额" : "Gross reported value"}</strong>
          <div className="text-xs text-slate-500">{chinese ? "部分覆盖，受报告范围和产品结构影响" : "Partial coverage. Reporter and product mix can change."}</div>
        </div>}
      </section>}
      {/* Dominant Natural Earth 1:50m Map + Non-Mappable Side Rail */}
      <WorldMap
        values={data.country_map_values}
        partnerValues={data.partner_map_values}
        reporters={data.top_reporters}
        corridors={data.all_corridors ?? data.top_corridors}
        nonMappable={data.non_mappable_rail}
      />

      {/* Monthly Trend + Corridors + Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="pb-3 mb-3 border-b border-[#edf0f4]">
            <h2 className="font-editorial text-base text-[#051c2c]">
              Monthly Direct Trade Trajectory (USD)
            </h2>
            <p className="text-[11px] text-[#64748b] mt-0.5">
              Exports, imports, and combined direct total — re-exports excluded per Q15
            </p>
          </div>
          <EChartBox option={trendOption} height={260} />
          <div className="pt-2 mt-2 border-t border-[#edf0f4] text-[10px] text-[#64748b]">
            Source: Active snapshot (<span className="code-mono">{data.snapshot_meta.snapshot_id}</span>) · Label: {data.snapshot_meta.data_label}
          </div>
        </div>

        <div className="space-y-5">
          {/* Top Corridors */}
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
            <h2 className="font-editorial text-base text-[#051c2c] pb-2.5 mb-3 border-b border-[#edf0f4]">
              Top Bilateral Corridors
            </h2>
            {data.top_corridors.length === 0 ? (
              <div className="text-xs text-[#64748b]">No corridors available.</div>
            ) : (
              <ul className="divide-y divide-[#edf0f4] text-xs">
                {data.top_corridors.slice(0, 5).map((c, idx) => (
                  <li
                    key={`${c.reporter}-${c.partner}-${c.flow_code}-${idx}`}
                    className="flex items-center justify-between gap-2 py-2 first:pt-0 last:pb-0"
                  >
                    <div className="min-w-0">
                      <div className="text-[#051c2c] font-medium truncate">
                        {c.flow_code === "import" ? c.partner : c.reporter} → {c.flow_code === "import" ? c.reporter : c.partner}
                      </div>
                      <div className="code-mono text-[10px] text-[#64748b] uppercase">
                        {c.flow_code} · {c.obs_count} row(s)
                      </div>
                    </div>
                    <span className="tabular-nums font-semibold text-[#132a42] shrink-0">
                      {fmtUsdMillions(c.value_usd)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Alerts / Validation Notes */}
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
            <h2 className="font-editorial text-base text-[#051c2c] pb-2.5 mb-3 border-b border-[#edf0f4]">
              Validation &amp; Stale Alerts
            </h2>
            {data.alerts.length === 0 && kpis.stale_sources_count === 0 ? (
              <div className="text-xs text-[#0f766e]">No active alerts in current snapshot.</div>
            ) : (
              <div className="space-y-2">
                {data.alerts.slice(0, 4).map((a, idx) => (
                  <div
                    key={`${a.rule_id}-${idx}`}
                    className="rounded-sm border border-[#e5cfa0] border-l-2 border-l-[#9a6700] bg-[#fdf6e7] px-3 py-2 text-[11px] flex items-start gap-2"
                  >
                    <AlertTriangle className="h-3.5 w-3.5 text-[#9a6700] shrink-0 mt-0.5" aria-hidden="true" />
                    <div className="min-w-0">
                      <span className="code-mono font-semibold text-[#5c3d00] mr-1.5">{a.rule_id}</span>
                      <span className="text-[#5c3d00]">{a.message}</span>
                    </div>
                  </div>
                ))}
                {data.alerts.length === 0 && kpis.stale_sources_count > 0 && (
                  <div className="rounded-sm border border-[#e5cfa0] border-l-2 border-l-[#9a6700] bg-[#fdf6e7] px-3 py-2 text-[11px] flex items-start gap-2">
                    <AlertTriangle className="h-3.5 w-3.5 text-[#9a6700] shrink-0 mt-0.5" aria-hidden="true" />
                    <div className="min-w-0 text-[#5c3d00]">
                      <span className="code-mono font-semibold mr-1.5">STALE</span>
                      <span>
                        {kpis.stale_sources_count} stale source(s)
                        {data.snapshot_meta.stale_sources.length > 0
                          ? `: ${data.snapshot_meta.stale_sources.join(", ")}`
                          : " retained from prior snapshot."}
                      </span>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>

      {!!data.mass_values?.length && <section className="border bg-white p-4">
        <h2 className="font-editorial text-lg">{chinese ? "贸易单位价值 · 美元/公斤" : "Trade unit values · USD/kg"}</h2>
        <p className="text-xs text-slate-600">{chinese ? "仅含有效重量的双边记录，受产品组合影响。" :
          "Bilateral value divided by reported weight, using only rows with valid mass. Changes can reflect product mix."}</p>
        <EChartBox height={290} option={{
          legend:{type:"scroll"}, tooltip:{trigger:"axis",confine:true}, grid:{left:70,right:22,bottom:35,top:54},
          xAxis:{type:"category", data:data.monthly_trend.map(m=>m.period_key)}, yAxis:{type:"value",scale:true},
          series:[...new Set(data.mass_values.map(v=>v.hs6+" "+v.flow))].map(name=>({
            type:"line" as const, name, data:data.monthly_trend.map(m=>data.mass_values?.find(v=>
              v.hs6+" "+v.flow===name && v.period===m.period_key)?.usd_per_kg ?? null)
          }))
        }}/>
      </section>}
      {/* Readable Product Breakdown: DRAM / NAND / HBM / SSD */}
      {data.product_breakdown && data.product_breakdown.length > 0 && (
        <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="pb-2.5 mb-3 border-b border-[#edf0f4] flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="font-editorial text-base text-[#051c2c]">
                Memory Product Breakdown (Readable HS6 Categories)
              </h2>
              <p className="text-[11px] text-[#64748b] mt-0.5">
                Disjoint reported trade split across Memory ICs (DRAM / NAND / HBM), Solid-State / Flash Storage (SSD), and computer parts including modules
              </p>
            </div>
            <a
              href="/trade"
              className="text-xs font-medium text-[#2251ff] hover:underline"
            >
              Explore full dataset →
            </a>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {data.product_breakdown.map((p) => {
              const expPct = p.total_usd > 0 ? Math.round((p.export_usd / p.total_usd) * 100) : 0;
              return (
                <div
                  key={p.hs6}
                  className="rounded-sm border border-[#dde2e8] bg-[#fafbfc] p-4 space-y-2"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="code-mono text-[10px] text-[#486581] uppercase">
                        HS {p.hs6} · {p.obs_count} rows
                      </div>
                      <div className="font-semibold text-sm text-[#051c2c] mt-0.5 leading-snug">
                        {p.label}
                      </div>
                    </div>
                    <span className="code-mono text-[11px] font-semibold px-1.5 py-0.5 rounded-sm bg-[#e2e8f0] text-[#051c2c] shrink-0">
                      {p.share_pct}%
                    </span>
                  </div>
                  <div className="text-xl font-semibold tabular-nums text-[#051c2c]">
                    {fmtUsdMillions(p.total_usd)}
                  </div>
                  <div className="h-2 w-full rounded-full bg-[#2251ff]/20 overflow-hidden flex">
                    <div
                      className="h-full bg-[#0f766e]"
                      style={{ width: `${expPct}%` }}
                      title={`Exports: ${expPct}%`}
                    />
                    <div
                      className="h-full bg-[#2251ff]"
                      style={{ width: `${100 - expPct}%` }}
                      title={`Imports: ${100 - expPct}%`}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] tabular-nums">
                    <span className="text-[#0f766e] font-medium">
                      Out: {fmtUsdMillions(p.export_usd)}
                    </span>
                    <span className="text-[#2251ff] font-medium">
                      In: {fmtUsdMillions(p.import_usd)}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <Link to="/industry" className="block rounded-sm border p-5 bg-white text-blue-800">
        {chinese ? "查看产业周期、企业财务与产能 →" : "Explore price, demand, capacity and company financials →"}
      </Link>
    </div>
  );
}
