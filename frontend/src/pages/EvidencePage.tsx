import { useI18n } from "../i18n";
import { useEffect, useState } from "react";
import { AlertTriangle, Ban, ShieldCheck } from "lucide-react";
import { api } from "../lib/api";
import { StatusBadge } from "../components/StatusBadge";
import type { EvidenceResponse } from "../types";

export function EvidencePage() {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  const [data, setData] = useState<EvidenceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .evidence()
      .then(setData)
      .catch((err) =>
        setError(err instanceof Error ? err.message : tr("Failed to load evidence", "证据目录加载失败"))
      );
  }, []);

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
        {tr("Loading evidence catalog…", "正在加载证据目录…")}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="pb-4 border-b border-[#dde2e8]">
        <div className="text-[10px] uppercase tracking-[0.14em] text-[#486581] font-semibold mb-1">
          {tr("Source Governance & Commentary Isolation", "数据源治理与评论隔离")}
        </div>
        <h1 className="font-editorial text-2xl text-[#051c2c]">
          {tr("Qualitative Evidence & Discovery Leads", "证据与线索")}
        </h1>
        <p className="text-xs text-[#486581] mt-1">{data.isolation_policy}</p>
      </div>

      {/* Qualitative Sources Cards */}
      <section className="space-y-3">
        <h2 className="font-editorial text-base text-[#051c2c] flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-[#334e68]" aria-hidden="true" />
          {tr(
            `Qualitative Institutional Sources (${data.qualitative_sources.length})`,
            `定性机构数据源（${data.qualitative_sources.length}）`
          )}
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {data.qualitative_sources.map((src) => {
            const isBlocked = src.status === "blocked";
            return (
              <div
                key={src.source_id}
                className={`rounded-sm border p-4 space-y-2.5 bg-white ${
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
                        ? `。实名账号保持留空（${src.handles.length}）。`
                        : `. Named handles remain blank (${src.handles.length}).`}
                    </span>
                  </div>
                )}
                <div className="pt-2 border-t border-[#edf0f4] flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#64748b]">
                  <span className="code-mono">
                    {tr("Rights:", "权利判定：")} {src.rights_decision}
                  </span>
                  <span className="code-mono">
                    {tr(`Checklist: ${src.rights_items_total} items`, `清单：${src.rights_items_total} 项`)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Discovery Leads (Moneyrecipe marked UNVERIFIED_LEAD) */}
      <section className="space-y-3">
        <h2 className="font-editorial text-base text-[#051c2c] flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-[#9a6700]" aria-hidden="true" />
          {tr("Unverified Discovery Leads (Excluded from Production)", "未验证发现线索（已排除出生产环境）")}
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.leads.map((lead) => (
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
              <div className="code-mono text-[10px] text-[#64748b]">
                excluded_from_production: {String(lead.excluded_from_production)} · {tr("Ref:", "参考：")}{" "}
                {lead.reference_doc}
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Full Source Catalog & Rights Checklist Matrix */}
      <section className="rounded-sm border border-[#dde2e8] bg-white overflow-hidden">
        <div className="px-4 py-3 bg-[#f7f8fa] border-b border-[#dde2e8]">
          <h2 className="font-editorial text-base text-[#051c2c]">
            {tr(
              `Complete Source Catalogue & 16-Item Rights Summary (${data.catalog_sources.length})`,
              `完整数据源目录与 16 项权利摘要（${data.catalog_sources.length}）`
            )}
          </h2>
        </div>
        <div className="overflow-x-auto max-h-[420px]">
          <table className="w-full text-xs border-collapse">
            <thead className="sticky top-0 bg-[#f1f4f8] border-b border-[#dde2e8] text-[#334e68]">
              <tr>
                <th className="px-3 py-2 text-left font-semibold">{tr("Source ID", "数据源 ID")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Module", "模块")}</th>
                <th className="px-3 py-2 text-center font-semibold">{tr("Tier", "层级")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Status", "状态")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Rights Decision", "权利判定")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Publisher", "发布机构")}</th>
                <th className="px-3 py-2 text-left font-semibold">{tr("Auth / Key", "认证 / 密钥")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#edf0f4]">
              {data.catalog_sources.map((src) => (
                <tr
                  key={src.source_id}
                  className={src.status === "blocked" ? "bg-[#fef3f2]/50" : "hover:bg-[#f7f8fa]"}
                >
                  <td className="px-3 py-2 code-mono font-medium text-[#051c2c]">{src.source_id}</td>
                  <td className="px-3 py-2 code-mono text-[#64748b]">{src.module}</td>
                  <td className="px-3 py-2 text-center tabular-nums">{src.authority_tier ?? "—"}</td>
                  <td className="px-3 py-2"><StatusBadge status={src.status} /></td>
                  <td className="px-3 py-2"><StatusBadge status={src.rights_decision} /></td>
                  <td className="px-3 py-2 text-[#334e68]">{src.publisher}</td>
                  <td className="px-3 py-2 text-[11px] text-[#64748b] max-w-xs truncate">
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
