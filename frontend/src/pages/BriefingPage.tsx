import { useI18n } from "../i18n";
import { useEffect, useMemo, useState } from "react";
import type * as echarts from "echarts";
import { Download, Printer } from "lucide-react";
import { api } from "../lib/api";
import { fmtUsdMillions } from "../lib/format";
import { EChartBox } from "../components/EChartBox";
import type { BriefingResponse } from "../types";

function EvidenceLabel({ label }: { label: string }) {
  const upper = label.toUpperCase();
  let cls = "bg-[#f4f6f8] text-[#334e68] border-[#c2cbd6]";
  if (upper.includes("SYNTHETIC")) cls = "bg-[#fdf6e7] text-[#5c3d00] border-[#d4a74b]";
  else if (upper.includes("REAL_PARTIAL") || upper.includes("PARTIAL"))
    cls = "bg-[#eef3f8] text-[#132a42] border-[#9a6700]";
  else if (upper.includes("OBSERVED")) cls = "bg-[#f0f7f6] text-[#0f766e] border-[#b8dcd8]";
  else if (upper.includes("CALCULATED")) cls = "bg-[#eef2f6] text-[#132a42] border-[#b8c4d0]";
  else if (upper.includes("ESTIMATED")) cls = "bg-[#fdf6e7] text-[#9a6700] border-[#e5cfa0]";
  else if (upper.includes("INTERPRETATION")) cls = "bg-[#f5f3f7] text-[#4a3f5c] border-[#d8d2e1]";

  return (
    <span className={`code-mono text-[10px] font-semibold px-2 py-0.5 rounded-sm border whitespace-nowrap ${cls}`}>
      {label}
    </span>
  );
}

export function BriefingPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [data, setData] = useState<BriefingResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let current = true;
    api
      .briefing()
      .then((res) => {
        if (current) setData(res);
      })
      .catch((err) => {
        if (current) {
          setError(err instanceof Error ? err.message : tr("Failed to load briefing", "简报预览加载失败"));
        }
      });
    return () => {
      current = false;
    };
  }, []);

  const trendChart = useMemo<echarts.EChartsOption>(() => {
    const pts = data?.charts.monthly_trend ?? [];
    const exportsLabel = tr("Exports", "出口");
    const importsLabel = tr("Imports", "进口");
    return {
      tooltip: { trigger: "axis" },
      legend: { data: [exportsLabel, importsLabel], textStyle: { color: "#486581", fontSize: 11 } },
      grid: { left: 56, right: 16, top: 30, bottom: 26 },
      xAxis: { type: "category", data: pts.map((p) => p.period_key), axisLabel: { color: "#486581" } },
      yAxis: {
        type: "value",
        axisLabel: { color: "#64748b", formatter: (v: number) => fmtUsdMillions(v) },
        splitLine: { lineStyle: { color: "#edf0f4" } },
      },
      series: [
        { name: exportsLabel, type: "bar", data: pts.map((p) => p.export_usd), itemStyle: { color: "#0f766e" } },
        { name: importsLabel, type: "bar", data: pts.map((p) => p.import_usd), itemStyle: { color: "#334e68" } },
      ],
    };
  }, [data, chinese]);

  const reportersChart = useMemo<echarts.EChartsOption>(() => {
    const items = (data?.charts.top_reporters ?? []).slice(0, 8).reverse();
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 110, right: 20, top: 12, bottom: 24 },
      xAxis: {
        type: "value",
        axisLabel: { color: "#64748b", formatter: (v: number) => fmtUsdMillions(v) },
        splitLine: { lineStyle: { color: "#edf0f4" } },
      },
      yAxis: { type: "category", data: items.map((i) => i.name), axisLabel: { color: "#132a42", fontSize: 11 } },
      series: [{ type: "bar", data: items.map((i) => i.value_usd), itemStyle: { color: "#051c2c" } }],
    };
  }, [data]);

  const mirrorChart = useMemo<echarts.EChartsOption>(() => {
    const items = data?.charts.mirror_gaps ?? [];
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 56, right: 16, top: 20, bottom: 48 },
      xAxis: {
        type: "category",
        data: items.map((i) => `${i.pair} (${i.period_key})`),
        axisLabel: { color: "#486581", fontSize: 10, rotate: 15 },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#64748b", formatter: (v: number) => `${v}%` },
        splitLine: { lineStyle: { color: "#edf0f4" } },
      },
      series: [
        {
          type: "bar",
          data: items.map((i) => ({
            value: i.sym_pct_diff ?? 0,
            itemStyle: { color: i.exceeds_trigger ? "#b42318" : "#0f766e" },
          })),
        },
      ],
    };
  }, [data]);

  if (error) {
    return (
      <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-4 text-[#b42318] text-xs">
        {error}
      </div>
    );
  }
  if (!data) {
    return (
      <div className="py-12 text-center text-[#64748b] text-sm">
        {tr("Loading briefing preview…", "正在加载简报预览…")}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="no-print pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-3">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {tr("Publication Preview", "出版物预览")}
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">
            {tr("Executive Briefing Preview", "简报预览")}
          </h1>
          <p className="text-xs text-[#486581] mt-1">
            {chinese ? (
              <>
                暖纸版式（<span className="code-mono">#fcfbf9</span>）· 14 个章节 · 适合打印
              </>
            ) : (
              <>
                Warm-paper layout (<span className="code-mono">#fcfbf9</span>) · 14 sections · Print-ready
              </>
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <a
            href="/api/briefing/html"
            download
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-3 py-2 text-xs font-medium text-[#051c2c] hover:bg-[#f1f4f8]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {tr("HTML Briefing", "HTML 简报")}
          </a>
          <a
            href="/api/exports/csv?bom=true&include_caveats_header=true"
            download
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-3 py-2 text-xs font-medium text-[#051c2c] hover:bg-[#f1f4f8]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {tr("CSV (BOM)", "CSV（带 BOM）")}
          </a>
          <a
            href="/api/exports/json"
            download
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-3 py-2 text-xs font-medium text-[#051c2c] hover:bg-[#f1f4f8]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            JSON
          </a>
          <button
            type="button"
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 rounded-sm bg-[#051c2c] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#132a42]"
          >
            <Printer className="h-3.5 w-3.5" aria-hidden="true" />
            {tr("Print / Save PDF", "打印 / 保存 PDF")}
          </button>
        </div>
      </div>

      {/* Editorial Paper Container */}
      <article className="briefing-paper mx-auto max-w-4xl rounded-sm border border-[#dedad0] bg-[#fcfbf9] text-[#132a42] p-6 sm:p-10 space-y-8">
        <header className="border-b-2 border-[#051c2c] pb-6 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="code-mono text-[10px] uppercase tracking-[0.16em] text-[#486581]">
              {tr("Global Memory Industry Intelligence", "全球存储产业情报")}
            </span>
            <EvidenceLabel
              label={data.snapshot_meta.is_synthetic ? "SYNTHETIC DEMO" : data.snapshot_meta.data_label}
            />
          </div>
          <h2 className="text-2xl sm:text-3xl font-editorial tracking-tight text-[#051c2c]">
            {data.title}
          </h2>
          <p className="text-xs text-[#52606d] code-mono">
            {tr("Snapshot:", "快照：")} {data.snapshot_meta.snapshot_id ?? "none"} ·{" "}
            {tr("Generated:", "生成时间：")} {data.snapshot_meta.created_ts ?? "N/A"} ·{" "}
            {tr("Sections:", "章节数：")} {data.section_count}
          </p>
          {data.snapshot_meta.is_synthetic && (
            <div className="mt-3 rounded-sm border border-[#e5cfa0] border-l-4 border-l-[#9a6700] bg-[#fdf6e7] px-3 py-2 text-xs font-medium text-[#5c3d00]">
              {tr("WARNING:", "警告：")} {data.snapshot_meta.banner_text}
            </div>
          )}
          {!data.snapshot_meta.is_synthetic &&
            data.snapshot_meta.data_label.toUpperCase() === "REAL_PARTIAL" && (
              <div className="mt-3 rounded-sm border border-[#b8c4d0] border-l-4 border-l-[#1d4ed8] bg-[#eef3f8] px-3 py-2 text-xs text-[#132a42] space-y-1">
                <div className="font-semibold text-[#051c2c]">
                  {tr("PARTIAL COVERAGE NOTICE", "部分覆盖提示")} (REAL_PARTIAL): {data.snapshot_meta.banner_text}
                </div>
                {data.snapshot_meta.coverage_summary?.scope_note && (
                  <div className="text-[#334e68]">{data.snapshot_meta.coverage_summary.scope_note}</div>
                )}
                {data.snapshot_meta.source_vintages &&
                  Object.keys(data.snapshot_meta.source_vintages).length > 0 && (
                    <div className="code-mono text-[10px] text-[#334e68]">
                      {tr("Vintages:", "数据版本：")}{" "}
                      {Object.entries(data.snapshot_meta.source_vintages)
                        .sort(([a], [b]) => a.localeCompare(b))
                        .map(([src, vint]) => `${src}=${vint}`)
                        .join(", ")}
                    </div>
                  )}
                {data.snapshot_meta.warnings.length > 0 && (
                  <div className="text-[#5c3d00]">{data.snapshot_meta.warnings.join(" | ")}</div>
                )}
              </div>
            )}
        </header>

        <div className="space-y-6">
          {data.sections.map((section) => (
            <section
              key={section.id}
              className="border-b border-[#e8e4da] pb-5 last:border-b-0 last:pb-0 space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-base font-editorial text-[#051c2c]">
                  <span className="code-mono text-[#64748b] mr-2 text-sm">
                    {String(section.number).padStart(2, "0")}.
                  </span>
                  {section.title}
                </h3>
                <EvidenceLabel label={section.label} />
              </div>
              <p className="text-sm leading-relaxed text-[#334e68]">{section.content}</p>
              {section.highlights.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-[#486581] space-y-1">
                  {section.highlights.map((h, idx) => (
                    <li key={idx}>{h}</li>
                  ))}
                </ul>
              )}

              {section.chart_ref === "monthly_trend" && (
                <div className="pt-2 rounded-sm border border-[#dedad0] bg-white p-3">
                  <EChartBox option={trendChart} height={220} />
                </div>
              )}
              {section.chart_ref === "top_reporters" && (
                <div className="pt-2 rounded-sm border border-[#dedad0] bg-white p-3">
                  <EChartBox option={reportersChart} height={210} />
                </div>
              )}
              {section.chart_ref === "mirror_gaps" && data.charts.mirror_gaps.length > 0 && (
                <div className="pt-2 rounded-sm border border-[#dedad0] bg-white p-3">
                  <EChartBox option={mirrorChart} height={210} />
                </div>
              )}
            </section>
          ))}
        </div>
      </article>
    </div>
  );
}
