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
  partnerValues?: CountryMapValue[];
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
    const joinKey =
      adm0 && adm0 !== "-99"
        ? adm0
        : isoEh && isoEh !== "-99"
        ? isoEh
        : String(props.NAME ?? "UNKNOWN");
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

export function WorldMap({ values, partnerValues = [], nonMappable }: WorldMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const [viewMode, setViewMode] = useState<"map" | "table">("map");
  const [perspective, setPerspective] = useState<"reporter" | "partner">(() =>
    values.length === 0 && partnerValues.length > 0 ? "partner" : "reporter"
  );
  const [geoReady, setGeoReady] = useState(registeredMap);
  const [geoError, setGeoError] = useState<string | null>(null);

  useEffect(() => {
    if (values.length === 0 && partnerValues.length > 0) {
      setPerspective("partner");
    }
  }, [values.length, partnerValues.length]);

  const activeValues = perspective === "partner" ? partnerValues : values;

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
    for (const v of activeValues) {
      map.set(v.adm0_a3.toUpperCase(), v);
    }
    return map;
  }, [activeValues]);

  const maxVal = useMemo(() => {
    let m = 0;
    for (const v of activeValues) m = Math.max(m, v.total_usd);
    return m || 1;
  }, [activeValues]);

  const renderChart = (zoom = 1.15) => {
    const chart = chartRef.current;
    if (!chart || !geoReady) return;

    const seriesData = activeValues.map((v) => ({
      name: v.adm0_a3.toUpperCase(),
      value: v.total_usd,
      displayName: v.name,
      exportUsd: v.export_usd,
      importUsd: v.import_usd,
      obsCount: v.obs_count,
    }));

    const isPartner = perspective === "partner";
    chart.setOption(
      {
        backgroundColor: "#ffffff",
        tooltip: {
          trigger: "item",
          backgroundColor: "#ffffff",
          borderColor: "#c2cbd6",
          borderWidth: 1,
          textStyle: { color: "#051c2c", fontSize: 12 },
          extraCssText: "box-shadow: 0 2px 6px rgba(5, 28, 44, 0.08);",
          formatter: (params: unknown) => {
            const p = params as { name: string };
            const hit = valueByAdm0.get(String(p.name).toUpperCase());
            if (!hit) {
              return `<div style="font-family:monospace;color:#486581"><strong>${p.name}</strong></div><div style="color:#64748b">No observed ${isPartner ? "partner" : "reporter"} rows in active snapshot</div>`;
            }
            return [
              `<div style="font-family:Georgia,serif;font-size:13px"><strong>${hit.name}</strong> <span style="font-family:monospace;color:#64748b;font-size:11px">(${hit.adm0_a3})</span></div>`,
              `<div style="margin-top:4px;border-top:1px solid #edf0f4;padding-top:4px">Total: <strong>${fmtUsd(hit.total_usd)}</strong></div>`,
              `<div style="color:#0f766e">${isPartner ? "Exports to partner" : "Exports"}: ${fmtUsd(hit.export_usd)}</div>`,
              `<div style="color:#334e68">${isPartner ? "Imports from partner" : "Imports"}: ${fmtUsd(hit.import_usd)}</div>`,
              `<div style="color:#64748b;font-size:11px;margin-top:3px">Rows: ${hit.obs_count} (${isPartner ? "partner view" : "reporter view"}) • Joined on ADM0_A3</div>`,
            ].join("");
          },
        },
        visualMap: {
          min: 0,
          max: maxVal,
          left: 16,
          bottom: 16,
          text: [fmtUsdMillions(maxVal), "$0"],
          textStyle: { color: "#486581", fontSize: 11 },
          inRange: {
            color: ["#eef2f6", "#829ab1", "#334e68", "#051c2c"],
          },
          calculable: false,
          show: activeValues.length > 0,
        },
        series: [
          {
            name: isPartner ? "Partner Trade Value" : "Reporter Trade Value",
            type: "map",
            map: MAP_NAME,
            roam: true,
            zoom,
            center: [15, 20],
            selectedMode: false,
            itemStyle: {
              areaColor: "#eef2f6",
              borderColor: "#cbd5e1",
              borderWidth: 0.6,
            },
            emphasis: {
              label: { show: false },
              itemStyle: { areaColor: "#2251ff" },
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
  }, [viewMode, geoReady, activeValues, perspective]);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-4 gap-5">
      {/* Main Map / Table Card */}
      <div className="xl:col-span-3 rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[#dde2e8] flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-editorial text-base text-[#051c2c]">
              Reported Trade Value by Economy
            </h2>
            <p className="text-[11px] text-[#64748b] mt-0.5">
              {perspective === "partner"
                ? `Bilateral partner economies (${activeValues.length} mapped) reported by active aggregate reporter — Natural Earth 1:50m`
                : "Direct flows (exports + imports) aggregated by reporter polygon — Natural Earth 1:50m"}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {partnerValues.length > 0 && (
              <div className="inline-flex rounded-sm border border-[#dde2e8] overflow-hidden">
                <button
                  type="button"
                  onClick={() => setPerspective("reporter")}
                  className={`px-2.5 py-1 text-xs font-medium ${
                    perspective === "reporter"
                      ? "bg-[#334e68] text-white"
                      : "bg-white text-[#486581] hover:text-[#051c2c]"
                  }`}
                >
                  Reporter ({values.length})
                </button>
                <button
                  type="button"
                  onClick={() => setPerspective("partner")}
                  className={`px-2.5 py-1 text-xs font-medium ${
                    perspective === "partner"
                      ? "bg-[#334e68] text-white"
                      : "bg-white text-[#486581] hover:text-[#051c2c]"
                  }`}
                >
                  Partner ({partnerValues.length})
                </button>
              </div>
            )}
            {viewMode === "map" && (
              <button
                type="button"
                onClick={() => renderChart(1.15)}
                className="inline-flex items-center gap-1 rounded-sm border border-[#dde2e8] bg-white px-2.5 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa]"
              >
                <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                Reset Zoom
              </button>
            )}
            <div className="inline-flex rounded-sm border border-[#dde2e8] overflow-hidden">
              <button
                type="button"
                onClick={() => setViewMode("map")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium ${
                  viewMode === "map"
                    ? "bg-[#051c2c] text-white"
                    : "bg-white text-[#486581] hover:text-[#051c2c]"
                }`}
              >
                <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
                Map
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium ${
                  viewMode === "table"
                    ? "bg-[#051c2c] text-white"
                    : "bg-white text-[#486581] hover:text-[#051c2c]"
                }`}
              >
                <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
                Table
              </button>
            </div>
          </div>
        </div>

        {perspective === "partner" && values.length === 0 && (
          <div className="px-5 py-2 bg-[#f1f4f8] border-b border-[#dde2e8] text-[11px] text-[#334e68]">
            Aggregate reporter has no single country polygon. Displaying bilateral partner economies reported by the active snapshot — joined strictly on <span className="code-mono">ADM0_A3</span>.
          </div>
        )}

        {viewMode === "map" ? (
          <div className="relative h-[380px] sm:h-[420px] bg-white">
            {geoError && (
              <div className="absolute inset-0 flex items-center justify-center text-[#b42318] text-sm">
                Map load failed: {geoError}
              </div>
            )}
            {!geoReady && !geoError && (
              <div className="absolute inset-0 flex items-center justify-center text-[#64748b] text-sm">
                Loading Natural Earth 1:50m GeoJSON…
              </div>
            )}
            <div ref={containerRef} className="w-full h-full" />
          </div>
        ) : (
          <div className="bg-white text-[#132a42] overflow-x-auto max-h-[420px]">
            <table className="w-full text-xs border-collapse">
              <thead className="bg-[#f1f4f8] sticky top-0 border-b border-[#dde2e8]">
                <tr>
                  <th className="text-left px-4 py-2 font-semibold text-[#334e68]">Economy</th>
                  <th className="text-left px-4 py-2 font-semibold text-[#334e68]">ADM0_A3</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">Exports (USD)</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">Imports (USD)</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">Total (USD)</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">Rows</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#edf0f4]">
                {activeValues.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-6 text-center text-[#64748b]">
                      No mappable country values in active snapshot.
                    </td>
                  </tr>
                ) : (
                  activeValues.map((row) => (
                    <tr key={row.adm0_a3} className="hover:bg-[#f7f8fa]">
                      <td className="px-4 py-2 font-medium text-[#051c2c]">{row.name}</td>
                      <td className="px-4 py-2 code-mono text-[#64748b]">{row.adm0_a3}</td>
                      <td className="px-4 py-2 text-right tabular-nums text-[#0f766e]">
                        {fmtUsd(row.export_usd)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums text-[#334e68]">
                        {fmtUsd(row.import_usd)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums font-semibold text-[#051c2c]">
                        {fmtUsd(row.total_usd)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums text-[#486581]">
                        {row.obs_count}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        )}
        <div className="px-5 py-2 border-t border-[#edf0f4] bg-[#fafbfc] text-[10px] text-[#64748b] flex flex-wrap justify-between gap-2">
          <span>Join key: <span className="code-mono">ADM0_A3</span> / <span className="code-mono">ISO_A3_EH</span> (<span className="code-mono">ISO_A2</span> never used)</span>
          <span>HK, MO, TW &amp; SG preserved as distinct economies</span>
        </div>
      </div>

      {/* Non-Mappable Side Rail */}
      <div className="rounded-sm border border-[#dde2e8] bg-white flex flex-col">
        <div className="px-4 py-3.5 border-b border-[#dde2e8]">
          <h3 className="font-editorial text-sm text-[#051c2c]">Non-Mappable Buckets</h3>
          <p className="text-[11px] text-[#64748b] mt-0.5">
            World, Areas nes &amp; Confidential excluded from polygons
          </p>
        </div>
        <div className="p-3 space-y-2 overflow-y-auto max-h-[420px] flex-1">
          {nonMappable.length === 0 ? (
            <div className="text-xs text-[#64748b] py-6 text-center">
              No non-mappable aggregate or confidential rows in this snapshot.
            </div>
          ) : (
            nonMappable.map((item, idx) => (
              <div
                key={`${item.entity_code}-${item.period_key}-${idx}`}
                className="rounded-sm border border-[#dde2e8] bg-[#f7f8fa] p-2.5 text-xs space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#051c2c]">{item.entity_name}</span>
                  <span className="code-mono text-[10px] text-[#486581]">{item.entity_code}</span>
                </div>
                <div className="text-[#486581] flex items-center justify-between text-[11px]">
                  <span>{item.reporter}</span>
                  <span className="code-mono uppercase text-[10px] text-[#64748b]">
                    {item.flow_code} · {item.period_key}
                  </span>
                </div>
                <div className="flex items-center justify-between pt-1.5 border-t border-[#dde2e8]">
                  <span className="code-mono text-[10px] text-[#9a6700]">{item.status}</span>
                  <span className="tabular-nums font-semibold text-[#051c2c]">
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
