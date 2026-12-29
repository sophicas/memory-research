import { useEffect, useState } from "react";
import { ChartChoices } from "../components/ChartControls";
import { EChartBox } from "../components/EChartBox";
import { useI18n } from "../i18n";

type Source = { source: string; url: string; retrieved: string };
type ContextData = {
  vintage?: string;
  series: (Source & { code: string; title: string; unit: string; frequency?: "monthly" | "annual"; points: [string, number | null][] })[];
  financials: (Source & { company: string; metric: string; basis?: string; scope?: string; filing?: string; start?: string; period: string; value: number; unit: string })[];
  policy: (Source & { title: string; date: string; link: string })[];
  unavailable?: Array<string | { source?: string; reason?: string }>;
  qualitative_sources?: Array<{ source_id: string; publisher: string; url: string; tag: string; access: string }>;
};

const LABELS_ZH: Record<string, string> = {
  PCU334413334413: "半导体生产者价格指数",
  IPG3344S: "半导体和电子元件产量",
  A34SNO: "计算机及电子产品新订单",
  CAPUTLG3344S: "半导体和电子元件产能利用率",
};

let cachedContext: ContextData | null = null;

export function IndustryPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [data, setData] = useState<ContextData | undefined>(() => cachedContext ?? undefined);
  const [failed, setFailed] = useState(false);
  const [rangePreset, setRangePreset] = useState<string>("36");
  const [fromMonth, setFromMonth] = useState<string>("");
  const [toMonth, setToMonth] = useState<string>("");
  const [draftFromMonth, setDraftFromMonth] = useState<string>("");
  const [draftToMonth, setDraftToMonth] = useState<string>("");
  const [rangeError, setRangeError] = useState(false);
  const [hiddenCompanies,setHiddenCompanies] = useState<string[]>([]);
  const [hiddenSeries,setHiddenSeries] = useState<string[]>([]);
  const [policyFilter, setPolicyFilter] = useState<string>("ALL");

  useEffect(() => {
    let active = true;
    fetch("/api/context")
      .then((r) => {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json() as Promise<ContextData>;
      })
      .then((json) => {
        cachedContext = json;
        if (active) {
          setData(json);
          setFailed(false);
        }
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
    };
  }, []);

  if (!data) {
    if (failed) {
      return (
        <div className="rounded-sm border border-[#dde2e8] bg-white px-5 py-8 text-sm text-[#52606d]">
          {tr("Industry context unavailable.", "暂无数据")}
        </div>
      );
    }
    return (
      <div className="space-y-6" aria-busy="true" aria-label={tr("Loading industry indicators…", "正在载入…")}>
        <div className="border-b border-[#dde2e8] pb-4 animate-pulse">
          <div className="h-3 w-40 rounded-sm bg-[#e2e8f0]" />
          <div className="mt-2 h-7 w-80 max-w-full rounded-sm bg-[#e2e8f0]" />
          <div className="mt-2 h-3 w-96 max-w-full rounded-sm bg-[#edf0f4]" />
        </div>
        <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="rounded-sm border border-[#dde2e8] bg-white p-5 animate-pulse">
              <div className="flex items-start justify-between gap-2 border-b border-[#edf0f4] pb-2.5">
                <div className="space-y-1.5">
                  <div className="h-2.5 w-24 rounded-sm bg-[#e2e8f0]" />
                  <div className="h-4 w-48 rounded-sm bg-[#e2e8f0]" />
                </div>
                <div className="h-5 w-16 rounded-sm bg-[#edf0f4]" />
              </div>
              <div className="mt-4 h-[210px] w-full rounded-sm bg-[#f7f8fa]" />
              <div className="mt-3 h-3 w-44 rounded-sm bg-[#edf0f4]" />
            </div>
          ))}
        </section>
      </div>
    );
  }

  // Sort & deduplicate FRED points chronologically (prevents line kinks)
  const cleanPoints = (points: [string, number | null][]): [string, number | null][] => {
    const byMonth = new Map<string, [string, number | null]>();
    for (const p of points) {
      const ym = p[0].slice(0, 7);
      if (ym) byMonth.set(ym, [ym, p[1]]);
    }
    return Array.from(byMonth.entries())
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([, v]) => v);
  };

  const allMonths = Array.from(
    new Set(data.series.flatMap((s) => s.points.map((p) => p[0].slice(0, 7))))
  ).sort();
  const minMonth = allMonths[0] ?? "2000-01";
  const maxMonth = allMonths[allMonths.length - 1] ?? "2026-12";

  const applyPreset = (preset: string) => {
    setRangePreset(preset);
    setFromMonth("");
    setToMonth("");
    setDraftFromMonth("");
    setDraftToMonth("");
    setRangeError(false);
  };

  const filterSeriesPoints = (points: [string, number | null][], frequency: "monthly" | "annual" = "monthly") => {
    const sorted = cleanPoints(points);
    if (rangePreset === "custom") {
      return sorted.filter((p) => {
        const ym = p[0];
        if (fromMonth && ym < fromMonth) return false;
        if (toMonth && ym > toMonth) return false;
        return true;
      });
    }
    if (rangePreset === "all") {
      return sorted;
    }
    const n = Number(rangePreset);
    if (!Number.isFinite(n) || n <= 0) return sorted;
    const observations = frequency === "annual" ? Math.max(1, Math.ceil(n / 12)) : n;
    return sorted.slice(-observations);
  };

  const pctChange = (cur: number | null | undefined, prev: number | null | undefined) => {
    if (cur == null || prev == null || prev === 0) return null;
    return ((cur - prev) / Math.abs(prev)) * 100;
  };

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-[#dde2e8] pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#486581]">
            {tr("Macro, Disclosures & Policy", "宏观、财报与政策")}
          </p>
          <h1 className="mt-1 font-editorial text-2xl sm:text-[28px] text-[#051c2c] tracking-tight leading-tight">
            {tr("Industry Cycle, Financials & Export Controls", "行业周期、企业财务与出口管制")}
          </h1>
          <p className="mt-1 text-xs text-[#52606d]">
            {tr(
              "US FRED semiconductor indicators, company disclosures (SEC, Open DART, TWSE), and EU/US/NL/KR export-control releases.",
              "美国 FRED 半导体指标、公开企业财报（SEC、Open DART、TWSE）与 EU/US/NL/KR 出口管制公告。"
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="flex items-center rounded-sm border border-[#c2cbd6] bg-white overflow-hidden divide-x divide-[#cbd5e1]">
            {([
              ["1", "1M"],
              ["6", "6M"],
              ["12", "1Y"],
              ["24", "2Y"],
              ["36", "3Y"],
              ["60", "5Y"],
              ["all", tr("All", "全部")],
            ] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                aria-pressed={rangePreset === key}
                onClick={() => applyPreset(key)}
                className={`px-2.5 py-1.5 font-medium transition-colors ${
                  rangePreset === key
                    ? "bg-[#102a43] text-white"
                    : "text-[#334e68] hover:bg-[#f1f5f9]"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <form className="flex items-center gap-1.5" onSubmit={(event) => {
            event.preventDefault();
            const form = event.currentTarget;
            const start = (form.elements.namedItem("industry-from") as HTMLInputElement).value;
            const finish = (form.elements.namedItem("industry-to") as HTMLInputElement).value;
            if (start && finish && start > finish) {
              setRangeError(true);
              return;
            }
            setRangeError(false);
            setFromMonth(start);
            setToMonth(finish);
            setRangePreset("custom");
          }}>
            <input
              type="month"
              name="industry-from"
              min={minMonth}
              max={maxMonth}
              value={draftFromMonth}
              aria-label={tr("From month", "起始月份")}
              onChange={(e) => { setDraftFromMonth(e.target.value); setRangeError(false); }}
              className="rounded-sm border border-[#c2cbd6] bg-white px-2 py-1 text-xs text-[#132a42]"
            />
            <span className="text-[#64748b]">–</span>
            <input
              type="month"
              name="industry-to"
              min={minMonth}
              max={maxMonth}
              value={draftToMonth}
              aria-label={tr("To month", "结束月份")}
              onChange={(e) => { setDraftToMonth(e.target.value); setRangeError(false); }}
              className="rounded-sm border border-[#c2cbd6] bg-white px-2 py-1 text-xs text-[#132a42]"
            />
            <button type="submit" className="rounded-sm bg-[#102a43] px-2.5 py-1.5 text-white hover:bg-[#234664]">{tr("Apply", "应用")}</button>
            {rangeError && <span role="alert" className="text-[10px] text-[#b42318]">{tr("End month must be on or after start month.", "结束月份不能早于起始月份。")}</span>}
          </form>
        </div>
      </header>
      {data.unavailable && data.unavailable.length > 0 && <details className="rounded-sm border border-[#f0d7a3] bg-[#fffaf0] px-4 py-3 text-xs text-[#7c5a13]">
        <summary className="cursor-pointer font-semibold">{tr("Coverage notes", "覆盖说明")} · {data.unavailable.length}</summary>
        <p className="mt-1 text-[11px]">{tr("These sources were unavailable during the latest refresh. They are not treated as zero values.", "这些来源在最近一次刷新时不可用，不会被当作零值。")}</p>
        <ul className="mt-2 grid gap-1 sm:grid-cols-2">
          {data.unavailable.map((item, i) => {
            const row = typeof item === "string" ? {source: item, reason: ""} : item;
            return <li key={`${row.source ?? "source"}-${i}`} className="font-mono text-[10px]">{row.source || tr("Unknown source", "未知来源")}{row.reason ? ` · ${row.reason}` : ""}</li>;
          })}
        </ul>
      </details>}
      <ChartChoices label={tr("Indicators","指标")} names={data.series.map(s=>s.code)}
        labels={data.series.map(s=>chinese ? LABELS_ZH[s.code] ?? s.title : s.title)}
        hidden={hiddenSeries} onChange={setHiddenSeries}/>
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {data.series.filter(s=>!hiddenSeries.includes(s.code)).map((s) => {
          const allSorted = cleanPoints(s.points);
          const pts = filterSeriesPoints(s.points, s.frequency);
          const latest = pts[pts.length - 1];
          const latestIdxAll = latest ? allSorted.findIndex((p) => p[0] === latest[0]) : -1;
          const mom = s.frequency === "annual" ? null : latestIdxAll >= 1 ? pctChange(allSorted[latestIdxAll][1], allSorted[latestIdxAll - 1][1]) : null;
          const yoyIndex = s.frequency === "annual" ? latestIdxAll - 1 : latestIdxAll - 12;
          const yoy = yoyIndex >= 0 ? pctChange(allSorted[latestIdxAll][1], allSorted[yoyIndex][1]) : null;
          const nums = pts.map((p) => p[1]).filter((v): v is number => v != null);
          const pMin = nums.length ? Math.min(...nums) : null;
          const pMax = nums.length ? Math.max(...nums) : null;
          const pAvg = nums.length ? nums.reduce((a, b) => a + b, 0) / nums.length : null;
            const category =
              s.code.startsWith("WB_")
              ? tr("Annual demand proxy", "年度需求代理")
              : s.code === "A34SNO"
              ? tr("Demand Context", "需求背景")
              : s.code === "CAPUTLG3344S"
              ? tr("Supply Chain & Capacity", "供应链与产能")
              : tr("Cycle Proxy", "周期指标");
          return (
            <div key={s.code} className="rounded-sm border border-[#dde2e8] bg-white p-5 min-w-0">
              <div className="flex items-start justify-between gap-2 border-b border-[#edf0f4] pb-2.5">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#0f766e]">
                    {category}
                  </div>
                  <h2 className="mt-0.5 font-editorial text-base text-[#051c2c]">
                    {chinese ? LABELS_ZH[s.code] ?? s.title : s.title}
                  </h2>
                </div>
                <div className="text-right shrink-0">
                  <div className="font-editorial text-lg leading-none tabular-nums text-[#051c2c]">
                    {latest?.[1] != null ? latest[1].toLocaleString() : "—"}
                  </div>
                  <div className="mt-1 flex items-center justify-end gap-1.5 text-[10px] tabular-nums">
                    {mom !== null && (
                      <span className={mom >= 0 ? "text-[#0f766e] font-semibold" : "text-[#b42318] font-semibold"}>
                        MoM {mom >= 0 ? "+" : ""}{mom.toFixed(1)}%
                      </span>
                    )}
                    {yoy !== null && (
                      <span className={yoy >= 0 ? "text-[#0f766e] font-semibold" : "text-[#b42318] font-semibold"}>
                        YoY {yoy >= 0 ? "+" : ""}{yoy.toFixed(1)}%
                      </span>
                    )}
                  </div>
                  <div className="mt-0.5 text-[10px] text-[#52606d] code-mono">
                    {latest?.[0] ?? "—"} · {s.unit} · {s.frequency === "annual" ? tr("annual", "年度") : tr("monthly", "月度")}
                  </div>
                </div>
              </div>
              {pMin != null && pMax != null && pAvg != null && (
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-[#486581] tabular-nums">
                  <div className="flex items-center gap-4">
                    <span>{tr("Low", "最低")}: <strong className="text-[#051c2c]">{pMin.toLocaleString(undefined, { maximumFractionDigits: 1 })}</strong></span>
                    <span>{tr("Avg", "均值")}: <strong className="text-[#051c2c]">{pAvg.toLocaleString(undefined, { maximumFractionDigits: 1 })}</strong></span>
                    <span>{tr("High", "最高")}: <strong className="text-[#051c2c]">{pMax.toLocaleString(undefined, { maximumFractionDigits: 1 })}</strong></span>
                  </div>
                </div>
              )}
              <EChartBox
                height={210}
                option={{
                  tooltip: {
                    trigger: "axis",
                    confine: true,
                    backgroundColor: "#ffffff",
                    borderColor: "#c2cbd6",
                    textStyle: { color: "#051c2c", fontSize: 12 },
                  },
                  grid: { top: 18, left: 54, right: 16, bottom: 28 },
                  xAxis: {
                    type: "category",
                    data: pts.map((p) => p[0].slice(0, s.frequency==="annual" ? 4 : 7)),
                    axisLine: { lineStyle: { color: "#cbd5e1" } },
                    axisLabel: { color: "#486581", fontSize: 10, hideOverlap: true },
                  },
                  yAxis: {
                    type: "value",
                    scale: true,
                    splitLine: { lineStyle: { color: "#edf0f4" } },
                    axisLabel: { color: "#486581", fontSize: 10 },
                  },
                  series: [
                    {
                      type: "line",
                      data: pts.map((p) => p[1]),
                      showSymbol: false,
                      lineStyle: { color: "#2251ff", width: 2 },
                      areaStyle: { color: "rgba(34, 81, 255, 0.07)" },
                    },
                  ],
                }}
              />
              <div className="mt-1 flex flex-wrap items-center justify-between gap-2">
                <a
                  className="inline-block text-[11px] text-[#334e68] underline decoration-[#cbd5e1] hover:text-[#2251ff] break-words code-mono"
                  href={s.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {s.source === "macro_world_bank" || s.code.startsWith("WB_")
                    ? "World Bank"
                    : s.source === "macro_fred"
                    ? "FRED"
                    : s.source}{" "}
                  · {s.code} · {s.retrieved.slice(0, 10)}
                </a>
                <span className="text-[10px] text-[#64748b] italic">
                  {tr("Note: y-axis does not start at zero.", "注：纵轴不从零开始。")}
                </span>
              </div>
            </div>
          );
        })}
      </section>

      {/* Company Disclosures Table */}
      {(() => {
        const aliases: Record<string,string> = { "華邦電": "Winbond Electronics", "南亞科": "Nanya Technology" };
        const rows = data.financials.map(f => ({...f, company: aliases[f.company] ?? f.company}));
        const companies = Array.from(new Set(rows.map(f => f.company))).sort();
        const filteredFinancials = rows.filter(f => !hiddenCompanies.includes(f.company));
        return (
          <section className="rounded-sm border border-[#dde2e8] bg-white">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#dde2e8] px-5 py-3.5">
              <div className="flex items-baseline gap-2.5">
                <h2 className="font-editorial text-base text-[#051c2c]">
                  {tr("Company Financials & Capital Spending", "企业财务与资本支出")}
                </h2>
                <span className="text-[11px] text-[#52606d]">
                  {filteredFinancials.length} / {data.financials.length}
                </span>
              </div>
              <ChartChoices label={tr("Companies","公司")} names={companies}
                hidden={hiddenCompanies} onChange={setHiddenCompanies} />
            </div>
            <CompanyPanel rows={filteredFinancials} />
            <details>
              <summary className="cursor-pointer px-5 py-3 text-xs font-medium text-[#334e68]">
                {tr("Reported figures and sources", "披露数据与来源")} ({filteredFinancials.length})
              </summary>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[680px] text-left text-xs">
                <thead className="border-b border-[#dde2e8] bg-[#f7f8fa] text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
                  <tr>
                    <th className="px-5 py-2.5">{tr("Company", "企业")}</th>
                    <th className="px-5 py-2.5">{tr("Period", "周期")}</th>
                    <th className="px-5 py-2.5">{tr("Metric", "指标")}</th>
                    <th className="px-5 py-2.5 text-right">{tr("Value", "数值")}</th>
                    <th className="px-5 py-2.5">{tr("Source", "来源")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#edf0f4]">
                  {filteredFinancials.map((f) => (
                    <tr key={f.company + f.metric + f.period + f.source} className="hover:bg-[#f7f8fa]">
                      <td className="px-5 py-2.5 font-semibold text-[#132a42]">{f.company}</td>
                      <td className="px-5 py-2.5 text-[#52606d] code-mono">{f.period}</td>
                      <td className="px-5 py-2.5 text-[#334e68]">{f.metric}</td>
                      <td className="px-5 py-2.5 text-right tabular-nums text-[#051c2c]">
                        {f.value.toLocaleString()} <span className="text-[#52606d]">{f.unit}</span>
                      </td>
                      <td className="px-5 py-2.5">
                        <a
                          className="text-[#334e68] underline decoration-[#cbd5e1] hover:text-[#2251ff]"
                          href={f.url}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {f.source}
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            </details>
          </section>
        );
      })()}

      {/* Policy Timeline */}
      {(() => {
        const getJurisdiction = (p: { source: string; link: string }) => {
          const s = `${p.source} ${p.link}`.toLowerCase();
          if (s.includes("bis") || s.includes("federalregister")) return "US BIS";
          if (s.includes("eurlex") || s.includes("eur-lex") || s.includes("europa")) return "EU";
          if (s.includes("koop") || s.includes("overheid")) return "NL";
          if (s.includes("motir") || s.includes("motie") || s.includes("korea")) return "KR";
          return "OTHER";
        };
        const filteredPolicy =
          policyFilter === "ALL"
            ? data.policy
            : data.policy.filter((p) => getJurisdiction(p) === policyFilter);
        return (
          <section className="rounded-sm border border-[#dde2e8] bg-white">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#dde2e8] px-5 py-3.5">
              <div className="flex items-baseline gap-2.5">
                <h2 className="font-editorial text-base text-[#051c2c]">
                  {tr("Export Controls & Policy Timeline", "出口管制与政策时间线")}
                </h2>
                <span className="text-[11px] text-[#52606d]">
                  {filteredPolicy.length} / {data.policy.length}
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-1 text-[11px]">
                {([
                  ["ALL", tr("All", "全部")],
                  ["US BIS", "US BIS"],
                  ["EU", "EU"],
                  ["NL", "NL"],
                  ["KR", "KR"],
                ] as const).map(([key, label]) => (
                  <button
                    key={key}
                    type="button"
                    aria-pressed={policyFilter === key}
                    onClick={() => setPolicyFilter(key)}
                    className={`px-2 py-1 rounded-sm border font-medium ${
                      policyFilter === key
                        ? "bg-[#102a43] text-white border-[#102a43]"
                        : "bg-white text-[#334e68] border-[#cbd5e1] hover:bg-[#f1f5f9]"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            <div className="divide-y divide-[#edf0f4] px-5 py-2">
              {!filteredPolicy.length && (
                <p className="py-4 text-xs text-[#52606d]">
                  {tr("No policy releases match this filter.", "当前筛选无政策公告。")}
                </p>
              )}
              {filteredPolicy.map((p) => {
                const jur = getJurisdiction(p);
                return (
                  <div key={p.link} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-2.5 text-xs">
                    <time className="shrink-0 w-24 font-medium text-[#0f766e] code-mono">{p.date}</time>
                    <span className="shrink-0 rounded-sm bg-[#eef2f6] px-1.5 py-0.5 text-[10px] font-semibold text-[#334e68] code-mono">
                      {jur}
                    </span>
                    <a
                      href={p.link}
                      target="_blank"
                      rel="noreferrer"
                      className="text-[#132a42] hover:text-[#2251ff] hover:underline leading-relaxed flex-1 min-w-[200px]"
                    >
                      {p.title}
                    </a>
                  </div>
                );
              })}
            </div>
          </section>
        );
      })()}
      {data.qualitative_sources && data.qualitative_sources.length > 0 && <section className="rounded-sm border border-[#c9d8ea] bg-[#f5f9fd] px-4 py-3 text-xs">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-semibold text-[#102a43]">{tr("Qualitative headline sources", "定性新闻来源")}</h2>
          <span className="font-mono text-[10px] text-[#627d98]">{tr("Citation links only · isolated from trade totals", "仅保留引用链接 · 与贸易总额隔离")}</span>
        </div>
        <div className="mt-2 grid gap-2 sm:grid-cols-2">
          {data.qualitative_sources.map(source => <a key={source.source_id} href={source.url} target="_blank" rel="noreferrer"
            className="rounded border border-[#d9e2ec] bg-white px-3 py-2 hover:border-[#2251ff]">
            <span className="block font-medium text-[#102a43]">{source.publisher}</span>
            <span className="mt-0.5 block text-[10px] text-[#627d98]">{source.tag} · {source.access}</span>
          </a>)}
        </div>
      </section>}

      <details className="rounded border border-slate-200 bg-white px-5 py-4 text-sm">
        <summary className="cursor-pointer font-medium">{tr("Planned research views","计划中的研究视图")}</summary>
        <div className="mt-3 grid gap-3 md:grid-cols-3">
          {[
            [tr("Memory segment margins","存储业务利润率"),tr("Requires separately reported segment revenue and operating profit.","需要分部披露的收入和营业利润。")],
            [tr("Inventory days","存货周转天数"),tr("Requires comparable inventory balances and cost of sales.","需要可比的存货余额及销售成本。")],
            [tr("HBM capacity","高带宽存储产能"),tr("Requires disclosed production units and reporting dates.","需要披露产能单位和报告日期。")],
          ].map(([title,need])=><section key={title} className="rounded border border-dashed border-slate-300 p-3">
            <h3 className="font-medium">{title}</h3>
            <p className="mt-1 text-xs text-slate-600">{need}</p>
          </section>)}
        </div>
      </details>
    </div>
  );
}


function CompanyPanel({rows}: {rows: ContextData["financials"]}) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => chinese ? zh : en;
  const [basis, setBasis] = useState("annual");
  const periods = [
    ["annual",tr("Fiscal year","财年")], ["quarter",tr("Quarter","季度")],
    ["ytd",tr("Year to date","年初至今")], ["month",tr("Monthly","月度")]
  ];
  const format = (value: number) => new Intl.NumberFormat("en", {notation:"compact",maximumFractionDigits:2}).format(value);
  const role: Record<string,string> = {
    Sandisk: "NAND · Flash", Micron: "DRAM · NAND", "SK hynix": "DRAM · NAND",
    "Samsung Electronics": tr("Diversified group","多元化集团"),
    "Western Digital": tr("HDD peer · Flash separated Feb 2025","硬盘对照组 · 闪存业务于2025年2月拆分"),
    "Nanya Technology": "DRAM", "Winbond Electronics": tr("Specialty DRAM · Flash","利基型 DRAM · 闪存")
  };
  const revenue = rows.filter(f => f.metric==="Revenue" && (f.basis ??
    (["filings_sec_edgar","filings_kr_dart"].includes(f.source) ? "annual" : "")) === basis)
    .sort((a,b) => b.period.localeCompare(a.period))
    .filter((r, i, all) => !all.slice(0,i).some(other => other.company === r.company &&
      r.source==="filings_kr_dart" && other.period===r.period+"-12-31" && basis==="annual"));
  const metricFor = (r: ContextData["financials"][number], metric: string) =>
    rows.find(f => f.company===r.company && f.period===r.period && f.start===r.start &&
      f.scope===r.scope && f.filing===r.filing && f.basis===r.basis && f.source===r.source &&
      f.unit===r.unit && f.metric===metric);
  const peerRows = Array.from(new Map([...revenue].reverse().map(r => [r.company, r])).values())
    .sort((a,b) => a.company.localeCompare(b.company));
  return <div className="border-b p-5 text-xs">
    <div className="flex gap-2 flex-wrap items-center">
      {periods.map(([id,label]) => <button key={id} aria-pressed={basis===id} onClick={()=>setBasis(id)}
        className="border rounded px-3 py-1.5 transition-colors aria-pressed:bg-[#102a43] aria-pressed:text-white">{label}</button>)}
      <span className="text-slate-500">{tr("Company totals in reporting currency · Includes non-memory operations","企业整体数据 · 按披露币种 · 含非存储业务")}</span>
    </div>
    {peerRows.length > 0 && <section className="mt-4 rounded-md border border-[#d9e2ec] bg-[#f8fafc] overflow-x-auto">
      <div className="px-4 py-3 border-b border-[#d9e2ec]">
        <h3 className="font-semibold text-[#102a43]">{tr("Latest peer snapshot","最新同业快照")}</h3>
        <p className="mt-0.5 text-[10px] text-[#627d98]">
          {tr("Reported company totals. Percentages are more comparable than currency totals, but accounting scopes still differ.",
            "公司披露总额。百分比比货币总额更适合比较，但会计口径仍可能不同。")}
        </p>
      </div>
      <table className="w-full min-w-[660px] border-collapse tabular-nums">
        <thead className="text-[10px] uppercase tracking-wide text-[#627d98]">
          <tr className="border-b border-[#d9e2ec]">
            <th className="px-4 py-2 text-left">{tr("Company","公司")}</th>
            <th className="px-4 py-2 text-left">{tr("Period","期间")}</th>
            <th className="px-4 py-2 text-right">{tr("Revenue","营收")}</th>
            <th className="px-4 py-2 text-right">{tr("Capex / revenue","资本开支率")}</th>
            <th className="px-4 py-2 text-right">{tr("Operating margin","营业利润率")}</th>
            <th className="px-4 py-2 text-left">{tr("Source","来源")}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-[#e6edf3]">
          {peerRows.map(r => {
            const capex = metricFor(r, "Capex");
            const income = metricFor(r, "Operating income");
            const ratio = (m: typeof capex) => m && r.value > 0 ? `${(m.value / r.value * 100).toFixed(1)}%` : "—";
            return <tr key={[r.company,r.period,r.source].join("/")} className="hover:bg-white">
              <td className="px-4 py-2 font-semibold text-[#102a43]">{r.company}<span className="block text-[10px] font-normal text-[#627d98]">{role[r.company] ?? tr("Reported company","已披露公司")}</span></td>
              <td className="px-4 py-2 text-[#486581]">{r.period}</td>
              <td className="px-4 py-2 text-right font-medium">{r.unit} {format(r.value)}</td>
              <td className="px-4 py-2 text-right text-indigo-700">{ratio(capex)}</td>
              <td className="px-4 py-2 text-right text-teal-700">{ratio(income)}</td>
              <td className="px-4 py-2 text-[#486581]">{r.source}</td>
            </tr>;
          })}
        </tbody>
      </table>
    </section>}
    <div className="grid gap-3 mt-4 sm:grid-cols-2 xl:grid-cols-3">
      {!revenue.length && <p>{tr("No matching revenue disclosure for this period type.","此周期类型无匹配营收披露。")}</p>}
      {revenue.map(r => {
        const match = (metric:string) => metricFor(r, metric);
        const capex = match("Capex");
        const income = match("Operating income");
        const cash = match("Operating cash flow");
        return <article key={[r.company,r.period,r.source].join("/")}
          className="border rounded-md bg-slate-50 p-4 motion-safe:transition-shadow hover:shadow-md tabular-nums">
          <div className="flex justify-between gap-2"><strong>{r.company}</strong><time>{r.period}</time></div>
          <div className="text-slate-500 mt-1">{role[r.company]}</div>
          <p className="my-3">{tr("Revenue","营收")} <b className="text-lg">{r.unit} {format(r.value)}</b></p>
          {[[tr("Capex / revenue","资本开支率"),capex] as const, [tr("Operating margin","营业利润率"),income] as const].map(([label,m])=>{
            const pct = m && r.value>0 ? m.value/r.value*100 : null;
            return <div key={label} className="mb-3">
              <div className="flex justify-between"><span>{label}</span>
                <b>{pct===null ? "—" : pct.toFixed(1)+"%"}</b></div>
              {pct!==null && <div className="h-1.5 rounded-full bg-slate-200 mt-1 overflow-hidden">
                <div className={"h-full motion-safe:transition-[width] duration-500 "+(pct<0?"bg-slate-600":m===capex?"bg-indigo-600":"bg-teal-600")}
                  style={{width:Math.min(100,Math.abs(pct))+"%"}}/></div>}
            </div>
          })}
          {cash && capex && <p className="mb-2">{tr("Operating cash flow less capex","经营现金流减资本支出")} · {r.unit} {format(cash.value-capex.value)}</p>}
          {capex && <p className="mb-2">Capex · {r.unit} {format(capex.value)}</p>}
          <a className="underline text-blue-800" href={r.url} target="_blank" rel="noreferrer">{r.source} ↗</a>
        </article>
      })}
    </div>
    <p className="mt-3 text-slate-500">{tr("A dash indicates no comparable figure. Bars show magnitude up to 100%.","横线表示无可比数据。条形显示绝对值，上限为100%。")}</p>
  </div>;
}
