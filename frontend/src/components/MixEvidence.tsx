import { useState } from "react";
import { useI18n } from "../i18n";
import { identifiedTechnology, techZh } from "../lib/memoryTechnology";

export type Mix = {
  month: string;
  flow: string;
  source: string;
  label: string;
  native_code?: string;
  usd: number;
};

function totals(rows: Mix[]) {
  const sum = (items: Mix[]) => items.reduce((n,r)=>n+r.usd,0);
  const total = sum(rows);
  const identified = sum(rows.filter(r=>identifiedTechnology(r.label)));
  const share = (value:number) => total>0 ? (100*value/total).toFixed(1)+"%" : "—";
  return {total,identified,share,remaining:total-identified};
}

export function MixEvidence({rows,flow,active,months,names,provisional,fmt,periods,choose,periodName}:{
  rows:Mix[]; flow:string; active:string; months:string[]; names:Record<string,string>;
  periods:{key:string;included:string[]}[]; choose:(key:string)=>void; periodName:(key:string)=>string;
  provisional:string[]; fmt:(n:number)=>string;
}) {
  const {chinese}=useI18n();
  const t=(en:string,zh:string)=>chinese?zh:en;
  const [comparison,setComparison]=useState("");
  const selected = new Set(months);
  const available = new Map<string,Set<string>>();
  const bySource = new Map<string, Mix[]>();
  for (const row of rows) {
    if (row.flow!==flow) continue;
    if (!bySource.has(row.source)) {
      bySource.set(row.source,[]);
      available.set(row.source,new Set());
    }
    available.get(row.source)!.add(row.month);
    if (selected.has(row.month)) bySource.get(row.source)!.push(row);
  }
  const data=bySource.get(active) ?? [];
  const {total,identified,remaining,share}=totals(data);
  const codes=new Map<string,{code:string;label:string;usd:number;seen:Set<string>}>();
  for (const row of data) {
    const key=row.native_code+"|"+row.label;
    const group=codes.get(key) ?? {code:row.native_code??"—",label:row.label,usd:0,seen:new Set<string>()};
    group.seen.add(row.month);
    group.usd+=row.usd;
    codes.set(key,group);
  }
  const others=[...bySource.keys()].filter(source=>source!==active);
  const target=others.includes(comparison) ? comparison : "";
  const sources=[active,...(target?[target]:others)];
  const shared=(month:string)=>sources.every(source=>available.get(source)?.has(month));
  const common=others.length ? months.filter(shared) : [];
  const latest=others.length ? [...periods].reverse().find(p=>p.included.some(shared)) : undefined;
  const labels=["DRAM","SRAM","NAND","NOR","FLASH","UV EPROM","NON-FLASH EEPROM"];
  const table="w-full text-left whitespace-nowrap tabular-nums [&_td]:p-2 [&_th]:p-2 [&_th]:bg-slate-100 [&_tr]:border-b";
  return <div className="space-y-2 border-y border-slate-200 py-3 text-xs">
    <div className="flex flex-wrap gap-x-6 gap-y-1 tabular-nums">
      <span>{t("Technology identified","可识别技术")} <strong>{share(identified)} · ${fmt(identified)}</strong></span>
      <span>{t("Mixed or unspecified","混合或未细分")} <strong>{share(remaining)} · ${fmt(remaining)}</strong></span>
    </div>
    <p className="text-slate-600">{t(
      "Shares use the reported customs detail. DRAM, SRAM, NAND, NOR, Flash, UV EPROM and non-flash EEPROM identify a technology family. Mixed packages and unallocated codes stay in the remainder.",
      "占比按已申报的海关明细金额计算。DRAM、SRAM、NAND、NOR、闪存、紫外线可擦除 EPROM 和非闪存 EEPROM 计入可识别技术。混合封装和未分配编码归入其余金额。")}</p>
    <details>
      <summary className="cursor-pointer py-1 font-semibold">{t("Native customs codes","原始海关编码")} · {names[active]??active}</summary>
      <p className="my-1 text-slate-600">{active} · {months[0]} – {months.at(-1)} · ${fmt(total)}</p>
      <div className="max-h-64 overflow-auto" tabIndex={0}>
        <table className={table}>
          <thead><tr>{[t("Code","编码"),t("Classification","分类"),t("Months","月数"),"USD",t("Share","占比")].map(x=><th key={x}>{x}</th>)}</tr></thead>
          <tbody>{[...codes.entries()].sort(([,a],[,b])=>b.usd-a.usd).map(([key,r])=>
            <tr key={key}><td>{r.code}</td><td>{chinese?techZh[r.label]??r.label:r.label}</td>
              <td>{r.seen.size}/{months.length}</td><td>${fmt(r.usd)}</td><td>{share(r.usd)}</td></tr>)}</tbody>
        </table>
      </div>
      {data.some(r=>!r.native_code) && <p>{t("Some codes are unavailable in this version.","此版本缺少部分原始编码。")}</p>}
    </details>
    <details>
      <summary className="cursor-pointer py-1 font-semibold">{t("Compare sources over shared months","按共同月份比较来源")} · {common.length}/{months.length}</summary>
      {others.length>1 && <label className="my-2 flex flex-wrap items-center gap-2">
        {t("Compare with","对比来源")}
        <select value={target} className="max-w-full border border-slate-300 p-1" onChange={e=>setComparison(e.target.value)}>
          <option value="">{t("All other sources","全部其他来源")}</option>
          {others.map(source=><option key={source} value={source}>{names[source]??source}</option>)}
        </select>
      </label>}
      {!common.length && latest && <button type="button" className="my-1 py-1 text-teal-800 underline"
        onClick={()=>choose(latest.key)}>{t("Latest period with shared months","最近有共同月份的时段")} · {periodName(latest.key)}</button>}
      {bySource.size<2 || !common.length ? <p>{t("No shared months for this direction and period. Select another bar.","此流向和时段没有可比的共同月份。请选择其他图条。")}</p> : <>
        <p className="my-2">{t("Months included","纳入月份")} · {common.join(", ")}</p>
        <p className="text-slate-600">{t(
          "Each source has its own geography and customs definitions. Shares use only the listed months. Never add the source totals. A dash means no separate value or an undefined share.",
          "各来源的地域范围和海关定义不同。占比仅按所列月份计算。各来源金额不可相加。破折号表示未单列金额或无法计算占比。")}</p>
        {flow==="import" && sources.includes("trade_jp_estat") && common.some(m=>provisional.includes(m)) &&
          <p className="text-amber-900">{t("Includes provisional Japanese imports.","含日本进口暂定数据。")}</p>}
        <div className="overflow-auto" tabIndex={0}>
          <table className={table}>
            <thead><tr><th>{t("Source","来源")}</th><th>USD</th><th>{t("Identified","可识别")}</th>
              <th>{t("Remainder","其余")}</th>{labels.map(label=><th key={label}>{label==="FLASH"?t("Flash (unspecified)","未细分闪存"):label==="NON-FLASH EEPROM"?t("Non-flash EEPROM","非闪存 EEPROM"):label}</th>)}</tr></thead>
            <tbody>{sources.map(source=>{
              const matched=bySource.get(source)!.filter(r=>common.includes(r.month));
              const stats=totals(matched);
              return <tr key={source}><td>{names[source]??source}</td><td>${fmt(stats.total)}</td>
                <td>{stats.share(stats.identified)}</td><td>{stats.share(stats.remaining)}</td>
                {labels.map(label=>{
                  const subset=matched.filter(r=>r.label.toUpperCase()===label);
                  return <td key={label}>{subset.length?stats.share(totals(subset).total):"—"}</td>;
                })}</tr>;
            })}</tbody>
          </table>
        </div>
      </>}
    </details>
  </div>;
}
