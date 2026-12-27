import { useEffect, useMemo, useState } from "react";
import type * as echarts from "echarts";
import { Printer } from "lucide-react";
import { api } from "../lib/api";
import { fmtUsdMillions } from "../lib/format";
import { EChartBox } from "../components/EChartBox";
import type { BriefingResponse } from "../types";

function EvidenceLabel({ label }: { label: string }) {
  const upper = label.toUpperCase();
  let cls = "bg-stone-200 text-stone-800 border-stone-400";
  if (upper.includes("SYNTHETIC")) cls = "bg-amber-200 text-amber-950 border-amber-500";
  else if (upper.includes("OBSERVED")) cls = "bg-emerald-100 text-emerald-900 border-emerald-400";
  else if (upper.includes("CALCULATED")) cls = "bg-sky-100 text-sky-900 border-sky-400";
  else if (upper.includes("ESTIMATED")) cls = "bg-orange-100 text-orange-900 border-orange-400";
  else if (upper.includes("INTERPRETATION")) cls = "bg-violet-100 text-violet-900 border-violet-400";

  return (
    <span className={`code-mono text-[10px] font-bold px-2 py-0.5 rounded border whitespace-nowrap ${cls}`}>
      {label}
    </span>
  );
}

export function BriefingPage() {
  const [data, setData] = useState<BriefingResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .briefing()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load briefing"));
  }, []);

  const trendChart = useMemo<echarts.EChartsOption>(() => {
    const pts = data?.charts.monthly_trend ?? [];
    return {
      tooltip: { trigger: "axis" },
      legend: { data: ["Exports", "Imports"], textStyle: { color: "#44403c", fontSize: 11 } },
      grid: { left: 56, right: 16, top: 30, bottom: 26 },
      xAxis: { type: "category", data: pts.map((p) => p.period_key), axisLabel: { color: "#57534e" } },
      yAxis: {
        type: "value",
        axisLabel: { color: "#57534e", formatter: (v: number) => fmtUsdMillions(v) },
        splitLine: { lineStyle: { color: "#e7e5e4" } },
      },
      series: [
        { name: "Exports", type: "bar", data: pts.map((p) => p.export_usd), itemStyle: { color: "#0f766e" } },
        { name: "Imports", type: "bar", data: pts.map((p) => p.import_usd), itemStyle: { color: "#4338ca" } },
      ],
    };
  }, [data]);

  const reportersChart = useMemo<echarts.EChartsOption>(() => {
    const items = (data?.charts.top_reporters ?? []).slice(0, 8).reverse();
    return {
      tooltip: { trigger: "axis" },
      grid: { left: 110, right: 20, top: 12, bottom: 24 },
      xAxis: {
        type: "value",
        axisLabel: { color: "#57534e", formatter: (v: number) => fmtUsdMillions(v) },
        splitLine: { lineStyle: { color: "#e7e5e4" } },
      },
      yAxis: { type: "category", data: items.map((i) => i.name), axisLabel: { color: "#44403c", fontSize: 11 } },
      series: [{ type: "bar", data: items.map((i) => i.value_usd), itemStyle: { color: "#0369a1" } }],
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
        axisLabel: { color: "#57534e", fontSize: 10, rotate: 15 },
      },
      yAxis: {
        type: "value",
        axisLabel: { color: "#57534e", formatter: (v: number) => `${v}%` },
        splitLine: { lineStyle: { color: "#e7e5e4" } },
      },
      series: [
        {
          type: "bar",
          data: items.map((i) => ({
            value: i.sym_pct_diff ?? 0,
            itemStyle: { color: i.exceeds_trigger ? "#b45309" : "#15803d" },
          })),
        },
      ],
    };
  }, [data]);

  if (error) {
    return (
      <div className="rounded border border-rose-500/40 bg-rose-950/30 p-4 text-rose-200 text-xs">
        {error}
      </div>
    );
  }
  if (!data) {
    return <div className="py-12 text-center text-slate-400 text-sm">Loading briefing preview…</div>;
  }

  return (
    <div className="space-y-4">
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Executive Briefing Preview</h1>
          <p className="text-xs text-slate-400">
            Warm-paper layout (<span className="code-mono">#faf7f2</span>) • 14 sections • Print-ready
          </p>
        </div>
        <button
          type="button"
          onClick={() => window.print()}
          className="inline-flex items-center gap-1.5 rounded-md border border-[#243248] bg-[#111827] px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-800"
        >
          <Printer className="h-3.5 w-3.5" aria-hidden="true" />
          Print / Save PDF
        </button>
      </div>

      {/* Warm Paper Editorial Container */}
      <article className="briefing-paper mx-auto max-w-4xl rounded-xl border border-[#e6dfd3] bg-[#faf7f2] text-[#1c1917] shadow-xl p-6 sm:p-10 space-y-8">
        <header className="border-b-2 border-[#d6cbb9] pb-6 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="code-mono text-[11px] uppercase tracking-widest text-stone-600">
              Global Memory Industry Intelligence
            </span>
            <EvidenceLabel
              label={data.snapshot_meta.is_synthetic ? "SYNTHETIC DEMO" : data.snapshot_meta.data_label}
            />
          </div>
          <h2 className="text-2xl sm:text-3xl font-serif font-bold tracking-tight text-stone-900">
            {data.title}
          </h2>
          <p className="text-xs text-stone-600 code-mono">
            Snapshot: {data.snapshot_meta.snapshot_id ?? "none"} • Generated:{" "}
            {data.snapshot_meta.created_ts ?? "N/A"} • Sections: {data.section_count}
          </p>
          {data.snapshot_meta.is_synthetic && (
            <div className="mt-3 rounded border border-amber-500 bg-amber-100 px-3 py-2 text-xs font-semibold text-amber-950">
              WARNING: {data.snapshot_meta.banner_text}
            </div>
          )}
        </header>

        <div className="space-y-6">
          {data.sections.map((section) => (
            <section
              key={section.id}
              className="border-b border-[#e6dfd3] pb-5 last:border-b-0 last:pb-0 space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-base font-serif font-bold text-stone-900">
                  <span className="code-mono text-stone-500 mr-2">
                    {String(section.number).padStart(2, "0")}.
                  </span>
                  {section.title}
                </h3>
                <EvidenceLabel label={section.label} />
              </div>
              <p className="text-sm leading-relaxed text-stone-800">{section.content}</p>
              {section.highlights.length > 0 && (
                <ul className="list-disc pl-5 text-xs text-stone-700 space-y-1">
                  {section.highlights.map((h, idx) => (
                    <li key={idx}>{h}</li>
                  ))}
                </ul>
              )}

              {section.chart_ref === "monthly_trend" && (
                <div className="pt-2 rounded border border-[#e6dfd3] bg-white p-3">
                  <EChartBox option={trendChart} height={220} />
                </div>
              )}
              {section.chart_ref === "top_reporters" && (
                <div className="pt-2 rounded border border-[#e6dfd3] bg-white p-3">
                  <EChartBox option={reportersChart} height={210} />
                </div>
              )}
              {section.chart_ref === "mirror_gaps" && data.charts.mirror_gaps.length > 0 && (
                <div className="pt-2 rounded border border-[#e6dfd3] bg-white p-3">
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
