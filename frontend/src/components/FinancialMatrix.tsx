import { downloadReport, evidenceUrl, filingUrl, secReport } from "./filingEvidence";
import { cycleMetrics, filingSide, flashIssuer, flashSeparation, sameFlowEvidence } from "./cycleMetrics";
import { Fragment, useMemo, useState } from "react";
import { useI18n } from "../i18n";

export type Fact = {
  usd?:number;
  fx?:{series:string;method:"average"|"close";rate:number;start:string;end:string;last:string;observations:number};
  company:string; metric:string; value:number|null; unit:string; source:string;
  period:string; basis:string; start?:string; filing?:string; scope?:string;
  context?:string; form?:string; concept?:string; calculated?:boolean;
  cumulative_inputs?:{start:string;period:string;filing:string;source_date?:string|null;form:string;value:number}[];
  input_filings?:string[];
  debt_inputs?:Record<string,number>; includes_finance_leases?:boolean;
  retained?:boolean;
  revisions?:{source_date?:string|null; retrieved:string; value:number}[];
  prior_filings?:{filing:string; form:string; source_date?:string; concept:string; value:number}[];
  source_date?:string; url?:string; derived?:boolean; opening?:Fact;
};

function FilingReference({row,id}:{row:Fact;id:string}) {
  const href=filingUrl(row,id);
  return href?<a className="underline" href={href} target="_blank" rel="noreferrer">{id}</a>:<>{id}</>;
}

function SourceLink({row}:{row:Fact}) {
  const href=evidenceUrl(row);
  return href?<a className="underline" href={href} target="_blank" rel="noreferrer">{row.source}</a>:<>{row.source}</>;
}

export const labels: Record<string,string> = {
  Revenue:"营收", "Gross profit":"毛利", "Gross margin":"毛利率",
  "Operating income":"营业利润", "Operating margin":"营业利润率", "Net income":"净利润",
  Capex:"资本开支", "Capex / revenue":"资本开支占营收比", Inventory:"存货",
  "Capex including intangibles":"资本开支（含无形资产）",
  "Cash flow after Capex including intangibles":"扣除含无形资产资本开支后的现金流",
  "Inventory growth":"期内存货增长率", "Inventory days":"存货周转天数", Cash:"现金", "Noncurrent long-term debt":"非流动长期债务", "Total debt":"债务总额",
  "Operating cash flow":"经营现金流", FCF:"自由现金流", "R&D":"研发支出",
  "Total assets":"总资产", "Total liabilities":"总负债", "Total equity":"权益总额",
  "Capex (overview)":"资本开支（概览）","Capex (cash flow)":"资本开支（现金流）",
};
const scopes:Record<string,string> = {
  "consolidated issuer results":"发行人合并业绩", "consolidated reported accounts":"合并报表",
  "monthly reported revenue":"月度申报营收",
};
const bases:Record<string,[string,string]> = {
  annual:["Annual","年度"], quarter:["Quarterly","季度"], month:["Monthly","月度"],
  ytd:["Year to date","年初至今"], instant:["Balance sheet date","资产负债表日"],
  overview_accrual:["Capex overview","资本开支概览"], cash_flow_investing:["Investing cash flows","投资现金流"],
};
export const basisOf=(f:Fact)=>f.metric==="Revenue (YTD)" ? "ytd" : f.basis==="quarterly" ? "quarter" : f.basis;
const names=(facts:Fact[])=>[...new Set(facts.map(f=>f.company))].sort();
const control="max-w-full border border-slate-300 px-2 py-1.5 text-xs";
const distinct=(rows:Fact[])=>new Set(rows.map(r=>JSON.stringify([r.start,r.unit,r.value]))).size>1;

export function groupFacts(facts:Fact[], all:Fact[]) {
  const groups=new Map<string,Fact[]>();
  for(const f of facts) {
    const key=JSON.stringify([f.company,f.source,f.scope,f.period]);
    if(!groups.has(key)) groups.set(key,[]);
    groups.get(key)!.push(f.metric==="Revenue (YTD)" ? {...f,metric:"Revenue"} : f);
  }
  const calculate=cycleMetrics(all);
  for(const group of groups.values()) {
    group.push(...calculate(group));
    // Never join across filings, scopes, currencies, or fiscal intervals.
    for(const [metric,margin] of [["Operating income","Operating margin"],["Gross profit","Gross margin"]]){
      if(group.some(f=>f.metric===margin)) continue;
      const numerator=group.filter(f=>f.metric===metric);
      const revenue=group.filter(f=>f.metric==="Revenue");
      if(distinct(numerator)||distinct(revenue)) continue;
      for(const n of numerator){
        const d=revenue.find(r=>r.unit===n.unit && r.start===n.start && r.filing===n.filing && sameFlowEvidence(r,n));
        if(n.filing && n.start && n.value!=null && d?.value!=null && d.value>0){
          group.push({...n,metric:margin,value:100*n.value/d.value,unit:"%",derived:true});
          break;
        }
      }
    }
  }
  return [...groups].sort(([,a],[,b])=>a[0].company.localeCompare(b[0].company) ||
    a[0].source.localeCompare(b[0].source) || b[0].period.localeCompare(a[0].period));
}

export function FinancialMatrix({facts,empty,focus}:{facts:Fact[];empty:string;focus?:Fact}) {
  const {chinese}=useI18n();
  const t=(en:string,zh:string)=>chinese?zh:en;
  const [basis,setBasis]=useState(focus?basisOf(focus):"annual");
  const [issuer,setIssuer]=useState(focus?.company??"");
  const [year,setYear]=useState(focus?.period.slice(0,4)??"latest");
  const [expanded,setExpanded]=useState(focus?JSON.stringify([focus.company,focus.source,focus.scope,focus.period]):"");
  const scoped=useMemo(()=>facts.filter(f=>basisOf(f)===basis && (!issuer||issuer===f.company)),[facts,basis,issuer]);
  const groups=useMemo(()=>groupFacts(scoped,facts),[scoped,facts]);
  const years=[...new Set(scoped.map(f=>f.period.slice(0,4)))].sort().reverse();
  const seen=new Set<string>();
  const visible=groups.filter(([,rows])=>{
    const f=rows[0];
    if(year!=="latest") return year==="all" || f.period.slice(0,4)===year;
    const key=JSON.stringify([f.company,f.source,f.scope]);
    if(seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  const report=secReport(visible.flatMap(([,rows])=>rows),window.location.hostname);
  const present=new Set(groups.flatMap(([,group])=>group.map(f=>f.metric)));
  const columns=[...new Set([...Object.keys(labels),...present])].filter(k=>present.has(k));
  const label=(k:string)=>chinese ? labels[k]??k : k;
  const format=(f:Fact,exact=false)=>f.value==null ? "—" :
    f.value.toLocaleString(chinese?"zh-CN":"en-US",{notation:exact||f.unit==="%"?"standard":"compact",
      maximumFractionDigits:exact?8:2})+" "+(f.unit==="days"?t("days","天"):f.unit);
  const display=(f:Fact)=>{
    if(f.value==null || ["USD","%","days"].includes(f.unit)) return format(f);
    if(f.usd==null && f.value!==0) return t("FX unavailable","汇率缺失");
    return format({...f,value:f.usd??0,unit:"USD"});
  };
  const reset=()=>{setYear("latest");setExpanded("");};
  return <section className="border border-[#dde2e8] bg-white rounded-sm p-5 space-y-3">
    <div className="flex flex-wrap items-center gap-2">
      <h2 className="font-editorial text-xl text-[#051c2c] mr-auto">{t("Company filings","公司财报")}</h2>
      <select className={control} aria-label={t("Reporting period","报告期")} value={basis}
        onChange={e=>{setBasis(e.target.value);reset();}}>
        {Object.entries(bases).map(([k,[en,zh]])=><option key={k} value={k}>{t(en,zh)}</option>)}
      </select>
      <select className={control} aria-label={t("Company","公司")} value={issuer}
        onChange={e=>{setIssuer(e.target.value);reset();}}>
        <option value="">{t("All companies","全部公司")}</option>
        {names(facts).map(c=><option key={c}>{c}</option>)}
      </select>
      <select className={control} aria-label={t("Period end year","报告期结束年份")} value={year}
        onChange={e=>{setYear(e.target.value);setExpanded("");}}>
        <option value="latest">{t("Latest by source","各来源最新一期")}</option>
        <option value="all">{t("Full history","全部历史")}</option>
        {years.map(y=><option key={y}>{y}</option>)}
      </select>
    </div>
    <p className="text-xs text-slate-600">{t(
      "Amounts in USD. Flows use average daily rates over the reporting period. Balances use the last available quote at period end. Open a row for original amounts and exchange rates.",
      "金额以美元显示。收入和支出按报告期日均汇率折算，资产负债按期末最后可用汇率折算。展开各行可查看原币金额及汇率。")}</p>
    {report&&<div className="flex flex-wrap items-center gap-2 text-xs">
      <button type="button" onClick={()=>downloadReport(report.csv)}
        className="rounded border border-teal-800 px-3 py-2 text-teal-900 hover:bg-teal-50">
        {t("Download SEC report","下载 SEC 报告")} · CSV ({report.count})
      </button>
      <span>{t("Personal research only. Includes cited SEC observations in the selected rows. Other sources are excluded.",
        "仅限个人研究。只导出所选行中附有申报链接的 SEC 记录，不含其他来源。")}</span>
    </div>}
    {visible.length ? <div className="max-h-[32rem] overflow-auto" tabIndex={0}>
      <table aria-label={t("Financial history","财务历史")} className="w-full whitespace-nowrap text-right text-xs tabular-nums">
        <thead className="sticky top-0 bg-slate-100 z-10"><tr>
          <th className="p-2 text-left">{t("Issuer and period","发行人与报告期")}</th>
          {columns.map(k=><th key={k} className="p-2">{label(k)}</th>)}
        </tr></thead>
        <tbody>{visible.map(([id,rows])=>{
          const f=rows[0];
          const scopeNote = !flashIssuer(f.company) ? null
            : f.period < flashSeparation ? t("Before separation","分拆前")
            : rows.some(row=>row.start && row.start < flashSeparation) ? t("Spans separation","跨分拆日")
            : rows.every(row=>!row.start) ? t("Check reporting scope","核对披露口径")
            : t("After separation","分拆后");
          const filingNote = f.company==="Western Digital" && f.period<flashSeparation
            ? rows.every(row=>filingSide(row)==="after") ? t("Filed after split","分拆后披露")
              : rows.every(row=>filingSide(row)==="before") ? t("Filed before split","分拆前披露")
              : t("Check filing scope","核对披露口径")
            : null;
          return <Fragment key={id}><tr className="border-t">
            <th className="text-left sticky left-0 bg-white font-normal"><button type="button" aria-expanded={expanded===id}
              className="p-2 text-left text-teal-900" onClick={()=>setExpanded(expanded===id?"":id)}>
              <span className="font-semibold underline">{f.company}</span> · {f.period}<br/>
              <span className="text-slate-600">{f.source}</span>
              {scopeNote && <span className="block text-xs text-amber-900">{scopeNote}{filingNote && <> · {filingNote}</>}</span>}
              {rows.every(r=>r.retained) && <span className="block text-xs text-amber-900">{t("Earlier snapshot","历史快照")}</span>}
            </button></th>
            {columns.map(k=>{
              const items=rows.filter(r=>r.metric===k);
              return <td key={k} className="p-2">{distinct(items)
                ? <span className="text-amber-900">{t("Review","待核查")}</span>
                : items.length ? <>{display(items[0])}{(items[0].cumulative_inputs || items[0].input_filings || items[0].debt_inputs) &&
                    <span className="block text-xs text-slate-600">{items[0].debt_inputs
                      ? items[0].includes_finance_leases ? t("Incl. finance leases","含融资租赁") : t("Excl. finance leases","不含融资租赁")
                      : t("Calculated","计算值")}</span>}</> : "—"}</td>;
            })}
          </tr>
          {expanded===id && <tr><td colSpan={columns.length+1} className="bg-slate-50 p-3 text-left">
            {scopeNote && <p className="mb-2 text-amber-900">{t(
              "Sandisk separated from Western Digital on 2025-02-21. Earlier Sandisk figures cover the flash business. Check whether Western Digital figures exclude discontinued operations before comparing. Inventory comparisons are omitted across the split or when the earlier Western Digital filings cannot be matched to the same side of the split.",
              "闪迪于 2025-02-21 从西部数据分拆。此前的闪迪数据涵盖闪存业务。比较前请核实西部数据是否剔除了终止经营业务。跨分拆日或无法确认西部数据历史文件均在分拆前或均在分拆后披露时，省略库存对比。")}</p>}
            <p className="mb-2">{f.scope ? chinese ? scopes[f.scope]??f.scope : f.scope : t("Scope unspecified","口径未注明")}</p>
            <table className="text-left [&_td]:p-1 [&_th]:p-1">
              <thead><tr>{[t("Metric","指标"),t("Original amount","原始金额"),t("Period","报告期"),t("Filing","文件编号"),
                t("Source date","来源日期"),t("Evidence","证据")].map(k=><th key={k}>{k}</th>)}</tr></thead>
              <tbody>{[...rows,...Array.from(new Set(rows.flatMap(r=>r.opening?[r.opening]:[])))].map((r,i)=><tr key={i}>
                <td>{i>=rows.length?t("Opening inventory","期初存货"):label(r.metric)} {r.derived||r.calculated||["FCF","Gross margin"].includes(r.metric) ? t("(calculated)","（计算）") : ""}</td>
                <td>{format(r,true)}
                  {r.fx && r.usd!=null && !r.derived && <div className="text-xs text-slate-600">
                    {format({...r,value:r.usd,unit:"USD"},true)} · {r.fx.rate.toPrecision(7)} USD/{r.unit}<br/>
                    {r.fx.method==="close"?t("Closing quote","期末汇率")+" "+r.fx.last:
                      t("Average","平均汇率")+" "+r.fx.start+" – "+r.fx.end+" ("+r.fx.observations+")"} · {" "}
                    <a className="underline" target="_blank" rel="noreferrer"
                      href={"https://fred.stlouisfed.org/series/"+encodeURIComponent(r.fx.series)}>Fed / FRED {r.fx.series}</a>
                  </div>}
                </td><td>{r.start && r.start+" – "}{r.period}</td>
                <td>{r.form} {r.filing||"—"}
                  {r.retained && <div>{t("Retained from an earlier snapshot","保留自历史快照")}</div>}
                  {!r.derived && !!r.revisions?.length && <details className="mt-1">
                    <summary className="cursor-pointer text-teal-900">{t("Earlier values","历史数值")} ({r.revisions.length})</summary>
                    {r.revisions.map((v,j)=><div key={j}>{v.source_date||"—"} · {format({...r,value:v.value},true)}
                      <div>{t("Retrieved","采集时间")} · {v.retrieved}</div>
                    </div>)}
                  </details>}
                  {r.metric.endsWith("including intangibles") && <div className="max-w-xs whitespace-normal">
                    {t("Lam combines capital expenditures and intangible assets. The remaining cash flow subtracts this combined amount from operating cash flow. Compare separately from equipment purchases.",
                       "泛林将资本开支与无形资产合并列示。剩余现金流为经营现金流减去该合计金额。请与单独的设备购置支出分开比较。")}
                  </div>}
                  {!r.derived && r.metric==="Capex" && r.concept==="PaymentsToAcquireProductiveAssets" && <div className="max-w-xs whitespace-normal">
                    {t("Gross cash purchases of property and equipment. Amazon’s own free cash flow deducts purchases net of sale proceeds and incentives.",
                       "购置物业及设备的现金支出总额。亚马逊披露的自由现金流按扣除出售所得与激励款后的购置净额计算。")}
                  </div>}
                  {!r.derived && r.context?.startsWith("Prior") && <div className="text-slate-600">
                    {t("Comparative figure","比较期数据")} · {r.context}
                  </div>}
                  {r.debt_inputs && <div className="max-w-xs whitespace-normal break-words">
                    <p>{t("Debt at carrying value. Noncurrent debt is already included.",
                      "按账面价值计算的债务总额，已包含非流动长期债务。")}</p>
                    {Object.entries(r.debt_inputs).map(([tag,value])=><div key={tag}>{tag} · {format({...r,value},true)}</div>)}
                  </div>}
                  {!r.derived && r.concept && <div className="text-slate-500">{r.concept}</div>}
                  {!r.derived && r.cumulative_inputs?.length===2 && <details className="mt-1">
                    <summary className="cursor-pointer text-teal-900">{t("Quarter calculation","单季计算")}</summary>
                    <p>{t("Cumulative amount less prior cumulative amount","本期累计值减去上期累计值")}</p>
                    {r.cumulative_inputs.map((v,j)=><div className="border-t py-1" key={v.filing}>
                      {j===1?"− ":""}{format({...r,value:v.value},true)} · {v.start} – {v.period}<br/>
                      {v.form} · <FilingReference row={r} id={v.filing}/> · {v.source_date||"—"}
                    </div>)}
                  </details>}
                  {!r.derived && r.input_filings && <div>{t("Input filings","计算所用申报")} · {r.input_filings.map((id,i)=><Fragment key={id}>{i>0&&" / "}<FilingReference row={r} id={id}/></Fragment>)}</div>}
                  {!r.derived && !!r.prior_filings?.length && <details className="mt-1">
                    <summary className="cursor-pointer text-teal-900">{t("Earlier filings","早期申报")} ({r.prior_filings.length})</summary>
                    <p className="max-w-sm whitespace-normal">{t(
                      "Same fiscal interval. A changed figure or accounting tag alone does not confirm a restatement.",
                      "同一财报期间。仅凭数值或会计标签变化无法确认财报重述。")}</p>
                    <ol>{r.prior_filings.map(v=><li key={v.filing} className="border-t py-1">
                      {v.source_date||"—"} · {v.form} · <FilingReference row={r} id={v.filing}/>
                      <div>{v.concept} · {format({...r,value:v.value},true)}</div>
                    </li>)}</ol>
                  </details>}
                </td><td>{r.source_date||"—"}</td>
                <td><SourceLink row={r}/></td>
              </tr>)}</tbody>
            </table>
          </td></tr>}
          </Fragment>;
        })}</tbody>
      </table>
    </div> : <p className="text-sm">{facts.length?t("No records for this selection.","当前选择暂无记录。"):empty}</p>}
    {columns.some(k=>["Inventory days","Inventory growth","Capex / revenue"].includes(k)) &&
      <p className="text-xs text-slate-600">{t(
        "Inventory growth compares closing with opening inventory for the selected fiscal period. Inventory days use their average × actual period days ÷ (revenue − gross profit). Capex is a share of same-period revenue. Expand a company to check the filings.",
        "存货增长率按所选财报期间的期末与期初存货计算。存货周转天数＝期初与期末存货均值 × 实际天数 ÷（营收 − 毛利）。资本开支占比以同期营收为分母。展开公司可查看财报依据。")}</p>}
    <p className="text-xs text-slate-600">{t(
      "Margins divide the corresponding profit by revenue. FCF is operating cash flow less capital expenditure. A dash means unavailable. Review flags different intervals, units or values. Western Digital and Sandisk are shown separately. Do not sum overlapping periods.",
      "利润率为相应利润除以营收。自由现金流为经营现金流减资本开支。破折号表示暂无数据，待核查表示期间、单位或数值有差异。西部数据与闪迪分别列示，重叠期间不可相加。")}</p>
  </section>;
}
