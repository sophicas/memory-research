import { useI18n } from "../i18n";
import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { api } from "../lib/api";
import { fmtSignedPct, fmtUsd } from "../lib/format";
import { StatusBadge } from "../components/StatusBadge";
import type { MirrorResponse } from "../types";

export function MirrorPage() {
  const { chinese } = useI18n();
  const [data, setData] = useState<MirrorResponse | null>(null);
  const [discrepancyOnly, setDiscrepancyOnly] = useState(false);
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .mirror({ discrepancy_only: discrepancyOnly, search: search || undefined })
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load mirror data"));
  }, [discrepancyOnly, search]);

  return (
    <div className="space-y-5">
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {chinese ? "双边核对诊断" : "Bilateral Reconciliation Diagnostics"}
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">{chinese ? "镜像贸易比较" : <>Mirror Comparison Explorer</>}</h1>
          <p className="text-xs text-[#486581] mt-1">
            {chinese
              ? "严格 8 键配对双边流向 · FOB 与 CIF 明确分离 · 触发阈值 ≥ 10.0%"
              : "Strict 8-key paired bilateral flows · FOB & CIF kept explicitly separate · Trigger ≥ 10.0%"}
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <input
            type="text"
            placeholder={chinese ? "筛选配对或状态…" : "Filter pairs or status…"}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42] placeholder:text-[#64748b]"
          />
          <label className="inline-flex items-center gap-1.5 rounded-sm border border-[#dde2e8] bg-white px-3 py-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={discrepancyOnly}
              onChange={(e) => setDiscrepancyOnly(e.target.checked)}
              className="accent-[#051c2c]"
            />
            <span className="text-[#132a42]">{chinese ? "仅显示 ≥10% 异常" : "Flagged ≥10% only"}</span>
          </label>
        </div>
      </div>

      {/* Policy & Freight/Insurance Informational Banners */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-sm border border-[#e5cfa0] border-l-2 border-l-[#9a6700] bg-[#fdf6e7] p-3.5 text-xs text-[#5c3d00] flex items-start gap-2.5">
          <AlertTriangle className="h-4 w-4 text-[#9a6700] shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <div className="font-semibold">No Silent Reconciliation Policy</div>
            <p className="mt-0.5 text-[#6b4a0e]">
              {data?.reconciliation_policy ??
                "Reporter (FOB) and partner (CIF) values are never averaged, adjusted, or silently reconciled."}
            </p>
          </div>
        </div>
        <div className="rounded-sm border border-[#dde2e8] border-l-2 border-l-[#334e68] bg-white p-3.5 text-xs text-[#334e68] flex items-start gap-2.5">
          <Info className="h-4 w-4 text-[#334e68] shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <div className="font-semibold text-[#051c2c]">Informational Freight &amp; Insurance Note</div>
            <p className="mt-0.5 text-[#486581]">
              {data?.freight_insurance_note ??
                "Reference freight/insurance bands (approx. 2%–8%) are informational only and never subtracted."}
            </p>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-4 text-[#b42318] text-xs">
          {error}
        </div>
      )}

      {/* Analytical Table */}
      <div className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-2.5 bg-[#f7f8fa] border-b border-[#dde2e8] flex flex-wrap items-center justify-between gap-2 text-xs text-[#486581]">
          <span>
            Showing <strong className="text-[#051c2c]">{data?.total_count ?? 0}</strong> of{" "}
            <strong className="text-[#051c2c]">{data?.counts?.valid_pair_count ?? "—"}</strong> valid · {data?.counts?.eligible_trigger_count ?? "—"} eligible · {data?.counts?.incompatible_count ?? "—"} incompatible · {data?.counts?.unmatched_count ?? "—"} unmatched
          </span>
          <span className="code-mono text-[#9a6700] bg-[#fdf6e7] border border-[#e5cfa0] px-2 py-0.5 rounded-sm">
            Flagged ≥10%: {data?.flagged_count ?? 0}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead className="bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2.5 text-left font-semibold">Period</th>
                <th className="px-3 py-2.5 text-left font-semibold">Pair (Reporter ↔ Partner)</th>
                <th className="px-3 py-2.5 text-left font-semibold">Product / Rev</th>
                <th className="px-3 py-2.5 text-right font-semibold">Reporter Value</th>
                <th className="px-3 py-2.5 text-right font-semibold">Partner Value</th>
                <th className="px-3 py-2.5 text-right font-semibold">Abs Diff</th>
                <th className="px-3 py-2.5 text-right font-semibold">Sym % Diff</th>
                <th className="px-3 py-2.5 text-left font-semibold">Compatibility</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {(data?.pairs ?? []).length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-[#64748b]">
                    No mirror comparison pairs match the filter.
                  </td>
                </tr>
              ) : (
                (data?.pairs ?? []).map((p, idx) => (
                  <tr
                    key={`${p.reporter_obs_id}-${p.partner_obs_id}-${idx}`}
                    className={p.exceeds_trigger ? "bg-[#fdf6e7]/40" : "hover:bg-[#f7f8fa]"}
                  >
                    <td className="px-3 py-2.5 code-mono text-[#486581]">{p.period_key}</td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold code-mono text-[#051c2c]">
                        {p.reporter_entity_id} ↔ {p.partner_entity_id}
                      </div>
                      <div className="text-[10px] text-[#64748b] mt-0.5">
                        {p.freight_insurance_note ?? "No adjustment applied"}
                      </div>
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
      </div>
    </div>
  );
}
