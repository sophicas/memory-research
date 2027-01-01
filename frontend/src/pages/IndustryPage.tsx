import { MixEvidence, type Mix } from "../components/MixEvidence";
import { ProvisionalImports } from "../components/ProvisionalImports";
import { useEffect, useState } from "react";
import { useI18n } from "../i18n";

type ProxyRow = {
  month: string;
  source: string;
  reporter: string;
  code: string;
  usd: number;
};
type Fact = {
  company: string;
  metric: string;
  value: number | null;
  period: string;
  basis: string;
  unit: string;
  url?: string;
  source: string;
};
type Series = {
  code: string;
  title: string;
  unit: string;
  frequency: string;
  points: [string, number | null][];
  url: string;
};
type EventRow = { date: string; title: string; link: string; source: string };
type Context = {
  series: Series[];
  financials: Fact[];
  policy: EventRow[];
  news?: EventRow[];
  hazards?: {
    date: string;
    cluster: string;
    value: number;
    metric: string;
    link: string;
    source: string;
  }[];
};
const palette = [
  "#123956",
  "#168982",
  "#4b88b6",
  "#d49442",
  "#8e77b4",
  "#637489",
  "#ac725f",
  "#547572",
  "#9bb2c4",
];
const metrics = [
  "Revenue",
  "Gross margin",
  "Capex",
  "Inventory",
  "Cash",
  "Noncurrent long-term debt",
  "FCF",
];
const zh = [
  "营收",
  "毛利率",
  "资本开支",
  "存货",
  "现金",
  "非流动长期债务",
  "自由现金流",
];
const seriesNames: Record<string, string> = {
  PCU334413334413: "半导体生产者价格指数",
  IPG3344S: "半导体与元件产量",
  A34SNO: "计算机与电子产品订单",
  CAPUTLG3344S: "半导体与元件产能利用率",
};
const sourceZh: Record<string, string> = {
  trade_eurostat_comext: "欧盟 · CN8",
  trade_us_census: "美国 · HTS / Schedule B",
  trade_jp_estat: "日本 · 财务省",
};
const sources: Record<string, string> = {
  trade_eurostat_comext: "EU · CN8",
  trade_us_census: "US · HTS / Schedule B",
  trade_jp_estat: "JP · MOF",
};
const card = "border border-[#dde2e8] bg-white rounded-sm p-5 space-y-4";
const heading = "font-editorial text-xl text-[#051c2c]";
const select =
  "border border-[#ccd6df] bg-white px-2 py-1.5 rounded-sm text-xs";
const safe = (link?: string) =>
  link?.startsWith("https://") ? link : undefined;

function Spark({ points }: { points: Series["points"] }) {
  const recent = points.slice(-24);
  const ys = recent.flatMap(([, v]) => (v == null ? [] : [v]));
  const min = Math.min(...ys),
    range = Math.max(...ys) - min || 1;
  return (
    <svg viewBox="0 0 230 44" className="w-full h-12" aria-hidden>
      {recent.map(([date, v], i) => {
        const prev = recent[i - 1];
        if (
          !prev ||
          v == null ||
          prev[1] == null ||
          Date.parse(date) - Date.parse(prev[0]) > 32 * 86400000
        )
          return null;
        return (
          <line
            key={date}
            x1={(i - 1) * 10}
            x2={i * 10}
            y1={40 - (36 * (prev[1] - min)) / range}
            y2={40 - (36 * (v - min)) / range}
            stroke="#168982"
            strokeWidth="2"
          />
        );
      })}
    </svg>
  );
}

export function IndustryPage() {
  const { chinese } = useI18n();
  const tr = (a: string, b: string) => (chinese ? b : a);
  const fmt = (v: number) =>
    v.toLocaleString(chinese ? "zh-CN" : "en-US", {
      maximumFractionDigits: 1,
      notation: "compact",
    });
  const [context, setContext] = useState<Context>();
  const [provisional, setProvisional] = useState<string[]>([]);
  const [mix, setMix] = useState<Mix[]>([]);
  const [proxies, setProxies] = useState<ProxyRow[]>([]);
  const [proxySource, setProxySource] = useState("");
  const [source, setSource] = useState("");
  const [vintages, setVintages] = useState<{ cn8?: string; national?: string }>(
    {},
  );
  const [mixRange, setMixRange] = useState(12);
  const [interval, setIntervalSize] = useState(1);
  const [scale, setScale] = useState("share");
  const [chosen, setChosen] = useState("");
  const [flow, setFlow] = useState("export");
  const [basis, setBasis] = useState("annual");
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    const load = async (url: string) => {
      const r = await fetch(url, { signal: controller.signal });
      if (!r.ok) throw Error(String(r.status));
      return r.json();
    };
    Promise.allSettled([
      load("/api/context").then(setContext),
      load("/api/industry/mix").then((data) => {
        setMix(data.rows);
        setProvisional(data.provisional_jp_imports || []);
        setVintages({ cn8: data.cn8_vintage, national: data.national_vintage });
        setProxies(data.proxies || []);
      }),
    ]).then((results) => {
      if (!controller.signal.aborted) {
        setError(results.some((r) => r.status === "rejected"));
        setLoading(false);
      }
    });
    return () => controller.abort();
  }, []);
  const empty = loading
    ? tr("Loading…", "加载中…")
    : tr(
        "No published observations in this dataset.",
        "当前数据集中暂无已发布的观测值。",
      );
  const scope = [...new Set(mix.map((r) => r.source))];
  const rows = mix.filter(
    (r) => r.source === (source || scope[0]) && r.flow === flow,
  );
  const byMonth = new Map<string, Mix[]>();
  for (const row of rows) {
    const group = byMonth.get(row.month) ?? [];
    group.push(row);
    byMonth.set(row.month, group);
  }
  const observed = [...byMonth.keys()].sort();
  const months: string[] = [];
  if (observed.length) {
    const cursor = new Date(observed[observed.length - 1] + "-01T00:00:00Z");
    while (!mixRange || months.length < mixRange) {
      const month = cursor.toISOString().slice(0, 7);
      if (month < observed[0]) break;
      months.unshift(month);
      cursor.setUTCMonth(cursor.getUTCMonth() - 1);
    }
  }
  const selectedVintage =
    (source || scope[0]) === "trade_eurostat_comext"
      ? vintages.cn8
      : vintages.national;
  const labels = ["DRAM", "NAND", "SRAM", "Flash", "Other"];
  for (const label of ["NOR","UV EPROM","Non-flash EEPROM"]) {
    if (rows.some(r=>r.label.toUpperCase()===label.toUpperCase())) labels.push(label);
  }
  if (rows.some(r => r.label === "Unallocated (XX)")) labels.push("Unallocated (XX)");
  const category = (label: string) =>
    labels.find((k) => k.toUpperCase() === label.toUpperCase()) ?? "Other";
  const display = (key: string) =>
    key === "Flash"
      ? tr("Flash · type unspecified", "闪存 · 类型未细分")
      : key === "Unallocated (XX)" ? tr("Unallocated (XX)", "未分配（XX）")
      : key === "Non-flash EEPROM" ? tr(key,"非闪存 EEPROM")
      : key === "UV EPROM" ? tr(key,"紫外线可擦除 EPROM")
      : key === "Other"
        ? tr("Other / unspecified", "其他或未细分")
        : key;
  // Bin the selected calendar, including months with no rows. Sum dollars
  // before calculating shares so large and small months are weighted correctly.
  type Bucket = { key:string; included:string[]; count:number; total:number; values:Map<string,number> };
  const buckets = new Map<string,Bucket>();
  for (const month of months) {
    const year = month.slice(0,4);
    const key = interval === 1 ? month : interval === 12 ? year
      : year+" Q"+Math.ceil(Number(month.slice(5))/3);
    const bucket:Bucket = buckets.get(key) ?? {key,included:[],count:0,total:0,values:new Map()};
    const records = byMonth.get(month);
    if (records) {
      bucket.count++;
      bucket.included.push(month);
      for (const r of records) {
        const label = category(r.label);
        bucket.values.set(label,(bucket.values.get(label) ?? 0)+r.usd);
        bucket.total += r.usd;
      }
    }
    buckets.set(key,bucket);
  }
  const periods = [...buckets.values()];
  const current = buckets.get(chosen) ?? periods.at(-1);
  const peak = Math.max(0,...periods.map(p=>p.total));
  const share = (value:number,total:number) => total>0 ? (100*value/total).toFixed(1)+"%" : "—";
  const coverage = (p:Bucket) => tr(`${p.count}/${interval} months`,`${p.count}/${interval} 个月`);
  // Use the same calendar breaks as the public Eurostat, US and Japan panels.
  const revision = (key:string) => key < "2012" ? "HS2007" : key < "2017" ? "HS2012" :
    key < "2022" ? "HS2017" : "HS2022";
  const periodName = (key:string) => chinese && interval===3 ? key.replace(" Q"," 年第 ")+" 季度" : key;
  const chartName = interval===1 ? tr("Monthly mix","月度结构") : interval===3
    ? tr("Quarterly mix","季度结构") : tr("Annual mix","年度结构");
  const monthly = (context?.series || []).filter(
    (s) => s.frequency === "monthly" && seriesNames[s.code],
  );
  const proxyKeys = [
    ...new Set(proxies.map((r) => r.reporter + " · " + r.source)),
  ].sort();
  const series = proxies.filter(
    (r) => r.reporter + " · " + r.source === (proxySource || proxyKeys[0]),
  );
  const facts = (context?.financials || []).filter(
    (f) =>
      (basis === "annual"
        ? f.basis === "annual"
        : basis === "month"
          ? f.basis === "month"
          : basis === "ytd"
            ? f.metric === "Revenue (YTD)"
            : ["quarter", "quarterly"].includes(f.basis)) &&
      (metrics.includes(f.metric) || f.metric === "Revenue (YTD)"),
  );
  const companies = [...new Set(facts.map((r) => r.company))].sort();
  const events = [
    ...(context?.policy || []),
    ...(context?.news || []),
    ...(context?.hazards || []).map((r) => ({
      ...r,
      title: r.cluster + " · " + r.value + " " + r.metric,
    })),
  ].sort((a, b) => b.date.localeCompare(a.date));
  return (
    <div className="space-y-5 text-sm text-[#344e65]">
      <header className="border-b border-[#ccd6df] pb-4">
        <h1 className="font-editorial text-[28px] text-[#051c2c]">
          {tr("Memory industry", "存储芯片行业")}
        </h1>
        <p>
          {tr(
            "Trade mix, monthly indicators and issuer disclosures",
            "贸易结构、月度指标与企业披露",
          )}
        </p>
      </header>
      {error && (
        <p role="alert">
          {tr("Some sources could not be loaded.", "部分数据源加载失败。")}
        </p>
      )}
      <section className={card}>
        <div className="flex flex-wrap items-center gap-2">
          <h2 className={heading + " mr-auto"}>
            {tr("Memory IC mix", "存储芯片贸易结构")} · HS 854232
          </h2>
          <select className={select} aria-label={tr("Group mix by","结构汇总频率")} value={interval}
            onChange={e=>{setIntervalSize(Number(e.target.value));setChosen("");}}>
            <option value={1}>{tr("Monthly","月度")}</option>
            <option value={3}>{tr("Quarterly","季度")}</option>
            <option value={12}>{tr("Annual","年度")}</option>
          </select>
          <select className={select} aria-label={tr("Mix scale","结构图刻度")} value={scale}
            onChange={e=>setScale(e.target.value)}>
            <option value="share">{tr("Share (%)","占比 (%)")}</option>
            <option value="usd">{tr("Value (USD)","金额（美元）")}</option>
          </select>
          <select
            className={select}
            aria-label={tr("Mix period", "结构统计时段")}
            value={mixRange}
            onChange={(e) => {setMixRange(Number(e.target.value));setChosen("");}}
          >
            {[12, 36, 60].map(n => <option key={n} value={n}>{tr(`Last ${n} months`, `最近 ${n} 个月`)}</option>)}
            <option value={0}>{tr("Full history", "全部历史")}</option>
          </select>
          {!!scope.length && (
            <select
              className={select}
              aria-label={tr("Source", "数据源")}
              value={source || scope[0]}
              onChange={(e) => {setSource(e.target.value);setChosen("");}}
            >
              {scope.map((k) => (
                <option key={k} value={k}>
                  {(chinese ? sourceZh : sources)[k] || k}
                </option>
              ))}
            </select>
          )}
          <select
            className={select}
            aria-label={tr("Flow", "流向")}
            value={flow}
            onChange={(e) => {setFlow(e.target.value);setChosen("");}}
          >
            <option value="export">{tr("Exports", "出口")}</option>
            <option value="import">{tr("Imports", "进口")}</option>
          </select>
        </div>
        {current ? (
          <div className="space-y-2">
            <div className="flex flex-wrap justify-between text-xs text-slate-500">
              <span>
                {scale==="share" ? tr("Share of reported value","已申报金额占比") : tr("Reported value","已申报金额")}
                {" · "}{periodName(current.key)} · ${fmt(current.total)}
                {interval>1 && " · "+coverage(current)}
                {" · "}{revision(current.key)}
              </span>
              <span>
                {tr("Vintage", "数据版本")} · {selectedVintage || "—"}
              </span>
            </div>
            {flow === "import" && (source || scope[0]) === "trade_jp_estat" && (
              <ProvisionalImports months={provisional.filter(m => months.includes(m))} />
            )}
            <div className={`grid grid-cols-2 gap-3 text-xs ${labels.length >= 7 ? "sm:grid-cols-4 lg:grid-cols-5" : labels.length === 6 ? "sm:grid-cols-6" : "sm:grid-cols-5"}`}>
              {labels.map((l, i) => (
                <span key={l}>
                  <i
                    className="inline-block w-3 h-3 mr-1"
                    style={{ background: palette[i] }}
                  />
                  {display(l)}
                  <strong className="block text-lg tabular-nums text-[#051c2c]">
                    {!current.values.has(l) ? "—" : scale==="share"
                      ? share(current.values.get(l)!,current.total) : "$"+fmt(current.values.get(l)!)}
                  </strong>
                </span>
              ))}
            </div>
            <MixEvidence rows={mix} flow={flow} active={source || scope[0]} months={current.included}
              names={chinese ? sourceZh : sources} provisional={provisional} fmt={fmt}
              periods={periods} choose={setChosen} periodName={periodName}/>
            {labels.includes("Unallocated (XX)") && (
              <p className="text-xs text-slate-600">{tr(
                "Eurostat 854232XX reports memory trade without a subtype. Its value is already included in HS 854232.",
                "欧盟统计局编码 854232XX 表示未分配至具体类型的存储芯片贸易，金额已计入 HS 854232。",
              )}</p>
            )}
            <div className="flex flex-wrap justify-between gap-2 text-xs text-slate-600">
              <span>{months[0]} – {months[months.length - 1]}</span>
              <span>{tr("Months reported", "已申报月份")} · {months.filter(m => byMonth.has(m)).length}/{months.length}</span>
            </div>
            {(source || scope[0]) === "trade_eurostat_comext" && months[0] < "2017-01" && (
              <p className="text-xs text-slate-600">{tr(
                "Multichip ICs moved from CN 85423210 to 85423219 in 2017. Multi-component ICs have a separate code, 85423211. Both appear under Other.",
                "2017 年，多芯片集成电路编码由 CN 85423210 改为 85423219，多元件集成电路另列为 85423211。两类均归入其他或未细分。",
              )}</p>
            )}
            <p className="text-xs text-slate-600">{tr(
              "Select a bar to inspect a period. Shares use reported USD totals. A dash means no reported category or an undefined share.",
              "选择图条查看对应时段。占比按申报美元总额计算。破折号表示该类别未申报或占比无法计算。")}</p>
            {interval>1 && <p className="text-xs text-slate-600">{tr(
              "Calendar periods use only reported months within the selected range. Partial totals are not annualised.",
              "按自然季度或年度汇总，仅计入所选时段内有申报的月份。未完整覆盖的金额不作年化处理。")}</p>}
            <div role="region" aria-label={chartName} tabIndex={0}
              className="max-h-96 overflow-y-auto space-y-1 pr-2" key={`${source}-${flow}-${mixRange}-${interval}`}>
              {periods.map((p,index)=><div key={p.key}>
                {index>0 && revision(periods[index-1].key)!==revision(p.key) &&
                  <div className="border-t border-slate-300 pt-1 text-xs text-slate-600">
                    {tr("Classification change","分类版本变更")} · {revision(periods[index-1].key)} → {revision(p.key)}
                  </div>}
                {!p.count ? <div className="flex justify-between text-xs text-slate-500">
                  <span>{periodName(p.key)}</span><span>{tr("No observation","暂无观测值")}</span>
                </div> : <button type="button" aria-pressed={current===p} aria-expanded={chosen===p.key} onClick={()=>setChosen(p.key===chosen?"":p.key)}
                  className="grid min-h-9 w-full grid-cols-[4rem_minmax(0,1fr)_5rem] items-center gap-2 text-xs tabular-nums py-1 text-left hover:bg-slate-50 aria-pressed:bg-blue-50">
                  <span>{periodName(p.key)}{interval>1 && <span className={p.count<interval?"block text-amber-900":"block text-slate-600"}>
                    {coverage(p)}{p.count<interval && " · "+tr("Partial","不完整")}
                  </span>}</span>
                  <span className="flex h-4 bg-slate-100">
                    {labels.map((label,i)=>{
                      const value=p.values.get(label);
                      if(value===undefined) return null;
                      const denominator=scale==="usd" ? peak : p.total;
                      return <span key={label} title={display(label)+" · "+share(value,p.total)+" · $"+fmt(value)}
                        style={{width:(denominator?100*value/denominator:0)+"%",background:palette[i]}}/>;
                    })}
                  </span>
                  <span className="text-right">${fmt(p.total)}</span>
                </button>}
                {chosen===p.key && <div className="bg-blue-50 px-2 pb-2 text-xs tabular-nums" aria-live="polite">
                  {interval>1 && <p className="mb-1 text-slate-600">
                    {tr("Months included","纳入月份")} · {p.included.join(", ")}
                  </p>}
                  {labels.filter(label=>p.values.has(label)).map(label=>{
                    const value=p.values.get(label)!;
                    return <div key={label} className="flex flex-wrap justify-between gap-x-2">
                      <span>{display(label)}</span>
                      <span>${fmt(value)} · {share(value,p.total)}</span>
                    </div>;
                  })}
                </div>}
              </div>)}
            </div>
          </div>
        ) : (
          <p>{empty}</p>
        )}
        <p className="text-xs">
          {tr(
            "— means no separate share is available. Flash may include NAND. Other includes unclassified memory. HBM is not separately identifiable.",
            "横线表示无法单列占比。未细分的闪存可能包括 NAND，其他类别包含未分类的存储芯片。HBM 无法单列。",
          )}
        </p>
      </section>
      <section className={card}>
        <h2 className={heading}>
          {tr("US cycle indicators", "美国周期指标")} · FRED
        </h2>
        <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-5">
          {monthly.map((s) => {
            const last = [...s.points].reverse().find((p) => p[1] != null);
            return (
              <a
                href={safe(s.url)}
                key={s.code}
                className="space-y-2 hover:underline"
              >
                <p>{tr(s.title, seriesNames[s.code])}</p>
                <strong className="text-xl tabular-nums">
                  {last && last[1] != null ? fmt(last[1]) : "—"}
                </strong>
                <span className="text-xs">
                  {" "}
                  {s.unit === "USD millions"
                    ? tr("USD millions", "百万美元")
                    : s.unit === "Index"
                      ? tr("Index", "指数")
                      : s.unit}
                </span>
                <Spark points={s.points} />
                <p className="font-mono text-xs">
                  {s.code} · {last?.[0].slice(0, 7)}
                </p>
              </a>
            );
          })}
          {!monthly.length && empty}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
          <h3 className="font-semibold">
            {tr(
              "Equipment and computing exports · demand proxies",
              "设备及计算机出口 · 需求代理指标",
            )}
          </h3>
          {!!proxyKeys.length && (
            <select
              className={select}
              aria-label={tr("Reporter and source", "报告方和来源")}
              value={proxySource || proxyKeys[0]}
              onChange={(e) => setProxySource(e.target.value)}
            >
              {proxyKeys.map((k) => (
                <option key={k}>{k}</option>
              ))}
            </select>
          )}
        </div>
        <div className="grid sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {["848620", "848690", "847150", "847180"].map((code) => {
            const seriesRows = series.filter((r) => r.code === code);
            const last = seriesRows[seriesRows.length - 1];
            return (
              <div key={code}>
                <p>
                  HS {code} ·{" "}
                  {code.startsWith("8486")
                    ? tr("Equipment", "设备")
                    : tr("Computing", "计算机")}
                </p>
                {last ? (
                  <>
                    <strong>${fmt(last.usd)}</strong> · {last.month}
                    <Spark
                      points={seriesRows.map((r) => [r.month + "-01", r.usd])}
                    />
                  </>
                ) : (
                  <span className="text-xs">
                    {tr("Unavailable", "暂无数据")}
                  </span>
                )}
              </div>
            );
          })}
        </div>
        <p className="text-xs">
          {tr(
            "Up to 24 monthly observations. PPI covers the wider industry. Memory spot prices are unavailable.",
            "最多显示 24 个月的观测值。PPI 覆盖更广泛的行业，暂无存储芯片现货价格。",
          )}
        </p>
      </section>
      <section className={card}>
        <div className="flex justify-between gap-3">
          <h2 className={heading}>
            {tr("Latest company filings", "最新公司财报")}
          </h2>
          <select
            className={select}
            aria-label={tr("Reporting period", "报告期")}
            value={basis}
            onChange={(e) => setBasis(e.target.value)}
          >
            <option value="annual">{tr("Annual", "年度")}</option>
            <option value="quarter">{tr("Quarterly", "季度")}</option>
            <option value="month">{tr("Monthly", "月度")}</option>
            <option value="ytd">{tr("Year to date", "年初至今")}</option>
          </select>
        </div>
        {companies.length ? (
          <div className="overflow-x-auto">
            <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
              <thead>
                <tr>
                  <th className="text-left">
                    {tr("Issuer / period", "公司 / 期间")}
                  </th>
                  {metrics.map((k, i) => (
                    <th key={k} className="p-2">
                      {tr(k, zh[i])}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {companies.map((c) => {
                  const data = facts
                    .filter((f) => f.company === c)
                    .sort((a, b) => b.period.localeCompare(a.period));
                  const last = data[0];
                  return (
                    <tr className="border-t" key={c}>
                      <td className="text-left py-3">
                        <a href={safe(last.url)} className="underline">
                          {c}
                        </a>
                        <br />
                        {last.period} · {last.source}
                      </td>
                      {metrics.map((k) => {
                        const f = data.find(
                          (v) =>
                            (v.metric === k ||
                              (k === "Revenue" &&
                                v.metric === "Revenue (YTD)")) &&
                            v.period === last.period,
                        );
                        return (
                          <td className="p-2" key={k}>
                            {f?.value != null
                              ? fmt(f.value) + " " + f.unit
                              : "—"}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p>{empty}</p>
        )}
        <p className="text-xs">
          {tr(
            "Consolidated results. Gross margin = gross profit / revenue. FCF = operating cash flow − capital expenditure. Dashes indicate missing values.",
            "公司合并口径。毛利率 = 毛利 / 营收。自由现金流 = 经营现金流 − 资本开支。横线表示数据缺失。",
          )}
        </p>
      </section>
      <section className={card}>
        <h2 className={heading}>
          {tr("Policy, news and fab risks", "政策、新闻与晶圆厂风险")}
        </h2>
        <p className="text-xs">
          {tr(
            "Nearby earthquakes and weather forecasts are risk signals. They do not establish production losses.",
            "附近地震与天气预报仅提示风险，无法据此认定生产损失。",
          )}
        </p>
        <div className="max-h-96 overflow-y-auto divide-y">
          {events.map((e, i) => (
            <a
              href={safe(e.link)}
              key={i}
              className="block py-3 hover:underline"
            >
              <span className="block text-xs text-slate-500">
                {e.date} · {e.source}
              </span>
              {e.title}
            </a>
          ))}
          {!events.length && empty}
        </div>
      </section>
    </div>
  );
}
