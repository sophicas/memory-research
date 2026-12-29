export function tradeTiers(maxVal: number) {
  const fmt = (v: number) => {
    if (v >= 1e9) return `$${(v / 1e9).toFixed(v >= 1e10 ? 0 : 1)}B`;
    if (v >= 1e6) return `$${(v / 1e6).toFixed(v >= 1e8 ? 0 : 1)}M`;
    if (v >= 1e3) return `$${(v / 1e3).toFixed(0)}K`;
    return `$${Math.round(v)}`;
  };
  // Choose clean rounded breakpoints scaled to maxVal
  const stops = [0.002, 0.01, 0.04, 0.12, 0.35].map((p) => maxVal * p);
  const colors = [
    "#36536e", // Tier 1: very low
    "#446885", // Tier 2: low
    "#5581a1", // Tier 3: lower-mid
    "#6899b9", // Tier 4: mid-high
    "#86b4d0", // Tier 5: high
    "#a3cfe5", // Tier 6: top hub
  ];
  return [
    { min: 0, max: stops[0], color: colors[0], label: `< ${fmt(stops[0])}` },
    {
      min: stops[0],
      max: stops[1],
      color: colors[1],
      label: `${fmt(stops[0])}–${fmt(stops[1])}`,
    },
    {
      min: stops[1],
      max: stops[2],
      color: colors[2],
      label: `${fmt(stops[1])}–${fmt(stops[2])}`,
    },
    {
      min: stops[2],
      max: stops[3],
      color: colors[3],
      label: `${fmt(stops[2])}–${fmt(stops[3])}`,
    },
    {
      min: stops[3],
      max: stops[4],
      color: colors[4],
      label: `${fmt(stops[3])}–${fmt(stops[4])}`,
    },
    {
      min: stops[4],
      max: Infinity,
      color: colors[5],
      label: `≥ ${fmt(stops[4])}`,
    },
  ];
}

export function TradeLegend({
  valueTiers,
  partner,
  chinese,
}: {
  valueTiers: ReturnType<typeof tradeTiers>;
  partner: boolean;
  chinese: boolean;
}) {
  const tr = (en: string, zh: string) => (chinese ? zh : en);
  return (
    <div className="pointer-events-none absolute left-2 bottom-2 sm:left-4 sm:bottom-4 rounded-sm bg-white/[.95] border border-[#dde2e8] px-3 py-2 text-[10px] text-[#334e68] shadow-xs">
      <div className="font-semibold mb-1.5 text-[#061329]">
        {partner
          ? tr("Partner Trade (USD)", "伙伴贸易额（美元）")
          : tr("Reporter Trade (USD)", "报告方贸易额（美元）")}
      </div>
      <div className="grid grid-cols-2 gap-x-3 gap-y-1 tabular-nums">
        {valueTiers.map((tier) => (
          <div key={tier.label} className="flex items-center gap-1.5">
            <span
              className="inline-block w-3 h-2.5 rounded-[1px] shrink-0 border border-[#061329]/15"
              style={{ backgroundColor: tier.color }}
            />
            <span className="whitespace-nowrap">{tier.label}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
