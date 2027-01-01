interface Evidence {
  revision: string;
  source_id?: string;
  valuation?: string;
  publication_status?: string;
}

export interface DeclarationPair {
  origin: string;
  destination: string;
  month: string;
  hs6: string;
  exporter_usd: number | null;
  importer_usd: number | null;
  exporter_evidence?: Evidence | null;
  importer_evidence?: Evidence | null;
  zero_side?: "export" | "import" | null;
}

const usd = new Intl.NumberFormat("en-US", {style:"currency", currency:"USD"});

export function ZeroConflicts({rows, chinese, inspect}: {
  rows: DeclarationPair[];
  chinese: boolean;
  inspect?: (month:string) => void;
}) {
  const conflicts = rows.filter(row => row.zero_side)
    .sort((a,b) => (b.importer_usd! + b.exporter_usd!) - (a.importer_usd! + a.exporter_usd!));
  if (!conflicts.length) return null;
  const tr = (en:string, zh:string) => chinese ? zh : en;
  const report = (label:string, value:number | null, evidence?:Evidence | null) =>
    <div className="flex flex-wrap justify-between gap-x-2">
      <span>{label} · {evidence?.source_id} · {evidence?.valuation}</span>
      <strong>{value == null ? "—" : usd.format(value)}</strong>
    </div>;
  return <details className={'rounded border px-2 py-1 text-[11px] '+(inspect
    ? "border-amber-300/40 bg-amber-300/10 text-amber-100"
    : "border-amber-300 bg-amber-50 text-amber-950")}>
    <summary className="cursor-pointer font-semibold">
      {tr("Zero and positive reports disagree","零值与正值申报不一致")} · {conflicts.length}
    </summary>
    <p className="my-1">{tr(
      "The chart uses the export report. A reported zero can reflect rounding. Check both declarations before inferring no trade.",
      "图表采用出口申报额。零值可能源于取整，请核对双方申报后再判断是否没有贸易。"
    )}</p>
    <ul className="max-h-48 overflow-y-auto">
      {conflicts.map(row => <li key={[row.origin,row.destination,row.month,row.hs6].join("-")}
        className="py-1 border-t border-amber-300/40">
        <div className="flex justify-between gap-1 flex-wrap">
          <b>{row.month} · {row.origin} → {row.destination} · {row.hs6} · {row.exporter_evidence?.revision}</b>
          {inspect && <button type="button" className="underline" onClick={()=>inspect(row.month)}>
            {tr("View month","查看月份")}
          </button>}
        </div>
        {report(tr("Export","出口"),row.exporter_usd,row.exporter_evidence)}
        {report(tr("Import","进口"),row.importer_usd,row.importer_evidence)}
      </li>)}
    </ul>
  </details>;
}
