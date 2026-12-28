import { useEffect, useState } from "react";
import { EChartBox } from "../components/EChartBox";
import { useI18n } from "../i18n";

type Source = { source: string; url: string; retrieved: string };
type ContextData = {
  vintage?: string;
  series: (Source & {code:string; title:string; unit:string; points:[string,number|null][]})[];
  financials: (Source & {company:string; metric:string; period:string; value:number; unit:string})[];
  policy: (Source & {title:string; date:string; link:string})[];
};

const labels: Record<string,string> = { PCU334413334413:"半导体生产者价格指数", IPG3344S:"半导体和电子元件产量",
  A34SNO:"计算机及电子产品新订单", CAPUTLG3344S:"半导体和电子元件产能利用率" };

export function IndustryPage() {
  const { chinese } = useI18n();
  const [data,setData] = useState<ContextData>();
  const [failed,setFailed] = useState(false);
  const [months,setMonths] = useState(36);
  useEffect(() => {
    fetch("/api/context").then(r => r.json()).then(setData).catch(() => setFailed(true));
  }, []);
  const tr = (en:string, zh:string) => chinese ? zh : en;
  if (!data) return <p>{failed ? tr("Context unavailable","暂无数据") : "…"}</p>;
  return <div className="space-y-5 text-[#132a42]">
    <div className="flex flex-wrap justify-between items-center gap-3">
      <div><h1 className="font-editorial text-2xl">{tr("Price & cycle proxies","价格与周期指标")}</h1>
        <p className="text-xs text-slate-600 mt-1">{tr("US industry indicators. No DRAM, NAND or HBM spot prices.","美国行业指标，不代表存储芯片现货价格。")} · REAL_PARTIAL · {data.vintage ?? "—"}</p>
      </div>
      <select className="border p-2 bg-white text-sm" value={months} aria-label="Period" onChange={e=>setMonths(Number(e.target.value))}>
        <option value={12}>12M</option><option value={36}>36M</option><option value={1200}>2017+</option>
      </select>
    </div>
    <div className="grid lg:grid-cols-2 gap-4">
      {data.series.map(s => {
        const pts = s.points.slice(-months);
        const latest = pts[pts.length-1];
        return <section key={s.code} className="p-4 min-w-0 border border-slate-200 bg-white">
          <div className="text-xs text-teal-700 uppercase tracking-wide">{s.code==="A34SNO" ? tr("Demand context","需求") :
            s.code==="CAPUTLG3344S" ? tr("Supply chain & capacity","供应链与产能") : tr("Cycle","周期")}</div>
          <h2 className="font-editorial text-lg mt-1">{chinese ? labels[s.code] : s.title}</h2>
          <p className="text-sm">{latest[0].slice(0,7)} · <strong>{latest[1]?.toLocaleString() ?? "—"}</strong> {s.unit}</p>
          <EChartBox height={210} option={{tooltip:{trigger:"axis",confine:true},grid:{top:20,left:56,right:18,bottom:32},
            xAxis:{type:"category",data:pts.map(p=>p[0].slice(0,7)),axisLabel:{hideOverlap:true}},
            yAxis:{type:"value",scale:true},series:[{type:"line",data:pts.map(p=>p[1]),showSymbol:false,
              color:"#0e7490",areaStyle:{opacity:0.075}}]}}/>
          <a className="text-[11px] text-blue-800 underline break-words" href={s.url}>FRED · {s.code} · {s.retrieved}</a>
        </section>;
      })}
    </div>
    <section className="p-4 border bg-white space-y-3 text-sm">
      <h2 className="font-editorial text-xl">{tr("Company financials & capital spending","企业财务与资本支出")}</h2>
      {data.financials.map(f=><div key={f.company+f.metric+f.period} className="flex flex-wrap gap-3 justify-between border-t pt-2">
        <strong>{f.company}</strong><span>{f.period} · {f.metric}</span><span>{f.value.toLocaleString()} {f.unit}</span>
        <a className="text-xs underline" href={f.url}>{f.source} · {f.retrieved}</a>
      </div>)}
      <p className="text-xs text-slate-500">{tr("Coverage depends on available filings. Missing disclosures are excluded.","仅展示已获取的公开财报。")}</p>
    </section>
    <section className="p-4 border bg-white space-y-3">
      <h2 className="font-editorial text-xl">{tr("Export controls · publication timeline","出口管制 · 发布时间线")}</h2>
      {!data.policy.length && <p className="text-sm">{tr("No verified BIS publications retrieved.","未获取可核实的美国工业与安全局公告。")}</p>}
      {data.policy.map(p=><p key={p.link} className="border-l-2 border-teal-600 pl-3 text-sm">
        <time>{p.date}</time> · <a href={p.link} className="underline">{p.title}</a></p>)}
    </section>
  </div>;
}
