import { useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useI18n } from "../i18n";
import { FinancialMatrix, labels, type Fact } from "./FinancialMatrix";
import { buildSeries, compareFiscal, fiscalStart, periodEnd, windowEnd } from "./companySeries";

const groups=[
  ["Memory","存储厂商",["Micron","SK hynix","Samsung Electronics","Sandisk","Kioxia","Nanya Technology","Winbond Electronics","Macronix"]],
  ["Cloud","云服务",["Amazon","Alphabet","Microsoft","Meta"]],
  ["Equipment","设备",["Applied Materials","KLA","Lam Research","ASML"]],
  ["Storage","存储设备",["Western Digital","Phison"]],
] as const;
const metrics=["Revenue","Gross margin","Operating margin","Capex","Capex / revenue","Inventory","Inventory days","Operating cash flow","FCF","R&D","Cash","Total debt"];
type Mode="peers"|"profile";
const selector="block mt-1 w-full min-w-0 rounded border border-slate-300 text-sm text-slate-900 p-2 bg-white";

export default function CompanyPreview({facts,mode}:{facts:Fact[];mode:Mode}){
  const {chinese}=useI18n();
  const t=(a:string,b:string)=>chinese?b:a;
  const [,setParams]=useSearchParams();
  const [group,setGroup]=useState(0);
  const [selected,choose]=useState("Micron");
  const [metric,pick]=useState("Revenue");
  const [annual,setAnnual]=useState(true);
  const [date,setDate]=useState("");
  const [length,setLength]=useState(8);
  const [focus,open]=useState<Fact>();
  const evidence=useRef<HTMLDivElement>(null);
  const {periods,get}=useMemo(()=>buildSeries(facts,annual),[facts,annual]);
  const names:string[]=groups[group]?[...groups[group][2]]:[...new Set(facts.map(r=>r.company))].sort();
  const company=names.includes(selected)?selected:names[0];
  const count=(slot:number)=>names.filter(name=>get(name,metric,slot).value!=null).length;
  const auto=windowEnd(periods,count,names.length);
  const last=periods.find(s=>get(company,metric,s).value!=null)??periods[0];
  const end=date?Number(date):(mode==="peers"?auto:last);
  const slots=Array.from({length},(_,i)=>end-length+i+1);
  const when=(s:number)=>annual?String(s):Math.floor(s/4)+" Q"+(s%4+1);
  const label=(m:string)=>chinese?labels[m]??m:m;
  const fmt=(n:number,m:string)=>n.toLocaleString(chinese?"zh-CN":"en-US",{notation:"compact",maximumFractionDigits:2})+
    (m.endsWith("margin")||m==="Capex / revenue"?"%":m==="Inventory days"?t(" days"," 天"):" USD");
  const reason=(s:string)=>s==="conflict"?t("Multiple records","多条记录"):s==="fx"?t("FX unavailable","缺少汇率"):t("No observation","暂无观测");
  function reset(){setDate("");open(undefined)}
  function show(row:Fact) {
    open(row);
    requestAnimationFrame(()=>evidence.current?.scrollIntoView({block:"start"}));
  }
  const peers=names.map(name=>({name,...get(name,metric,end)})).sort((a,b)=>
    a.value==null?b.value==null?0:1:b.value==null?-1:b.value-a.value);
  const max=Math.max(1,...peers.map(r=>Math.abs(r.value??0)));
  const signed=peers.some(r=>r.value!=null&&r.value<0);
  function trend(name:string,m:string){
    const points=slots.map(s=>get(name,m,s));
    const values=points.map(p=>p.value??0);
    const hi=Math.max(0,...values),lo=Math.min(0,...values),span=hi-lo||1;
    const baseline=lo===hi?5:-lo/span*90+5;
    return <div className="mt-3">
      <div className="flex items-stretch h-28 gap-1">
        {points.map(({row,value,reason:why},i)=>{
          const text=when(slots[i])+" · "+(value==null?reason(why):fmt(value,m)+" · "+row?.period);
          return <button key={slots[i]} type="button" title={text} aria-label={label(m)+" · "+text}
            disabled={value==null} onClick={()=>row&&show(row)}
            className="flex-1 relative bg-slate-50 hover:bg-slate-100 disabled:bg-white min-w-0">
            <span className="absolute inset-x-0 border-t border-slate-300" style={{bottom:baseline+"%"}}/>
            {value==null?<span className="text-slate-400">–</span>:
              <span className={"absolute inset-x-[10%] "+(value<0?"bg-orange-600":"bg-teal-700")}
                style={{bottom:baseline+Math.min(0,value)/span*90+"%",height:Math.abs(value)/span*90+"%",minHeight:2}}/>}
          </button>
        })}
      </div>
      <div className="flex justify-between text-xs mt-1 text-slate-600"><span>{when(slots[0])}</span><span>{when(end)}</span></div>
      <details className="mt-2 text-xs"><summary className="cursor-pointer text-teal-800">{t("Values and filings","数据与申报文件")}</summary>
        {points.map((p,i)=><button key={slots[i]} type="button" disabled={p.value==null} onClick={()=>p.row&&show(p.row)}
          className="flex flex-wrap w-full justify-between gap-1 py-2 border-b text-left enabled:underline">
          <span>{when(slots[i])} · {p.row?.period}</span><span>{p.value==null?reason(p.reason):fmt(p.value,m)}</span></button>)}
      </details>
    </div>
  }
  const signedNumber=(n:number)=>n.toLocaleString(chinese?"zh-CN":"en-US",
    {signDisplay:"exceptZero",maximumFractionDigits:1});
  const dates=(r:Fact)=>[fiscalStart(r),periodEnd(r)].filter(Boolean).join(" → ");
  function change(name:string,m:string){
    const now=get(name,m,end),before=get(name,m,end-(annual?1:4));
    const a=now.row,b=before.row;
    if(!a) return null;
    const sources=(records:Fact[])=>records.map((r,i)=>
      <button key={i} type="button" onClick={()=>show(r)}
        className="block text-left underline text-teal-800 py-1 break-words">
        {dates(r)} · {r.source} {r.filing}
      </button>);
    if(now.value==null) return <div className="text-xs font-normal">{sources(now.records)}</div>;
    const comparison=compareFiscal(now,before,annual);
    const pp=t(" pp"," 个百分点");
    if("reason" in comparison){
      const reasons={
        missing:t("No comparable prior value","缺少可比上年值"),
        scope:t("Source or scope changed","来源或口径变化"),
        period:t("Fiscal windows cannot be aligned","无法匹配财报区间"),
        base:t("Prior value is zero or negative","上年值为零或负数"),
        fx:t("Exchange rates cannot be verified","无法核实汇率")};
      return <div className="text-xs font-normal text-slate-600 mt-1">
        {t("YoY unavailable","暂无同比")} · {reasons[comparison.reason]}
        {before.records.length>0&&<details><summary className="cursor-pointer">{t("Compare filings","对照申报")}</summary>
          {sources([...now.records,...before.records])}</details>}
      </div>;
    }
    const {delta,unit,local,translation}=comparison;
    return <div className="text-sm text-slate-700 tabular-nums font-normal">
      {t("YoY","同比")} {signedNumber(delta)}{unit==="points"?pp:unit==="days"?t(" days"," 天"):"%"}
      {translation!=null&&local!=null&&<p className="text-xs mt-1">
        {a.unit} {signedNumber(local)}% · {t("FX effect","汇率影响")} {signedNumber(translation)}{pp}
      </p>}
      <details className="text-xs mt-1">
        <summary className="cursor-pointer text-teal-800">{t("How this changed","同比计算依据")}</summary>
        {translation!=null&&<p className="mt-1">{t(
          "Growth at the prior exchange rate plus the translation effect equals USD growth, before rounding. This measures conversion only.",
          "按上年汇率计算的增长率加上汇率折算影响，等于舍入前的美元增长率。该项仅反映货币折算。")}</p>}
        {(!a.scope||!b?.scope)&&<p>{t("Reporting scope unspecified.","披露口径未注明。")}</p>}
        {sources([...now.records,...before.records])}
      </details>
    </div>
  }
  const panel="min-w-0 border border-slate-200 bg-white p-4 rounded";
  const profileMetrics=[...new Set([metric,"Revenue","Gross margin","Capex / revenue","Inventory days","FCF","Operating cash flow"])].slice(0,6);
  return <section className="min-w-0 text-sm text-[#344e65] space-y-4">
    <header className="bg-[#08233a] text-white p-5 rounded flex flex-wrap gap-4 justify-between items-center">
      <div><Link to="/industry" className="text-teal-200 underline">{t("Industry","行业")}</Link> · {t("Preview","预览")}
        <h1 className="text-2xl font-editorial mt-1">{t("Company financials","公司财务")}</h1></div>
      <div className="flex flex-wrap gap-1">{(["peers","profile"] as const).map(m=>
        <button key={m} type="button" aria-pressed={m===mode} className="p-2 rounded aria-pressed:bg-white aria-pressed:text-slate-900"
          onClick={()=>{open(undefined);setParams({companies:m})}}>{m==="peers"?t("Peer comparison","同业比较"):t("Company profile","公司概览")}</button>)}</div>
    </header>
    <div className="grid grid-cols-2 lg:grid-cols-6 gap-3 text-xs">
      <label>{t("Group","组别")}<select className={selector} value={group} onChange={e=>{setGroup(+e.target.value);reset()}}>
        {groups.map(([en,zh],i)=><option key={en} value={i}>{t(en,zh)}</option>)}<option value={groups.length}>{t("All issuers","全部发行人")}</option>
      </select></label>
      <label>{t("Company","公司")}<select className={selector} value={company} onChange={e=>{choose(e.target.value);open(undefined)}}>
        {names.map(n=><option key={n}>{n}</option>)}</select></label>
      <label>{t("Metric","指标")}<select className={selector} value={metric} onChange={e=>{pick(e.target.value);open(undefined)}}>
        {metrics.map(m=><option key={m} value={m}>{label(m)}</option>)}</select></label>
      <label>{t("Frequency","频率")}<select className={selector} value={annual?"a":"q"} onChange={e=>{setAnnual(e.target.value==="a");reset()}}>
        <option value="a">{t("Annual","年度")}</option><option value="q">{t("Quarterly","季度")}</option></select></label>
      <label>{t("Period ending","截止期")}<select className={selector} value={date} onChange={e=>{setDate(e.target.value);open(undefined)}}>
        <option value="">{mode==="profile"?t("Latest","最近一期"):t("Best coverage","覆盖最全")}</option>
        {periods.map(s=><option key={s} value={s}>{when(s)}</option>)}</select></label>
      <label>{t("History","历史区间")}<select className={selector} value={length} onChange={e=>setLength(+e.target.value)}>
        {[4,8,12].map(n=><option key={n} value={n}>{n} {annual?t("years","年"):t("quarters","季度")}</option>)}</select></label>
    </div>
    {!periods.length?<p role="status">{t("No results for this frequency.","该频率下暂无结果。")}</p>:<>
    <p className="text-xs">{t("Grouped by calendar period of fiscal close. Reporting windows vary. Issuer totals can include non-memory businesses. Dashes indicate missing observations.",
      "按财报截止日所在的自然年或季度分组。各公司的报告区间可能不同，发行人总额可能包含非存储业务。横线表示缺少观测。")}</p>
    {mode==="peers"?<div className="grid gap-4 lg:grid-cols-[3fr_2fr] items-start">
      <div className={panel}>
        <h2 className="font-editorial text-xl text-slate-900">{label(metric)} · {when(end)}</h2>
        <p className="mb-3">{count(end)} / {names.length} {t("companies with comparable units","家公司有同单位数据")}</p>
        {peers.map(({name,value,row,reason:why,checked})=>
          <button type="button" key={name} aria-pressed={name===company} onClick={()=>{choose(name);open(undefined)}}
            className="block w-full text-left border-t p-2 hover:bg-slate-50 aria-pressed:bg-teal-50">
            <span className="flex justify-between flex-wrap gap-1"><strong>{name}</strong>
              <span className="tabular-nums">{value==null?reason(why):fmt(value,metric)}</span></span>
            {value!=null&&row&&<>
              <span className="block bg-slate-100 h-2 my-1 relative">
                <span className={"absolute h-full "+(value<0?"bg-orange-600":"bg-teal-700")}
                  style={{left:(signed?50+Math.min(0,value)/max*50:0)+"%",width:Math.abs(value)/max*(signed?50:100)+"%"}}/>
              </span>
              <small className="break-words">{dates(row)} · {row.source}{checked&&t(" · DART preferred over rounded release"," · 优先采用 DART，公告值经取整")}</small>
            </>}
          </button>)}
      </div>
      <div className={panel}>
        <h2 className="font-editorial text-xl text-slate-900">{company}</h2>
        <p>{label(metric)} · {when(slots[0])} – {when(end)}</p>
        <div className="mt-4 text-2xl text-slate-900 font-semibold">
          {peers.find(p=>p.name===company)?.value!=null ? fmt(get(company,metric,end).value!,metric) : reason(get(company,metric,end).reason)}
          {change(company,metric)}
        </div>
        {trend(company,metric)}
        <button type="button" className="mt-4 text-teal-800 underline" onClick={()=>{setDate(String(end));open(undefined);setParams({companies:"profile"})}}>
          {t("Explore company","查看公司详情")} →</button>
      </div>
    </div>:<>
      <h2 className="text-2xl text-slate-900 font-editorial">{company} · {when(end)}</h2>
      <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
        {profileMetrics.map(m=>{
          const {row,value,reason:why}=get(company,m,end);
          return <article className={panel} key={m}>
            <h3 className="font-semibold">{label(m)}</h3>
            <button type="button" disabled={value==null} onClick={()=>row&&show(row)}
              className="text-xl font-semibold text-slate-900 mt-1 enabled:underline">{value==null?reason(why):fmt(value,m)}</button>
            <p className="text-xs min-h-5">{value!=null&&row&&<>{row.period} · {row.source} · {row.calculated||row.derived?t("Calculated","计算值"):t("Reported","披露值")}</>}</p>
            {change(company,m)}
            {trend(company,m)}
          </article>
        })}
      </div>
    </>}
    {company==="Western Digital"&&<p className="text-amber-900">{t("Flash separated in February 2025. Verify historical filing scope before comparing years.","闪存业务于 2025 年 2 月分拆。跨年比较前请核实历史披露口径。")}</p>}
    <div ref={evidence} className="scroll-mt-24 min-w-0">
      {focus&&<><h2 className="font-semibold mb-2">{focus.company} · {label(focus.metric)} · {focus.period}</h2>
        <FinancialMatrix key={JSON.stringify([focus.company,focus.metric,focus.period,focus.source])} facts={facts} focus={focus} empty={t("No records","无记录")}/></>}
    </div>
    </>}
  </section>
}
