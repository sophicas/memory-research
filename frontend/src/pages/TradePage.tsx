import { pairPath } from "../lib/corridor";
import { REPORTING_COUNTRIES, RouteSource } from "../components/RouteSource";
import { iso2ToName, formatCountryOption } from "../lib/countryLabels";
import { economyName } from "../economyNames";
import { CountingRule } from "../components/CountingRule";
import { SearchableCountrySelect } from "../components/SearchableCountrySelect";
import { useI18n } from "../i18n";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import * as Tabs from "@radix-ui/react-tabs";
import * as Dialog from "@radix-ui/react-dialog";
import {
  useReactTable,
  getCoreRowModel,
  flexRender,
  createColumnHelper,
} from "@tanstack/react-table";
import type * as echarts from "echarts";
import { ArrowUpDown, Download, Filter, Info, RotateCcw, Search, X } from "lucide-react";
import { api } from "../lib/api";
import { fmtNumber, fmtPct, fmtUsd, fmtUsdMillions } from "../lib/format";
import { formatFlowLabel, formatHhiLabel } from "../lib/labels";
import { EChartBox } from "../components/EChartBox";
import { StatusBadge } from "../components/StatusBadge";
import type { TradeObservation, TradeResponse } from "../types";

const FILTER_KEYS = [
  "date_from",
  "date_to",
  "origin",
  "destination",
  "reporter",
  "partner",
  "flow",
  "hs_code",
  "product_group",
  "source_id",
  "valuation_basis",
  "status",
  "frequency",
  "classification_revision",
  "customs_regime",
  "country_group",
  "search",
] as const;

type FilterKey = (typeof FILTER_KEYS)[number];

const FILTER_LABELS: Record<FilterKey, { en: string; zh: string }> = {
  date_from: { en: "Date From", zh: "起始月份" },
  date_to: { en: "Date To", zh: "结束月份" },
  origin: { en: "Origin", zh: "起运地" },
  destination: { en: "Destination", zh: "目的地" },
  reporter: { en: "Reporter", zh: "报告经济体" },
  partner: { en: "Partner", zh: "贸易伙伴" },
  flow: { en: "Flow", zh: "贸易流向" },
  hs_code: { en: "HS Code", zh: "HS 编码" },
  product_group: { en: "Product Group", zh: "产品组" },
  source_id: { en: "Source ID", zh: "数据源 ID" },
  valuation_basis: { en: "Valuation", zh: "估价口径" },
  status: { en: "Status", zh: "状态" },
  frequency: { en: "Frequency", zh: "频率" },
  classification_revision: { en: "Classification", zh: "分类版本" },
  customs_regime: { en: "Customs Regime", zh: "贸易制度" },
  country_group: { en: "Country Group", zh: "经济体分组" },
  search: { en: "Search", zh: "搜索" },
};

const columnHelper = createColumnHelper<TradeObservation>();

export function TradePage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState<TradeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [selectedRow, setSelectedRow] = useState<TradeObservation | null>(null);
  const [compareMode, setCompareMode] = useState<"line" | "area" | "bar" | "indexed">("line");

  const routes = data ? data.counting === "routes" : searchParams.get("counting") !== "declarations";
  const countries = [...new Set([...REPORTING_COUNTRIES, ...(data?.facets?.reporters ?? []), ...(data?.facets?.partners ?? [])])].sort();
  const endpoint = (row: TradeObservation, first: boolean) => {
    const fromReporter = first !== (routes && row.flow_code === "import");
    const code = fromReporter ? row.reporter_code_native : row.partner_code_native;
    const name = fromReporter ? row.reporter_name_native : row.partner_name_native;
    return <div>
      <div className="font-medium text-slate-900">{code?.length === 2 ? iso2ToName(code, chinese) : economyName(code, name, chinese)}</div>
      <div className="code-mono text-[10px] text-slate-500">{code}</div>
    </div>;
  };

  const sortBy = searchParams.get("sort_by") ?? "period_key";
  const sortDir = (searchParams.get("sort_dir") ?? "desc") as "asc" | "desc";
  const page = Number(searchParams.get("page") ?? "1") || 1;

  useEffect(() => {
    let current=true;
    setLoading(true);
    setError(null);
    api
      .trade(searchParams)
      .then((res) => current && setData(res))
      .catch((err) => current && setError(err instanceof Error ? err.message : tr("Failed to query trade data", "贸易数据查询失败")))
      .finally(() => { if(current) setLoading(false); });
    return () => {current=false;};
  }, [searchParams, retry]);

  const updateFilter = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (!value || value.trim() === "") {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    if (key === "hs_code") next.delete("product_group");
    if (key === "product_group") next.delete("hs_code");
    if (key !== "page") next.set("page", "1");
    setSearchParams(next, { replace: true });
  };

  const resetFilters = () => {
    setSearchParams(new URLSearchParams(), { replace: true });
  };

  const toggleSort = (col: string) => {
    const next = new URLSearchParams(searchParams);
    if (sortBy === col) {
      next.set("sort_dir", sortDir === "asc" ? "desc" : "asc");
    } else {
      next.set("sort_by", col);
      next.set("sort_dir", "desc");
    }
    setSearchParams(next, { replace: true });
  };

  const activeChips = FILTER_KEYS.filter((k) => {
    const v = searchParams.get(k);
    return v !== null && v.trim() !== "";
  }).map((k) => ({ key: k, value: searchParams.get(k) ?? "" }));

  const columns = useMemo(
    () => [
      columnHelper.accessor("period_key", {
        header: () => (
          <button
            type="button"
            onClick={() => toggleSort("period_key")}
            className="inline-flex items-center gap-1 hover:text-sky-700"
          >
            {tr("Period", "期间")} <ArrowUpDown className="h-3 w-3" />
          </button>
        ),
        cell: (info) => <span className="code-mono text-slate-700">{info.getValue()}</span>,
      }),
      ...(routes ? [
        columnHelper.display({
          id: "route",
          header: () => <div className="flex items-center gap-2">
            <button type="button" onClick={() => toggleSort("origin")}>{tr("Origin", "起运地")} ↕</button>
            <span>→</span>
            <button type="button" onClick={() => toggleSort("destination")}>{tr("Destination", "目的地")} ↕</button>
          </div>,
          cell: ({row: {original: r}}) => {
            const from = r.flow_code === "import" ? r.partner_code_native : r.reporter_code_native;
            const to = r.flow_code === "import" ? r.reporter_code_native : r.partner_code_native;
            const path = pairPath(from,to,r.product_code_native,searchParams);
            const pair = <div className="flex items-center gap-3">
              {endpoint(r, true)}<span className="text-slate-500">→</span>{endpoint(r, false)}
            </div>;
            return path ? <Link to={path} title={tr("Open corridor","查看贸易走廊")}
              className="block hover:underline" onClick={event=>event.stopPropagation()}>{pair}</Link> : pair;
          },
        }),
        columnHelper.display({
          id: "evidence",
          header: tr("Source · Basis · Evidence", "来源 · 口径 · 申报依据"),
          cell: ({row: {original: r}}) => <RouteSource source={r.source_id}
            basis={r.valuation_basis ?? r.incoterm_basis} side={r.flow_code}/>,
        }),
      ] : [
        columnHelper.accessor("reporter_name_native", {
          header: () => (
            <button
              type="button"
              onClick={() => toggleSort("reporter_name_native")}
              className="inline-flex items-center gap-1 hover:text-sky-700"
            >
              {tr("Reporter", "报告经济体")} <ArrowUpDown className="h-3 w-3" />
            </button>
          ),
          cell: (info) => endpoint(info.row.original, true),
        }),
        columnHelper.accessor("partner_name_native", {
          header: () => (
            <button
              type="button"
              onClick={() => toggleSort("partner_name_native")}
              className="inline-flex items-center gap-1 hover:text-sky-700"
            >
              {tr("Partner", "贸易伙伴")} <ArrowUpDown className="h-3 w-3" />
            </button>
          ),
          cell: (info) => endpoint(info.row.original, false),
        }),
        columnHelper.accessor("flow_code", {
          header: tr("Flow", "流向"),
          cell: (info) => (
            <span className="code-mono text-[11px] uppercase px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200">
              {formatFlowLabel(info.getValue(), chinese)}
            </span>
          ),
        }),
      ]),
      columnHelper.accessor("product_code_native", {
        header: tr("HS Code", "HS 编码"),
        cell: (info) => (
          <span className="code-mono text-sky-800 font-medium">{info.getValue()}</span>
        ),
      }),
      columnHelper.accessor("canonical_usd_value", {
        header: () => (
          <button
            type="button"
            onClick={() => toggleSort("canonical_usd_value")}
            className="inline-flex items-center gap-1 hover:text-sky-700 ml-auto"
          >
            {tr("Value (USD)", "金额 (USD)")} <ArrowUpDown className="h-3 w-3" />
          </button>
        ),
        cell: (info) => (
          <div className="text-right tabular-nums font-semibold text-slate-900">
            {fmtUsd(info.getValue())}
          </div>
        ),
      }),
      columnHelper.accessor("implied_unit_value_usd", {
        header: () => <div className="text-right">{tr("Unit Value", "单位价值")}</div>,
        cell: (info) => (
          <div className="text-right tabular-nums text-slate-700">
            {info.row.original.unit_value_valid
              ? `$${fmtNumber(info.getValue(), 2)}`
              : tr("Suppressed", "已抑制")}
          </div>
        ),
      }),
      ...(!routes ? [columnHelper.accessor("valuation_basis", {
        header: tr("Basis", "口径"),
        cell: (info) => (
          <span className="code-mono uppercase text-[11px] text-slate-600">
            {info.getValue() ?? info.row.original.incoterm_basis ?? "—"}
          </span>
        ),
      }),
      columnHelper.accessor("source_id", {
        header: tr("Source", "来源"),
        cell: (info) => <span className="code-mono text-[11px] text-slate-600">{info.getValue()}</span>,
      })] : []),
      columnHelper.accessor("quality_status", {
        header: tr("Status", "状态"),
        cell: (info) => <StatusBadge status={info.getValue()} />,
      }),
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sortBy, sortDir, searchParams, chinese, routes]
  );

  const table = useReactTable({
    data: data?.rows ?? [],
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  // ECharts options
  const rankingsOption = useMemo<echarts.EChartsOption>(() => {
    const items = (data?.aggregations?.rankings ?? []).slice(0, 10).reverse();
    return {
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 120, right: 32, top: 16, bottom: 28 },
      xAxis: {
        type: "value",
        axisLabel: { formatter: (v: number) => fmtUsdMillions(v), color: "#64748b", fontSize: 11 },
        splitLine: { lineStyle: { color: "#edf0f4" } },
      },
      yAxis: {
        type: "category",
        data: items.map((i) => i.entity),
        axisLabel: { color: "#132a42", fontSize: 11 },
      },
      series: [
        {
          type: "bar",
          data: items.map((i) => i.value_usd),
          itemStyle: { color: "#051c2c", borderRadius: [0, 1, 1, 0] },
          barMaxWidth: 24,
        },
      ],
    };
  }, [data]);

  const compositionOption = useMemo<echarts.EChartsOption>(() => {
    const items = data?.aggregations?.composition ?? [];
    return {
      tooltip: { trigger: "item" },
      legend: { bottom: 0, textStyle: { color: "#486581", fontSize: 11 } },
      color: ["#051c2c", "#0f766e", "#334e68", "#829ab1", "#9a6700"],
      series: [
        {
          type: "pie",
          radius: ["42%", "70%"],
          center: ["50%", "44%"],
          itemStyle: { borderColor: "#ffffff", borderWidth: 2 },
          label: { color: "#132a42", fontSize: 11 },
          data: items.map((i) => ({ name: i.product_group, value: i.value_usd })),
        },
      ],
    };
  }, [data]);

  const heatmapOption = useMemo<echarts.EChartsOption>(() => {
    const cm = data?.aggregations?.corridor_matrix;
    const reporters = cm?.reporters ?? [];
    const partners = cm?.partners ?? [];
    const vals = (cm?.cells ?? []).map((c) => c.value_usd).filter((v) => v > 0);
    const maxVal = Math.max(1, ...vals);

    // 6 log-like stepped USD tiers so small/medium/large corridors are all clearly visible
    const thresholds = [
      maxVal * 0.015,
      maxVal * 0.05,
      maxVal * 0.14,
      maxVal * 0.30,
      maxVal * 0.55,
    ];
    const fmtCompact = (v: number) => {
      if (v >= 1e9) return `$${(v / 1e9).toFixed(v >= 1e10 ? 0 : 1)}B`;
      if (v >= 1e6) return `$${(v / 1e6).toFixed(v >= 1e8 ? 0 : 1)}M`;
      if (v >= 1e3) return `$${(v / 1e3).toFixed(0)}K`;
      return `$${Math.round(v)}`;
    };
    const tierColors = ["#e2e8f0", "#bae6fd", "#60a5fa", "#0d9488", "#1d4ed8", "#0f2966"];
    const pieces = [
      { max: thresholds[0], label: `< ${fmtCompact(thresholds[0])}`, color: tierColors[0] },
      { min: thresholds[0], max: thresholds[1], label: `${fmtCompact(thresholds[0])}–${fmtCompact(thresholds[1])}`, color: tierColors[1] },
      { min: thresholds[1], max: thresholds[2], label: `${fmtCompact(thresholds[1])}–${fmtCompact(thresholds[2])}`, color: tierColors[2] },
      { min: thresholds[2], max: thresholds[3], label: `${fmtCompact(thresholds[2])}–${fmtCompact(thresholds[3])}`, color: tierColors[3] },
      { min: thresholds[3], max: thresholds[4], label: `${fmtCompact(thresholds[3])}–${fmtCompact(thresholds[4])}`, color: tierColors[4] },
      { min: thresholds[4], label: `≥ ${fmtCompact(thresholds[4])}`, color: tierColors[5] },
    ];

    const cellData = (cm?.cells ?? []).map((c) => {
      const v = c.value_usd;
      const dark = v >= thresholds[2];
      return {
        value: [partners.indexOf(c.partner), reporters.indexOf(c.reporter), v],
        label: { color: dark ? "#ffffff" : "#051c2c" },
      };
    });

    return {
      tooltip: {
        position: "top",
        backgroundColor: "#ffffff",
        borderColor: "#c2cbd6",
        textStyle: { color: "#051c2c", fontSize: 12 },
        formatter: (params: unknown) => {
          const p = params as { value?: [number, number, number]; data?: { value?: [number, number, number] } };
          const v = (p.data as {source?: number[]} | undefined)?.source ?? p.value ?? p.data?.value ?? [0, 0, 0];
          return `${reporters[v[1]]} ↔ ${partners[v[0]]}: <b>${fmtUsd(v[2])}</b>`;
        },
      },
      grid: { left: 72, right: 20, top: 18, bottom: 92 },
      xAxis: {
        type: "category",
        data: partners,
        axisLabel: { color: "#334e68", fontSize: 11, fontWeight: 500, interval: 0 },
        axisLine: { lineStyle: { color: "#cbd5e1" } },
        axisTick: { show: false },
        splitArea: { show: true, areaStyle: { color: ["#f8fafc", "#ffffff"] } },
      },
      yAxis: {
        type: "category",
        data: reporters,
        axisLabel: { color: "#334e68", fontSize: 11, fontWeight: 500, interval: 0 },
        axisLine: { lineStyle: { color: "#cbd5e1" } },
        axisTick: { show: false },
      },
      visualMap: {
        type: "piecewise",
        pieces,
        orient: "horizontal",
        left: "center",
        bottom: 6,
        itemWidth: 16,
        itemHeight: 10,
        itemGap: 10,
        textStyle: { color: "#334e68", fontSize: 10 },
      },
      series: [
        {
          type: "heatmap",
          data: cellData,
          itemStyle: { borderColor: "#ffffff", borderWidth: 2, borderRadius: 2 },
          label: {
            show: true,
            formatter: (p: unknown) => {
              const item = p as { value?: [number, number, number]; data?: { value?: [number, number, number] } };
              const v = item.value ?? item.data?.value ?? [0, 0, 0];
              return v[2] > 0 ? fmtCompact(v[2]) : "";
            },
            fontSize: 10,
            fontWeight: 600,
          },
          emphasis: {
            itemStyle: { borderColor: "#051c2c", borderWidth: 1.5 },
          },
        },
      ],
    };
  }, [data]);

  const facets = data?.facets;
  const hhi = data?.aggregations?.hhi;
  const totalCount = Number.isFinite(data?.total_count) ? data!.total_count : 0;
  const pageSizeVal = Number.isFinite(data?.page_size) && (data?.page_size ?? 0) > 0 ? data!.page_size : 50;
  const totalPages = Math.max(1, Math.ceil(totalCount / pageSizeVal));
  const quarantinedCount = data?.snapshot_meta?.validation_summary?.quarantined_count;
  const hasSgpReporter = (facets?.reporters ?? []).some(
    (r) => r.toUpperCase() === "SGP" || r.toUpperCase() === "SG"
  );

  return (
    <div className="space-y-5">
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {tr("Analytical Data Explorer", "分析型数据浏览器")}
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">{tr("Trade Explorer", "贸易明细")}</h1>
          <p className="text-xs text-[#486581] mt-1">
            {tr(
              "One side per route prefers exporter reports before filtering. Switch to all declarations for full reporter totals.",
              "单向去重在筛选前优先使用出口申报。查看完整申报额请选择双方申报。"
            )}
          </p>
        </div>
        {hhi && (
          <div className="flex items-center gap-3 rounded-sm border border-[#dde2e8] bg-white px-3.5 py-2 text-xs">
            <span className="text-[#64748b] uppercase tracking-wider text-[10px] font-semibold">HHI</span>
            <span className="code-mono font-bold text-[#051c2c] tabular-nums">
              {hhi.hhi ?? "—"}
            </span>
            <span className="text-[#c2cbd6]">|</span>
            <span className="text-[#64748b]">{tr("Top-3 Share:", "前三占比：")}</span>
            <span className="tabular-nums font-semibold text-[#132a42]">
              {fmtPct(hhi.top3_share_pct)}
            </span>
            <span className="code-mono text-[10px] px-1.5 py-0.5 rounded-sm bg-[#f1f4f8] text-[#334e68] border border-[#dde2e8]">
              {formatHhiLabel(hhi.classification, chinese)}
            </span>
          </div>
        )}
      </div>

      {/* 15 Composable Filters Panel */}
      <div className="rounded-sm border border-[#dde2e8] bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[#edf0f4]">
          <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-[#051c2c]">
            <Filter className="h-3.5 w-3.5 text-[#334e68]" aria-hidden="true" />
            <span>{tr("Filters", "筛选")}</span>
            {data?.counting && <CountingRule value={searchParams.get("counting")==="declarations"?"declarations":"routes"}
              onChange={value=>{
                const next = new URLSearchParams(searchParams);
                for (const field of ["origin","destination","partner","reporter","flow","sort_by","page"]) next.delete(field);
                next.set("counting", value);
                setSearchParams(next, {replace:true});
              }}/>}
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            {data?.local_preview ? (
              <span className="text-xs text-[#486581]">{tr("UN Comtrade · Local preview","联合国商品贸易数据库 · 本地预览")}</span>
            ) : <>
            {!data?.counting && (<label className="inline-flex items-center gap-1.5 text-xs text-[#334e68] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={searchParams.get("include_reexports") === "true"}
                onChange={(e) =>
                  updateFilter("include_reexports", e.target.checked ? "true" : "")
                }
                className="h-3.5 w-3.5 rounded-sm border-[#c2cbd6] accent-[#051c2c]"
              />
              <span>{tr("Include re-exports", "包含转口（复出口）")}</span>
            </label>)}
            <a
              href={api.exportCsvUrl(searchParams, true)}
              className="inline-flex items-center gap-1 rounded-sm border border-[#0f766e]/40 bg-[#f0f7f6] px-2.5 py-1 text-xs font-medium text-[#0f766e] hover:bg-[#e1f1ef]"
            >
              <Download className="h-3 w-3" aria-hidden="true" />
              {tr("CSV (BOM)", "导出 CSV (BOM)")}
            </a>
            <a
              href={api.exportJsonUrl(searchParams)}
              className="inline-flex items-center gap-1 rounded-sm border border-[#334e68]/40 bg-[#f1f5f9] px-2.5 py-1 text-xs font-medium text-[#334e68] hover:bg-[#e2e8f0]"
            >
              <Download className="h-3 w-3" aria-hidden="true" />
              {tr("JSON", "导出 JSON")}
            </a>
            </>}
            <button
              type="button"
              onClick={resetFilters}
              className="inline-flex items-center gap-1 rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa]"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              {tr("Reset All", "全部重置")}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6 gap-2.5 text-xs">
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.date_from.en, FILTER_LABELS.date_from.zh)}</span>
            <input
              type="text"
              placeholder="2025-01"
              value={searchParams.get("date_from") ?? ""}
              onChange={(e) => updateFilter("date_from", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.date_to.en, FILTER_LABELS.date_to.zh)}</span>
            <input
              type="text"
              placeholder="2025-12"
              value={searchParams.get("date_to") ?? ""}
              onChange={(e) => updateFilter("date_to", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            />
          </label>
          {routes ? (["origin", "destination"] as const).map(key => (
            <label className="space-y-1" key={key}>
              <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS[key].en,FILTER_LABELS[key].zh)}</span>
              <select className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
                value={searchParams.get(key) ?? ""} onChange={e=>updateFilter(key,e.target.value)}>
                <option value="">{tr("All countries","全部经济体")}</option>
                {countries.map(code => <option key={code} value={code}>{formatCountryOption(code, chinese)}</option>)}
              </select>
            </label>
          )) : <>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.reporter.en, FILTER_LABELS.reporter.zh)}</span>
            <select
              value={searchParams.get("reporter") ?? ""}
              onChange={(e) => updateFilter("reporter", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">{tr("All Reporters", "全部报告经济体")}</option>
              {(facets?.reporters ?? []).map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.partner.en, FILTER_LABELS.partner.zh)}</span>
            <select
              value={searchParams.get("partner") ?? ""}
              onChange={(e) => updateFilter("partner", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">{tr("All Partners", "全部贸易伙伴")}</option>
              {(facets?.partners ?? []).map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.flow.en, FILTER_LABELS.flow.zh)}</span>
            <select
              value={searchParams.get("flow") ?? ""}
              onChange={(e) => updateFilter("flow", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">{tr("All Flows", "全部流向")}</option>
              {(facets?.flows ?? []).map((f) => (
                <option key={f} value={f}>{formatFlowLabel(f, chinese)}</option>
              ))}
            </select>
          </label>
          </>}
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.hs_code.en, FILTER_LABELS.hs_code.zh)}</span>
            <select
              value={searchParams.get("hs_code") ?? ""}
              onChange={(e) => updateFilter("hs_code", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All HS Codes", "全部 HS 编码")}</option>
              {data?.counting && <option value="core">{tr("ICs + Storage","芯片与存储")}</option>}
              {(facets?.hs_codes ?? []).map((h) => (
                <option key={h} value={h}>{h}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.product_group.en, FILTER_LABELS.product_group.zh)}</span>
            <select
              value={searchParams.get("product_group") ?? ""}
              onChange={(e) => updateFilter("product_group", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">{tr("All Groups", "全部产品组")}</option>
              <option value="memory">{tr("Memory ICs (HS 854232)", "存储器集成电路 (HS 854232)")}</option>
              <option value="ssd">{tr("Solid-state storage (HS 852351)", "固态存储 (HS 852351)")}</option>
              {data?.counting ? (
                <option value="parts">{tr("Computer parts (HS 847330)", "计算机零件 (HS 847330)")}</option>
              ) : <>
                <option value="dram">DRAM</option>
                <option value="flash">{tr("Flash (type unspecified)", "闪存（类型未细分）")}</option>
              </>}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.source_id.en, FILTER_LABELS.source_id.zh)}</span>
            <select
              value={searchParams.get("source_id") ?? ""}
              onChange={(e) => updateFilter("source_id", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All Sources", "全部数据源")}</option>
              {(facets?.source_ids ?? []).map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr("Valuation Basis", "估价口径")}</span>
            <select
              value={searchParams.get("valuation_basis") ?? ""}
              onChange={(e) => updateFilter("valuation_basis", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All Bases", "全部估价口径")}</option>
              {(facets?.valuation_bases ?? []).map((v) => (
                <option key={v} value={v}>{v.toUpperCase()}</option>
              ))}
            </select>
          </label>
          {(!data?.counting || (facets?.statuses?.length ?? 0) > 1) && (<label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.status.en, FILTER_LABELS.status.zh)}</span>
            <select
              value={searchParams.get("status") ?? ""}
              onChange={(e) => updateFilter("status", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All Statuses", "全部状态")}</option>
              {(facets?.statuses ?? []).map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>)}
          {(!data?.counting || (facets?.frequencies?.length ?? 0) > 1) && (<label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.frequency.en, FILTER_LABELS.frequency.zh)}</span>
            <select
              value={searchParams.get("frequency") ?? ""}
              onChange={(e) => updateFilter("frequency", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All Frequencies", "全部频率")}</option>
              {(facets?.frequencies ?? []).map((f) => (
                <option key={f} value={f}>{f}</option>
              ))}
            </select>
          </label>)}
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.classification_revision.en, FILTER_LABELS.classification_revision.zh)}</span>
            <select
              value={searchParams.get("classification_revision") ?? ""}
              onChange={(e) => updateFilter("classification_revision", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All Revisions", "全部版本")}</option>
              {(facets?.classification_revisions ?? []).map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
          </label>
          {(!data?.counting || (facets?.customs_regimes?.length ?? 0) > 1) && (<label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.customs_regime.en, FILTER_LABELS.customs_regime.zh)}</span>
            <select
              value={searchParams.get("customs_regime") ?? ""}
              onChange={(e) => updateFilter("customs_regime", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All Regimes", "全部制度")}</option>
              {(facets?.customs_regimes ?? []).map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
          </label>)}
          {(!data?.counting || (facets?.country_groups?.length ?? 0) > 1) && (<label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.country_group.en, FILTER_LABELS.country_group.zh)}</span>
            <select
              value={searchParams.get("country_group") ?? ""}
              onChange={(e) => updateFilter("country_group", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">{tr("All Groups", "全部分组")}</option>
              {(facets?.country_groups ?? []).map((g) => (
                <option key={g} value={g}>{g}</option>
              ))}
            </select>
          </label>)}
          <label className="space-y-1 col-span-2">
            <span className="text-[11px] font-medium text-[#486581]">{tr(FILTER_LABELS.search.en, FILTER_LABELS.search.zh)}</span>
            <div className="relative">
              <Search className="h-3.5 w-3.5 text-[#64748b] absolute left-2.5 top-2" aria-hidden="true" />
              <input
                type="text"
                placeholder={tr(
                  "Search economy, HS code, notes, observation ID…",
                  "搜索经济体、HS 编码、备注、观测 ID…"
                )}
                value={searchParams.get("search") ?? ""}
                onChange={(e) => updateFilter("search", e.target.value)}
                className="w-full rounded-sm border border-[#c2cbd6] bg-white pl-8 pr-2.5 py-1.5 text-[#132a42]"
              />
            </div>
          </label>
        </div>

        {/* Removable Active Filter Chips */}
        {activeChips.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5 pt-2.5 border-t border-[#edf0f4]">
            <span className="text-[11px] text-[#64748b] mr-1">{tr("Active:", "当前筛选：")}</span>
            {activeChips.map((chip) => (
              <button
                key={chip.key}
                type="button"
                onClick={() => updateFilter(chip.key, "")}
                className="inline-flex items-center gap-1 rounded-sm bg-[#eef2f6] border border-[#c2cbd6] px-2 py-0.5 text-[11px] text-[#051c2c] hover:bg-[#dde2e8]"
              >
                <span>{tr(FILTER_LABELS[chip.key].en, FILTER_LABELS[chip.key].zh)}:</span>
                <span className="code-mono font-semibold">{chip.value}</span>
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Dynamic Reporter Coverage Note Chip */}
      {data && (
        <div className="inline-flex flex-wrap items-center gap-1.5 rounded-sm border border-[#dde2e8] bg-[#f7f8fa] px-3 py-1.5 text-[11px] text-[#486581]">
          <Info className="h-3.5 w-3.5 text-[#64748b] shrink-0" aria-hidden="true" />
          <span>
            {[
              tr("Reporter-anchored view", "直报视角"),
              ...(hasSgpReporter
                ? [tr("SGP = World total only", "新加坡仅为全球汇总")]
                : []),
              ...(typeof quarantinedCount === "number" && quarantinedCount > 0
                ? [
                    tr(
                      `${quarantinedCount} row(s) quarantined pending concordance review`,
                      `${quarantinedCount} 条记录因编码对照待复核而隔离`
                    ),
                  ]
                : []),
            ].join(" · ")}
          </span>
        </div>
      )}

      {error && (
        <div role="alert" className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-4 text-[#b42318] text-xs flex flex-wrap items-center justify-between gap-3">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetry((n) => n + 1)}
            className="rounded-sm border border-[#f3c6c2] bg-white px-3 py-1.5 font-medium text-[#b42318] hover:bg-[#fef3f2]"
          >
            {tr("Retry", "重试")}
          </button>
        </div>
      )}

      {/* Accessible Tabs: Data Table + ECharts Views */}
      <Tabs.Root defaultValue="table" className="space-y-4">
        <Tabs.List className="flex flex-wrap gap-1 border-b border-[#dde2e8]">
          {[
            { value: "table", label: tr(`Data Table (${totalCount.toLocaleString()})`, `数据明细 (${totalCount.toLocaleString()})`) },
            { value: "rankings", label: tr("Rankings", "排名") },
            { value: "multiples", label: tr("Comparison", "对比叠加") },
            { value: "matrix", label: tr("Corridor Matrix", "走廊矩阵") },
            { value: "composition", label: tr("Composition & HHI", "构成与集中度 (HHI)") },
          ].map((tab) => (
            <Tabs.Trigger
              key={tab.value}
              value={tab.value}
              className="px-3.5 py-2 text-xs font-medium text-[#486581] border-b-2 border-transparent data-[state=active]:border-[#2251ff] data-[state=active]:text-[#051c2c] hover:text-[#051c2c] transition-colors -mb-px"
            >
              {tab.label}
            </Tabs.Trigger>
          ))}
        </Tabs.List>

        <Tabs.Content value="table">
          <div className="rounded-sm border border-[#dde2e8] bg-white text-[#132a42] overflow-hidden">
            <div className="overflow-x-auto max-h-[520px]" role="region" tabIndex={0} aria-label={tr("Trade observations table", "贸易观测明细表")}>
              <table className="w-full text-xs border-collapse">
                <thead className="sticky top-0 z-10 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
                  {table.getHeaderGroups().map((hg) => (
                    <tr key={hg.id}>
                      {hg.headers.map((header) => (
                        <th
                          key={header.id}
                          className="px-3 py-2.5 text-left font-semibold whitespace-nowrap"
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                        </th>
                      ))}
                    </tr>
                  ))}
                </thead>
                <tbody className="divide-y divide-[#edf0f4]">
                  {loading ? (
                    <tr>
                      <td colSpan={columns.length} className="px-4 py-8 text-center text-[#64748b]">
                        {tr("Querying snapshot…", "正在查询快照…")}
                      </td>
                    </tr>
                  ) : error ? (
                    <tr>
                      <td colSpan={columns.length} className="px-4 py-8 text-center text-[#b42318]">
                        {tr("Could not load observations due to a request error. Use Retry above.", "请求失败，无法加载观测记录。请点击上方重试。")}
                      </td>
                    </tr>
                  ) : table.getRowModel().rows.length === 0 ? (
                    <tr>
                      <td colSpan={columns.length} className="px-4 py-8 text-center text-[#475569] space-y-2">
                        <div>{tr("No observations match the active filters.", "当前筛选条件下无匹配观测记录。")}</div>
                        {activeChips.length > 0 && (
                          <button
                            type="button"
                            onClick={resetFilters}
                            className="rounded-sm border border-[#c2cbd6] bg-white px-3 py-1 text-xs font-medium text-[#132a42] hover:bg-[#f1f5f9]"
                          >
                            {tr("Reset filters", "重置筛选")}
                          </button>
                        )}
                      </td>
                    </tr>
                  ) : (
                    table.getRowModel().rows.map((row) => (
                      <tr
                        key={row.id}
                        onClick={() => setSelectedRow(row.original)}
                        className="hover:bg-[#f7f8fa] cursor-pointer transition-colors"
                      >
                        {row.getVisibleCells().map((cell) => (
                          <td key={cell.id} className="px-3 py-2 whitespace-nowrap">
                            {flexRender(cell.column.columnDef.cell, cell.getContext())}
                          </td>
                        ))}
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            <div className="px-4 py-2.5 bg-[#f7f8fa] border-t border-[#dde2e8] flex flex-wrap items-center justify-between gap-2 text-xs text-[#486581]">
              <span>
                {tr(
                  `Showing ${(data?.rows.length ?? 0).toLocaleString()} of ${totalCount.toLocaleString()} row(s) · Click any row for source-record drawer`,
                  `显示 ${(data?.rows.length ?? 0).toLocaleString()} / ${totalCount.toLocaleString()} 条记录 · 点击任意行查看溯源详情`
                )}
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <label className="inline-flex items-center gap-1.5 text-xs text-[#486581]">
                  <span>{tr("Rows:", "每页：")}</span>
                  <select
                    value={searchParams.get("page_size") ?? String(data?.page_size ?? 50)}
                    onChange={(e) => updateFilter("page_size", e.target.value)}
                    className="rounded-sm border border-[#c2cbd6] bg-white px-2 py-1 text-xs text-[#132a42]"
                  >
                    {[25, 50, 100, 250, 500].map((n) => (
                      <option key={n} value={String(n)}>
                        {n}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => updateFilter("page", String(page - 1))}
                  className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 disabled:opacity-40"
                >
                  {tr("Prev", "上一页")}
                </button>
                <span className="tabular-nums">
                  {tr(`Page ${page} / ${totalPages}`, `第 ${page} / ${totalPages} 页`)}
                </span>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => updateFilter("page", String(page + 1))}
                  className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 disabled:opacity-40"
                >
                  {tr("Next", "下一页")}
                </button>
              </div>
            </div>
          </div>
        </Tabs.Content>

        <Tabs.Content value="rankings">
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
            <h2 className="font-editorial text-base text-[#051c2c] pb-2 mb-3 border-b border-[#edf0f4]">
              {tr("Reporter Rankings (USD)", "报告经济体排名 (USD)")}
            </h2>
            <EChartBox option={rankingsOption} height={320} />
          </div>
        </Tabs.Content>

        <Tabs.Content value="multiples">
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 pb-2.5 border-b border-[#edf0f4]">
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="font-semibold text-[#051c2c] mr-1">
                  {tr("Country group:", "国家/地区分组：")}
                </span>
                {([
                  { id: "auto", en: "Top 6 (Auto)", zh: "默认前6", reps: "", parts: "" },
                  { id: "eu_core", en: "EU Core", zh: "欧盟核心", reps: "DE,NL,FR,IT,IE,ES", parts: "" },
                  { id: "central", en: "Central Europe", zh: "中欧", reps: "CZ,PL,HU,SK,RO,AT", parts: "" },
                  { id: "southern", en: "Southern EU", zh: "南欧", reps: "IT,ES,PT,GR,HR,SI", parts: "" },
                  { id: "east_asia", en: "East Asia", zh: "东亚伙伴", reps: "", parts: "CN,TW,KR,JP,HK,SG" },
                  { id: "asean", en: "ASEAN", zh: "东盟伙伴", reps: "", parts: "SG,MY,TH,VN,PH,ID" },
                  { id: "global", en: "Global Hubs", zh: "全球枢纽", reps: "", parts: "US,CN,TW,KR,JP,SG" },
                ] as const).map((g) => {
                  const curR = searchParams.get("sm_reporters") ?? "";
                  const curP = searchParams.get("sm_partners") ?? "";
                  const active = curR === g.reps && curP === g.parts;
                  return (
                    <button
                      key={g.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => {
                        const next = new URLSearchParams(searchParams);
                        if (g.reps) next.set("sm_reporters", g.reps);
                        else next.delete("sm_reporters");
                        if (g.parts) next.set("sm_partners", g.parts);
                        else next.delete("sm_partners");
                        next.set("page", "1");
                        setSearchParams(next, { replace: true });
                      }}
                      className={`px-2.5 py-1 rounded-sm border font-medium transition-colors ${
                        active
                          ? "bg-[#102a43] text-white border-[#102a43]"
                          : "bg-white text-[#334e68] border-[#cbd5e1] hover:bg-[#f1f5f9]"
                      }`}
                    >
                      {chinese ? g.zh : g.en}
                    </button>
                  );
                })}
              </div>
              <div className="flex items-center rounded-sm border border-[#c2cbd6] bg-white overflow-hidden text-[11px]">
                {([
                  ["line", tr("Line", "折线")],
                  ["area", tr("Area", "面积")],
                  ["bar", tr("Stacked Bar", "堆叠柱")],
                  ["indexed", tr("Index = 100", "指数 = 100")],
                ] as const).map(([mode, label]) => (
                  <button
                    key={mode}
                    type="button"
                    aria-pressed={compareMode === mode}
                    onClick={() => setCompareMode(mode)}
                    className={`px-2.5 py-1 font-medium transition-colors ${
                      compareMode === mode
                        ? "bg-[#2251ff] text-white"
                        : "text-[#334e68] hover:bg-[#f1f5f9]"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-[11px] font-semibold text-[#486581]">
                {tr("Custom countries:", "自定义国家/地区：")}
              </span>
              <SearchableCountrySelect
                label={tr("Reporters", "报告方")}
                codes={["AT","BE","BG","CY","CZ","DE","DK","EE","ES","FI","FR","GR","HR","HU","IE","IT","LT","LU","LV","MT","NL","PL","PT","RO","SE","SI","SK"]}
                selected={(searchParams.get("sm_reporters") ?? "").split(",").filter(Boolean)}
                onChange={(vals) => {
                  const next = new URLSearchParams(searchParams);
                  if (vals.length) next.set("sm_reporters", vals.join(","));
                  else next.delete("sm_reporters");
                  next.set("page", "1");
                  setSearchParams(next, { replace: true });
                }}
                chinese={chinese}
              />
              <SearchableCountrySelect
                label={tr("Partners", "伙伴")}
                codes={["CN","TW","KR","JP","HK","SG","US","MY","VN","TH","PH","ID","IN","DE","NL","FR","IT","IE","CZ","PL","HU","ES","BE","GB","CH","CA","MX","BR","IL","AU","TR"]}
                selected={(searchParams.get("sm_partners") ?? "").split(",").filter(Boolean)}
                onChange={(vals) => {
                  const next = new URLSearchParams(searchParams);
                  if (vals.length) next.set("sm_partners", vals.join(","));
                  else next.delete("sm_partners");
                  next.set("page", "1");
                  setSearchParams(next, { replace: true });
                }}
                chinese={chinese}
              />
            </div>
            {(data?.aggregations?.small_multiples ?? []).length === 0 ? (
              <div className="p-8 text-center text-xs text-[#64748b]">
                {tr("No time-series data available for active filters.", "当前筛选条件下暂无时间序列数据。")}
              </div>
            ) : (() => {
              const allSm = data?.aggregations?.small_multiples ?? [];
              const palette = ["#2251ff", "#0f766e", "#d97706", "#7050b5", "#dc2626", "#334e68"];
              const periods = Array.from(
                new Set(allSm.flatMap((sm) => sm.series.map((pt) => pt.period_key)))
              ).sort();
              const series = allSm.map((sm, idx) => {
                const map = new Map(sm.series.map((pt) => [pt.period_key, pt.value_usd]));
                const rawVals = periods.map((p) => map.get(p) ?? null);
                let vals = rawVals;
                if (compareMode === "indexed") {
                  const base = rawVals.find((v): v is number => v !== null && v > 0);
                  vals = rawVals.map((v) => (v !== null && base ? Number(((v / base) * 100).toFixed(1)) : null));
                }
                const color = palette[idx % palette.length];
                return {
                  name: sm.entity,
                  type: compareMode === "bar" ? ("bar" as const) : ("line" as const),
                  stack: compareMode === "bar" ? "total" : undefined,
                  smooth: false,
                  showSymbol: periods.length <= 18,
                  connectNulls: false,
                  data: vals,
                  itemStyle: { color },
                  lineStyle: { color, width: 2 },
                  areaStyle: compareMode === "area" ? { opacity: 0.14 } : undefined,
                };
              });
              return (
                <EChartBox
                  height={380}
                  option={{
                    legend: { type: "scroll", top: 0 },
                    tooltip: {
                      trigger: "axis",
                      confine: true,
                      valueFormatter: (v: unknown) =>
                        typeof v === "number"
                          ? compareMode === "indexed"
                            ? `${v.toFixed(1)}`
                            : fmtUsdMillions(v)
                          : "—",
                    },
                    grid: { left: 68, right: 20, top: 44, bottom: 32 },
                    xAxis: {
                      type: "category",
                      data: periods,
                      axisLabel: { color: "#486581", fontSize: 10, hideOverlap: true },
                    },
                    yAxis: {
                      type: "value",
                      axisLabel: {
                        color: "#486581",
                        fontSize: 10,
                        formatter: (v: number) =>
                          compareMode === "indexed" ? `${v}` : fmtUsdMillions(v),
                      },
                      splitLine: { lineStyle: { color: "#edf0f4" } },
                    },
                    series,
                  }}
                />
              );
            })()}
          </div>
        </Tabs.Content>

        <Tabs.Content value="matrix">
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[#edf0f4]">
              <h2 className="font-editorial text-base text-[#051c2c]">
                {tr("Corridor Matrix Heatmap", "走廊矩阵热力图")}
              </h2>
              <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="text-[#486581] font-semibold mr-1">
                  {tr("Presets:", "快捷分组：")}
                </span>
                {([
                  { id: "auto", en: "Top (Auto)", zh: "默认前N", reps: "", parts: "" },
                  { id: "eu_core", en: "EU Core", zh: "欧盟核心", reps: "DE,NL,FR,IT,IE,CZ", parts: "DE,NL,FR,IT,IE,CZ,ES,BE" },
                  { id: "east_asia", en: "East Asia", zh: "东亚伙伴", reps: "", parts: "CN,TW,KR,JP,HK,SG" },
                  { id: "asean", en: "ASEAN", zh: "东盟伙伴", reps: "", parts: "SG,MY,TH,VN,PH,ID" },
                  { id: "central_eu", en: "Central Europe", zh: "中欧", reps: "CZ,PL,HU,SK,RO,AT,SI,BG", parts: "DE,NL,CN,KR,TW,US,FR,IT" },
                  { id: "global", en: "Global Hubs", zh: "全球枢纽", reps: "DE,NL,FR,IT,CZ,PL,HU,IE", parts: "US,CN,TW,KR,JP,SG,MY,VN" },
                ] as const).map((g) => {
                  const curR = searchParams.get("matrix_reporters") ?? "";
                  const curP = searchParams.get("matrix_partners") ?? "";
                  const active = curR === g.reps && curP === g.parts;
                  return (
                    <button
                      key={g.id}
                      type="button"
                      aria-pressed={active}
                      onClick={() => {
                        const next = new URLSearchParams(searchParams);
                        if (g.reps) next.set("matrix_reporters", g.reps);
                        else next.delete("matrix_reporters");
                        if (g.parts) next.set("matrix_partners", g.parts);
                        else next.delete("matrix_partners");
                        next.set("page", "1");
                        setSearchParams(next, { replace: true });
                      }}
                      className={`px-2.5 py-1 rounded-sm border font-medium transition-colors ${
                        active
                          ? "bg-[#102a43] text-white border-[#102a43]"
                          : "bg-white text-[#334e68] border-[#cbd5e1] hover:bg-[#f1f5f9]"
                      }`}
                    >
                      {chinese ? g.zh : g.en}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-[11px] font-semibold text-[#486581]">
                {tr("Custom countries:", "自定义国家/地区：")}
              </span>
              <SearchableCountrySelect
                label={tr("Reporters", "报告方")}
                codes={["AT","BE","BG","CY","CZ","DE","DK","EE","ES","FI","FR","GR","HR","HU","IE","IT","LT","LU","LV","MT","NL","PL","PT","RO","SE","SI","SK"]}
                selected={(searchParams.get("matrix_reporters") ?? "").split(",").filter(Boolean)}
                onChange={(vals) => {
                  const next = new URLSearchParams(searchParams);
                  if (vals.length) next.set("matrix_reporters", vals.join(","));
                  else next.delete("matrix_reporters");
                  next.set("page", "1");
                  setSearchParams(next, { replace: true });
                }}
                chinese={chinese}
              />
              <SearchableCountrySelect
                label={tr("Partners", "伙伴")}
                codes={["CN","TW","KR","JP","HK","SG","US","MY","VN","TH","PH","ID","IN","DE","NL","FR","IT","IE","CZ","PL","HU","ES","BE","GB","CH","CA","MX","BR","IL","AU","TR"]}
                selected={(searchParams.get("matrix_partners") ?? "").split(",").filter(Boolean)}
                onChange={(vals) => {
                  const next = new URLSearchParams(searchParams);
                  if (vals.length) next.set("matrix_partners", vals.join(","));
                  else next.delete("matrix_partners");
                  next.set("page", "1");
                  setSearchParams(next, { replace: true });
                }}
                chinese={chinese}
              />
            </div>
            <EChartBox option={heatmapOption} height={420} />
          </div>
        </Tabs.Content>

        <Tabs.Content value="composition">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
              <h2 className="font-editorial text-base text-[#051c2c] pb-2 mb-3 border-b border-[#edf0f4]">
                {tr("Product Group Composition (USD)", "产品组构成 (USD)")}
              </h2>
              <EChartBox option={compositionOption} height={300} />
            </div>
            <div className="rounded-sm border border-[#dde2e8] bg-white p-6 flex flex-col justify-center space-y-3">
              <div className="text-[10px] uppercase tracking-[0.12em] font-semibold text-[#64748b]">
                {tr("Concentration Indicator (HHI)", "集中度指标 (HHI)")}
              </div>
              <div className="font-editorial text-5xl tabular-nums text-[#051c2c]">
                {hhi?.hhi ?? "—"}
              </div>
              <div className="text-sm text-[#334e68]">
                {tr("Classification:", "分类：")}{" "}
                <span className="code-mono font-semibold text-[#051c2c]">
                  {formatHhiLabel(hhi?.classification, chinese)}
                </span>
              </div>
              <div className="text-xs text-[#486581] tabular-nums">
                {tr(
                  `Top-3 Share: ${fmtPct(hhi?.top3_share_pct)} · Entities: ${hhi?.entity_count ?? 0} · Total Valid USD: ${fmtUsd(hhi?.total_usd)}`,
                  `前三占比：${fmtPct(hhi?.top3_share_pct)} · 经济体数：${hhi?.entity_count ?? 0} · 有效总额 (USD)：${fmtUsd(hhi?.total_usd)}`
                )}
              </div>
              <div className="text-[11px] text-[#64748b] border-t border-[#edf0f4] pt-2.5">
                {tr(
                  "Thresholds: <1,500 unconcentrated · 1,500–2,500 moderately concentrated · >2,500 highly concentrated. Excludes aggregates (World) & non-positive rows.",
                  "阈值：<1,500 非集中 · 1,500–2,500 中度集中 · >2,500 高度集中。排除汇总项（全球）及非正值记录。"
                )}
              </div>
            </div>
          </div>
        </Tabs.Content>
      </Tabs.Root>

      {/* Detail Drawer Dialog (Light Analytical Surface) */}
      <Dialog.Root open={!!selectedRow} onOpenChange={(open) => !open && setSelectedRow(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 bg-black/60 z-50" />
          <Dialog.Content className="fixed right-0 top-0 bottom-0 z-50 w-full max-w-lg bg-white text-slate-900 shadow-2xl overflow-y-auto p-6">
            {selectedRow && (
              <div className="space-y-4">
                <div className="flex items-start justify-between gap-2 border-b border-slate-200 pb-3">
                  <div>
                    <Dialog.Title className="text-base font-bold text-slate-900">
                      {tr("Observation Provenance Detail", "观测溯源详情")}
                    </Dialog.Title>
                    <div className="code-mono text-[11px] text-slate-500 mt-0.5">
                      {selectedRow.observation_id}
                    </div>
                  </div>
                  <Dialog.Close
                    aria-label={tr("Close drawer", "关闭抽屉")}
                    className="p-1 rounded hover:bg-slate-100 text-slate-600"
                  >
                    <X className="h-4 w-4" />
                  </Dialog.Close>
                </div>

                <div className="flex flex-wrap gap-2">
                  <StatusBadge status={selectedRow.quality_status} />
                  <StatusBadge status={selectedRow.data_label} />
                </div>

                <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
                  <div>
                    <dt className="text-slate-500">{tr("Reporter", "报告经济体")}</dt>
                    <dd className="font-semibold">{economyName(selectedRow.reporter_code_native,selectedRow.reporter_name_native,chinese)} ({selectedRow.reporter_code_native})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Partner", "贸易伙伴")}</dt>
                    <dd className="font-semibold">{economyName(selectedRow.partner_code_native,selectedRow.partner_name_native,chinese)} ({selectedRow.partner_code_native})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Period / Frequency", "期间 / 频率")}</dt>
                    <dd className="code-mono">{selectedRow.period_key} ({selectedRow.frequency})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Flow / Regime", "流向 / 贸易制度")}</dt>
                    <dd className="code-mono">{formatFlowLabel(selectedRow.flow_code, chinese)} / {selectedRow.customs_regime ?? "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Product Code", "产品编码")}</dt>
                    <dd className="code-mono">{selectedRow.product_code_native} ({selectedRow.classification_revision})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Valuation / Incoterm", "估价口径 / 贸易术语")}</dt>
                    <dd className="code-mono uppercase">{selectedRow.valuation_basis ?? "—"} / {selectedRow.incoterm_basis ?? "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Canonical USD", "标准金额 (USD)")}</dt>
                    <dd className="tabular-nums font-bold">{fmtUsd(selectedRow.canonical_usd_value)}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Native Value", "原始金额")}</dt>
                    <dd className="tabular-nums">{selectedRow.native_value !== null ? `${fmtNumber(selectedRow.native_value, 0)} ${selectedRow.native_currency ?? ""}` : "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("FX Rate / Source", "汇率 / 来源")}</dt>
                    <dd className="code-mono text-[11px]">
                      {selectedRow.fx_rate_used !== null && selectedRow.fx_rate_used !== undefined
                        ? `${selectedRow.fx_rate_used} (${selectedRow.fx_source ?? "—"})`
                        : selectedRow.usd_value_source ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("USD Source / Formula", "美元来源 / 口径版本")}</dt>
                    <dd className="code-mono text-[11px]">
                      {selectedRow.usd_value_source ?? "—"} · v{data?.snapshot_meta?.calculation_version ?? data?.snapshot_meta?.methodology_version ?? "0.1.0"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Quantity", "数量")}</dt>
                    <dd className="tabular-nums">{selectedRow.quantity_1 !== null ? `${fmtNumber(selectedRow.quantity_1, 2)} ${selectedRow.quantity_1_unit ?? ""}` : "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">{tr("Unit Value (USD)", "单位价值 (USD)")}</dt>
                    <dd className="tabular-nums">
                      {selectedRow.unit_value_valid
                        ? `$${fmtNumber(selectedRow.implied_unit_value_usd, 2)}`
                        : tr(
                            `Suppressed (${selectedRow.unit_value_suppress_reason ?? "invalid"})`,
                            `已抑制 (${selectedRow.unit_value_suppress_reason ?? "invalid"})`
                          )}
                    </dd>
                  </div>
                </dl>

                <div className="rounded-sm border border-[#dde2e8] bg-[#f7f8fa] p-3.5 space-y-2 text-xs">
                  <div className="font-semibold text-[#051c2c]">
                    {tr("Source & Calculation Details", "数据源与计算口径")}
                  </div>
                  <p className="text-[11px] text-[#486581]">
                    {tr(
                      `Source: ${selectedRow.source_id}${selectedRow.dataset_id ? ` · ${selectedRow.dataset_id}` : ""}`,
                      `来源：${selectedRow.source_id}${selectedRow.dataset_id ? ` · ${selectedRow.dataset_id}` : ""}`
                    )}
                  </p>
                  <div className="flex flex-wrap gap-2 pt-1">
                    <Link
                      to="/methodology"
                      className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 font-medium text-[#2251ff] hover:bg-[#eff6ff]"
                    >
                      {tr("FX & Formula Rules →", "汇率与计算规则 →")}
                    </Link>
                    <Link
                      to="/evidence"
                      className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 font-medium text-[#0f766e] hover:bg-[#ecfdf5]"
                    >
                      {tr("Data Sources & Downloads →", "数据来源与下载 →")}
                    </Link>
                    {selectedRow.source_url && (
                      <a
                        href={selectedRow.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 font-medium text-[#334e68] hover:bg-[#f1f5f9]"
                      >
                        {tr("Original Source ↗", "原始链接 ↗")}
                      </a>
                    )}
                  </div>
                </div>
              </div>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
