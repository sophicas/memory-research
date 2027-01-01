import { coveragePath, coverageProduct } from "../lib/coveragePath";
import type { GlobeCountryValue } from "./Globe3D";
import { Link } from "react-router-dom";
import { corridorPath } from "../lib/corridor";
import { CorridorHistory } from "./CorridorHistory";
import type { LeadingRoute } from "../types";
const currency = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  notation: "compact",
  maximumFractionDigits: 2,
});
const fmtUsd = (amount: number) => currency.format(amount);

type Direction = "import" | "export" | "internal";
const colors = {
  export: ["#00c7ae", "#70ffe0"],
  import: ["#ecad35", "#ffe094"],
  internal: ["#9985ed", "#e0d8ff"],
} as const;

// Paint the glowing chevron once per direction. Both
// projections then need just a rotated bitmap per visible arrow per frame.
const sprites = new Map<Direction, HTMLCanvasElement>();
function lightSprite(direction: Direction) {
  const cached = sprites.get(direction);
  if (cached) return cached;
  const [hue, rim] = colors[direction];
  const sprite = document.createElement("canvas");
  sprite.width = 84;
  sprite.height = 84;
  const brush = sprite.getContext("2d")!;
  brush.scale(3, 3);
  brush.translate(14, 14);

  const halo = brush.createRadialGradient(0, 0, 0, 0, 0, 13);
  halo.addColorStop(0, hue + "ee");
  halo.addColorStop(0.4, hue + "8a");
  halo.addColorStop(1, hue + "00");
  brush.fillStyle = halo;
  brush.fillRect(-13, -13, 26, 26);

  brush.lineCap = "round";
  brush.lineJoin = "round";
  brush.beginPath();
  brush.moveTo(-2.4, -3.3);
  brush.lineTo(3.6, 0);
  brush.lineTo(-2.4, 3.3);
  brush.shadowColor = hue;
  brush.shadowBlur = 8;
  brush.strokeStyle = rim;
  brush.lineWidth = 2;
  brush.stroke();
  brush.shadowColor = rim;
  brush.shadowBlur = 4;
  brush.strokeStyle = "#fff";
  brush.lineWidth = 0.95;
  brush.stroke();
  sprites.set(direction, sprite);
  return sprite;
}

export function directionMark(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  angle: number,
  direction: Direction,
  phase: number,
  focused: boolean,
  occupied: number[],
  crowded = false,
) {
  let opacity = Math.min(1, phase * 13, (1 - phase) * 13);
  const inner = crowded ? 32 ** 2 : 14 ** 2;
  const outer = crowded ? 48 ** 2 : 24 ** 2;
  for (let i = 0; i < occupied.length; i += 2) {
    const d = (x - occupied[i]) ** 2 + (y - occupied[i + 1]) ** 2;
    if (d < inner) return;
    if (d < outer) opacity = Math.min(opacity, (d - inner) / (outer - inner));
  }
  if (opacity < 0.03) return;
  if (opacity > 0.45) occupied.push(x, y);
  ctx.save();
  ctx.globalAlpha = opacity * (0.91 + 0.09 * Math.cos(phase * Math.PI * 8));
  ctx.translate(x, y);
  ctx.rotate(angle);
  const scale = focused ? 1.3 : crowded ? 0.84 : 1;
  ctx.scale(scale, scale);
  ctx.drawImage(lightSprite(direction), -14, -14, 28, 28);
  ctx.restore();
}

// Older cached payloads cannot distinguish an empty direction from reported zero.
export function hasDeclaration(row: GlobeCountryValue, flow: "export"|"import") {
  return row.flow_coverage ? Boolean(row.flow_coverage[flow]) : row[`${flow}_usd`] !== 0;
}

export type MapDetail = {
  name: string;
  code?: string;
  right: boolean;
  partnerOnly?: boolean;
  selected?: boolean;
  amount?: GlobeCountryValue;
  routeValue?: number;
  route?: LeadingRoute;
  reverse?: LeadingRoute;
  reverseName?: string;
  clickCountry?: string;
  onClose?: () => void;
};

export function MapDetails({
  features, countryRoutes, periodLabel, selected: selectionOrder,
  corridorQuery,
  detail,
  chinese,
  partner,
  onClose,
}: {
  features: ReadonlyMap<string,{name:string}>;
  countryRoutes: LeadingRoute[];
  periodLabel: string;
  selected: string[];
  corridorQuery: string;
  detail: MapDetail | null;
  chinese: boolean;
  partner: boolean;
  onClose?: () => void;
}) {
  if (!detail) return null;
  const { name, code, amount, routeValue, selected, partnerOnly } = detail;
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  return (
    <aside
      role={onClose ? "region" : "tooltip"}
      className={
        (onClose ? "pointer-events-auto w-[350px] max-w-[calc(100%-1.5rem)] max-h-[calc(100%-4rem)] overflow-y-auto overscroll-contain " : "pointer-events-none w-[270px] max-w-[72%] ") + "absolute z-10 top-3 rounded-md border border-white/20 bg-[#0b2034] px-3 py-2.5 text-[11px] text-[#c0d4e6] shadow-md tabular-nums " +
        (detail.right ? "right-3" : "left-3 mt-9")
      }
    >
      <div className="flex items-center gap-2">
        <div>
          {onClose && <div className="text-[9px] uppercase tracking-[0.12em] text-[#8de3f3]">{detail.route ? tr("Corridor breakdown", "贸易走廊明细") : tr("Country details","经济体明细")}</div>}
          <strong className="text-[13px] leading-4 text-white">{name}</strong>
        </div>
        {code && <span className="ml-auto font-mono text-[10px]">{code}</span>}
        {onClose && <button data-close-route={detail.route ? true : undefined} type="button" onClick={onClose} aria-label={detail.route ? tr("Close corridor details", "关闭走廊明细") : tr("Close country details","关闭经济体明细")} className="ml-auto min-h-11 min-w-11 rounded border border-white/25 text-lg text-white hover:bg-white/15">×</button>}
      </div>
      {onClose && code && !detail.route && <p className="mt-1 text-teal-200">{partner || partnerOnly
        ? tr("Partner declarations","贸易伙伴申报") : tr("Own declarations","本经济体申报")}</p>}
      <div className="my-1 flex justify-between items-baseline text-sm text-white font-medium">
        {amount
          ? fmtUsd(amount.total_usd)
          : detail.reverse && detail.route
            ? fmtUsd(detail.route.value_usd + detail.reverse.value_usd)
          : routeValue != null
            ? fmtUsd(routeValue)
            : tr("No reported value", "无申报数据")}
        {detail.reverse && detail.route && <span className="text-[10px] text-[#8de3f3]">{tr("Combined directional value", "双向合计金额")}</span>}
      </div>
      {onClose && detail.route && <CorridorHistory
        key={corridorQuery + detail.route.origin + detail.route.destination}
        selected={selectionOrder} query={corridorQuery} route={detail.route} chinese={chinese} />}
      {onClose && detail.route && <details className="mt-1 border-t border-white/15 pt-1">
        <summary className="cursor-pointer text-teal-200">{tr("Trade shares and reporting coverage","贸易占比与申报覆盖")}</summary>
        <RouteCoverage detail={detail} tr={tr} />
      </details>}
      {!onClose && <RouteCoverage detail={detail} tr={tr} />}
      {detail.clickCountry && <p className="text-teal-200 mt-1.5">{tr("Click to select", "点击选择")} · {detail.clickCountry}</p>}
      {amount && (
        <div className="border-t border-white/15 pt-1">
          {(["export","import"] as const).map(flow => {
            const observed = amount.flow_coverage?.[flow];
            const label = flow === "export"
              ? partner || partnerOnly ? tr("Exports to","出口至") : tr("Exports","出口")
              : partner || partnerOnly ? tr("Imports from","进口自") : tr("Imports","进口");
            return <div key={flow} className="my-1">
              <div className="flex justify-between">
                <span>{label}</span>
                <span>{hasDeclaration(amount,flow) ? fmtUsd(amount[`${flow}_usd`]) : "—"}</span>
              </div>
              {onClose && observed && <div className="text-[10px] text-[#9fb3c8]">
                {observed.first}{observed.last !== observed.first && " – "+observed.last}
                {" · "}{tr(`${observed.count} reported month${observed.count===1?"":"s"}`,`已申报 ${observed.count} 个月`)}
              </div>}
            </div>;
          })}
          {onClose && <p className="text-[10px] text-[#9fb3c8]">{amount.flow_coverage
            ? tr("Months with any declaration in scope. — means no report.","按所选范围内有申报的月份计。— 表示未申报。")
            : tr("Monthly coverage unavailable. — means zero or unreported.","暂无月度覆盖信息。— 表示零值或未申报。")}</p>}
        </div>
      )}
      {partnerOnly && (
        <div>{tr("Reported by trading partners", "贸易伙伴申报")}</div>
      )}
      {onClose && code && !detail.route && <CountryRoutes key={code} features={features} code={code} rows={countryRoutes}
        query={corridorQuery} period={periodLabel} chinese={chinese} />}
      {selected && !onClose && (
        <div className="mt-1 text-[#8de3f3]">{tr("Selected", "已选择")}</div>
      )}
    </aside>
  );
}

function RouteCoverage({detail,tr}: {detail: MapDetail; tr:(en:string,zh:string)=>string}) {
  return <>
      {detail.reverse && (
        <div className="border-t border-white/15 pt-1.5 mb-2">
          <div className="space-y-1">
            <p>{tr("Share of origin exports / destination imports","占出口方出口额 / 进口方进口额")}</p>
            {[detail.route!,detail.reverse].map(r=><div key={r.origin}>
              <div className="flex justify-between gap-2 font-semibold text-white">
                <span>{r.origin} → {r.destination}</span><span>{fmtUsd(r.value_usd)}</span>
              </div>
              <div className="flex justify-between gap-2"><span>{r.export_share}% / {r.import_share}%</span><span>{r.period_count} {tr("months","个月")}</span></div>
              <div className="flex justify-between gap-2 text-[#c0d4e6]">
                <span>{tr("Exporter / import fill","出口方 / 进口补充")}</span>
                <span>{fmtUsd(r.exporter_usd)} / {fmtUsd(r.mirror_usd)}</span>
              </div>
              <div className="text-[#9fb3c8]">{r.first_month} – {r.last_month}</div>
            </div>)}
          </div>
        </div>
      )}
      {detail.route && !detail.reverse && (
        <div className="border-t border-white/15 pt-1.5 space-y-1">
          <p>{tr("Share of covered trade", "占已覆盖贸易额的比例")}</p>
          <p className="text-teal-200">{detail.route.top_outgoing ? tr("Top export destination", "最大出口市场") : tr("Origin exports","出口方占比")} · {detail.route.export_share}%</p>
          <p className="text-yellow-200">{detail.route.top_incoming ? tr("Top import source", "最大进口来源") : tr("Destination imports","进口方占比")} · {detail.route.import_share}%</p>
          <div className="border-t border-white/15 pt-1.5">
            {detail.route.exporter_usd > 0 && <p className="flex justify-between gap-2"><span>{tr("Exporter reports", "出口方申报")}</span><span>{fmtUsd(detail.route.exporter_usd)}</span></p>}
            {detail.route.mirror_usd > 0 && <p className="flex justify-between gap-2"><span>{tr("Partner imports", "进口方补充")}</span><span>{fmtUsd(detail.route.mirror_usd)}</span></p>}
          </div>
          <p>{detail.route.first_month} – {detail.route.last_month}</p>
          <p>{tr(`${detail.route.period_count} month${detail.route.period_count === 1 ? "" : "s"} reported`,`已申报 ${detail.route.period_count} 个月`)}</p>
        </div>
      )}
  </>;
}

function CountryRoutes({features, code, rows, query, period, chinese}: {
  features: ReadonlyMap<string,{name:string}>;
  code: string; rows: LeadingRoute[]; query: string; period: string; chinese: boolean;
}) {
  const tr = (en:string, zh:string) => chinese ? zh : en;
  const scope = new URLSearchParams(query);
  const hs = coverageProduct(scope);
  // Use the entire directional network before the map applies line visibility
  // filters. Country shading may instead reflect raw declarations.
  return <section className="mt-2 border-t border-white/20 pt-2">
    <p className="text-teal-200">{tr("Covered routes","已覆盖路线")} · {period}</p>
    <p>{tr("Exports with import gap fills. Shares cover known routes only.",
      "出口申报优先，进口补缺。占比仅基于已知路线。")}</p>
    <div className="my-2 flex flex-wrap gap-x-3 text-teal-200">
      <p className="w-full">{tr("Full history · check missing months","完整历史 · 核查缺失月份")} · {hs}</p>
      {[true,false].map(inbound=>{
        const path=coveragePath(hs,inbound?undefined:code,inbound?code:undefined);
        return path && <Link key={String(inbound)} to={path} className="underline py-1">
          {inbound ? tr("Import gaps","进口缺失月份") : tr("Export gaps","出口缺失月份")}
        </Link>;
      })}
    </div>
    {[true,false].map(inbound => {
      const partners = rows.filter(r => (inbound ? r.destination : r.origin) === code && r.value_usd > 0)
        .sort((a,b)=>b.value_usd-a.value_usd);
      const total = partners.reduce((sum,r)=>sum+r.value_usd,0);
      const share = (n:number) => (100*n/total).toFixed(1)+"%";
      const top = (n:number) => share(partners.slice(0,n).reduce((sum,r)=>sum+r.value_usd,0));
      const hhi = Math.round(partners.reduce((sum,r)=>sum+(100*r.value_usd/total)**2,0));
      return <div key={String(inbound)} className="mt-2">
        <div className="flex justify-between font-medium text-white">
          <span>{inbound ? tr("Suppliers","供应来源") : tr("Export markets","出口市场")}</span>
          <span>{total ? fmtUsd(total) : "—"}</span>
        </div>
        {total > 0 && <>
          {partners.slice(0,3).map(r=>{
            const other = inbound ? r.origin : r.destination;
            return <Link key={other} className="flex items-center min-h-9 gap-2 text-teal-100 hover:underline"
              to={corridorPath(code,other,scope)}>
              <span className="flex-1">{features.get(other)?.name && features.get(other)?.name !== other ? features.get(other)?.name+" · " : ""}{other}</span>
              <span>{fmtUsd(r.value_usd)}</span><span>{share(r.value_usd)}</span>
            </Link>;
          })}
          <details><summary className="cursor-pointer py-1">{tr("Concentration and sources","集中度与来源")} · HHI {hhi}</summary>
            <p>{tr("Partners","贸易伙伴")} {partners.length} · {tr("Top 3","前三")} {top(3)} · {tr("Top 5","前五")} {top(5)}</p>
            <p>{tr("Import fills","进口补缺")} {share(partners.reduce((sum,r)=>sum+r.mirror_usd,0))}</p>
            <p>{tr("HHI sums squared partner percentages. Missing partners may raise it.",
              "HHI 为各伙伴百分比的平方和。缺少伙伴可能导致数值偏高。")}</p>
          </details>
        </>}
      </div>;
    })}
  </section>;
}
