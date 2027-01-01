import { useOverviewState } from "../useOverviewState";
import { MapSearch } from "./MapSearch";
import { mapAliases, territoryAnchors } from "./MapFlags";
import { economyName } from "../economyNames";
import { useI18n } from "../i18n";
import countries from "i18n-iso-countries";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { LeadingRoute, PartnerRoute } from "../types";
import { Maximize2, Minimize2, RotateCcw, Table2, Globe2, GitBranch, X, ZoomIn, ZoomOut } from "lucide-react";
import { api } from "../lib/api";
import { fmtUsd } from "../lib/format";
import { hasDeclaration } from "./MapDetails";
import { Globe3D, type GlobeFlowArc, type GlobeCountryValue as CountryMapValue } from "./Globe3D";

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
  corridorQuery: string;
  values: CountryMapValue[];
  partnerValues?: CountryMapValue[];
  leaders: LeadingRoute[];
  links: PartnerRoute[];
  controls: React.ReactNode;
  loading: boolean;
  dateLabel: string;
  nonMappable: NonMappableEntry[];
}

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
let pendingWorld: Promise<Record<string, unknown>> | undefined;

export function preloadWorld() {
  if (cachedRawGeo) return Promise.resolve(cachedRawGeo);
  return pendingWorld ??= api.geoWorld().then(raw => {
    cachedRawGeo = prepareGeoJson(raw);
    registeredMap = true;
    return cachedRawGeo;
  }).finally(() => { pendingWorld = undefined; });
}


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

  for (const [code,[,x,y,name]] of Object.entries(territoryAnchors)) {
    if (cachedCentroids.has(code)) continue;
    cachedCentroids.set(code,[x,y]);
    cachedNames.set(code,name);
    cachedNames.set(name.toUpperCase(),code);
  }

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

function searchCodes(code:string) {
  const aliases = Object.keys(mapAliases).filter(alias=>mapAliases[alias]===code);
  const iso = countries.alpha3ToAlpha2(aliases[0] ?? code);
  return [code, ...aliases, ...(iso ? [iso] : [])];
}

export function WorldMap({
  values,
  partnerValues = [],
  leaders, links, controls, loading, dateLabel, corridorQuery,
  nonMappable,
}: WorldMapProps) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const mapCard = useRef<HTMLDivElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [drawer,setDrawer] = useState(false);
  const [narrow,setNarrow] = useState(false);
  const compact = expanded && narrow;
  useEffect(()=>{
    const query = window.matchMedia("(max-width: 760px), (max-height: 600px)");
    const resize = ()=>setNarrow(query.matches);
    resize();
    query.addEventListener("change",resize);
    return ()=>query.removeEventListener("change",resize);
  },[]);
  useEffect(()=>{if (!compact) setDrawer(false)},[compact]);
  const toggleFullscreen = async () => {
    const host = mapCard.current;
    if (!host) return;
    if (document.fullscreenElement === host) {
      try {
        await document.exitFullscreen();
      } catch {
        setExpanded(false);
      }
    } else if (expanded) {
      setExpanded(false);
    } else {
      try {
        await host.requestFullscreen();
      } catch {
        // Embedded browsers may only allow a full-window view.
        setExpanded(true);
      }
    }
  };
  useEffect(() => {
    const sync = () => setExpanded(document.fullscreenElement === mapCard.current);
    document.addEventListener("fullscreenchange", sync);
    return () => document.removeEventListener("fullscreenchange", sync);
  }, []);
  useEffect(() => {
    if (!expanded) return;
    const oldOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (document.fullscreenElement === mapCard.current) {
          void document.exitFullscreen().catch(() => setExpanded(false));
        } else setExpanded(false);
      }
    };
    document.addEventListener("keydown", escape);
    return () => {
      document.body.style.overflow = oldOverflow;
      document.removeEventListener("keydown", escape);
    };
  }, [expanded]);
  const [viewMode, setViewMode] = useOverviewState<"globe" | "table">("WorldMap.viewMode", "globe");
  const [showFlowLines, setShowFlowLines] = useOverviewState<boolean>("WorldMap.showFlowLines", true);
  const [inspectLines, setInspectLines] = useOverviewState<boolean>("WorldMap.inspectLines", true);
  const routePicker = useRef<((id:string, input:HTMLInputElement)=>void) | null>(null);
  const [minimum,setMinimum] = useOverviewState<number>("WorldMap.minimum", 0);
  const [lens,setLens] = useOverviewState<string>("WorldMap.lens", "all");
  const [direction, setDirection] = useOverviewState<string>("WorldMap.direction", "both");
  const [resetToken, setResetToken] = useState(0);
  const [zoomSignal, setZoomSignal] = useState<{ seq: number; factor: number }>({ seq: 0, factor: 1 });
  const [selected, setSelected] = useOverviewState<string[]>("WorldMap.selected", []);

  const setSelectedCode = useCallback((code: string | null) => {
    setDrawer(false);
    setDirection("both");
    setSelected(old => !code ? [] : old.includes(code) ? old.filter(c => c !== code) : [...old, code]);

  }, []);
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
    preloadWorld()
      .then((prepared) => {
        if (cancelled) return;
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

  const partnerAmounts = useMemo(() => new Map(partnerValues.map(row =>
    [row.adm0_a3.toUpperCase(), row] as const)), [partnerValues]);

  const countryRoutes = useMemo(() => {
    const routes = [...leaders];
    if (selected.length) {
      for (const [origin,destination,value_usd,period_count,first_month,last_month,
        exporter_usd,mirror_usd,export_share,import_share] of links) {
        if (!selected.includes(origin) && !selected.includes(destination)) continue;
        routes.push({origin,destination,value_usd,period_count,first_month,last_month,
          exporter_usd,mirror_usd,export_share,import_share,top_outgoing:false,top_incoming:false});
      }
    }
    return routes;
  }, [leaders, links, selected]);

  const displayedGlobeFlows = useMemo(() => {
    if (!geoReady) return [];
    const arcs: GlobeFlowArc[] = [];
    const routes = countryRoutes;
    for (const route of routes) {
      if (route.value_usd < minimum) continue;
      if (lens==="dependence" && route.import_share < 25) continue;
      if (lens==="destination" && route.export_share < 25) continue;
      if (lens==="direct" && route.mirror_usd>0) continue;
      if (lens==="mirror" && !(route.mirror_usd>0)) continue;
      if (lens==="mutual" && !(route.top_outgoing && route.top_incoming)) continue;
      const from = resolveCoord(route.origin);
      const to = resolveCoord(route.destination);
      if (!from || !to || from.code === to.code || !(route.value_usd > 0)) continue;
      const outbound = selected.length ? selected.includes(from.code) : route.top_outgoing;
      const inbound = selected.length ? selected.includes(to.code) : route.top_incoming;
      if (!(outbound || inbound)) continue;
      if (direction === "export" && !outbound || direction === "import" && !inbound) continue;
      arcs.push({
        id: from.code + "-" + to.code,
        fromCode: from.code, fromName: economyName(from.code,from.name,chinese), fromCoord: from.coord,
        toCode: to.code, toName: economyName(to.code,to.name,chinese), toCoord: to.coord,
        valueUsd: route.value_usd, details: route,
        flowCode: direction === "both" && inbound && outbound ? "internal"
          : outbound && direction !== "import" ? "export" : "import",
      });
    }
    // Keep the largest direction as the shared stroke's weight. Each
    // direction retains its own amount, shares, coverage and arrow colour.
    const corridors = new Map<string,GlobeFlowArc>();
    for (const arc of arcs.sort((a,b)=>b.valueUsd-a.valueUsd)) {
      const opposite = corridors.get(arc.toCode+"-"+arc.fromCode);
      if (opposite) opposite.reverse = arc;
      else corridors.set(arc.id,arc);
    }
    // Include the other direction in a pinned report even if it isn't a leader.
    for (const r of leaders) {
      const arc = corridors.get(r.destination+"-"+r.origin);
      if (arc && !arc.reverse) arc.counterpart = r;
    }
    for (const [origin,destination,value_usd,period_count,first_month,last_month,
      exporter_usd,mirror_usd,export_share,import_share] of links) {
      const arc = corridors.get(destination+"-"+origin);
      if (arc && !arc.reverse) arc.counterpart = {origin,destination,value_usd,period_count,
        first_month,last_month,exporter_usd,mirror_usd,export_share,import_share,
        top_outgoing:false,top_incoming:false};
    }
    return [...corridors.values()].filter(arc=>lens!=="reciprocal" || arc.reverse || arc.counterpart);
  }, [leaders, links, selected, geoReady, direction, chinese, minimum, lens]);
  const routeCount = displayedGlobeFlows.reduce((sum,arc)=>sum+(arc.reverse ? 2 : 1),0);
  const economies = useMemo(() => {
    if (!geoReady) return [];
    return [...cachedCentroids.keys()].filter(code=>code.length===3 && !selected.includes(code))
      .map(code=>{
        const name = cachedNames.get(code) ?? code;
        const codes = searchCodes(code);
        return {code, codes, label:economyName(code,name,chinese)+" · "+code,
          terms:[...codes, name, economyName(code,"",true)].join(" ").toUpperCase()};
      }).sort((a,b)=>a.label.localeCompare(b.label));
  },[geoReady,selected,chinese]);
  const routeOptions = useMemo(()=>displayedGlobeFlows.map(arc=>{
    const {fromCode:a,toCode:b,fromName,toName} = arc;
    const codes = [...searchCodes(a), ...searchCodes(b)];
    return {code:arc.id, codes, label:fromName+" ("+a+") "+(arc.reverse?"↔":"→")+" "+toName+" ("+b+")",
      terms:[...codes,fromName,toName,...[a,b].flatMap(code=>[
        cachedNames.get(code),economyName(code,"",true)])].join(" ").toUpperCase()};
  }),[displayedGlobeFlows]);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-4 gap-5">
      {/* Main Globe / Table Card */}
      <div ref={mapCard} data-map-expanded={expanded} className={`min-w-0 ${expanded?"fixed inset-0 z-[100] flex flex-col h-[100dvh] w-screen overflow-y-auto":""} xl:col-span-4 rounded-sm border border-[#dde2e8] bg-white overflow-hidden`}>
        {compact && <div className="flex shrink-0 items-center gap-2 bg-white p-2 text-xs">
          <button type="button" aria-expanded={drawer} className="rounded border px-2 py-1.5" onClick={()=>setDrawer(!drawer)}>
            {drawer?tr("Close filters","收起筛选"):tr("Filters","筛选")}
          </button>
          <button type="button" aria-pressed={showFlowLines} className="rounded border px-2 py-1.5 aria-pressed:bg-teal-50" onClick={()=>setShowFlowLines(v=>!v)}>{tr("Flows","流向")}</button>
          <button type="button" aria-label={tr("Zoom in","放大")} className="p-1.5" onClick={()=>setZoomSignal(s=>({seq:s.seq+1,factor:1.25}))}><ZoomIn size={16}/></button>
          <button type="button" aria-label={tr("Zoom out","缩小")} className="p-1.5" onClick={()=>setZoomSignal(s=>({seq:s.seq+1,factor:.8}))}><ZoomOut size={16}/></button>
          <button type="button" aria-label={tr("Exit fullscreen","退出全屏")} className="ml-auto p-1.5" onClick={toggleFullscreen}><Minimize2 size={16}/></button>
        </div>}
        <div className={compact ? (drawer ? "absolute inset-x-0 top-12 z-30 max-h-[75dvh] overflow-y-auto bg-white shadow-lg" : "hidden") : "contents"}>
        <div className="px-5 py-3.5 border-b border-[#dde2e8] flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-editorial text-base text-[#051c2c]">
              {tr("Bilateral trade flows", "贸易额与全球流向")}
            </h2>
            <p className="text-[11px] text-[#64748b] mt-0.5">
              {tr("Largest routes per economy. Select an economy to see all partners.",
                  "显示各经济体最大进出口路线。选择经济体可查看所有伙伴。")}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {!compact && viewMode !== "table" && (
              <button type="button" aria-pressed={expanded} onClick={toggleFullscreen}
                className="inline-flex items-center gap-1.5 rounded-sm border border-[#cbd5e1] bg-white px-2 py-1 text-xs text-[#15344e] hover:bg-slate-100">
                {expanded ? <Minimize2 size={14}/> : <Maximize2 size={14}/>}
                {expanded ? tr("Exit fullscreen","退出全屏") : tr("Fullscreen","全屏")}
              </button>
            )}
            {partnerValues.length > 0 && (
              <div className="inline-flex rounded-sm border border-[#dde2e8] overflow-hidden">
                <button
                  type="button"
                  aria-pressed={perspective === "reporter"}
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
                  aria-pressed={perspective === "partner"}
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
            {!compact && viewMode !== "table" && leaders.length > 0 && (
              <button
                type="button"
                aria-pressed={showFlowLines}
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
                      setZoomSignal((s) => ({ seq: s.seq + 1, factor: 1.25 }));
                  }}
                  hidden={compact} aria-label={tr("Zoom in", "放大")}
                  title={tr("Zoom in (+)", "放大 (+)")}
                  className="inline-flex items-center justify-center px-1.5 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa] border-r border-[#dde2e8]"
                >
                  <ZoomIn className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                      setZoomSignal((s) => ({ seq: s.seq + 1, factor: 0.8 }));
                  }}
                  hidden={compact} aria-label={tr("Zoom out", "缩小")}
                  title={tr("Zoom out (-)", "缩小 (-)")}
                  className="inline-flex items-center justify-center px-1.5 py-1 text-xs text-[#334e68] hover:bg-[#f7f8fa] border-r border-[#dde2e8]"
                >
                  <ZoomOut className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedCode(null);
                    setDirection("both");
                    setMinimum(0);
                    setLens("all");
                    setShowFlowLines(true);
                    setResetToken((n) => n + 1);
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
                hidden={expanded} onClick={() => setViewMode("table")}
                className={`${expanded?"hidden":"inline-flex"} items-center gap-1 px-2.5 py-1 text-xs font-medium ${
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


        {controls}
        {viewMode === "globe" && (

          <div className="px-4 py-2 flex flex-wrap items-center gap-2 bg-slate-50 border-b border-slate-200 text-xs">
            {([["both","Both","全部"],["export","Outgoing","流出"],["import","Incoming","流入"]] as const).map(([key,en,zh]) =>
              <button key={key} type="button" aria-pressed={direction===key} onClick={()=>setDirection(key)}
                className={`px-2 py-1 rounded-sm ${direction===key?"bg-[#102a43] text-white":"text-slate-600"}`}>
                {key!=="both" && <span aria-hidden className={key==="export"?"text-teal-500":"text-yellow-500"}>● </span>}
                {tr(en,zh)}
              </button>)}
            <select aria-label={tr("Route filter","路线筛选")} value={lens}
              className="max-w-full rounded border border-slate-300 bg-white p-1" onChange={e=>setLens(e.target.value)}>
              <option value="all">{tr("All visible routes","所有可见路线")}</option>
              <option value="reciprocal">{tr("Trade in both directions","双向贸易")}</option>
              <option value="mutual">{tr("Top partner at both ends","双方首要伙伴")}</option>
              <option value="dependence">{tr("≥25% of destination imports","占目的地进口 ≥25%")}</option>
              <option value="destination">{tr("≥25% of origin exports","占来源地出口 ≥25%")}</option>
              <option value="direct">{tr("Exporter reports only","仅出口方申报")}</option>
              <option value="mirror">{tr("Uses import gap fills","含进口补充")}</option>
            </select>
            <select aria-label={tr("Minimum directional value","单向金额下限")} value={minimum}
              className="rounded border border-slate-300 bg-white p-1" onChange={e=>setMinimum(Number(e.target.value))}>
              <option value={0}>{tr("Any value","全部金额")}</option>
              {[1,10,100,500,1000,10000].map(m=><option key={m} value={m*1e6}>≥ ${m>=1000 ? m/1000+"B":m+"M"}</option>)}
            </select>
            <button type="button" disabled={!showFlowLines} aria-pressed={inspectLines} onClick={()=>setInspectLines(!inspectLines)}
              className="border rounded-sm border-slate-300 px-2 py-1 aria-pressed:bg-teal-50 aria-pressed:text-teal-800">
              {tr("Line details","路线详情")} {inspectLines?"✓":""}
            </button>
            <MapSearch label={tr("Find economy","查找经济体")} items={economies}
              empty={tr("No matches","无匹配")} onPick={setSelectedCode}/>
            {showFlowLines && inspectLines && <MapSearch label={tr("Find route","查找路线")}
              items={routeOptions} empty={tr("No matching routes","没有匹配的路线")} disabled={loading}
              onPick={(id,input)=>routePicker.current?.(id,input)}/>}
            {selected.map(code => <button key={code} type="button" onClick={()=>setSelectedCode(code)}
              aria-label={tr("Remove ","移除 ")+code} className="flex items-center gap-1 px-2 py-1 rounded border border-slate-300">{chinese && economyName(code,"",true)+" "}{code}<X size={12}/></button>)}
            {direction==="both" && (!selected.length || selected.length>1) && <span className="text-slate-600"><span className="text-violet-500">● </span>{selected.length ? tr("Between selected","内部") : tr("Leads at both ends","两端均排名第一")}</span>}
            <span className="ml-auto text-slate-600" aria-live="polite">
              {!showFlowLines ? tr("Flows hidden","流向已隐藏") : loading ? tr("Updating…","更新中…") : tr(`${routeCount} route${routeCount===1?"":"s"} · ${displayedGlobeFlows.length} pair${displayedGlobeFlows.length===1?"":"s"} · Mirrors counted once`,`${routeCount} 条路线 · ${displayedGlobeFlows.length} 对经济体 · 镜像记录仅计一次`)}
            </span>
          </div>
        )}

        </div>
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
            <Globe3D routePicker={routePicker} corridorQuery={corridorQuery}
              expanded={expanded}
              loading={loading} inspectLines={inspectLines && !loading}
              periodLabel={loading ? tr("Updating…","更新中…") : dateLabel}
              geoJson={geoJson}
              activeValues={activeValues}
              flows={displayedGlobeFlows} countryRoutes={countryRoutes}
              selected={selected}
              onSelectCountry={setSelectedCode}
              showFlowLines={showFlowLines}
              perspective={perspective}
              resetToken={resetToken}
              zoomSignal={zoomSignal}
              partnerAmounts={partnerAmounts}
            />
          )
        ) : (
          <div className="bg-white text-[#132a42] overflow-x-auto max-h-[460px]">
            <table className="w-full text-xs border-collapse">
              <thead className="bg-[#f1f4f8] sticky top-0 border-b border-[#dde2e8]">
                <tr>
                  <th className="text-left px-4 py-2 font-semibold text-[#334e68]">{tr("Economy", "经济体")}</th>
                  <th className="text-left px-4 py-2 font-semibold text-[#334e68]">ADM0_A3</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">{perspective==="partner" ? tr("Exports to (USD)","出口至（美元）") : tr("Exports (USD)", "出口（美元）")}</th>
                  <th className="text-right px-4 py-2 font-semibold text-[#334e68]">{perspective==="partner" ? tr("Imports from (USD)","进口自（美元）") : tr("Imports (USD)", "进口（美元）")}</th>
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
                        const code = row.adm0_a3.toUpperCase();
                        setSelected(old => [...old.filter(c=>c!==code),code]);
                        setViewMode("globe");
                      }}
                      className={`cursor-pointer hover:bg-[#eef2f6] ${
                        selected.includes(row.adm0_a3.toUpperCase()) ? "bg-[#dbeafe]/50" : ""
                      }`}
                    >
                      <td className="px-4 py-2 font-medium text-[#051c2c]">
                        <button type="button" className="text-left underline min-h-9">{economyName(row.adm0_a3,row.name,chinese)}</button>
                      </td>
                      <td className="px-4 py-2 code-mono text-[#64748b]">{row.adm0_a3}</td>
                      <td className="px-4 py-2 text-right tabular-nums text-[#0f766e]">
                        {hasDeclaration(row,"export") ? fmtUsd(row.export_usd) : "—"}
                      </td>
                      <td className="px-4 py-2 text-right tabular-nums text-[#2251ff]">
                        {hasDeclaration(row,"import") ? fmtUsd(row.import_usd) : "—"}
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
      </div>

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
