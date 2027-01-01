import { basisOf, groupFacts, type Fact } from "./FinancialMatrix";

export function periodEnd(row:Fact) {
  if (/^\d{4}-\d\d-\d\d$/.test(row.period)) return row.period;
  const q=/^(\d{4}) Q([1-4])$/.exec(row.period);
  if(q) return q[1]+"-"+["03-31","06-30","09-30","12-31"][+q[2]-1];
  return row.fx?.end ?? (/^\d{4}$/.test(row.period) ? row.period+"-12-31" : "");
}

export function buildSeries(facts:Fact[],annual:boolean) {
  const byKey=new Map<string,Fact[]>();
  const key=(company:string,metric:string,slot:number)=>JSON.stringify([company,metric,slot]);
  const periods=new Set<number>();
  const selected=facts.filter(f=>basisOf(f)===(annual?"annual":"quarter"));
  for(const [,rows] of groupFacts(selected,facts)) for(const f of rows) {
    const end=periodEnd(f);
    if(!end || !Number.isFinite(Date.parse(end))) continue;
    const slot=annual?+end.slice(0,4):+end.slice(0,4)*4+Math.floor((+end.slice(5,7)-1)/3);
    periods.add(slot);
    const id=key(f.company,f.metric,slot);
    if(!byKey.has(id)) byKey.set(id,[]);
    byKey.get(id)!.push(f);
  }
  function get(company:string,metric:string,slot:number) {
    let rows=byKey.get(key(company,metric,slot))??[];
    // The same SK hynix release can appear in whole KRW and rounded to KRW 0.1bn.
    // Keep both in evidence. Prefer the filing only for matching windows and precision.
    let checked=false;
    if(company==="SK hynix" && rows.length===2 && ["Revenue","Operating income"].includes(metric)){
      const dart=rows.find(r=>r.source==="filings_kr_dart");
      const news=rows.find(r=>r.source==="SK hynix newsroom");
      if(dart?.unit==="KRW" && news?.unit==="KRW" && dart.fx?.start && dart.fx.start===news.fx?.start &&
        dart.fx.end===news.fx.end && dart.value!=null && news.value!=null &&
        news.value%100_000_000===0 && Math.abs(dart.value-news.value)<=50_000_000){
        rows=[dart];
        checked=true;
      }
    }
    const row=rows[0] as Fact|undefined;
    if(!row || rows.length>1 || row.value==null || !Number.isFinite(row.value))
      return {row,value:null,reason:rows.length>1?"conflict":"missing"};
    const native=["USD","%","days"].includes(row.unit);
    const value=native || row.value===0 ? row.value : row.usd;
    if(value==null || !Number.isFinite(value)) return {row,value:null,reason:"fx"};
    return {row,value,reason:"",checked};
  }
  return {get,periods:[...periods].sort((a,b)=>b-a)};
}

export function windowEnd(periods:number[],count:(slot:number)=>number,size:number) {
  // Most complete end bucket first. Sorted descending, so ties prefer recency.
  let best=periods[0], n=-1;
  for(const slot of periods){
    const covered=count(slot);
    if(covered===size) return slot;
    if(covered>n){best=slot;n=covered}
  }
  return best;
}
