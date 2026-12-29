import { useI18n } from "../i18n";
import countries from "i18n-iso-countries";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import { RotateCcw, Table2, Map as MapIcon, Globe2, GitBranch, X, ZoomIn, ZoomOut } from "lucide-react";
import { api } from "../lib/api";
import { fmtUsd, fmtUsdMillions } from "../lib/format";
import { formatFlowLabel } from "../lib/labels";
import { Globe3D, relativeFlow, type GlobeFlowArc, type RouteMetrics } from "./Globe3D";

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
  details?: RouteMetrics;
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
  fromCode: string;
  toCode: string;
  flowCode: "export" | "import";
  valueUsd: number;
  coords: [[number, number], [number, number]];
  lineStyle?: { width: number; opacity: number };
}

const MAP_NAME = "memory_intel_ne50m";
const SCALE_LIMIT = { min: 1.0, max: 6.0 };
const DEFAULT_ZOOM = 1.08;
const DEFAULT_CENTER: [number, number] = [35, 18];

const AGGREGATE_HUB_COORDS: Record<string, { code: string; name: string; coord: [number, number] }> = {
  EU27_2020: { code: "EU27_2020", name: "EU27 Hub (27 States)", coord: [4.35, 50.85] },
  EU27: { code: "EU27", name: "EU27 Hub (27 States)", coord: [4.35, 50.85] },
  EU: { code: "EU", name: "EU Hub (Aggregate)", coord: [4.35, 50.85] },
};

const NAME_ALIASES: Record<string, string> = {
  "REPUBLIC OF KOREA": "KOR",
  "SOUTH KOREA": "KOR",
  KOREA: "KOR",
  EL: "GRC",
  XK: "KOS",
  UK: "GBR",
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
  AUSTRIA: "AUT",
  AT: "AUT",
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
  SERBIA: "SRB",
  XS: "SRB",
};

let registeredMap = false;
let cachedRawGeo: Record<string, unknown> | null = null;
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

function prepareGeoJson(raw: Record<string, unknown>): Record<string, unknown> {
  const features = Array.isArray(raw.features) ? raw.features : [];
  const pendingAliases: Array<[string, string]> = [];

  // Pass 1: register primary ADM0_A3 / joinKey centroids and display names for all features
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

    const lx = Number(props.LABEL_X ?? NaN);
    const ly = Number(props.LABEL_Y ?? NaN);
    if (Number.isFinite(lx) && Number.isFinite(ly) && Math.abs(lx) <= 180 && Math.abs(ly) <= 90) {
      cachedCentroids.set(joinKey, [lx, ly]);
    } else {
      const center = computePolygonCenter(f.geometry as Record<string, unknown> | undefined);
      if (center) cachedCentroids.set(joinKey, center);
    }
    if (isoEh && isoEh !== "-99" && isoEh !== joinKey) {
      pendingAliases.push([isoEh, joinKey]);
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

  // Pass 2: only alias ISO_A3_EH when it does not collide with an existing primary country key
  for (const [isoEh, joinKey] of pendingAliases) {
    if (!cachedCentroids.has(isoEh) && !NAME_ALIASES[isoEh]) {
      NAME_ALIASES[isoEh] = joinKey;
    }
  }

  return { ...raw, features: normalized };
}

function resolveCoord(codeOrName: string): { code: string; name: string; coord: [number, number] } | null {
  const raw = String(codeOrName ?? "").trim();
  if (!raw) return null;
  const upper = raw.toUpperCase();
  if (AGGREGATE_HUB_COORDS[upper]) return AGGREGATE_HUB_COORDS[upper];
  const iso = countries.alpha2ToAlpha3(upper) ?? upper;
  const code = cachedCentroids.has(upper)
    ? upper
    : cachedCentroids.has(iso)
    ? iso
    : NAME_ALIASES[upper] ?? NAME_ALIASES[iso] ?? cachedNames.get(upper);
  if (!code) return null;
  const coord = cachedCentroids.get(code);
  if (!coord || !coord.every(Number.isFinite) || Math.abs(coord[0]) > 180 || Math.abs(coord[1]) >= 90) return null;
  return { code, name: cachedNames.get(code) ?? code, coord };
}

export function WorldMap({
  values,
  partnerValues = [],
  reporters = [],
  corridors = [],
  nonMappable,
}: WorldMapProps) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const [viewMode, setViewMode] = useState<"globe" | "map" | "table">("globe");
  const [showFlowLines, setShowFlowLines] = useState(true);
  const [direction, setDirection] = useState("both");
  const [routeId, setRouteId] = useState("");
  const [resetToken, setResetToken] = useState(0);
  const [zoomSignal, setZoomSignal] = useState<{ seq: number; factor: number }>({ seq: 0, factor: 1 });
  const mapZoomRef = useRef(DEFAULT_ZOOM);
  const [selected, setSelected] = useState<string[]>([]);
  const selectedCode = selected[0] ?? null;
  const setSelectedCode = useCallback((code: string | null) => {
    setSelected(old => !code ? [] : old.includes(code) ? old.filter(c => c !== code) : [...old, code]);
    setRouteId("");
    setDirection("both");
    setShowFlowLines(true);
  }, []);
  const setSelectedCodeRef = useRef(setSelectedCode);
  setSelectedCodeRef.current = setSelectedCode;
  const [perspective, setPerspective] = useState<"reporter" | "partner">(() =>
    values.length === 0 && partnerValues.length > 0 ? "partner" : "reporter"
  );
  const [geoReady, setGeoReady] = useState(registeredMap);
  const [geoJson, setGeoJson] = useState<Record<string, unknown> | null>(cachedRawGeo);
  const [geoError, setGeoError] = useState<string | null>(null);

  useEffect(() => {
    if (values.length === 0 && partnerValues.length > 0) {
      setPerspective("partner");
    }
  }, [values.length, partnerValues.length]);

  const activeValues = perspective === "partner" ? partnerValues : values;

  useEffect(() => {
    if (registeredMap && cachedRawGeo) {
      setGeoJson(cachedRawGeo);
      setGeoReady(true);
      return;
    }
    let cancelled = false;
    api
      .geoWorld()
      .then((raw) => {
        if (cancelled) return;
        const prepared = prepareGeoJson(raw);
        cachedRawGeo = prepared;
        echarts.registerMap(
          MAP_NAME,
          prepared as unknown as Parameters<typeof echarts.registerMap>[1]
        );
        registeredMap = true;
        setGeoJson(prepared);
        setGeoReady(true);
      })
      .catch((err) => {
        if (!cancelled) setGeoError(err instanceof Error ? err.message : tr("Failed to load map", "地图加载失败"));
      });
    return () => {
      cancelled = true;
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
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

  // Direct bilateral reporters actually present in corridors (data-driven for partner-only tooltips)
  const directBilateralReporters = useMemo(() => {
    const s = new Set<string>();
    if (!geoReady) return s;
    for (const c of corridors) {
      const r = resolveCoord(c.reporter);
      if (r) s.add(r.code.toUpperCase());
    }
    return s;
  }, [corridors, geoReady]);

  // Build full arc list once per data change (no dependency on `selected`!)
  const allGlobeFlows = useMemo<GlobeFlowArc[]>(() => {
    if (!geoReady) return [];

    const allFlows: GlobeFlowArc[] = [];
    const primaryReporter = reporters[0]?.name ?? "";
    const primaryHub = resolveCoord(primaryReporter);
    const usePartnerArcs = !corridors.length && reporters.length === 1 && partnerValues.length > 0 && primaryHub !== null;

    if (usePartnerArcs && primaryHub) {
      const repUpper = primaryHub.code.toUpperCase();
      partnerValues.forEach((pv, idx) => {
        const pCenter = resolveCoord(pv.adm0_a3);
        if (!pCenter) return;
        if (
          Math.abs(pCenter.coord[0] - primaryHub.coord[0]) < 0.5 &&
          Math.abs(pCenter.coord[1] - primaryHub.coord[1]) < 0.5
        ) {
          return;
        }
        if (pv.export_usd > 0) {
          allFlows.push({
            id: `${repUpper}-${pCenter.code}-export-${idx}`,
            fromCode: repUpper,
            toCode: pCenter.code,
            fromName: primaryHub.name,
            toName: pv.name,
            fromCoord: primaryHub.coord,
            toCoord: pCenter.coord,
            flowCode: "export",
            valueUsd: pv.export_usd,
          });
        }
        if (pv.import_usd > 0) {
          allFlows.push({
            id: `${pCenter.code}-${repUpper}-import-${idx}`,
            fromCode: pCenter.code,
            toCode: repUpper,
            fromName: pv.name,
            toName: primaryHub.name,
            fromCoord: pCenter.coord,
            toCoord: primaryHub.coord,
            flowCode: "import",
            valueUsd: pv.import_usd,
          });
        }
      });
    } else {
      corridors.forEach((c, idx) => {
        const rep = resolveCoord(c.reporter);
        const par = resolveCoord(c.partner);
        if (!rep || !par || rep.code === par.code || !Number.isFinite(c.value_usd) || c.value_usd <= 0) return;
        const fcode = c.flow_code.toLowerCase();
        if (fcode !== "export" && fcode !== "import") return;
        const isExport = fcode === "export";
        const fromCode = isExport ? rep.code : par.code;
        const toCode = isExport ? par.code : rep.code;
        allFlows.push({
          details: c.details,
          id: `${fromCode}-${toCode}-${fcode}-${idx}`,
          fromCode,
          toCode,
          fromName: isExport ? rep.name : par.name,
          toName: isExport ? par.name : rep.name,
          fromCoord: isExport ? rep.coord : par.coord,
          toCoord: isExport ? par.coord : rep.coord,
          flowCode: isExport ? "export" : "import",
          valueUsd: c.value_usd,
        });
      });
    }

    return allFlows;
  }, [geoReady, partnerValues, reporters, corridors]);

  const ranked = useMemo(() => allGlobeFlows.filter(f =>
    (!selected.length || selected.includes(f.fromCode) || selected.includes(f.toCode)) &&
    (viewMode !== "globe" || direction === "both" || direction === relativeFlow(f,selected))
  ).sort((a,b) => b.valueUsd - a.valueUsd), [allGlobeFlows, selected, direction, viewMode]);
  const selectedFlows = selectedCode ? ranked : [];
  const economyOptions = useMemo(() => {
    const codes = new Map<string, string>();
    for (const f of allGlobeFlows) {
      codes.set(f.fromCode, f.fromName);
      codes.set(f.toCode, f.toName);
    }
    return [...codes.entries()].sort((a,b) => a[1].localeCompare(b[1]));
  }, [allGlobeFlows]);
  const TOP_FLOW_CAP = 50;
  const displayedGlobeFlows = useMemo(() => ranked.slice(0, TOP_FLOW_CAP), [ranked]);
  const focus = displayedGlobeFlows.find(a => a.id === routeId);
  const pickRoute = useCallback((id: string) => {
    setRouteId(current => current === id ? "" : id);
  }, []);

  const selectedInfo = selected.length === 1 && selectedCode ? valueByAdm0.get(selectedCode.toUpperCase()) : undefined;
  const totalFlowCount = displayedGlobeFlows.length;
  const exportCount = displayedGlobeFlows.filter((f) => relativeFlow(f,selected) === "export").length;
  const importCount = displayedGlobeFlows.filter((f) => relativeFlow(f,selected) === "import").length;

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
        name: isPartner
          ? tr("Partner Trade Value", "伙伴贸易额")
          : tr("Reporter Trade Value", "报告方贸易额"),
        type: "map",
        geoIndex: 0,
        data: seriesData,
      },
    ];

    const maxMapFlow = displayedGlobeFlows.reduce((m, f) => Math.max(m, f.valueUsd), 0) || 1;
    const mapExp: FlowLineDatum[] = [];
    const mapImp: FlowLineDatum[] = [];
    const mapHubMap = new Map<
      string,
      {
        name: string;
        value: [number, number, number];
        isAggregate: boolean;
        itemStyle: { opacity: number; color: string; borderColor: string; borderWidth: number };
      }
    >();

    const setHub = (code: string, name: string, coord: [number, number]) => {
      if (mapHubMap.has(code)) return;
      const isAgg = Boolean(AGGREGATE_HUB_COORDS[code]);
      const isSel = selected.includes(code);
      const isFocusEnd = focus ? focus.fromCode === code || focus.toCode === code : false;
      const opacity = focus ? (isFocusEnd || isSel ? 1 : 0.14) : isSel ? 1 : 0.85;
      mapHubMap.set(code, {
        name,
        value: [coord[0], coord[1], isSel || isFocusEnd || isAgg ? 10 : 5],
        isAggregate: isAgg,
        itemStyle: {
          opacity,
          color: isAgg ? "#051c2c" : isFocusEnd || isSel ? "#2251ff" : "#334e68",
          borderColor: "#ffffff",
          borderWidth: 1,
        },
      });
    };

    displayedGlobeFlows.forEach((f) => {
      const rel = relativeFlow(f, selected);
      const ratio = f.valueUsd / maxMapFlow;
      const sizeScale = Math.pow(ratio, 0.55);
      const isFocus = focus ? f.id === focus.id : false;
      const width = Number(((isFocus ? 2.4 : 0.85) + sizeScale * 3.8).toFixed(2));
      const opacity = focus ? (isFocus ? 0.95 : 0.16) : 0.35 + sizeScale * 0.55;
      const item: FlowLineDatum & { symbol?: [string, string]; symbolSize?: [number, number] } = {
        fromName: f.fromName,
        toName: f.toName,
        fromCode: f.fromCode,
        toCode: f.toCode,
        flowCode: rel === "export" ? "export" : "import",
        valueUsd: f.valueUsd,
        coords: [f.fromCoord, f.toCoord],
        lineStyle: { width, opacity },
        symbol: ["none", "arrow"],
        symbolSize: [Math.round(4 + sizeScale * 6), Math.round(5 + sizeScale * 8)],
      };
      if (rel === "export") mapExp.push(item);
      else mapImp.push(item);
      setHub(f.fromCode, f.fromName, f.fromCoord);
      setHub(f.toCode, f.toName, f.toCoord);
    });

    if (showFlowLines && (mapExp.length > 0 || mapImp.length > 0)) {
      series.push(
        {
          name: tr("Export Flows", "出口流向"),
          type: "lines",
          coordinateSystem: "geo",
          zlevel: 1,
          effect: { show: false },
          symbol: ["none", "arrow"],
          lineStyle: { color: "#0f766e", curveness: 0.2 },
          emphasis: { lineStyle: { width: 4.2, opacity: 1 } },
          data: mapExp,
        },
        {
          name: tr("Import Flows", "进口流向"),
          type: "lines",
          coordinateSystem: "geo",
          zlevel: 1,
          effect: { show: false },
          symbol: ["none", "arrow"],
          lineStyle: { color: "#2251ff", curveness: -0.2 },
          emphasis: { lineStyle: { width: 4.2, opacity: 1 } },
          data: mapImp,
        },
        {
          name: tr("Trade Hubs", "贸易枢纽"),
          type: "scatter",
          coordinateSystem: "geo",
          zlevel: 2,
          symbolSize: (val: number[]) => (val[2] >= 10 ? 9 : 5),
          data: Array.from(mapHubMap.values()),
        }
      );

      // Animate arrows ONLY on the focused flow to avoid 1,368 concurrent animated effects
      if (focus) {
        const isExpFocus = relativeFlow(focus, selected) === "export";
        series.push({
          name: tr("Focused Flow", "聚焦流向"),
          type: "lines",
          coordinateSystem: "geo",
          zlevel: 2,
          effect: {
            show: true,
            period: 12.0,
            trailLength: 0.25,
            color: isExpFocus ? "#14b8a6" : "#3b82f6",
            symbol: "arrow",
            symbolSize: 5.5,
          },
          lineStyle: {
            color: isExpFocus ? "#0f766e" : "#2251ff",
            width: 2.8,
            opacity: 0.95,
            curveness: isExpFocus ? 0.2 : -0.2,
          },
          data: [
            {
              fromName: focus.fromName,
              toName: focus.toName,
              fromCode: focus.fromCode,
              toCode: focus.toCode,
              flowCode: isExpFocus ? "export" : "import",
              valueUsd: focus.valueUsd,
              coords: [focus.fromCoord, focus.toCoord],
            },
          ],
        });
      }
    }

    const partnerOnlyNote = tr(
      "Partner-reported only (no direct reporter feed active in this snapshot).",
      "仅限对手方上报（当前快照未接入该经济体直报数据）。"
    );

    chart.setOption(
      {
        backgroundColor: "#f8fafc",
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
                `<div style="margin-top:4px;border-top:1px solid #edf0f4;padding-top:4px;color:${isExp ? "#0f766e" : "#2251ff"}"><strong>${isExp ? tr("Export Flow", "出口流向") : tr("Import Flow", "进口流向")}:</strong> ${fmtUsd(p.data.valueUsd)}</div>`,
              ].join("");
            }
            if (p.seriesType === "scatter") {
              return `<div style="font-family:Georgia,serif;font-size:12px"><strong>${p.name}</strong>${p.data?.isAggregate ? `<div style="color:#64748b;font-size:11px">${tr("Aggregate reporter hub (not a single country polygon)", "汇总报告枢纽（非单一国家轮廓）")}</div>` : ""}</div>`;
            }
            const codeUpper = String(p.name).toUpperCase();
            const isPartnerOnly =
              directBilateralReporters.size > 0 && !directBilateralReporters.has(codeUpper);
            const hit = valueByAdm0.get(codeUpper);
            if (!hit) {
              return [
                `<div style="font-family:monospace;color:#486581"><strong>${p.name}</strong></div>`,
                `<div style="color:#64748b">${isPartner ? tr("No observed partner rows in active snapshot", "当前快照无观测伙伴记录") : tr("No observed reporter rows in active snapshot", "当前快照无观测报告方记录")}</div>`,
                isPartnerOnly ? `<div style="color:#64748b;font-size:11px;margin-top:3px">${partnerOnlyNote}</div>` : "",
              ].join("");
            }
            return [
              `<div style="font-family:Georgia,serif;font-size:13px"><strong>${hit.name}</strong> <span style="font-family:monospace;color:#64748b;font-size:11px">(${hit.adm0_a3})</span></div>`,
              `<div style="margin-top:4px;border-top:1px solid #edf0f4;padding-top:4px">${tr("Total:", "合计：")} <strong>${fmtUsd(hit.total_usd)}</strong></div>`,
              `<div style="color:#0f766e">${isPartner ? tr("Exports to partner", "对伙伴出口") : tr("Exports", "出口")}: ${fmtUsd(hit.export_usd)}</div>`,
              `<div style="color:#2251ff">${isPartner ? tr("Imports from partner", "自伙伴进口") : tr("Imports", "进口")}: ${fmtUsd(hit.import_usd)}</div>`,
              isPartnerOnly ? `<div style="color:#64748b;font-size:11px;margin-top:3px">${partnerOnlyNote}</div>` : "",
              `<div style="color:#64748b;font-size:11px;margin-top:3px">${tr("Click to isolate flows • Joined on ADM0_A3", "点击筛选流向 • 按 ADM0_A3 连接")}</div>`,
            ].join("");
          },
        },
        visualMap: {
          type: "piecewise",
          seriesIndex: 0,
          left: 16,
          bottom: 16,
          itemWidth: 14,
          itemHeight: 10,
          itemGap: 4,
          textStyle: { color: "#334e68", fontSize: 10 },
          backgroundColor: "rgba(255,255,255,0.92)",
          borderColor: "#dde2e8",
          borderWidth: 1,
          padding: [8, 10],
          pieces: (() => {
            const fmt = (v: number) =>
              v >= 1e9 ? `$${(v / 1e9).toFixed(v >= 1e10 ? 0 : 1)}B`
              : v >= 1e6 ? `$${(v / 1e6).toFixed(v >= 1e8 ? 0 : 1)}M`
              : v >= 1e3 ? `$${(v / 1e3).toFixed(0)}K`
              : `$${Math.round(v)}`;
            const s = [0.002, 0.01, 0.04, 0.12, 0.35].map((p) => maxVal * p);
            return [
              { max: s[0], label: `< ${fmt(s[0])}`, color: "#dbeafe" },
              { min: s[0], max: s[1], label: `${fmt(s[0])}–${fmt(s[1])}`, color: "#93c5fd" },
              { min: s[1], max: s[2], label: `${fmt(s[1])}–${fmt(s[2])}`, color: "#3b82a6" },
              { min: s[2], max: s[3], label: `${fmt(s[2])}–${fmt(s[3])}`, color: "#0d9488" },
              { min: s[3], max: s[4], label: `${fmt(s[3])}–${fmt(s[4])}`, color: "#1d4ed8" },
              { min: s[4], label: `≥ ${fmt(s[4])}`, color: "#0f2966" },
            ];
          })(),
          show: activeValues.length > 0,
        },
        geo: {
          map: MAP_NAME,
          roam: true,
          boundingCoords: [
            [-180, -58],
            [180, 82],
          ],
          top: 0,
          bottom: 0,
          left: "center",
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

  // Init / dispose ECharts instance ONLY when entering/leaving 2D Map mode or geo finishes loading
  useEffect(() => {
    if (viewMode !== "map" || !geoReady || !containerRef.current) return;
    const chart = echarts.init(containerRef.current, undefined, { renderer: "canvas" });
    chartRef.current = chart;

    chart.on("click", (params: { seriesType?: string; name?: string }) => {
      if (params.seriesType === "map" && params.name) {
        const code = String(params.name).toUpperCase();
        setSelectedCodeRef.current(code);
      }
    });

    // Keep 2D map safely inside viewport bounds when panning or zooming
    chart.on("georoam", () => {
      const opt = chart.getOption() as { geo?: Array<{ center?: [number, number]; zoom?: number }> };
      const g = opt.geo?.[0];
      if (!g) return;
      const patch: { center?: [number, number]; zoom?: number } = {};
      if (typeof g.zoom === "number" && g.zoom < SCALE_LIMIT.min) {
        patch.zoom = SCALE_LIMIT.min;
      }
      if (Array.isArray(g.center)) {
        const clampedLon = Math.max(-140, Math.min(140, Number(g.center[0])));
        const clampedLat = Math.max(-42, Math.min(62, Number(g.center[1])));
        if (clampedLon !== g.center[0] || clampedLat !== g.center[1]) {
          patch.center = [clampedLon, clampedLat];
        }
      }
      if (patch.zoom !== undefined || patch.center !== undefined) {
        chart.setOption({ geo: [patch] });
      }
    });

    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(containerRef.current);

    return () => {
      ro.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, [viewMode, geoReady]);

  // Update chart options when data/selection/language changes without destroying the ECharts instance
  useEffect(() => {
    if (viewMode !== "map" || !geoReady || !chartRef.current) return;
    renderChart();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewMode, geoReady, activeValues, perspective, showFlowLines, displayedGlobeFlows, selected, focus?.id, chinese]);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-4 gap-5">
      {/* Main Globe / Map / Table Card */}
      <div className={`min-w-0 ${viewMode==="globe" && showFlowLines ? "xl:col-span-3":"xl:col-span-4"} rounded-sm border border-[#dde2e8] bg-white overflow-hidden`}>
        <div className="px-5 py-3.5 border-b border-[#dde2e8] flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-editorial text-base text-[#051c2c]">
              {tr("Bilateral trade flows", "贸易额与全球流向")}
            </h2>
            <p className="text-[11px] text-[#64748b] mt-0.5">
              {selectedCode
                ? tr(
                    `Focused on ${selectedInfo?.name ?? selected.join(", ")} — ${selectedFlows.length} matching flows`,
                    `已聚焦 ${selectedInfo?.name ?? selected.join(", ")} — ${selectedFlows.length} 条匹配流向`
                  )
                : perspective === "partner"
                ? tr(
                    `Bilateral partner economies (${activeValues.length} mapped) — Natural Earth 1:50m`,
                    `双边伙伴经济体（已映射 ${activeValues.length} 个）— Natural Earth 1:50m`
                  )
                : tr(
                    "Click countries to combine their trade flows. Select a route to highlight its direction.",
                    "点击国家/地区以组合查看贸易流向；选择单条路线可高亮方向。"
                  )}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {partnerValues.length > 0 && (
              <div className="inline-flex rounded-sm border border-[#dde2e8] overflow-hidden">
                <button
                  type="button"
                  onClick={() => setPerspective("reporter")}
                  className={`px-2 py-1 text-xs font-medium ${
                    perspective === "reporter"
                      ? "bg-[#334e68] text-white"
                      : "bg-white text-[#486581] hover:text-[#051c2c]"
                  }`}
                >
                  {tr("Reporter", "报告方")} ({values.length})
                </button>
                <button
                  type="button"
                  onClick={() => setPerspective("partner")}
                  className={`px-2 py-1 text-xs font-medium ${
                    perspective === "partner"
                      ? "bg-[#334e68] text-white"
                      : "bg-white text-[#486581] hover:text-[#051c2c]"
                  }`}
                >
                  {tr("Partner", "伙伴")} ({partnerValues.length})
                </button>
              </div>
            )}
            {viewMode !== "table" && totalFlowCount > 0 && (
              <button
                type="button"
                onClick={() => setShowFlowLines((v) => !v)}
                className={`inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-xs font-medium ${
                  showFlowLines
                    ? "border-[#0f766e] bg-[#0f766e]/10 text-[#0f766e]"
                    : "border-[#dde2e8] bg-white text-[#486581] hover:text-[#051c2c]"
                }`}
              >
                <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
                {tr("Flows", "流向")}
              </button>
            )}
            {viewMode !== "table" && (
              <div className="inline-flex items-center rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
                <button
                  type="button"
                  onClick={() => {
                    if (viewMode === "globe") {
                      setZoomSignal((s) => ({ seq: s.seq + 1, factor: 1.25 }));
                    } else {
                      mapZoomRef.current = Math.min(8, mapZoomRef.current * 1.25);
                      renderChart(mapZoomRef.current, DEFAULT_CENTER);
                    }
                  }}
                  aria-label={tr("Zoom in", "放大")}
                  title={tr("Zoom in (+)", "放大 (+)")}
                  className="inline-flex items-center justify-center px-1.5 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa] border-r border-[#dde2e8]"
                >
                  <ZoomIn className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (viewMode === "globe") {
                      setZoomSignal((s) => ({ seq: s.seq + 1, factor: 0.8 }));
                    } else {
                      mapZoomRef.current = Math.max(0.8, mapZoomRef.current * 0.8);
                      renderChart(mapZoomRef.current, DEFAULT_CENTER);
                    }
                  }}
                  aria-label={tr("Zoom out", "缩小")}
                  title={tr("Zoom out (-)", "缩小 (-)")}
                  className="inline-flex items-center justify-center px-1.5 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa] border-r border-[#dde2e8]"
                >
                  <ZoomOut className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedCode(null);
                    setRouteId(""); setDirection("both");
                    setResetToken((n) => n + 1);
                    mapZoomRef.current = DEFAULT_ZOOM;
                    if (viewMode === "map") renderChart(DEFAULT_ZOOM, DEFAULT_CENTER);
                  }}
                  className="inline-flex items-center gap-1 px-2 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa]"
                >
                  <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
                  {tr("Reset", "重置")}
                </button>
              </div>
            )}
            <div className="inline-flex rounded-sm border border-[#dde2e8] overflow-hidden">
              <button
                type="button"
                onClick={() => setViewMode("globe")}
                className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs font-medium ${
                  viewMode === "globe"
                    ? "bg-[#051c2c] text-white"
                    : "bg-white text-[#486581] hover:text-[#051c2c]"
                }`}
              >
                <Globe2 className="h-3.5 w-3.5" aria-hidden="true" />
                {tr("3D Globe", "三维地球")}
              </button>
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
                {tr("2D Map", "平面地图")}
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
                {tr("Table", "表格")}
              </button>
            </div>
          </div>
        </div>

        {viewMode !== "table" && showFlowLines && <>
          <div className="px-4 py-2 flex flex-wrap gap-2 items-center justify-between bg-slate-50 border-b border-slate-200 text-xs">
            <div className="flex gap-1">
              {[["both","Both","全部"],["export",selectedCode?"Outgoing":"Exports","流出"],["import",selectedCode?"Incoming":"Imports","流入"],...(selected.length>1?[["internal","Between selected","内部"]]:[])].map(([v,en,zh]) =>
                <button key={v} type="button" aria-pressed={direction===v} onClick={()=>{setDirection(v);setRouteId("");}}
                  className={`px-2 py-1 rounded-sm ${direction===v?"bg-[#102a43] text-white":"text-slate-600"}`}>
                  {chinese ? zh : en}</button>)}
            </div>
            <select className="border border-slate-300 rounded-sm bg-white px-2 py-1 max-w-40"
              aria-label={tr("Add country", "添加国家/地区")} value="" onChange={e => setSelectedCode(e.target.value)}>
              <option value="" disabled>{tr("+ Add country", "+ 选择国家")}</option>
              {economyOptions.filter(([code]) => !selected.includes(code)).map(([code,name]) =>
                <option key={code} value={code}>{name} ({code})</option>)}
            </select>
            {selectedCode ? <div className="flex gap-1 flex-wrap">
              {selected.map(code => <button type="button" key={code} onClick={() => setSelectedCode(code)}
                className="rounded-sm border border-slate-300 bg-white px-2 py-1">{code} ×</button>)}
              <span className="self-center">{tr(`All ${ranked.length} routes`, `共 ${ranked.length} 条路线`)}</span>
            </div> : null}
            <span className="font-medium">
              <span className="text-teal-700">▶ {selectedCode ? tr("Outgoing", "流出") : tr("Exports", "出口")} ({exportCount})</span> ·{" "}
              <span className="text-blue-700">▶ {selectedCode ? tr("Incoming", "流入") : tr("Imports", "进口")} ({importCount})</span>
              {selected.length>1 && <span className="text-amber-800"> · {tr("Between", "内部")} ({totalFlowCount-exportCount-importCount})</span>}
            </span>
          </div>
          {focus ? <div className="bg-white border-b border-slate-200 text-[#051c2c] flex flex-wrap gap-3 justify-between items-center px-5 py-2">
            <div className="flex items-center gap-4 text-sm">
              <div><div className="text-[10px] text-[#486581] uppercase tracking-widest">{tr("From", "起点")}</div>{focus.fromName}</div>
              <span className="text-xl text-[#486581]">→</span>
              <div><div className="text-[10px] text-[#486581] uppercase tracking-widest">{tr("To", "终点")}</div>{focus.toName}</div>
            </div>
            <div className="text-right"><strong>{fmtUsdMillions(focus.valueUsd)}</strong>
              <div className="text-xs text-[#486581]">{focus.flowCode==="export" ? focus.fromName : focus.toName} · {formatFlowLabel(focus.flowCode, chinese)}</div></div>
          </div> : !ranked.length ? <p className="p-4 text-sm">{tr("No routes for this selection.", "当前筛选无双边路线。")}</p> : null}
          {focus?.details && <RouteAnalysis route={focus} chinese={chinese}/>}
          {!focus && ranked[0]?.details && <div className="px-5 py-3 text-sm bg-white border-b border-slate-200">
            <div className="text-xs text-slate-500">{tr("Largest reported flow", "最大申报流向")} · {ranked[0].details.monthly[0]?.period} – {ranked[0].details.monthly.at(-1)?.period}</div>
            <button type="button" className="text-left hover:underline" onClick={()=>pickRoute(ranked[0].id)}>
              <strong>{ranked[0].fromName} → {ranked[0].toName} · {fmtUsdMillions(ranked[0].valueUsd)}</strong>
              {" · "}
              {tr(
                `${ranked[0].details.share}% of ${ranked[0].flowCode==="export"?ranked[0].fromCode:ranked[0].toCode} reported bilateral ${ranked[0].flowCode}s`,
                `占 ${ranked[0].flowCode==="export"?ranked[0].fromCode:ranked[0].toCode} 申报双边${ranked[0].flowCode==="export"?"出口":"进口"}的 ${ranked[0].details.share}%`
              )}
              <span className="text-blue-700"> · {tr("Analyze route", "分析路线")}</span>
            </button>
          </div>}
        </>}

        {viewMode === "globe" ? (
          geoError ? (
            <div className="h-[420px] flex items-center justify-center text-[#b42318] text-sm">
              {tr(`Map load failed: ${geoError}`, `地图加载失败：${geoError}`)}
            </div>
          ) : !geoReady ? (
            <div className="h-[420px] flex items-center justify-center text-[#64748b] text-sm">
              {tr("Loading Natural Earth 1:50m 3D Globe…", "正在加载 Natural Earth 1:50m 三维地球…")}
            </div>
          ) : (
            <Globe3D
              geoJson={geoJson}
              activeValues={activeValues}
              focus={focus}
              onPick={pickRoute}
              flows={displayedGlobeFlows}
              selected={selected}
              onSelectCountry={setSelectedCode}
              showFlowLines={showFlowLines}
              perspective={perspective}
              resetToken={resetToken}
              zoomSignal={zoomSignal}
              directReporterCodes={directBilateralReporters}
            />
          )
        ) : viewMode === "map" ? (
          <div className="relative h-[420px] bg-white">
            {geoError && (
              <div className="absolute inset-0 flex items-center justify-center text-[#b42318] text-sm">
                {tr(`Map load failed: ${geoError}`, `地图加载失败：${geoError}`)}
              </div>
            )}
            {!geoReady && !geoError && (
              <div className="absolute inset-0 flex items-center justify-center text-[#64748b] text-sm">
                {tr("Loading Natural Earth 1:50m GeoJSON…", "正在加载 Natural Earth 1:50m 地理数据…")}
              </div>
            )}
            <div ref={containerRef} className="w-full h-full" />
          </div>
        ) : (
          <div className="bg-white text-[#132a42] overflow-x-auto max-h-[460px]">
            <table className="w-full text-xs border-collapse">
              <thead className="bg-[#f1f4f8] sticky top-0 border-b border-[#dde2e8]">
                <tr>
                  <th className="text-left px-4 py-2 font-semibold text-[#334e68]">{tr("Economy", "经济体")}</th>
                  <th className="text-left px-4 py-2 font-semibold text-[#334e68]">ADM0_A3</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">{tr("Exports (USD)", "出口（美元）")}</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">{tr("Imports (USD)", "进口（美元）")}</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">{tr("Total (USD)", "合计（美元）")}</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">{tr("Rows", "条数")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#edf0f4]">
                {activeValues.length === 0 ? (
                  <tr>
                    <td colSpan={6} className="px-4 py-6 text-center text-[#64748b]">
                      {tr("No mappable country values in active snapshot.", "当前快照无可映射国家/地区数据。")}
                    </td>
                  </tr>
                ) : (
                  activeValues.map((row) => (
                    <tr
                      key={row.adm0_a3}
                      onClick={() => {
                        setSelectedCode(row.adm0_a3.toUpperCase());
                        setViewMode("globe");
                      }}
                      className={`cursor-pointer hover:bg-[#eef2f6] ${
                        selected.includes(row.adm0_a3.toUpperCase()) ? "bg-[#dbeafe]/50" : ""
                      }`}
                    >
                      <td className="px-4 py-2 font-medium text-[#051c2c]">{row.name}</td>
                      <td className="px-4 py-2 code-mono text-[#64748b]">{row.adm0_a3}</td>
                      <td className="px-4 py-2 text-right tabular-nums text-[#0f766e]">
                        {fmtUsd(row.export_usd)}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums text-[#2251ff]">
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

        {/* Selected Economy Flow Drawer */}
        {selectedCode && viewMode !== "globe" && (
          <div className="border-t border-[#dde2e8] bg-[#fafbfc] px-5 py-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
              <div className="flex items-center gap-2">
                <span className="font-editorial text-sm font-semibold text-[#051c2c]">
                  {selectedInfo?.name ?? selected.join(", ")}
                </span>
                <span className="code-mono text-[10px] px-1.5 py-0.5 rounded-sm bg-[#e2e8f0] text-[#334e68]">
                  {selectedCode}
                </span>
                {selectedInfo && (
                  <span className="text-xs text-[#486581] tabular-nums">
                    {tr("Total", "合计")} {fmtUsd(selectedInfo.total_usd)} ·{" "}
                    <span className="text-[#0f766e]">{tr("Out", "出口")} {fmtUsd(selectedInfo.export_usd)}</span> ·{" "}
                    <span className="text-[#2251ff]">{tr("In", "进口")} {fmtUsd(selectedInfo.import_usd)}</span>
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => setSelectedCode(null)}
                className="inline-flex items-center gap-1 rounded-sm border border-[#cbd5e1] bg-white px-2 py-0.5 text-[11px] text-[#334e68] hover:bg-[#f1f4f8]"
              >
                <X className="h-3 w-3" />
                {tr("Clear", "清除")}
              </button>
            </div>
            {selectedFlows.length === 0 ? (
              <div className="text-xs text-[#64748b]">
                {tr(
                  `No direct bilateral flow arcs recorded for ${selectedCode} in the active snapshot.`,
                  `当前快照未记录 ${selectedCode} 的直接双边流向。`
                )}
              </div>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 max-h-96 overflow-y-auto">
                {selectedFlows.map((fl) => (
                  <div
                    key={fl.id}
                    className="rounded-sm border border-[#dde2e8] bg-white px-3 py-2 text-xs flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <div className="truncate font-medium text-[#051c2c]">
                        {fl.fromName} &rarr; {fl.toName}
                      </div>
                      <div
                        className={`text-[10px] uppercase font-semibold ${
                          fl.flowCode === "export" ? "text-[#0f766e]" : "text-[#2251ff]"
                        }`}
                      >
                        {fl.flowCode}
                      </div>
                    </div>
                    <div className="tabular-nums font-semibold text-[#051c2c] shrink-0">
                      {fmtUsdMillions(fl.valueUsd)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="px-5 py-2 border-t border-[#edf0f4] bg-[#fafbfc] text-[10px] text-[#64748b] flex flex-wrap justify-between gap-2">
          <span>
            {tr("Join key:", "连接键：")} <span className="code-mono">ADM0_A3</span> / <span className="code-mono">ISO_A3_EH</span> ({tr("ISO_A2 never used", "不使用 ISO_A2")}) •{" "}
            {viewMode === "globe"
              ? tr("3D Orthographic Globe • Zoom 1x–4x", "三维正交地球仪 • 缩放 1x–4x")
              : tr("2D Map • Zoom 1x–6x", "平面地图 • 缩放 1x–6x")}
          </span>
          <span>{tr("HK, MO, TW & SG preserved as distinct economies", "港、澳、台、新均作为独立经济体保留")}</span>
        </div>
      </div>

      {viewMode === "globe" && showFlowLines && <aside className="bg-white border border-[#dde2e8] rounded-sm min-w-0">
        <div className="p-4 border-b">
          <h3 className="font-editorial text-lg">{tr("Top 50 bilateral routes", "前 50 大双边流向")}</h3>
          <p className="text-xs text-slate-600">{tr("Origin → Destination · line & arrow size scale with value. Click a country to isolate its top 50.", "起点 → 终点 · 线宽与箭头大小随金额缩放。点击国家可查看其前 50 大流向。")}</p>
          <p className="text-xs mt-2 text-slate-500">{totalFlowCount} / {ranked.length.toLocaleString()} · {tr("by reported USD", "按申报金额排序")}</p>
        </div>
        <div className="max-h-[515px] overflow-auto divide-y">
          {displayedGlobeFlows.map((a,i)=><button type="button" key={a.id} onClick={()=>pickRoute(a.id)}
            aria-pressed={focus?.id===a.id}
            className={`w-full text-left px-3 py-3 border-l-4 hover:bg-slate-50 ${focus?.id===a.id?"bg-sky-50 border-sky-600":"border-transparent"}`}>
            <div className="flex gap-2 text-xs font-semibold items-center">
              <span className="text-slate-400">{i+1}</span>{a.fromCode} → {a.toCode}
              <span className="ml-auto tabular-nums">{fmtUsdMillions(a.valueUsd)}</span>
            </div>
            <div className="text-[11px] mt-1 text-slate-600">{a.fromName} → {a.toName}</div>
            <div className={a.flowCode==="import"?"text-[10px] text-blue-700":"text-[10px] text-teal-700"}>
              {a.flowCode==="import"?a.toCode:a.fromCode} · {a.flowCode.toUpperCase()}{" "}
              {a.details?.share != null
                ? tr(` · ${a.details.share}% of reporter ${a.flowCode}s`, ` · 占报告方${a.flowCode==="export"?"出口":"进口"} ${a.details.share}%`)
                : ""}
            </div>
          </button>)}
        </div>
      </aside>}
      <details className="xl:col-span-4 text-xs bg-white border rounded-sm">
        <summary className="cursor-pointer px-4 py-3">
          {tr(`Excluded aggregates and unmapped rows (${nonMappable.length})`, `已排除汇总及未映射记录（${nonMappable.length}）`)}
        </summary>
      <div className="rounded-sm border border-[#dde2e8] bg-white flex flex-col">
        <div className="px-4 py-3.5 border-b border-[#dde2e8]">
          <h3 className="font-editorial text-sm text-[#051c2c]">{tr("Non-Mappable Buckets", "不可映射汇总项")}</h3>
          <p className="text-[11px] text-[#64748b] mt-0.5">
            {tr("World, Areas nes & Confidential excluded from polygons", "全球汇总、未列名地区与保密数据不参与地图着色")}
          </p>
        </div>
        <div className="p-3 space-y-2 overflow-y-auto max-h-[460px] flex-1">
          {nonMappable.length === 0 ? (
            <div className="text-xs text-[#64748b] py-6 text-center">
              {tr("No non-mappable aggregate or confidential rows in this snapshot.", "当前快照无不可映射汇总或保密记录。")}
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
                    {item.value_usd !== null ? fmtUsd(item.value_usd) : tr("Suppressed / null", "已屏蔽 / 空值")}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
      </details>
    </div>
  );
}

function RouteAnalysis({route, chinese}: {route:GlobeFlowArc; chinese:boolean}) {
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const {monthly,share,products} = route.details!;
  const reporter = route.flowCode==="import" ? route.toName : route.fromName;
  const latest=monthly.at(-1), prior=monthly.at(-2);
  const delta=latest?.usd!=null && prior?.usd ? 100*(latest.usd/prior.usd-1) : null;
  const shareDiff=latest?.share!=null && prior?.share!=null ? latest.share-prior.share : null;
  const signed=(v:number)=> (v>0?"+":"")+v.toFixed(1);
  const max=Math.max(...monthly.map(m=>m.usd??0),1);
  const productLabel = (k: string) => {
    if (k === "854232") return tr("Memory ICs", "存储芯片");
    if (k === "852351") return tr("Storage", "存储设备");
    if (k === "847330") return tr("Computer parts", "计算机零件");
    return k;
  };
  return <div className="border-b border-slate-200 px-5 py-3 text-sm space-y-2">
    <p>{tr("Share of", "占报告方双边贸易的比例")} {reporter} · {route.flowCode === "export" ? tr("exports", "出口") : tr("imports", "进口")}
      <strong> {share ?? "—"}%</strong> · {monthly[0]?.period} – {latest?.period}</p>
    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
      {monthly.map(m=><div key={m.period} className="text-xs">
        <div className="text-slate-500">{m.period}</div>
        <div className="h-1 bg-slate-100 my-1"><div style={{width:(100*(m.usd??0)/max)+"%"}} className="bg-teal-600 h-1"/></div>
        <strong>{m.usd==null?"—":fmtUsdMillions(m.usd)}</strong> · {m.share??"—"}%
      </div>)}
    </div>
    {delta!=null && shareDiff!=null && <p className="text-xs font-semibold">{prior?.period} → {latest?.period} · {tr("Value", "金额变化")} {signed(delta)}% · {tr("Share", "份额变化")} {signed(shareDiff)} pp</p>}
    <div className="text-xs text-slate-600 flex flex-wrap gap-3">{Object.entries(products).map(([k,v])=>
      <span key={k}>{productLabel(k)} · {fmtUsdMillions(v)}</span>)}</div>
    <p className="text-[11px] text-slate-500">{tr(
      "Shares use the reporting country's mapped and identifiable bilateral records in this product scope. Mirror declarations are separate. Missing months are blank.",
      "占比基于报告方在当前产品范围内已映射且可识别的双边记录；镜像申报单独列示，缺失月份留空。"
    )}</p>
  </div>;
}
