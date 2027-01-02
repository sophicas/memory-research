import { useI18n } from "../i18n";
import { useEffect, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, Info } from "lucide-react";
import { api } from "../lib/api";
import { fmtSignedPct, fmtUsd } from "../lib/format";
import { StatusBadge } from "../components/StatusBadge";
import type { MirrorResponse } from "../types";

export function MirrorPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [data, setData] = useState<MirrorResponse | null>(null);
  const [discrepancyOnly, setDiscrepancyOnly] = useState(false);
  const [activeTab, setActiveTab] = useState<"valid" | "unmatched">("valid");
  const [errorTypeFilter, setErrorTypeFilter] = useState<"all" | "large_gap" | "spread" | "ok">("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(100);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let current = true;
    api
      .mirror({ discrepancy_only: discrepancyOnly, search: search || undefined, page, page_size: pageSize })
      .then((res) => {
        if (current) {
          setError(null);
          setData(res);
        }
      })
      .catch((err) => {
        if (current) {
          setError(err instanceof Error ? err.message : tr("Failed to load mirror data", "镜像数据加载失败"));
        }
      });
    return () => {
      current = false;
    };
  }, [discrepancyOnly, search, page, pageSize, retry]);

  const isValidPair = (p: MirrorResponse["pairs"][number]) => {
    const st = (p.compatibility_status || "").toLowerCase();
    return (
      p.reporter_value_usd !== null &&
      p.partner_value_usd !== null &&
      !st.includes("unmatched") &&
      !st.includes("incompatible")
    );
  };
  const validPairs = (data?.pairs ?? []).filter(isValidPair);
  const unmatchedPairs = (data?.pairs ?? []).filter((p) => !isValidPair(p));

  const classifyError = (p: MirrorResponse["pairs"][number]) => {
    const pct = Math.abs(p.sym_pct_diff ?? 0);
    if (pct >= 10) return "large_gap";
    if (pct >= 2) return "spread";
    return "ok";
  };

  const errorCounts = useMemo(() => {
    let large = 0;
    let spread = 0;
    let ok = 0;
    for (const p of validPairs) {
      const c = classifyError(p);
      if (c === "large_gap") large += 1;
      else if (c === "spread") spread += 1;
      else ok += 1;
    }
    return { large, spread, ok, unmatched: unmatchedPairs.length };
  }, [validPairs, unmatchedPairs]);

  const displayedPairs =
    activeTab === "valid"
      ? validPairs.filter((p) => errorTypeFilter === "all" || classifyError(p) === errorTypeFilter)
      : unmatchedPairs;

  const pagePairsCount = (data?.pairs ?? []).length;
  const totalMatching = data?.total_count ?? 0;
  const totalPages = Math.max(1, Math.ceil(totalMatching / pageSize));

  // Hoist any repeated boilerplate freight/insurance note above the table once.
  const commonFreightNote = useMemo(() => {
    const counts = new Map<string, number>();
    for (const p of displayedPairs) {
      const note = p.freight_insurance_note?.trim();
      if (note) counts.set(note, (counts.get(note) ?? 0) + 1);
    }
    let best: string | null = null;
    let bestCount = 0;
    for (const [note, count] of counts) {
      if (count > bestCount) {
        best = note;
        bestCount = count;
      }
    }
    return bestCount >= 2 ? best : null;
  }, [displayedPairs]);

  const downloadFile = (format: "csv" | "json") => {
    const rows = displayedPairs;
    let content = "";
    let mime = "application/json";
    if (format === "json") {
      content = JSON.stringify(rows, null, 2);
    } else {
      mime = "text/csv;charset=utf-8";
      const cols = [
        "period_key",
        "reporter_entity_id",
        "partner_entity_id",
        "product_equivalence_key",
        "reporter_value_usd",
        "partner_value_usd",
        "abs_diff_usd",
        "sym_pct_diff",
        "compatibility_status",
      ] as const;
      const lines = [cols.join(",")];
      for (const r of rows) {
        lines.push(
          cols
            .map((k) => `"${String(r[k] ?? "").replace(/"/g, '""')}"`)
            .join(",")
        );
      }
      content = lines.join("\n");
    }
    const blob = new Blob([content], { type: mime });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `mirror_discrepancies_${activeTab}_${errorTypeFilter}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {tr("Data Quality & Verification", "数据质量与核对")}
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">
            {tr("Trade Data Verification", "双边贸易核对")}
          </h1>
          <p className="text-xs text-[#486581] mt-1 inline-flex items-center gap-1.5">
            <span>
              {tr(
                "Cross-checks Country A's reported exports against Country B's reported imports for the same month and product.",
                "交叉核对同一月份与产品下 A 国出口申报与 B 国进口申报之间的差异。"
              )}
            </span>
            <span
              title={tr(
                "Why gaps happen: CIF (importer) includes freight/insurance (+2–8% typical), transit/re-export hubs (NL/HK/SG), shipping month cut-offs, or HS classification differences.",
                "差异原因：进口方 (CIF) 含运保费（通常 +2–8%）、转口枢纽（荷/港/新）、船期跨月以及 HS 分类差异。"
              )}
              className="text-[#64748b] cursor-help"
            >
              <Info className="h-3.5 w-3.5" aria-hidden="true" />
            </span>
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <input
            type="text"
            aria-label={tr("Filter pairs or status", "筛选配对或状态")}
            placeholder={tr("Filter pairs or status…", "筛选配对或状态…")}
            value={search}
            onChange={(e) => { setPage(1); setSearch(e.target.value); }}
            className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42] placeholder:text-[#64748b]"
          />
          <label className="inline-flex items-center gap-1.5 rounded-sm border border-[#dde2e8] bg-white px-2.5 py-1.5 text-[#486581]">
            <span>{tr("Rows:", "每页：")}</span>
            <select
              value={String(pageSize)}
              onChange={(e) => { setPage(1); setPageSize(Number(e.target.value)); }}
              className="bg-transparent font-medium text-[#132a42] outline-none"
            >
              {[25, 50, 100, 250, 500].map((n) => (
                <option key={n} value={String(n)}>
                  {n}
                </option>
              ))}
            </select>
          </label>
          <label className="inline-flex items-center gap-1.5 rounded-sm border border-[#dde2e8] bg-white px-3 py-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={discrepancyOnly}
              onChange={(e) => { setPage(1); setDiscrepancyOnly(e.target.checked); }}
              className="accent-[#051c2c]"
            />
            <span className="text-[#132a42]">{tr("Flagged ≥10% only", "仅显示 ≥10% 异常")}</span>
          </label>
          <button
            type="button"
            onClick={() => downloadFile("csv")}
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 font-medium text-[#132a42] hover:bg-[#f1f5f9]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            CSV
          </button>
          <button
            type="button"
            onClick={() => downloadFile("json")}
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 font-medium text-[#132a42] hover:bg-[#f1f5f9]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            JSON
          </button>
        </div>
      </div>

      {/* Clickable Discrepancy Type Cards (scoped to current page) */}
      <div className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#486581]">
          <span className="font-medium text-[#051c2c]">
            {tr(
              `Current page breakdown (page ${page} of ${totalPages} · ${pagePairsCount.toLocaleString()} loaded rows of ${totalMatching.toLocaleString()} matching)`,
              `当前页分布（第 ${page} / ${totalPages} 页 · 本页已加载 ${pagePairsCount.toLocaleString()} 条，共 ${totalMatching.toLocaleString()} 条匹配）`
            )}
          </span>
          <span>
            {tr(
              "Dataset-wide totals appear in the table header below.",
              "数据集全局统计见下方表格标题栏。"
            )}
          </span>
        </div>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          {([
            {
              key: "large_gap" as const,
              tab: "valid" as const,
              label: tr("Large Gap (≥ 10%)", "显著差异 (≥ 10%)"),
              count: errorCounts.large,
              hint: tr("Re-exports, timing, or HS mismatch", "转口、船期或 HS 口径差异"),
              accent: "border-l-[#b42318] text-[#b42318]",
            },
            {
              key: "spread" as const,
              tab: "valid" as const,
              label: tr("FOB/CIF Band (2–10%)", "运保费区间 (2–10%)"),
              count: errorCounts.spread,
              hint: tr("Normal freight & insurance spread", "正常运保费差异区间"),
              accent: "border-l-[#9a6700] text-[#9a6700]",
            },
            {
              key: "ok" as const,
              tab: "valid" as const,
              label: tr("Close Match (< 2%)", "高度一致 (< 2%)"),
              count: errorCounts.ok,
              hint: tr("Both reporters closely agree", "双边申报高度一致"),
              accent: "border-l-[#0f766e] text-[#0f766e]",
            },
            {
              key: "all" as const,
              tab: "unmatched" as const,
              label: tr("Missing Counterpart", "缺少对手方申报"),
              count: errorCounts.unmatched,
              hint: tr("Only one side reports directly", "仅单方直报，无法对账"),
              accent: "border-l-[#486581] text-[#334e68]",
            },
          ]).map((card) => {
            const active =
              card.tab === "unmatched"
                ? activeTab === "unmatched"
                : activeTab === "valid" && errorTypeFilter === card.key;
            return (
              <button
                key={card.label}
                type="button"
                aria-pressed={active}
                onClick={() => {
                  setActiveTab(card.tab);
                  setErrorTypeFilter(card.tab === "valid" ? (active ? "all" : card.key) : "all");
                }}
                className={`text-left rounded-sm border border-l-4 bg-white p-3.5 transition-colors ${card.accent} ${
                  active ? "border-[#051c2c] ring-1 ring-[#051c2c]/20" : "border-[#dde2e8] hover:bg-[#fafbfc]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-[#486581]">
                    {card.label}
                  </div>
                  <span className="shrink-0 rounded-sm border border-[#dde2e8] bg-[#f7f8fa] px-1.5 py-0.5 text-[10px] font-medium text-[#475569]">
                    {tr("This page", "本页")}
                  </span>
                </div>
                <div className="mt-1 font-editorial text-2xl tabular-nums">{card.count.toLocaleString()}</div>
                <div className="mt-0.5 text-[10px] text-[#475569]">{card.hint}</div>
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-4 text-[#b42318] text-xs flex flex-wrap items-center justify-between gap-3">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetry((n) => n + 1)}
            className="rounded-sm border border-[#f3c6c2] bg-white px-3 py-1.5 font-medium text-[#b42318] hover:bg-[#fef3f2]"
          >
            {tr("Retry", "重试")}
          </button>
        </div>
      )}

      {/* Valid vs Unmatched/Incompatible Tab Bar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-[#dde2e8] pb-2">
        <button
          type="button"
          onClick={() => setActiveTab("valid")}
          className={`rounded-sm px-3 py-1.5 text-xs font-medium border transition-colors ${
            activeTab === "valid"
              ? "bg-[#051c2c] text-white border-[#051c2c]"
              : "bg-white text-[#334e68] border-[#dde2e8] hover:bg-[#f7f8fa]"
          }`}
        >
          {tr(`Valid Mirror Pairs (${validPairs.length})`, `有效镜像配对（${validPairs.length}）`)}
        </button>
        <button
          type="button"
          onClick={() => setActiveTab("unmatched")}
          className={`rounded-sm px-3 py-1.5 text-xs font-medium border transition-colors ${
            activeTab === "unmatched"
              ? "bg-[#9a6700] text-white border-[#9a6700]"
              : "bg-white text-[#5c3d00] border-[#e5cfa0] hover:bg-[#fdf6e7]"
          }`}
        >
          {tr(`Unmatched / Incompatible (${unmatchedPairs.length})`, `未匹配 / 不兼容（${unmatchedPairs.length}）`)}
        </button>
      </div>

      {/* Single shared reconciliation / FOB-CIF explanation instead of repeating in every row */}
      <div className="rounded-sm border border-[#dde2e8] bg-[#f8fafc] px-4 py-2.5 text-xs text-[#334e68] flex items-start gap-2">
        <Info className="h-3.5 w-3.5 shrink-0 mt-0.5 text-[#475569]" aria-hidden="true" />
        <p>
          <strong className="font-semibold text-[#051c2c]">{tr("Valuation & reconciliation:", "估价口径与对账说明：")}</strong>{" "}
          {chinese
            ? "未进行隐式平差或 FOB/CIF 调整；出口方（通常为 FOB）与进口方（通常为 CIF）申报口径保持分列。运保费通常可解释部分“进口 > 出口”差异。"
            : (commonFreightNote ??
              data?.reconciliation_policy ??
              "No silent reconciliation or FOB/CIF adjustment is applied. Reporter (typically FOB) and partner (typically CIF) bases remain explicitly separated.")}
        </p>
      </div>

      {/* Analytical Table */}
      <div className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-2.5 bg-[#f7f8fa] border-b border-[#dde2e8] flex flex-wrap items-center justify-between gap-2 text-xs text-[#486581]">
          <span>
            {chinese ? (
              <>
                本页当前标签 <strong className="text-[#051c2c]">{displayedPairs.length.toLocaleString()}</strong> 条 · 数据集全部记录：{" "}
                <strong className="text-[#051c2c]">{data?.counts?.valid_pair_count?.toLocaleString() ?? "—"}</strong> 条有效 ·{" "}
                {data?.counts?.eligible_trigger_count?.toLocaleString() ?? "—"} 条符合触发条件 ·{" "}
                {data?.counts?.incompatible_count?.toLocaleString() ?? "—"} 条不兼容 ·{" "}
                {data?.counts?.unmatched_count?.toLocaleString() ?? "—"} 条未匹配
              </>
            ) : (
              <>
                Showing <strong className="text-[#051c2c]">{displayedPairs.length.toLocaleString()}</strong> on this page · All records (dataset total):{" "}
                <strong className="text-[#051c2c]">{data?.counts?.valid_pair_count?.toLocaleString() ?? "—"}</strong> valid ·{" "}
                {data?.counts?.eligible_trigger_count?.toLocaleString() ?? "—"} eligible ·{" "}
                {data?.counts?.incompatible_count?.toLocaleString() ?? "—"} incompatible ·{" "}
                {data?.counts?.unmatched_count?.toLocaleString() ?? "—"} unmatched
              </>
            )}
          </span>
          <span className="code-mono text-[#5c3d00] bg-[#fdf6e7] border border-[#e5cfa0] px-2 py-0.5 rounded-sm">
            {tr("All records flagged ≥10%:", "全部记录 ≥10% 异常：")} {(data?.flagged_count ?? 0).toLocaleString()}
          </span>
        </div>
        <div className="overflow-x-auto" role="region" tabIndex={0} aria-label={tr("Mirror comparison table", "镜像对比表格")}>
          <table className="w-full text-xs border-collapse">
            <thead className="bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2.5 text-left font-semibold">{tr("Period", "时期")}</th>
                <th className="px-3 py-2.5 text-left font-semibold">{tr("Pair (Reporter ↔ Partner)", "配对（报告方 ↔ 伙伴方）")}</th>
                <th className="px-3 py-2.5 text-left font-semibold">{tr("Product / Rev", "产品 / 修订版")}</th>
                <th className="px-3 py-2.5 text-right font-semibold">{tr("Reporter Value", "报告方金额")}</th>
                <th className="px-3 py-2.5 text-right font-semibold">{tr("Partner Value", "伙伴方金额")}</th>
                <th className="px-3 py-2.5 text-right font-semibold">{tr("Abs Diff", "绝对差额")}</th>
                <th className="px-3 py-2.5 text-right font-semibold">{tr("Sym % Diff", "对称百分比差异")}</th>
                <th className="px-3 py-2.5 text-left font-semibold">{tr("Compatibility", "兼容性状态")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {displayedPairs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-[#64748b]">
                    {activeTab === "valid"
                      ? tr("No valid mirror comparison pairs match the filter.", "没有符合筛选条件的有效镜像配对。")
                      : tr("No unmatched or incompatible rows match the filter.", "没有符合筛选条件的未匹配或不兼容记录。")}
                  </td>
                </tr>
              ) : (
                displayedPairs.map((p, idx) => (
                  <tr
                    key={`${p.reporter_obs_id}-${p.partner_obs_id}-${idx}`}
                    className={p.exceeds_trigger ? "bg-[#fdf6e7]/40" : "hover:bg-[#f7f8fa]"}
                  >
                    <td className="px-3 py-2.5 code-mono text-[#486581]">{p.period_key}</td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold code-mono text-[#051c2c]">
                        {p.reporter_entity_id} ↔ {p.partner_entity_id}
                      </div>
                      {p.freight_insurance_note && p.freight_insurance_note.trim() !== commonFreightNote && (
                        <div className="text-[10px] text-[#475569] mt-0.5">
                          {p.freight_insurance_note}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5 code-mono text-[#334e68]">
                      {p.product_equivalence_key} / {p.classification_revision}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="tabular-nums font-semibold text-[#051c2c]">
                        {fmtUsd(p.reporter_value_usd)}
                      </div>
                      <span className="inline-block mt-0.5 code-mono text-[10px] px-1.5 py-0.2 rounded-sm bg-[#f0f7f6] text-[#0f766e] border border-[#b8dcd8]">
                        {p.reporter_basis ?? "UNKNOWN"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="tabular-nums font-semibold text-[#051c2c]">
                        {fmtUsd(p.partner_value_usd)}
                      </div>
                      <span className="inline-block mt-0.5 code-mono text-[10px] px-1.5 py-0.2 rounded-sm bg-[#f1f5f9] text-[#334e68] border border-[#cbd5e1]">
                        {p.partner_basis ?? "UNKNOWN"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-[#334e68]">
                      {fmtUsd(p.abs_diff_usd)}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <span
                        className={`inline-flex items-center gap-1 tabular-nums font-semibold code-mono ${
                          p.exceeds_trigger ? "text-[#b42318]" : "text-[#0f766e]"
                        }`}
                      >
                        {p.exceeds_trigger ? (
                          <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
                        ) : (
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                        {fmtSignedPct(p.sym_pct_diff)}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      <StatusBadge status={p.compatibility_status} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        {(data?.total_count ?? 0) > pageSize && (
          <div className="px-4 py-2.5 bg-[#f7f8fa] border-t border-[#dde2e8] flex items-center justify-between text-xs text-[#486581]">
            <span>
              {tr("Page", "第")} <strong className="text-[#051c2c]">{page}</strong> /{" "}
              <strong className="text-[#051c2c]">{Math.max(1, Math.ceil((data?.total_count ?? 0) / pageSize))}</strong>{" "}
              · {(data?.total_count ?? 0).toLocaleString()} {tr("matching records", "条匹配记录")}
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 text-[#132a42] disabled:opacity-40 hover:bg-[#edf0f4]"
              >
                {tr("Previous", "上一页")}
              </button>
              <button
                type="button"
                disabled={page * pageSize >= (data?.total_count ?? 0)}
                onClick={() => setPage((p) => p + 1)}
                className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1 text-[#132a42] disabled:opacity-40 hover:bg-[#edf0f4]"
              >
                {tr("Next", "下一页")}
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
