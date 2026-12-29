import { Link } from "react-router-dom";
import { useI18n } from "../i18n";
import { formatHhiLabel } from "../lib/labels";
import type { OverviewResponse } from "../types";

const compact = new Intl.NumberFormat("en-US", {
  style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 2,
});

function KpiCard({
  label,
  value,
  sub,
  accent = "text-[#051c2c]",
  to,
}: {
  label: string;
  value: string;
  sub?: string;
  accent?: string;
  to?: string;
}) {
  const inner = (
    <>
      <div className="text-[11px] uppercase tracking-[0.09em] text-[#64748b] font-semibold">
        {label}
      </div>
      <div className={`mt-1.5 font-editorial text-xl sm:text-2xl break-words leading-none tabular-nums ${accent}`}>
        {value}
      </div>
      {sub && <div className="mt-2 text-xs text-[#486581] tabular-nums">{sub}</div>}
    </>
  );
  if (to) {
    return (
      <Link
        to={to}
        className="block bg-white border border-[#dde2e8] hover:border-[#2251ff]/50 transition-colors rounded-sm px-4 py-3.5"
      >
        {inner}
      </Link>
    );
  }
  return (
    <div className="bg-white border border-[#dde2e8] rounded-sm px-4 py-3.5">
      {inner}
    </div>
  );
}

export function TradeSummary({data, period}: {data: OverviewResponse; period: string}) {
  const { chinese } = useI18n();
  const tr = (en: string, zh: string) => chinese ? zh : en;
  const { kpis } = data;
  const single = data.counting === "routes";
  const share = (amount: number) => {
    if (!(kpis.total_trade_usd > 0)) return "—";
    const pct = (100 * amount / kpis.total_trade_usd).toFixed(1);
    return single ? tr(`${pct}% of estimated trade`, `占估计贸易额 ${pct}%`)
      : tr(`${pct}% of declarations by value`, `占申报总额 ${pct}%`);
  };

  return <section aria-label={tr("Trade summary","贸易概览")}
    className="grid grid-cols-2 xl:grid-cols-4 gap-3">
    <KpiCard
      label={single ? tr("Directional trade estimate","单向贸易估计值") : tr("Declarations · both sides","申报总额 · 含双方")}
      value={compact.format(kpis.total_trade_usd)}
      sub={period}
    />
    <KpiCard
      label={single ? tr("Exporter reports","出口申报额") : tr("Exports","出口额")}
      value={compact.format(kpis.export_usd)}
      sub={share(kpis.export_usd)}
      accent="text-[#0f766e]"
    />
    <KpiCard
      label={single ? tr("Import gap fills","进口补充额") : tr("Imports","进口额")}
      value={compact.format(kpis.import_usd)}
      sub={share(kpis.import_usd)}
      accent="text-[#334e68]"
    />
    <KpiCard
      label={tr("Exporter concentration · HHI","出口集中度 · HHI")}
      value={kpis.hhi == null ? "—" : String(kpis.hhi)}
      sub={kpis.hhi == null ? tr("Insufficient reports","申报不足") :
        formatHhiLabel(kpis.hhi_classification, chinese)}
      to="/methodology"
    />
  </section>;
}
