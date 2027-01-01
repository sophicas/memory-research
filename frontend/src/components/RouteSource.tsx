import { useI18n } from "../i18n";

export const REPORTING_COUNTRIES = [
  "AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR",
  "HR", "HU", "IE", "IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO",
  "SE", "SI", "SK", "US", "JP",
];

export function RouteSource({source, basis, side, direction}: {
  source: string; basis?: string | null; side: string; direction?: string;
}) {
  const { chinese } = useI18n();
  const names: Record<string, string> = {
    trade_eurostat_comext: chinese ? "欧盟 Comext" : "EU Comext",
    trade_jp_estat: chinese ? "日本 e-Stat" : "JP e-Stat",
    trade_us_census: chinese ? "美国普查局" : "US Census",
    trade_un_comtrade: "UN Comtrade",
  };
  const evidence = side === "import" ? (chinese ? "进口补缺" : "Import fill")
    : side === "export" ? (chinese ? "出口申报" : "Export") : side;
  const valuation = !basis || basis === "unspecified" ? (chinese ? "口径未注明" : "Unspecified") : basis;
  return <span title={source} className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 py-1 text-[10px] text-slate-700">
    {direction && <strong>{direction}</strong>}
    {[names[source] ?? source, valuation, evidence].join(" · ")}
  </span>;
}
