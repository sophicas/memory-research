import { useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import { RotateCcw, Table2, Map as MapIcon, GitBranch } from "lucide-react";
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

interface CorridorEntry {
  reporter: string;
  partner: string;
  flow_code: string;
  value_usd: number;
  obs_count: number;
  periods: string[];
}

interface ReporterEntry {
  name: string;
  value_usd: number;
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
  reporters?: ReporterEntry[];
  corridors?: CorridorEntry[];
  nonMappable: NonMappableEntry[];
}

interface FlowLineDatum {
  fromName: string;
  toName: string;
  flowCode: "export" | "import";
  valueUsd: number;
  coords: [[number, number], [number, number]];
  lineStyle?: { width: number; opacity: number };
}

const MAP_NAME = "memory_intel_ne50m";
const SCALE_LIMIT = { min: 1.0, max: 6.0 };
const DEFAULT_ZOOM = 1.15;
const DEFAULT_CENTER: [number, number] = [15, 20];

// Explicit anchor coordinates for aggregate hubs without a single country polygon.
const AGGREGATE_HUB_COORDS: Record<string, { name: string; coord: [number, number] }> = {
  EU27_2020: { name: "EU27_2020 (Aggregate Hub)", coord: [10.45, 51.16] },
  EU27: { name: "EU27 (Aggregate Hub)", coord: [10.45, 51.16] },
  EU: { name: "EU (Aggregate Hub)", coord: [10.45, 51.16] },
};

// Friendly aliases so corridor reporter/partner labels resolve cleanly to ADM0_A3 centroids.
const NAME_ALIASES: Record<string, string> = {
  "REPUBLIC OF KOREA": "KOR",
  "SOUTH KOREA": "KOR",
  KOREA: "KOR",
  KR: "KOR",
  CHINA: "CHN",
  CN: "CHN",
  TAIWAN: "TWN",
  TW: "TWN",
  JAPAN: "JPN",
  JP: "JPN",
  SINGAPORE: "SGP",
  SG: "SGP",
  "HONG KONG": "HKG",
  "HONG KONG SAR": "HKG",
  HK: "HKG",
  MACAO: "MAC",
  MACAU: "MAC",
  MO: "MAC",
  "UNITED STATES": "USA",
  US: "USA",
  GERMANY: "DEU",
  DE: "DEU",
  NETHERLANDS: "NLD",
  NL: "NLD",
  FRANCE: "FRA",
  FR: "FRA",
  IRELAND: "IRL",
  IE: "IRL",
  ITALY: "ITA",
  IT: "ITA",
  MALAYSIA: "MYS",
  MY: "MYS",
  VIETNAM: "VNM",
  VN: "VNM",
  THAILAND: "THA",
  TH: "THA",
  PHILIPPINES: "PHL",
  PH: "PHL",
  INDIA: "IND",
  IN: "IND",
  "UNITED KINGDOM": "GBR",
  GB: "GBR",
  MEXICO: "MEX",
  MX: "MEX",
};

let registeredMap = false;
const cachedCentroids = new Map<string, [number, number]>();
const cachedNames = new Map<string, string>();

function computePolygonCenter(geometry: Record<string, unknown> | undefined): [number, number] | null {
  if (!geometry) return null;
  const gtype = String(geometry.type ?? "");
  const coords = geometry.coordinates;
  if (!Array.isArray(coords)) return null;

  let bestRing: number[][] = [];
  if (gtype === "Polygon" && Array.isArray(coords[0])) {
    bestRing = coords[0] as number[][];
  } else if (gtype === "MultiPolygon") {
    for (const poly of coords) {
      if (Array.isArray(poly) && Array.isArray(poly[0])) {
        const ring = poly[0] as number[][];
        if (ring.length > bestRing.length) bestRing = ring;
      }
    }
  }
  if (bestRing.length === 0) return null;

  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const pt of bestRing) {
    if (!Array.isArray(pt) || pt.length < 2) continue;
    const x = Number(pt[0]);
    const y = Number(pt[1]);
    if (!Number.isFinite(x) || !Number.isFinite(y)) continue;
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }
  if (!Number.isFinite(minX)) return null;
  return [(minX + maxX) / 2, (minY + maxY) / 2];
}

/**
 * Re-key Natural Earth 1:50m GeoJSON features strictly on ADM0_A3 (fallback ISO_A3_EH).
 * NEVER join on ISO_A2 (Taiwan = "CN-TW", France = "-99").
 * Also caches feature centroids for bilateral flow lines.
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
    const displayName = String(props.NAME_EN ?? props.NAME ?? joinKey);

    const lx = Number(props.LABEL_X);
    const ly = Number(props.LABEL_Y);
    if (Number.isFinite(lx) && Number.isFinite(ly) && Math.abs(lx) <= 180 && Math.abs(ly) <= 90) {
      cachedCentroids.set(joinKey, [lx, ly]);
    } else {
      const center = computePolygonCenter(f.geometry as Record<string, unknown> | undefined);
      if (center) cachedCentroids.set(joinKey, center);
    }
    cachedNames.set(joinKey, displayName);
    cachedNames.set(displayName.toUpperCase(), joinKey);

    return {
      ...f,
      properties: {
        ...props,
        name: joinKey,
        __display_name: displayName,
      },
    };
  });
  return { ...raw, features: normalized };
}

function resolveCoord(codeOrName: string): { name: string; coord: [number, number] } | null {
  const raw = String(codeOrName ?? "").trim();
  if (!raw) return null;
  const upper = raw.toUpperCase();
  if (AGGREGATE_HUB_COORDS[upper]) return AGGREGATE_HUB_COORDS[upper];
  if (cachedCentroids.has(upper)) {
    return { name: cachedNames.get(upper) ?? upper, coord: cachedCentroids.get(upper)! };
  }
  const alias = NAME_ALIASES[upper] ?? cachedNames.get(upper);
  if (alias && cachedCentroids.has(alias)) {
    return { name: cachedNames.get(alias) ?? raw, coord: cachedCentroids.get(alias)! };
  }
  return null;
}

export function WorldMap({
  values,
  partnerValues = [],
  reporters = [],
  corridors = [],
  nonMappable,
}: WorldMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const [viewMode, setViewMode] = useState<"map" | "table">("map");
  const [showFlowLines, setShowFlowLines] = useState(true);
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

  const { exportLines, importLines, hubPoints } = useMemo(() => {
    const exp: FlowLineDatum[] = [];
    const imp: FlowLineDatum[] = [];
    const hubs = new Map<string, { name: string; value: [number, number, number]; isAggregate: boolean }>();

    if (!geoReady) {
      return { exportLines: exp, importLines: imp, hubPoints: [] };
    }

    const addHub = (key: string, name: string, coord: [number, number], isAggregate: boolean) => {
      if (!hubs.has(key)) {
        hubs.set(key, { name, value: [coord[0], coord[1], isAggregate ? 10 : 5], isAggregate });
      }
    };

    const primaryReporter = reporters[0]?.name ?? "";
    const primaryHub = resolveCoord(primaryReporter);
    const usePartnerArcs = partnerValues.length > 0 && primaryHub !== null;

    const rawFlows: Array<{
      fromName: string;
      toName: string;
      fromCoord: [number, number];
      toCoord: [number, number];
      flowCode: "export" | "import";
      valueUsd: number;
    }> = [];

    if (usePartnerArcs && primaryHub) {
      const repUpper = primaryReporter.toUpperCase();
      addHub(repUpper, primaryHub.name, primaryHub.coord, Boolean(AGGREGATE_HUB_COORDS[repUpper]));
      // Top 18 partners for a crisp, legible executive flow diagram.
      for (const pv of partnerValues.slice(0, 18)) {
        const pCenter = resolveCoord(pv.adm0_a3);
        if (!pCenter) continue;
        // Skip self-loops where centroid equals hub centroid.
        if (
          Math.abs(pCenter.coord[0] - primaryHub.coord[0]) < 0.5 &&
          Math.abs(pCenter.coord[1] - primaryHub.coord[1]) < 0.5
        ) {
          continue;
        }
        addHub(pv.adm0_a3, pv.name, pCenter.coord, false);
        if (pv.export_usd > 0) {
          rawFlows.push({
            fromName: primaryHub.name,
            toName: pv.name,
            fromCoord: primaryHub.coord,
            toCoord: pCenter.coord,
            flowCode: "export",
            valueUsd: pv.export_usd,
          });
        }
        if (pv.import_usd > 0) {
          rawFlows.push({
            fromName: pv.name,
            toName: primaryHub.name,
            fromCoord: pCenter.coord,
            toCoord: primaryHub.coord,
            flowCode: "import",
            valueUsd: pv.import_usd,
          });
        }
      }
    } else {
      for (const c of corridors.slice(0, 18)) {
        const rep = resolveCoord(c.reporter);
        const par = resolveCoord(c.partner);
        if (!rep || !par || c.value_usd <= 0) continue;
        const fcode = c.flow_code.toLowerCase();
        if (fcode !== "export" && fcode !== "import") continue;
        const isExport = fcode === "export";
        addHub(c.reporter.toUpperCase(), rep.name, rep.coord, Boolean(AGGREGATE_HUB_COORDS[c.reporter.toUpperCase()]));
        addHub(c.partner.toUpperCase(), par.name, par.coord, false);
        rawFlows.push({
          fromName: isExport ? rep.name : par.name,
          toName: isExport ? par.name : rep.name,
          fromCoord: isExport ? rep.coord : par.coord,
          toCoord: isExport ? par.coord : rep.coord,
          flowCode: isExport ? "export" : "import",
          valueUsd: c.value_usd,
        });
      }
    }

    const maxFlow = rawFlows.reduce((m, r) => Math.max(m, r.valueUsd), 0) || 1;
    for (const r of rawFlows) {
      const ratio = r.valueUsd / maxFlow;
      const width = Number((1.0 + ratio * 2.8).toFixed(2));
      const datum: FlowLineDatum = {
        fromName: r.fromName,
        toName: r.toName,
        flowCode: r.flowCode,
        valueUsd: r.valueUsd,
        coords: [r.fromCoord, r.toCoord],
        lineStyle: { width, opacity: 0.45 + ratio * 0.4 },
      };
      if (r.flowCode === "export") exp.push(datum);
      else imp.push(datum);
    }

    return { exportLines: exp, importLines: imp, hubPoints: Array.from(hubs.values()) };
  }, [geoReady, partnerValues, reporters, corridors]);

  const totalFlowCount = exportLines.length + importLines.length;

  const renderChart = (zoom = DEFAULT_ZOOM, center: [number, number] = DEFAULT_CENTER) => {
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
    const series: Record<string, unknown>[] = [
      {
        name: isPartner ? "Partner Trade Value" : "Reporter Trade Value",
        type: "map",
        geoIndex: 0,
        data: seriesData,
      },
    ];

    if (showFlowLines && totalFlowCount > 0) {
      series.push(
        {
          name: "Export Flows",
          type: "lines",
          coordinateSystem: "geo",
          zlevel: 2,
          effect: {
            show: true,
            period: 6,
            trailLength: 0.25,
            color: "#0f766e",
            symbol: "arrow",
            symbolSize: 5,
          },
          lineStyle: {
            color: "#0f766e",
            curveness: 0.2,
          },
          emphasis: {
            lineStyle: { width: 3.5, opacity: 1 },
          },
          data: exportLines,
        },
        {
          name: "Import Flows",
          type: "lines",
          coordinateSystem: "geo",
          zlevel: 2,
          effect: {
            show: true,
            period: 6,
            trailLength: 0.25,
            color: "#2251ff",
            symbol: "arrow",
            symbolSize: 5,
          },
          lineStyle: {
            color: "#2251ff",
            curveness: -0.2,
          },
          emphasis: {
            lineStyle: { width: 3.5, opacity: 1 },
          },
          data: importLines,
        },
        {
          name: "Trade Hubs",
          type: "scatter",
          coordinateSystem: "geo",
          zlevel: 3,
          symbolSize: (val: number[]) => (val[2] >= 10 ? 9 : 4.5),
          itemStyle: {
            color: (params: { data?: { isAggregate?: boolean } }) =>
              params.data?.isAggregate ? "#051c2c" : "#334e68",
            borderColor: "#ffffff",
            borderWidth: 1,
          },
          data: hubPoints,
        }
      );
    }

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
            const p = params as {
              seriesType?: string;
              name: string;
              data?: FlowLineDatum & { isAggregate?: boolean };
            };
            if (p.seriesType === "lines" && p.data) {
              const isExp = p.data.flowCode === "export";
              return [
                `<div style="font-family:Georgia,serif;font-size:13px"><strong>${p.data.fromName}</strong> &rarr; <strong>${p.data.toName}</strong></div>`,
                `<div style="margin-top:4px;border-top:1px solid #edf0f4;padding-top:4px;color:${isExp ? "#0f766e" : "#2251ff"}"><strong>${isExp ? "Export Flow" : "Import Flow"}:</strong> ${fmtUsd(p.data.valueUsd)}</div>`,
              ].join("");
            }
            if (p.seriesType === "scatter") {
              return `<div style="font-family:Georgia,serif;font-size:12px"><strong>${p.name}</strong>${p.data?.isAggregate ? `<div style="color:#64748b;font-size:11px">Aggregate reporter hub (not a single country polygon)</div>` : ""}</div>`;
            }
            const hit = valueByAdm0.get(String(p.name).toUpperCase());
            if (!hit) {
              return `<div style="font-family:monospace;color:#486581"><strong>${p.name}</strong></div><div style="color:#64748b">No observed ${isPartner ? "partner" : "reporter"} rows in active snapshot</div>`;
            }
            return [
              `<div style="font-family:Georgia,serif;font-size:13px"><strong>${hit.name}</strong> <span style="font-family:monospace;color:#64748b;font-size:11px">(${hit.adm0_a3})</span></div>`,
              `<div style="margin-top:4px;border-top:1px solid #edf0f4;padding-top:4px">Total: <strong>${fmtUsd(hit.total_usd)}</strong></div>`,
              `<div style="color:#0f766e">${isPartner ? "Exports to partner" : "Exports"}: ${fmtUsd(hit.export_usd)}</div>`,
              `<div style="color:#2251ff">${isPartner ? "Imports from partner" : "Imports"}: ${fmtUsd(hit.import_usd)}</div>`,
              `<div style="color:#64748b;font-size:11px;margin-top:3px">Rows: ${hit.obs_count} (${isPartner ? "partner view" : "reporter view"}) • Joined on ADM0_A3</div>`,
            ].join("");
          },
        },
        visualMap: {
          min: 0,
          max: maxVal,
          seriesIndex: 0,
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
        geo: {
          map: MAP_NAME,
          roam: true,
          scaleLimit: SCALE_LIMIT,
          zoom,
          center,
          selectedMode: false,
          itemStyle: {
            areaColor: "#eef2f6",
            borderColor: "#cbd5e1",
            borderWidth: 0.6,
          },
          emphasis: {
            label: { show: false },
            itemStyle: { areaColor: "#dbeafe" },
          },
        },
        series,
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
  }, [viewMode, geoReady, activeValues, perspective, showFlowLines, exportLines, importLines]);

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
            {viewMode === "map" && totalFlowCount > 0 && (
              <button
                type="button"
                onClick={() => setShowFlowLines((v) => !v)}
                className={`inline-flex items-center gap-1 rounded-sm border px-2.5 py-1 text-xs font-medium ${
                  showFlowLines
                    ? "border-[#0f766e] bg-[#0f766e]/10 text-[#0f766e]"
                    : "border-[#dde2e8] bg-white text-[#486581] hover:text-[#051c2c]"
                }`}
              >
                <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
                Flow Lines
              </button>
            )}
            {viewMode === "map" && (
              <button
                type="button"
                onClick={() => renderChart(DEFAULT_ZOOM, DEFAULT_CENTER)}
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
          <div className="px-5 py-2 bg-[#f1f4f8] border-b border-[#dde2e8] text-[11px] text-[#334e68] flex flex-wrap items-center justify-between gap-2">
            <span>
              Aggregate reporter has no single country polygon. Displaying bilateral partner economies — joined strictly on <span className="code-mono">ADM0_A3</span>.
            </span>
            {showFlowLines && totalFlowCount > 0 && (
              <span className="inline-flex items-center gap-3 text-[11px] font-medium">
                <span className="inline-flex items-center gap-1 text-[#0f766e]">
                  <span className="inline-block w-3 h-0.5 bg-[#0f766e]" />
                  Export ({exportLines.length})
                </span>
                <span className="inline-flex items-center gap-1 text-[#2251ff]">
                  <span className="inline-block w-3 h-0.5 bg-[#2251ff]" />
                  Import ({importLines.length})
                </span>
              </span>
            )}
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
          <span>Join key: <span className="code-mono">ADM0_A3</span> / <span className="code-mono">ISO_A3_EH</span> (<span className="code-mono">ISO_A2</span> never used) • Zoom clamped 1x–6x</span>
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
