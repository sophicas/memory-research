import { useOverviewState } from "../useOverviewState";
import { Link } from "react-router-dom";
import { pairPath } from "../lib/corridor";
import { REPORTING_COUNTRIES, RouteSource } from "./RouteSource";
import { ZeroConflicts, type DeclarationPair } from "./ZeroConflicts";
import { useEffect, useMemo, useState } from "react";
import { EChartBox } from "./DeferredChart";
import { useI18n } from "../i18n";
import { formatCountryOption, HS6_NAMES, iso2ToFlag, iso2ToName } from "../lib/countryLabels";

type HistoryResponse = {
  zero_conflicts?: DeclarationPair[];
  series: [string, number | null][];
  countries: string[];
  sources: [string, string, string][];
  partners: [string, number | null, number | null][];
};

const COMMON_PARTNERS = [
  ...REPORTING_COUNTRIES,
  "CN", "TW", "KR", "HK", "SG", "MY", "VN", "TH", "PH", "ID",
  "IN", "GB", "CH", "CA", "MX", "BR", "IL", "AU", "AE", "TR", "NO",
];

const PRODUCT_CODES = ["854232", "852351", "847330"] as const;

function fmtCompactUsd(v: number | null): string {
  if (v === null || !Number.isFinite(v)) return "—";
  const sign = v < 0 ? "-" : "";
  const abs = Math.abs(v);
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(1)}M`;
  return `${sign}$${abs.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
}

export function CountryPairExplorer() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [countryA, setCountryA] = useOverviewState<string>("CountryPairExplorer.countryA", "NL");
  const [countryB, setCountryB] = useOverviewState<string>("CountryPairExplorer.countryB", "");
  const [hs6, setHs6] = useOverviewState<string>("CountryPairExplorer.hs6", "854232");
  const pairLink = countryB && pairPath(countryA, countryB, hs6);
  const [flow, setFlow] = useOverviewState<"import" | "export" | "both">("CountryPairExplorer.flow", "both");
  const [chartType, setChartType] = useOverviewState<"line" | "area" | "bar">("CountryPairExplorer.chartType", "line");
  const [importData, setImportData] = useState<HistoryResponse | null>(null);
  const [exportData, setExportData] = useState<HistoryResponse | null>(null);
  const [partnerList, setPartnerList] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  const [failed, setFailed] = useState({imports:false, exports:false});

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setFailed({imports:false, exports:false});
    setImportData(null);
    setExportData(null);
    const fetchOne = async (f: "import" | "export") => {
      const q = new URLSearchParams({ country: countryA, hs6, flow: f });
      if (countryB) q.set("partner", countryB);
      const r = await fetch("/api/history/pair?" + q, { signal: ctrl.signal });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const result = (await r.json()) as HistoryResponse;
      if (![result?.series,result?.countries,result?.partners,result?.sources].every(Array.isArray))
        throw new Error("Invalid pair response");
      return result;
    };
    const needImp = flow === "import" || flow === "both";
    const needExp = flow === "export" || flow === "both";
    Promise.allSettled([
      needImp ? fetchOne("import") : Promise.resolve(null),
      needExp ? fetchOne("export") : Promise.resolve(null),
    ])
      .then(([imp, exp]) => {
        if (ctrl.signal.aborted) return;
        const incoming = imp.status === "fulfilled" ? imp.value : null;
        const outgoing = exp.status === "fulfilled" ? exp.value : null;
        setImportData(incoming);
        setExportData(outgoing);
        setFailed({imports:imp.status === "rejected", exports:exp.status === "rejected"});
        const options = incoming ?? outgoing;
        if (options) setPartnerList(options.countries.filter(code => /^[A-Z]{2}$/.test(code)));
        setLoading(false);
      });
    return () => ctrl.abort();
  }, [countryA, countryB, hs6, flow, retry]);

  const partnerOptions = useMemo(() => {
    const base = new Set([...COMMON_PARTNERS, ...partnerList]);
    return Array.from(base).sort((a, b) =>
      iso2ToName(a, chinese).localeCompare(iso2ToName(b, chinese))
    );
  }, [partnerList, chinese]);

  const { periods, impVals, expVals, gapVals } = useMemo(() => {
    const impMap = new Map((importData?.series ?? []).map((x) => [x[0], x[1]]));
    const expMap = new Map((exportData?.series ?? []).map((x) => [x[0], x[1]]));
    const observed = [...impMap.keys(), ...expMap.keys()].sort();
    const allPeriods: string[] = [];
    // A missing calendar month must break the line, even when both directions are absent.
    for (let month = observed[0]; month && month <= observed[observed.length - 1];) {
      allPeriods.push(month);
      const [year, number] = month.split("-").map(Number);
      month = new Date(Date.UTC(year, number, 1)).toISOString().slice(0, 7);
    }
    const impV = allPeriods.map((p) => impMap.get(p) ?? null);
    const expV = allPeriods.map((p) => expMap.get(p) ?? null);
    const gapV = allPeriods.map((_, i) =>
      expV[i] !== null && impV[i] !== null ? expV[i]! - impV[i]! : null
    );
    return { periods: allPeriods, impVals: impV, expVals: expV, gapVals: gapV };
  }, [importData, exportData]);

  const latestIdx = periods.length - 1;
  const latestImp = latestIdx >= 0 ? impVals[latestIdx] : null;
  const latestExp = latestIdx >= 0 ? expVals[latestIdx] : null;
  const latestGap = latestIdx >= 0 ? gapVals[latestIdx] : null;

  const computeShares = (src: [string, number | null, number | null][] | undefined) => {
    const rows = (src ?? [])
      .filter((p) => p[0] && p[0].length === 2 && (p[1] ?? 0) > 0)
      .map((p) => ({ code: p[0], usd: p[1] as number }));
    const total = rows.reduce((s, r) => s + r.usd, 0);
    if (total <= 0) return [];
    return rows
      .sort((a, b) => b.usd - a.usd)
      .slice(0, 10)
      .map((r) => ({ ...r, pct: (r.usd / total) * 100 }));
  };

  const importPartnerShares = useMemo(
    () => (countryB || flow === "export" ? [] : computeShares(importData?.partners)),
    [countryB, flow, importData]
  );
  const exportPartnerShares = useMemo(
    () => (countryB || flow === "import" ? [] : computeShares(exportData?.partners)),
    [countryB, flow, exportData]
  );

  const rangeLabel =
    periods.length > 0
      ? periods[0] === periods[periods.length - 1]
        ? periods[0]
        : `${periods[0]} → ${periods[periods.length - 1]}`
      : "";

  const chartSeries = useMemo(() => {
    const baseType = chartType === "bar" ? ("bar" as const) : ("line" as const);
    const s = [];
    if (exportData) {
      s.push({
        id: "exports", name: tr("Exports (USD)", "出口金额 (USD)"),
        type: baseType,
        smooth: chartType !== "bar",
        showSymbol: false,
        data: expVals,
        itemStyle: { color: "#0f766e" },
        lineStyle: { color: "#0f766e", width: 2 },
        areaStyle: chartType === "area" ? { color: "rgba(15, 118, 110, 0.14)" } : undefined,
      });
    }
    if (importData) {
      s.push({
        id: "imports", name: tr("Imports (USD)", "进口金额 (USD)"),
        type: baseType,
        smooth: chartType !== "bar",
        showSymbol: false,
        data: impVals,
        itemStyle: { color: "#2251ff" },
        lineStyle: { color: "#2251ff", width: 2 },
        areaStyle: chartType === "area" ? { color: "rgba(34, 81, 255, 0.12)" } : undefined,
      });
    }
    if (importData && exportData) {
      s.push({
        id: "gap", name: tr("Trade Gap (Exports − Imports)", "贸易差额 (出口 − 进口)"),
        type: "line" as const,
        smooth: true,
        showSymbol: false,
        data: gapVals,
        itemStyle: { color: "#d97706" },
        lineStyle: { color: "#d97706", width: 2, type: "dashed" as const },
      });
    }
    return s;
  }, [exportData, importData, chartType, expVals, impVals, gapVals, chinese]);

  return (
    <section className="rounded-sm border border-[#dde2e8] bg-white p-5 space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2.5 border-b border-[#edf0f4]">
        <div>
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr("Country Pair Explorer", "国别贸易配对查询")}
          </h2>
          <p className="text-[11px] text-[#64748b] mt-0.5">
            {tr(
              "Out goes from A to B. In goes from B to A. Import reports fill missing exports.",
              "出口为 A → B，进口为 B → A。出口申报缺失时采用进口方记录。"
            )}
          </p>
          <div className="mt-2 flex items-center gap-2">
            <strong className="text-xs">{countryA} ↔ {countryB || tr("All", "全部")}</strong>
            {pairLink && <Link className="text-xs text-blue-800 underline" to={pairLink}>
              {tr("Open shareable corridor", "打开可分享的贸易走廊")}
            </Link>}
            {countryB && <button type="button" className="rounded border px-2 py-1 text-xs"
              onClick={() => { setCountryA(countryB); setCountryB(countryA); }}>
              {tr("Swap A and B", "交换 A 和 B")}
            </button>}
          </div>
          {!loading && <div className="flex gap-1 flex-wrap mt-1">
            {[exportData, importData].flatMap((result, i) => {
              const other = countryB || tr("All", "全部");
              const direction = i === 0 ? countryA + " → " + other : other + " → " + countryA;
              return result?.sources.map(([source, basis, side]) =>
                <RouteSource key={[direction, source, basis, side].join("/")}
                  {...{direction, source, basis, side}}/>) ?? [];
            })}
          </div>}
        </div>
        <div className="flex flex-wrap items-center gap-2 text-[11px]" title={tr("Values show the latest month in range, not the cumulative total.", "数值为所选区间内最新月份的单月数据，并非累计总额。")}>
          {latestIdx >= 0 && (
            <span className="text-[10px] font-semibold uppercase tracking-wide text-[#486581]">
              {tr(`Latest (${periods[latestIdx]}):`, `最新 (${periods[latestIdx]})：`)}
            </span>
          )}
          {latestExp !== null && (
            <span className="code-mono px-2 py-0.5 rounded-sm bg-[#ecf9f6] border border-[#a7e0d4] text-[#0f766e]">
              {tr("Exp", "出")}: {fmtCompactUsd(latestExp)}
            </span>
          )}
          {latestImp !== null && (
            <span className="code-mono px-2 py-0.5 rounded-sm bg-[#eff6ff] border border-[#bfdbfe] text-[#2251ff]">
              {tr("Imp", "进")}: {fmtCompactUsd(latestImp)}
            </span>
          )}
          {flow === "both" && latestGap !== null && (
            <span className="code-mono px-2 py-0.5 rounded-sm bg-[#fffbeb] border border-[#fde68a] text-[#9a6700]">
              {tr("Gap", "差额")}: {fmtCompactUsd(latestGap)}
            </span>
          )}
          {rangeLabel && (
            <span className="code-mono font-medium text-[#334e68] bg-[#f1f5f9] border border-[#dde2e8] rounded-sm px-2 py-0.5">
              {rangeLabel}
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
        <label className="block space-y-1">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Country A", "经济体 A")}
          </span>
          <select
            value={countryA}
            onChange={(e) => { if (countryB === e.target.value) setCountryB(countryA); setCountryA(e.target.value); }}
            className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42]"
          >
            {partnerOptions.map((code) => (
              <option key={code} value={code}>
                {formatCountryOption(code, chinese)}
              </option>
            ))}
          </select>
        </label>

        <label className="block space-y-1">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Country B", "经济体 B")}
          </span>
          <select
            value={countryB}
            onChange={(e) => setCountryB(e.target.value)}
            className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42]"
          >
            <option value="">🌐 {tr("All observed partners", "全部有记录的伙伴")}</option>
            {partnerOptions.filter(code => code !== countryA).map((code) => (
              <option key={code} value={code}>
                {formatCountryOption(code, chinese)}
              </option>
            ))}
          </select>
        </label>

        <label className="block space-y-1">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Product (HS6)", "产品分类 (HS6)")}
          </span>
          <select
            value={hs6}
            onChange={(e) => setHs6(e.target.value)}
            className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42]"
          >
            {PRODUCT_CODES.map((code) => (
              <option key={code} value={code}>
                {code} — {chinese ? HS6_NAMES[code].zh : HS6_NAMES[code].en}
              </option>
            ))}
          </select>
        </label>

        <div className="space-y-1">
          <span className="block text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Flow", "流向")}
          </span>
          <div className="grid grid-cols-3 rounded-sm border border-[#c2cbd6] overflow-hidden">
            {([
              ["import", tr("In", "进口"), "bg-[#2251ff] text-white"],
              ["export", tr("Out", "出口"), "bg-[#0f766e] text-white"],
              ["both", tr("Both", "双向"), "bg-[#051c2c] text-white"],
            ] as const).map(([f, lbl, cls]) => (
              <button
                key={f}
                type="button"
                aria-pressed={flow === f}
                onClick={() => setFlow(f)}
                className={`py-1.5 font-medium transition-colors ${
                  flow === f ? cls : "bg-white text-[#334e68] hover:bg-[#f1f5f9]"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-1">
          <span className="block text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Chart Type", "图表类型")}
          </span>
          <div className="grid grid-cols-3 rounded-sm border border-[#c2cbd6] overflow-hidden">
            {([
              ["line", tr("Line", "折线")],
              ["area", tr("Area", "面积")],
              ["bar", tr("Bar", "柱状")],
            ] as const).map(([ct, lbl]) => (
              <button
                key={ct}
                type="button"
                aria-pressed={chartType === ct}
                onClick={() => setChartType(ct)}
                className={`py-1.5 font-medium transition-colors ${
                  chartType === ct
                    ? "bg-[#102a43] text-white"
                    : "bg-white text-[#334e68] hover:bg-[#f1f5f9]"
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      {(failed.imports || failed.exports) && <div role="alert"
        className="flex flex-wrap items-center justify-between gap-2 rounded bg-amber-50 px-3 py-2 text-xs text-amber-950">
        {failed.imports && failed.exports ? tr("Could not load either direction.", "两个方向均加载失败。")
          : failed.imports ? tr("Could not load imports.", "进口数据加载失败。")
          : tr("Could not load exports.", "出口数据加载失败。")}
        <button type="button" className="rounded border border-amber-700 px-3 py-1"
          onClick={()=>setRetry(n=>n+1)}>{tr("Retry", "重试")}</button>
      </div>}
      {countryB && !loading && <ZeroConflicts chinese={chinese}
        rows={[...(exportData?.zero_conflicts ?? []), ...(importData?.zero_conflicts ?? [])]}/>}
      {loading && periods.length === 0 ? (
        <div className="h-[250px] grid place-items-center text-xs text-[#64748b]">
          {tr("Loading series…", "加载序列中…")}
        </div>
      ) : !periods.length && (failed.imports || failed.exports) ? null : periods.length === 0 ? (
        <div className="h-[180px] grid place-items-center text-xs text-[#64748b]">
          {tr("No observations for this pair.", "该配对暂无贸易观测值。")}
        </div>
      ) : (
        <EChartBox
          height={270}
          option={{
            legend: { type: "scroll", top: 0 },
            tooltip: {
              trigger: "axis",
              confine: true,
              backgroundColor: "#ffffff",
              borderColor: "#c2cbd6",
              textStyle: { color: "#051c2c", fontSize: 12 },
              valueFormatter: (v: unknown) =>
                typeof v === "number" ? fmtCompactUsd(v) : "—",
            },
            grid: { left: 72, right: 20, top: 34, bottom: 32 },
            xAxis: {
              type: "category",
              data: periods,
              axisLine: { lineStyle: { color: "#cbd5e1" } },
              axisLabel: { color: "#486581", fontSize: 10, hideOverlap: true },
            },
            yAxis: {
              type: "value",
              splitLine: { lineStyle: { color: "#edf0f4" } },
              axisLabel: {
                color: "#486581",
                fontSize: 10,
                formatter: (v: number) => fmtCompactUsd(v),
              },
            },
            series: chartSeries,
          }}
        />
      )}

      {/* Partner % Share Breakdown when All Partners is selected */}
      {!countryB && (exportPartnerShares.length > 0 || importPartnerShares.length > 0) && (
        <div className="pt-3 border-t border-[#edf0f4] space-y-3">
          <div className="flex items-baseline justify-between gap-2">
            <h3 className="text-xs font-semibold text-[#051c2c]">
              {tr("Top Partner Share", "主要贸易伙伴占比")}
            </h3>
            <span className="text-[10px] text-[#64748b]">
              {tr("Click any partner to inspect its timeline", "点击任意伙伴查看历史走势")}
            </span>
          </div>
          <div className={`grid grid-cols-1 ${flow === "both" ? "lg:grid-cols-2" : ""} gap-6`}>
            {([
              { key: "export", rows: exportPartnerShares, title: tr("Exports", "出口"), bar: "bg-[#0f766e]", text: "text-[#0f766e]" },
              { key: "import", rows: importPartnerShares, title: tr("Imports", "进口"), bar: "bg-[#2251ff]", text: "text-[#2251ff]" },
            ] as const)
              .filter((panel) => panel.rows.length > 0)
              .map((panel) => (
                <div key={panel.key} className="space-y-2">
                  <div className={`text-[11px] font-semibold uppercase tracking-wider ${panel.text}`}>
                    {panel.title}
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2 gap-x-5 gap-y-2 text-xs">
                    {panel.rows.map((row) => (
                      <button
                        key={`${panel.key}-${row.code}`}
                        type="button"
                        onClick={() => setCountryB(row.code)}
                        className="text-left group"
                      >
                        <div className="flex items-center justify-between gap-2 mb-0.5">
                          <span className="font-medium text-[#051c2c] group-hover:text-[#2251ff] truncate">
                            {iso2ToFlag(row.code)} {iso2ToName(row.code, chinese)}{" "}
                            <span className="code-mono text-[10px] text-[#64748b]">({row.code})</span>
                          </span>
                          <span className="tabular-nums shrink-0 text-[#334e68]">
                            <strong className="text-[#051c2c]">{row.pct.toFixed(1)}%</strong>{" "}
                            <span className="text-[10px] text-[#64748b]">· {fmtCompactUsd(row.usd)}</span>
                          </span>
                        </div>
                        <div className="h-1.5 w-full bg-[#edf0f4] rounded-xs overflow-hidden">
                          <div
                            className={`h-full ${panel.bar}`}
                            style={{ width: `${Math.max(2, row.pct)}%` }}
                          />
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              ))}
          </div>
        </div>
      )}
    </section>
  );
}
