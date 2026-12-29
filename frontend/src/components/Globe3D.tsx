import { useEffect, useMemo, useRef, useState } from "react";
import { useI18n } from "../i18n";
import { fmtUsd, fmtUsdMillions } from "../lib/format";

export interface GlobeCountryValue {
  adm0_a3: string;
  name: string;
  entity_id: string;
  export_usd: number;
  import_usd: number;
  total_usd: number;
  obs_count: number;
}

export interface RouteMetrics {
  monthly: { period: string; usd: number | null; share: number | null }[];
  share: number | null;
  products: Record<string, number>;
}

export interface GlobeFlowArc {
  details?: RouteMetrics;
  id: string;
  fromCode: string;
  fromName: string;
  fromCoord: [number, number];
  toCode: string;
  toName: string;
  toCoord: [number, number];
  flowCode: "export" | "import";
  valueUsd: number;
}

export function relativeFlow(a: GlobeFlowArc, selected: string[]): "export" | "import" | "internal" {
  const from = selected.includes(a.fromCode);
  const to = selected.includes(a.toCode);
  if (from && to) return "internal";
  return from ? "export" : to ? "import" : a.flowCode;
}

interface GlobeFeature {
  code: string;
  name: string;
  rings: Array<Array<[number, number]>>; // [lon, lat] degrees
  centroid: [number, number];
  bbox: [number, number, number, number]; // [minLon, maxLon, minLat, maxLat]
}

interface Globe3DProps {
  geoJson: Record<string, unknown> | null;
  activeValues: GlobeCountryValue[];
  flows: GlobeFlowArc[];
  selected: string[];
  focus?: GlobeFlowArc;
  onPick?: (id: string) => void;
  onSelectCountry: (code: string | null) => void;
  showFlowLines: boolean;
  perspective: "reporter" | "partner";
  resetToken: number;
  zoomSignal?: { seq: number; factor: number };
  directReporterCodes?: ReadonlySet<string>;
}

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;
const MIN_ZOOM = 1.0;
const MAX_ZOOM = 4.0;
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

function parseGeoFeatures(raw: Record<string, unknown> | null): GlobeFeature[] {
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
    const name = String(props.NAME_EN ?? props.NAME ?? code);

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
    out.push({ code, name, rings, centroid, bbox: [minLon, maxLon, minLat, maxLat] });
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

function lerpColor(a: [number, number, number], b: [number, number, number], t: number): string {
  const c = Math.max(0, Math.min(1, t));
  const r = Math.round(a[0] + (b[0] - a[0]) * c);
  const g = Math.round(a[1] + (b[1] - a[1]) * c);
  const bl = Math.round(a[2] + (b[2] - a[2]) * c);
  return `rgb(${r},${g},${bl})`;
}

interface ArcCacheEntry {
  fl: GlobeFlowArc;
  pts: Float32Array; // (ARC_STEPS + 1) * 3 lifted unit-sphere coords
  steps: number;
  ratio: number;
  rel: "export" | "import" | "internal";
}

interface HubCacheEntry {
  code: string;
  vec: Vec3; // scaled by 1.004
  maxRatio: number;
  isAggregate: boolean;
}

export function Globe3D({
  geoJson,
  activeValues,
  flows,
  selected,
  focus,
  onPick: _onPick,
  onSelectCountry,
  showFlowLines,
  perspective,
  resetToken,
  zoomSignal,
  directReporterCodes,
}: Globe3DProps) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const selectedCode = selected.length === 1 ? selected[0] : null;
  const selectedKey = selected.join(",");
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const baseLayerRef = useRef<HTMLCanvasElement | null>(null);
  const dirtyBaseRef = useRef(true);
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
  const hoverRef = useRef<{ code: string; name: string; x: number; y: number } | null>(null);
  const [tooltip, setTooltip] = useState<{
    code: string;
    name: string;
    x: number;
    y: number;
  } | null>(null);

  const features = useMemo(() => parseGeoFeatures(geoJson), [geoJson]);

  // Precompute flat Float32Array rings once per geoJson load
  const featureCache = useMemo(
    () =>
      features.map((f) => ({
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
          return buf;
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

  // Precompute country fill color strings outside the draw loop
  const fillByCode = useMemo(() => {
    const m = new Map<string, string>();
    for (const v of activeValues) {
      if (v.total_usd > 0) {
        const t = Math.pow(v.total_usd / maxVal, 0.45);
        m.set(v.adm0_a3.toUpperCase(), lerpColor([72, 118, 152], [116, 224, 210], t));
      }
    }
    return m;
  }, [activeValues, maxVal]);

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
      const peakAlt = 1.0 + Math.min(0.42, dist * 0.24);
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
        steps: ARC_STEPS,
        ratio: fl.valueUsd / maxFlow,
        rel: relativeFlow(fl, selected),
      };
    });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flows, maxFlow, selectedKey]);

  // Precompute hub endpoints once per flows change (no per-frame Set or projectPoint trig)
  const hubCache = useMemo<HubCacheEntry[]>(() => {
    const map = new Map<string, HubCacheEntry>();
    const add = (code: string, coord: [number, number], ratio: number) => {
      const existing = map.get(code);
      if (existing) {
        if (ratio > existing.maxRatio) existing.maxRatio = ratio;
        return;
      }
      const v = lonLatToVec3(coord[0], coord[1]);
      map.set(code, {
        code,
        vec: [v[0] * 1.004, v[1] * 1.004, v[2] * 1.004],
        maxRatio: ratio,
        isAggregate: code.startsWith("EU"),
      });
    };
    for (let i = 0; i < arcCache.length; i++) {
      const { fl, ratio } = arcCache[i];
      add(fl.fromCode, fl.fromCoord, ratio);
      add(fl.toCode, fl.toCoord, ratio);
    }
    return Array.from(map.values());
  }, [arcCache]);

  // Mark base layer dirty when any visual dependency changes
  useEffect(() => {
    dirtyBaseRef.current = true;
  }, [featureCache, arcCache, fillByCode, hubCache, selectedKey, focus?.id, showFlowLines, chinese]);

  // Smoothly reset camera on Reset View trigger
  useEffect(() => {
    if (resetToken === 0) return;
    targetRotRef.current = [...DEFAULT_ROT];
    targetZoomRef.current = 1.0;
    velRef.current = [0, 0];
  }, [resetToken]);

  // Smoothly apply explicit Zoom In / Zoom Out button signals
  useEffect(() => {
    if (!zoomSignal || zoomSignal.seq === 0) return;
    const baseZoom = targetZoomRef.current ?? zoomRef.current;
    targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, baseZoom * zoomSignal.factor));
  }, [zoomSignal]);

  // Smoothly focus camera on selected country when user clicks it
  useEffect(() => {
    if (!selectedCode) return;
    const hit = features.find((f) => f.code === selectedCode.toUpperCase());
    if (hit) {
      targetRotRef.current = [-hit.centroid[0], Math.max(-60, Math.min(60, hit.centroid[1]))];
      velRef.current = [0, 0];
    }
  }, [selectedCode, features]);

  // Hit-test country polygons on the visible front hemisphere with bbox pre-filter
  const hitTestCountry = (mx: number, my: number, width: number, height: number): GlobeFeature | null => {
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

    if (!baseLayerRef.current) {
      baseLayerRef.current = document.createElement("canvas");
    }
    const baseCanvas = baseLayerRef.current;
    const baseCtx = baseCanvas.getContext("2d");
    if (!baseCtx) return;

    let rafId = 0;
    let lastW = 0;
    let lastH = 0;
    let lastDpr = 0;
    dirtyBaseRef.current = true;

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
      baseCtx.fillStyle = "#f7f9fc";
      baseCtx.fillRect(0, 0, width, height);

      // Cached halo & ocean radial gradients
      let gc = gradCacheRef.current;
      if (!gc || gc.cx !== cx || gc.cy !== cy || gc.radius !== radius) {
        const halo = baseCtx.createRadialGradient(cx, cy, radius * 0.92, cx, cy, radius * 1.18);
        halo.addColorStop(0, "rgba(34, 81, 255, 0.14)");
        halo.addColorStop(0.55, "rgba(51, 78, 104, 0.06)");
        halo.addColorStop(1, "rgba(247, 249, 252, 0)");

        const ocean = baseCtx.createRadialGradient(
          cx - radius * 0.32,
          cy - radius * 0.3,
          radius * 0.1,
          cx,
          cy,
          radius
        );
        ocean.addColorStop(0, "#193a5a");
        ocean.addColorStop(0.65, "#0d2640");
        ocean.addColorStop(1, "#051c2c");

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

      // Draw countries using flat Float32Array rings + precomputed fill colors + sub-pixel decimation
      const hoveredCode = hoverRef.current?.code;
      for (let ci = 0; ci < featureCache.length; ci++) {
        const feat = featureCache[ci];
        const cZ1 = -feat.centroidVec[0] * sinY + feat.centroidVec[2] * cosY;
        const cZ2 = feat.centroidVec[1] * sinX + cZ1 * cosX;
        if (cZ2 < -0.55) continue;

        const isSelected = selected.includes(feat.code);
        const isHovered = hoveredCode === feat.code;
        let fill = fillByCode.get(feat.code) ?? "#23405d";
        if (isHovered) fill = "#60a5fa";
        if (isSelected) fill = "#2251ff";

        baseCtx.fillStyle = fill;
        baseCtx.strokeStyle = isSelected
          ? "#ffffff"
          : isHovered
          ? "#dbeafe"
          : "rgba(5, 28, 44, 0.55)";
        baseCtx.lineWidth = isSelected ? 1.4 : 0.55;

        for (let ri = 0; ri < feat.vecRings.length; ri++) {
          const ring = feat.vecRings[ri];
          baseCtx.beginPath();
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
                baseCtx.moveTo(_px, _py);
                lastPx = _px;
                lastPy = _py;
                started = true;
              } else {
                const ddx = _px - lastPx;
                const ddy = _py - lastPy;
                if (ddx * ddx + ddy * ddy >= 0.35 || i === lastIdx) {
                  baseCtx.lineTo(_px, _py);
                  lastPx = _px;
                  lastPy = _py;
                }
              }
            } else {
              started = false;
            }
          }
          if (anyFront) {
            baseCtx.closePath();
            baseCtx.fill();
            baseCtx.stroke();
          }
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
        const selActive = selected.length > 0;

        const strokeArcPath = (targetCtx: CanvasRenderingContext2D, pts: Float32Array) => {
          let started = false;
          for (let i = 0; i < pts.length; i += 3) {
            rotScratch(pts[i], pts[i + 1], pts[i + 2]);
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

        if (focus) {
          // 1 muted batch for all unfocused arcs
          baseCtx.beginPath();
          let focusedEntry: ArcCacheEntry | null = null;
          for (let fi = 0; fi < arcCache.length; fi++) {
            const entry = arcCache[fi];
            if (entry.fl.id === focus.id) {
              focusedEntry = entry;
              continue;
            }
            strokeArcPath(baseCtx, entry.pts);
          }
          baseCtx.strokeStyle = "rgba(148, 163, 184, 0.14)";
          baseCtx.lineWidth = 0.85;
          baseCtx.stroke();

          // 1 highlighted stroke for focused arc
          if (focusedEntry) {
            const rgb =
              focusedEntry.rel === "internal"
                ? "251, 191, 36"
                : focusedEntry.rel === "export"
                ? "45, 212, 191"
                : "96, 165, 250";
            baseCtx.beginPath();
            strokeArcPath(baseCtx, focusedEntry.pts);
            baseCtx.strokeStyle = `rgba(${rgb}, 0.94)`;
            baseCtx.lineWidth = 2.6 + focusedEntry.ratio * 2.2;
            baseCtx.stroke();
          }
        } else {
          // Batch ALL arcs into 6 export/import buckets (+ optional internal) => <= 7 stroke() calls
          const buckets: Array<{
            items: ArcCacheEntry[];
            stroke: string;
            width: number;
          }> = [
            { items: [], stroke: "rgba(45, 212, 191, 0.22)", width: selActive ? 1.15 : 0.85 },
            { items: [], stroke: "rgba(45, 212, 191, 0.44)", width: selActive ? 1.8 : 1.45 },
            { items: [], stroke: "rgba(45, 212, 191, 0.76)", width: selActive ? 2.6 : 2.3 },
            { items: [], stroke: "rgba(96, 165, 250, 0.22)", width: selActive ? 1.15 : 0.85 },
            { items: [], stroke: "rgba(96, 165, 250, 0.44)", width: selActive ? 1.8 : 1.45 },
            { items: [], stroke: "rgba(96, 165, 250, 0.76)", width: selActive ? 2.6 : 2.3 },
            { items: [], stroke: "rgba(251, 191, 36, 0.62)", width: 1.9 },
          ];
          for (let fi = 0; fi < arcCache.length; fi++) {
            const entry = arcCache[fi];
            if (entry.rel === "internal") {
              buckets[6].items.push(entry);
            } else {
              const tier = entry.ratio >= 0.28 ? 2 : entry.ratio >= 0.06 ? 1 : 0;
              const offset = entry.rel === "export" ? 0 : 3;
              buckets[offset + tier].items.push(entry);
            }
          }
          for (let bi = 0; bi < buckets.length; bi++) {
            const b = buckets[bi];
            if (b.items.length === 0) continue;
            baseCtx.beginPath();
            for (let i = 0; i < b.items.length; i++) {
              strokeArcPath(baseCtx, b.items[i].pts);
            }
            baseCtx.strokeStyle = b.stroke;
            baseCtx.lineWidth = b.width;
            baseCtx.stroke();
          }
        }

        // Hub endpoint dots (from precomputed hubCache; aligned horizon cull & focus/weight opacity)
        for (let hi = 0; hi < hubCache.length; hi++) {
          const hub = hubCache[hi];
          rotScratch(hub.vec[0], hub.vec[1], hub.vec[2]);
          if (_pz < HORIZON_CULL) continue;

          const isSel = selected.includes(hub.code);
          const isFocusEnd = focus ? focus.fromCode === hub.code || focus.toCode === hub.code : false;

          // When focus is active, hide/dim unfocused dots so zero orphan dots remain
          if (focus && !isFocusEnd && !isSel) continue;

          // Without focus, avoid bright opaque dots on tiny near-invisible corridors
          const isSignificant = hub.maxRatio >= 0.008 || isSel || isFocusEnd || hub.isAggregate;
          if (!isSignificant && hub.maxRatio < 0.001) continue;

          const dotR = isSel || isFocusEnd ? 4.8 : hub.maxRatio >= 0.05 ? 3.2 : hub.maxRatio >= 0.008 ? 2.4 : 1.7;
          const alpha = isSel || isFocusEnd ? 1.0 : hub.maxRatio >= 0.008 ? 0.9 : 0.38;

          baseCtx.save();
          baseCtx.globalAlpha = alpha;
          baseCtx.beginPath();
          baseCtx.arc(_px, _py, dotR, 0, Math.PI * 2);
          baseCtx.fillStyle = isSel || isFocusEnd ? "#ffffff" : "#e2e8f0";
          baseCtx.fill();
          baseCtx.strokeStyle = isSel || isFocusEnd ? "#2251ff" : "#051c2c";
          baseCtx.lineWidth = isSel || isFocusEnd ? 2 : 0.9;
          baseCtx.stroke();

          if (hub.isAggregate) {
            baseCtx.font = "600 10px Inter, system-ui, sans-serif";
            const label = chinese ? "EU27 枢纽" : "EU27 Hub";
            const tw = baseCtx.measureText(label).width;
            const lx = _px - tw / 2;
            const ly = _py - 14;
            baseCtx.fillStyle = "rgba(5, 28, 44, 0.86)";
            baseCtx.fillRect(lx - 4, ly - 9, tw + 8, 13);
            baseCtx.fillStyle = "#f8fafc";
            baseCtx.fillText(label, lx, ly + 1);
          }
          baseCtx.restore();
        }
      }
    };

    const syncSize = () => {
      const rect = wrapper.getBoundingClientRect();
      const width = Math.max(300, rect.width);
      const height = Math.max(320, rect.height);
      const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
      if (width !== lastW || height !== lastH || dpr !== lastDpr) {
        lastW = width;
        lastH = height;
        lastDpr = dpr;
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
        dirtyBaseRef.current = true;
      }
    };
    syncSize();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(syncSize) : null;
    ro?.observe(wrapper);

    let lastFrameTs = 0;
    let lastOverlayTs = 0;
    let arrowPhase = 0;
    const reducedMotionMq =
      typeof window !== "undefined" && window.matchMedia
        ? window.matchMedia("(prefers-reduced-motion: reduce)")
        : null;
    let prefersReduced = Boolean(reducedMotionMq?.matches);
    const onMqChange = (ev: MediaQueryListEvent) => {
      prefersReduced = ev.matches;
    };
    reducedMotionMq?.addEventListener?.("change", onMqChange);

    const drawMovingArrowsOverlay = (width: number, height: number, dpr: number, phase: number) => {
      if (!showFlowLines || arcCache.length === 0) return;
      const cx = width / 2;
      const cy = height / 2;
      const radius = Math.min(width, height) * 0.43 * zoomRef.current;

      const rLon = rotRef.current[0] * DEG2RAD;
      const rLat = rotRef.current[1] * DEG2RAD;
      const cosY = Math.cos(rLon);
      const sinY = Math.sin(rLon);
      const cosX = Math.cos(rLat);
      const sinX = Math.sin(rLat);

      const rotScratch = (vx: number, vy: number, vz: number) => {
        const x1 = vx * cosY + vz * sinY;
        const z1 = -vx * sinY + vz * cosY;
        const y2 = vy * cosX - z1 * sinX;
        _pz = vy * sinX + z1 * cosX;
        _px = cx + x1 * radius;
        _py = cy - y2 * radius;
      };

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      for (let fi = 0; fi < arcCache.length; fi++) {
        const entry = arcCache[fi];
        const isFocused = focus ? entry.fl.id === focus.id : false;
        if (focus && !isFocused) continue;

        const { pts, steps, ratio, rel } = entry;
        // Continuous moving directional dart with per-arc phase offset
        // so bidirectional pairs clearly show 3D arrows traveling both ways.
        const t = (phase + (fi * 0.173) % 1) % 1;
        const exact = t * steps;
        const i0 = Math.min(steps - 1, Math.max(0, Math.floor(exact)));
        const frac = exact - i0;
        const i1 = i0 + 1;
        const o0 = i0 * 3;
        const o1 = i1 * 3;

        const vx = pts[o0] + (pts[o1] - pts[o0]) * frac;
        const vy = pts[o0 + 1] + (pts[o1 + 1] - pts[o0 + 1]) * frac;
        const vz = pts[o0 + 2] + (pts[o1 + 2] - pts[o0 + 2]) * frac;

        rotScratch(pts[o0], pts[o0 + 1], pts[o0 + 2]);
        const px0 = _px;
        const py0 = _py;
        const pz0 = _pz;
        rotScratch(pts[o1], pts[o1 + 1], pts[o1 + 2]);
        const px1 = _px;
        const py1 = _py;
        const pz1 = _pz;
        rotScratch(vx, vy, vz);
        const ax = _px;
        const ay = _py;
        const az = _pz;
        if (az < HORIZON_CULL || pz0 < HORIZON_CULL || pz1 < HORIZON_CULL) continue;

        const dx = px1 - px0;
        const dy = py1 - py0;
        const segLen = Math.hypot(dx, dy);
        if (segLen < 0.35) continue;
        const ux = dx / segLen;
        const uy = dy / segLen;
        // Perpendicular unit vector
        const nx = -uy;
        const ny = ux;

        // Perspective depth factor based on z-depth on front hemisphere
        const depth = Math.max(0, Math.min(1.15, (az + 0.1) / 1.1));
        const persp = 0.72 + depth * 0.42;
        const sizeScale = Math.pow(ratio, 0.55);
        const arrowLen = ((isFocused ? 10.5 : 6.8) + sizeScale * (isFocused ? 6.5 : 6.2)) * persp;
        const arrowHalfW = arrowLen * 0.52;
        const notchDepth = arrowLen * 0.18;

        const tipX = ax + ux * arrowLen * 0.55;
        const tipY = ay + uy * arrowLen * 0.55;
        const tailX = ax - ux * arrowLen * 0.45;
        const tailY = ay - uy * arrowLen * 0.45;
        const leftX = tailX + nx * arrowHalfW;
        const leftY = tailY + ny * arrowHalfW;
        const rightX = tailX - nx * arrowHalfW;
        const rightY = tailY - ny * arrowHalfW;
        const notchX = tailX + ux * notchDepth;
        const notchY = tailY + uy * notchDepth;

        const isInt = rel === "internal";
        const isExp = rel === "export";
        const alpha = (focus ? 0.98 : 0.74 + sizeScale * 0.24) * (0.65 + depth * 0.35);

        // Two-tone 3D faceted palette (bright sunlit facet + deep shaded facet + crisp ridge)
        const lightRgb = isInt ? "254, 240, 138" : isExp ? "153, 246, 228" : "191, 219, 254";
        const darkRgb = isInt ? "180, 83, 9" : isExp ? "13, 148, 136" : "29, 78, 216";
        const rimRgb = isInt ? "255, 251, 235" : isExp ? "240, 253, 250" : "239, 246, 255";

        // Soft floating shadow cast slightly toward the globe surface below the arc
        const shX = (ax - cx) * -0.015;
        const shY = Math.max(1.8, (ay - cy) * -0.012 + 2.2) * persp;
        ctx.beginPath();
        ctx.moveTo(tipX + shX, tipY + shY);
        ctx.lineTo(leftX + shX, leftY + shY);
        ctx.lineTo(notchX + shX, notchY + shY);
        ctx.lineTo(rightX + shX, rightY + shY);
        ctx.closePath();
        ctx.fillStyle = `rgba(2, 12, 24, ${(0.34 * depth).toFixed(3)})`;
        ctx.fill();

        // Sunlit left facet
        ctx.beginPath();
        ctx.moveTo(tipX, tipY);
        ctx.lineTo(leftX, leftY);
        ctx.lineTo(notchX, notchY);
        ctx.closePath();
        ctx.fillStyle = `rgba(${lightRgb}, ${alpha.toFixed(3)})`;
        ctx.fill();

        // Shaded right facet
        ctx.beginPath();
        ctx.moveTo(tipX, tipY);
        ctx.lineTo(notchX, notchY);
        ctx.lineTo(rightX, rightY);
        ctx.closePath();
        ctx.fillStyle = `rgba(${darkRgb}, ${alpha.toFixed(3)})`;
        ctx.fill();

        // Subtle center spine specular highlight for 3D chisel relief
        ctx.beginPath();
        ctx.moveTo(tipX, tipY);
        ctx.lineTo(notchX, notchY);
        ctx.strokeStyle = `rgba(${rimRgb}, ${(alpha * 0.85).toFixed(3)})`;
        ctx.lineWidth = Math.max(0.6, 0.9 * persp);
        ctx.stroke();
      }
    };

    const draw = (ts: number) => {
      if (typeof document !== "undefined" && document.hidden) {
        lastFrameTs = ts;
        lastOverlayTs = ts;
        rafId = requestAnimationFrame(draw);
        return;
      }

      const dt = lastFrameTs ? Math.min(0.05, (ts - lastFrameTs) / 1000) : 0.016;
      lastFrameTs = ts;

      const width = lastW || 300;
      const height = lastH || 320;
      const dpr = lastDpr || 1;
      let cameraMoved = false;

      // Always advance arrowPhase continuously — never pause while dragging/zooming!
      const animatingArrows = showFlowLines && arcCache.length > 0 && !prefersReduced;
      if (animatingArrows) {
        arrowPhase = (arrowPhase + dt * 0.22) % 1;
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

      if (cameraMoved) {
        dirtyBaseRef.current = true;
      }

      const overlayDue = animatingArrows && ts - lastOverlayTs >= 24; // fluid ~40fps continuous overlay

      if (dirtyBaseRef.current) {
        renderBaseLayer(width, height, dpr);
        dirtyBaseRef.current = false;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);
        ctx.drawImage(baseCanvas, 0, 0, width, height);
        drawMovingArrowsOverlay(width, height, dpr, prefersReduced ? 0.62 : arrowPhase);
        lastOverlayTs = ts;
      } else if (overlayDue) {
        lastOverlayTs = ts;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);
        ctx.drawImage(baseCanvas, 0, 0, width, height);
        drawMovingArrowsOverlay(width, height, dpr, arrowPhase);
      }

      rafId = requestAnimationFrame(draw);
    };

    rafId = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(rafId);
      ro?.disconnect();
      reducedMotionMq?.removeEventListener?.("change", onMqChange);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [featureCache, arcCache, fillByCode, hubCache, selectedKey, focus?.id, showFlowLines, chinese]);

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { active: true, moved: false, x: e.clientX, y: e.clientY };
    targetRotRef.current = null;
    targetZoomRef.current = null;
    velRef.current = [0, 0];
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
      dirtyBaseRef.current = true;
      return;
    }

    const hit = hitTestCountry(mx, my, rect.width, rect.height);
    const prev = hoverRef.current;
    if (hit) {
      if (!prev || prev.code !== hit.code) {
        dirtyBaseRef.current = true;
        const info = { code: hit.code, name: hit.name, x: mx, y: my };
        hoverRef.current = info;
        setTooltip(info);
      } else if (Math.abs(mx - prev.x) > 4 || Math.abs(my - prev.y) > 4) {
        const info = { code: hit.code, name: hit.name, x: mx, y: my };
        hoverRef.current = info;
        setTooltip(info);
      }
    } else if (prev !== null) {
      dirtyBaseRef.current = true;
      hoverRef.current = null;
      setTooltip(null);
    }
  };

  const handlePointerUp = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const wasClick = dragRef.current.active && !dragRef.current.moved;
    dragRef.current.active = false;
    if (wasClick) {
      const rect = e.currentTarget.getBoundingClientRect();
      const hit = hitTestCountry(e.clientX - rect.left, e.clientY - rect.top, rect.width, rect.height);
      if (hit) {
        onSelectCountry(selectedCode?.toUpperCase() === hit.code ? null : hit.code);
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
      const factor = e.deltaY > 0 ? 0.88 : 1.14;
      const base = targetZoomRef.current ?? zoomRef.current;
      targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, base * factor));
    };
    canvas.addEventListener("wheel", onNativeWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onNativeWheel);
  }, []);

  const hoveredVal = tooltip ? valueByCode.get(tooltip.code) : undefined;
  const isHoveredPartnerOnly =
    Boolean(tooltip) &&
    Boolean(directReporterCodes && directReporterCodes.size > 0) &&
    !directReporterCodes!.has(tooltip!.code.toUpperCase());

  return (
    <div ref={wrapperRef} className="relative h-[420px] sm:h-[460px] bg-[#f7f9fc] select-none overflow-hidden">
      <canvas
        ref={canvasRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={() => {
          dragRef.current.active = false;
          if (hoverRef.current !== null) {
            hoverRef.current = null;
            dirtyBaseRef.current = true;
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
            dirtyBaseRef.current = true;
          } else if (e.key === "ArrowRight") {
            e.preventDefault();
            targetRotRef.current = null;
            rotRef.current[0] = ((rotRef.current[0] - step + 540) % 360) - 180;
            dirtyBaseRef.current = true;
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            targetRotRef.current = null;
            rotRef.current[1] = Math.max(-75, Math.min(75, rotRef.current[1] - step));
            dirtyBaseRef.current = true;
          } else if (e.key === "ArrowDown") {
            e.preventDefault();
            targetRotRef.current = null;
            rotRef.current[1] = Math.max(-75, Math.min(75, rotRef.current[1] + step));
            dirtyBaseRef.current = true;
          } else if (e.key === "+" || e.key === "=") {
            e.preventDefault();
            const base = targetZoomRef.current ?? zoomRef.current;
            targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, base * 1.25));
          } else if (e.key === "-" || e.key === "_") {
            e.preventDefault();
            const base = targetZoomRef.current ?? zoomRef.current;
            targetZoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, base * 0.8));
          } else if (e.key === "0" || e.key.toLowerCase() === "r") {
            e.preventDefault();
            targetRotRef.current = [...DEFAULT_ROT];
            targetZoomRef.current = 1.0;
            velRef.current = [0, 0];
          }
        }}
        className="w-full h-full cursor-grab active:cursor-grabbing block touch-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-[#2251ff]"
        aria-label={tr("Interactive 3D rotatable global trade flow globe (arrow keys rotate, +/- zoom, R reset)", "可旋转交互式三维全球贸易流向地球仪（方向键旋转，+/- 缩放，R 重置）")}
      />

      {/* Scale legend */}
      {activeValues.length > 0 && (
        <div className="pointer-events-none absolute left-4 bottom-4 rounded-sm bg-white/90 backdrop-blur border border-[#dde2e8] px-3 py-2 text-[10px] text-[#334e68] shadow-xs">
          <div className="font-semibold mb-1 text-[#051c2c]">
            {perspective === "partner"
              ? tr("Partner Trade (USD)", "伙伴贸易额（美元）")
              : tr("Reporter Trade (USD)", "报告方贸易额（美元）")}
          </div>
          <div className="flex items-center gap-2">
            <span>$0</span>
            <span
              className="inline-block w-20 h-2 rounded-full"
              style={{
                background: "linear-gradient(90deg, rgb(72,118,152) 0%, rgb(116,224,210) 100%)",
              }}
            />
            <span className="tabular-nums font-medium">{fmtUsdMillions(maxVal)}</span>
          </div>
        </div>
      )}

      {/* Subtle hint — hidden below sm so it never collides with scale legend at 390px */}
      <div className="hidden sm:block pointer-events-none absolute right-4 bottom-4 rounded-sm bg-white/85 backdrop-blur border border-[#dde2e8] px-2.5 py-1 text-[10px] text-[#486581]">
        {tr(
          "Drag to spin 360° • Scroll to zoom (1x–4x) • Click any country to isolate flows",
          "拖拽 360° 旋转 • 滚轮缩放（1x–4x）• 点击国家/地区筛选流向"
        )}
      </div>

      {/* Hover tooltip */}
      {tooltip && (
        <div
          className="pointer-events-none absolute z-20 rounded-sm border border-[#c2cbd6] bg-white px-3 py-2 text-xs shadow-md max-w-[260px]"
          style={{
            left: Math.min(tooltip.x + 14, (wrapperRef.current?.clientWidth ?? 600) - 240),
            top: Math.max(8, tooltip.y - 12),
          }}
        >
          <div className="font-editorial text-[13px] text-[#051c2c]">
            <strong>{tooltip.name}</strong>{" "}
            <span className="code-mono text-[10px] text-[#64748b]">({tooltip.code})</span>
          </div>
          {hoveredVal ? (
            <div className="mt-1 pt-1 border-t border-[#edf0f4] space-y-0.5 tabular-nums">
              <div>
                {tr("Total:", "合计：")} <strong>{fmtUsd(hoveredVal.total_usd)}</strong>
              </div>
              <div className="text-[#0f766e]">
                {perspective === "partner"
                  ? tr("Exports to partner", "对伙伴出口")
                  : tr("Exports", "出口")}
                : {fmtUsd(hoveredVal.export_usd)}
              </div>
              <div className="text-[#2251ff]">
                {perspective === "partner"
                  ? tr("Imports from partner", "自伙伴进口")
                  : tr("Imports", "进口")}
                : {fmtUsd(hoveredVal.import_usd)}
              </div>
              {isHoveredPartnerOnly && (
                <div className="text-[10px] text-[#64748b] pt-0.5 leading-snug">
                  {tr(
                    "Partner-reported only (no direct reporter feed active in this snapshot).",
                    "仅限对手方上报（当前快照未接入该经济体直报数据）。"
                  )}
                </div>
              )}
              <div className="text-[10px] text-[#64748b] pt-0.5">
                {tr("Click to isolate all trade", "点击筛选该经济体全部流向")}
              </div>
            </div>
          ) : (
            <div className="text-[#64748b] text-[11px] mt-0.5 space-y-0.5">
              <div>
                {perspective === "partner"
                  ? tr("No observed partner rows • Click to clear", "无观测伙伴记录 • 点击清除")
                  : tr("No observed reporter rows • Click to clear", "无观测报告方记录 • 点击清除")}
              </div>
              {isHoveredPartnerOnly && (
                <div className="text-[10px] leading-snug">
                  {tr(
                    "Partner-reported only (no direct reporter feed active in this snapshot).",
                    "仅限对手方上报（当前快照未接入该经济体直报数据）。"
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
