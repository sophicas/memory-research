import { useI18n } from "../i18n";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type * as echarts from "echarts";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { api } from "../lib/api";
import { fmtPct, fmtUsd, fmtUsdMillions } from "../lib/format";
import { formatFlowLabel, formatHhiLabel } from "../lib/labels";
import { EChartBox } from "../components/EChartBox";
import { WorldMap } from "../components/WorldMap";
import type { OverviewResponse } from "../types";

function KpiCard({
  label,
  value,
  sub,
  accent = "text-[#051c2c]",
  to,
}: {
  label: string;
  value: string;
  sub?: string;
  accent?: string;
  to?: string;
}) {
  const inner = (
    <>
      <div className="text-[10px] uppercase tracking-[0.09em] text-[#64748b] font-semibold">
        {label}
      </div>
      <div className={`mt-1.5 font-editorial text-xl sm:text-2xl leading-none tabular-nums ${accent}`}>
        {value}
      </div>
      {sub && <div className="mt-2 text-[11px] text-[#486581] tabular-nums">{sub}</div>}
    </>
  );
  if (to) {
    return (
      <Link
        to={to}
        className="block bg-white border border-[#dde2e8] hover:border-[#2251ff]/50 transition-colors rounded-sm px-4 py-3.5"
      >
        {inner}
      </Link>
    );
  }
  return (
    <div className="bg-white border border-[#dde2e8] rounded-sm px-4 py-3.5">
      {inner}
    </div>
  );
}

const MAJOR_PARTNER_LABELS: Record<string, { en: string; zh: string }> = {
  USA: { en: "US", zh: "美" },
  CHN: { en: "China", zh: "中" },
  KOR: { en: "Korea", zh: "韩" },
  JPN: { en: "Japan", zh: "日" },
  TWN: { en: "Taiwan", zh: "台" },
  HKG: { en: "Hong Kong", zh: "港" },
};

const ISO3_TO_ISO2: Record<string, string> = {
  DEU: "DE", NLD: "NL", IRL: "IE", FRA: "FR", ITA: "IT", AUT: "AT",
  BEL: "BE", BGR: "BG", HRV: "HR", CYP: "CY", CZE: "CZ", DNK: "DK",
  EST: "EE", FIN: "FI", GRC: "GR", HUN: "HU", LVA: "LV", LTU: "LT",
  LUX: "LU", MLT: "MT", POL: "PL", PRT: "PT", ROU: "RO", SVK: "SK",
  SVN: "SI", ESP: "ES", SWE: "SE", SGP: "SG", HKG: "HK", TWN: "TW",
  JPN: "JP", KOR: "KR", CHN: "CN", USA: "US", GBR: "GB",
};

const EU27_ISO3 = new Set([
  "DEU", "NLD", "IRL", "FRA", "ITA", "AUT", "BEL", "BGR", "HRV", "CYP",
  "CZE", "DNK", "EST", "FIN", "GRC", "HUN", "LVA", "LTU", "LUX", "MLT",
  "POL", "PRT", "ROU", "SVK", "SVN", "ESP", "SWE",
]);

export function OverviewPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [hs6, setHs6] = useState("");
  const [period, setPeriod] = useState("");
  const [availablePeriods, setAvailablePeriods] = useState<string[]>([]);
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    api.overview(hs6, period)
      .then(result => {
        if (!current) return;
        setData(result);
        if (result.available_periods && result.available_periods.length > 0) {
          setAvailablePeriods(result.available_periods);
        }
      })
      .catch(err => { if (current) setError(err instanceof Error ? err.message : tr("Failed to load overview", "总览数据加载失败")); });
    return () => { current = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hs6, period]);

  const trendOption = useMemo<echarts.EChartsOption>(() => {
    const pts = data?.monthly_trend ?? [];
    const expLabel = chinese ? "出口（美元）" : "Exports (USD)";
    const impLabel = chinese ? "进口（美元）" : "Imports (USD)";
    const totLabel = chinese ? "合计（美元）" : "Total (USD)";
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
        data: [expLabel, impLabel, totLabel],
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
          name: expLabel,
          type: "bar",
          data: pts.map((p) => p.export_usd),
          itemStyle: { color: "#0f766e", borderRadius: [1, 1, 0, 0] },
          barMaxWidth: 28,
        },
        {
          name: impLabel,
          type: "bar",
          data: pts.map((p) => p.import_usd),
          itemStyle: { color: "#334e68", borderRadius: [1, 1, 0, 0] },
          barMaxWidth: 28,
        },
        {
          name: totLabel,
          type: "line",
          data: pts.map((p) => p.total_usd),
          smooth: false,
          symbolSize: 6,
          lineStyle: { color: "#2251ff", width: 2 },
          itemStyle: { color: "#2251ff" },
        },
      ],
    };
  }, [data, chinese]);

  if (error) {
    return (
      <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-6 text-[#b42318] text-sm">
        {tr(`Failed to load Executive Overview: ${error}`, `无法加载高管总览：${error}`)}
      </div>
    );
  }

  if (!data) {
    return <div className="py-12 text-center text-[#64748b] text-sm">{tr("Loading overview…", "正在加载总览…")}</div>;
  }

  const { kpis } = data;
  const lead = data.top_corridors[0];
  const latest = data.monthly_trend.at(-1);
  const prior = data.monthly_trend.at(-2);
  const change = latest && prior && prior.total_usd > 0 ? (latest.total_usd / prior.total_usd - 1) * 100 : null;

  // Data-driven reporter coverage summary computed strictly from active snapshot payload
  const allCorridors = data.all_corridors ?? data.top_corridors;
  const directReporterSet = new Set<string>();
  for (const c of allCorridors) {
    if (c.reporter) directReporterSet.add(c.reporter.toUpperCase());
  }
  const directReporterCodes = Array.from(directReporterSet).sort();
  const directEuCount = directReporterCodes.filter((c) => EU27_ISO3.has(c)).length;
  const allDirectAreEu = directReporterCodes.length > 0 && directEuCount === directReporterCodes.length;
  const directDisplayCodes = directReporterCodes.map((c) => ISO3_TO_ISO2[c] ?? c);
  const hasSgpWorldOnly =
    (data.country_map_values.some((v) => v.adm0_a3.toUpperCase() === "SGP") ||
      data.non_mappable_rail.some((r) => r.reporter.toUpperCase() === "SGP")) &&
    !directReporterSet.has("SGP");
  const hasHkgWorldOnly =
    (data.country_map_values.some((v) => v.adm0_a3.toUpperCase() === "HKG") ||
      data.non_mappable_rail.some((r) => r.reporter.toUpperCase() === "HKG")) &&
    !directReporterSet.has("HKG");
  const worldOnlyEn = [
    hasSgpWorldOnly ? "Singapore" : null,
    hasHkgWorldOnly ? "Hong Kong C&SD" : null,
  ].filter(Boolean);
  const worldOnlyZh = [
    hasSgpWorldOnly ? "新加坡" : null,
    hasHkgWorldOnly ? "香港统计处" : null,
  ].filter(Boolean);
  const worldOnlySuffixEn =
    worldOnlyEn.length > 0
      ? ` + ${worldOnlyEn.join(" & ")} World totals (no bilateral partner breakdown)`
      : "";
  const worldOnlySuffixZh =
    worldOnlyZh.length > 0
      ? ` + ${worldOnlyZh.join("、")}全球汇总（无双边伙伴明细）`
      : "";
  const partnerAdm0Set = new Set(
    (data.partner_map_values ?? []).map((p) => p.adm0_a3.toUpperCase())
  );
  const notablePartnerKeys = ["USA", "CHN", "KOR", "JPN", "TWN", "HKG"].filter(
    (k) => partnerAdm0Set.has(k) && !directReporterSet.has(k)
  );
  const partnerListEn =
    notablePartnerKeys.length > 1
      ? notablePartnerKeys
          .slice(0, -1)
          .map((k) => MAJOR_PARTNER_LABELS[k].en)
          .join(", ") +
        " & " +
        MAJOR_PARTNER_LABELS[notablePartnerKeys[notablePartnerKeys.length - 1]].en
      : notablePartnerKeys.map((k) => MAJOR_PARTNER_LABELS[k].en).join(", ");
  const partnerListZh = notablePartnerKeys.map((k) => MAJOR_PARTNER_LABELS[k].zh).join("、");
  const coverageTextEn =
    directReporterCodes.length > 0
      ? `Coverage: ${directReporterCodes.length} ${allDirectAreEu ? "EU " : ""}direct bilateral reporter${directReporterCodes.length === 1 ? "" : "s"} (${directDisplayCodes.join(", ")})${worldOnlySuffixEn}. ${notablePartnerKeys.length > 0 ? `${partnerListEn} appear as partner flows reported by active reporters — ` : ""}absent direct arcs (e.g. US↔CN) reflect unconnected reporter APIs/keys, not zero trade.`
      : "";
  const coverageTextZh =
    directReporterCodes.length > 0
      ? `覆盖范围：${directReporterCodes.length} 个${allDirectAreEu ? "欧盟" : ""}直报经济体（${directDisplayCodes.join("、")}）${worldOnlySuffixZh}。${notablePartnerKeys.length > 0 ? `${partnerListZh}以直报经济体对手方流向呈现；` : ""}缺失直连弧线（如美↔中）系尚未接入直报接口/密钥，并非无贸易。`
      : "";

  return (
    <div className="space-y-6">
      {/* Editorial Title Row */}
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {tr("Executive Briefing Dashboard", "高管简报总览")}
          </div>
          <h1 className="font-editorial text-2xl sm:text-[28px] text-[#051c2c] tracking-tight leading-tight">
            {tr("Global Memory Trade Intelligence", "全球存储贸易情报")}
          </h1>
          <p className="text-xs text-[#486581] mt-1">
            {chinese ? (
              <>
                HS 2022 基准（<span className="code-mono text-[#051c2c]">854232</span> 存储芯片；
                <span className="code-mono text-[#051c2c]">852351</span> 固态硬盘单列）· 847330 含非存储计算机零件 · 默认不含转口 · 最新月份：{" "}
                <span className="code-mono font-semibold text-[#051c2c]">{kpis.latest_period ?? "N/A"}</span>
              </>
            ) : (
              <>
                HS 2022 baseline (<span className="code-mono text-[#051c2c]">854232</span> Memory ICs;{" "}
                <span className="code-mono text-[#051c2c]">852351</span> SSD separate) · 847330 includes non-memory computer parts · Direct flows exclude re-exports by default · Latest period:{" "}
                <span className="code-mono font-semibold text-[#051c2c]">{kpis.latest_period ?? "N/A"}</span>
              </>
            )}
          </p>
        </div>
        <Link
          to="/trade"
          className="inline-flex items-center gap-1.5 rounded-sm bg-[#051c2c] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#132a42] transition-colors"
        >
          {tr("Open Trade Explorer", "打开贸易浏览器")}
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>

      <div className="flex flex-wrap gap-x-6 gap-y-2 items-center text-xs">
        <div className="flex flex-wrap gap-2 items-center">
          <strong>{tr("Product scope", "产品范围")}</strong>
          {[["", "All HS6", "全部"], ["core","ICs + storage","芯片与存储"],
            ["854232","854232 · Memory ICs","854232 · 存储芯片"], ["852351","852351 · Storage","852351 · 存储设备"],
            ["847330","847330 · Computer parts","847330 · 计算机零件"]].map(([code,en,zh]) =>
            <button type="button" key={code} aria-pressed={hs6===code} onClick={() => {
              if (code!==hs6) {setData(null);setHs6(code);}
            }} className={`border rounded-sm px-3 py-2 ${hs6===code?"bg-[#102a43] text-white":"bg-white"}`}>{chinese ? zh : en}</button>)}
        </div>
        {availablePeriods.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor="overview-period-select" className="font-semibold text-[#051c2c]">
              {tr("Time period", "时间周期")}
            </label>
            <select
              id="overview-period-select"
              value={period}
              onChange={(e) => {
                const next = e.target.value;
                if (next !== period) {
                  setPeriod(next);
                }
              }}
              className="border border-[#cbd5e1] rounded-sm bg-white px-2.5 py-1.5 text-xs text-[#051c2c] font-medium focus:outline-none focus:border-[#2251ff]"
            >
              <option value="">
                {tr(`All months (${availablePeriods[0]} – ${availablePeriods[availablePeriods.length - 1]})`, `全部月份（${availablePeriods[0]} – ${availablePeriods[availablePeriods.length - 1]}）`)}
              </option>
              {[...availablePeriods].reverse().map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
          </div>
        )}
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
                      <strong className="uppercase tracking-wider text-[10px]">
                        {tr("Failed / Missing:", "失败 / 缺失：")}
                      </strong>{" "}
                      <span className="code-mono">{failedSources.join(", ")}</span>
                    </span>
                  )}
                  {meta.stale_sources.length > 0 && (
                    <span>
                      <strong className="uppercase tracking-wider text-[10px]">
                        {tr("Stale:", "过期数据源：")}
                      </strong>{" "}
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
                  {tr("Vintages", "数据版本")}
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

      {/* Data-driven Reporter Coverage-Gap Transparency Strip */}
      {coverageTextEn && (
        <div className="rounded-sm border border-[#d6dde6] border-l-4 border-l-[#486581] bg-[#f4f6f9] px-4 py-2 text-[11px] leading-relaxed text-[#334e68]">
          {chinese ? coverageTextZh : coverageTextEn}
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <KpiCard
          label={
            chinese
              ? "双边申报总额（含买卖双侧）"
              : (kpis.gross_total_label ?? "Gross reported values, both sides")
          }
          value={fmtUsdMillions(kpis.total_trade_usd)}
          sub={fmtUsd(kpis.total_trade_usd)}
          accent="text-[#051c2c]"
        />
        <KpiCard
          label={tr("Exports (USD)", "出口额（美元）")}
          value={fmtUsdMillions(kpis.export_usd)}
          sub={
            kpis.net_balance_usd !== null
              ? tr(`Net: ${fmtUsdMillions(kpis.net_balance_usd)}`, `净差额：${fmtUsdMillions(kpis.net_balance_usd)}`)
              : tr("Net: Unavailable (mirror ≠ balance)", "净差额：不可用（镜像≠差额）")
          }
          accent="text-[#0f766e]"
        />
        <KpiCard
          label={tr("Imports (USD)", "进口额（美元）")}
          value={fmtUsdMillions(kpis.import_usd)}
          sub={
            kpis.observed_status_count !== undefined && kpis.usd_coverage_count !== undefined
              ? tr(
                  `Obs ${kpis.observed_status_count}/${kpis.observation_count} · USD ${kpis.usd_coverage_count}/${kpis.observation_count}`,
                  `观测 ${kpis.observed_status_count}/${kpis.observation_count} · 美元 ${kpis.usd_coverage_count}/${kpis.observation_count}`
                )
              : tr(`${kpis.observation_count} total rows`, `共 ${kpis.observation_count} 条记录`)
          }
          accent="text-[#334e68]"
        />
        <KpiCard
          label={tr("Exporter HHI", "出口集中度 HHI")}
          value={kpis.hhi !== null ? String(kpis.hhi) : "—"}
          sub={
            kpis.hhi_entity_count !== undefined
              ? `n=${kpis.hhi_entity_count} · ${formatHhiLabel(kpis.hhi_classification, chinese)}`
              : tr(
                  `Top-3: ${fmtPct(kpis.top3_share_pct)} · ${formatHhiLabel(kpis.hhi_classification, false)}`,
                  `前3占比：${fmtPct(kpis.top3_share_pct)} · ${formatHhiLabel(kpis.hhi_classification, true)}`
                )
          }
          to="/methodology"
        />
        <KpiCard
          label={tr("Mirror Triggers", "镜像差异触发")}
          value={String(kpis.mirror_triggers_count)}
          sub={tr(
            `of ${kpis.mirror_eligible_trigger_count ?? 0} eligible · ${kpis.mirror_valid_count ?? kpis.mirror_pairs_count} valid (${kpis.mirror_unmatched_count ?? 0} unmatched · ≥${kpis.mirror_trigger_threshold_pct ?? 10}%)`,
            `共 ${kpis.mirror_eligible_trigger_count ?? 0} 项可比 · ${kpis.mirror_valid_count ?? kpis.mirror_pairs_count} 有效对（${kpis.mirror_unmatched_count ?? 0} 未匹配 · ≥${kpis.mirror_trigger_threshold_pct ?? 10}%）`
          )}
          accent={kpis.mirror_triggers_count > 0 ? "text-[#b42318]" : "text-[#051c2c]"}
          to="/mirror"
        />
        <KpiCard
          label={tr("Issues / Stale", "校验问题 / 过期源")}
          value={`${kpis.validation_issues_count} / ${kpis.stale_sources_count}`}
          sub={tr(`Quarantined: ${kpis.quarantine_count}`, `已隔离：${kpis.quarantine_count}`)}
          accent={kpis.validation_issues_count > 0 ? "text-[#9a6700]" : "text-[#0f766e]"}
          to="/operator"
        />
      </div>

      {lead && <section className="grid md:grid-cols-2 gap-4 border-l-4 border-teal-600 bg-white p-4 text-sm">
        <div><div className="text-xs text-slate-500">{tr("Largest reported corridor", "最大双边流向")} · {lead.periods.length}M</div>
          <strong>{lead.flow_code === "import" ? lead.partner : lead.reporter} → {lead.flow_code === "import" ? lead.reporter : lead.partner} · {fmtUsdMillions(lead.value_usd)}</strong>
          <div className="text-xs text-slate-500">{lead.reporter} · {formatFlowLabel(lead.flow_code, chinese)}</div>
        </div>
        {change !== null && <div><div className="text-xs text-slate-500">{prior?.period_key} → {latest?.period_key}</div>
          <strong>{change > 0 ? "+" : ""}{change.toFixed(1)}% · {tr("Gross reported value", "申报总额")}</strong>
          <div className="text-xs text-slate-500">{tr("Partial coverage. Reporter and product mix can change.", "部分覆盖，受报告范围和产品结构影响")}</div>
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
              {tr("Monthly Direct Trade Trajectory (USD)", "月度直接贸易走势（美元）")}
            </h2>
            <p className="text-[11px] text-[#64748b] mt-0.5">
              {tr(
                "Exports, imports, and combined direct total — re-exports excluded per Q15",
                "出口、进口及直接贸易合计 — 按口径 Q15 排除转口"
              )}
            </p>
          </div>
          <EChartBox option={trendOption} height={260} />
          <div className="pt-2 mt-2 border-t border-[#edf0f4] text-[10px] text-[#64748b]">
            {tr("Source: Active snapshot", "来源：当前快照")} (<span className="code-mono">{data.snapshot_meta.snapshot_id}</span>) · {tr("Label:", "标签：")} {data.snapshot_meta.data_label}
          </div>
        </div>

        <div className="space-y-5">
          {/* Top Corridors */}
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
            <h2 className="font-editorial text-base text-[#051c2c] pb-2.5 mb-3 border-b border-[#edf0f4]">
              {tr("Top Bilateral Corridors", "主要双边流向")}
            </h2>
            {data.top_corridors.length === 0 ? (
              <div className="text-xs text-[#64748b]">{tr("No corridors available.", "暂无双边流向数据。")}</div>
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
                        {formatFlowLabel(c.flow_code, chinese)} · {tr(`${c.obs_count} row(s)`, `${c.obs_count} 条`)}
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
              {tr("Validation & Stale Alerts", "校验与过期告警")}
            </h2>
            {data.alerts.length === 0 && kpis.stale_sources_count === 0 ? (
              <div className="text-xs text-[#0f766e]">{tr("No active alerts in current snapshot.", "当前快照无活跃告警。")}</div>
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
                        {tr(
                          `${kpis.stale_sources_count} stale source(s)`,
                          `${kpis.stale_sources_count} 个过期数据源`
                        )}
                        {data.snapshot_meta.stale_sources.length > 0
                          ? `: ${data.snapshot_meta.stale_sources.join(", ")}`
                          : tr(" retained from prior snapshot.", "（沿用上一快照）。")}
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
        <h2 className="font-editorial text-lg">{tr("Trade unit values · USD/kg", "贸易单位价值 · 美元/公斤")}</h2>
        <p className="text-xs text-slate-600">{tr(
          "Bilateral value divided by reported weight, using only rows with valid mass. Changes can reflect product mix.",
          "仅含有效重量的双边记录，受产品组合影响。"
        )}</p>
        <EChartBox height={290} option={{
          legend:{type:"scroll"}, tooltip:{trigger:"axis",confine:true}, grid:{left:70,right:22,bottom:35,top:54},
          xAxis:{type:"category", data:data.monthly_trend.map(m=>m.period_key)}, yAxis:{type:"value",scale:true},
          series:[...new Set(data.mass_values.map(v=>v.hs6+" "+v.flow))].map(key=>{
            const [hs6, flow] = key.split(" ");
            return {
              type:"line" as const,
              name:`${hs6} ${formatFlowLabel(flow, chinese)}`,
              data:data.monthly_trend.map(m=>data.mass_values?.find(v=>
                v.hs6+" "+v.flow===key && v.period===m.period_key)?.usd_per_kg ?? null)
            };
          })
        }}/>
        <div className="mt-1.5 text-[10px] text-[#64748b] italic text-right">
          {tr("Note: y-axis does not start at zero.", "注：纵轴不从零开始。")}
        </div>
      </section>}
      {/* Readable Product Breakdown: DRAM / NAND / HBM / SSD */}
      {data.product_breakdown && data.product_breakdown.length > 0 && (
        <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="pb-2.5 mb-3 border-b border-[#edf0f4] flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="font-editorial text-base text-[#051c2c]">
                {tr("Memory Product Breakdown (Readable HS6 Categories)", "存储产品结构（HS6 分类）")}
              </h2>
              <p className="text-[11px] text-[#64748b] mt-0.5">
                {tr(
                  "Disjoint reported trade split across Memory ICs (DRAM / NAND / HBM), Solid-State / Flash Storage (SSD), and computer parts including modules",
                  "按互斥 HS6 税目拆分：存储芯片（DRAM / NAND / HBM）、固态/闪存设备（SSD）以及含模组在内的计算机零件"
                )}
              </p>
            </div>
            <Link
              to="/trade"
              className="text-xs font-medium text-[#2251ff] hover:underline"
            >
              {tr("Explore full dataset →", "浏览完整数据集 →")}
            </Link>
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
                        HS {p.hs6} · {tr(`${p.obs_count} rows`, `${p.obs_count} 条`)}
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
                      title={tr(`Exports: ${expPct}%`, `出口：${expPct}%`)}
                    />
                    <div
                      className="h-full bg-[#2251ff]"
                      style={{ width: `${100 - expPct}%` }}
                      title={tr(`Imports: ${100 - expPct}%`, `进口：${100 - expPct}%`)}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] tabular-nums">
                    <span className="text-[#0f766e] font-medium">
                      {tr("Out:", "出口：")} {fmtUsdMillions(p.export_usd)}
                    </span>
                    <span className="text-[#2251ff] font-medium">
                      {tr("In:", "进口：")} {fmtUsdMillions(p.import_usd)}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Standalone Export & Import Reporter Rankings */}
      {data.country_map_values.length > 0 && (
        <section className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {([
            {
              key: "export_usd" as const,
              title: tr("Export Ranking (Active Reporters)", "出口排名（当前报告方）"),
              barColor: "bg-[#0f766e]",
              textColor: "text-[#0f766e]",
            },
            {
              key: "import_usd" as const,
              title: tr("Import Ranking (Active Reporters)", "进口排名（当前报告方）"),
              barColor: "bg-[#334e68]",
              textColor: "text-[#334e68]",
            },
          ]).map((panel) => {
            const ranked = [...data.country_map_values]
              .filter((r) => r[panel.key] > 0)
              .sort((a, b) => b[panel.key] - a[panel.key])
              .slice(0, 8);
            const maxVal = ranked[0]?.[panel.key] || 1;
            return (
              <div key={panel.key} className="rounded-sm border border-[#dde2e8] bg-white p-5">
                <div className="flex items-baseline justify-between gap-2 pb-2.5 mb-3 border-b border-[#edf0f4]">
                  <h2 className="font-editorial text-base text-[#051c2c]">{panel.title}</h2>
                  <Link to="/trade" className="text-[11px] text-[#2251ff] hover:underline">
                    {tr("Explore →", "浏览 →")}
                  </Link>
                </div>
                {ranked.length === 0 ? (
                  <p className="text-xs text-[#64748b]">{tr("No rows available.", "暂无数据。")}</p>
                ) : (
                  <div className="space-y-2 text-xs">
                    {ranked.map((r, i) => (
                      <div key={`${panel.key}-${r.adm0_a3}`} className="flex items-center gap-2.5">
                        <span className="code-mono text-[10px] text-[#64748b] w-4 text-right tabular-nums">
                          {i + 1}
                        </span>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-2 mb-0.5">
                            <span className="font-medium text-[#051c2c] truncate">
                              {r.name} <span className="code-mono text-[10px] text-[#64748b]">({r.adm0_a3})</span>
                            </span>
                            <span className={`tabular-nums font-semibold shrink-0 ${panel.textColor}`}>
                              {fmtUsdMillions(r[panel.key])}
                            </span>
                          </div>
                          <div className="h-1.5 w-full bg-[#edf0f4] rounded-xs overflow-hidden">
                            <div
                              className={`h-full ${panel.barColor}`}
                              style={{ width: `${Math.max(2, (r[panel.key] / maxVal) * 100)}%` }}
                            />
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </section>
      )}

      {/* Compact Deferred Modules Strip */}
      {data.deferred_modules && data.deferred_modules.length > 0 && (
        <section className="rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2.5 mb-3 border-b border-[#edf0f4]">
            <div>
              <h2 className="font-editorial text-base text-[#051c2c]">
                {tr("Deferred V1.1 / Post-V1 Modules", "延期模块（V1.1 / 后续阶段）")}
              </h2>
              <p className="text-[11px] text-[#64748b] mt-0.5">
                {tr(
                  "Explicitly tracked outside V1 trade totals until licensing, data keys, or Gate approval are cleared.",
                  "在获得授权、API 密钥或门控审批前，明确记录并排除于 V1 贸易合计之外。"
                )}
              </p>
            </div>
            <div className="flex items-center gap-3 text-[11px]">
              <Link to="/evidence" className="text-[#2251ff] hover:underline">
                {tr("Source Evidence →", "信源证据 →")}
              </Link>
              <Link to="/methodology" className="text-[#2251ff] hover:underline">
                {tr("Methodology →", "方法论 →")}
              </Link>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {data.deferred_modules.map((m) => (
              <div
                key={m.id}
                className="rounded-sm border border-[#edf0f4] bg-[#fafbfc] p-3 text-xs space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#051c2c] truncate">{m.name}</span>
                  <span className="code-mono text-[10px] px-1.5 py-0.5 rounded-sm bg-[#eef2f6] text-[#486581] shrink-0">
                    {m.target_phase}
                  </span>
                </div>
                <p className="text-[11px] text-[#52606d] line-clamp-2">{m.missing_data_rationale}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      <Link to="/industry" className="block rounded-sm border border-[#dde2e8] p-5 bg-white text-[#2251ff] hover:border-[#2251ff]/50 transition-colors">
        {tr("Explore price, demand, capacity and company financials →", "查看产业周期、企业财务与产能 →")}
      </Link>
    </div>
  );
}
