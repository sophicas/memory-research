import { geoIdentity, geoPath, geoDistance, geoInterpolate } from "d3-geo";
import { Color, ConeGeometry, CubicBezierCurve3, InstancedMesh, Object3D, Vector3, CanvasTexture, MeshBasicMaterial, SRGBColorSpace } from "three";
import type { FeatureCollection } from "geojson";
import { useEffect, useRef, useState } from "react";
import Globe from "globe.gl";
import { fmtUsd } from "../lib/format";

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
  monthly: {period:string; usd:number|null; share:number|null}[];
  share:number|null;
  products: Record<string,number>;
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

interface Globe3DProps {
  geoJson: Record<string, unknown> | null;
  activeValues: GlobeCountryValue[];
  flows: GlobeFlowArc[];
  focus?: GlobeFlowArc;
  onPick: (id: string) => void;
  selected: string[];
  onSelectCountry: (code: string | null) => void;
  showFlowLines: boolean;
  autoRotate: boolean;
  perspective: "reporter" | "partner";
  resetToken: number;
}

// Natural Earth already splits features at the antimeridian. Draw the source
// paths once into a plate instead of raycasting hundreds of polygon meshes.
function atlas(geo: FeatureCollection) {
  const canvas = document.createElement("canvas");
  canvas.width = 4096;
  canvas.height = 2048;
  const ctx = canvas.getContext("2d")!;
  const projection = geoIdentity().reflectY(true).scale(4096/360).translate([2048,1024]);
  const path = geoPath(projection);
  const countries = geo.features.map(feature => ({
    code: String(feature.properties?.name),
    name: String(feature.properties?.__display_name),
    bounds: path.bounds(feature),
    shape: new Path2D(path(feature) ?? ""),
  }));
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  texture.anisotropy = 4;
  const material = new MeshBasicMaterial({ map: texture });
  return {
    material,
    dispose() { texture.dispose(); material.dispose(); },
    lookup({lng,lat}:{lng:number;lat:number}) {
      const [x,y] = projection([lng,lat])!;
      return countries.find(({bounds:[[x0,y0],[x1,y1]],shape}) =>
        x >= x0 && x <= x1 && y >= y0 && y <= y1 && ctx.isPointInPath(shape,x,y,"evenodd"));
    },
    paint(values:Map<string,GlobeCountryValue>, selected:string[]) {
      const max = Math.max(1, ...Array.from(values.values(), v => v.total_usd));
      ctx.fillStyle = "#0d2640";
      ctx.fillRect(0,0,4096,2048);
      ctx.strokeStyle = "#728da5";
      ctx.lineWidth = 1.25;
      for (const c of countries) {
        const value = values.get(c.code);
        ctx.fillStyle = selected.includes(c.code) ? "#2251ff" : value ?
          `hsl(201,65%,${43+30*Math.sqrt(value.total_usd/max)}%)` : "#284967";
        ctx.fill(c.shape,"evenodd");
        ctx.stroke(c.shape);
      }
      texture.needsUpdate = true;
    }
  };
}

function label(text: string) {
  const el = document.createElement("span");
  el.textContent = text;
  return el;
}

export function relativeFlow(a: GlobeFlowArc, selected: string[]) {
  const from = selected.includes(a.fromCode);
  const to = selected.includes(a.toCode);
  if (from && to) return "internal";
  return from ? "export" : to ? "import" : a.flowCode;
}

function arrows(g: InstanceType<typeof Globe>, flows:GlobeFlowArc[], selected:string[], focus?:GlobeFlowArc) {
  // Match globe.gl's great-circle control points. Each cone's axis follows the
  // tangent towards the physical destination, independent of which side filed.
  const heads = new InstancedMesh(new ConeGeometry(1, 2.75, 8), new MeshBasicMaterial(), flows.length);
  const transform = new Object3D();
  const up = new Vector3(0,1,0);
  flows.forEach((a,i) => {
    const path = geoInterpolate(a.fromCoord,a.toCoord);
    const point = (t:number, altitude:number) => {
      const [lng,lat] = path(t);
      const { x,y,z } = g.getCoords(lat,lng,altitude);
      return new Vector3(x,y,z);
    };
    const distance = geoDistance(a.fromCoord,a.toCoord);
    const h = distance * 0.22 * 0.75;
    const curve = new CubicBezierCurve3(point(0,0),point(.25,h),point(.75,h),point(1,0));
    const t = .58 + .18 * ((i*7)%11)/10;
    transform.position.copy(curve.getPoint(t));
    transform.quaternion.setFromUnitVectors(up,curve.getTangent(t));
    const size = focus===a ? 2.9 : i<12 ? 1.95 : i<30 ? 1.5 : .86;
    transform.scale.setScalar(Math.min(size,distance*18));
    transform.updateMatrix();
    heads.setMatrixAt(i,transform.matrix);
    const flow = relativeFlow(a,selected);
    heads.setColorAt(i,new Color(focus===a?"#ffffff":flow==="export"?"#53f6cf":flow==="import"?"#85bfff":"#f7cf82"));
  });
  heads.raycast = () => {};
  g.scene().add(heads);
  return () => {
    g.scene().remove(heads);
    heads.geometry.dispose();
    (heads.material as MeshBasicMaterial).dispose();
    heads.dispose();
  };
}

export function Globe3D({ geoJson, flows, focus, onPick, activeValues, autoRotate, selected,
  showFlowLines, onSelectCountry, resetToken }: Globe3DProps) {
  const map = useRef<ReturnType<typeof atlas> | null>(null);
  const values = useRef(new Map<string,GlobeCountryValue>());
  const host = useRef<HTMLDivElement>(null);
  const globe = useRef<InstanceType<typeof Globe> | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const node = host.current!;
    if (!geoJson) return;
    if (!window.WebGL2RenderingContext) {
      setFailed(true);
      return;
    }
    const plate = atlas(geoJson as unknown as FeatureCollection);
    map.current = plate;
    const g = new Globe(node, { animateIn:false, rendererConfig:{antialias:true} })
      .globeMaterial(plate.material)
      .backgroundColor("#f7f9fc").showAtmosphere(false)
      .arcStartLng(d => (d as GlobeFlowArc).fromCoord[0])
      .arcStartLat(d => (d as GlobeFlowArc).fromCoord[1])
      .arcEndLng(d => (d as GlobeFlowArc).toCoord[0])
      .arcEndLat(d => (d as GlobeFlowArc).toCoord[1])
      .arcCurveResolution(36).arcCircularResolution(4)
      .arcAltitudeAutoScale(0.22).arcsTransitionDuration(0)
      .onArcClick(d => onPick((d as GlobeFlowArc).id))
      .htmlLat(d => (d as {coord:number[]}).coord[1])
      .htmlLng(d => (d as {coord:number[]}).coord[0])
      .htmlAltitude(0.035)
      .htmlElement(d => {
        const { code, origin } = d as { code:string; origin:boolean };
        const marker = label((origin == null ? "" : origin ? "FROM " : "TO ") + code);
        marker.style.cssText = "display:block;pointer-events:none;white-space:nowrap;font:bold 11px system-ui;" +
          "color:white;border:1px solid white;border-radius:4px;padding:4px 6px;box-shadow:0 2px 8px #051c2c40;" +
          "background:" + (origin ? "#075985" : "#051c2c") + ";transform:translate(-50%,"+(origin?"-115%":"15%")+")";
        return marker;
      })
      .arcLabel((d: object) => {
        const a = d as GlobeFlowArc;
        return label(`${a.fromName} → ${a.toName} · ${a.flowCode==="import" ? a.toCode : a.fromCode} ${a.flowCode} · ${fmtUsd(a.valueUsd)}`);
      })
      .onGlobeClick(point => onSelectCountry(plate.lookup(point)?.code ?? null));
    const renderer = g.renderer();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    const tooltip = document.createElement("div");
    tooltip.className = "absolute z-10 hidden pointer-events-none bg-white border px-3 py-2 text-xs shadow-sm";
    node.appendChild(tooltip);
    let overArc = false;
    const hide = () => { tooltip.style.display = "none"; };
    g.onArcHover(arc => { overArc = !!arc; if (arc) hide(); });
    const hover = (event: PointerEvent) => {
      if (overArc || event.buttons) return hide();
      const {offsetX:x,offsetY:y} = event;
      const point = g.toGlobeCoords(x,y);
      const country = point && plate.lookup(point);
      if (!country) return hide();
      const value = values.current.get(country.code);
      tooltip.textContent = country.name + " · " + (value ? fmtUsd(value.total_usd) : "—");
      tooltip.style.display = "block";
      tooltip.style.left = Math.max(0,Math.min(x+14,node.clientWidth-tooltip.offsetWidth))+"px";
      tooltip.style.top = Math.max(0,y-42)+"px";
    };
    renderer.domElement.addEventListener("pointermove", hover);
    renderer.domElement.addEventListener("pointerleave", hide);
    globe.current = g;
    const visibility = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) g.resumeAnimation(); else g.pauseAnimation();
    });
    visibility.observe(node);
    Object.assign(g.controls(), { minDistance: 115, maxDistance: 450, autoRotateSpeed: 0.45 });
    const resize = () => {
      g.width(node.clientWidth).height(node.clientHeight);
      g.pointOfView({ altitude: node.clientWidth < 420 ? 2.55 : 1.57 }, 0);
    };
    const observer = new ResizeObserver(resize);
    observer.observe(node);
    resize();
    return () => {
      visibility.disconnect();
      observer.disconnect();
      g.pauseAnimation();
      renderer.domElement.removeEventListener("pointermove", hover);
      renderer.domElement.removeEventListener("pointerleave", hide);
      g._destructor();
      plate.dispose();
      map.current = null;
      node.replaceChildren();
      globe.current = null;
    };
  }, [onSelectCountry, onPick, geoJson]);

  useEffect(() => {
    globe.current?.pointOfView({ lat: 32, lng: 65, altitude: 1.65 }, 0);
  }, [resetToken]);
  useEffect(() => {
    if (globe.current) globe.current.controls().autoRotate = autoRotate;
  }, [autoRotate]);
  useEffect(() => {
    const g = globe.current;
    if (!g) return;
    const isFocus = (d:object) => (d as GlobeFlowArc).id === focus?.id;
    const dense = flows.length > 120;
    g.arcColor((d:object) => isFocus(d) ? "#ffffff" :
      relativeFlow(d as GlobeFlowArc,selected)==="internal" ? "#f7cf82" : relativeFlow(d as GlobeFlowArc,selected) === "export" ? (dense ? "rgba(94,234,212,0.23)" : "rgba(94,234,212,0.65)") :
      (dense ? "rgba(147,197,253,0.23)" : "rgba(147,197,253,0.66)"))
      .arcStroke(d => isFocus(d) ? 0.52 : null)
      .arcDashLength(d => isFocus(d) ? 0.23 : 1)
      .arcDashGap(d => isFocus(d) ? 0.045 : 0)
      .arcDashAnimateTime(d => isFocus(d) ? 2400 : 0)
      .arcsData(showFlowLines ? flows : [])
      .htmlElementsData(showFlowLines && focus ? [
        { code: focus.fromCode, coord: focus.fromCoord, origin:true },
        { code: focus.toCode, coord: focus.toCoord, origin:false }
      ] : selected.flatMap(code => {
        const route = flows.find(a => a.fromCode === code || a.toCode === code);
        return route ? [{code, coord: route.fromCode === code ? route.fromCoord : route.toCoord}] : [];
      }));
    if (showFlowLines && flows.length) return arrows(g,flows,selected,focus);
  }, [flows, focus, showFlowLines, selected]);
  useEffect(() => {
    if (!focus || !showFlowLines) {
      const target = selected[0];
      const route = flows.find(a => a.fromCode===target || a.toCode===target);
      if (route) {
        const [lng,lat] = route.fromCode === target ? route.fromCoord : route.toCoord;
        globe.current?.pointOfView({ lat, lng }, 480);
      }
      return;
    }
    const [x,y] = focus.fromCoord;
    const [u,v] = focus.toCoord;
    const lng = x + (((u - x + 540) % 360) - 180) / 2;
    globe.current?.pointOfView({lat:(y+v)/2, lng, altitude:(host.current?.clientWidth ?? 600)<420?2.55:1.57}, 620);
  }, [focus, showFlowLines, resetToken, selected, flows]);
  useEffect(() => {
    values.current = new Map(activeValues.map(v => [v.adm0_a3.toUpperCase(), v]));
    map.current?.paint(values.current, selected);
  }, [geoJson, activeValues, selected]);
  return <div ref={host}
    data-arcs={showFlowLines ? flows.length : 0}
    data-reporters={new Set(flows.map(a => a.flowCode === "export" ? a.fromCode : a.toCode)).size}
    data-polar-endpoints={flows.filter(a => [a.fromCoord,a.toCoord].some(c => Math.abs(c[1]) >= 90)).length} className="relative w-full h-[370px] sm:h-[480px] overflow-hidden">
    {failed && <p>WebGL unavailable. Select 2D Map or Table.</p>}
  </div>;
}
