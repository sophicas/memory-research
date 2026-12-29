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

      {/* Geography Join Policy */}
      <section className="rounded-sm border border-[#dde2e8] border-l-2 border-l-[#051c2c] bg-white p-4 text-xs space-y-1">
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
      </section>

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
        <div className="overflow-x-auto max-h-[460px]">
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
              {filteredTerms.slice(0, 120).map((term) => (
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
            <div className="px-4 py-2 text-[11px] text-[#64748b] bg-[#f7f8fa] border-t border-[#dde2e8]">
              {tr(
                `Showing first 120 of ${filteredTerms.length} matching terms. Narrow your search to view more.`,
                `当前显示前 120 条（共匹配 ${filteredTerms.length} 条术语），请缩小搜索范围以查看更多。`
              )}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
