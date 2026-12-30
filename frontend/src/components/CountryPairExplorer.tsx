import { useEffect, useMemo, useState } from "react";
import { EChartBox } from "./EChartBox";
import { useI18n } from "../i18n";
import { economyName } from "../economyNames";

type HistoryResponse = {
  series: [string, string, number | null, number | null, number | null][];
  partners: [string, number | null, number | null][];
};

const EU_REPORTERS: [string, string][] = [
  ["AT", "Austria"], ["BE", "Belgium"], ["BG", "Bulgaria"], ["CY", "Cyprus"],
  ["CZ", "Czechia"], ["DE", "Germany"], ["DK", "Denmark"], ["EE", "Estonia"],
  ["ES", "Spain"], ["FI", "Finland"], ["FR", "France"], ["GR", "Greece"],
  ["HR", "Croatia"], ["HU", "Hungary"], ["IE", "Ireland"], ["IT", "Italy"],
  ["LT", "Lithuania"], ["LU", "Luxembourg"], ["LV", "Latvia"], ["MT", "Malta"],
  ["NL", "Netherlands"], ["PL", "Poland"], ["PT", "Portugal"], ["RO", "Romania"],
  ["SE", "Sweden"], ["SI", "Slovenia"], ["SK", "Slovakia"],
];

const ISO2_NAMES: Record<string, string> = {
  ...Object.fromEntries(EU_REPORTERS),
  CN: "China", TW: "Taiwan", KR: "South Korea", JP: "Japan", US: "United States",
  HK: "Hong Kong", SG: "Singapore", MY: "Malaysia", VN: "Vietnam", TH: "Thailand",
  PH: "Philippines", ID: "Indonesia", IN: "India", GB: "United Kingdom",
  CH: "Switzerland", CA: "Canada", MX: "Mexico", BR: "Brazil", IL: "Israel",
  AU: "Australia", AE: "United Arab Emirates", TR: "Türkiye", NO: "Norway",
};

const PRODUCTS: [string, string, string][] = [
  ["854232", "Memory ICs (DRAM / NAND / HBM)", "存储芯片 (DRAM / NAND / HBM)"],
  ["852351", "Solid-State / Flash Storage (SSD)", "固态硬盘 / 闪存存储"],
  ["847330", "Memory Modules & Parts (DIMMs)", "内存模组及零部件"],
];

function partnerDisplay(code: string, chinese: boolean): string {
  const fallback = ISO2_NAMES[code] ?? code;
  const label = economyName(code, fallback, chinese);
  return label === code ? code : `${label} (${code})`;
}

export function CountryPairExplorer() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [reporter, setReporter] = useState("NL");
  const [partner, setPartner] = useState("");
  const [hs6, setHs6] = useState("854232");
  const [flow, setFlow] = useState<"import" | "export">("import");
  const [data, setData] = useState<HistoryResponse | null>(null);
  const [partnerList, setPartnerList] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    const q = new URLSearchParams({ reporter, hs6, flow });
    if (partner) q.set("partner", partner);
    fetch("/api/history?" + q, { signal: ctrl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then((res: HistoryResponse) => {
        setData(res);
        if (!partner && res.partners?.length) {
          const codes = res.partners
            .map((p) => p[0])
            .filter((c) => c && c.length === 2);
          setPartnerList(Array.from(new Set(codes)));
        }
      })
      .catch((e) => {
        if (e.name !== "AbortError") setData(null);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
    return () => ctrl.abort();
  }, [reporter, partner, hs6, flow]);

  const series = data?.series ?? [];
  const latest = series[series.length - 1];
  const prior = series[series.length - 13];
  const yoy =
    latest?.[2] != null && prior?.[2] != null && prior[2] !== 0
      ? ((latest[2] / prior[2]) - 1) * 100
      : null;

  const partnerOptions = useMemo(() => {
    const base = new Set([...Object.keys(ISO2_NAMES), ...partnerList]);
    return Array.from(base).sort((a, b) =>
      partnerDisplay(a, chinese).localeCompare(partnerDisplay(b, chinese))
    );
  }, [partnerList, chinese]);

  const rangeLabel =
    series.length > 0
      ? series[0][0] === series[series.length - 1][0]
        ? series[0][0]
        : `${series[0][0]} → ${series[series.length - 1][0]}`
      : "";

  return (
    <section className="rounded-sm border border-[#dde2e8] bg-white p-5 space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2 pb-2.5 border-b border-[#edf0f4]">
        <div>
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr("Country Pair Explorer (2017–2026)", "国别贸易配对查询 (2017–2026)")}
          </h2>
          <p className="text-[11px] text-[#64748b] mt-0.5">
            {tr(
              "Pick a reporting country and any partner by full name to inspect monthly imports or exports.",
              "按国家全称选择报告方与贸易伙伴，查看月度进出口历史序列。"
            )}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {yoy !== null && (
            <span
              className={`code-mono text-[11px] font-semibold px-2 py-0.5 rounded-sm border ${
                yoy >= 0
                  ? "bg-[#ecf9f6] border-[#a7e0d4] text-[#0f766e]"
                  : "bg-[#fef2f2] border-[#fecaca] text-[#b42318]"
              }`}
            >
              YoY {yoy >= 0 ? "+" : ""}{yoy.toFixed(1)}%
            </span>
          )}
          {rangeLabel && (
            <span className="code-mono text-[11px] font-medium text-[#334e68] bg-[#f1f5f9] border border-[#dde2e8] rounded-sm px-2 py-0.5">
              {rangeLabel}
            </span>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
        <label className="block space-y-1">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Reporter", "报告方")}
          </span>
          <select
            value={reporter}
            onChange={(e) => setReporter(e.target.value)}
            className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42]"
          >
            {EU_REPORTERS.map(([code, name]) => (
              <option key={code} value={code}>
                {economyName(code, name, chinese)} ({code})
              </option>
            ))}
          </select>
        </label>

        <label className="block space-y-1">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Partner", "贸易伙伴")}
          </span>
          <select
            value={partner}
            onChange={(e) => setPartner(e.target.value)}
            className="w-full rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42]"
          >
            <option value="">{tr("All Partners (World)", "全部伙伴（全球）")}</option>
            {partnerOptions.map((code) => (
              <option key={code} value={code}>
                {partnerDisplay(code, chinese)}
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
            {PRODUCTS.map(([code, en, zh]) => (
              <option key={code} value={code}>
                {code} — {chinese ? zh : en}
              </option>
            ))}
          </select>
        </label>

        <div className="space-y-1">
          <span className="block text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
            {tr("Flow", "流向")}
          </span>
          <div className="grid grid-cols-2 rounded-sm border border-[#c2cbd6] overflow-hidden">
            {(["import", "export"] as const).map((f) => (
              <button
                key={f}
                type="button"
                aria-pressed={flow === f}
                onClick={() => setFlow(f)}
                className={`py-1.5 font-medium transition-colors ${
                  flow === f
                    ? f === "export"
                      ? "bg-[#0f766e] text-white"
                      : "bg-[#2251ff] text-white"
                    : "bg-white text-[#334e68] hover:bg-[#f1f5f9]"
                }`}
              >
                {f === "export" ? tr("Exports", "出口") : tr("Imports", "进口")}
              </button>
            ))}
          </div>
        </div>
      </div>

      {loading && !series.length ? (
        <div className="h-[240px] grid place-items-center text-xs text-[#64748b]">
          {tr("Loading series…", "加载序列中…")}
        </div>
      ) : series.length === 0 ? (
        <div className="h-[180px] grid place-items-center text-xs text-[#64748b]">
          {tr("No observations for this reporter/partner pair.", "该配对暂无贸易观测值。")}
        </div>
      ) : (
        <EChartBox
          height={250}
          option={{
            tooltip: {
              trigger: "axis",
              confine: true,
              backgroundColor: "#ffffff",
              borderColor: "#c2cbd6",
              textStyle: { color: "#051c2c", fontSize: 12 },
            },
            grid: { left: 72, right: 20, top: 18, bottom: 32 },
            xAxis: {
              type: "category",
              data: series.map((x) => x[0]),
              axisLine: { lineStyle: { color: "#cbd5e1" } },
              axisLabel: { color: "#486581", fontSize: 10, hideOverlap: true },
            },
            yAxis: {
              type: "value",
              splitLine: { lineStyle: { color: "#edf0f4" } },
              axisLabel: {
                color: "#486581",
                fontSize: 10,
                formatter: (v: number) =>
                  v >= 1e9 ? `$${(v / 1e9).toFixed(1)}B` : `$${(v / 1e6).toFixed(0)}M`,
              },
            },
            series: [
              {
                name: flow === "export" ? tr("Exports (USD)", "出口金额 (USD)") : tr("Imports (USD)", "进口金额 (USD)"),
                type: "line",
                smooth: true,
                showSymbol: false,
                data: series.map((x) => x[2]),
                lineStyle: { color: flow === "export" ? "#0f766e" : "#2251ff", width: 2 },
                areaStyle: {
                  color:
                    flow === "export"
                      ? "rgba(15, 118, 110, 0.08)"
                      : "rgba(34, 81, 255, 0.08)",
                },
              },
            ],
          }}
        />
      )}
    </section>
  );
}
