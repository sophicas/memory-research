import { useEffect, useState } from "react";
import { AlertTriangle, Ban, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { StatusBadge } from "../components/StatusBadge";
import type { EvidenceResponse } from "../types";

export function EvidencePage() {
  const [data, setData] = useState<EvidenceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .evidence()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load evidence"));
  }, []);

  if (error) {
    return (
      <div className="rounded border border-rose-500/40 bg-rose-950/30 p-4 text-rose-200 text-xs">
        {error}
      </div>
    );
  }
  if (!data) {
    return <div className="py-12 text-center text-slate-400 text-sm">Loading evidence catalog…</div>;
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-50">Qualitative Evidence &amp; Discovery Leads</h1>
        <p className="text-xs text-slate-400 mt-0.5">{data.isolation_policy}</p>
      </div>

      {/* Qualitative Sources Cards */}
      <section className="space-y-2.5">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-sky-400" aria-hidden="true" />
          Qualitative Institutional Sources ({data.qualitative_sources.length})
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {data.qualitative_sources.map((src) => {
            const isBlocked = src.status === "blocked";
            return (
              <div
                key={src.source_id}
                className={`rounded-lg border p-4 space-y-2 ${
                  isBlocked
                    ? "border-rose-500/60 bg-rose-950/30"
                    : "border-[#243248] bg-[#111827]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="code-mono text-xs font-bold text-slate-100">{src.source_id}</div>
                    <div className="text-xs text-slate-300">{src.publisher}</div>
                  </div>
                  <StatusBadge status={src.status} />
                </div>
                <p className="text-xs text-slate-300">{src.dataset}</p>
                {isBlocked && (
                  <div className="rounded border border-rose-500/50 bg-rose-950/50 p-2 text-[11px] text-rose-200 flex items-start gap-1.5">
                    <Ban className="h-3.5 w-3.5 shrink-0 mt-0.5" aria-hidden="true" />
                    <span>
                      <strong>BLOCKED:</strong> {src.api_key_requirements ?? "Awaiting approval"}
                      . Named handles remain blank ({src.handles.length}).
                    </span>
                  </div>
                )}
                <div className="pt-2 border-t border-slate-800 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                  <span className="code-mono">Rights: {src.rights_decision}</span>
                  <span className="code-mono">Checklist: {src.rights_items_total} items</span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Discovery Leads (Moneyrecipe marked UNVERIFIED_LEAD) */}
      <section className="space-y-2.5">
        <h2 className="text-sm font-semibold text-amber-300 flex items-center gap-2">
          <AlertTriangle className="h-4 w-4" aria-hidden="true" />
          Unverified Discovery Leads (Excluded from Production)
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {data.leads.map((lead) => (
            <div
              key={lead.lead_id}
              className="rounded-lg border border-orange-500/50 bg-orange-950/25 p-4 space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="font-bold text-slate-100">{lead.name}</div>
                <StatusBadge status={lead.status} />
              </div>
              <p className="text-xs text-slate-300">{lead.summary}</p>
              <p className="text-[11px] text-orange-200/90">{lead.reason}</p>
              <div className="code-mono text-[10px] text-slate-400">
                excluded_from_production: {String(lead.excluded_from_production)} • Ref:{" "}
                {lead.reference_doc}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Full Source Catalog & Rights Checklist Matrix */}
      <section className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200">
          <h2 className="text-sm font-semibold text-slate-900">
            Complete Source Catalogue &amp; 16-Item Rights Summary ({data.catalog_sources.length})
          </h2>
        </div>
        <div className="overflow-x-auto max-h-[420px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-slate-100 border-b border-slate-300 text-slate-700">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">Source ID</th>
                <th className="px-3 py-2 text-left font-semibold">Module</th>
                <th className="px-3 py-2 text-center font-semibold">Tier</th>
                <th className="px-3 py-2 text-left font-semibold">Status</th>
                <th className="px-3 py-2 text-left font-semibold">Rights Decision</th>
                <th className="px-3 py-2 text-left font-semibold">Publisher</th>
                <th className="px-3 py-2 text-left font-semibold">Auth / Key</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {data.catalog_sources.map((src) => (
                <tr key={src.source_id} className={src.status === "blocked" ? "bg-rose-50/70" : "hover:bg-slate-50"}>
                  <td className="px-3 py-2 code-mono font-medium">{src.source_id}</td>
                  <td className="px-3 py-2 code-mono text-slate-600">{src.module}</td>
                  <td className="px-3 py-2 text-center tabular-nums">{src.authority_tier ?? "—"}</td>
                  <td className="px-3 py-2"><StatusBadge status={src.status} /></td>
                  <td className="px-3 py-2"><StatusBadge status={src.rights_decision} /></td>
                  <td className="px-3 py-2">{src.publisher}</td>
                  <td className="px-3 py-2 text-[11px] text-slate-600 max-w-xs truncate">
                    {src.api_key_requirements ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
