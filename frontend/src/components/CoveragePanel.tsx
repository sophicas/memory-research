import { useSearchParams } from "react-router-dom";
import { ProvisionalImports } from "../components/ProvisionalImports";
import { useEffect, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, CheckCircle2, Download, Lock, Repeat2 } from "lucide-react";
import { useI18n } from "../i18n";
import { flagUrl } from "./MapFlags";

const products = [
  ["854232","Memory ICs","存储芯片"], ["852351","Solid-state storage","固态存储"],
  ["847330","Computer parts","计算机零部件"], ["848620","Semiconductor equipment","半导体设备"],
  ["848690","Equipment parts","设备零件"], ["847150","Processing units","处理单元"],
  ["847180","Other computer units","其他计算机单元"],
];
type Meta = {provisional_jp_imports?:string[]; hs6:string; restricted:boolean; history_vintage:string|null; national_vintage:string|null};
type Span = {first_seen:string|null; last_seen:string|null; observed_months:number};
type Summary = Meta & Span & {review_threshold_pct:number;codes:string[]; reporters:number; observed_pairs:number; possible_pairs:number;
  calendar:{start_month:string;end_month:string;months:number}};
type Route = Span & {origin:string; destination:string; exports:number; imports:number};
type Freshness = Span & {reporter:string; source_id:string; flow:string; internal_gaps:string[]; months_behind_calendar:number};
type Country = Span & {internal_gaps?:string[]; reporter:string; source_id:string; revision:string; flow:string; partners:number};
type Month = {month:string; exporter_usd:number|null; importer_usd:number|null;
  export_status:string; import_status:string; export_revision:string|null; import_revision:string|null;
  comparison:string; symmetric_pct:number|null; different_valuation:boolean|null;
  export_source:string|null; import_source:string|null; export_valuation:string|null; import_valuation:string|null};
type Page<T> = Meta & {rows:T[]; total:number};
const control="rounded-sm border border-slate-300 bg-white px-2 py-2 text-xs text-slate-900";
const table="w-full text-left text-xs whitespace-nowrap tabular-nums [&_th]:font-medium [&_th]:bg-slate-100 [&_th]:p-2 [&_td]:p-2 [&_tr]:border-b [&_tr]:border-slate-100";
const range = (r:Span) => r.first_seen ? r.first_seen+" – "+r.last_seen : "—";

function useReport<T>(path:string):{data?:T;error?:number} {
  const [result,setResult]=useState<{path:string;data?:T;error?:number}>();
  useEffect(()=>{
    if(!path) return;
    const controller=new AbortController();
    // Coalesce rapid origin/destination edits before starting the DuckDB query.
    const timer=window.setTimeout(()=>fetch("/api/coverage/"+path,{signal:controller.signal}).then(async response=>{
      if(!response.ok) throw response.status;
      const data:T=await response.json();
      if(!controller.signal.aborted) setResult({path,data});
    }).catch(error=>{if(!controller.signal.aborted) setResult({path,error:typeof error==="number"?error:500});}),
      path.startsWith("matrix?") ? 180 : 0);
    return ()=>{window.clearTimeout(timer);controller.abort();};
  },[path]);
  return path && result?.path===path ? result : {};
}

function save(name:string,report:unknown) {
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  link.download=name+".json";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}

export function CoveragePanel(){
  const {chinese}=useI18n();
  const t=(en:string,zh:string)=>chinese?zh:en;
  const [params,update]=useSearchParams();
  const hs=products.find(([code])=>code===params.get("hs6"))?.[0] ?? "854232";
  function setHs(code:string){
    const next=new URLSearchParams(params);
    next.set("hs6",code);
    next.delete("month");
    next.delete("offset");
    next.delete("pair");
    update(next,{replace:true});
  }
  const [retry,setRetry]=useState(0);
  const {data,error}=useReport<Summary>("summary?hs6="+hs+"&retry="+retry);
  return <section className="space-y-4 text-[#183651]">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div><h2 className="font-editorial text-xl">{t("Trade coverage","贸易数据覆盖")}</h2>
      <p className="mt-1 text-xs text-slate-600">{t("Coverage reflects loaded records. Missing months do not imply zero trade.",
        "覆盖情况仅反映已载入记录。缺少月份不代表零贸易。")}</p></div>
      <select aria-label={t("Coverage product","覆盖产品")} value={hs} className={control} onChange={e=>setHs(e.target.value)}>
        {products.map(p=><option key={p[0]} value={p[0]}>{p[0]} · {p[chinese?2:1]}</option>)}
      </select>
    </div>
    {error ? <div role="alert" className={error===404?"text-slate-600":"text-red-800"}>
      {error===404?t("No active history panel.","尚无已启用的历史数据。"):t("Coverage could not be loaded.","无法载入覆盖数据。")}
      <button className="ml-3 underline" onClick={()=>setRetry(n=>n+1)}>{t("Retry","重试")}</button></div> :
      data ? <Inventory key={hs} summary={data}/> : <p role="status">{t("Loading coverage…","正在载入覆盖数据…")}</p>}
  </section>;
}

function Inventory({summary:s}:{summary:Summary}){
  const {chinese}=useI18n();
  const t=(en:string,zh:string)=>chinese?zh:en;
  const [params,update]=useSearchParams();
  const code=(key:string)=>s.codes.find(c=>c===params.get(key)) ?? "";
  const origin=code("origin");
  const destination=code("destination")===origin?"":code("destination");
  const limit=[25,50,100,250,500].find(n=>String(n)===params.get("limit")) ?? 25;
  const sortMode:"observed"|"alpha"=params.get("sort")==="alpha"?"alpha":"observed";
  const activeOnly=params.get("active")==="1";
  const start=Number(params.get("offset"));
  const offset=Number.isInteger(start) && start>=0 && start<s.possible_pairs && start%limit===0 ? start : 0;
  const [a,b]=params.get("pair")?.split("-") ?? [];
  const selected=a!==b && s.codes.includes(a) && s.codes.includes(b) &&
    (!origin || origin===a) && (!destination || destination===b) ? {origin:a,destination:b} : null;
  function change(values:Record<string,string>){
    const next=new URLSearchParams(params);
    for(const [key,value] of Object.entries(values)) value ? next.set(key,value) : next.delete(key);
    update(next,{replace:true});
  }
  const focusGap = useRef(false);
  useEffect(()=>{
    if (focusGap.current) {
      focusGap.current=false;
      document.getElementById("reporter-gap-heading")?.focus();
    }
  },[params]);
  function investigate(row:Freshness,month:string) {
    focusGap.current=true;
    change({origin:row.flow==="export"?row.reporter:"",destination:row.flow==="import"?row.reporter:"",
      offset:"",pair:"",gaps:"1",month});
  }
  function filterPair(origin:string,destination:string){
    change({origin,destination,offset:"",pair:"",gaps:"",month:""});
  }
  const setSelected=(r:Pick<Route,"origin"|"destination">|null)=>change({pair:r?r.origin+"-"+r.destination:""});
  const [retry,setRetry]=useState(0);
  const names=new Intl.DisplayNames([chinese?"zh-CN":"en"],{type:"region"});
  const name=(code:string)=>names.of(code) || code;
  const economy=(code:string)=><span className="inline-flex items-center gap-1.5">
    <img className="w-4" src={flagUrl(code)} alt=""/>{name(code)} <span className="text-slate-500">{code}</span></span>;
  const query="hs6="+s.hs6+"&retry="+retry;
  const matrix=useReport<Page<Route>>("matrix?"+query+"&origin="+origin+"&destination="+destination+
    "&sort="+sortMode+"&active="+Number(activeOnly)+"&offset="+offset+"&limit="+limit);
  const countries=useReport<Page<Country> & {freshness?:Freshness[];calendar_end?:string}>("countries?"+query);
  const months=useReport<Page<Month>>(selected?"pair?"+query+"&origin="+selected.origin+"&destination="+selected.destination:"");
  const consistent=(r:Meta)=>r.history_vintage===s.history_vintage && r.national_vintage===s.national_vintage && r.hs6===s.hs6;
  const reports=[matrix.data,countries.data,months.data];
  const restricted=s.restricted || reports.some(r=>r?.restricted);
  const invalid=reports.some(r=>r && !consistent(r)) ||
    (countries.data?.calendar_end && countries.data.calendar_end!==s.calendar.end_month);
  const error=matrix.error||countries.error||months.error;
  const count=s.calendar.months;
  function filter(label:string,value:string,other:string,update:(v:string)=>void){
    return <EconomySearch label={label} value={value} codes={s.codes.filter(c=>c!==other)} name={name}
      onChange={update}/>;
  }
  const inScope=(r:Country|Freshness)=>
    (!origin&&!destination) || (origin===r.reporter&&r.flow==="export") || (destination===r.reporter&&r.flow==="import");
  const spans=countries.data?.rows.filter(inScope);
  const freshness=countries.data?.freshness?.filter(inScope).sort((a,b)=>
    b.months_behind_calendar-a.months_behind_calendar || b.internal_gaps.length-a.internal_gaps.length);
  const lagging=freshness?.filter(r=>r.months_behind_calendar>0).length;
  const gaps=freshness?.filter(r=>r.internal_gaps.length>0).length;
  const page=matrix.data;
  const displayedRows=page?.rows ?? [];
  const canPrev=offset>0;
  const canNext=offset+limit<(page?.total??0);
  const download=<Download size={14} aria-hidden="true"/>;
  return <>
    <ProvisionalImports months={s.provisional_jp_imports} />
    <div className="grid grid-cols-2 gap-px overflow-hidden rounded-sm border border-slate-200 bg-slate-200 lg:grid-cols-4">
      {[[t("Loaded calendar","已载入日历"),s.calendar.start_month+" – "+s.calendar.end_month],
        [t("Product observations","产品观测时段"),range(s)],
        [t("Reporting economies","报告经济体"),s.reporters+" / "+s.codes.length],
        [t("Directed pairs with records","有记录的单向组合"),s.observed_pairs.toLocaleString()+" / "+s.possible_pairs.toLocaleString()]]
        .map(([label,value])=><div key={label} className="bg-white p-3"><div className="text-xs text-slate-600">{label}</div>
          <strong className="mt-1 block text-sm tabular-nums">{value}</strong></div>)}
    </div>
    <div className="flex flex-wrap items-end gap-3">
      {filter(t("Origin","始发地"),origin,destination,v=>filterPair(v,destination))}
      {filter(t("Destination","目的地"),destination,origin,v=>filterPair(origin,v))}
      <button className={control} onClick={()=>{filterPair(destination,origin);}}>
        <Repeat2 size={15} className="inline mr-1" aria-hidden="true"/>{t("Reverse","反向")}</button>
      <button className={control} onClick={()=>{filterPair("","");}}>{t("Clear","清除")}</button>
    </div>
    {restricted && <p className="text-xs text-purple-800"><Lock size={14} className="inline" aria-hidden="true"/> {t("Restricted preview · downloads disabled","受限预览 · 禁止下载")}</p>}
    {invalid ? <p role="alert">{t("Data changed. Reload to compare one vintage.","数据版本已更改，请刷新后比较同一版本。")}</p> :
    error ? <p className="text-red-800 text-xs" role="alert">{t("Report unavailable.","报告不可用。")} <button className="underline" onClick={()=>setRetry(n=>n+1)}>{t("Retry","重试")}</button></p> : <>
    {freshness && freshness.length>0 && <details className="rounded-sm border border-slate-200 bg-white p-3 text-xs">
      <summary className="cursor-pointer font-semibold">
        {t("Source freshness","来源时效")} · {t(`${lagging} of ${freshness.length} series end before ${s.calendar.end_month}, ${gaps} have gaps`,
          `${freshness.length} 个序列中，${lagging} 个在 ${s.calendar.end_month} 前结束，${gaps} 个存在中间缺月`)}
      </summary>
      <p className="my-2 text-slate-600">{t(
        "Each row checks one reporter, source and direction across all partners. The lag counts months to the end of the loaded calendar. It cannot establish a publication delay. Gaps are months without declarations between the first and last records. Reported zeros count as observations.",
        "每行按报告方、来源和流向核查全部伙伴。滞后月数以已载入日历末月为基准，不能据此判断发布延迟。中间缺月指首末记录之间无申报的月份。申报零值计入观测。")}</p>
      <p className="mb-2 text-slate-600">{t("Coverage combines month presence across HS revisions. Values remain separate.",
        "跨 HS 版本仅合并月份覆盖情况，金额保持分列。")}</p>
      <div className="mb-2 flex flex-wrap gap-2">
        <span>{t("History","历史")} · {s.history_vintage??"—"}</span>
        <span>{t("National","各国来源")} · {s.national_vintage??"—"}</span>
        {!restricted && <button type="button" className="inline-flex min-h-[32px] items-center gap-1 rounded-sm px-1.5 py-1 text-teal-800 underline hover:bg-teal-50"
          onClick={()=>save(["sources",s.hs6,origin||"all",destination||"all"].join("-"),
            {summary:s,origin,destination,scope:"reporter_all_partners",freshness,revisions:spans})}>
          {download}{t("Download source coverage · JSON","下载来源覆盖 · JSON")}
        </button>}
      </div>
      <div className="max-h-72 overflow-auto"><table className={table}>
        <thead className="sticky top-0"><tr>{[t("Reporter","报告方"),t("Flow","流向"),t("Source","来源"),
          t("First – last","起止月份"),t("Reported months","申报月数"),t("Months behind","滞后月数"),t("Internal gaps","中间缺月")].map(x=><th key={x}>{x}</th>)}</tr></thead>
        <tbody>{freshness.map(r=><tr key={r.reporter+r.source_id+r.flow}>
          <td>{economy(r.reporter)}</td><td>{r.flow==="export"?t("Export","出口"):t("Import","进口")}</td>
          <td>{r.source_id}</td><td>{range(r)}</td><td>{r.observed_months}</td>
          <td className={r.months_behind_calendar?"font-semibold text-amber-900":""}>{r.months_behind_calendar}</td>
          <td>{r.internal_gaps.length ? <details><summary className="cursor-pointer text-teal-900 underline">
            {r.internal_gaps.length} · {t("Show months","查看月份")}</summary>
            <p className="mt-2 text-slate-600">{t("Check partner reports","核对伙伴方申报")}</p>
            <div className="max-w-60 flex flex-wrap gap-x-2">{r.internal_gaps.map(month=>
              <button key={month} className="py-2 text-teal-800 underline" onClick={()=>investigate(r,month)}>{month}</button>)}</div></details> : 0}</td>
        </tr>)}</tbody>
      </table></div>
    </details>}
    <details className="rounded-sm border border-slate-200 bg-white p-3 text-xs">
      <summary className="cursor-pointer font-semibold">{t("Reporter history by source and HS revision","按来源与 HS 版本查看报告方历史")}</summary>
      <p className="my-2 text-slate-600">{t("Ranges cover all partners of each reporter. Last seen is the latest loaded month, not a publication date.",
        "时段涵盖各报告方的所有伙伴，最后观测月份为最新载入月份，并非发布日期。")}</p>
      {!spans ? t("Loading…","正在载入…") : !spans.length ? t("No reporter records for this selection.","当前选择无报告方记录。") :
      <div className="max-h-72 overflow-auto"><table className={table}><thead><tr>
        {[t("Reporter","报告方"),t("Flow","流向"),t("Source","来源"),"HS",t("First – last","起止月份"),t("Months","月数"),t("Partners","伙伴数")].map(x=><th key={x}>{x}</th>)}
      </tr></thead><tbody>{spans.map((r,i)=><tr key={i}><td>{economy(r.reporter)}</td><td>{r.flow==="export"?t("Export","出口"):t("Import","进口")}</td>
        <td>{r.source_id}</td><td>{r.revision??"—"}</td><td>{range(r)}</td><td>{r.observed_months}</td><td>{r.partners}</td></tr>)}</tbody></table></div>}
    </details>
    {Boolean(origin)!==Boolean(destination) ?
      <ReporterGaps key={origin+"-"+destination} reporter={origin||destination} exporting={!!origin}
        summary={s} restricted={restricted} name={name}
        inspect={partner=>setSelected({origin:origin||partner,destination:destination||partner})}/> :
      !origin && <p className="text-xs text-slate-600">{t(
        "Choose just an origin or destination to check missing months against partner reports.",
        "仅选始发地或目的地，即可用伙伴方申报核对缺失月份。")}</p>}
    {selected && (months.data ? <PairMonths key={selected.origin+selected.destination} rows={months.data.rows} route={selected}
      restricted={restricted} summary={s} close={()=>setSelected(null)}/> : <p role="status">{t("Loading months…","正在载入月份…")}</p>)}
    <div className="flex items-center flex-wrap justify-between gap-2 text-xs">
      <h3 className="font-editorial text-lg">{t("Country-pair matrix","双边覆盖矩阵")}</h3>
      <div className="flex flex-wrap items-center gap-2">
        <label className="inline-flex items-center gap-1.5">
          <span className="text-slate-600">{t("Sort","排序")}</span>
          <select aria-label={t("Sort country-pair matrix","排序双边覆盖矩阵")} className={control} value={sortMode}
            onChange={e=>change({sort:e.target.value==="alpha"?"alpha":"",offset:"",pair:""})}>
            <option value="observed">{t("Observed months ↓","有记录月数 ↓")}</option>
            <option value="alpha">{t("Alphabetical","字母顺序")}</option>
          </select>
        </label>
        <label className="inline-flex min-h-[32px] items-center gap-1.5 rounded-sm border border-slate-300 bg-white px-2 py-1 cursor-pointer select-none">
          <input type="checkbox" checked={activeOnly}
            onChange={e=>change({active:e.target.checked?"1":"",offset:"",pair:""})}/>
          <span>{t("Active pairs only","仅显示有记录配对")}</span>
        </label>
        {page && !restricted && countries.data && <button type="button" className="inline-flex min-h-[32px] items-center gap-1 rounded-sm px-1.5 py-1 text-teal-800 underline hover:bg-teal-50"
          onClick={()=>save("coverage-"+s.hs6+"-"+offset,{summary:s,origin,destination,offset:offset,sort:sortMode,active_only:activeOnly,
            limit,total:page.total,rows:displayedRows,reporters:spans,freshness})}>
          {download}{t("Download this page · JSON","下载本页 · JSON")}</button>}
      </div>
    </div>
    <p className="text-xs text-slate-600">{t("Months with export and import reports can overlap. Missing counts months with neither report. Select a route to inspect both sides.",
      "出口与进口申报月份可能重叠。缺失月数指双方均无记录的月份。选择路线查看双方明细。")}</p>
    {page && <p className="text-xs text-slate-600" role="status">
      {activeOnly ? t("Active pairs only. ","仅显示有记录配对。") : ""}
      {sortMode==="observed"
        ? t("All matching pairs ranked by months with observations.","所有匹配配对按有记录月数降序排列。")
        : t("All matching pairs sorted alphabetically.","所有匹配配对按字母顺序排列。")}
    </p>}
    {!page ? <p role="status">{t("Loading routes…","正在载入路线…")}</p> : <>
      <div className="max-h-[480px] overflow-auto rounded-sm border border-slate-200 bg-white">
        <table className={table}><thead className="sticky top-0"><tr>
          {[t("Origin → Destination","始发地 → 目的地"),t("First – last","起止月份"),t("Direct","直接申报"),t("Mirror","镜像申报"),t("Observed","有记录"),t("Missing","缺失")].map(x=><th key={x}>{x}</th>)}
        </tr></thead><tbody>{displayedRows.length===0 ? <tr><td colSpan={6} className="p-4 text-center text-slate-600">
          {activeOnly
            ? t("No active pairs match these filters.","当前筛选条件下没有有记录的配对。")
            : t("No pairs match the current selection.","当前选择无匹配配对。")}
        </td></tr> : displayedRows.map(r=><tr key={r.origin+r.destination} className={selected?.origin===r.origin&&selected.destination===r.destination?"bg-teal-50":"hover:bg-slate-50"}>
          <td><button type="button" className="inline-flex min-h-[32px] items-center gap-2 py-1 text-teal-900 hover:underline" onClick={()=>setSelected(r)}>
            {economy(r.origin)}<ArrowRight size={14} aria-hidden="true"/>{economy(r.destination)}</button></td>
          <td>{range(r)}</td><td className="text-emerald-800">{r.exports}</td><td className="text-blue-800">{r.imports}</td>
          <td>{r.observed_months} / {count}</td><td className="text-amber-900">{count-r.observed_months}</td></tr>)}</tbody></table>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-3 text-xs">
        <label>{t("Rows","行数")} <select className={control} value={limit} onChange={e=>{change({limit:e.target.value,offset:"",pair:""});}}>
          {[25,50,100,250,500].map(n=><option key={n}>{n}</option>)}</select></label>
        <span>{displayedRows.length ? (offset+1).toLocaleString()+"–"+(offset+displayedRows.length).toLocaleString() : "0"} / {page.total.toLocaleString()}</span>
        {[-1,1].map(d=><button key={d} className={control+" disabled:opacity-50"} disabled={d<0?!canPrev:!canNext}
          onClick={()=>{
            change({offset:String(Math.max(0,offset+d*limit)),pair:""});
          }}>{d<0?t("Previous","上一页"):t("Next","下一页")}</button>)}
      </div>
    </>}
    </>}
  </>;
}

function EconomySearch({label,value,codes,name,onChange}:{
  label:string;value:string;codes:string[];name:(code:string)=>string;onChange:(code:string)=>void;
}){
  const {chinese}=useI18n();
  const [search,setSearch]=useState("");
  const [open,setOpen]=useState(false);
  const options=codes.filter(code=>(code+" "+name(code)).toLowerCase().includes(search.trim().toLowerCase()));
  function choose(code:string){setOpen(false);setSearch("");onChange(code);}
  return <div className="relative text-xs" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget)){setOpen(false);setSearch("");}}}>
    <label className="block">{label}
      <input className={control+" block mt-1 w-48"} type="search" placeholder={chinese?"全部经济体":"All economies"}
        value={open?search:value?value+" · "+name(value):""} onFocus={()=>setOpen(true)}
        onClick={()=>setOpen(true)} onChange={e=>{setSearch(e.target.value);setOpen(true);}}
        onKeyDown={e=>{
          if(e.key==="Escape"){setOpen(false);setSearch("");}
          if(e.key==="Enter"&&open){
            const exact=codes.find(c=>c===search.toUpperCase());
            if(exact || options.length===1) choose(exact??options[0]);
          }
        }}/>
    </label>
    {open && <div className="absolute z-20 mt-1 max-h-56 w-56 overflow-auto rounded-sm border bg-white shadow-lg">
      <button className="block w-full p-2 text-left hover:bg-slate-100" onClick={()=>choose("")}>{chinese?"全部经济体":"All economies"}</button>
      {options.map(c=><button key={c} className="flex w-full items-center gap-2 p-2 text-left hover:bg-slate-100" onClick={()=>choose(c)}>
        <img src={flagUrl(c)} className="w-4" alt=""/>{name(c)} · {c}</button>)}
      {!options.length && <p className="p-2">{chinese?"未找到匹配项":"No matches"}</p>}
    </div>}
  </div>;
}

function PairMonths({route,rows,summary,restricted,close}:{
  route:Pick<Route,"origin"|"destination">;rows:Month[];summary:Summary;restricted:boolean;close:()=>void;
}){
  const {chinese}=useI18n();
  const t=(en:string,zh:string)=>chinese?zh:en;
  const [onlyIssues,setOnlyIssues]=useState(false);
  const fmt=new Intl.NumberFormat(chinese?"zh-CN":"en-US",{style:"currency",currency:"USD",maximumFractionDigits:2});
  const threshold=summary.review_threshold_pct;
  const issues=rows.filter(r=>r.comparison!=="same_revision" || (r.symmetric_pct??0)>threshold);
  const both=rows.filter(r=>r.exporter_usd!==null && r.importer_usd!==null).length;
  const exporterOnly=rows.filter(r=>r.exporter_usd!==null && r.importer_usd===null).length;
  const importerOnly=rows.filter(r=>r.exporter_usd===null && r.importer_usd!==null).length;
  const heading=useRef<HTMLHeadingElement>(null);
  useEffect(()=>{heading.current?.focus();},[]);
  const pair=route.origin+" → "+route.destination;
  function declaration(r:Month,direct:boolean){
    const amount=direct?r.exporter_usd:r.importer_usd;
    const status=direct?r.export_status:r.import_status;
    const source=direct?r.export_source:r.import_source;
    const valuation=direct?r.export_valuation:r.import_valuation;
    const revision=direct?r.export_revision:r.import_revision;
    if(amount===null) return status==="partner_absent"
      ? <span className="text-amber-900">{t("Other partners only","仅有其他伙伴记录")}</span>
      : <span className="text-slate-600">{t("No reporter records","报告方无记录")}</span>;
    return <span className={direct?"text-emerald-800":"text-blue-800"}>
      <CheckCircle2 size={12} className="mr-1 inline" aria-hidden="true"/>{fmt.format(amount)}
      <span className="block text-[11px] text-slate-600">{[revision,source,valuation].filter(Boolean).join(" · ")}</span>
    </span>;
  }
  return <section className="rounded-sm border border-slate-300 bg-white p-3 text-xs">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h3 ref={heading} tabIndex={-1} className="scroll-mt-24 font-semibold">{pair} · {summary.hs6} · {t("Monthly evidence","月度证据")}</h3>
      <label><input type="checkbox" checked={onlyIssues} onChange={e=>setOnlyIssues(e.target.checked)}/> {t("Review only","仅看待核查")} ({issues.length})</label>
      {!restricted && <button className="text-teal-800 underline" onClick={()=>save("coverage-"+route.origin+"-"+route.destination+"-"+summary.hs6,{summary,route,rows})}>
        {t("Download all months · JSON","下载全部月份 · JSON")}</button>}
      <button className="underline" onClick={close}>{t("Close detail","关闭明细")}</button>
    </div>
    <dl className="my-3 grid grid-cols-2 gap-2 sm:grid-cols-4">
      {[[t("Both reported","双方申报"),both],[t("Exporter only","仅出口方申报"),exporterOnly],
        [t("Importer only","仅进口方申报"),importerOnly],[t("Neither reported","双方均无记录"),rows.length-both-exporterOnly-importerOnly]]
        .map(([title,value])=><div key={title} className="border-l-2 border-teal-600 pl-2">
          <dt>{title}</dt><dd className="font-semibold">{value} {t(value===1?"month":"months","个月")}</dd>
        </div>)}
    </dl>
    <p className="text-slate-600">{t("Counts cover all months, including reported zeros. Other partners only means the reporter filed for this product and direction elsewhere that month. An absent record alone cannot establish why it is missing.",
      "统计涵盖全部月份，含申报零值。“仅有其他伙伴记录”指该月同一报告方在相同产品和方向上仅对其他伙伴有申报。仅凭记录缺失无法确定原因。")}</p>
    <p className="my-2 text-slate-600">{t("Review includes missing reports, incompatible or unknown HS revisions and symmetric differences over {pct}. Valuation and timing may differ.",
      "核查范围包括申报缺失、HS 版本不一致或未知以及对称差异超过 {pct} 的月份。估值和申报时间可能不同。").replace("{pct}",threshold+"%")}</p>
    <div className="max-h-72 overflow-auto">
      <table className={table}><thead className="sticky top-0"><tr>
        <th>{t("Month","月份")}</th><th>{route.origin} {t("exports","出口申报")}</th>
        <th>{route.destination} {t("imports","进口申报")}</th><th>{t("Symmetric gap","对称差异")}</th>
      </tr></thead><tbody>{[...(onlyIssues?issues:rows)].reverse().map(r=><tr key={r.month}>
        <td>{r.month}</td><td>{declaration(r,true)}</td><td>{declaration(r,false)}</td>
        <td>{r.comparison==="incompatible_revision" || r.comparison==="unknown_revision" ?
          <span className="text-purple-800">{t("HS revision limits","HS 版本限制")}</span> :
          r.symmetric_pct===null ? "—" : <span>{r.symmetric_pct>threshold && <AlertTriangle aria-hidden="true" size={13} className="mr-1 inline text-amber-800"/>}{r.symmetric_pct.toFixed(1)}%</span>}
          {r.different_valuation && <span className="block text-slate-600">{t("Different valuations","估值口径不同")}</span>}
        </td></tr>)}</tbody></table>
      {onlyIssues && !issues.length && <p className="p-2">{t("No months flagged.","无待核查月份。")}</p>}
    </div>
  </section>;
}

type GapMonth = {month:string; partners:{
  reporter:string; usd:number; source_id:string; revision:string|null; valuation:string|null;
}[]};

function ReporterGaps({reporter,exporting,summary,restricted,name,inspect}:{
  reporter:string; exporting:boolean; summary:Summary; restricted:boolean;
  name:(code:string)=>string; inspect:(partner:string)=>void;
}){
  const {chinese}=useI18n();
  const t=(en:string,zh:string)=>chinese?zh:en;
  const [params,update]=useSearchParams();
  const open=params.get("gaps")==="1";
  const period=params.get("month") ?? "";
  function setPeriod(value:string){
    const next=new URLSearchParams(params);
    next.set("month",value);
    next.delete("pair");
    update(next,{replace:true});
  }
  const [retry,setRetry]=useState(0);
  const flow=exporting?"export":"import";
  const {data,error}=useReport<Page<GapMonth>>(open?
    "reporter-gaps?hs6="+summary.hs6+"&reporter="+reporter+"&flow="+flow+"&retry="+retry:"");
  const valid=data && data.history_vintage===summary.history_vintage &&
    data.national_vintage===summary.national_vintage && data.hs6===summary.hs6;
  const rows=valid ? data.rows : [];
  const positive=rows.filter(r=>r.partners.some(p=>p.usd>0));
  const current=rows.find(r=>r.month===period) ?? positive[0] ?? rows[0];
  const fmt=new Intl.NumberFormat(chinese?"zh-CN":"en-US",{style:"currency",currency:"USD"});
  return <details className="rounded-sm border border-slate-200 bg-white p-3 text-xs"
    open={open} onToggle={event=>{
      if (event.currentTarget.open===open) return;
      const next=new URLSearchParams(params);
      if(open) next.delete("gaps"); else next.set("gaps","1");
      update(next,{replace:true});
    }}>
    <summary id="reporter-gap-heading" className="scroll-mt-24 cursor-pointer font-semibold">{name(reporter)} · {exporting?
      t("Missing export months and partner imports","出口缺失月份与伙伴方进口申报"):
      t("Missing import months and partner exports","进口缺失月份与伙伴方出口申报")}</summary>
    {open && (error ? <button className="mt-2 underline" onClick={()=>setRetry(n=>n+1)}>{t("Retry","重试")}</button> :
      !data ? <p role="status">{t("Loading months…","正在载入月份…")}</p> :
      !valid ? <p role="alert">{t("Data changed. Reload to compare one vintage.","数据版本已更改，请刷新后比较同一版本。")}</p> :
      !current ? <p className="mt-3">{t("A declaration is present in every loaded month.","已载入的每个月均有申报。")}</p> :
      <div className="mt-3 space-y-3">
        <p className="text-slate-700">{t(
          `Across the loaded calendar, ${rows.length} months lack a declaration from ${reporter}. Partners reported positive trade in ${positive.length} of them. Missing records do not establish zero trade.`,
          `已载入时段中，${reporter} 有 ${rows.length} 个月缺少申报，其中 ${positive.length} 个月有伙伴方申报正值。无记录不代表贸易额为零。`)}</p>
        <div className="flex flex-wrap items-center gap-3">
          {period && current.month!==period && <p role="status">{t("The linked month is absent from this gap list. Showing an available month.","链接中的月份不在本次缺失清单内，已显示可用月份。")}</p>}
          <label>{t("Missing month","缺失月份")} <select className={control} value={current.month}
            onChange={e=>setPeriod(e.target.value)}>
            {rows.map(r=><option key={r.month} value={r.month}>{r.month} · {r.partners.length} {t("reports","条申报")}</option>)}
          </select></label>
          {!restricted && !data.restricted && <button className="text-teal-800 underline"
            onClick={()=>save("gaps-"+reporter+"-"+flow+"-"+summary.hs6,data)}>
            {t("Download gaps · JSON","下载缺失月份 · JSON")}</button>}
        </div>
        {!current.partners.length ? <p>{t("No partner report in the loaded sources.","已载入来源中无伙伴方申报。")}</p> :
          <div className="max-h-64 overflow-auto"><table className={table}>
            <thead><tr>{[t("Partner","伙伴方"),exporting?t("Imports from","进口自"):t("Exports to","出口至"),
              "USD",t("Source","来源"),t("Valuation","估值口径"),t("HS revision","HS 版本")].map(h=><th key={h}>{h}</th>)}</tr></thead>
            <tbody>{current.partners.map(p=><tr key={p.reporter}>
              <td><button className="text-teal-800 underline" onClick={()=>inspect(p.reporter)}>
                {name(p.reporter)} · {p.reporter}</button></td><td>{reporter}</td>
              <td>{fmt.format(p.usd)}{p.usd===0 && t(" (reported zero)","（申报零值）")}</td>
              <td>{p.source_id}</td><td>{p.valuation==="unspecified"?t("Unspecified","未注明"):p.valuation||"—"}</td>
              <td>{p.revision||"—"}</td></tr>)}</tbody>
          </table></div>}
      </div>)}
  </details>;
}
