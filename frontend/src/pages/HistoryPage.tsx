import { useEffect, useMemo, useState } from "react";
import { EChartBox } from "../components/EChartBox";
import { useI18n } from "../i18n";

type HistoryResponse = {
  vintage?: string;
  data_label?: string;
  scope?: { reporter_count?: number; first_month?: string; last_month?: string; source_count?: number };
  series: [string, string, number | null, number | null, number | null][];
  partners: [string, number | null, number | null][];
  sources?: { url: string; http_status?: number; retrieved?: string }[];
};

const REPORTERS = ["AT","BE","BG","CY","CZ","DE","DK","EE","ES","FI","FR","GR","HR","HU","IE","IT","LT","LU","LV","MT","NL","PL","PT","RO","SE","SI","SK"];
const PRODUCTS = { "854232":"Integrated circuits · processors / memory", "852351":"Solid-state storage media", "847330":"Computer parts and accessories" };
const names: Record<string,string> = { AT:"Austria",BE:"Belgium",BG:"Bulgaria",CY:"Cyprus",CZ:"Czechia",DE:"Germany",DK:"Denmark",EE:"Estonia",ES:"Spain",FI:"Finland",FR:"France",GR:"Greece",HR:"Croatia",HU:"Hungary",IE:"Ireland",IT:"Italy",LT:"Lithuania",LU:"Luxembourg",LV:"Latvia",MT:"Malta",NL:"Netherlands",PL:"Poland",PT:"Portugal",RO:"Romania",SE:"Sweden",SI:"Slovenia",SK:"Slovakia" };

export function HistoryPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => chinese ? zh : en;
  const [reporter,setReporter] = useState("NL");
  const [hs6,setHs6] = useState("854232");
  const [flow,setFlow] = useState("import");
  const [partner,setPartner] = useState("");
  const [data,setData] = useState<HistoryResponse | null>(null);
  const [error,setError] = useState("");
  useEffect(() => {
    const q = new URLSearchParams({reporter,hs6,flow});
    if (partner) q.set("partner",partner);
    fetch("/api/history?"+q).then(r => { if(!r.ok) throw new Error("HTTP "+r.status); return r.json(); }).then(setData).catch(e => setError(String(e)));
  }, [reporter,hs6,flow,partner]);
  const latest = data?.series?.[data.series.length-1];
  const prior = data?.series?.[data.series.length-13];
  const latestValue = latest?.[2] ?? null;
  const yoy = latestValue != null && prior?.[2] != null ? (latestValue / (prior[2] as number) - 1) * 100 : null;
  const chart = useMemo((): any => ({
    tooltip: { trigger: "axis" }, grid:{left:58,right:20,top:24,bottom:42},
    xAxis:{type:"category", data:(data?.series??[]).map(x=>x[0])}, yAxis:{type:"value",axisLabel:{formatter:(v:number)=>"$"+(v/1e6).toFixed(0)+"m"}},
    series:[{type:"line", smooth:true, showSymbol:false, data:(data?.series??[]).map(x=>x[2]), lineStyle:{color:"#2251ff",width:2}, areaStyle:{color:"rgba(34,81,255,.10)"}}],
  }),[data]);
  const partnerRows = (data?.partners??[]).slice(0,12);
  return <main className="mx-auto max-w-[1440px] px-5 py-8 lg:px-10">
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4 border-b border-[#dde2e8] pb-5">
      <div><p className="mb-2 text-[11px] font-semibold uppercase tracking-[.18em] text-[#2251ff]">{tr("Historical trade panel","历史贸易面板")}</p>
        <h1 className="font-editorial text-3xl text-[#051c2c]">{tr("A longer memory of the semiconductor chain","半导体链的长期记忆")}</h1>
        <p className="mt-2 max-w-3xl text-sm text-[#486581]">{tr("Monthly official Comext observations from 2017. Use the reporter as the anchor, then inspect every bilateral partner without treating Europe as a global proxy.","自 2017 年起的官方 Comext 月度观测。以报告国为锚点查看全部双边伙伴，不把欧洲当作全球代理。")}</p>
      </div>
      <span className="rounded-full border border-[#b8c7da] bg-white px-3 py-1 text-xs font-semibold text-[#486581]">{data?.data_label ?? "Loading"} · {data?.vintage ?? "—"}</span>
    </header>
    <section className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4">
      <label className="text-xs font-semibold uppercase tracking-wide text-[#64748b]">{tr("Reporter","报告国")}<select value={reporter} onChange={e=>setReporter(e.target.value)} className="mt-1 block w-full rounded border border-[#c2cbd6] bg-white p-2 text-sm normal-case text-[#132a42]">{REPORTERS.map(x=><option key={x} value={x}>{x} · {names[x]}</option>)}</select></label>
      <label className="text-xs font-semibold uppercase tracking-wide text-[#64748b]">{tr("Product","产品")}<select value={hs6} onChange={e=>setHs6(e.target.value)} className="mt-1 block w-full rounded border border-[#c2cbd6] bg-white p-2 text-sm normal-case text-[#132a42]">{Object.entries(PRODUCTS).map(([x,n])=><option key={x} value={x}>{x} · {n}</option>)}</select></label>
      <label className="text-xs font-semibold uppercase tracking-wide text-[#64748b]">{tr("Flow","方向")}<select value={flow} onChange={e=>setFlow(e.target.value)} className="mt-1 block w-full rounded border border-[#c2cbd6] bg-white p-2 text-sm normal-case text-[#132a42]"><option value="import">{tr("Imports","进口")}</option><option value="export">{tr("Exports","出口")}</option></select></label>
      <label className="text-xs font-semibold uppercase tracking-wide text-[#64748b]">{tr("Partner filter","伙伴筛选")}<input value={partner} onChange={e=>setPartner(e.target.value.toUpperCase())} placeholder={tr("All partners","全部伙伴")} className="mt-1 block w-full rounded border border-[#c2cbd6] bg-white p-2 text-sm normal-case text-[#132a42]"/></label>
    </section>
    {error && <div className="mb-4 rounded border border-[#efb8b8] bg-[#fff6f6] p-3 text-sm text-[#b42318]">{error}</div>}
    <section className="mb-5 grid gap-4 lg:grid-cols-[1.7fr_1fr]">
      <div className="rounded-lg border border-[#dde2e8] bg-white p-4 shadow-[0_2px_12px_rgba(5,28,44,.04)]"><div className="mb-1 flex items-center justify-between"><h2 className="text-sm font-semibold text-[#132a42]">{tr("Monthly value","月度金额")}</h2><span className="text-xs text-[#64748b]">{data?.scope?.first_month} → {data?.scope?.last_month}</span></div><EChartBox option={chart} height={320}/></div>
      <div className="rounded-lg border border-[#dde2e8] bg-white p-5"><p className="text-xs font-semibold uppercase tracking-wide text-[#64748b]">{tr("Latest signal","最新信号")}</p><p className="mt-2 text-3xl font-semibold tabular-nums text-[#051c2c]">{latestValue == null ? "—" : "$"+(latestValue/1e6).toFixed(1)+"m"}</p><p className="mt-1 text-sm text-[#486581]">{latest?.[0] ?? "—"} · {yoy == null ? tr("year-on-year unavailable","同比不可用") : (yoy>=0?"+":"")+yoy.toFixed(1)+"% "+tr("year on year","同比")}</p><div className="mt-6 border-t border-[#eef1f4] pt-4 text-xs leading-5 text-[#64748b]">{tr("Unit values use matched quantity observations only. Missing quantity remains a gap, never zero.","单位价值仅使用匹配数量观测。缺失数量保留为空，不填零。")}</div></div>
    </section>
    <section className="rounded-lg border border-[#dde2e8] bg-white p-5"><div className="mb-3 flex items-baseline justify-between"><h2 className="text-sm font-semibold text-[#132a42]">{tr("Partner ranking","伙伴排名")}</h2><span className="text-xs text-[#64748b]">{tr("Latest month and same month prior year","最新月份与上年同月")}</span></div><div className="overflow-x-auto"><table className="w-full min-w-[560px] text-left text-sm"><thead className="border-b border-[#dde2e8] text-[11px] uppercase tracking-wide text-[#64748b]"><tr><th className="py-2">Partner</th><th className="py-2 text-right">Latest</th><th className="py-2 text-right">Prior year</th><th className="py-2 text-right">Change</th></tr></thead><tbody>{partnerRows.map(([p,a,b])=><tr key={p} className="border-b border-[#eef1f4]"><td className="py-2 font-medium text-[#132a42]">{p}</td><td className="py-2 text-right tabular-nums">{a == null ? "—" : "$"+(a/1e6).toFixed(1)+"m"}</td><td className="py-2 text-right tabular-nums text-[#64748b]">{b == null ? "—" : "$"+(b/1e6).toFixed(1)+"m"}</td><td className="py-2 text-right tabular-nums">{a != null && b ? ((a/b-1)*100).toFixed(1)+"%" : "—"}</td></tr>)}</tbody></table></div></section>
    <p className="mt-4 text-xs text-[#64748b]">{tr("Source panel: Eurostat Comext ds-045409, paired VALUE_IN_EUROS and QUANTITY_IN_100KG. Coverage is separate from the promoted four-month Wave 1 snapshot.","来源面板：Eurostat Comext ds-045409，配对 VALUE_IN_EUROS 与 QUANTITY_IN_100KG。该覆盖与已推广的四个月 Wave 1 快照分开。")}</p>
  </main>;
}
