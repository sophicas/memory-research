import { useI18n } from "../i18n";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import * as Tabs from "@radix-ui/react-tabs";
import * as Dialog from "@radix-ui/react-dialog";
import {
  useReactTable,
  getCoreRowModel,
  flexRender,
  createColumnHelper,
} from "@tanstack/react-table";
import type * as echarts from "echarts";
import { ArrowUpDown, Filter, RotateCcw, Search, X } from "lucide-react";
import { api } from "../lib/api";
import { fmtNumber, fmtPct, fmtUsd, fmtUsdMillions } from "../lib/format";
import { EChartBox } from "../components/EChartBox";
import { StatusBadge } from "../components/StatusBadge";
import type { TradeObservation, TradeResponse } from "../types";

const FILTER_KEYS = [
  "date_from",
  "date_to",
  "reporter",
  "partner",
  "flow",
  "hs_code",
  "product_group",
  "source_id",
  "valuation_basis",
  "status",
  "search",
] as const;

type FilterKey = (typeof FILTER_KEYS)[number];

const FILTER_LABELS: Record<FilterKey, string> = {
  date_from: "Date From",
  date_to: "Date To",
  reporter: "Reporter",
  partner: "Partner",
  flow: "Flow",
  hs_code: "HS Code",
  product_group: "Product Group",
  source_id: "Source ID",
  valuation_basis: "Valuation",
  status: "Status",
  search: "Search",
};

const columnHelper = createColumnHelper<TradeObservation>();

export function TradePage() {
  const { chinese } = useI18n();
  const [searchParams, setSearchParams] = useSearchParams();
  const [data, setData] = useState<TradeResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedRow, setSelectedRow] = useState<TradeObservation | null>(null);

  const sortBy = searchParams.get("sort_by") ?? "period_key";
  const sortDir = (searchParams.get("sort_dir") ?? "desc") as "asc" | "desc";
  const page = Number(searchParams.get("page") ?? "1") || 1;

  useEffect(() => {
    setLoading(true);
    setError(null);
    api
      .trade(searchParams)
      .then((res) => setData(res))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to query trade data"))
      .finally(() => setLoading(false));
  }, [searchParams]);

  const updateFilter = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (!value || value.trim() === "") {
      next.delete(key);
    } else {
      next.set(key, value);
    }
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
            Period <ArrowUpDown className="h-3 w-3" />
          </button>
        ),
        cell: (info) => <span className="code-mono text-slate-700">{info.getValue()}</span>,
      }),
      columnHelper.accessor("reporter_name_native", {
        header: () => (
          <button
            type="button"
            onClick={() => toggleSort("reporter_name_native")}
            className="inline-flex items-center gap-1 hover:text-sky-700"
          >
            Reporter <ArrowUpDown className="h-3 w-3" />
          </button>
        ),
        cell: (info) => (
          <div>
            <div className="font-medium text-slate-900">{info.getValue()}</div>
            <div className="code-mono text-[10px] text-slate-500">
              {info.row.original.reporter_code_native}
            </div>
          </div>
        ),
      }),
      columnHelper.accessor("partner_name_native", {
        header: () => (
          <button
            type="button"
            onClick={() => toggleSort("partner_name_native")}
            className="inline-flex items-center gap-1 hover:text-sky-700"
          >
            Partner <ArrowUpDown className="h-3 w-3" />
          </button>
        ),
        cell: (info) => (
          <div>
            <div className="font-medium text-slate-900">{info.getValue()}</div>
            <div className="code-mono text-[10px] text-slate-500">
              {info.row.original.partner_code_native}
            </div>
          </div>
        ),
      }),
      columnHelper.accessor("flow_code", {
        header: "Flow",
        cell: (info) => (
          <span className="code-mono text-[11px] uppercase px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200">
            {info.getValue()}
          </span>
        ),
      }),
      columnHelper.accessor("product_code_native", {
        header: "HS Code",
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
            Value (USD) <ArrowUpDown className="h-3 w-3" />
          </button>
        ),
        cell: (info) => (
          <div className="text-right tabular-nums font-semibold text-slate-900">
            {fmtUsd(info.getValue())}
          </div>
        ),
      }),
      columnHelper.accessor("implied_unit_value_usd", {
        header: () => <div className="text-right">Unit Value</div>,
        cell: (info) => (
          <div className="text-right tabular-nums text-slate-700">
            {info.row.original.unit_value_valid
              ? `$${fmtNumber(info.getValue(), 2)}`
              : "Suppressed"}
          </div>
        ),
      }),
      columnHelper.accessor("valuation_basis", {
        header: "Basis",
        cell: (info) => (
          <span className="code-mono uppercase text-[11px] text-slate-600">
            {info.getValue() ?? info.row.original.incoterm_basis ?? "—"}
          </span>
        ),
      }),
      columnHelper.accessor("source_id", {
        header: "Source",
        cell: (info) => <span className="code-mono text-[11px] text-slate-600">{info.getValue()}</span>,
      }),
      columnHelper.accessor("quality_status", {
        header: "Status",
        cell: (info) => <StatusBadge status={info.getValue()} />,
      }),
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sortBy, sortDir, searchParams]
  );

  const table = useReactTable({
    data: data?.rows ?? [],
    columns,
    getCoreRowModel: getCoreRowModel(),
  });

  // ECharts options
  const rankingsOption = useMemo<echarts.EChartsOption>(() => {
    const items = (data?.aggregations.rankings ?? []).slice(0, 10).reverse();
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
    const items = data?.aggregations.composition ?? [];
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
    const cm = data?.aggregations.corridor_matrix;
    const reporters = cm?.reporters ?? [];
    const partners = cm?.partners ?? [];
    const cellData = (cm?.cells ?? []).map((c) => [
      partners.indexOf(c.partner),
      reporters.indexOf(c.reporter),
      c.value_usd,
    ]);
    const maxVal = Math.max(1, ...(cm?.cells ?? []).map((c) => c.value_usd));
    return {
      tooltip: {
        position: "top",
        formatter: (params: unknown) => {
          const p = params as { data: [number, number, number] };
          return `${reporters[p.data[1]]} → ${partners[p.data[0]]}: <b>${fmtUsd(p.data[2])}</b>`;
        },
      },
      grid: { left: 110, right: 20, top: 16, bottom: 72 },
      xAxis: {
        type: "category",
        data: partners,
        axisLabel: { color: "#334e68", fontSize: 10, rotate: 25 },
      },
      yAxis: {
        type: "category",
        data: reporters,
        axisLabel: { color: "#334e68", fontSize: 10 },
      },
      visualMap: {
        min: 0,
        max: maxVal,
        calculable: false,
        orient: "horizontal",
        left: "center",
        bottom: 4,
        textStyle: { color: "#486581", fontSize: 10 },
        inRange: { color: ["#eef2f6", "#829ab1", "#334e68", "#051c2c"] },
      },
      series: [
        {
          type: "heatmap",
          data: cellData,
          label: {
            show: true,
            formatter: (p: unknown) => fmtUsdMillions((p as { data: [number, number, number] }).data[2]),
            color: "#ffffff",
            fontSize: 10,
          },
        },
      ],
    };
  }, [data]);

  const facets = data?.facets;
  const hhi = data?.aggregations.hhi;
  const totalPages = data ? Math.max(1, Math.ceil(data.total_count / data.page_size)) : 1;

  return (
    <div className="space-y-5">
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            Analytical Data Explorer
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">{chinese ? "贸易明细" : <>Trade Explorer</>}</h1>
          <p className="text-xs text-[#486581] mt-1">
            11 composable filters · URL bookmark sync · Frozen-header TanStack Table · Apache ECharts views
          </p>
        </div>
        {hhi && (
          <div className="flex items-center gap-3 rounded-sm border border-[#dde2e8] bg-white px-3.5 py-2 text-xs">
            <span className="text-[#64748b] uppercase tracking-wider text-[10px] font-semibold">HHI</span>
            <span className="code-mono font-bold text-[#051c2c] tabular-nums">
              {hhi.hhi ?? "—"}
            </span>
            <span className="text-[#c2cbd6]">|</span>
            <span className="text-[#64748b]">Top-3 Share:</span>
            <span className="tabular-nums font-semibold text-[#132a42]">
              {fmtPct(hhi.top3_share_pct)}
            </span>
            <span className="code-mono text-[10px] px-1.5 py-0.5 rounded-sm bg-[#f1f4f8] text-[#334e68] border border-[#dde2e8]">
              {hhi.classification}
            </span>
          </div>
        )}
      </div>

      {/* 11 Composable Filters Panel */}
      <div className="rounded-sm border border-[#dde2e8] bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-[#edf0f4]">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#051c2c]">
            <Filter className="h-3.5 w-3.5 text-[#334e68]" aria-hidden="true" />
            <span>Composable Filters (11)</span>
          </div>
          <div className="flex items-center gap-3">
            <label className="inline-flex items-center gap-1.5 text-xs text-[#334e68] cursor-pointer select-none">
              <input
                type="checkbox"
                checked={searchParams.get("include_reexports") === "true"}
                onChange={(e) =>
                  updateFilter("include_reexports", e.target.checked ? "true" : "")
                }
                className="h-3.5 w-3.5 rounded-sm border-[#c2cbd6] accent-[#051c2c]"
              />
              <span>Include re-exports</span>
            </label>
            <button
              type="button"
              onClick={resetFilters}
              className="inline-flex items-center gap-1 rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa]"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              Reset All
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6 gap-2.5 text-xs">
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Date From</span>
            <input
              type="text"
              placeholder="2025-01"
              value={searchParams.get("date_from") ?? ""}
              onChange={(e) => updateFilter("date_from", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Date To</span>
            <input
              type="text"
              placeholder="2025-12"
              value={searchParams.get("date_to") ?? ""}
              onChange={(e) => updateFilter("date_to", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            />
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Reporter</span>
            <select
              value={searchParams.get("reporter") ?? ""}
              onChange={(e) => updateFilter("reporter", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">All Reporters</option>
              {(facets?.reporters ?? []).map((r) => (
                <option key={r} value={r}>{r}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Partner</span>
            <select
              value={searchParams.get("partner") ?? ""}
              onChange={(e) => updateFilter("partner", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">All Partners</option>
              {(facets?.partners ?? []).map((p) => (
                <option key={p} value={p}>{p}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Flow</span>
            <select
              value={searchParams.get("flow") ?? ""}
              onChange={(e) => updateFilter("flow", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">All Flows</option>
              {(facets?.flows ?? []).map((f) => (
                <option key={f} value={f}>{f}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">HS Code</span>
            <select
              value={searchParams.get("hs_code") ?? ""}
              onChange={(e) => updateFilter("hs_code", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">All HS Codes</option>
              {(facets?.hs_codes ?? []).map((h) => (
                <option key={h} value={h}>{h}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Product Group</span>
            <select
              value={searchParams.get("product_group") ?? ""}
              onChange={(e) => updateFilter("product_group", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42]"
            >
              <option value="">All Groups</option>
              <option value="memory">Memory ICs (HS 854232)</option>
              <option value="ssd">SSD (HS 852351)</option>
              <option value="dram">DRAM</option>
              <option value="nand">NAND / Flash</option>
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Source ID</span>
            <select
              value={searchParams.get("source_id") ?? ""}
              onChange={(e) => updateFilter("source_id", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">All Sources</option>
              {(facets?.source_ids ?? []).map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Valuation Basis</span>
            <select
              value={searchParams.get("valuation_basis") ?? ""}
              onChange={(e) => updateFilter("valuation_basis", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">All Bases</option>
              {(facets?.valuation_bases ?? []).map((v) => (
                <option key={v} value={v}>{v.toUpperCase()}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1">
            <span className="text-[11px] font-medium text-[#486581]">Status</span>
            <select
              value={searchParams.get("status") ?? ""}
              onChange={(e) => updateFilter("status", e.target.value)}
              className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2 py-1.5 text-[#132a42] code-mono"
            >
              <option value="">All Statuses</option>
              {(facets?.statuses ?? []).map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </label>
          <label className="space-y-1 col-span-2">
            <span className="text-[11px] font-medium text-[#486581]">Search</span>
            <div className="relative">
              <Search className="h-3.5 w-3.5 text-[#64748b] absolute left-2.5 top-2" aria-hidden="true" />
              <input
                type="text"
                placeholder="Search economy, HS code, notes, observation ID…"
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
            <span className="text-[11px] text-[#64748b] mr-1">Active:</span>
            {activeChips.map((chip) => (
              <button
                key={chip.key}
                type="button"
                onClick={() => updateFilter(chip.key, "")}
                className="inline-flex items-center gap-1 rounded-sm bg-[#eef2f6] border border-[#c2cbd6] px-2 py-0.5 text-[11px] text-[#051c2c] hover:bg-[#dde2e8]"
              >
                <span>{FILTER_LABELS[chip.key]}:</span>
                <span className="code-mono font-semibold">{chip.value}</span>
                <X className="h-3 w-3" aria-hidden="true" />
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-4 text-[#b42318] text-xs">
          {error}
        </div>
      )}

      {/* Accessible Tabs: Data Table + ECharts Views */}
      <Tabs.Root defaultValue="table" className="space-y-4">
        <Tabs.List className="flex flex-wrap gap-1 border-b border-[#dde2e8]">
          {[
            { value: "table", label: `Data Table (${data?.total_count ?? 0})` },
            { value: "rankings", label: "Rankings" },
            { value: "multiples", label: "Small Multiples" },
            { value: "matrix", label: "Corridor Matrix" },
            { value: "composition", label: "Composition & HHI" },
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
            <div className="overflow-x-auto max-h-[520px]">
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
                        Querying snapshot…
                      </td>
                    </tr>
                  ) : table.getRowModel().rows.length === 0 ? (
                    <tr>
                      <td colSpan={columns.length} className="px-4 py-8 text-center text-[#64748b]">
                        No observations match the active filters.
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
            <div className="px-4 py-2.5 bg-[#f7f8fa] border-t border-[#dde2e8] flex items-center justify-between text-xs text-[#486581]">
              <span>
                Showing {data?.rows.length ?? 0} of {data?.total_count ?? 0} row(s) · Click any row for source-record drawer
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={page <= 1}
                  onClick={() => updateFilter("page", String(page - 1))}
                  className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 disabled:opacity-40"
                >
                  Prev
                </button>
                <span className="tabular-nums">
                  Page {page} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={page >= totalPages}
                  onClick={() => updateFilter("page", String(page + 1))}
                  className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          </div>
        </Tabs.Content>

        <Tabs.Content value="rankings">
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
            <h2 className="font-editorial text-base text-[#051c2c] pb-2 mb-3 border-b border-[#edf0f4]">
              Reporter Rankings (USD)
            </h2>
            <EChartBox option={rankingsOption} height={320} />
          </div>
        </Tabs.Content>

        <Tabs.Content value="multiples">
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {(data?.aggregations.small_multiples ?? []).length === 0 ? (
              <div className="col-span-full rounded-sm border border-[#dde2e8] bg-white p-6 text-center text-xs text-[#64748b]">
                No time-series data available for active filters.
              </div>
            ) : (
              (data?.aggregations.small_multiples ?? []).map((sm) => (
                <div
                  key={sm.entity}
                  className="rounded-sm border border-[#dde2e8] bg-white p-3.5"
                >
                  <div className="text-xs font-semibold text-[#051c2c] mb-1 truncate">
                    {sm.entity}
                  </div>
                  <EChartBox
                    height={140}
                    option={{
                      grid: { left: 46, right: 10, top: 10, bottom: 22 },
                      tooltip: {
                        trigger: "axis",
                        formatter: (params: unknown) => {
                          const arr = Array.isArray(params) ? params : [params];
                          const first = arr[0] as { dataIndex?: number } | undefined;
                          const pt = sm.series[first?.dataIndex ?? 0];
                          if (!pt) return "";
                          if (pt.value_usd === null) {
                            return `${pt.period_key}<br/><strong>Unavailable</strong> (${pt.status ?? "missing"})`;
                          }
                          return `${pt.period_key}<br/><strong>${fmtUsdMillions(pt.value_usd)}</strong> (${pt.status ?? "observed"})`;
                        },
                      },
                      xAxis: {
                        type: "category",
                        data: sm.series.map((s) => s.period_key),
                        axisLabel: { color: "#64748b", fontSize: 10 },
                      },
                      yAxis: {
                        type: "value",
                        axisLabel: {
                          color: "#64748b",
                          fontSize: 9,
                          formatter: (v: number) => fmtUsdMillions(v),
                        },
                        splitLine: { lineStyle: { color: "#edf0f4" } },
                      },
                      series: [
                        {
                          type: "line",
                          connectNulls: false,
                          data: sm.series.map((s) => s.value_usd),
                          smooth: false,
                          lineStyle: { color: "#0f766e", width: 2 },
                          itemStyle: { color: "#0f766e" },
                          areaStyle: { color: "rgba(15,118,110,0.08)" },
                        },
                      ],
                    }}
                  />
                </div>
              ))
            )}
          </div>
        </Tabs.Content>

        <Tabs.Content value="matrix">
          <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
            <h2 className="font-editorial text-base text-[#051c2c] pb-2 mb-3 border-b border-[#edf0f4]">
              Corridor Matrix Heatmap
            </h2>
            <EChartBox option={heatmapOption} height={360} />
          </div>
        </Tabs.Content>

        <Tabs.Content value="composition">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
            <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
              <h2 className="font-editorial text-base text-[#051c2c] pb-2 mb-3 border-b border-[#edf0f4]">
                Product Group Composition (USD)
              </h2>
              <EChartBox option={compositionOption} height={300} />
            </div>
            <div className="rounded-sm border border-[#dde2e8] bg-white p-6 flex flex-col justify-center space-y-3">
              <div className="text-[10px] uppercase tracking-[0.12em] font-semibold text-[#64748b]">
                Concentration Indicator (HHI)
              </div>
              <div className="font-editorial text-5xl tabular-nums text-[#051c2c]">
                {hhi?.hhi ?? "—"}
              </div>
              <div className="text-sm text-[#334e68]">
                Classification:{" "}
                <span className="code-mono font-semibold text-[#051c2c]">
                  {hhi?.classification ?? "—"}
                </span>
              </div>
              <div className="text-xs text-[#486581] tabular-nums">
                Top-3 Share: {fmtPct(hhi?.top3_share_pct)} · Entities: {hhi?.entity_count ?? 0} ·
                Total Valid USD: {fmtUsd(hhi?.total_usd)}
              </div>
              <div className="text-[11px] text-[#64748b] border-t border-[#edf0f4] pt-2.5">
                Thresholds: &lt;1,500 unconcentrated · 1,500–2,500 moderately concentrated ·
                &gt;2,500 highly concentrated. Excludes aggregates (World) &amp; non-positive rows.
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
                      Observation Provenance Detail
                    </Dialog.Title>
                    <div className="code-mono text-[11px] text-slate-500 mt-0.5">
                      {selectedRow.observation_id}
                    </div>
                  </div>
                  <Dialog.Close className="p-1 rounded hover:bg-slate-100 text-slate-600">
                    <X className="h-4 w-4" />
                  </Dialog.Close>
                </div>

                <div className="flex flex-wrap gap-2">
                  <StatusBadge status={selectedRow.quality_status} />
                  <StatusBadge status={selectedRow.data_label} />
                </div>

                <dl className="grid grid-cols-2 gap-x-4 gap-y-2.5 text-xs">
                  <div>
                    <dt className="text-slate-500">Reporter</dt>
                    <dd className="font-semibold">{selectedRow.reporter_name_native} ({selectedRow.reporter_code_native})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Partner</dt>
                    <dd className="font-semibold">{selectedRow.partner_name_native} ({selectedRow.partner_code_native})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Period / Frequency</dt>
                    <dd className="code-mono">{selectedRow.period_key} ({selectedRow.frequency})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Flow / Regime</dt>
                    <dd className="code-mono">{selectedRow.flow_code} / {selectedRow.customs_regime ?? "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Product Code</dt>
                    <dd className="code-mono">{selectedRow.product_code_native} ({selectedRow.classification_revision})</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Valuation / Incoterm</dt>
                    <dd className="code-mono uppercase">{selectedRow.valuation_basis ?? "—"} / {selectedRow.incoterm_basis ?? "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Canonical USD</dt>
                    <dd className="tabular-nums font-bold">{fmtUsd(selectedRow.canonical_usd_value)}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Native Value</dt>
                    <dd className="tabular-nums">{selectedRow.native_value !== null ? `${fmtNumber(selectedRow.native_value, 0)} ${selectedRow.native_currency ?? ""}` : "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Quantity</dt>
                    <dd className="tabular-nums">{selectedRow.quantity_1 !== null ? `${fmtNumber(selectedRow.quantity_1, 2)} ${selectedRow.quantity_1_unit ?? ""}` : "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Unit Value (USD)</dt>
                    <dd className="tabular-nums">
                      {selectedRow.unit_value_valid
                        ? `$${fmtNumber(selectedRow.implied_unit_value_usd, 2)}`
                        : `Suppressed (${selectedRow.unit_value_suppress_reason ?? "invalid"})`}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Source ID / Vintage</dt>
                    <dd className="code-mono text-[11px]">{selectedRow.source_id} / {selectedRow.vintage_id ?? "—"}</dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Licence Status</dt>
                    <dd className="code-mono">{selectedRow.licence_status ?? "—"}</dd>
                  </div>
                </dl>

                {selectedRow.notes_caveats && (
                  <div className="rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-950">
                    <div className="font-semibold mb-1">Notes &amp; Caveats</div>
                    <p>{selectedRow.notes_caveats}</p>
                  </div>
                )}
              </div>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
