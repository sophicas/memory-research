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

const REPORTERS = [
  "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU",
  "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK",
];
const PRODUCTS: Record<string, string> = {
  "854232": "Memory ICs (DRAM / NAND / HBM)",
  "852351": "Solid-State / Flash Storage (SSD)",
  "847330": "Memory Modules & Parts (DIMMs)",
};
const NAMES: Record<string, string> = {
  AT: "Austria", BE: "Belgium", BG: "Bulgaria", CY: "Cyprus", CZ: "Czechia",
  DE: "Germany", DK: "Denmark", EE: "Estonia", ES: "Spain", FI: "Finland",
  FR: "France", GR: "Greece", HR: "Croatia", HU: "Hungary", IE: "Ireland",
  IT: "Italy", LT: "Lithuania", LU: "Luxembourg", LV: "Latvia", MT: "Malta",
  NL: "Netherlands", PL: "Poland", PT: "Portugal", RO: "Romania", SE: "Sweden",
  SI: "Slovenia", SK: "Slovakia",
};

export function HistoryPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [reporter, setReporter] = useState("NL");
  const [hs6, setHs6] = useState("854232");
  const [flow, setFlow] = useState("import");
  const [partner, setPartner] = useState("");
  const [rangePreset, setRangePreset] = useState<string>("all");
  const [fromMonth, setFromMonth] = useState<string>("");
  const [toMonth, setToMonth] = useState<string>("");
  const [data, setData] = useState<HistoryResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    const q = new URLSearchParams({ reporter, hs6, flow });
    if (partner) q.set("partner", partner);
    fetch("/api/history?" + q)
      .then((r) => {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(setData)
      .catch((e) => setError(String(e)));
  }, [reporter, hs6, flow, partner]);

  const rawSeries = data?.series ?? [];
  const minMonth = rawSeries[0]?.[0] ?? "2017-01";
  const maxMonth = rawSeries[rawSeries.length - 1]?.[0] ?? "2026-10";
  const filteredSeries = useMemo(() => {
    if (rangePreset === "custom") {
      return rawSeries.filter((x) => {
        if (fromMonth && x[0] < fromMonth) return false;
        if (toMonth && x[0] > toMonth) return false;
        return true;
      });
    }
    if (rangePreset === "all") return rawSeries;
    const n = Number(rangePreset);
    return Number.isFinite(n) && n > 0 ? rawSeries.slice(-n) : rawSeries;
  }, [rawSeries, rangePreset, fromMonth, toMonth]);

  const latest = filteredSeries[filteredSeries.length - 1];
  const prior = filteredSeries[filteredSeries.length - 13];
  const latestValue = latest?.[2] ?? null;
  const yoy = latestValue != null && prior?.[2] != null && prior[2] !== 0
    ? (latestValue / prior[2] - 1) * 100
    : null;

  const chart = useMemo(
    () => ({
      tooltip: {
        trigger: "axis" as const,
        backgroundColor: "#ffffff",
        borderColor: "#c2cbd6",
        textStyle: { color: "#051c2c", fontSize: 12 },
      },
      grid: { left: 68, right: 20, top: 20, bottom: 38 },
      xAxis: {
        type: "category" as const,
        data: filteredSeries.map((x) => x[0]),
        axisLine: { lineStyle: { color: "#cbd5e1" } },
        axisLabel: { color: "#486581", fontSize: 11, hideOverlap: true },
      },
      yAxis: {
        type: "value" as const,
        splitLine: { lineStyle: { color: "#edf0f4" } },
        axisLabel: {
          color: "#486581",
          fontSize: 11,
          formatter: (v: number) => "$" + (v / 1e6).toFixed(0) + "m",
        },
      },
      series: [
        {
          name: flow === "export" ? tr("Exports (USD)", "出口金额") : tr("Imports (USD)", "进口金额"),
          type: "line" as const,
          smooth: true,
          showSymbol: false,
          data: filteredSeries.map((x) => x[2]),
          lineStyle: { color: flow === "export" ? "#0f766e" : "#2251ff", width: 2 },
          areaStyle: {
            color: flow === "export" ? "rgba(15, 118, 110, 0.08)" : "rgba(34, 81, 255, 0.08)",
          },
        },
      ],
    }),
    [filteredSeries, flow, chinese]
  );

  const partnerRows = (data?.partners ?? []).slice(0, 15);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-[#dde2e8] pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#486581]">
            {tr("Historical Trade Panel", "历史贸易面板")}
          </p>
          <h1 className="mt-1 font-editorial text-2xl sm:text-[28px] text-[#051c2c] tracking-tight leading-tight">
            {tr("Long-Horizon Memory Trade (2017–2026)", "半导体链长期贸易序列 (2017–2026)")}
          </h1>
          <p className="mt-1 text-xs text-[#52606d]">
            {tr(
              "Monthly official Eurostat Comext (DS-045409) series across 27 reporting economies.",
              "自 2017 年起的官方 Eurostat Comext 月度观测，覆盖 27 个报告经济体。"
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <div className="flex items-center rounded-sm border border-[#c2cbd6] bg-white overflow-hidden">
            {([
              ["1", "1M"],
              ["3", "3M"],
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
                onClick={() => {
                  setRangePreset(key);
                  setFromMonth("");
                  setToMonth("");
                }}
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

      <section className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 rounded-sm border border-[#dde2e8] bg-white p-4">
        <label className="block text-[11px] font-semibold uppercase tracking-wide text-[#486581]">
          {tr("Reporter", "报告国")}
          <select
            value={reporter}
            onChange={(e) => setReporter(e.target.value)}
            className="mt-1 block w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-sm font-normal normal-case text-[#132a42]"
          >
            {REPORTERS.map((x) => (
              <option key={x} value={x}>
                {x} · {NAMES[x]}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-[11px] font-semibold uppercase tracking-wide text-[#486581]">
          {tr("Product (HS6)", "产品分类")}
          <select
            value={hs6}
            onChange={(e) => setHs6(e.target.value)}
            className="mt-1 block w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-sm font-normal normal-case text-[#132a42]"
          >
            {Object.entries(PRODUCTS).map(([x, n]) => (
              <option key={x} value={x}>
                {x} · {n}
              </option>
            ))}
          </select>
        </label>
        <label className="block text-[11px] font-semibold uppercase tracking-wide text-[#486581]">
          {tr("Flow", "流向")}
          <select
            value={flow}
            onChange={(e) => setFlow(e.target.value)}
            className="mt-1 block w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-sm font-normal normal-case text-[#132a42]"
          >
            <option value="import">{tr("Imports", "进口")}</option>
            <option value="export">{tr("Exports", "出口")}</option>
          </select>
        </label>
        <label className="block text-[11px] font-semibold uppercase tracking-wide text-[#486581]">
          {tr("Partner Filter", "伙伴筛选")}
          <input
            value={partner}
            onChange={(e) => setPartner(e.target.value.toUpperCase())}
            placeholder={tr("All partners (e.g. TW, KR)", "全部伙伴")}
            className="mt-1 block w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-sm font-normal normal-case text-[#132a42]"
          />
        </label>
      </section>

      {error && (
        <div className="rounded-sm border border-[#efb8b8] bg-[#fff6f6] px-4 py-3 text-xs text-[#b42318]">
          {error}
        </div>
      )}

      <section className="grid gap-4 lg:grid-cols-[1.8fr_1fr]">
        <div className="rounded-sm border border-[#dde2e8] bg-white p-5">
          <div className="mb-2 flex items-baseline justify-between gap-2 border-b border-[#edf0f4] pb-2.5">
            <h2 className="font-editorial text-base text-[#051c2c]">
              {tr("Monthly Reported Value (USD)", "月度申报金额 (USD)")}
            </h2>
            <span className="code-mono text-[11px] font-medium text-[#334e68] bg-[#f1f5f9] border border-[#dde2e8] rounded-sm px-2 py-0.5">
              {filteredSeries.length > 0
                ? filteredSeries[0][0] === filteredSeries[filteredSeries.length - 1][0]
                  ? filteredSeries[0][0]
                  : `${filteredSeries[0][0]} → ${filteredSeries[filteredSeries.length - 1][0]}`
                : `${data?.scope?.first_month ?? "2017-01"} → ${data?.scope?.last_month ?? "2026-10"}`}
            </span>
          </div>
          <EChartBox option={chart} height={310} />
        </div>

        <div className="flex flex-col justify-between rounded-sm border border-[#dde2e8] bg-white p-5">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wide text-[#486581]">
              {tr("Latest Signal", "最新信号")}
            </p>
            <p className="mt-2 font-editorial text-3xl leading-none tabular-nums text-[#051c2c]">
              {latestValue == null ? "—" : "$" + (latestValue / 1e6).toFixed(1) + "m"}
            </p>
            <p className="mt-2 text-xs text-[#486581]">
              <span className="code-mono">{latest?.[0] ?? "—"}</span> ·{" "}
              {yoy == null ? (
                tr("YoY unavailable", "同比不可用")
              ) : (
                <span className={yoy >= 0 ? "font-semibold text-[#0f766e]" : "font-semibold text-[#b42318]"}>
                  {yoy >= 0 ? "+" : ""}
                  {yoy.toFixed(1)}% {tr("YoY", "同比")}
                </span>
              )}
            </p>
            <div className="mt-5 grid grid-cols-2 gap-3 border-t border-[#edf0f4] pt-4 text-xs">
              <div>
                <div className="text-[10px] uppercase tracking-wide text-[#52606d]">{tr("Reporters", "报告国")}</div>
                <div className="mt-0.5 font-semibold text-[#051c2c] tabular-nums">
                  {data?.scope?.reporter_count ?? 27}
                </div>
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wide text-[#52606d]">{tr("Months", "月数")}</div>
                <div className="mt-0.5 font-semibold text-[#051c2c] tabular-nums">
                  {data?.series?.length ?? 0}
                </div>
              </div>
            </div>
          </div>
          <p className="mt-5 border-t border-[#edf0f4] pt-3 text-[11px] leading-relaxed text-[#52606d]">
            {tr(
              "Unit values use matched quantity observations only. Missing quantity remains blank, never zero.",
              "单位价值仅使用匹配数量观测。缺失数量保留为空，不填零。"
            )}
          </p>
        </div>
      </section>

      <section className="rounded-sm border border-[#dde2e8] bg-white">
        <div className="flex items-baseline justify-between gap-2 border-b border-[#dde2e8] px-5 py-3.5">
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr("Top Bilateral Partners", "主要双边伙伴")}
          </h2>
          <span className="text-[11px] text-[#52606d]">
            {tr("Latest month vs. same month prior year", "最新月份与上年同月")}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[540px] text-left text-xs">
            <thead className="border-b border-[#dde2e8] bg-[#f7f8fa] text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
              <tr>
                <th className="px-5 py-2.5">{tr("Partner", "伙伴")}</th>
                <th className="px-5 py-2.5 text-right">{tr("Latest (USD)", "最新月份")}</th>
                <th className="px-5 py-2.5 text-right">{tr("Prior Year (USD)", "上年同月")}</th>
                <th className="px-5 py-2.5 text-right">{tr("YoY Change", "同比变化")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {partnerRows.map(([p, a, b]) => {
                const chg = a != null && b ? (a / b - 1) * 100 : null;
                return (
                  <tr key={p} className="hover:bg-[#f7f8fa]">
                    <td className="px-5 py-2.5 font-medium text-[#132a42] code-mono">{p}</td>
                    <td className="px-5 py-2.5 text-right tabular-nums text-[#051c2c]">
                      {a == null ? "—" : "$" + (a / 1e6).toFixed(1) + "m"}
                    </td>
                    <td className="px-5 py-2.5 text-right tabular-nums text-[#52606d]">
                      {b == null ? "—" : "$" + (b / 1e6).toFixed(1) + "m"}
                    </td>
                    <td
                      className={`px-5 py-2.5 text-right tabular-nums font-medium ${
                        chg == null
                          ? "text-[#52606d]"
                          : chg >= 0
                          ? "text-[#0f766e]"
                          : "text-[#b42318]"
                      }`}
                    >
                      {chg == null ? "—" : (chg >= 0 ? "+" : "") + chg.toFixed(1) + "%"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <p className="text-[11px] text-[#52606d]">
        {tr(
          "Source: Eurostat Comext ds-045409, paired VALUE_IN_EUROS & QUANTITY_IN_100KG converted with ECB EUR/USD FX. Separate from the active 4-month Wave 1 overview snapshot.",
          "来源：Eurostat Comext ds-045409，配对金额与数量观测。与四个月 Wave 1 概览快照独立。"
        )}
      </p>
    </div>
  );
}
