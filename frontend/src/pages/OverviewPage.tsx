import { identifiedTechnology } from "../lib/memoryTechnology";
import { useLocation, useNavigationType, useSearchParams } from "react-router-dom";
import {
  compatibleCountingFromParams,
  compatibleHs6FromParams,
  normalizeDateRange,
} from "../lib/scopeParams";
import { useOverviewState } from "../useOverviewState";
import { ProvisionalImports } from "../components/ProvisionalImports";
import { economyName } from "../economyNames";
import { hs6Label } from "../lib/countryLabels";
import { CountryPairExplorer } from "../components/CountryPairExplorer";
import { CountingRule, type Counting } from "../components/CountingRule";
import { useI18n } from "../i18n";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import type * as echarts from "echarts";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { api } from "../lib/api";
import { TradeSummary } from "../components/TradeSummary";
import { fmtUsd, fmtUsdMillions } from "../lib/format";
import { formatFlowLabel } from "../lib/labels";
import { ChartChoices } from "../components/ChartControls";
import { EChartBox } from "../components/DeferredChart";
import { WorldMap, preloadWorld } from "../components/WorldMap";
import type { OverviewResponse } from "../types";

export function OverviewPage() {
  const location = useLocation();
  const navigationType = useNavigationType();
  const visitKeyRef = useRef(location.key);
  if (navigationType !== "REPLACE") {
    visitKeyRef.current = location.key;
  }
  return <OverviewVisit key={visitKeyRef.current} />;
}

function OverviewVisit() {
  // Start the map download alongside history. WorldMap handles retries and errors.
  useEffect(() => { void preloadWorld().catch(() => {}); }, []);
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [searchParams, setSearchParams] = useSearchParams();
  const initialDateRange = normalizeDateRange(
    searchParams.get("date_from"),
    searchParams.get("date_to")
  );
  const initialHs6 = compatibleHs6FromParams(searchParams);
  const initialCounting = compatibleCountingFromParams(searchParams) ?? "routes";
  const initialTimeframe =
    initialDateRange.dateFrom || initialDateRange.dateTo ? "custom" : "all";
  const [counting, setCounting] = useOverviewState<Counting>("OverviewPage.counting", initialCounting);
  const [hs6, setHs6] = useOverviewState<string>("OverviewPage.hs6", initialHs6);
  const [timeframe, setTimeframe] = useOverviewState<string>("OverviewPage.timeframe", initialTimeframe);
  const [fromMonth, setFromMonth] = useOverviewState<string>("OverviewPage.fromMonth", initialDateRange.dateFrom);
  const [toMonth, setToMonth] = useOverviewState<string>("OverviewPage.toMonth", initialDateRange.dateTo);
  const [availablePeriods, setAvailablePeriods] = useOverviewState<string[]>("OverviewPage.availablePeriods", []);
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [side, setSide] = useOverviewState<"imports" | "exports">("OverviewPage.side", "imports");
  const detail = (data?.cn8_breakdown ?? []).filter(row => row[side] > 0).sort((a,b) => b[side] - a[side]);
  const [hiddenProducts,setHiddenProducts] = useOverviewState<string[]>("OverviewPage.hiddenProducts", []);
  const effectiveHidden = detail.length && detail.every(item=>hiddenProducts.includes(item.cn8)) ? [] :
    hiddenProducts.filter(code=>detail.some(item=>item.cn8===code));
  const check = data?.cn8_checks?.[side];
  const identified = detail.filter(row => identifiedTechnology(row.label))
    .reduce((sum,row) => sum + row[side], 0);
  const denominator = detail.reduce((sum,row) => sum + row[side], 0);
  const flash = detail.filter(row => row.label.toUpperCase() === "FLASH");
  const flashValue = flash.reduce((sum,row) => sum + row[side], 0);
  const [allReports, setAllReports] = useOverviewState<boolean>("OverviewPage.allReports", false);
  const [loadingScope, setLoadingScope] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);

  const shiftMonths = (ym: string, delta: number): string => {
    const [y, m] = ym.split("-").map(Number);
    if (!y || !m) return ym;
    const total = y * 12 + (m - 1) + delta;
    const ny = Math.floor(total / 12);
    const nm = (total % 12) + 1;
    return `${ny}-${String(nm).padStart(2, "0")}`;
  };

  const latestMonth = availablePeriods.at(-1) ?? "";
  const spans: Record<string,number> = { "1m": 0, "3m": 2, "6m": 5, "1y": 11, "2y": 23, "3y": 35, "5y": 59 };
  const rangeEnd = timeframe === "custom" ? toMonth : timeframe === "all" ? "" : latestMonth;
  const rangeStart = timeframe === "custom" ? fromMonth : timeframe === "all" ? "" : (latestMonth ? shiftMonths(latestMonth, -spans[timeframe]) : "");
  const explorer = new URLSearchParams({ counting });
  if (rangeStart) explorer.set("date_from",rangeStart);
  if (rangeEnd) explorer.set("date_to",rangeEnd);
  if (hs6) explorer.set("hs_code",hs6);

  // Keep compatible Overview filters reflected in the URL so header navigation
  // and reloads preserve HS6/date/counting without remounting the visit.
  useEffect(() => {
    const next = new URLSearchParams(searchParams);
    if (hs6) next.set("hs6", hs6);
    else next.delete("hs6");
    if (counting && counting !== "routes") next.set("counting", counting);
    else next.delete("counting");
    if (timeframe === "all") {
      next.delete("date_from");
      next.delete("date_to");
    } else if (rangeStart || rangeEnd) {
      if (rangeStart) next.set("date_from", rangeStart);
      else next.delete("date_from");
      if (rangeEnd) next.set("date_to", rangeEnd);
      else next.delete("date_to");
    }
    if (next.toString() !== searchParams.toString()) {
      setSearchParams(next, { replace: true });
    }
  }, [hs6, counting, timeframe, rangeStart, rangeEnd, searchParams, setSearchParams]);

  useEffect(() => {
    let current = true;
    setLoadingScope(true);
    const req = api.overviewHistory(hs6,rangeStart,rangeEnd,counting);
    setError(null);
    req
      .then(result => {
        if (!current) return;
        setData(result);
        setLoadingScope(false);
        if (result.available_periods && result.available_periods.length > 0) {
          setAvailablePeriods(prev =>
            result.available_periods!.length >= prev.length ? result.available_periods! : prev
          );
        }
      })
      .catch(err => {
        if (current) {
          setLoadingScope(false);
          setError(err instanceof Error ? err.message : tr("Failed to load overview", "总览数据加载失败"));
        }
      });
    return () => { current = false; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hs6, rangeStart, rangeEnd, counting, retry]);

  const comparison = data?.comparable_trend;
  const fixed = !!comparison?.monthly.length && !allReports;
  const filteredTrend = fixed ? comparison.monthly : data?.monthly_trend ?? [];

  const massPeriods = useMemo(() => Array.from(new Set([
    ...(data?.monthly_trend ?? []).map(row => row.period_key),
    ...(data?.mass_values ?? []).map(row => row.period),
  ])).sort(), [data?.monthly_trend, data?.mass_values]);
  const massOption = useMemo<echarts.EChartsOption>(() => {
    const groups = new Map<string, Map<string, number>>();
    for (const row of data?.mass_values ?? []) {
      const key = row.hs6 + " " + row.flow;
      const periods = groups.get(key) ?? new Map<string,number>();
      if (!periods.has(row.period)) periods.set(row.period, row.usd_per_kg);
      groups.set(key, periods);
    }
    return {
      legend:{type:"scroll"}, tooltip:{trigger:"axis",confine:true},
      grid:{left:70,right:22,bottom:35,top:54},
      xAxis:{type:"category", data:massPeriods},
      yAxis:{type:"value",scale:true},
      series:Array.from(groups, ([id,periods])=>{
        const [code, flow] = id.split(" ");
        return {
          id, type:"line" as const,
          name: `${hs6Label(code, chinese)} · ${formatFlowLabel(flow, chinese)}`,
          data:massPeriods.map(period=>periods.get(period) ?? null),
        };
      }),
    };
  }, [data?.mass_values, massPeriods, chinese]);

  const trendOption = useMemo<echarts.EChartsOption>(() => {
    const pts = filteredTrend;
    const expLabel = chinese ? "出口（美元）" : "Exports (USD)";
    const impLabel = data?.counting === "routes" ? tr("Import gap fills", "进口补充额") : tr("Imports (USD)", "进口（美元）");
    const totLabel = chinese ? "合计（美元）" : "Total (USD)";
    return {
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        confine: true,
        renderMode: "richText",
        formatter: (items) => {
          const rows = Array.isArray(items) ? items : [items];
          const point = pts[rows[0]?.dataIndex];
          if (!point) return "";
          const lines = [point.period_key, ...rows.map(item =>
            String(item.marker ?? "") + item.seriesName + "   " + fmtUsd(Number(item.value)))];
          const change = comparison?.coverage_changes?.[point.period_key];
          if (change) {
            lines.push(tr("Reporting changes vs previous month", "与上月相比的申报变化"));
            if (change.lost.length) lines.push(tr("Lost series · ", "缺少序列 · ") + change.lost.join(", "));
            if (change.added.length) lines.push(tr("Added series · ", "新增序列 · ") + change.added.join(", "));
            lines.push(fixed ? tr("Chart uses continuous series only", "图表仅使用连续申报序列")
              : tr("Coverage affects the total", "覆盖变化影响总额"));
          }
          return lines.join("\n");
        },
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
      grid: { left: 78, right: 16, top: 36, bottom: 28 },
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
          id: "exports", name: expLabel,
          type: "bar",
          data: pts.map((p) => p.export_usd),
          itemStyle: { color: "#0f766e", borderRadius: [1, 1, 0, 0] },
          barMaxWidth: 28,
        },
        {
          id: "imports", name: impLabel,
          type: "bar",
          data: pts.map((p) => p.import_usd),
          itemStyle: { color: "#334e68", borderRadius: [1, 1, 0, 0] },
          barMaxWidth: 28,
        },
        {
          id: "total", name: totLabel,
          type: "line",
          data: pts.map((p) => p.total_usd),
          smooth: false,
          symbolSize: 6,
          lineStyle: { color: "#2251ff", width: 2 },
          itemStyle: { color: "#2251ff" },
        },
      ],
    };
  }, [filteredTrend, chinese, data?.counting, comparison, fixed]);

  if (error) {
    return (
      <div role="alert" className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-6 text-[#b42318] text-sm flex flex-wrap items-center justify-between gap-3">
        <span>{tr(`Failed to load Executive Overview: ${error}`, `无法加载高管总览：${error}`)}</span>
        <button
          type="button"
          onClick={() => setRetry((n) => n + 1)}
          className="rounded-sm border border-[#f3c6c2] bg-white px-3 py-1.5 text-xs font-medium text-[#b42318] hover:bg-[#fef3f2]"
        >
          {tr("Retry", "重试")}
        </button>
      </div>
    );
  }

  if (!data) {
    return <div className="py-12 text-center text-[#64748b] text-sm">{tr("Loading overview…", "正在加载总览…")}</div>;
  }

  const { kpis } = data;
  const single = data.counting === "routes";
  const first = filteredTrend.at(0);
  const last = filteredTrend.at(-1);
  const change = first && last && first !== last && first.total_usd > 0 && (!comparison || fixed)
    ? 100 * (last.total_usd / first.total_usd - 1) : null;
  const begin = rangeStart || data.available_periods?.[0] || data.monthly_trend[0]?.period_key;
  const end = rangeEnd || latestMonth || data.monthly_trend.at(-1)?.period_key;
  const dateLabel = begin && end ? (begin === end
    ? `${begin}-01 – ${end}-${new Date(Number(end.slice(0,4)),Number(end.slice(5)),0).getDate()}`
    : `${begin} – ${end}`) : "";
  const controls = (
    <section className="border-b border-[#dde2e8] bg-white px-4 py-3 space-y-2.5 text-xs">
        <div className="flex flex-wrap items-center gap-3">
          <span className="w-24 shrink-0 text-[10px] font-semibold uppercase tracking-[0.1em] text-[#486581]">
            {tr("Product scope", "产品范围")}
          </span>
          <div className="flex flex-wrap items-center gap-1 sm:gap-0 sm:rounded-sm sm:border sm:border-[#cbd5e1] sm:bg-[#f8fafc] sm:overflow-hidden sm:divide-x sm:divide-[#cbd5e1]">
            {([
              ["", "All HS6", "全部"],
              ["core", "ICs + Storage", "芯片与存储"],
              ["854232", "854232 · Memory ICs", "854232 · 存储芯片"],
              ["852351", "852351 · Solid-state storage", "852351 · 固态存储"],
              ["847330", "847330 · Computer parts", "847330 · 计算机零件"],
            ] as const).map(([code, en, zh]) => (
              <button
                type="button"
                key={code}
                aria-pressed={hs6 === code}
                onClick={() => {
                  if (code !== hs6) {
                    setHs6(code);
                  }
                }}
                className={`px-3 py-1.5 font-medium transition-colors max-sm:rounded-sm max-sm:border ${
                  hs6 === code
                    ? "bg-[#102a43] text-white max-sm:border-[#102a43]"
                    : "bg-white text-[#334e68] hover:bg-[#f1f5f9] max-sm:border-[#cbd5e1]"
                }`}
              >
                {chinese ? zh : en}
              </button>
            ))}
          </div>
          {data.counting && <CountingRule value={counting} onChange={setCounting}/>}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[#edf0f4]">
          <div className="flex flex-wrap items-center gap-3">
            <span className="w-24 shrink-0 text-[10px] font-semibold uppercase tracking-[0.1em] text-[#486581]">
              {tr("Time frame", "时间范围")}
            </span>
            <div className="flex flex-wrap items-center gap-1 sm:gap-0 sm:rounded-sm sm:border sm:border-[#cbd5e1] sm:bg-[#f8fafc] sm:overflow-hidden sm:divide-x sm:divide-[#cbd5e1]">
              {([
                ["1m", "1M", "1月"],
                ["3m", "Quarter", "季度"],
                ["6m", "Half Year", "半年"],
                ["1y", "1Y", "1年"],
                ["2y", "2Y", "2年"],
                ["3y", "3Y", "3年"],
                ["5y", "5Y", "5年"],
                ["all", "All", "全部"],
              ] as const).map(([key, en, zh]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={timeframe === key}
                  onClick={() => {
                    setTimeframe(key);
                    setFromMonth("");
                    setToMonth("");
                  }}
                  className={`px-3 py-1.5 font-medium transition-colors max-sm:rounded-sm max-sm:border ${
                    timeframe === key
                      ? "bg-[#102a43] text-white max-sm:border-[#102a43]"
                      : "bg-white text-[#334e68] hover:bg-[#f1f5f9] max-sm:border-[#cbd5e1]"
                  }`}
                >
                  {chinese ? zh : en}
                </button>
              ))}
            </div>
            <span
              data-overview-date-range
              className="inline-flex items-center rounded-sm border border-[#dde2e8] bg-[#f8fafc] px-2.5 py-1 text-[11px] font-medium tabular-nums text-[#334e68]"
            >
              {dateLabel || tr("All periods", "全部月份")}
            </span>
          </div>
          <form className="flex flex-wrap items-center gap-1.5" key={[timeframe,begin,end].join("/")}
            onSubmit={event => {
              event.preventDefault();
              const form = event.currentTarget;
              const start = form.elements.namedItem("start") as HTMLInputElement;
              const finish = form.elements.namedItem("finish") as HTMLInputElement;
              if (start.value > finish.value) {
                finish.setCustomValidity(tr("End month must be on or after the start month.", "结束月份不能早于起始月份。"));
                finish.reportValidity();
                return;
              }
              setFromMonth(start.value);
              setToMonth(finish.value);
              setTimeframe("custom");
            }}
            onInput={event => {
              (event.currentTarget.elements.namedItem("finish") as HTMLInputElement).setCustomValidity("");
            }}>
            {(["start","finish"] as const).map(field => (
              <label key={field} className="flex items-center gap-1.5">
                {field === "finish" && <span aria-hidden="true">–</span>}
                {chinese ? (
                  <select required name={field} aria-label={field === "start" ? "起始月份" : "结束月份"}
                    defaultValue={field === "start" ? begin : end}
                    className="rounded-sm border border-[#cbd5e1] bg-white px-2 py-1 text-xs">
                    {availablePeriods.map(month => <option key={month} value={month}>{month.replace("-", "年")}月</option>)}
                  </select>
                ) : <input required type="month" name={field}
                  min={availablePeriods[0]} max={latestMonth || undefined}
                  defaultValue={field === "start" ? begin : end}
                  aria-label={field === "start" ? tr("From month","起始月份") : tr("To month","结束月份")}
                  className="rounded-sm border border-[#cbd5e1] bg-white px-2.5 py-1 text-xs text-[#132a42] focus:outline-none focus:border-[#2251ff]"/>}
              </label>
            ))}
            <button type="submit" className="rounded-sm bg-[#102a43] px-3 py-1.5 text-white hover:bg-[#234664]">
              {tr("Apply dates","应用日期")}
            </button>
          </form>
        </div>
      </section>
  );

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
                <span className="code-mono text-[#051c2c]">852351</span> 固态存储，含 SSD）· 847330 含非存储计算机零件 · 最新月份：{" "}
                <span className="code-mono font-semibold text-[#051c2c]">{kpis.latest_period ?? "N/A"}</span>
              </>
            ) : (
              <>
                HS 2022 baseline (<span className="code-mono text-[#051c2c]">854232</span> Memory ICs;{" "}
                <span className="code-mono text-[#051c2c]">852351</span> solid-state storage, including SSDs) · 847330 includes non-memory computer parts · Latest period:{" "}
                <span className="code-mono font-semibold text-[#051c2c]">{kpis.latest_period ?? "N/A"}</span>
              </>
            )}
          </p>
          <ProvisionalImports months={data.provisional_jp_imports} />
          {data.local_preview && (!hs6 || hs6==="854232" || hs6==="core") && (
            <p className="mt-1 text-xs text-[#486581]">
              {tr("Local UN Comtrade preview · 854232 months loaded", "本地联合国商品贸易预览 · 已加载 854232 月数")}
              {" · "}{Object.entries(data.preview_months??{}).map(([code,n])=>code+" "+n).join(" · ")}
              {" · "}{tr("Partial coverage, may include re-exports", "覆盖不完整，可能包含转口")}
            </p>
          )}
        </div>
        <Link
          to={`/trade?${explorer.toString()}`}
          className="inline-flex items-center gap-1.5 rounded-sm bg-[#051c2c] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#132a42] transition-colors"
        >
          {tr("Open Trade Explorer", "打开贸易浏览器")}
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      </div>

      <TradeSummary data={data} period={loadingScope ? tr("Updating…","更新中…") : dateLabel} />

      <WorldMap
        corridorQuery={new URLSearchParams({hs6, date_from:rangeStart, date_to:rangeEnd}).toString()}
        values={data.country_map_values}
        partnerValues={data.partner_map_values}
        leaders={data.leading_routes ?? []}
        links={data.partner_routes ?? []}
        controls={controls}
        dateLabel={dateLabel}
        loading={loadingScope}
        nonMappable={data.non_mappable_rail}
      />

      {/* Monthly Trend + Corridors + Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="pb-3 mb-3 border-b border-[#edf0f4] flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="font-editorial text-base text-[#051c2c]">
                {tr("Monthly Direct Trade Trajectory (USD)", "月度直接贸易走势（美元）")}
              </h2>
              <p className="text-[11px] text-[#64748b] mt-0.5">
                {single ? tr("Each month and product uses the exporter’s value for each direction. Imports fill missing reports.",
                  "按月、产品及流向优先采用出口申报值，缺失时采用进口申报值。")
                  : tr("Both sides may report the same movement.", "双方可能申报同一笔流动。")}
              </p>
            </div>
          </div>
          {comparison && <div className="mb-3 text-xs text-slate-600">
            {!!comparison.monthly.length && <div className="inline-flex gap-1 rounded border border-slate-200 p-1 mb-2">
              {[false,true].map(raw=><button key={String(raw)} type="button" aria-pressed={allReports===raw}
                onClick={()=>setAllReports(raw)} className="px-2 py-1 rounded-sm aria-pressed:bg-[#102a43] aria-pressed:text-white">
                {raw ? tr("All reports","全部申报") : tr("Consistent coverage","连续覆盖")}
              </button>)}
            </div>}
            <p>{fixed ? tr(`Chart uses ${comparison.reporter_count} reporters with monthly data for the same products and directions. Totals above use all reports.`,
              `图表按产品及流向使用每月连续申报的 ${comparison.reporter_count} 个报告方，上方总额使用全部申报。`)
              : tr("Coverage changes can cause abrupt changes in totals.","报告覆盖范围变化可能导致总额突变。")}</p>
            <p>{tr("Incomplete series","申报不完整")} · {comparison.incomplete_reporters.join(", ")}</p>
          </div>}
          {change !== null && <div className="mb-2 text-xs tabular-nums text-slate-600" data-trend-change>
            {first?.period_key} → {last?.period_key} · {tr("First to last month", "首月至末月")} <strong>{change>0?"+":""}{change.toFixed(1)}%</strong>
          </div>}
          <EChartBox option={trendOption} height={260} />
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
          {(data.alerts.length > 0 || kpis.stale_sources_count > 0) && <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
            <h2 className="font-editorial text-base text-[#051c2c] pb-2.5 mb-3 border-b border-[#edf0f4]">
              {tr("Validation & Stale Alerts", "校验与过期告警")}
            </h2>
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
          </div>}
        </div>
      </div>

      {!!data.mass_values?.length && <section className="rounded-sm border border-[#dde2e8] bg-white p-5">
        <div className="pb-2.5 mb-2 border-b border-[#edf0f4] flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2 className="font-editorial text-base text-[#051c2c]">{tr("Trade unit values · USD/kg", "贸易单位价值 · 美元/公斤")}</h2>
            <p className="text-[11px] text-[#64748b] mt-0.5">{tr(
              "Total trade value divided by total weight for reports with valid weights. Product mix and coverage can shift this ratio even if chip prices stay flat.",
              "仅纳入重量有效的记录，用总货值除以总重量。即使芯片价格不变，产品结构和覆盖范围的变化也会影响这一比值。"
            )}</p>
            {fixed && <p className="text-[11px] text-[#64748b] mt-0.5">{tr(
              "This chart includes eligible reports even when the trend above is limited to continuous series.",
              "即使上方趋势图仅显示连续申报序列，本图仍纳入所有重量有效的申报记录。"
            )}</p>}
            {data.mass_values.some(row => row.coarse_comext) && (
              <p className="text-[11px] text-[#64748b] mt-0.5">{tr(
                "Some EU weights appear in 100 kg steps before 2010 and Belgian weights through 2013. Small shipments can be missing from this ratio.",
                "2010 年前部分欧盟数据以及截至 2013 年的比利时数据以 100 公斤为单位记录重量。小批量货物可能未计入这一比值。"
              )}</p>
            )}
          </div>
          {massPeriods.length > 0 && (
            <span className="code-mono text-[11px] font-medium text-[#334e68] bg-[#f1f5f9] border border-[#dde2e8] rounded-sm px-2 py-0.5">
              {massPeriods.length === 1 ? massPeriods[0] : `${massPeriods[0]} → ${massPeriods[massPeriods.length - 1]}`}
            </span>
          )}
        </div>
        <EChartBox height={290} option={massOption}/>
      </section>}
      {/* Readable Product Breakdown: HS6 Memory Categories */}
      {data.product_breakdown && data.product_breakdown.length > 0 && (
        <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="pb-2.5 mb-3 border-b border-[#edf0f4] flex flex-wrap items-baseline justify-between gap-2">
            <div>
              <h2 className="font-editorial text-base text-[#051c2c]">
                {tr("Memory Product Breakdown (HS6 Categories)", "存储产品结构（HS6 分类）")}
              </h2>
              <p className="text-[11px] text-[#64748b] mt-0.5">
                {tr(
                  "HS 854232 combines DRAM, NAND/NOR Flash, SRAM, and HBM; splitting DRAM vs. Flash requires 8-/10-digit national codes (CN8/HS10/HSK10). HBM is not separated in customs codes.",
                  "HS 854232 合并统计 DRAM、NAND/NOR 闪存、SRAM 与 HBM；拆分 DRAM 与闪存需 8/10 位国家税号（CN8/HS10/HSK10），海关口径不单列 HBM。"
                )}
              </p>
            </div>
            <Link
              to={`/trade?${explorer.toString()}`}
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
                        {chinese ? ({
                          "854232": "各类存储芯片",
                          "852351": "固态存储设备（含固态硬盘）",
                          "847330": "计算机零部件（含内存模组，宽口径代理指标）",
                        } as Record<string,string>)[p.hs6] ?? p.label : p.label}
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

      {data.cn8_breakdown && data.cn8_breakdown.length > 0 && (
        <section className="rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="pb-2.5 mb-3 border-b border-[#edf0f4] flex items-baseline justify-between gap-2">
            <div>
              <h2 className="font-editorial text-base text-[#051c2c]">
                {tr("Memory IC Detail (Eurostat CN8)", "存储芯片明细（Eurostat CN8）")}
              </h2>
              <p className="text-[11px] text-[#64748b] mt-0.5">
                {tr("CN8 groups NAND and NOR under Flash. Their individual values are unknown. Mixed packages and unspecified ICs cannot be split by technology. HBM is not reported separately.", "CN8 将 NAND 和 NOR 合并计入闪存，无法确定各自金额。混合封装和未细分芯片无法按技术分配。海关编码不单列 HBM。")}
              </p>
              {data.cn8_breakdown[0].start < "2017-01" && (
                <p className="text-[11px] text-[#64748b] mt-1">
                  {tr("Through 2016, CN 85423210 covers multichip ICs. From 2017, 85423219 covers multichip ICs and 85423211 identifies multi-component ICs separately. Historical Netherlands Antilles declarations are excluded from this breakdown.",
                    "截至 2016 年，多芯片集成电路使用 CN 85423210。自 2017 年起，多芯片集成电路使用 85423219，多元件集成电路另列为 85423211。本明细不含原荷属安的列斯的申报记录。")}
                </p>
              )}
            </div>
            <span className="code-mono text-[10px] text-[#64748b]">DS-045409 · {data.cn8_vintage ?? tr("not loaded", "未加载")}</span>
          </div>
          <div className="flex flex-wrap justify-between gap-2 text-xs text-[#486581] mb-4">
            <span>{tr("EU declarations by value · Not global market share", "欧盟申报金额占比 · 非全球市场份额")}</span>
            <span className="tabular-nums">{data.cn8_breakdown[0].start} – {data.cn8_breakdown[0].end}</span>
          </div>
          <div className="space-y-4">
            <div className="flex gap-2 text-xs">
              {(["imports","exports"] as const).map(key => <button key={key} aria-pressed={side===key}
                className="rounded border px-3 py-1.5 transition-colors aria-pressed:bg-[#102a43] aria-pressed:text-white"
                onClick={() => setSide(key)}>{key==="imports" ? tr("Imports","进口") : tr("Exports","出口")}</button>)}
            </div>
            {denominator > 0 && <div className="rounded bg-[#f1f6fa] px-4 py-3 text-xs text-[#334e68] tabular-nums">
              <div className="flex flex-wrap gap-x-6 gap-y-1">
                <span>{tr("Detailed declarations","明细申报额")} <strong>{fmtUsdMillions(denominator)}</strong></span>
                <span>{tr("Technology identified","可识别技术")} <strong>{(100 * identified / denominator).toFixed(1)}%</strong></span>
                <span>{tr("Mixed or unspecified","混合或未细分")} <strong>{(100 - 100 * identified / denominator).toFixed(1)}%</strong></span>
              </div>
              {flashValue > 0 && <p className="mt-2">
                {tr("Flash · NAND/NOR split unavailable","闪存 · 无法区分 NAND 与 NOR")} <strong>{fmtUsdMillions(flashValue)} · {(100 * flashValue / denominator).toFixed(1)}%</strong>
                {" · CN8 "}{flash.map(row => row.cn8).sort().join(" + ")}
              </p>}
              {check && <details className="mt-2">
                <summary className="cursor-pointer">{tr("HS6 comparison","HS6 对账")} · {check.months} {tr("shared months","个共同月份")} · {check.shortfall || check.excess
                  ? tr("Unmatched value","未匹配金额") + " " + fmtUsdMillions(check.shortfall + check.excess)
                  : tr("Values match","金额一致")}</summary>
                <p className="mt-2">854232 {fmtUsdMillions(check.parent)} · CN8 {fmtUsdMillions(check.detail)} · {tr("Shortfall","缺额")} {fmtUsdMillions(check.shortfall)} · {tr("Excess","超额")} {fmtUsdMillions(check.excess)}</p>
                <p>{tr("Compared by month, reporter and partner. Shares use detailed declarations only. No difference is assigned to a technology.", "按月份、申报方与伙伴逐项核对。占比仅依据明细申报金额，差额不分配至任何技术。")}</p>
              </details>}
            </div>}
            {!denominator && <p>{tr("No positive values reported","无正值记录")}</p>}
            <ChartChoices names={detail.map(item=>item.cn8)}
              label={tr("Visible CN8 codes","显示的 CN8 编码")}
              labels={detail.map(item=>item.cn8+" · "+item.label)}
              hidden={effectiveHidden} onChange={setHiddenProducts} />
            {effectiveHidden.length>0 && <p className="text-xs text-slate-600">{tr("Shares still use all detailed declarations.","占比仍以全部明细申报额为基准。")}</p>}
            {detail.filter(item=>!effectiveHidden.includes(item.cn8)).map(item => (
              <div key={item.cn8} className="grid grid-cols-[1fr_auto] sm:grid-cols-[12rem_1fr_4rem_8rem] items-center gap-x-4 gap-y-1 text-sm tabular-nums">
                <span className="font-medium text-[#051c2c]" title={item.cn8}>
                  {tr(item.label, ({
                    "Flash":"闪存", "Multi-component ICs":"多元件集成电路", "Multichip ICs":"多芯片集成电路",
                    "Non-flash EEPROM":"非闪存 EEPROM", "Unspecified ICs":"未细分存储芯片","Unallocated (XX)":"未分配（XX）", "UV EPROM":"紫外线可擦除 EPROM"
                  } as Record<string,string>)[item.label] ?? item.label)}
                  <small className="block font-mono text-[#64748b]">{item.cn8}</small>
                </span>
                <div aria-hidden="true" className="row-start-2 sm:row-start-auto h-3 bg-[#edf2f7] rounded-sm overflow-hidden">
                  <div className="h-full rounded-sm motion-safe:transition-[width] duration-500" style={{
                    width: `${100 * item[side] / denominator}%`,
                    backgroundColor: item.label === "DRAM" ? "#2251ff" : item.label === "Flash" ? "#0f766e" : item.label === "SRAM" ? "#7050b5" : "#73879b"
                  }}/>
                </div>
                <strong className="text-right">{(100 * item[side] / denominator < 0.1 ? "<0.1" : (100 * item[side] / denominator).toFixed(1))}%</strong>
                <span className="text-right text-[#486581]">{fmtUsdMillions(item[side])}</span>
                {!!item.capacity?.length && <details className="col-span-full text-xs text-[#486581]">
                  <summary className="cursor-pointer w-fit hover:underline">{tr("Capacity per package","每封装容量")}</summary>
                  {item.capacity.filter(part => part[side] > 0).map(part =>
                    <div key={part.code} className="mt-1 flex justify-between rounded bg-[#f5f8fa] px-3 py-2">
                      <span>{part.code} · {part.above_512_mbit ? ">" : "≤"} 512 Mbit</span>
                      <span>{(100 * part[side] / item[side]).toFixed(1)}% {tr("of","占")} {item.label} · {fmtUsdMillions(part[side])}</span>
                    </div>)}
                </details>}
              </div>
            ))}
          </div>
        </section>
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
                  <Link to={`/trade?${explorer.toString()}`} className="text-[11px] text-[#2251ff] hover:underline">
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
                              {economyName(r.adm0_a3,r.name,chinese)} <span className="code-mono text-[10px] text-[#64748b]">({r.adm0_a3})</span>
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

      <CountryPairExplorer />

      <Link to="/industry" className="block rounded-sm border border-[#dde2e8] p-5 bg-white text-[#2251ff] hover:border-[#2251ff]/50 transition-colors">
        {tr("Explore price, demand, capacity and company financials →", "查看产业周期、企业财务与产能 →")}
      </Link>
    </div>
  );
}
