import { useI18n } from "../i18n";
import { useEffect, useMemo, useState } from "react";
import { BookOpen, Calculator, CheckSquare, Search } from "lucide-react";
import { api } from "../lib/api";
import { StatusBadge } from "../components/StatusBadge";
import type { MethodologyResponse } from "../types";

export function MethodologyPage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [data, setData] = useState<MethodologyResponse | null>(null);
  const [glossarySearch, setGlossarySearch] = useState("");
  const [domainFilter, setDomainFilter] = useState("");
  const [showAllGlossary, setShowAllGlossary] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .methodology()
      .then(setData)
      .catch((err) =>
        setError(err instanceof Error ? err.message : tr("Failed to load methodology", "方法学数据加载失败"))
      );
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
      <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-4 text-[#b42318] text-xs">
        {error}
      </div>
    );
  }
  if (!data) {
    return (
      <div className="py-12 text-center text-[#64748b] text-sm">
        {tr("Loading methodology…", "正在加载方法学参考…")}
      </div>
    );
  }

  const domains = Object.keys(data.glossary.domain_counts ?? {});
  const taxonomyHierarchy = Array.isArray((data.product_taxonomy as Record<string, unknown> | undefined)?.hierarchy)
    ? ((data.product_taxonomy as Record<string, unknown>).hierarchy as Array<{
        id: string;
        label_en?: string;
        parent_id?: string | null;
        hs2022_codes?: string[];
        separable_in_hs6?: boolean;
        notes?: string;
      }>)
    : [];
  const taxonomyBaseline = (data.product_taxonomy as Record<string, unknown> | undefined)?.classification_baseline as
    | { harmonized_system_revision?: string; broad_854232_caveat?: string; separate_ssd_code?: string }
    | undefined;
  const visibleTerms = showAllGlossary ? filteredTerms : filteredTerms.slice(0, 120);

  return (
    <div className="space-y-6">
      <div className="pb-4 border-b border-[#dde2e8]">
        <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
          {tr("Analytical Reference & Standards", "分析参考与标准")}
        </div>
        <h1 className="font-editorial text-2xl text-[#051c2c]">
          {tr("Methodology, Definitions & Glossary", "数据方法")}
        </h1>
        <p className="text-xs text-[#486581] mt-1">
          {tr(
            `${data.data_dictionary_summary.native_fields_count} native fields · ${data.data_dictionary_summary.observation_status_states} observation status states · ${data.data_dictionary_summary.mirror_join_keys} mirror join keys · ${data.validation_rules.length} validation rules`,
            `${data.data_dictionary_summary.native_fields_count} 个原生字段 · ${data.data_dictionary_summary.observation_status_states} 种观测状态 · ${data.data_dictionary_summary.mirror_join_keys} 个镜像匹配键 · ${data.validation_rules.length} 条校验规则`
          )}
        </p>
      </div>

      {/* Formula Cards */}
      <section className="space-y-3">
        <h2 className="font-editorial text-base text-[#051c2c] flex items-center gap-2">
          <Calculator className="h-4 w-4 text-[#334e68]" aria-hidden="true" />
          {tr("Key Analytical Formulas & Integrity Guards", "核心分析公式与完整性守卫")}
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {data.formulas.map((f) => (
            <div
              key={f.id}
              className="rounded-sm border border-[#dde2e8] bg-white p-4 space-y-2"
            >
              <div className="font-semibold text-sm text-[#051c2c]">{f.name}</div>
              <div className="code-mono text-xs bg-[#f7f8fa] border border-[#dde2e8] rounded-sm px-2.5 py-2 text-[#132a42]">
                {f.expression}
              </div>
              <p className="text-xs text-[#486581]">{f.guard}</p>
              <div className="text-[11px] text-[#64748b]">
                {tr("Invalid state:", "无效状态：")}{" "}
                <span className="code-mono text-[#9a6700]">{f.status_when_invalid}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Product Taxonomy Tree */}
      {taxonomyHierarchy.length > 0 && (
        <section className="rounded-sm border border-[#dde2e8] bg-white p-5 space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-[#edf0f4] pb-2">
            <h2 className="font-editorial text-base text-[#051c2c]">
              {tr(
                `Product Taxonomy Tree (v${data.product_taxonomy?.taxonomy_version ?? "1.0.0"} · ${taxonomyBaseline?.harmonized_system_revision ?? "HS2022"})`,
                `产品分类树（v${data.product_taxonomy?.taxonomy_version ?? "1.0.0"} · ${taxonomyBaseline?.harmonized_system_revision ?? "HS2022"}）`
              )}
            </h2>
            <span className="code-mono text-[10px] text-[#486581]">
              {tr("SSD kept separate:", "SSD 独立统计：")} HS {taxonomyBaseline?.separate_ssd_code ?? "852351"}
            </span>
          </div>
          {taxonomyBaseline?.broad_854232_caveat && (
            <p className="text-[11px] text-[#5c3d00] bg-[#fdf6e7] border border-[#e5cfa0] rounded-sm px-3 py-2">
              {taxonomyBaseline.broad_854232_caveat}
            </p>
          )}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-2.5 text-xs">
            {taxonomyHierarchy.map((node) => (
              <div
                key={node.id}
                className={`rounded-sm border border-[#dde2e8] p-3 space-y-1 ${
                  node.parent_id ? "bg-[#fafbfc] pl-4 border-l-2 border-l-[#334e68]" : "bg-white"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#051c2c]">{node.label_en ?? node.id}</span>
                  <span className="code-mono text-[10px] text-[#64748b]">
                    {node.parent_id ? `↳ ${node.parent_id}` : tr("root", "根类")}
                  </span>
                </div>
                {node.hs2022_codes && node.hs2022_codes.length > 0 && (
                  <div className="code-mono text-[11px] text-[#0f766e]">
                    HS: {node.hs2022_codes.join(", ")}
                  </div>
                )}
                {node.separable_in_hs6 !== undefined && (
                  <div className="text-[10px] text-[#64748b]">
                    {node.separable_in_hs6
                      ? tr("Separable at HS6", "HS6 可分离")
                      : tr("Not separable at HS6", "HS6 不可分离")}
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Geography Join Policy & Groups with Valid Dates */}
      <section className="rounded-sm border border-[#dde2e8] border-l-2 border-l-[#051c2c] bg-white p-4 text-xs space-y-3">
        <div className="space-y-1">
          <div className="font-semibold text-[#051c2c]">
            {tr(
              `Natural Earth 1:50m Map Join Rule (v${data.geography.geo_map_version})`,
              `Natural Earth 1:50m 地图关联规则（v${data.geography.geo_map_version}）`
            )}
          </div>
          <p className="text-[#334e68]">
            {tr("Primary key:", "主键：")}{" "}
            <span className="code-mono text-[#0f766e] font-semibold">
              {data.geography.map_join_config.primary_geojson_property ?? "ADM0_A3"}
            </span>{" "}
            · {tr("Fallback:", "备用键：")}{" "}
            <span className="code-mono text-[#0f766e] font-semibold">
              {data.geography.map_join_config.fallback_geojson_property ?? "ISO_A3_EH"}
            </span>{" "}
            · {tr("Forbidden:", "禁用键：")}{" "}
            <span className="code-mono text-[#b42318] font-semibold">
              {(data.geography.map_join_config.forbidden_join_properties ?? ["ISO_A2"]).join(", ")}
            </span>
          </p>
          <p className="text-[#64748b]">{data.geography.map_join_config.notes}</p>
        </div>

        {data.geography.groups && data.geography.groups.length > 0 && (
          <div className="pt-3 border-t border-[#edf0f4] space-y-2.5">
            <div className="font-semibold text-[#051c2c]">
              {tr("Country Groups & Historical Validity Dates", "经济体分组与有效日期")}
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
              {data.geography.groups.map((grp) => (
                <div key={grp.group_id} className="rounded-sm border border-[#dde2e8] bg-[#fafbfc] p-3 space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[#051c2c]">
                      {grp.name_en} <span className="code-mono text-[10px] text-[#64748b]">({grp.group_id})</span>
                    </span>
                    <span className="code-mono text-[10px] text-[#486581]">
                      {(grp.members ?? []).length} {tr("members", "成员")}
                    </span>
                  </div>
                  {grp.notes && <p className="text-[11px] text-[#52606d]">{grp.notes}</p>}
                  <div className="flex flex-wrap gap-1 pt-1">
                    {(grp.members ?? []).map((m) => (
                      <span
                        key={`${grp.group_id}-${m.entity_id}`}
                        title={m.note || `${m.valid_from ?? "?"} → ${m.valid_to ?? "present"}`}
                        className={`code-mono text-[10px] px-1.5 py-0.5 rounded-sm border ${
                          m.valid_to
                            ? "border-[#e5cfa0] bg-[#fdf6e7] text-[#5c3d00]"
                            : "border-[#dde2e8] bg-white text-[#334e68]"
                        }`}
                      >
                        {m.entity_id}
                        {m.valid_from ? ` ${m.valid_from.slice(0, 4)}–${m.valid_to ? m.valid_to.slice(0, 4) : ""}` : ""}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Deferred Modules Cards */}
      {data.deferred_modules?.deferred_modules && data.deferred_modules.deferred_modules.length > 0 && (
        <section className="space-y-3">
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr("Deferred Modules & Post-V1 Roadmap", "延期模块与后续路线图")}
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {data.deferred_modules.deferred_modules.map((m) => (
              <div key={m.id} className="rounded-sm border border-[#dde2e8] bg-white p-4 text-xs space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#051c2c]">{m.name}</span>
                  <span className="code-mono text-[10px] px-1.5 py-0.5 rounded-sm bg-[#eef2f6] text-[#486581]">
                    {m.target_phase}
                  </span>
                </div>
                <p className="text-[11px] text-[#334e68]">{m.scope}</p>
                <p className="text-[11px] text-[#64748b]">{m.missing_data_rationale}</p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Validation Rules Table */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex items-center justify-between gap-2">
          <h2 className="font-editorial text-base text-[#051c2c] flex items-center gap-2">
            <CheckSquare className="h-4 w-4 text-[#334e68]" aria-hidden="true" />
            {tr(
              `All ${data.validation_rules.length} Validation Rules (VR-01..VR-${String(data.validation_rules.length).padStart(2, "0")})`,
              `全部 ${data.validation_rules.length} 条校验规则（VR-01..VR-${String(data.validation_rules.length).padStart(2, "0")}）`
            )}
          </h2>
          <span className="code-mono text-xs text-[#64748b]">
            {tr(`${data.validation_rules.length} rules`, `${data.validation_rules.length} 条规则`)}
          </span>
        </div>
        <div className="overflow-x-auto max-h-[420px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">{tr("Rule", "规则编号")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Name", "名称")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Definition", "定义")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Severity", "严重级别")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Automated Action", "自动处置")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {data.validation_rules.map((r) => (
                <tr key={r.rule_id} className="hover:bg-[#f7f8fa]">
                  <td className="px-3 py-2 code-mono font-semibold text-[#051c2c] whitespace-nowrap">
                    {r.rule_id}
                  </td>
                  <td className="px-3 py-2 font-medium text-[#132a42] whitespace-nowrap">{r.name}</td>
                  <td className="px-3 py-2 text-[#486581]">{r.definition}</td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <StatusBadge status={r.severity.split("/")[0].trim()} />
                  </td>
                  <td className="px-3 py-2 text-[#64748b]">{r.automated_action}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Searchable EN / ZH-CN Draft Glossary */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-editorial text-base text-[#051c2c] flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-[#334e68]" aria-hidden="true" />
              {tr(
                `EN ↔ ZH-CN Industry Glossary (${data.glossary.total_terms} terms)`,
                `EN ↔ ZH-CN 行业术语表（${data.glossary.total_terms} 条）`
              )}
              <StatusBadge status={data.glossary.status} />
            </h2>
            <p className="text-[11px] text-[#64748b] mt-0.5">{data.glossary.note}</p>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <select
              value={domainFilter}
              onChange={(e) => setDomainFilter(e.target.value)}
              className="rounded-sm border border-[#c2cbd6] bg-white px-2.5 py-1.5 text-[#132a42]"
            >
              <option value="">{tr("All Domains", "全部领域")}</option>
              {domains.map((d) => (
                <option key={d} value={d}>
                  {d} ({data.glossary.domain_counts[d]})
                </option>
              ))}
            </select>
            <div className="relative">
              <Search className="h-3.5 w-3.5 text-[#64748b] absolute left-2.5 top-2" aria-hidden="true" />
              <input
                type="text"
                placeholder={tr("Search EN / 中文…", "搜索英文 / 中文…")}
                value={glossarySearch}
                onChange={(e) => setGlossarySearch(e.target.value)}
                className="rounded-sm border border-[#c2cbd6] bg-white pl-8 pr-2.5 py-1.5 text-[#132a42]"
              />
            </div>
          </div>
        </div>
        <div className="overflow-x-auto max-h-[520px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">{tr("English", "英文")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("中文 (ZH-CN)", "中文（简体）")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Domain", "领域")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Definition", "定义")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Status", "状态")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {visibleTerms.map((term) => (
                <tr key={term.key} className="hover:bg-[#f7f8fa]">
                  <td className="px-3 py-2 font-semibold text-[#051c2c]">{term.en}</td>
                  <td className="px-3 py-2 font-medium text-[#132a42]">{term.zh_cn}</td>
                  <td className="px-3 py-2 code-mono text-[#64748b]">{term.domain}</td>
                  <td className="px-3 py-2 text-[#486581]">{term.definition_en}</td>
                  <td className="px-3 py-2"><StatusBadge status={term.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          {filteredTerms.length > 120 && (
            <div className="px-4 py-2.5 text-[11px] text-[#486581] bg-[#f7f8fa] border-t border-[#dde2e8] flex flex-wrap items-center justify-between gap-2">
              <span>
                {showAllGlossary
                  ? tr(
                      `Showing all ${filteredTerms.length} matching terms.`,
                      `已显示全部 ${filteredTerms.length} 条匹配术语。`
                    )
                  : tr(
                      `Showing first 120 of ${filteredTerms.length} matching terms.`,
                      `当前显示前 120 条（共匹配 ${filteredTerms.length} 条术语）。`
                    )}
              </span>
              <button
                type="button"
                onClick={() => setShowAllGlossary((v) => !v)}
                className="font-semibold text-[#2251ff] hover:underline"
              >
                {showAllGlossary
                  ? tr("Collapse to 120", "收起至 120 条")
                  : tr(`Show all ${filteredTerms.length}`, `展开全部 ${filteredTerms.length} 条`)}
              </button>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
