import { useEffect, useMemo, useState } from "react";
import { BookOpen, Calculator, CheckSquare, Search } from "lucide-react";
import { api } from "../lib/api";
import { StatusBadge } from "../components/StatusBadge";
import type { MethodologyResponse } from "../types";

export function MethodologyPage() {
  const [data, setData] = useState<MethodologyResponse | null>(null);
  const [glossarySearch, setGlossarySearch] = useState("");
  const [domainFilter, setDomainFilter] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .methodology()
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load methodology"));
  }, []);

  const filteredTerms = useMemo(() => {
    const terms = data?.glossary.terms ?? [];
    const q = glossarySearch.trim().toLowerCase();
    return terms.filter((t) => {
      if (domainFilter && t.domain !== domainFilter) return false;
      if (!q) return true;
      return (
        t.en.toLowerCase().includes(q) ||
        t.zh_cn.toLowerCase().includes(q) ||
        t.key.toLowerCase().includes(q) ||
        t.definition_en.toLowerCase().includes(q)
      );
    });
  }, [data, glossarySearch, domainFilter]);

  if (error) {
    return (
      <div className="rounded border border-rose-500/40 bg-rose-950/30 p-4 text-rose-200 text-xs">
        {error}
      </div>
    );
  }
  if (!data) {
    return <div className="py-12 text-center text-slate-400 text-sm">Loading methodology…</div>;
  }

  const domains = Object.keys(data.glossary.domain_counts ?? {});

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-50">Methodology, Definitions &amp; Glossary</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          {data.data_dictionary_summary.native_fields_count} native fields •{" "}
          {data.data_dictionary_summary.observation_status_states} observation status states •{" "}
          {data.data_dictionary_summary.mirror_join_keys} mirror join keys •{" "}
          {data.validation_rules.length} validation rules
        </p>
      </div>

      {/* Formula Cards */}
      <section className="space-y-2.5">
        <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
          <Calculator className="h-4 w-4 text-sky-400" aria-hidden="true" />
          Key Analytical Formulas &amp; Integrity Guards
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {data.formulas.map((f) => (
            <div
              key={f.id}
              className="rounded-lg border border-[#243248] bg-[#111827] p-4 space-y-2"
            >
              <div className="font-semibold text-sm text-slate-100">{f.name}</div>
              <div className="code-mono text-xs bg-slate-950 border border-slate-800 rounded px-2.5 py-2 text-sky-300">
                {f.expression}
              </div>
              <p className="text-xs text-slate-300">{f.guard}</p>
              <div className="text-[11px] text-slate-400">
                Invalid state: <span className="code-mono text-amber-300">{f.status_when_invalid}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Geography Join Policy */}
      <section className="rounded-lg border border-sky-500/30 bg-[#111827] p-4 text-xs space-y-1">
        <div className="font-semibold text-sky-300">
          Natural Earth 1:50m Map Join Rule (v{data.geography.geo_map_version})
        </div>
        <p className="text-slate-300">
          Primary key:{" "}
          <span className="code-mono text-emerald-300 font-semibold">
            {data.geography.map_join_config.primary_geojson_property ?? "ADM0_A3"}
          </span>{" "}
          • Fallback:{" "}
          <span className="code-mono text-emerald-300 font-semibold">
            {data.geography.map_join_config.fallback_geojson_property ?? "ISO_A3_EH"}
          </span>{" "}
          • Forbidden:{" "}
          <span className="code-mono text-rose-300 font-semibold">
            {(data.geography.map_join_config.forbidden_join_properties ?? ["ISO_A2"]).join(", ")}
          </span>
        </p>
        <p className="text-slate-400">{data.geography.map_join_config.notes}</p>
      </section>

      {/* 21 Validation Rules Table */}
      <section className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold flex items-center gap-2">
            <CheckSquare className="h-4 w-4 text-sky-700" aria-hidden="true" />
            All 21 Validation Rules (VR-01..VR-21)
          </h2>
          <span className="code-mono text-xs text-slate-600">{data.validation_rules.length} rules</span>
        </div>
        <div className="overflow-x-auto max-h-[420px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-slate-100 border-b border-slate-300 text-slate-700">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">Rule</th>
                <th className="px-3 py-2 text-left font-semibold">Name</th>
                <th className="px-3 py-2 text-left font-semibold">Definition</th>
                <th className="px-3 py-2 text-left font-semibold">Severity</th>
                <th className="px-3 py-2 text-left font-semibold">Automated Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {data.validation_rules.map((r) => (
                <tr key={r.rule_id} className="hover:bg-slate-50">
                  <td className="px-3 py-2 code-mono font-bold text-sky-800 whitespace-nowrap">
                    {r.rule_id}
                  </td>
                  <td className="px-3 py-2 font-semibold whitespace-nowrap">{r.name}</td>
                  <td className="px-3 py-2 text-slate-700">{r.definition}</td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <StatusBadge status={r.severity.split("/")[0].trim()} />
                  </td>
                  <td className="px-3 py-2 text-slate-600">{r.automated_action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Searchable EN / ZH-CN Draft Glossary */}
      <section className="rounded-lg border border-slate-300 bg-white text-slate-900 overflow-hidden">
        <div className="px-4 py-3 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-sky-700" aria-hidden="true" />
              EN ↔ ZH-CN Industry Glossary ({data.glossary.total_terms} terms)
              <StatusBadge status={data.glossary.status} />
            </h2>
            <p className="text-[11px] text-slate-600 mt-0.5">{data.glossary.note}</p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <select
              value={domainFilter}
              onChange={(e) => setDomainFilter(e.target.value)}
              className="rounded border border-slate-300 bg-white px-2.5 py-1.5"
            >
              <option value="">All Domains</option>
              {domains.map((d) => (
                <option key={d} value={d}>
                  {d} ({data.glossary.domain_counts[d]})
                </option>
              ))}
            </select>
            <div className="relative">
              <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-2" aria-hidden="true" />
              <input
                type="text"
                placeholder="Search EN / 中文…"
                value={glossarySearch}
                onChange={(e) => setGlossarySearch(e.target.value)}
                className="rounded border border-slate-300 bg-white pl-8 pr-2.5 py-1.5"
              />
            </div>
          </div>
        </div>
        <div className="overflow-x-auto max-h-[460px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-slate-100 border-b border-slate-300 text-slate-700">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">English</th>
                <th className="px-3 py-2 text-left font-semibold">中文 (ZH-CN)</th>
                <th className="px-3 py-2 text-left font-semibold">Domain</th>
                <th className="px-3 py-2 text-left font-semibold">Definition</th>
                <th className="px-3 py-2 text-left font-semibold">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {filteredTerms.slice(0, 120).map((term) => (
                <tr key={term.key} className="hover:bg-slate-50">
                  <td className="px-3 py-2 font-semibold">{term.en}</td>
                  <td className="px-3 py-2 font-medium text-slate-800">{term.zh_cn}</td>
                  <td className="px-3 py-2 code-mono text-slate-500">{term.domain}</td>
                  <td className="px-3 py-2 text-slate-600">{term.definition_en}</td>
                  <td className="px-3 py-2"><StatusBadge status={term.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          {filteredTerms.length > 120 && (
            <div className="px-4 py-2 text-[11px] text-slate-500 bg-slate-50 border-t border-slate-200">
              Showing first 120 of {filteredTerms.length} matching terms. Narrow your search to view more.
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
