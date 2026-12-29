import { useEffect, useMemo, useRef, useState } from "react";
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
}

const DEG2RAD = Math.PI / 180;
const RAD2DEG = 180 / Math.PI;
const MIN_ZOOM = 1.0;
const MAX_ZOOM = 4.0;
const DEFAULT_ROT: [number, number] = [-62, 18]; // [lonDeg, latDeg] balanced global view across Eurasia & Pacific

type Vec3 = [number, number, number];

function lonLatToVec3(lonDeg: number, latDeg: number): Vec3 {
  const lon = lonDeg * DEG2RAD;
  const lat = latDeg * DEG2RAD;
  const cosLat = Math.cos(lat);
  return [cosLat * Math.sin(lon), Math.sin(lat), cosLat * Math.cos(lon)];
}

function rotateVec3(v: Vec3, rotLonDeg: number, rotLatDeg: number): Vec3 {
  const lon = rotLonDeg * DEG2RAD;
  const lat = rotLatDeg * DEG2RAD;
  // Rotate around Y axis (longitude spin 360°)
  const cosY = Math.cos(lon);
  const sinY = Math.sin(lon);
  const x1 = v[0] * cosY + v[2] * sinY;
  const z1 = -v[0] * sinY + v[2] * cosY;
  const y1 = v[1];
  // Rotate around X axis (tilt)
  const cosX = Math.cos(lat);
  const sinX = Math.sin(lat);
  const y2 = y1 * cosX - z1 * sinX;
  const z2 = y1 * sinX + z1 * cosX;
  return [x1, y2, z2];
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

    const rings: Array<Array<[number, number]>> = [];
    const gtype = String(geom.type ?? "");
    const pushRing = (rawRing: unknown) => {
      if (!Array.isArray(rawRing) || rawRing.length < 3) return;
      // Downsample very dense rings slightly for 60fps software/canvas rendering
      const step = rawRing.length > 220 ? Math.ceil(rawRing.length / 180) : 1;
      const pts: Array<[number, number]> = [];
      for (let i = 0; i < rawRing.length; i += step) {
        const pt = rawRing[i];
        if (Array.isArray(pt) && pt.length >= 2) {
          pts.push([Number(pt[0]), Number(pt[1])]);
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
    out.push({ code, name, rings, centroid });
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
}: Globe3DProps) {
  const selectedCode = selected.length === 1 ? selected[0] : null;
  const selectedKey = selected.join(",");
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const wrapperRef = useRef<HTMLDivElement | null>(null);
  const rotRef = useRef<[number, number]>([...DEFAULT_ROT]);
  const zoomRef = useRef(1.0);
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

  const featureCache = useMemo(
    () =>
      features.map((f) => ({
        code: f.code,
        name: f.name,
        centroidVec: lonLatToVec3(f.centroid[0], f.centroid[1]),
        vecRings: f.rings.map((ring) => ring.map(([lon, lat]) => lonLatToVec3(lon, lat))),
      })),
    [features]
  );

  const arcCache = useMemo(() => {
    const steps = 24;
    return flows.map((fl) => {
      const a = lonLatToVec3(fl.fromCoord[0], fl.fromCoord[1]);
      const b = lonLatToVec3(fl.toCoord[0], fl.toCoord[1]);
      const dot = Math.max(-1, Math.min(1, a[0] * b[0] + a[1] * b[1] + a[2] * b[2]));
      const dist = Math.acos(dot);
      const peakAlt = 1.0 + Math.min(0.42, dist * 0.24);
      const pts: Vec3[] = [];
      for (let i = 0; i <= steps; i++) {
        const t = i / steps;
        const sv = slerpVec3(a, b, t);
        const len = Math.hypot(sv[0], sv[1], sv[2]) || 1;
        const lift = 1.0 + Math.sin(Math.PI * t) * (peakAlt - 1.0);
        pts.push([(sv[0] / len) * lift, (sv[1] / len) * lift, (sv[2] / len) * lift]);
      }
      return { fl, pts, steps };
    });
  }, [flows]);

  const valueByCode = useMemo(() => {
    const m = new Map<string, GlobeCountryValue>();
    for (const v of activeValues) m.set(v.adm0_a3.toUpperCase(), v);
    return m;
  }, [activeValues]);

  const maxVal = useMemo(
    () => activeValues.reduce((m, v) => Math.max(m, v.total_usd), 0) || 1,
    [activeValues]
  );

  const maxFlow = useMemo(
    () => flows.reduce((m, f) => Math.max(m, f.valueUsd), 0) || 1,
    [flows]
  );

  // Reset camera on Reset View trigger
  useEffect(() => {
    if (resetToken === 0) return;
    rotRef.current = [...DEFAULT_ROT];
    zoomRef.current = 1.0;
    velRef.current = [0, 0];
  }, [resetToken]);

  // Smoothly focus camera on selected country when user clicks it
  useEffect(() => {
    if (!selectedCode) return;
    const hit = features.find((f) => f.code === selectedCode.toUpperCase());
    if (hit) {
      rotRef.current = [-hit.centroid[0], Math.max(-60, Math.min(60, hit.centroid[1]))];
      velRef.current = [0, 0];
    }
  }, [selectedCode, features]);

  // Screen projection helper used for rendering & click hit-testing
  const projectPoint = (
    lon: number,
    lat: number,
    cx: number,
    cy: number,
    radius: number,
    altitude = 1.0
  ): [number, number, number] => {
    const v = lonLatToVec3(lon, lat);
    const rv = rotateVec3(v, rotRef.current[0], rotRef.current[1]);
    return [cx + rv[0] * radius * altitude, cy - rv[1] * radius * altitude, rv[2]];
  };

  // Hit-test country polygons on the visible front hemisphere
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

    for (const feat of features) {
      for (const ring of feat.rings) {
        if (pointInRing(clickLon, clickLat, ring)) {
          return feat;
        }
      }
    }
    return null;
  };

  // Main 60fps animation loop
  useEffect(() => {
    const canvas = canvasRef.current;
    const wrapper = wrapperRef.current;
    if (!canvas || !wrapper) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let rafId = 0;
    let lastDrawTs = 0;

    const draw = (now: number) => {
      const moving =
        dragRef.current.active ||
        Math.abs(velRef.current[0]) > 0.005 ||
        Math.abs(velRef.current[1]) > 0.005;
      if (!moving && now - lastDrawTs < 33) {
        rafId = requestAnimationFrame(draw);
        return;
      }
      lastDrawTs = now;

      const rect = wrapper.getBoundingClientRect();
      const width = Math.max(300, rect.width);
      const height = Math.max(320, rect.height);
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }

      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, width, height);

      // Update rotation (drag momentum or gentle idle auto-spin)
      if (!dragRef.current.active) {
        if (Math.abs(velRef.current[0]) > 0.01 || Math.abs(velRef.current[1]) > 0.01) {
          rotRef.current[0] = ((rotRef.current[0] + velRef.current[0] + 540) % 360) - 180;
          rotRef.current[1] = Math.max(-75, Math.min(75, rotRef.current[1] + velRef.current[1]));
          velRef.current[0] *= 0.92;
          velRef.current[1] *= 0.92;
        } }

      const cx = width / 2;
      const cy = height / 2;
      const radius = Math.min(width, height) * 0.43 * zoomRef.current;

      // Subtle atmospheric backdrop & glow
      ctx.fillStyle = "#f7f9fc";
      ctx.fillRect(0, 0, width, height);

      const halo = ctx.createRadialGradient(cx, cy, radius * 0.92, cx, cy, radius * 1.18);
      halo.addColorStop(0, "rgba(34, 81, 255, 0.14)");
      halo.addColorStop(0.55, "rgba(51, 78, 104, 0.06)");
      halo.addColorStop(1, "rgba(247, 249, 252, 0)");
      ctx.beginPath();
      ctx.arc(cx, cy, radius * 1.18, 0, Math.PI * 2);
      ctx.fillStyle = halo;
      ctx.fill();

      // Deep editorial ocean sphere
      const ocean = ctx.createRadialGradient(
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
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.fillStyle = ocean;
      ctx.fill();

      // Subtle lat/lon graticule lines
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.clip();

      ctx.strokeStyle = "rgba(148, 163, 184, 0.14)";
      ctx.lineWidth = 0.6;
      for (let lon = -180; lon < 180; lon += 30) {
        ctx.beginPath();
        let started = false;
        for (let lat = -84; lat <= 84; lat += 6) {
          const [px, py, pz] = projectPoint(lon, lat, cx, cy, radius);
          if (pz >= 0) {
            if (!started) {
              ctx.moveTo(px, py);
              started = true;
            } else ctx.lineTo(px, py);
          } else started = false;
        }
        ctx.stroke();
      }
      for (let lat = -60; lat <= 60; lat += 30) {
        ctx.beginPath();
        let started = false;
        for (let lon = -180; lon <= 180; lon += 6) {
          const [px, py, pz] = projectPoint(lon, lat, cx, cy, radius);
          if (pz >= 0) {
            if (!started) {
              ctx.moveTo(px, py);
              started = true;
            } else ctx.lineTo(px, py);
          } else started = false;
        }
        ctx.stroke();
      }

      // Precompute rotation trig ONCE per frame
      const rLon = rotRef.current[0] * DEG2RAD;
      const rLat = rotRef.current[1] * DEG2RAD;
      const cosY = Math.cos(rLon);
      const sinY = Math.sin(rLon);
      const cosX = Math.cos(rLat);
      const sinX = Math.sin(rLat);
      const rotFast = (v: Vec3): [number, number, number] => {
        const x1 = v[0] * cosY + v[2] * sinY;
        const z1 = -v[0] * sinY + v[2] * cosY;
        const y2 = v[1] * cosX - z1 * sinX;
        const z2 = v[1] * sinX + z1 * cosX;
        return [cx + x1 * radius, cy - y2 * radius, z2];
      };

      // Draw countries using cached unit-sphere vectors + sub-pixel vertex decimation
      for (let ci = 0; ci < featureCache.length; ci++) {
        const feat = featureCache[ci];
        const cZ1 = -feat.centroidVec[0] * sinY + feat.centroidVec[2] * cosY;
        const cZ2 = feat.centroidVec[1] * sinX + cZ1 * cosX;
        if (cZ2 < -0.55) continue;

        const val = valueByCode.get(feat.code);
        const isSelected = selected.includes(feat.code);
        const isHovered = hoverRef.current?.code === feat.code;

        let fill = "#23405d";
        if (val && val.total_usd > 0) {
          const t = Math.pow(val.total_usd / maxVal, 0.45);
          fill = lerpColor([72, 118, 152], [116, 224, 210], t);
        }
        if (isHovered) fill = "#60a5fa";
        if (isSelected) fill = "#2251ff";

        ctx.fillStyle = fill;
        ctx.strokeStyle = isSelected
          ? "#ffffff"
          : isHovered
          ? "#dbeafe"
          : "rgba(5, 28, 44, 0.55)";
        ctx.lineWidth = isSelected ? 1.4 : 0.55;

        for (let ri = 0; ri < feat.vecRings.length; ri++) {
          const ring = feat.vecRings[ri];
          ctx.beginPath();
          let anyFront = false;
          let started = false;
          let lastPx = 0;
          let lastPy = 0;
          for (let i = 0; i < ring.length; i++) {
            const [px, py, pz] = rotFast(ring[i]);
            if (pz >= -0.05) {
              anyFront = true;
              if (!started) {
                ctx.moveTo(px, py);
                lastPx = px;
                lastPy = py;
                started = true;
              } else {
                const ddx = px - lastPx;
                const ddy = py - lastPy;
                if (ddx * ddx + ddy * ddy >= 0.9 || i === ring.length - 1) {
                  ctx.lineTo(px, py);
                  lastPx = px;
                  lastPy = py;
                }
              }
            } else {
              started = false;
            }
          }
          if (anyFront) {
            ctx.closePath();
            ctx.fill();
            ctx.stroke();
          }
        }
      }
      ctx.restore();

      // Subtle rim ring around globe
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.strokeStyle = "rgba(148, 197, 255, 0.35)";
      ctx.lineWidth = 1.2;
      ctx.stroke();

      // Elevated 3D great-circle flow arcs (precomputed Vec3 + calm slow pulse)
      if (showFlowLines && arcCache.length > 0) {
        const selUpper = selected.length > 0 ? selected[0] : null;
        // ~11 seconds per arc traversal (calm, dignified pace)
        const tPulseBase = (now / 1000) * 0.09;
        ctx.lineCap = "round";

        for (let fi = 0; fi < arcCache.length; fi++) {
          const { fl, pts: rawPts, steps } = arcCache[fi];
          const rel = relativeFlow(fl, selected);
          const isExp = rel === "export";
          const isInt = rel === "internal";
          const isFocused = focus ? fl.id === focus.id : false;
          const ratio = fl.valueUsd / maxFlow;
          const lineW = (isFocused ? 2.6 : selUpper ? 1.55 : 0.95) + ratio * (isFocused ? 2.4 : 2.0);
          const rgb = isInt ? "251, 191, 36" : isExp ? "45, 212, 191" : "96, 165, 250";
          const baseAlpha = focus ? (isFocused ? 0.92 : 0.14) : 0.22 + ratio * 0.56;

          const pts: Array<[number, number, number]> = new Array(steps + 1);
          for (let i = 0; i <= steps; i++) {
            pts[i] = rotFast(rawPts[i]);
          }

          ctx.beginPath();
          let started = false;
          for (let i = 0; i <= steps; i++) {
            const pt = pts[i];
            if (pt[2] >= -0.12) {
              if (!started) {
                ctx.moveTo(pt[0], pt[1]);
                started = true;
              } else {
                ctx.lineTo(pt[0], pt[1]);
              }
            } else {
              started = false;
            }
          }
          ctx.strokeStyle = `rgba(${rgb}, ${baseAlpha.toFixed(3)})`;
          ctx.lineWidth = lineW;
          ctx.stroke();

          // Smoothly interpolated slow trade pulse traveling along the arc
          const phase = (tPulseBase + fi * 0.17) % 1;
          const fIdx = phase * steps;
          const i0 = Math.floor(fIdx);
          const i1 = Math.min(steps, i0 + 1);
          const frac = fIdx - i0;
          const p0 = pts[i0];
          const p1 = pts[i1];
          const pz = p0[2] + (p1[2] - p0[2]) * frac;
          if (pz > -0.05) {
            const px = p0[0] + (p1[0] - p0[0]) * frac;
            const py = p0[1] + (p1[1] - p0[1]) * frac;
            ctx.beginPath();
            ctx.arc(px, py, 2.4 + ratio * 1.2, 0, Math.PI * 2);
            ctx.fillStyle = isInt ? "#fde68a" : isExp ? "#99f6e4" : "#bfdbfe";
            ctx.fill();
            ctx.beginPath();
            ctx.arc(px, py, 4.8 + ratio * 1.5, 0, Math.PI * 2);
            ctx.fillStyle = `rgba(${rgb}, 0.25)`;
            ctx.fill();
          }
        }

        // Hub endpoint dots
        const hubSeen = new Set<string>();
        for (let fi = 0; fi < arcCache.length; fi++) {
          const { fl } = arcCache[fi];
          for (const [code, coord] of [
            [fl.fromCode, fl.fromCoord] as const,
            [fl.toCode, fl.toCoord] as const,
          ]) {
            if (hubSeen.has(code)) continue;
            hubSeen.add(code);
            const [px, py, pz] = projectPoint(coord[0], coord[1], cx, cy, radius, 1.004);
            if (pz < 0) continue;
            const isSel = selected.includes(code);
            ctx.beginPath();
            ctx.arc(px, py, isSel ? 5.2 : 3.0, 0, Math.PI * 2);
            ctx.fillStyle = isSel ? "#ffffff" : "#e2e8f0";
            ctx.fill();
            ctx.strokeStyle = isSel ? "#2251ff" : "#051c2c";
            ctx.lineWidth = isSel ? 2 : 1;
            ctx.stroke();

            if (code.startsWith("EU")) {
              ctx.font = "600 10px Inter, system-ui, sans-serif";
              const label = "EU27 Hub";
              const tw = ctx.measureText(label).width;
              const lx = px - tw / 2;
              const ly = py - 14;
              ctx.fillStyle = "rgba(5, 28, 44, 0.86)";
              ctx.fillRect(lx - 4, ly - 9, tw + 8, 13);
              ctx.fillStyle = "#f8fafc";
              ctx.fillText(label, lx, ly + 1);
            }
          }
        }
      }

      rafId = requestAnimationFrame(draw);
    };

    rafId = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(rafId);
  }, [featureCache, arcCache, valueByCode, maxVal, maxFlow, selectedKey, focus?.id, showFlowLines]);

  const handlePointerDown = (e: React.PointerEvent<HTMLCanvasElement>) => {
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { active: true, moved: false, x: e.clientX, y: e.clientY };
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
      return;
    }

    const hit = hitTestCountry(mx, my, rect.width, rect.height);
    if (hit) {
      const info = { code: hit.code, name: hit.name, x: mx, y: my };
      hoverRef.current = info;
      setTooltip(info);
    } else {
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
      const factor = e.deltaY > 0 ? 0.9 : 1.11;
      zoomRef.current = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoomRef.current * factor));
    };
    canvas.addEventListener("wheel", onNativeWheel, { passive: false });
    return () => canvas.removeEventListener("wheel", onNativeWheel);
  }, []);

  const hoveredVal = tooltip ? valueByCode.get(tooltip.code) : undefined;

  return (
    <div ref={wrapperRef} className="relative h-[420px] sm:h-[460px] bg-[#f7f9fc] select-none overflow-hidden">
      <canvas
        ref={canvasRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerLeave={() => {
          dragRef.current.active = false;
          hoverRef.current = null;
          setTooltip(null);
        }}
        className="w-full h-full cursor-grab active:cursor-grabbing block touch-none"
        aria-label="Interactive 3D rotatable global trade flow globe"
      />

      {/* Scale legend */}
      {activeValues.length > 0 && (
        <div className="pointer-events-none absolute left-4 bottom-4 rounded-sm bg-white/90 backdrop-blur border border-[#dde2e8] px-3 py-2 text-[10px] text-[#334e68] shadow-xs">
          <div className="font-semibold mb-1 text-[#051c2c]">
            {perspective === "partner" ? "Partner Trade (USD)" : "Reporter Trade (USD)"}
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

      {/* Subtle hint */}
      <div className="pointer-events-none absolute right-4 bottom-4 rounded-sm bg-white/85 backdrop-blur border border-[#dde2e8] px-2.5 py-1 text-[10px] text-[#486581]">
        Drag to spin 360° • Scroll to zoom (1x–4x) • Click any country to isolate flows
      </div>

      {/* Hover tooltip */}
      {tooltip && (
        <div
          className="pointer-events-none absolute z-20 rounded-sm border border-[#c2cbd6] bg-white px-3 py-2 text-xs shadow-md"
          style={{
            left: Math.min(tooltip.x + 14, (wrapperRef.current?.clientWidth ?? 600) - 210),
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
                Total: <strong>{fmtUsd(hoveredVal.total_usd)}</strong>
              </div>
              <div className="text-[#0f766e]">
                {perspective === "partner" ? "Exports to partner" : "Exports"}:{" "}
                {fmtUsd(hoveredVal.export_usd)}
              </div>
              <div className="text-[#2251ff]">
                {perspective === "partner" ? "Imports from partner" : "Imports"}:{" "}
                {fmtUsd(hoveredVal.import_usd)}
              </div>
              <div className="text-[10px] text-[#64748b] pt-0.5">Click to isolate all trade</div>
            </div>
          ) : (
            <div className="text-[#64748b] text-[11px] mt-0.5">
              No observed {perspective} rows • Click to clear
            </div>
          )}
        </div>
      )}
    </div>
  );
}
