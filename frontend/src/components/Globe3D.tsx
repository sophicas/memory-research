import { economyName } from "../economyNames";
import type { LeadingRoute } from "../types";
import { TradeLegend, tradeTiers } from "./TradeLegend";
import { directionMark, MapDetails } from "./MapDetails";
import { flagUrl, territoryAnchors, smallEconomies, selectionColor } from "./MapFlags";
import { useImperativeHandle, useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "../i18n";


export interface GlobeCountryValue {
  adm0_a3: string;
  name: string;
  entity_id: string;
  export_usd: number;
  import_usd: number;
  total_usd: number;
  obs_count: number;
}

export interface GlobeFlowArc {
  details: LeadingRoute;
  reverse?: GlobeFlowArc;
  counterpart?: LeadingRoute;
  id: string;
  fromCode: string;
  fromName: string;
  fromCoord: [number, number];
  toCode: string;
  toName: string;
  toCoord: [number, number];
  flowCode: "export" | "import" | "internal";
  valueUsd: number;
}

interface GlobeFeature {
  flag?: string;
  code: string;
  name: string;
  rings: Array<Array<[number, number]>>; // [lon, lat] degrees
  centroid: [number, number];
  bbox: [number, number, number, number]; // [minLon, maxLon, minLat, maxLat]
}

interface Globe3DProps {
  routePicker: React.Ref<(id:string, input:HTMLInputElement)=>void>;
  corridorQuery: string;
  expanded?: boolean;
  loading: boolean;
  inspectLines: boolean;
  periodLabel: string;
  geoJson: Record<string, unknown> | null;
  activeValues: GlobeCountryValue[];
  flows: GlobeFlowArc[];
  selected: string[];
  onSelectCountry: (code: string | null) => void;
  showFlowLines: boolean;
  perspective: "reporter" | "partner";
  resetToken: number;
  zoomSignal?: { seq: number; factor: number };
  partnerAmounts: ReadonlyMap<string,GlobeCountryValue>;
}

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;
const MIN_ZOOM = 1.0;
const MAX_ZOOM = 10;
const HORIZON_CULL = -0.02;
const DEFAULT_ROT: [number, number] = [-62, 18]; // [lonDeg, latDeg] balanced global view across Eurasia & Pacific
const ARC_STEPS = 24;

type Vec3 = [number, number, number];

// Module-level scratch outputs for zero-allocation rotation inside hot loops
let _px = 0;
let _py = 0;
let _pz = 0;

function lonLatToVec3(lonDeg: number, latDeg: number): Vec3 {
  const lon = lonDeg * DEG2RAD;
  const lat = latDeg * DEG2RAD;
  const cosLat = Math.cos(lat);
  return [cosLat * Math.sin(lon), Math.sin(lat), cosLat * Math.cos(lon)];
}

function slerpVec3(a: Vec3, b: Vec3, t: number): Vec3 {
  const dot = Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]));
  const omega = Math.acos(dot);
  if (omega < 1e-4) {
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t];
  }
  const sinO = Math.sin(omega);
  const wA = Math.sin((1 - t) * omega) / sinO;
  const wB = Math.sin(t * omega) / sinO;
  return [a[0] * wA + b[0] * wB, a[1] * wA + b[1] * wB, a[2] * wA + b[2] * wB];
}

// Precomputed flat Float32Array graticule lines (zero per-frame trig)
const GRATICULE_LINES: Float32Array[] = (() => {
  const lines: Float32Array[] = [];
  for (let lon = -180; lon < 180; lon += 30) {
    const arr: number[] = [];
    for (let lat = -84; lat <= 84; lat += 6) {
      const v = lonLatToVec3(lon, lat);
      arr.push(v[0], v[1], v[2]);
    }
    lines.push(new Float32Array(arr));
  }
  for (let lat = -60; lat <= 60; lat += 30) {
    const arr: number[] = [];
    for (let lon = -180; lon <= 180; lon += 6) {
      const v = lonLatToVec3(lon, lat);
      arr.push(v[0], v[1], v[2]);
    }
    lines.push(new Float32Array(arr));
  }
  return lines;
})();

function parseGeoFeatures(chinese:boolean, raw: Record<string, unknown> | null): GlobeFeature[] {
  if (!raw || !Array.isArray(raw.features)) return [];
  const out: GlobeFeature[] = [];
  for (const f of raw.features as Array<Record<string, unknown>>) {
    const props = (f.properties ?? {}) as Record<string, unknown>;
    const geom = f.geometry as Record<string, unknown> | undefined;
    if (!geom || !Array.isArray(geom.coordinates)) continue;
    const adm0 = String(props.ADM0_A3 ?? "").trim().toUpperCase();
    const isoEh = String(props.ISO_A3_EH ?? "").trim().toUpperCase();
    const code =
      adm0 && adm0 !== "-99"
        ? adm0
        : isoEh && isoEh !== "-99"
        ? isoEh
        : String(props.NAME ?? "UNKNOWN").toUpperCase();
    const name = economyName(code,String(props.NAME_EN ?? props.NAME ?? code),chinese);

    let minLon = Infinity;
    let maxLon = -Infinity;
    let minLat = Infinity;
    let maxLat = -Infinity;

    const rings: Array<Array<[number, number]>> = [];
    const gtype = String(geom.type ?? "");
    const pushRing = (rawRing: unknown) => {
      if (!Array.isArray(rawRing) || rawRing.length < 3) return;
      const step = rawRing.length > 360 ? Math.ceil(rawRing.length / 260) : 1;
      const pts: Array<[number, number]> = [];
      for (let i = 0; i < rawRing.length; i += step) {
        const pt = rawRing[i];
        if (Array.isArray(pt) && pt.length >= 2) {
          const lon = Number(pt[0]);
          const lat = Number(pt[1]);
          if (lon < minLon) minLon = lon;
          if (lon > maxLon) maxLon = lon;
          if (lat < minLat) minLat = lat;
          if (lat > maxLat) maxLat = lat;
          pts.push([lon, lat]);
        }
      }
      if (pts.length >= 3) rings.push(pts);
    };

    if (gtype === "Polygon") {
      pushRing(geom.coordinates[0]);
    } else if (gtype === "MultiPolygon") {
      for (const poly of geom.coordinates) {
        if (Array.isArray(poly) && poly.length > 0) pushRing(poly[0]);
      }
    }

    if (rings.length === 0) continue;
    const lx = Number(props.LABEL_X);
    const ly = Number(props.LABEL_Y);
    let centroid: [number, number] = [0, 0];
    if (Number.isFinite(lx) && Number.isFinite(ly) && Math.abs(lx) <= 180 && Math.abs(ly) <= 90) {
      centroid = [lx, ly];
    } else {
      const r0 = rings[0];
      centroid = r0.reduce<[number, number]>(
        (acc, p) => [acc[0] + p[0] / r0.length, acc[1] + p[1] / r0.length],
        [0, 0]
      );
    }
    const iso2 = [props.ISO_A2, props.ISO_A2_EH].map(String).find(s=>/^[a-z]{2}$/i.test(s));
    out.push({ code, name, flag:iso2 ? flagUrl(iso2) : undefined, rings, centroid, bbox: [minLon, maxLon, minLat, maxLat] });
  }
  for (const [code,[iso2,x,y,en,zh]] of Object.entries(territoryAnchors)) {
    if (!out.some(f=>f.code===code)) out.push({code, name:chinese ? zh : en,
      flag:flagUrl(iso2), rings:[], centroid:[x,y], bbox:[x,x,y,y]});
  }
  return out;
}

function pointInRing(x: number, y: number, ring: Array<[number, number]>): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0];
    const yi = ring[i][1];
    const xj = ring[j][0];
    const yj = ring[j][1];
    const intersect = yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-9) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

interface ArcCacheEntry {
  fl: GlobeFlowArc;
  pts: Float32Array; // (ARC_STEPS + 1) * 3 lifted unit-sphere coords
  screen: Float32Array;
  steps: number;
  ratio: number;
}

// Test the exact projected segments used for the visible strokes. A hidden
// vertex breaks the path so the pointer cannot hit a chord across the globe.
function closestRoute(entries: ArcCacheEntry[], x:number, y:number) {
  let best = 16;
  let result: GlobeFlowArc | null = null;
  for (const {screen,fl} of entries) {
    for (let i=2; i<screen.length; i+=2) {
      const ax=screen[i-2], ay=screen[i-1], bx=screen[i], by=screen[i+1];
      if (!Number.isFinite(ax+bx) || x<Math.min(ax,bx)-4 || x>Math.max(ax,bx)+4 ||
          y<Math.min(ay,by)-4 || y>Math.max(ay,by)+4) continue;
      const dx=bx-ax, dy=by-ay;
      const t=Math.max(0,Math.min(1, ((x-ax)*dx+(y-ay)*dy)/(dx*dx+dy*dy || 1)));
      const d=(x-ax-t*dx)**2+(y-ay-t*dy)**2;
      if (d<best) { best=d; result=fl; }
    }
  }
  return result;
}

// A drag never needs all vertices of the 1:50m coastlines. Simplify in
// sphere coordinates once, so a turn across the date line stays continuous.
function motionRing(ring: Float32Array) {
  if (ring.length < 24) return ring;
  const points = [ring[0],ring[1],ring[2]];
  for (let i=3; i<ring.length-3; i+=3) {
    const last=points.length-3;
    const dx=ring[i]-points[last], dy=ring[i+1]-points[last+1], dz=ring[i+2]-points[last+2];
    if (dx*dx+dy*dy+dz*dz > .000025) points.push(ring[i],ring[i+1],ring[i+2]);
  }
  if(points.length<9) return ring;
  points.push(ring[ring.length-3],ring[ring.length-2],ring[ring.length-1]);
  return new Float32Array(points);
}

export function Globe3D({
  expanded = false, routePicker, loading, inspectLines, periodLabel, corridorQuery,
  geoJson,
  activeValues,
  flows,
  selected,
  onSelectCountry,
  showFlowLines,
  perspective,
  resetToken,
  zoomSignal,
  partnerAmounts,
}: Globe3DProps) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const selectedCode = selected.length === 1 ? selected[0] : null;

  const flagNodes = useRef(new Map<string, HTMLImageElement>());
  const markerHits = useRef<{code:string;x:number;y:number}[]>([]);
  const pinAt = (x:number,y:number) => {
    let nearest, distance=12*12;
    for (const pin of markerHits.current) {
      const d=(pin.x-x)**2+(pin.y-y)**2;
      if (d<distance) { nearest=pin; distance=d; }
    }
    return nearest;
  };
  const [choices,setChoices] = useState<string[]>([]);
  const selectedKey = selected.join(",");
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const baseLayerRef = useRef<HTMLCanvasElement | null>(null);
  const dirtyBaseRef = useRef(true);
  const requestRenderRef = useRef<() => void>(() => {});
  const gradCacheRef = useRef<{
    cx: number;
    cy: number;
    radius: number;
    halo: CanvasGradient;
    ocean: CanvasGradient;
  } | null>(null);
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const rotRef = useRef<[number, number]>([...DEFAULT_ROT]);
  const zoomRef = useRef(1.0);
  const targetRotRef = useRef<[number, number] | null>(null);
  const targetZoomRef = useRef<number | null>(null);
  const velRef = useRef<[number, number]>([0, 0]);
  const dragRef = useRef<{ active: boolean; moved: boolean; x: number; y: number }>({
    active: false,
    moved: false,
    x: 0,
    y: 0,
  });
  const locked = useRef<GlobeFlowArc | null>(null);
  const routeRef = useRef<GlobeFlowArc | null>(null);
  const [routeHover, setRouteHover] = useState<{route: GlobeFlowArc; right:boolean; country?:string} | null>(null);
  const [routeSelected, setRouteSelected] = useState<{route: GlobeFlowArc; right:boolean; country?:string} | null>(null);
  const clearRoute = () => {
    routeRef.current=null;
    setRouteHover(null);
    dirtyBaseRef.current=true;
    requestRenderRef.current();
  };
  const returnTo = useRef<HTMLInputElement | null>(null);
  const dismiss = () => {
    returnTo.current = null;
    locked.current = null;
    setRouteSelected(null);
    clearRoute();
  };
  useEffect(() => {
    clearRoute();
    setChoices([]);
    if (loading) return;
    const previous = locked.current;
    if (!previous) return;
    const next = flows.find(f => f.id === previous.id ||
      (f.fromCode === previous.toCode && f.toCode === previous.fromCode));
    if (!next || !showFlowLines || !inspectLines) dismiss();
    else {
      locked.current = next;
      setRouteSelected(old => old && {...old, route:next});
    }
  }, [flows, showFlowLines, inspectLines, loading]);
  useEffect(() => { dismiss(); }, [resetToken, selectedKey]);
  useImperativeHandle(routePicker,()=> (id,input)=>{
    const route = flows.find(arc=>arc.id===id);
    if (!route || loading || !inspectLines || !showFlowLines) return;
    setChoices([]);
    clearRoute();
    locked.current = route;
    returnTo.current = input;
    setRouteSelected({route,right:true});
    // Center on the great-circle midpoint, including routes crossing the date line.
    const a = lonLatToVec3(...route.fromCoord), b = lonLatToVec3(...route.toCoord);
    const x=a[0]+b[0], y=a[1]+b[1], z=a[2]+b[2];
    targetRotRef.current = [-Math.atan2(x,z)/DEG2RAD,
      Math.max(-75,Math.min(75,Math.atan2(y,Math.hypot(x,z))/DEG2RAD))];
    targetZoomRef.current = 1;
    velRef.current = [0,0];
    requestRenderRef.current();
  });
  useEffect(()=>{
    if (routeSelected && returnTo.current) {
      wrapperRef.current?.querySelector<HTMLButtonElement>("[data-close-route]")?.focus();
    }
  },[routeSelected?.route.id]);
  function closeDetails() {
    const target = returnTo.current ?? canvasRef.current;
    dismiss();
    hoverRef.current = null;
    setTooltip(null);
    target?.focus({preventScroll:true});
  }
  useEffect(() => {
    if (!choices.length && !routeSelected) return;
    const escape = (event:KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (choices.length) {
        setChoices([]);
        canvasRef.current?.focus({preventScroll:true});
      } else closeDetails();
    };
    document.addEventListener("keydown",escape);
    return () => document.removeEventListener("keydown",escape);
  }, [choices,routeSelected]);
  const hoverRef = useRef<{ code: string; name: string; x: number; y: number } | null>(null);
  const [tooltip, setTooltip] = useState<{
    code: string;
    name: string;
    x: number;
    y: number;
  } | null>(null);

  const features = useMemo(() => parseGeoFeatures(chinese, geoJson), [geoJson,chinese]);

  const featureByCode = useMemo(() => {
    const m = new Map<string, GlobeFeature>();
    for (const f of features) m.set(f.code, f);
    return m;
  }, [features]);

  // Precompute flat Float32Array rings once per geoJson load
  const featureCache = useMemo(
    () =>
      features.map((f) => ({
        projectedArea: 0,
        code: f.code,
        name: f.name,
        centroidVec: lonLatToVec3(f.centroid[0], f.centroid[1]),
        vecRings: f.rings.map((ring) => {
          const buf = new Float32Array(ring.length * 3);
          for (let i = 0; i < ring.length; i++) {
            const v = lonLatToVec3(ring[i][0], ring[i][1]);
            buf[i * 3] = v[0];
            buf[i * 3 + 1] = v[1];
            buf[i * 3 + 2] = v[2];
          }
          return {full:buf, moving:motionRing(buf)};
        }),
      })),
    [features]
  );

  const valueByCode = useMemo(() => {
    const m = new Map<string, GlobeCountryValue>();
    for (const v of activeValues) m.set(v.adm0_a3.toUpperCase(), v);
    return m;
  }, [activeValues]);

  const maxVal = useMemo(
    () => activeValues.reduce((m, v) => Math.max(m, v.total_usd), 0) || 1,
    [activeValues]
  );

  const valueTiers = useMemo(() => tradeTiers(maxVal), [maxVal]);

  // Precompute country fill color strings outside the draw loop
  const fillByCode = useMemo(() => {
    const m = new Map<string, string>();
    for (const v of activeValues) {
      if (v.total_usd > 0) {
        let color = valueTiers[0].color;
        for (let ti = 0; ti < valueTiers.length; ti++) {
          if (v.total_usd >= valueTiers[ti].min) color = valueTiers[ti].color;
        }
        m.set(v.adm0_a3.toUpperCase(), color);
      }
    }
    return m;
  }, [activeValues, valueTiers]);

  const maxFlow = useMemo(
    () => flows.reduce((m, f) => Math.max(m, f.valueUsd), 0) || 1,
    [flows]
  );

  // Flat Float32Array arc cache (zero per-frame tuple allocations)
  const arcCache = useMemo<ArcCacheEntry[]>(() => {
    return flows.map((fl) => {
      const a = lonLatToVec3(fl.fromCoord[0], fl.fromCoord[1]);
      const b = lonLatToVec3(fl.toCoord[0], fl.toCoord[1]);
      const dot = Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]));
      const dist = Math.acos(dot);
      const peakAlt = 1.0 + Math.min(0.095, dist * 0.065);
      const pts = new Float32Array((ARC_STEPS + 1) * 3);
      for (let i = 0; i <= ARC_STEPS; i++) {
        const t = i / ARC_STEPS;
        const sv = slerpVec3(a, b, t);
        const len = Math.hypot(sv[0], sv[1], sv[2]) || 1;
        const lift = 1.0 + Math.sin(Math.PI * t) * (peakAlt - 1.0);
        pts[i * 3] = (sv[0] / len) * lift;
        pts[i * 3 + 1] = (sv[1] / len) * lift;
        pts[i * 3 + 2] = (sv[2] / len) * lift;
      }
      return {
        fl,
        pts,
        screen: new Float32Array((ARC_STEPS + 1)*2).fill(NaN),
        steps: ARC_STEPS,
        ratio: fl.valueUsd / maxFlow,
      };
    });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flows, maxFlow, selectedKey]);

  // Mark base layer dirty when any visual dependency changes
  useEffect(() => {
    dirtyBaseRef.current = true;
    requestRenderRef.current();
  }, [featureCache, arcCache, fillByCode, valueByCode, partnerAmounts, selectedKey, showFlowLines, chinese]);

  // Smoothly reset camera on Reset View trigger
  useEffect(() => {
    if (resetToken === 0) return;
    targetRotRef.current = [...DEFAULT_ROT];
    targetZoomRef.current = 1.0;
    velRef.current = [0, 0];
    requestRenderRef.current();
  }, [resetToken]);

  // Smoothly apply explicit Zoom In / Zoom Out button signals
  useEffect(() => {
    if (!zoomSignal || zoomSignal.seq === 0) return;
    const baseZoom = targetZoomRef.current ?? zoomRef.current;
    targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, baseZoom * zoomSignal.factor));
    requestRenderRef.current();
  }, [zoomSignal]);

  // Smoothly focus camera on selected country when user clicks it
  useEffect(() => {
    if (!selectedCode) return;
    const hit = featureByCode.get(selectedCode.toUpperCase());
    if (hit) {
      targetRotRef.current = [-hit.centroid[0], Math.max(-60, Math.min(60, hit.centroid[1]))];
      velRef.current = [0, 0];
      requestRenderRef.current();
    }
  }, [selectedCode, featureByCode]);

  // Hit-test country polygons on the visible front hemisphere with bbox pre-filter
  const hitTestCountry = (mx: number, my: number, width: number, height: number): GlobeFeature | null => {
    const pin=pinAt(mx,my);
    if(pin) return featureByCode.get(pin.code)??null;
    const cx = width / 2;
    const cy = height / 2;
    const radius = Math.min(width, height) * 0.43 * zoomRef.current;
    const dx = mx - cx;
    const dy = my - cy;
    if (dx * dx + dy * dy > radius * radius) return null;

    // Screen -> rotated unit sphere -> unrotated lon/lat
    const nx = dx / radius;
    const ny = -dy / radius;
    const nz = Math.sqrt(Math.max(0, 1 - nx * nx - ny * ny));

    const latR = -rotRef.current[1] * DEG2RAD;
    const cosX = Math.cos(latR);
    const sinX = Math.sin(latR);
    const y1 = ny * cosX - nz * sinX;
    const z1 = ny * sinX + nz * cosX;

    const lonR = -rotRef.current[0] * DEG2RAD;
    const cosY = Math.cos(lonR);
    const sinY = Math.sin(lonR);
    const x0 = nx * cosY + z1 * sinY;
    const z0 = -nx * sinY + z1 * cosY;

    const clickLat = Math.asin(Math.max(-1, Math.min(1, y1))) * RAD2DEG;
    const clickLon = Math.atan2(x0, z0) * RAD2DEG;

    for (let fi = 0; fi < features.length; fi++) {
      const feat = features[fi];
      const [minLon, maxLon, minLat, maxLat] = feat.bbox;
      if (clickLon < minLon || clickLon > maxLon || clickLat < minLat || clickLat > maxLat) {
        continue;
      }
      for (let ri = 0; ri < feat.rings.length; ri++) {
        if (pointInRing(clickLon, clickLat, feat.rings[ri])) {
          return feat;
        }
      }
    }
    return null;
  };

  // Main 2-layer animation loop (offscreen static base + calm idle pulse overlay)
  useEffect(() => {
    const canvas = canvasRef.current;
    const wrapper = wrapperRef.current;
    if (!canvas || !wrapper) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    if (!baseLayerRef.current) return;
    const baseCanvas = baseLayerRef.current;
    const baseCtx = baseCanvas.getContext("2d");
    if (!baseCtx) return;

    let rafId = 0;
    let lastW = 0;
    let lastH = 0;
    let lastDpr = 0;
    dirtyBaseRef.current = true;

    let wasMoving = false;
    const renderBaseLayer = (width: number, height: number, dpr: number) => {
      if (baseCanvas.width !== Math.round(width * dpr) || baseCanvas.height !== Math.round(height * dpr)) {
        baseCanvas.width = Math.round(width * dpr);
        baseCanvas.height = Math.round(height * dpr);
      }

      baseCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      baseCtx.clearRect(0, 0, width, height);

      const cx = width / 2;
      const cy = height / 2;
      const radius = Math.min(width, height) * 0.43 * zoomRef.current;

      // Subtle atmospheric backdrop
      baseCtx.fillStyle = "#020914";
      baseCtx.fillRect(0, 0, width, height);

      // Cached halo & ocean radial gradients
      let gc = gradCacheRef.current;
      if (!gc || gc.cx !== cx || gc.cy !== cy || gc.radius !== radius) {
        const halo = baseCtx.createRadialGradient(cx, cy, radius * 0.92, cx, cy, radius * 1.18);
        halo.addColorStop(0, "rgba(34, 81, 255, 0.14)");
        halo.addColorStop(0.55, "rgba(51, 78, 104, 0.06)");
        halo.addColorStop(1, "rgba(2, 9, 20, 0)");

        const ocean = baseCtx.createRadialGradient(
          cx - radius * 0.32,
          cy - radius * 0.3,
          radius * 0.1,
          cx,
          cy,
          radius
        );
        ocean.addColorStop(0, "#175372");
        ocean.addColorStop(0.65, "#0b2a48");
        ocean.addColorStop(1, "#061329");

        gc = { cx, cy, radius, halo, ocean };
        gradCacheRef.current = gc;
      }

      baseCtx.beginPath();
      baseCtx.arc(cx, cy, radius * 1.18, 0, Math.PI * 2);
      baseCtx.fillStyle = gc.halo;
      baseCtx.fill();

      // Deep editorial ocean sphere
      baseCtx.beginPath();
      baseCtx.arc(cx, cy, radius, 0, Math.PI * 2);
      baseCtx.fillStyle = gc.ocean;
      baseCtx.fill();

      // Precompute rotation trig ONCE per base-layer rebuild
      const rLon = rotRef.current[0] * DEG2RAD;
      const rLat = rotRef.current[1] * DEG2RAD;
      const cosY = Math.cos(rLon);
      const sinY = Math.sin(rLon);
      const cosX = Math.cos(rLat);
      const sinX = Math.sin(rLat);

      // Zero-alloc projection writing to module-level scratch _px, _py, _pz
      const rotScratch = (vx: number, vy: number, vz: number) => {
        const x1 = vx * cosY + vz * sinY;
        const z1 = -vx * sinY + vz * cosY;
        const y2 = vy * cosX - z1 * sinX;
        _pz = vy * sinX + z1 * cosX;
        _px = cx + x1 * radius;
        _py = cy - y2 * radius;
      };

      // Subtle lat/lon graticule lines (precomputed Vec3s, clipped to sphere)
      baseCtx.save();
      baseCtx.beginPath();
      baseCtx.arc(cx, cy, radius, 0, Math.PI * 2);
      baseCtx.clip();

      baseCtx.strokeStyle = "rgba(148, 163, 184, 0.14)";
      baseCtx.lineWidth = 0.6;
      baseCtx.beginPath();
      for (let gi = 0; gi < GRATICULE_LINES.length; gi++) {
        const buf = GRATICULE_LINES[gi];
        let started = false;
        for (let i = 0; i < buf.length; i += 3) {
          rotScratch(buf[i], buf[i + 1], buf[i + 2]);
          if (_pz >= 0) {
            if (!started) {
              baseCtx.moveTo(_px, _py);
              started = true;
            } else {
              baseCtx.lineTo(_px, _py);
            }
          } else {
            started = false;
          }
        }
      }
      baseCtx.stroke();

      const interacting = dragRef.current.active || targetRotRef.current !== null ||
        targetZoomRef.current !== null || Math.abs(velRef.current[0])+Math.abs(velRef.current[1]) > .1;
      wasMoving = interacting;
      // Draw countries using flat Float32Array rings + precomputed fill colors + sub-pixel decimation
      const focus = locked.current ?? routeRef.current;
      const hoveredCode = hoverRef.current?.code;
      for (let ci = 0; ci < featureCache.length; ci++) {
        const feat = featureCache[ci];
        feat.projectedArea = 0;
        const cZ1 = -feat.centroidVec[0] * sinY + feat.centroidVec[2] * cosY;
        const cZ2 = feat.centroidVec[1] * sinX + cZ1 * cosX;
        if (cZ2 < -0.55) continue;

        const isSelected = selected.includes(feat.code) || focus?.fromCode === feat.code || focus?.toCode === feat.code;
        const isHovered = hoveredCode === feat.code;
        const fill = fillByCode.get(feat.code) ?? "#23405d";


        baseCtx.fillStyle = fill;
        baseCtx.strokeStyle = isSelected
          ? selectionColor
          : isHovered
          ? "#dbeafe"
          : "rgba(5, 28, 44, 0.55)";
        baseCtx.lineWidth = isSelected ? 1.7 : isHovered ? 1.15 : 0.55;

        // Batch islands under the same fill and stroke. Keep all boundaries
        // during inspection, coarsen sub-pixel detail while moving.
        baseCtx.beginPath();
        let visibleRings = false;
        for (let ri = 0; ri < feat.vecRings.length; ri++) {
          const ring = interacting && radius < 540 ? feat.vecRings[ri].moving : feat.vecRings[ri].full;
          let twiceArea = 0, firstX = 0, firstY = 0;
          let anyFront = false;
          let started = false;
          let lastPx = 0;
          let lastPy = 0;
          const lastIdx = ring.length - 3;
          for (let i = 0; i < ring.length; i += 3) {
            rotScratch(ring[i], ring[i + 1], ring[i + 2]);
            if (_pz >= -0.05) {
              anyFront = true;
              if (!started) {
                firstX = _px; firstY = _py;
                baseCtx.moveTo(_px, _py);
                lastPx = _px;
                lastPy = _py;
                started = true;
              } else {
                const ddx = _px - lastPx;
                const ddy = _py - lastPy;
                if (ddx * ddx + ddy * ddy >= (interacting ? 2.25 : 0.35) || i === lastIdx) {
                  twiceArea += (lastPx-firstX)*(_py-firstY) - (lastPy-firstY)*(_px-firstX);
                  baseCtx.lineTo(_px, _py);
                  lastPx = _px;
                  lastPy = _py;
                }
              }
            } else {
              started = false;
            }
          }
          feat.projectedArea = Math.max(feat.projectedArea, Math.abs(twiceArea)/2);
          if (anyFront) {
            baseCtx.closePath();
            visibleRings = true;
          }
        }
        if (visibleRings) {
          baseCtx.fill("evenodd");
          if (isHovered || isSelected) {
            baseCtx.fillStyle = isSelected ? "rgba(103,216,245,.22)" : "rgba(228,246,255,.14)";
            baseCtx.fill("evenodd");
          }
          baseCtx.stroke();
        }
      }
      baseCtx.restore();

      // Subtle rim ring around globe
      baseCtx.beginPath();
      baseCtx.arc(cx, cy, radius, 0, Math.PI * 2);
      baseCtx.strokeStyle = "rgba(148, 197, 255, 0.35)";
      baseCtx.lineWidth = 1.2;
      baseCtx.stroke();

      // Batched static 3D great-circle flow arcs (<= 6 style buckets + optional focused/internal)
      if (showFlowLines && arcCache.length > 0) {
        baseCtx.lineCap = "round";


        const strokeArcPath = (targetCtx: CanvasRenderingContext2D, {pts,screen}: ArcCacheEntry) => {
          let started = false;
          for (let i = 0; i < pts.length; i += 3) {
            rotScratch(pts[i], pts[i + 1], pts[i + 2]);
            const j=i/3*2;
            screen[j]=_pz >= HORIZON_CULL ? _px : NaN;
            screen[j+1]=_py;
            if (_pz >= HORIZON_CULL) {
              if (!started) {
                targetCtx.moveTo(_px, _py);
                started = true;
              } else {
                targetCtx.lineTo(_px, _py);
              }
            } else {
              started = false;
            }
          }
        };

        // Batch white routes by weight. Direction is encoded only on arrowheads.
        baseCtx.save();
        baseCtx.shadowColor="rgba(219,242,255,.85)";
        baseCtx.shadowBlur=interacting ? 0 : 3;
        for (const weight of [0,1,2]) {
          baseCtx.beginPath();
          for (const entry of arcCache) {
            const tier=focus ? (entry.fl.id===focus.id?2:entry.fl.id===routeRef.current?.id?1:0) : entry.ratio>=.28?2:entry.ratio>=.06?1:0;
            if(tier===weight) strokeArcPath(baseCtx,entry);
          }
          baseCtx.strokeStyle="#fff";
          baseCtx.globalAlpha=focus ? (weight === 2 ? 1 : weight === 1 ? .68 : .14) : [.26,.48,.8][weight];
          baseCtx.lineWidth=[.65,1.25,focus ? 2.7 : 1.6][weight];
          if (focus && weight === 2) baseCtx.shadowBlur = interacting ? 0 : 7;
          baseCtx.stroke();
        }
        baseCtx.restore();

      }
      markerHits.current = [];
      const visiblePins: string[] = [];
      for (const img of flagNodes.current.values()) img.hidden = true;
      const positions: [number,number][] = [];
      for (const {code, centroidVec, projectedArea} of featureCache) {
        const active = selected.includes(code);
        if (!active && !valueByCode.has(code) && !partnerAmounts.has(code)) continue;
        if (!active && !smallEconomies.has(code) && projectedArea >= 24) continue;
        rotScratch(centroidVec[0], centroidVec[1], centroidVec[2]);
        if (_pz <= 0) continue;
        // Split neighbouring click targets at low zoom without drawing leaders.
        const offset = Math.max(0, 6 - radius * 0.004);
        const x = _px + (code === "MAC" ? -offset : code === "HKG" ? offset : 0);
        if (x < 0 || x > width || _py < 0 || _py > height) continue;
        markerHits.current.push({code, x, y:_py});
        const img = flagNodes.current.get(code);
        if (img) {
          const left = Math.max(2,Math.min(width-34,x-(code==="MAC"?32:code==="HKG"?0:16)));
          let top = _py < 36 ? _py+9 : _py-34;
          while (positions.some(([a,b])=>Math.abs(a-left)<33 && Math.abs(b-top)<26)) top -= 27;
          if (top<0) top = _py+9;
          positions.push([left,top]);
          img.style.transform = "translate("+left+"px,"+top+"px)";
          img.hidden = false;
        }
        baseCtx.beginPath();
        visiblePins.push(code);
        baseCtx.arc(x, _py, active ? 4 : 2.4, 0, Math.PI*2);
        baseCtx.fillStyle = active ? "#fff" : "#a2d5e8";
        baseCtx.fill();
        baseCtx.lineWidth = active ? 2 : 1;
        baseCtx.strokeStyle = active ? selectionColor : "#07172a";
        baseCtx.stroke();
      }
      canvas.dataset.zoom = zoomRef.current.toFixed(2);
      const pins = visiblePins.join(" ");
      if (canvas.dataset.visiblePins !== pins) canvas.dataset.visiblePins = pins;
    };

    let isVisible = false;
    let lastFrameTs = 0;
    let lastOverlayTs = 0;
    let arrowPhase = 0;
    const scheduleNext = () => {
      if (!rafId && isVisible) {
        lastFrameTs = 0;
        rafId = requestAnimationFrame(draw);
      }
    };
    const syncSize = () => {
      const rect = wrapper.getBoundingClientRect();
      const width = Math.max(1, rect.width);
      const height = Math.max(1, rect.height);
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      if (width !== lastW || height !== lastH || dpr !== lastDpr) {
        lastW = width;
        lastH = height;
        lastDpr = dpr;
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
        dirtyBaseRef.current = true;
        scheduleNext();
      }
    };
    syncSize();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(syncSize) : null;
    ro?.observe(wrapper);

    const reducedMotionMq =
      typeof window !== "undefined" && window.matchMedia
        ? window.matchMedia("(prefers-reduced-motion: reduce)")
        : null;
    let prefersReduced = Boolean(reducedMotionMq?.matches);
    const onMqChange = (ev: MediaQueryListEvent) => {
      prefersReduced = ev.matches;
      dirtyBaseRef.current = true;
      scheduleNext();
    };
    reducedMotionMq?.addEventListener?.("change", onMqChange);

    const drawMovingArrowsOverlay = (dpr: number, phase: number) => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const focus = locked.current ?? routeRef.current;
      const occupied:number[]=[];
      for (let fi = 0; fi < arcCache.length; fi++) {
        const entry = arcCache[fi];
        const isFocused = focus ? entry.fl.id === focus.id : false;
        if (focus && !isFocused) continue;

        // The base pass already projected this path. Reuse the same points
        // for both directions and hit tests, including the horizon mask.
        const {screen, steps, fl} = entry;
        for (let side=0; side<(fl.reverse ? 2 : 1); side++) {
          const t = (phase + fi * .173 + side * .21) % 1;
          const index = (side ? 1-t : t) * steps;
          const start = Math.min(steps-1, Math.floor(index));
          const f = index - start;
          const j = start * 2;
          const x = screen[j], y = screen[j+1];
          const dx = screen[j+2]-x, dy = screen[j+3]-y;
          if (!Number.isFinite(dx) || dx*dx+dy*dy < .001) continue;
          const angle = Math.atan2(dy,dx) + (side ? Math.PI : 0);
          directionMark(ctx,x+dx*f,y+dy*f,angle,side ? fl.reverse!.flowCode : fl.flowCode,
            t,isFocused,occupied,arcCache.length>80 && !focus);
        }
      }
    };

    const draw = (ts: number) => {
      rafId = 0;
      if (typeof document !== "undefined" && document.hidden) {
        lastFrameTs = ts;
        lastOverlayTs = ts;
        return;
      }

      const dt = lastFrameTs ? Math.min(0.05, (ts - lastFrameTs) / 1000) : 0.016;
      lastFrameTs = ts;

      const width = lastW || 300;
      const height = lastH || 320;
      const dpr = lastDpr || 1;
      let cameraMoved = false;

      // Always advance arrowPhase continuously at a calm, slower pace — never pause during drag/zoom
      const animatingArrows = showFlowLines && arcCache.length > 0 && !prefersReduced;
      if (animatingArrows) {
        arrowPhase = (arrowPhase + dt * 0.07) % 1;
      }

      // Smooth damped transitions for Zoom In / Zoom Out / Reset / Country Focus
      if (!dragRef.current.active) {
        const damp = 1 - Math.exp(-dt * 9.5);
        if (targetZoomRef.current !== null) {
          const dz = targetZoomRef.current - zoomRef.current;
          if (Math.abs(dz) > 0.0015) {
            zoomRef.current += dz * damp;
            cameraMoved = true;
          } else {
            zoomRef.current = targetZoomRef.current;
            targetZoomRef.current = null;
            cameraMoved = true;
          }
        }
        if (targetRotRef.current !== null) {
          let dLon = targetRotRef.current[0] - rotRef.current[0];
          // Shortest-path wrap around ±180°
          if (dLon > 180) dLon -= 360;
          if (dLon < -180) dLon += 360;
          const dLat = targetRotRef.current[1] - rotRef.current[1];
          if (Math.abs(dLon) > 0.06 || Math.abs(dLat) > 0.06) {
            rotRef.current[0] = ((rotRef.current[0] + dLon * damp + 540) % 360) - 180;
            rotRef.current[1] = rotRef.current[1] + dLat * damp;
            cameraMoved = true;
          } else {
            rotRef.current[0] = targetRotRef.current[0];
            rotRef.current[1] = targetRotRef.current[1];
            targetRotRef.current = null;
            cameraMoved = true;
          }
        } else if (Math.abs(velRef.current[0]) > 0.01 || Math.abs(velRef.current[1]) > 0.01) {
          rotRef.current[0] = ((rotRef.current[0] + velRef.current[0] + 540) % 360) - 180;
          rotRef.current[1] = Math.max(-75, Math.min(75, rotRef.current[1] + velRef.current[1]));
          velRef.current[0] *= 0.92;
          velRef.current[1] *= 0.92;
          cameraMoved = true;
        }
      }

      if (cameraMoved || (wasMoving && !dragRef.current.active)) {
        dirtyBaseRef.current = true;
      }

      const overlayDue = animatingArrows && ts - lastOverlayTs >= 24; // fluid ~40fps continuous overlay

      if (dirtyBaseRef.current) {
        renderBaseLayer(width, height, dpr);
        dirtyBaseRef.current = false;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);
        if (showFlowLines) drawMovingArrowsOverlay(dpr, prefersReduced ? 0.62 : arrowPhase);
        lastOverlayTs = ts;
      } else if (overlayDue) {
        lastOverlayTs = ts;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);
        drawMovingArrowsOverlay(dpr, arrowPhase);
      }

      const stillMoving =
        dragRef.current.active ||
        targetZoomRef.current !== null ||
        targetRotRef.current !== null ||
        Math.abs(velRef.current[0]) > 0.01 ||
        Math.abs(velRef.current[1]) > 0.01;
      if (isVisible && (animatingArrows || stillMoving || dirtyBaseRef.current)) {
        rafId = requestAnimationFrame(draw);
      }
    };

    requestRenderRef.current = () => {
      dirtyBaseRef.current = true;
      scheduleNext();
    };
    const onVisibilityChange = () => {
      if (!document.hidden) scheduleNext();
    };
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibilityChange);
    }

    const visibility = new IntersectionObserver(([entry]) => {
      isVisible = entry.isIntersecting;
      cancelAnimationFrame(rafId);
      rafId = 0;
      if (isVisible) {
        lastFrameTs = 0;
        dirtyBaseRef.current = true;
        rafId = requestAnimationFrame(draw);
      }
    });
    visibility.observe(wrapper);
    return () => {
      isVisible = false;
      requestRenderRef.current = () => {};
      visibility.disconnect();
      cancelAnimationFrame(rafId);
      rafId = 0;
      ro?.disconnect();
      reducedMotionMq?.removeEventListener?.("change", onMqChange);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibilityChange);
      }
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [featureCache, arcCache, fillByCode, valueByCode, partnerAmounts, selectedKey, showFlowLines, chinese]);

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    clearRoute();
    hoverRef.current=null;
    setTooltip(null);
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { active: true, moved: false, x: e.clientX, y: e.clientY };
    targetRotRef.current = null;
    targetZoomRef.current = null;
    velRef.current = [0, 0];
    requestRenderRef.current();
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    if (dragRef.current.active) {
      const dx = e.clientX - dragRef.current.x;
      const dy = e.clientY - dragRef.current.y;
      if (Math.hypot(dx, dy) > 2) dragRef.current.moved = true;
      const sensitivity = 0.28 / zoomRef.current;
      rotRef.current[0] = ((rotRef.current[0] + dx * sensitivity + 540) % 360) - 180;
      rotRef.current[1] = Math.max(-75, Math.min(75, rotRef.current[1] + dy * sensitivity));
      velRef.current = [dx * sensitivity * 0.65, dy * sensitivity * 0.65];
      dragRef.current.x = e.clientX;
      dragRef.current.y = e.clientY;
      requestRenderRef.current();
      return;
    }

    const overMarker = pinAt(mx,my);
    const route = showFlowLines && inspectLines && !overMarker ? closestRoute(arcCache,mx,my) : null;
    if (route) {
      const right=mx<rect.width/2;
      const country=hitTestCountry(mx,my,rect.width,rect.height)?.name;
      if (routeRef.current !== route || right !== routeHover?.right || country !== routeHover?.country) {
        hoverRef.current=null;
        setTooltip(null);
        dirtyBaseRef.current=true;
        routeRef.current=route;
        setRouteHover({route,right,country});
        requestRenderRef.current();
      }
      return;
    }
    clearRoute();
    const hit = hitTestCountry(mx, my, rect.width, rect.height);
    const prev = hoverRef.current;
    if (hit) {
      if (!prev || prev.code !== hit.code) {
        const info = { code: hit.code, name: hit.name, x: mx, y: my };
        hoverRef.current = info;
        setTooltip(info);
        requestRenderRef.current();
      } else if (Math.abs(mx - prev.x) > 4 || Math.abs(my - prev.y) > 4) {
        const info = { code: hit.code, name: hit.name, x: mx, y: my };
        hoverRef.current = info;
        setTooltip(info);
      }
    } else if (prev !== null) {
      hoverRef.current = null;
      setTooltip(null);
      requestRenderRef.current();
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const wasClick = dragRef.current.active && !dragRef.current.moved;
    dragRef.current.active = false;
    requestRenderRef.current();
    if (wasClick) {
      const rect = e.currentTarget.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      const radius = e.pointerType === "mouse" ? 12 : 22;
      const nearby = markerHits.current.filter(p=>(p.x-mx)**2+(p.y-my)**2 <= radius**2);
      setChoices([]);
      if (nearby.length) {
        dismiss();
        setTooltip(null);
        if (nearby.length === 1) onSelectCountry(nearby[0].code);
        else setChoices(nearby.map(p=>p.code).sort());
        return;
      }
      const hitRoute = showFlowLines && inspectLines ? closestRoute(arcCache, mx, my) : null;
      if (hitRoute) {
        const right = mx < rect.width / 2;
        const country = hitTestCountry(mx, my, rect.width, rect.height)?.name;
        returnTo.current = null;
        locked.current = hitRoute;
        dirtyBaseRef.current = true;
        setRouteSelected({route: hitRoute, right, country});
        setRouteHover({route: hitRoute, right, country});
        requestRenderRef.current();
        return;
      }
      const hit = hitTestCountry(mx, my, rect.width, rect.height);
      dismiss();
      if (hit) {
        onSelectCountry(hit.code);
      } else {
        onSelectCountry(null);
      }
    }
  };

  // Native non-passive wheel listener so preventDefault() never triggers a console warning.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const onNativeWheel = (e: WheelEvent) => {
      e.preventDefault();
      clearRoute();
      hoverRef.current=null;
      setTooltip(null);
      const factor = e.deltaY > 0 ? 0.88 : 1.14;
      const base = targetZoomRef.current ?? zoomRef.current;
      targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, base * factor));
      requestRenderRef.current();
    };
    canvas.addEventListener("wheel", onNativeWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onNativeWheel);
  }, []);

  const directValue = tooltip ? valueByCode.get(tooltip.code) : undefined;
  const fallback = tooltip && !directValue && perspective==="reporter" ? partnerAmounts.get(tooltip.code) : undefined;
  const hoveredVal = directValue ?? fallback;
  const isHoveredPartnerOnly = Boolean(fallback);

  return (
    <div ref={wrapperRef} className={`relative ${expanded?"flex-1 min-h-0":"h-[420px] sm:h-[clamp(460px,60vh,700px)]"} bg-[#020914] select-none overflow-hidden`}>
      {choices.length>0 && <div role="dialog" aria-label={tr("Choose an economy","选择经济体")}
        className="absolute z-30 left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 bg-[#102a43] text-white rounded shadow-xl p-3 w-72 max-w-[94%] max-h-[75%] overflow-auto">
        <div className="flex justify-between items-center font-semibold">{tr("Choose an economy","选择经济体")}
          <button className="p-2" onClick={()=>{setChoices([]);canvasRef.current?.focus();}}>{tr("Close","关闭")}</button>
        </div>
        {choices.map((code,i)=>{
          const f=featureByCode.get(code);
          const amount=(valueByCode.get(code) ?? partnerAmounts.get(code))?.total_usd;
          return <button key={code} autoFocus={i===0} className="flex w-full items-center gap-2 min-h-11 text-left text-xs hover:bg-white/10 focus:bg-white/10"
            onClick={()=>{setChoices([]);onSelectCountry(code);canvasRef.current?.focus({preventScroll:true});}}>
            {f?.flag && <img alt="" className="w-5" src={f.flag}/>}
            {f?.name} ({code}) <span className="ml-auto">{amount==null?"—":new Intl.NumberFormat("en-US",{style:"currency",currency:"USD",notation:"compact"}).format(amount)}</span>
          </button>;
        })}
      </div>}
      {selected.map(code=>{
        const feature=featureByCode.get(code);
        return feature?.flag && <img key={code} data-globe-flag={code} alt={feature.name}
          src={feature.flag} ref={img=>{if(img) flagNodes.current.set(code,img); else flagNodes.current.delete(code);}}
          className="absolute left-0 top-0 pointer-events-none z-[2] h-6 w-8 rounded-sm border-2 border-[#8ce5fa] bg-[#061329] shadow-md" />;
      })}
      <canvas aria-hidden="true" ref={baseLayerRef} className="absolute inset-0 h-full w-full pointer-events-none" />
      <canvas
        data-selected-pair={routeSelected ? [routeSelected.route.fromCode,routeSelected.route.toCode].sort().join("-") : undefined}
        ref={canvasRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={() => {
          clearRoute();
          dragRef.current.active = false;
          if (hoverRef.current !== null) {
            hoverRef.current = null;
            requestRenderRef.current();
          }
          setTooltip(null);
        }}
        tabIndex={0}
        onKeyDown={(e) => {
          const step = 8 / Math.max(1, zoomRef.current * 0.6);
          if (e.key === "ArrowLeft") {
            e.preventDefault();
            targetRotRef.current = null;
            rotRef.current[0] = ((rotRef.current[0] + step + 540) % 360) - 180;
            requestRenderRef.current();
          } else if (e.key === "ArrowRight") {
            e.preventDefault();
            targetRotRef.current = null;
            rotRef.current[0] = ((rotRef.current[0] - step + 540) % 360) - 180;
            requestRenderRef.current();
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            targetRotRef.current = null;
            rotRef.current[1] = Math.max(-75, Math.min(75, rotRef.current[1] - step));
            requestRenderRef.current();
          } else if (e.key === "ArrowDown") {
            e.preventDefault();
            targetRotRef.current = null;
            rotRef.current[1] = Math.max(-75, Math.min(75, rotRef.current[1] + step));
            requestRenderRef.current();
          } else if (e.key === "+" || e.key === "=") {
            e.preventDefault();
            const base = targetZoomRef.current ?? zoomRef.current;
            targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, base * 1.25));
            requestRenderRef.current();
          } else if (e.key === "-" || e.key === "_") {
            e.preventDefault();
            const base = targetZoomRef.current ?? zoomRef.current;
            targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, base * 0.8));
            requestRenderRef.current();
          } else if (e.key === "0" || e.key.toLowerCase() === "r") {
            e.preventDefault();
            targetRotRef.current = [...DEFAULT_ROT];
            targetZoomRef.current = 1.0;
            velRef.current = [0, 0];
            requestRenderRef.current();
          }
        }}
        className="relative w-full h-full cursor-grab active:cursor-grabbing block touch-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#2251ff]"
        aria-label={tr("Interactive 3D rotatable global trade flow globe (arrow keys rotate, +/- zoom, R reset)", "可旋转交互式三维全球贸易流向地球仪（方向键旋转，+/- 缩放，R 重置）")}
      />

      {activeValues.length > 0 && <TradeLegend valueTiers={valueTiers} chinese={!!chinese} partner={perspective === "partner"} />}

      {/* Subtle hint — hidden below sm so it never collides with scale legend at 390px */}
      <div className="hidden sm:block pointer-events-none absolute right-4 bottom-4 rounded-sm bg-white/85 backdrop-blur border border-[#dde2e8] px-2.5 py-1 text-[10px] text-[#486581]">
        {tr(
          "Drag to rotate • Scroll to zoom (1x–10x) • Click any country to isolate flows",
          "拖拽 360° 旋转 • 滚轮缩放（1x–10x）• 点击国家/地区筛选流向"
        )}
      </div>

      <div data-globe-period className="absolute top-3 left-3 pointer-events-none rounded bg-[#091f34]/95 px-3 py-1.5 text-xs font-medium tabular-nums text-white">{periodLabel}</div>
       <MapDetails selected={selected} corridorQuery={corridorQuery} chinese={chinese} partner={perspective==="partner"} onClose={routeSelected ? closeDetails : undefined} detail={(routeSelected ?? routeHover) ? (() => {
        const current = routeSelected ?? routeHover!;
        return {
        name:current.route.fromName+" → "+current.route.toName,
        reverse:current.route.reverse?.details ?? (routeSelected ? current.route.counterpart : undefined),
        reverseName:current.route.toName+" → "+current.route.fromName,
        right:current.right, clickCountry:routeSelected ? undefined : current.country, routeValue:current.route.valueUsd, route:current.route.details
        };
       })() : tooltip && {
        name:tooltip.name,code:tooltip.code,amount:hoveredVal,partnerOnly:isHoveredPartnerOnly,
        selected:selected.includes(tooltip.code),right:tooltip.x<(wrapperRef.current?.clientWidth??600)/2
      }}/>
    </div>
  );
}
