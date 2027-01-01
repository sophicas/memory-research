import type { Fact } from "./FinancialMatrix";

export const flashSeparation = "2025-02-21";
export const flashIssuer = (company:string) => company==="Western Digital" || company==="Sandisk";

const day = 86400000;
function date(text?: string) {
  if (!text || !/^\d{4}-\d{2}-\d{2}$/.test(text)) return NaN;
  const ms = Date.parse(text);
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0,10) === text ? ms : NaN;
}

// Earlier WDC periods can be restated in later filings after the flash separation.
export function filingSide(row:Fact) {
  const filed=date(row.source_date);
  if (!Number.isFinite(filed) || filed<date(row.period)) return "unknown";
  return filed<date(flashSeparation) ? "before" : "after";
}

// An annual filing may contain both a reported quarter and a calculated residual.
export function sameFlowEvidence(a: Fact, b: Fact) {
  const left=a.cumulative_inputs, right=b.cumulative_inputs;
  if (!left && !right) return true;
  return !!left && !!right && left.length===2 && right.length===2 &&
    left.every((x,i)=>x.filing===right[i].filing && x.start===right[i].start && x.period===right[i].period);
}

// A fiscal year's closing balance can also open the next first quarter.
const key = (f:Fact, end=f.period) => JSON.stringify([f.company,f.source,f.scope,end]);
export function cycleMetrics(facts: Fact[]) {
  const stocks = new Map<string, Fact[]>();
  for (const f of facts) {
    if (f.metric !== "Inventory") continue;
    const k = key(f);
    if (!stocks.has(k)) stocks.set(k,[]);
    stocks.get(k)!.push(f);
  }
  return (group: Fact[]) => {
    const result: Fact[] = [];
    const unique = (rows:Fact[]) => rows.length && rows.every(f =>
      f.value != null && Number.isFinite(f.value) && f.value === rows[0].value &&
      f.unit === rows[0].unit && f.start === rows[0].start);
    const revenues = group.filter(f=>f.metric==="Revenue");
    if (!unique(revenues)) return result;
    for (const r of revenues) {
      if (!r.filing || !r.scope || !r.unit || r.value == null || r.value <= 0) continue;
      const start = date(r.start);
      const days = (date(r.period)-start)/day+1;
      // Exclude stub periods and cumulative flows mislabeled as standalone quarters.
      if (!(r.basis==="annual" ? days>=364 && days<=371 :
          ["quarter","quarterly"].includes(r.basis) && days>=84 && days<=98)) continue;
      const matched = (rows: Fact[], instant=false) => unique(rows) &&
        rows.find(f=>f.filing===r.filing && f.unit===r.unit && (instant ? !f.start : f.start===r.start && sameFlowEvidence(f,r)));
      const add = (metric:string, value:number, opening?:Fact) => {
        if (Number.isFinite(value) && ![...group,...result].some(f=>f.metric===metric))
          result.push({...r,metric,value,unit:metric==="Inventory days"?"days":"%",derived:true,opening});
      };
      const capex = matched(group.filter(f=>f.metric==="Capex"));
      if (capex && capex.value!=null && capex.value>=0) add("Capex / revenue",100*capex.value/r.value);
      const close = unique(stocks.get(key(r))??[]) && matched(group.filter(f=>f.metric==="Inventory"),true);
      if (!close || close.value==null || close.value<0) continue;
      const prior = stocks.get(key(r,new Date(start-day).toISOString().slice(0,10)))??[];
      const open = unique(prior) && prior.find(f=>f.filing && !f.start && f.unit===r.unit);
      if (!open || open.value==null || open.value<0) continue;
      // Opening and closing inventory may cover different businesses after the spin-off.
      if (flashIssuer(r.company) && open.period < flashSeparation && close.period >= flashSeparation) continue;
      if (r.company==="Western Digital" && open.period<flashSeparation && open.filing!==close.filing) {
        const side=filingSide(open);
        if (side==="unknown" || side!==filingSide(close)) continue;
      }
      if (open.value>0) add("Inventory growth",100*(close.value-open.value)/open.value,open);
      const gross = matched(group.filter(f=>f.metric==="Gross profit"));
      if (gross && gross.value!=null && r.value>gross.value)
        add("Inventory days",(open.value+close.value)/2*days/(r.value-gross.value),open);
    }
    return result;
  };
}
