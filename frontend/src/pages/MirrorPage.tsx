import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { api } from "../lib/api";
import { fmtSignedPct, fmtUsd } from "../lib/format";
import { StatusBadge } from "../components/StatusBadge";
import type { MirrorResponse } from "../types";

export function MirrorPage() {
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
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-50">Mirror Comparison Explorer</h1>
          <p className="text-xs text-slate-400">
            Strict 8-key paired bilateral flows • FOB &amp; CIF kept explicitly separate • Trigger ≥ 10.0%
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <input
            type="text"
            placeholder="Filter pairs or status…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="rounded border border-[#243248] bg-slate-950 px-2.5 py-1.5 text-slate-100"
          />
          <label className="inline-flex items-center gap-1.5 rounded border border-[#243248] bg-[#111827] px-3 py-1.5 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={discrepancyOnly}
              onChange={(e) => setDiscrepancyOnly(e.target.checked)}
              className="accent-amber-400"
            />
            <span className="text-slate-200">Flagged ≥10% only</span>
          </label>
        </div>
      </div>

      {/* Policy & Freight/Insurance Informational Banners */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs text-amber-100 flex items-start gap-2.5">
          <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <div className="font-semibold text-amber-300">No Silent Reconciliation Policy</div>
            <p className="mt-0.5 text-amber-100/90">
              {data?.reconciliation_policy ??
                "Reporter (FOB) and partner (CIF) values are never averaged, adjusted, or silently reconciled."}
            </p>
          </div>
        </div>
        <div className="rounded-lg border border-sky-500/40 bg-sky-500/10 p-3.5 text-xs text-sky-100 flex items-start gap-2.5">
          <Info className="h-4 w-4 text-sky-400 shrink-0 mt-0.5" aria-hidden="true" />
          <div>
            <div className="font-semibold text-sky-300">Informational Freight &amp; Insurance Note</div>
            <p className="mt-0.5 text-sky-100/90">
              {data?.freight_insurance_note ??
                "Reference freight/insurance bands (approx. 2%–8%) are informational only and never subtracted."}
            </p>
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-950/30 p-4 text-rose-200 text-xs">
          {error}
        </div>
      )}

      {/* Light Analytical Table */}
      <div className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
        <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
          <span>
            Showing <strong>{data?.total_count ?? 0}</strong> of{" "}
            <strong>{data?.all_pairs_count ?? 0}</strong> strict 8-key pairs
          </span>
          <span className="code-mono text-amber-800 bg-amber-100 border border-amber-300 px-2 py-0.5 rounded">
            Flagged ≥10%: {data?.flagged_count ?? 0}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead className="bg-slate-100 border-b border-slate-300 text-slate-700">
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
            <tbody className="divide-y divide-slate-200">
              {(data?.pairs ?? []).length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-8 text-center text-slate-500">
                    No mirror comparison pairs match the filter.
                  </td>
                </tr>
              ) : (
                (data?.pairs ?? []).map((p, idx) => (
                  <tr
                    key={`${p.reporter_obs_id}-${p.partner_obs_id}-${idx}`}
                    className={p.exceeds_trigger ? "bg-amber-50/70" : "hover:bg-slate-50"}
                  >
                    <td className="px-3 py-2.5 code-mono">{p.period_key}</td>
                    <td className="px-3 py-2.5">
                      <div className="font-semibold code-mono">
                        {p.reporter_entity_id} ↔ {p.partner_entity_id}
                      </div>
                      <div className="text-[10px] text-slate-500 mt-0.5">
                        {p.freight_insurance_note ?? "No adjustment applied"}
                      </div>
                    </td>
                    <td className="px-3 py-2.5 code-mono text-slate-700">
                      {p.product_equivalence_key} / {p.classification_revision}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="tabular-nums font-semibold">{fmtUsd(p.reporter_value_usd)}</div>
                      <span className="inline-block mt-0.5 code-mono text-[10px] px-1.5 py-0.2 rounded bg-teal-100 text-teal-900 border border-teal-300">
                        {p.reporter_basis ?? "UNKNOWN"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <div className="tabular-nums font-semibold">{fmtUsd(p.partner_value_usd)}</div>
                      <span className="inline-block mt-0.5 code-mono text-[10px] px-1.5 py-0.2 rounded bg-indigo-100 text-indigo-900 border border-indigo-300">
                        {p.partner_basis ?? "UNKNOWN"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right tabular-nums text-slate-700">
                      {fmtUsd(p.abs_diff_usd)}
                    </td>
                    <td className="px-3 py-2.5 text-right">
                      <span
                        className={`inline-flex items-center gap-1 tabular-nums font-bold code-mono ${
                          p.exceeds_trigger ? "text-amber-800" : "text-emerald-700"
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
