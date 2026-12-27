import { useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import { RotateCcw, Table2, Map as MapIcon } from "lucide-react";
import { api } from "../lib/api";
import { fmtUsd, fmtUsdMillions } from "../lib/format";

interface CountryMapValue {
  adm0_a3: string;
  name: string;
  entity_id: string;
  export_usd: number;
  import_usd: number;
  total_usd: number;
  obs_count: number;
}

interface NonMappableEntry {
  entity_name: string;
  entity_code: string;
  reporter: string;
  flow_code: string;
  period_key: string;
  value_usd: number | null;
  status: string;
  reason: string;
}

interface WorldMapProps {
  values: CountryMapValue[];
  nonMappable: NonMappableEntry[];
}

const MAP_NAME = "memory_intel_ne50m";
let registeredMap = false;

/**
 * Re-key Natural Earth 1:50m GeoJSON features strictly on ADM0_A3 (fallback ISO_A3_EH).
 * NEVER join on ISO_A2 (Taiwan = "CN-TW", France = "-99").
 */
function prepareGeoJson(raw: Record<string, unknown>): Record<string, unknown> {
  const features = Array.isArray(raw.features) ? raw.features : [];
  const normalized = features.map((f: Record<string, unknown>) => {
    const props = (f.properties ?? {}) as Record<string, unknown>;
    const adm0 = String(props.ADM0_A3 ?? "").trim().toUpperCase();
    const isoEh = String(props.ISO_A3_EH ?? "").trim().toUpperCase();
    const joinKey = adm0 && adm0 !== "-99" ? adm0 : isoEh && isoEh !== "-99" ? isoEh : String(props.NAME ?? "UNKNOWN");
    return {
      ...f,
      properties: {
        ...props,
        name: joinKey,
        __display_name: String(props.NAME_EN ?? props.NAME ?? joinKey),
      },
    };
  });
  return { ...raw, features: normalized };
}

export function WorldMap({ values, nonMappable }: WorldMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const [viewMode, setViewMode] = useState<"map" | "table">("map");
  const [geoReady, setGeoReady] = useState(registeredMap);
  const [geoError, setGeoError] = useState<string | null>(null);

  useEffect(() => {
    if (registeredMap) {
      setGeoReady(true);
      return;
    }
    let cancelled = false;
    api
      .geoWorld()
      .then((raw) => {
        if (cancelled) return;
        const prepared = prepareGeoJson(raw);
        echarts.registerMap(
          MAP_NAME,
          prepared as unknown as Parameters<typeof echarts.registerMap>[1]
        );
        registeredMap = true;
        setGeoReady(true);
      })
      .catch((err) => {
        if (!cancelled) setGeoError(err instanceof Error ? err.message : "Failed to load map");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const valueByAdm0 = useMemo(() => {
    const map = new Map<string, CountryMapValue>();
    for (const v of values) {
      map.set(v.adm0_a3.toUpperCase(), v);
    }
    return map;
  }, [values]);

  const maxVal = useMemo(() => {
    let m = 0;
    for (const v of values) m = Math.max(m, v.total_usd);
    return m || 1;
  }, [values]);

  const renderChart = (zoom = 1.15) => {
    const chart = chartRef.current;
    if (!chart || !geoReady) return;

    const seriesData = values.map((v) => ({
      name: v.adm0_a3.toUpperCase(),
      value: v.total_usd,
      displayName: v.name,
      exportUsd: v.export_usd,
      importUsd: v.import_usd,
      obsCount: v.obs_count,
    }));

    chart.setOption(
      {
        backgroundColor: "transparent",
        tooltip: {
          trigger: "item",
          backgroundColor: "#0f172a",
          borderColor: "#334155",
          textStyle: { color: "#f8fafc", fontSize: 12 },
          formatter: (params: unknown) => {
            const p = params as { name: string; value?: number; data?: { displayName?: string; exportUsd?: number; importUsd?: number; obsCount?: number } };
            const hit = valueByAdm0.get(String(p.name).toUpperCase());
            if (!hit) {
              return `<div style="font-family:monospace"><strong>${p.name}</strong></div><div>No observed trade rows in active snapshot</div>`;
            }
            return [
              `<div><strong>${hit.name}</strong> <span style="font-family:monospace;color:#94a3b8">(${hit.adm0_a3})</span></div>`,
              `<div style="margin-top:4px">Total: <strong>${fmtUsd(hit.total_usd)}</strong></div>`,
              `<div>Exports: ${fmtUsd(hit.export_usd)}</div>`,
              `<div>Imports: ${fmtUsd(hit.import_usd)}</div>`,
              `<div style="color:#94a3b8;font-size:11px">Rows: ${hit.obs_count} • Joined on ADM0_A3</div>`,
            ].join("");
          },
        },
        visualMap: {
          min: 0,
          max: maxVal,
          left: 12,
          bottom: 12,
          text: [fmtUsdMillions(maxVal), "$0"],
          textStyle: { color: "#94a3b8", fontSize: 11 },
          inRange: {
            color: ["#1e293b", "#0369a1", "#0ea5e9", "#2dd4bf"],
          },
          calculable: false,
          show: true,
        },
        series: [
          {
            name: "Memory Trade Footprint",
            type: "map",
            map: MAP_NAME,
            roam: true,
            zoom,
            center: [30, 22],
            selectedMode: false,
            itemStyle: {
              areaColor: "#172033",
              borderColor: "#334155",
              borderWidth: 0.6,
            },
            emphasis: {
              label: { show: false },
              itemStyle: { areaColor: "#38bdf8" },
            },
            data: seriesData,
          },
        ],
      },
      { notMerge: true }
    );
  };

  useEffect(() => {
    if (viewMode !== "map" || !geoReady || !containerRef.current) return;
    const chart = echarts.init(containerRef.current, undefined, { renderer: "canvas" });
    chartRef.current = chart;
    renderChart();

    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(containerRef.current);

    return () => {
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewMode, geoReady, values]);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-4 gap-4">
      {/* Main Map / Table Card */}
      <div className="xl:col-span-3 rounded-lg border border-[#243248] bg-[#111827] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#243248] flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Global Memory Trade Footprint — Natural Earth 1:50m
            </h2>
            <p className="text-[11px] text-slate-400 code-mono">
              Join key: ADM0_A3 / ISO_A3_EH • ISO_A2 forbidden • HK / MO / TW / SG kept distinct
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            {viewMode === "map" && (
              <button
                type="button"
                onClick={() => renderChart(1.15)}
                className="inline-flex items-center gap-1 rounded border border-[#243248] bg-slate-900 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-800"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Reset Zoom
              </button>
            )}
            <div className="inline-flex rounded border border-[#243248] overflow-hidden">
              <button
                type="button"
                onClick={() => setViewMode("map")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs ${
                  viewMode === "map"
                    ? "bg-sky-500/20 text-sky-300"
                    : "bg-slate-900 text-slate-400 hover:text-slate-200"
                }`}
              >
                <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
                Map
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs ${
                  viewMode === "table"
                    ? "bg-sky-500/20 text-sky-300"
                    : "bg-slate-900 text-slate-400 hover:text-slate-200"
                }`}
              >
                <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
                Table
              </button>
            </div>
          </div>
        </div>

        {viewMode === "map" ? (
          <div className="relative h-[380px] sm:h-[420px] bg-[#0b1220]">
            {geoError && (
              <div className="absolute inset-0 flex items-center justify-center text-rose-300 text-sm">
                Map load failed: {geoError}
              </div>
            )}
            {!geoReady && !geoError && (
              <div className="absolute inset-0 flex items-center justify-center text-slate-400 text-sm">
                Loading Natural Earth 1:50m GeoJSON…
              </div>
            )}
            <div ref={containerRef} className="w-full h-full" />
          </div>
        ) : (
          <div className="bg-white text-slate-900 overflow-x-auto max-h-[420px]">
            <table className="w-full text-xs border-collapse">
              <thead className="bg-slate-100 sticky top-0 border-b border-slate-200">
                <tr>
                  <th className="text-left px-3 py-2 font-semibold">Economy</th>
                  <th className="text-left px-3 py-2 font-semibold">ADM0_A3</th>
                  <th className="text-right px-3 py-2 font-semibold">Exports (USD)</th>
                  <th className="text-right px-3 py-2 font-semibold">Imports (USD)</th>
                  <th className="text-right px-3 py-2 font-semibold">Total (USD)</th>
                  <th className="text-right px-3 py-2 font-semibold">Rows</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {values.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-3 py-6 text-center text-slate-500">
                      No mappable country values in active snapshot.
                    </td>
                  </tr>
                ) : (
                  values.map((row) => (
                    <tr key={row.adm0_a3} className="hover:bg-slate-50">
                      <td className="px-3 py-2 font-medium">{row.name}</td>
                      <td className="px-3 py-2 code-mono text-slate-600">{row.adm0_a3}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{fmtUsd(row.export_usd)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{fmtUsd(row.import_usd)}</td>
                      <td className="px-3 py-2 text-right tabular-nums font-semibold">
                        {fmtUsd(row.total_usd)}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">{row.obs_count}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Non-Mappable Side Rail */}
      <div className="rounded-lg border border-[#243248] bg-[#111827] flex flex-col">
        <div className="px-4 py-3 border-b border-[#243248]">
          <h3 className="text-sm font-semibold text-slate-100">Non-Mappable Side Rail</h3>
          <p className="text-[11px] text-slate-400">
            World, Areas nes &amp; Confidential kept out of map polygons
          </p>
        </div>
        <div className="p-3 space-y-2.5 overflow-y-auto max-h-[400px] flex-1">
          {nonMappable.length === 0 ? (
            <div className="text-xs text-slate-400 py-4 text-center">
              No non-mappable aggregate or confidential rows in this snapshot.
            </div>
          ) : (
            nonMappable.map((item, idx) => (
              <div
                key={`${item.entity_code}-${item.period_key}-${idx}`}
                className="rounded border border-[#243248] bg-[#162033] p-2.5 text-xs space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-slate-100">{item.entity_name}</span>
                  <span className="code-mono text-[10px] text-sky-300">{item.entity_code}</span>
                </div>
                <div className="text-slate-300 flex items-center justify-between">
                  <span>{item.reporter}</span>
                  <span className="code-mono uppercase text-[10px] text-slate-400">
                    {item.flow_code} • {item.period_key}
                  </span>
                </div>
                <div className="flex items-center justify-between pt-1 border-t border-slate-700/60">
                  <span className="code-mono text-[10px] text-amber-300">{item.status}</span>
                  <span className="tabular-nums font-semibold text-slate-100">
                    {item.value_usd !== null ? fmtUsd(item.value_usd) : "Suppressed / null"}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
