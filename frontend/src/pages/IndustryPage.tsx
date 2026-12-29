import { useEffect, useState } from "react";
import { EChartBox } from "../components/EChartBox";
import { useI18n } from "../i18n";

type Source = { source: string; url: string; retrieved: string };
type ContextData = {
  vintage?: string;
  series: (Source & { code: string; title: string; unit: string; points: [string, number | null][] })[];
  financials: (Source & { company: string; metric: string; period: string; value: number; unit: string })[];
  policy: (Source & { title: string; date: string; link: string })[];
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
  const [companyFilter, setCompanyFilter] = useState<string>("ALL");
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
  };

  const filterSeriesPoints = (points: [string, number | null][]) => {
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
    return Number.isFinite(n) && n > 0 ? sorted.slice(-n) : sorted;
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
          <div className="flex items-center gap-1.5">
            <input
              type="month"
              min={minMonth}
              max={toMonth || maxMonth}
              value={fromMonth}
              aria-label={tr("From month", "起始月份")}
              onChange={(e) => {
                setFromMonth(e.target.value);
                setRangePreset("custom");
              }}
              className="rounded-sm border border-[#c2cbd6] bg-white px-2 py-1 text-xs text-[#132a42]"
            />
            <span className="text-[#64748b]">–</span>
            <input
              type="month"
              min={fromMonth || minMonth}
              max={maxMonth}
              value={toMonth}
              aria-label={tr("To month", "结束月份")}
              onChange={(e) => {
                setToMonth(e.target.value);
                setRangePreset("custom");
              }}
              className="rounded-sm border border-[#c2cbd6] bg-white px-2 py-1 text-xs text-[#132a42]"
            />
          </div>
        </div>
      </header>

      {/* FRED Semiconductor Cycle Series */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {data.series.map((s) => {
          const allSorted = cleanPoints(s.points);
          const pts = filterSeriesPoints(s.points);
          const latest = pts[pts.length - 1];
          const latestIdxAll = latest ? allSorted.findIndex((p) => p[0] === latest[0]) : -1;
          const mom = latestIdxAll >= 1 ? pctChange(allSorted[latestIdxAll][1], allSorted[latestIdxAll - 1][1]) : null;
          const yoy = latestIdxAll >= 12 ? pctChange(allSorted[latestIdxAll][1], allSorted[latestIdxAll - 12][1]) : null;
          const nums = pts.map((p) => p[1]).filter((v): v is number => v != null);
          const pMin = nums.length ? Math.min(...nums) : null;
          const pMax = nums.length ? Math.max(...nums) : null;
          const pAvg = nums.length ? nums.reduce((a, b) => a + b, 0) / nums.length : null;
          const category =
            s.code === "A34SNO"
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
                    {latest?.[0] ?? "—"} · {s.unit}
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
                  {pts.length > 0 && (
                    <span className="code-mono font-medium text-[#334e68] bg-[#f1f5f9] border border-[#dde2e8] rounded-sm px-1.5 py-0.5">
                      {pts[0][0] === pts[pts.length - 1][0] ? pts[0][0] : `${pts[0][0]} → ${pts[pts.length - 1][0]}`}
                    </span>
                  )}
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
                    data: pts.map((p) => p[0].slice(0, 7)),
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
                  FRED · {s.code} · {s.retrieved}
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
        const companies = Array.from(new Set(data.financials.map((f) => f.company))).sort();
        const filteredFinancials =
          companyFilter === "ALL"
            ? data.financials
            : data.financials.filter((f) => f.company === companyFilter);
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
              <div className="flex flex-wrap items-center gap-1 text-[11px]">
                <button
                  type="button"
                  aria-pressed={companyFilter === "ALL"}
                  onClick={() => setCompanyFilter("ALL")}
                  className={`px-2 py-1 rounded-sm border font-medium ${
                    companyFilter === "ALL"
                      ? "bg-[#102a43] text-white border-[#102a43]"
                      : "bg-white text-[#334e68] border-[#cbd5e1] hover:bg-[#f1f5f9]"
                  }`}
                >
                  {tr("All", "全部")}
                </button>
                {companies.map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-pressed={companyFilter === c}
                    onClick={() => setCompanyFilter(c)}
                    className={`px-2 py-1 rounded-sm border font-medium ${
                      companyFilter === c
                        ? "bg-[#102a43] text-white border-[#102a43]"
                        : "bg-white text-[#334e68] border-[#cbd5e1] hover:bg-[#f1f5f9]"
                    }`}
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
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
    </div>
  );
}
