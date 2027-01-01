import { coveragePath, coverageProduct } from "../lib/coveragePath";
import { Link } from "react-router-dom";
import { corridorPath } from "../lib/corridor";
import { ZeroConflicts, type DeclarationPair } from "./ZeroConflicts";
import { ProvisionalImports } from "../components/ProvisionalImports";
import { memo, useMemo, useEffect, useState } from "react";
import countries from "i18n-iso-countries";
import { flagUrl } from "./MapFlags";
import type { LeadingRoute } from "../types";
const dollars = new Intl.NumberFormat("en-US", {style:"currency",currency:"USD",notation:"compact",maximumFractionDigits:2});

interface Observation extends DeclarationPair {
  source_id?: string;
  valuation?: string;
  revision?: string;
  value_usd: number;
}
interface History {
  vintage: string;
  previous?: {start:string; end:string; totals:Record<string,number>} | null;
  preview?: string;
  periods: string[];
  products?: string[];
  coverage?: {reporter:string; flow:string; hs6:string; source_id:string; revision:string;
    reporter_first:string; reporter_last:string; pair_first:string|null; pair_last:string|null;
    pair_months:number}[];
  rows: Observation[];
  memory_detail?: {source_id?:string; month:string; origin:string; code:string; label:string; usd:number}[];
  provisional_jp_imports?: string[];
  cn8_vintage?: string;
}
const products: Record<string, [string,string]> = {
  "854232": ["Memory ICs","存储芯片"],
  "852351": ["Solid-state storage","固态存储"],
  "847330": ["Computer parts","计算机零部件"],
};

interface CorridorProps {
  selected: string[]; standalone?: boolean; route: Pick<LeadingRoute,"origin"|"destination">; query: string; chinese: boolean;
}

type Pair = [number|null,number|null];

function groupByMonth<T extends {month:string}>(rows:T[]) {
  const groups = new Map<string,T[]>();
  for (const row of rows) {
    const group = groups.get(row.month);
    if (group) group.push(row);
    else groups.set(row.month, [row]);
  }
  return groups;
}

function summarize(data: History, origin: string) {
  const spans = data.coverage ?? [];
  const months = new Map<string,Pair>();
  const coverage = new Map<string,Set<string>>();
  const totals = new Map<string,[number|null,number|null]>();
  const revisions = new Map<string, Set<string>>();
  let exports = 0, imports = 0, matched = 0, excluded = 0;
  for (const row of data.rows) {

    const versions = revisions.get(row.month) ?? new Set<string>();
    versions.add(row.revision || "?");
    revisions.set(row.month, versions);
    const amounts = totals.get(row.hs6) ?? [null,null];
    const side = row.origin === origin ? 0 : 1;
    const values: Pair = months.get(row.month) ?? [null,null];
    values[side] = (values[side] ?? 0) + row.value_usd;
    months.set(row.month, values);
    const reported = coverage.get(row.month) ?? new Set<string>();
    reported.add(row.hs6 + side);
    coverage.set(row.month, reported);
    amounts[side] = (amounts[side] ?? 0) + row.value_usd;
    totals.set(row.hs6, amounts);
    if (row.exporter_usd !== null && row.importer_usd !== null) {
      if (!row.exporter_evidence?.revision || row.exporter_evidence.revision !== row.importer_evidence?.revision) {
        excluded++;
        continue;
      }
      exports += row.exporter_usd;
      imports += row.importer_usd;
      matched++;
    }
  }
  const expectedProducts = data.products?.length ?? new Set([...totals.keys(),...spans.map(r=>r.hs6)]).size;
  const peak = Math.max(1,...Array.from(months.values(), ([a,b])=>Math.max(a??0,b??0)));
  const step = 300/data.periods.length;
  const series = data.periods.map((period,i)=>{
    const [a,b] = months.get(period) ?? [null,null];
    const versions = revisions.get(period);
    const revision = versions?.size === 1 && !versions.has("?") ? [...versions][0] : null;
    const comparable = revision && a !== null && b !== null && coverage.get(period)?.size === expectedProducts*2;
    const net = comparable ? a-b : null;
    const gross = comparable ? a+b : null;
    return {period,a,b,net,gross,revision,x:(i+.5)*step};
  });
  const versions = [...new Set(data.rows.map(r=>r.revision || "?"))].sort();
  return {months, totals, revisions, exports, imports, matched, excluded, expectedProducts,
    peak, step, series, versions, byMonth: groupByMonth(data.rows),
    chipsByMonth: groupByMonth(data.memory_detail ?? [])};
}

// Hover moves the cursor without rebuilding hundreds of SVG elements.
const MonthlyMarks = memo(function MonthlyMarks({series, step, peak}:
  Pick<ReturnType<typeof summarize>, "series" | "step" | "peak">) {
  return <>
    {series.map(({period,x,a,b})=>{
      const width = Math.min(step*.81,34);
      const h = (v:number)=>v===0 ? 0 : Math.max(.8,42*v/peak);
      return <g key={period}>
        {a===0 && <circle cx={x} cy={44} r={Math.min(1.5,width/2)} fill="#3cc7b6"/>}
        {b===0 && <circle cx={x} cy={48} r={Math.min(1.5,width/2)} fill="#6099ee"/>}
        {a!==null && <rect x={x-width/2} width={width} y={46-h(a)} height={h(a)} fill="#3cc7b6"/>}
        {b!==null && <rect x={x-width/2} width={width} y={46} height={h(b)} fill="#6099ee"/>}
      </g>;
    })}
    {series.map(({period,x,net,revision},i)=>{
      if (net===null) return null;
      const prev = series[i-1], y = 46-42*net/peak;
      return <g key={period}>
        {prev?.net!=null && prev.revision===revision && <line x1={prev.x} y1={46-42*prev.net/peak} x2={x} y2={y} stroke="white" strokeWidth="1.6"/>}
        {(step>8 || (prev?.net==null && series[i+1]?.net==null)) &&
          <circle cx={x} cy={y} r={2} fill="white" stroke="#0b2034"/>}
      </g>;
    })}
  </>;
});

export function CorridorHistory(props: CorridorProps) {
  const [fullRange, setRange] = useState("");
  return <CorridorWindow key={fullRange} {...props} fullRange={fullRange} setRange={setRange} />;
}

function CorridorWindow({route, standalone, query, chinese, selected, fullRange, setRange}:
  CorridorProps & {fullRange:string; setRange:(value:string)=>void}) {
  const tr = (en:string, zh:string) => chinese ? zh : en;
  const [data,setData] = useState<History | null>(null);
  const [failed,setFailed] = useState(false);
  const [focus,setFocus] = useState("");
  const [whole,setWhole] = useState(false);
  const [detailRevision,setDetailRevision] = useState("");
  const [locked,setLocked] = useState(false);
  const endpoints = [route.origin,route.destination].sort();
  const origin = selected.find(code=>endpoints.includes(code)) ?? endpoints[0];
  const destination = endpoints.find(code=>code!==origin)!;
  const pair = route.origin + "-" + route.destination;
  const params = new URLSearchParams(query);
  if (fullRange) {
    const [first,last] = fullRange.split("/");
    params.set("date_from",first);
    params.set("date_to",last);
  }
  const requestQuery = params.toString();
  const restore = fullRange && <button type="button" className="text-teal-200 underline"
    onClick={()=>setRange("")}>{tr("Return to selected dates","返回所选时段")}</button>;
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/overview/history?" + requestQuery + "&corridor=" + pair, {signal:controller.signal})
      .then(async res => {
        if (!res.ok) throw Error();
        const result: History = await res.json();
        if (!Array.isArray(result.rows)) throw Error();
        setData(result);
      })
      .catch(() => { if (!controller.signal.aborted) setFailed(true); });
    return () => controller.abort();
  }, [pair,requestQuery]);

  const summary = useMemo(() => data ? summarize(data, origin) : null, [data, origin]);
  const options = useMemo(() => data?.periods.map(m=><option key={m}>{m}</option>), [data]);
  const names = useMemo(() => new Intl.DisplayNames([chinese?"zh-CN":"en"],{type:"region"}), [chinese]);
  if (failed) return <>{restore}<p>{tr("Monthly detail unavailable","暂无月度明细")}</p></>;
  if (!data || !summary) return <p>{tr("Loading monthly detail…","正在加载月度明细…")}</p>;
  const spans = data.coverage ?? [];
  const pairDates = spans.flatMap(r=>r.pair_first && r.pair_last ? [r.pair_first,r.pair_last] : []).sort();
  const first = pairDates[0], last = pairDates.at(-1);
  const outside = first && last && (data.periods[0] < first || data.periods.at(-1)! > last);
  const availability = <div className="space-y-1">
    <ProvisionalImports months={data.provisional_jp_imports} dark />
    {restore || (first && last && (first !== data.periods[0] || last !== data.periods.at(-1)) &&
      <button type="button" className="text-teal-200 underline" onClick={()=>setRange(first+"/"+last)}>
        {tr("Longest available history","最长可用历史")} · {first} – {last}
      </button>)}
    {outside && <p className="text-amber-200">{tr(
      "Part of this window falls outside the loaded pair history. Earlier or later trade is unknown.",
      "所选时段部分超出已载入的双边历史，区间外的贸易额未知。")}</p>}
    {spans.length > 0 && <details className="text-[11px] text-slate-200">
    <summary className="cursor-pointer text-teal-200">{tr("Observed history","已观测历史")} · {pairDates.length
      ? pairDates[0]+" – "+pairDates.at(-1) : tr("No pair records","无双边记录")}</summary>
    <p>{tr("Reporter ranges cover all partners. Gaps do not imply zero trade.",
      "报告方时段涵盖全部伙伴。缺失不代表零贸易。")}</p>
    <table className="w-full text-left text-[10px]">
      <thead><tr><th>{tr("Report","申报")}</th><th>{tr("Reporter range","报告方时段")}</th><th>{tr("Pair months","双边月数")}</th></tr></thead>
      <tbody>{spans.map(r=><tr key={[r.reporter,r.flow,r.hs6,r.source_id,r.revision].join("-")}>
        <td>{r.reporter} {r.flow==="export"?tr("Export","出口"):tr("Import","进口")} · {r.hs6}<br/>{r.revision} · {r.source_id.replace("trade_","")}</td>
        <td>{r.reporter_first} – {r.reporter_last}</td>
        <td>{r.pair_months}{r.pair_first && <><br/>{r.pair_first} – {r.pair_last}</>}</td>
      </tr>)}</tbody>
    </table>
  </details>}
  </div>;
  if (!data.rows.length) return <>{availability}<p>{tr("No records in this window. Trade is unknown.","当前时段无记录，贸易额未知。")}</p></>;
  const {months, totals, revisions, exports, imports, matched, excluded, expectedProducts,
    peak, step, series, versions, byMonth, chipsByMonth} = summary;
  const evidence = (code:string, period:string) => {
    const rows = (byMonth.get(period) ?? []).filter(r=>r.origin===code);
    if (!rows.length) return "—";
    const mirrors = rows.filter(r=>r.exporter_usd==null).length;
    const source = !mirrors ? tr("Direct","直接申报") : mirrors===rows.length ?
      tr("Mirror","镜像申报") : tr("Mixed","混合申报");
    return rows.length < expectedProducts ? source+" · "+tr("Partial","部分覆盖") : source;
  };
  const month = focus || Array.from(months.keys()).at(-1)!;
  const money = (v?:number|null) => v == null ? "—" : dollars.format(v);
  const current = series.find(p=>p.period===month)!;
  const signed = (v:number|null) => v===null ? "—" : (v>0 ? "+" : "")+money(v);
  const comparableCount = series.filter(p=>p.net!==null).length;
  const crossesBreak = versions.length > 1;
  const detailVersion = detailRevision || versions.at(-1)!;
  const periodNet = !crossesBreak && series.every(p=>p.net!==null) ? series.reduce((sum,p)=>sum+p.net!,0) : null;
  const gap = exports && !crossesBreak ? ((imports / exports - 1)*100).toFixed(1)+"%" : tr("Unavailable","暂无");
  const prior = data.previous;
  const displayed = new Map<string,Pair>();
  type Breakdown = {
    amounts: Pair;
    months: [Set<string>,Set<string>];
    codes: Map<string,Pair>;
  };
  const groups = new Map<string,Breakdown>();
  const add = (map:Map<string,Pair>,code:string,from:string,value:number)=>{
    const pair:Pair = map.get(code) ?? [null,null];
    const side = from===origin ? 0 : 1;
    pair[side] = (pair[side] ?? 0)+value;
    map.set(code,pair);
  };
  const detailKeys = new Set<string>();
  for (const r of whole ? data.rows : byMonth.get(month) ?? []) {
    if (whole && (r.revision || "?") !== detailVersion) continue;
    add(displayed,r.hs6,r.origin,r.value_usd);
    if (r.hs6==="854232") detailKeys.add(r.month+r.origin);
  }
  for (const r of whole ? data.memory_detail ?? [] : chipsByMonth.get(month) ?? []) {
    if (!detailKeys.has(r.month+r.origin)) continue;
    const label = r.label === "FLASH" ? "Flash" : r.label;
    let group = groups.get(label);
    if (!group) {
      group = {amounts:[null,null], months:[new Set(),new Set()], codes:new Map()};
      groups.set(label,group);
    }
    const side = r.origin === origin ? 0 : 1;
    group.amounts[side] = (group.amounts[side] ?? 0) + r.usd;
    group.months[side].add(r.month);
    const source = r.source_id === "trade_eurostat_comext" ? "EU CN8"
      : r.source_id === "trade_jp_estat" ? "JP MOF"
      : r.source_id === "trade_us_census" ? "US HTS/B"
      : r.source_id || (r.code.length===8 ? "EU CN8" : r.code.length===9 ? "JP MOF" : "US HTS/B");
    add(group.codes,source+" "+r.code,r.origin,r.usd);
  }
  function percentDifference({amounts:[a,b],months:[left,right]}:Breakdown) {
    if (a===null || b===null || a+b===0 || left.size!==right.size) return "—";
    for (const period of left) {
      const versions = revisions.get(period);
      if (!right.has(period) || versions?.size!==1 || versions.has("?")) return "—";
    }
    const delta = Math.round(2000*(a-b)/(a+b))/10;
    return (delta>0 ? "+" : "") + delta.toFixed(1) + "%";
  }
  const discrepancy = [0,1].some(side=>{
    const parent=displayed.get("854232")?.[side];
    const sum=Array.from(groups.values()).reduce((sum,row)=>sum+(row.amounts[side]??0),0);
    return parent!=null && Math.abs(sum-parent)>0.05;
  });
  const techZh:Record<string,string> = {"Flash":"闪存","FLASH":"闪存","Other RAM":"其他 RAM","Other ROM":"其他 ROM",
    "Unmounted memory":"未封装存储芯片","Other unmounted memory":"其他未封装存储芯片","Unspecified ICs":"未细分存储芯片","Unallocated (XX)":"未分配（XX）",
    "Multi-component ICs":"多元件集成电路","Multichip ICs":"多芯片集成电路","UV EPROM":"紫外线可擦除 EPROM",
    "Non-flash EEPROM":"非闪存 EEPROM","Other memory":"其他存储芯片"};
  function inspectMonth(x:number, el:HTMLElement) {
    const bounds=el.getBoundingClientRect();
    const index=Math.floor((x-bounds.left)/bounds.width*data!.periods.length);
    setFocus(data!.periods[Math.max(0,Math.min(data!.periods.length-1,index))]);
  }
  function country(code:string) {
    const iso = countries.alpha3ToAlpha2(code);
    if (!iso) return code;
    return <span className="inline-flex items-center gap-1">
      <img className="w-4" alt="" src={flagUrl(iso)}/>{names.of(iso)} ({code})
    </span>;
  }
  const forward = origin+" → "+destination;
  const reverse = destination+" → "+origin;
  const hs = coverageProduct(params);
  const audit = coveragePath(hs,origin,destination);
  return <section className="mt-1 space-y-1 border-t border-white/15 pt-1">
    <div className="flex justify-between">
      <h4 className="font-semibold text-white">{tr("Monthly corridor trend","走廊月度趋势")}</h4>
      <span>{tr("Net from","净额视角")} {origin}</span>
    </div>
    <div className="flex justify-between gap-1 flex-wrap text-[10px]">
      {country(origin)}{country(destination)}
    </div>
    {standalone && audit && <Link to={audit} className="block text-teal-200 underline py-1">
      {tr("Check full reporting history","核查完整申报历史")} · {hs} · {origin} → {destination}
    </Link>}
    {(!standalone || fullRange) && <Link className="inline-block text-teal-200 underline py-1"
      to={corridorPath(origin,destination,params)}>{tr("Open shareable corridor","打开可分享的贸易走廊")}</Link>}
    <ZeroConflicts rows={data.rows} chinese={chinese} inspect={period=>{
      setFocus(period); setWhole(false); setLocked(true);
    }}/>
    <div className="grid grid-cols-3 text-[11px]">
      <div className="text-[#5ce3cf]">↑ {forward}<br/><b>{money(current.a)}</b><br/><span>{evidence(origin,month)}</span></div>
      <div className="text-center text-[#91baff]">↓ {reverse}<br/><b>{money(current.b)}</b><br/><span>{evidence(destination,month)}</span></div>
      <div className="text-right text-white">{month} · {tr("Net","净额")}<br/><b>{signed(current.net)}</b></div>
    </div>
    <div role="slider" tabIndex={0} aria-label={tr("Inspect month","查看月份")}
      aria-valuemin={0} aria-valuemax={data.periods.length-1}
      aria-valuenow={data.periods.indexOf(month)} aria-valuetext={[month,forward,money(current.a),reverse,money(current.b),tr("Net","净出口"),signed(current.net)].join(" ")}
      onKeyDown={e=>{
        const index = data.periods.indexOf(month);
        const positions: Record<string,number> = {
          ArrowLeft:index-1, ArrowDown:index-1, ArrowRight:index+1, ArrowUp:index+1,
          PageDown:index-12, PageUp:index+12, Home:0, End:data.periods.length-1,
        };
        if (!Object.hasOwn(positions,e.key)) return;
        e.preventDefault();
        setFocus(data.periods[Math.max(0,Math.min(data.periods.length-1,positions[e.key]))]);
        setWhole(false);
        setLocked(true);
      }}
      className="cursor-crosshair touch-pan-y"
      onPointerMove={e=>{
        if (e.currentTarget.hasPointerCapture(e.pointerId) || (!locked && e.pointerType==="mouse")) {
          inspectMonth(e.clientX,e.currentTarget);
        }
      }}
      onPointerDown={e=>{
        if (!e.isPrimary || e.button!==0) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        inspectMonth(e.clientX,e.currentTarget);
        setWhole(false);
        setLocked(true);
      }}>
      <svg viewBox="0 0 300 92" className="w-full" aria-hidden="true">
        <rect x={current.x-step/2} width={step} height="92" fill="#fff" opacity=".09"/>
        <path d="M0 46H300" stroke="#adc7de" strokeOpacity=".6" strokeDasharray="3 2"/>
        <MonthlyMarks series={series} peak={peak} step={step}/>
        {current.net!==null && <circle cx={current.x} cy={46-42*current.net/peak}
          r={3.4} fill="white" stroke="#0b2034"/>}
      </svg>
    </div>
    <div className="flex justify-between"><span>{data.periods[0]}</span>
      <span className="text-white">━ {origin} {tr("net exports","净出口")} {signed(periodNet)}</span>
      <span>{data.periods.at(-1)}</span>
    </div>
    <div>{month} · {tr("Two-way total","双向总额")} {money(current.gross)}</div>
    <div className="flex justify-between gap-2 text-slate-200">
      <span>{tr("Comparable months","可比月份")} {comparableCount} / {series.length}</span>
      <span>{current.revision ?? (revisions.has(month) ? tr("Mixed or unknown HS revision","HS 版本不一致或未知") : "—")}</span>
    </div>
    {crossesBreak && <p className="text-amber-200">{tr(
      "HS revisions change in this window. Net exports are shown separately by revision.",
      "此时段跨越 HS 版本，净出口按版本分别显示。")}</p>}
    {availability}
    <div className="flex flex-wrap items-center gap-1 border-t border-white/15 pt-1">
      <b>{tr("Products","产品")}</b>
      <select aria-label={tr("Product month","产品月份")} value={whole?"all":month}
        className="ml-auto rounded border border-white/30 bg-[#0b2034] px-1 py-0.5 text-white"
        onChange={e=>{
          const value=e.target.value;
          setWhole(value==="all");
          if(value!=="all"){setFocus(value);setLocked(true)}
          else{setLocked(false)}
        }}>
        <option value="all">{tr("Full period","整个时段")}</option>
        {options}
      </select>
    </div>
    {whole && crossesBreak && <div className="flex flex-wrap items-center gap-1">
      <span>{tr("Totals by HS revision","按 HS 版本合计")}</span>
      {versions.map(version=><button type="button" key={version}
        className="rounded border border-white/30 px-1 aria-pressed:bg-teal-800"
        aria-pressed={version===detailVersion} onClick={()=>setDetailRevision(version)}>
        {version==="?" ? tr("Unknown","未知") : version}
      </button>)}
    </div>}
    <table aria-label={tr("Trade by product","按产品贸易额")} className="w-full text-right text-[10px]">
      <thead><tr><th className="text-left">HS6</th><th className="text-[#5ce3cf]">{forward}</th><th className="text-[#91baff]">{reverse}</th></tr></thead>
      <tbody>{Array.from(data.products ?? totals.keys(),code=><tr key={code}>
        <td className="text-left">{products[code]?.[chinese ? 1 : 0] ?? code}<br/>{code}</td>
        <td>{money(displayed.get(code)?.[0])}</td><td>{money(displayed.get(code)?.[1])}</td>
      </tr>)}</tbody>
    </table>
    {!displayed.size && <div>{tr("No reports for this month","本月无申报")}</div>}
    {groups.size>0 ? <details>
      <summary className="cursor-pointer text-teal-200">{tr("Memory ICs · customs detail","存储芯片 · 海关明细")}</summary>
      <p className="my-1 text-slate-300">{tr("Outbound USD to the other country","向对方出口的金额（美元）")}</p>
      <table aria-label={tr("Memory by type","按存储类型汇总")} className="w-full table-fixed text-right text-[10px] tabular-nums">
        <thead><tr className="border-b border-white/20">
          <th scope="col" className="w-[31%] text-left">{tr("Type","类型")}</th>
          <th scope="col" className="text-[#5ce3cf]">{origin}</th>
          <th scope="col" className="text-[#91baff]">{destination}</th>
          <th scope="col" className="w-[21%]">{tr("Diff. %","差异 %")}</th>
        </tr></thead>
        <tbody>{Array.from(groups,([label,group])=>{
          const [a,b]=group.amounts;
          return <tr key={label} className="border-b border-white/10">
            <th scope="row" className="py-1 text-left font-medium text-white [overflow-wrap:anywhere]">{chinese?techZh[label]??label:label}</th>
            <td>{money(a)}</td><td>{money(b)}</td>
            <td className={a!==null && b!==null && a!==b ? (a>b?"text-[#5ce3cf]":"text-[#91baff]") : ""}>{percentDifference(group)}</td>
          </tr>;
        })}</tbody>
      </table>
      <p className="mt-1 text-[10px] text-slate-300">
        {tr("Difference","差异")} = ({origin} − {destination}) ÷ {tr("average","两者均值")} × 100%.
        {" "}{tr("Compare matching months only. Missing values or a zero average give —.",
          "仅比较月份一致的金额。缺报或均值为零时显示 —。")}
      </p>
      {standalone && <details className="my-1">
        <summary className="cursor-pointer py-1 text-teal-200">{tr("Native customs codes","原始海关编码")}</summary>
        <table className="w-full text-right text-[10px]">
          <thead><tr><th className="text-left">{tr("Native code","原始编码")}</th><th>{origin}</th><th>{destination}</th></tr></thead>
          <tbody>{Array.from(groups,([label,group])=>Array.from(group.codes,([code,[a,b]])=>
            <tr key={label+code}>
              <td className="text-left [overflow-wrap:anywhere]">{chinese?techZh[label]??label:label} · {code}</td>
              <td className="whitespace-nowrap">{money(a)}</td><td className="whitespace-nowrap">{money(b)}</td>
            </tr>))}
          </tbody>
        </table>
      </details>}
      {discrepancy && <p>{tr("Detail differs from HS6. Coverage may be partial.","明细与 HS6 不符，覆盖可能不完整。")}</p>}
      <p>{tr("Included in HS6. HBM is not isolated.","已计入 HS6，无法单列 HBM。")}</p>
    </details> : displayed.has("854232") && <p className="text-[10px] text-slate-300/80 pt-1">
      {tr("No matching memory subcodes for this corridor.","该贸易走廊暂无匹配的存储芯片细分编码。")}
    </p>}
    {(current.net === null || Array.from(totals.keys()).some(code => displayed.get(code)?.[0] == null || displayed.get(code)?.[1] == null)) && (
      <div className="text-[10px] text-slate-300/75 pt-0.5">
        {tr("Net requires both directions for every selected product in the same HS revision. Missing reports are unknown.",
            "净额需所选各产品在同一 HS 版本下的双向数据齐全。缺失申报的金额未知。")}
      </div>
    )}
    <details>
      <summary className="cursor-pointer text-teal-200">
        {tr("Previous period","上一时段")} · {prior ? prior.start+" – "+prior.end : tr("Unavailable","暂无")}
      </summary>
      {prior ? [origin,destination].map(code=>{
        const before = prior.totals[code];
        if (before == null) return null;
        const now = data.rows.reduce((sum,row)=>sum+(row.origin===code ? row.value_usd : 0),0);
        const delta = before ? ((now-before)/before*100).toFixed(1)+"%" : "—";
        return <div key={code} className="flex justify-between">
          <span>{code===origin ? forward : reverse}</span>
          <span>{money(before)} → {money(now)}</span>
          <strong>{delta}</strong>
        </div>;
      }) : tr("Requires equal-length windows with continuous reporting for the same products, directions and sources.",
        "两个等长时段内需相同产品、方向和申报来源连续覆盖。")}
    </details>
    <details><summary className="cursor-pointer text-teal-200">{tr("Matched mirror gap","匹配申报差异")} · {gap}</summary>
      {crossesBreak && <p>{tr("No combined gap across HS revisions.","跨 HS 版本不计算合并差异。")}</p>}
      {excluded > 0 && <p>{excluded} {tr("pairs excluded for different or unknown HS revisions.","组申报因 HS 版本不一致或未知而排除。")}</p>}
      {matched} {tr("matched month, product and direction pairs. Import reports divided by export reports, minus one. Each direction counts once in the trend.","组月份、产品和方向匹配记录。进口申报额除以出口申报额再减一。趋势中每个方向仅计一次。")}
    </details>
    {!data.preview && <button type="button" className="text-teal-200 underline" onClick={()=>{
      const fields = ["month","hs6","origin","destination","exporter_usd","importer_usd","value_usd","source_id","valuation","revision"] as const;
      const lines = data.rows.map(row=>[data.vintage,data.periods[0],data.periods.at(-1),
        ...fields.map(field=>row[field]),row.exporter_usd==null?"mirror":"direct",row.importer_evidence?.publication_status,
        row.exporter_evidence?.source_id,row.exporter_evidence?.valuation,row.exporter_evidence?.revision,
        row.importer_evidence?.source_id,row.importer_evidence?.valuation,row.importer_evidence?.revision,row.zero_side].join(","));
      const csv = ["history_vintage,range_start,range_end,"+fields.join(",")+",evidence,import_publication_status,export_source,export_valuation,export_revision,import_source,import_valuation,import_revision,zero_side",...lines].join("\r\n");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([csv],{type:"text/csv"}));
      link.download = pair+"-"+data.vintage+".csv";
      link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),1000);
    }}>{tr("Download corridor CSV","下载走廊 CSV")}</button>}
    <div className="text-[10px]">{data.vintage} {data.preview && " · "+tr("Local preview","本地预览")+" "+data.preview}</div>
  </section>;
}
