import { useSearchParams } from "react-router-dom";
import { CoveragePanel } from "../components/CoveragePanel";
import { useI18n } from "../i18n";
import { useEffect, useState } from "react";
import { AlertTriangle, Ban, Download, ShieldCheck, X } from "lucide-react";
import { api } from "../lib/api";
import { StatusBadge } from "../components/StatusBadge";
import type { EvidenceResponse, SourceRecord } from "../types";

const CATALOGUE_FIELD_ROWS: Array<{ key: keyof SourceRecord; en: string; zh: string }> = [
  { key: "source_id", en: "1. Source ID", zh: "1. 数据源 ID" },
  { key: "module", en: "2. Module", zh: "2. 模块" },
  { key: "authority_tier", en: "3. Authority Tier", zh: "3. 权威层级" },
  { key: "status", en: "4. Status", zh: "4. 状态" },
  { key: "publisher", en: "5. Publisher", zh: "5. 发布机构" },
  { key: "dataset", en: "6. Dataset", zh: "6. 数据集" },
  { key: "url", en: "7. URL", zh: "7. 链接" },
  { key: "access_method", en: "8. Access Method", zh: "8. 访问方式" },
  { key: "reporter_coverage", en: "9. Reporter Coverage", zh: "9. 报告方覆盖" },
  { key: "partner_coverage", en: "10. Partner Coverage", zh: "10. 伙伴方覆盖" },
  { key: "product_coverage", en: "11. Product Coverage", zh: "11. 产品覆盖" },
  { key: "classification", en: "12. Classification", zh: "12. 分类体系" },
  { key: "frequency", en: "13. Frequency", zh: "13. 频率" },
  { key: "historical_depth", en: "14. Historical Depth", zh: "14. 历史深度" },
  { key: "revision_policy", en: "15. Revision Policy", zh: "15. 修订政策" },
  { key: "publication_lag", en: "16. Publication Lag", zh: "16. 发布滞后" },
  { key: "units", en: "17. Units", zh: "17. 计量单位" },
  { key: "valuation", en: "18. Valuation", zh: "18. 估价口径" },
  { key: "terms", en: "19. Terms URL / Notice", zh: "19. 条款说明" },
  { key: "commercial_use_rights", en: "20. Commercial Use Rights", zh: "20. 商用权限" },
  { key: "automated_access_rights", en: "21. Automated Access Rights", zh: "21. 自动抓取权限" },
  { key: "local_retention_rights", en: "22. Local Retention Rights", zh: "22. 本地留存权限" },
  { key: "redistribution_rights", en: "23. Redistribution Rights", zh: "23. 再分发权限" },
  { key: "attribution_requirements", en: "24. Attribution Requirements", zh: "24. 署名要求" },
  { key: "authentication_requirements", en: "25. Auth / API Key", zh: "25. 认证 / 密钥要求" },
  { key: "rate_limits", en: "26. Rate Limits", zh: "26. 速率限制" },
  { key: "limitations", en: "27. Limitations & Caveats", zh: "27. 局限与说明" },
];

export function EvidencePage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [data, setData] = useState<EvidenceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  const [params, setParams] = useSearchParams();
  const coverage = params.get("tab") === "coverage";
  const [selectedSource, setSelectedSource] = useState<SourceRecord | null>(null);

  useEffect(() => {
    if (coverage || data) return;
    let current = true;
    setError(null);
    api
      .evidence()
      .then((res) => {
        if (current) setData(res);
      })
      .catch((err) => {
        if (current) {
          setError(err instanceof Error ? err.message : tr("Failed to load evidence", "证据目录加载失败"));
        }
      });
    return () => {
      current = false;
    };
  }, [coverage, data, retry]);

  return (
    <div className="space-y-6">
      <div className="pb-4 border-b border-[#dde2e8] flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
            {tr("Data Provenance & Processing", "数据来源与处理说明")}
          </div>
          <h1 className="font-editorial text-2xl text-[#051c2c]">
            {tr("Data Sources & Downloads", "数据来源与下载")}
          </h1>
          <p className="text-xs text-[#486581] mt-1">
            {tr(
              "Where every dataset comes from, how it is cleaned and reconciled, and direct downloads for permissible data.",
              "展示各数据集来源、清洗与去重处理流程，并提供合规允许下载的数据导出。"
            )}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <a
            href="/api/exports/csv"
            className="inline-flex items-center gap-1.5 rounded-sm bg-[#051c2c] px-3 py-1.5 font-medium text-white hover:bg-[#102a43]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {tr("Download CSV", "下载 CSV")}
          </a>
          <a
            href="/api/exports/json"
            className="inline-flex items-center gap-1.5 rounded-sm border border-[#c2cbd6] bg-white px-3 py-1.5 font-medium text-[#132a42] hover:bg-[#f1f5f9]"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            {tr("Download JSON", "下载 JSON")}
          </a>
        </div>
      </div>

      <div className="flex gap-5 border-b border-slate-200 text-sm" role="group" aria-label={tr("Evidence view","证据视图")}>
        {[tr("Sources & processing","来源与处理"),tr("Coverage","数据覆盖")].map((label,i)=>
          <button key={i} type="button" aria-pressed={coverage===Boolean(i)} onClick={()=>setParams(i ? {tab:"coverage"} : {})}
            className="min-h-[36px] border-b-2 border-transparent py-2 text-slate-600 aria-pressed:border-teal-700 aria-pressed:text-teal-800 aria-pressed:font-semibold">{label}</button>)}
      </div>
      {coverage ? <CoveragePanel/> : error ? (
        <div role="alert" className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-4 text-sm text-[#b42318] flex flex-wrap items-center justify-between gap-3">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetry((n) => n + 1)}
            className="rounded-sm border border-[#f3c6c2] bg-white px-3 py-1.5 text-xs font-medium text-[#b42318] hover:bg-[#fef3f2]"
          >
            {tr("Retry", "重试")}
          </button>
        </div>
      ) : !data ? <p role="status">{tr("Loading evidence catalog…", "正在加载证据目录…")}</p> : (() => {
        const qualSources = Array.isArray(data.qualitative_sources) ? data.qualitative_sources : [];
        const leads = Array.isArray(data.leads) ? data.leads : [];
        const catalogSources = Array.isArray(data.catalog_sources) ? data.catalog_sources : [];
        return <>
      {/* What Data We Use & What We Did With It */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8]">
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr("Active Datasets & Processing Pipeline", "当前数据集与处理流程")}
          </h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] text-xs border-collapse">
            <thead className="bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-4 py-2 text-left font-semibold">{tr("Dataset", "数据集")}</th>
                <th className="px-4 py-2 text-left font-semibold">{tr("Coverage", "覆盖范围")}</th>
                <th className="px-4 py-2 text-left font-semibold">{tr("What We Did", "处理方式")}</th>
                <th className="px-4 py-2 text-left font-semibold">{tr("Download", "下载权限")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {[
                {
                  name: "Eurostat Comext (DS-045409)",
                  cov: tr("EU-27 reporters · 2017-01 → 2026-10", "欧盟 27 国 · 2017-01 → 2026-10"),
                  proc: tr("Deduplicated parent/child HS codes, normalized to USD, mapped 242 ISO economies", "去重父子 HS 编码、折算为美元、映射 242 个经济体"),
                  dl: tr("Permissible (CC BY 4.0)", "允许下载（CC BY 4.0）"),
                  href: "/api/exports/csv",
                },
                {
                  name: "SingStat & HK C&SD",
                  cov: tr("SG & HK recent bilateral snapshots", "新加坡与香港近期双边快照"),
                  proc: tr("Resolved HS6/HS8 double counting (SG), flagged World totals separately", "解决 SG HS6/HS8 重复计数，单独标记全球合计行"),
                  dl: tr("Permissible", "允许下载"),
                  href: "/api/exports/csv",
                },
                {
                  name: "SEC EDGAR · Open DART · EDINET",
                  cov: tr("MU, WDC, Sandisk, Samsung, SK hynix, Kioxia", "美光、西数、闪迪、三星、海力士、铠侠"),
                  proc: tr("Extracted revenue, operating income, CapEx & operating cash flow in reporting currency", "提取原始币种营收、营业利润、资本开支与经营现金流"),
                  dl: tr("Public filings", "公开财报"),
                  href: null,
                },
                {
                  name: "FRED Macro & Policy Feeds",
                  cov: tr("4 monthly semiconductor series + EU/US/NL/KR policy", "4 项月度半导体指标 + 欧美荷韩政策"),
                  proc: tr("Sorted/deduplicated monthly series, computed MoM/YoY & period bounds", "排序去重月度序列，计算环比/同比及区间极值"),
                  dl: tr("Public", "公开来源"),
                  href: null,
                },
                {
                  name: tr("UN Comtrade", "联合国商品贸易数据库"),
                  cov: tr("Asian reporting economies", "亚洲报告经济体"),
                  proc: tr("Local research preview", "本地研究预览"),
                  dl: tr("No download", "暂无下载"),
                  href: null,
                },
              ].map((row) => (
                <tr key={row.name} className="hover:bg-[#f7f8fa]">
                  <td className="px-4 py-2.5 font-semibold text-[#051c2c] whitespace-nowrap">{row.name}</td>
                  <td className="px-4 py-2.5 text-[#334e68]">{row.cov}</td>
                  <td className="px-4 py-2.5 text-[#486581]">{row.proc}</td>
                  <td className="px-4 py-2.5 whitespace-nowrap">
                    {row.href ? (
                      <a href={row.href} className="text-[#2251ff] hover:underline font-medium">
                        {row.dl} ↓
                      </a>
                    ) : (
                      <span className="text-[#64748b]">{row.dl}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Qualitative Sources Cards */}
      <section className="space-y-3">
        <h2 className="font-editorial text-base text-[#051c2c] flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-[#334e68]" aria-hidden="true" />
          {tr(
            `Qualitative Institutional Sources (${qualSources.length})`,
            `定性机构数据源（${qualSources.length}）`
          )}
        </h2>
        {qualSources.length === 0 ? (
          <p className="rounded-sm border border-[#dde2e8] bg-white p-4 text-xs text-[#475569]">
            {tr("No qualitative institutional sources are listed in this response.", "当前响应未包含定性机构数据源。")}
          </p>
        ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {qualSources.map((src) => {
            const isBlocked = src.status === "blocked";
            const handles = Array.isArray(src.handles) ? src.handles : [];
            return (
              <div
                key={src.source_id}
                role="button"
                tabIndex={0}
                onClick={() => setSelectedSource(src)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    setSelectedSource(src);
                  }
                }}
                className={`rounded-sm border p-4 space-y-2.5 bg-white cursor-pointer hover:border-[#2251ff]/50 transition-colors ${
                  isBlocked ? "border-[#f3c6c2] border-l-2 border-l-[#b42318]" : "border-[#dde2e8]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="code-mono text-xs font-semibold text-[#051c2c]">
                      {src.source_id}
                    </div>
                    <div className="text-xs text-[#486581]">{src.publisher}</div>
                  </div>
                  <StatusBadge status={src.status} />
                </div>
                <p className="text-xs text-[#334e68]">{src.dataset}</p>
                {isBlocked && (
                  <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-2.5 text-[11px] text-[#b42318] flex items-start gap-1.5">
                    <Ban className="h-3.5 w-3.5 shrink-0 mt-0.5" aria-hidden="true" />
                    <span>
                      <strong>{tr("BLOCKED:", "已屏蔽：")}</strong>{" "}
                      {src.api_key_requirements ?? tr("Awaiting approval", "等待审批")}
                      {chinese
                        ? `。实名账号保持留空（${handles.length}）。`
                        : `. Named handles remain blank (${handles.length}).`}
                    </span>
                  </div>
                )}
                <div className="pt-2 border-t border-[#edf0f4] flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#475569]">
                  <span className="code-mono">
                    {tr("Rights:", "权利判定：")} {src.rights_decision}
                  </span>
                  <span className="code-mono text-[#2251ff]">
                    {tr(`Inspect ${src.rights_items_total} items →`, `查看 ${src.rights_items_total} 项 →`)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
        )}
      </section>

      {/* Discovery Leads (Moneyrecipe marked UNVERIFIED_LEAD) */}
      <section className="space-y-3">
        <h2 className="font-editorial text-base text-[#051c2c] flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-[#9a6700]" aria-hidden="true" />
          {tr("Unverified Discovery Leads (Excluded from Production)", "未验证发现线索（已排除出生产环境）")}
        </h2>
        {leads.length === 0 ? (
          <p className="rounded-sm border border-[#dde2e8] bg-white p-4 text-xs text-[#475569]">
            {tr("No unverified discovery leads are listed in this response.", "当前响应未包含未验证发现线索。")}
          </p>
        ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {leads.map((lead) => (
            <div
              key={lead.lead_id}
              className="rounded-sm border border-[#e5cfa0] border-l-2 border-l-[#9a6700] bg-[#fdf6e7]/60 p-4 space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="font-semibold text-[#051c2c]">{lead.name}</div>
                <StatusBadge status={lead.status} />
              </div>
              <p className="text-xs text-[#334e68]">{lead.summary}</p>
              <p className="text-[11px] text-[#5c3d00]">{lead.reason}</p>
              <div className="code-mono text-[10px] text-[#5c3d00]">
                excluded_from_production: {String(lead.excluded_from_production)} · {tr("Ref:", "参考：")}{" "}
                {lead.reference_doc}
              </div>
            </div>
          ))}
        </div>
        )}
      </section>

      {/* Full Source Catalog & Rights Checklist Matrix */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8] flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr(
              `Complete Source Catalogue & 16-Item Rights Summary (${catalogSources.length})`,
              `完整数据源目录与 16 项权利摘要（${catalogSources.length}）`
            )}
          </h2>
          <span className="text-[11px] text-[#475569]">
            {tr("Click any row to inspect all 27 fields & 16 rights items", "点击任意行查看全部 27 项字段与 16 项权利清单")}
          </span>
        </div>
        <div className="overflow-x-auto max-h-[460px]" role="region" tabIndex={0} aria-label={tr("Complete source catalogue", "完整数据源目录")}>
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">{tr("Source ID", "数据源 ID")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Module", "模块")}</th>
                <th className="px-3 py-2 text-center font-semibold">{tr("Tier", "层级")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Status", "状态")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Rights Decision", "权利判定")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Checklist", "清单项")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Publisher", "发布机构")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Auth / Key", "认证 / 密钥")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {catalogSources.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-6 text-center text-[#475569]">
                    {tr("No source catalogue entries are available in this response.", "当前响应未包含数据源目录条目。")}
                  </td>
                </tr>
              ) : catalogSources.map((src) => (
                <tr
                  key={src.source_id}
                  tabIndex={0}
                  onClick={() => setSelectedSource(src)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedSource(src);
                    }
                  }}
                  className={`cursor-pointer transition-colors ${
                    src.status === "blocked" ? "bg-[#fef3f2]/50 hover:bg-[#fef3f2]" : "hover:bg-[#f1f4f8]"
                  }`}
                >
                  <td className="px-3 py-2 code-mono font-medium text-[#2251ff] underline decoration-[#cbd5e1]">{src.source_id}</td>
                  <td className="px-3 py-2 code-mono text-[#475569]">{src.module}</td>
                  <td className="px-3 py-2 text-center tabular-nums">{src.authority_tier ?? "—"}</td>
                  <td className="px-3 py-2"><StatusBadge status={src.status} /></td>
                  <td className="px-3 py-2"><StatusBadge status={src.rights_decision} /></td>
                  <td className="px-3 py-2 code-mono text-[#486581]">{src.rights_items_total}</td>
                  <td className="px-3 py-2 text-[#334e68]">{src.publisher}</td>
                  <td className="px-3 py-2 text-[11px] text-[#475569] min-w-[160px] max-w-xs break-words" title={src.api_key_requirements ?? undefined}>
                    {src.api_key_requirements ?? "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Expandable 27-Field Catalogue & 16-Item Rights Checklist Drawer */}
      {selectedSource && (
        <div
          className="fixed inset-0 z-50 flex justify-end bg-[#051c2c]/35 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
          aria-label={selectedSource.source_id}
          onClick={() => setSelectedSource(null)}
        >
          <div
            className="w-full max-w-2xl bg-white h-full overflow-y-auto border-l border-[#c2cbd6] shadow-xl p-6 space-y-5"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-3 border-b border-[#dde2e8] pb-3">
              <div>
                <div className="text-[10px] uppercase tracking-[0.12em] text-[#486581] font-semibold">
                  {tr("27-Field Source Catalogue & 16-Item Rights Checklist", "27 项数据源目录与 16 项权利清单")}
                </div>
                <h2 className="font-editorial text-xl text-[#051c2c] mt-0.5 code-mono">
                  {selectedSource.source_id}
                </h2>
                <p className="text-xs text-[#64748b] mt-0.5 code-mono">{selectedSource.config_path}</p>
              </div>
              <button
                type="button"
                onClick={() => setSelectedSource(null)}
                aria-label={tr("Close drawer", "关闭抽屉")}
                className="p-1.5 rounded-sm border border-[#dde2e8] hover:bg-[#f7f8fa] text-[#334e68]"
              >
                <X className="h-4 w-4" aria-hidden="true" />
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs">
              <StatusBadge status={selectedSource.status} />
              <StatusBadge status={selectedSource.rights_decision} />
              {selectedSource.last_review_date && (
                <span className="code-mono text-[11px] text-[#64748b]">
                  {tr("Reviewed:", "审核日期：")} {selectedSource.last_review_date}
                </span>
              )}
              {selectedSource.expected_lag_days !== undefined && (
                <span className="code-mono text-[11px] text-[#64748b]">
                  {tr("Expected lag:", "预期滞后：")} {selectedSource.expected_lag_days}d
                </span>
              )}
            </div>

            {/* 27 Catalogue Fields */}
            <section className="space-y-2">
              <h3 className="font-editorial text-base text-[#051c2c] border-b border-[#edf0f4] pb-1.5">
                {tr("Catalogue Fields (27)", "目录字段（27 项）")}
              </h3>
              <dl className="grid grid-cols-1 divide-y divide-[#edf0f4] text-xs border border-[#dde2e8] rounded-sm">
                {CATALOGUE_FIELD_ROWS.map((row) => {
                  const rawVal = selectedSource[row.key];
                  const val = rawVal !== undefined && rawVal !== null && String(rawVal).trim() !== ""
                    ? String(rawVal)
                    : "—";
                  return (
                    <div key={row.key} className="grid grid-cols-1 sm:grid-cols-3 gap-1 px-3 py-2">
                      <dt className="font-semibold text-[#486581]">{tr(row.en, row.zh)}</dt>
                      <dd className="sm:col-span-2 text-[#051c2c] break-words">
                        {val.startsWith("http") ? (
                          <a
                            href={val}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[#2251ff] underline break-all"
                          >
                            {val}
                          </a>
                        ) : (
                          val
                        )}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </section>

            {/* 16-Item Rights Checklist */}
            <section className="space-y-2">
              <h3 className="font-editorial text-base text-[#051c2c] border-b border-[#edf0f4] pb-1.5">
                {tr(
                  `Rights Checklist (${Object.keys(selectedSource.rights_items ?? {}).length || selectedSource.rights_items_total} items)`,
                  `权利审核清单（${Object.keys(selectedSource.rights_items ?? {}).length || selectedSource.rights_items_total} 项）`
                )}
              </h3>
              {selectedSource.rights_note && (
                <div className="rounded-sm border border-[#e5cfa0] bg-[#fdf6e7]/60 px-3 py-2 text-xs text-[#5c3d00]">
                  {selectedSource.rights_note}
                </div>
              )}
              <div className="divide-y divide-[#edf0f4] border border-[#dde2e8] rounded-sm text-xs">
                {Object.entries(selectedSource.rights_items ?? {}).length === 0 ? (
                  <div className="px-3 py-3 text-[#64748b]">
                    {tr("No detailed rights items available for this source.", "该数据源暂无详细权利清单项。")}
                  </div>
                ) : (
                  Object.entries(selectedSource.rights_items ?? {}).map(([itemKey, entry]) => (
                    <div key={itemKey} className="px-3 py-2 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="code-mono font-medium text-[#051c2c]">{itemKey}</span>
                        <StatusBadge status={entry.status || "unknown"} />
                      </div>
                      {entry.note && <p className="text-[11px] text-[#52606d]">{entry.note}</p>}
                    </div>
                  ))
                )}
              </div>
              {selectedSource.unresolved_questions && selectedSource.unresolved_questions.length > 0 && (
                <div className="rounded-sm border border-[#f3c6c2] bg-[#fef3f2] p-3 text-xs text-[#b42318] space-y-1">
                  <div className="font-semibold">{tr("Unresolved Questions", "待解决问题")}</div>
                  <ul className="list-disc pl-4 space-y-0.5">
                    {selectedSource.unresolved_questions.map((q, idx) => (
                      <li key={idx}>{q}</li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          </div>
        </div>
      )}
      </>;
      })()}
    </div>
  );
}
