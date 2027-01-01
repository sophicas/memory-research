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
    const records=byKey.get(key(company,metric,slot))??[];
    let rows=records;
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
      return {row,records,value:null,reason:rows.length>1?"conflict":"missing"};
    const native=["USD","%","days"].includes(row.unit);
    const value=native || row.value===0 ? row.value : row.usd;
    if(value==null || !Number.isFinite(value)) return {row,records,value:null,reason:"fx"};
    return {row,records,value,reason:"",checked};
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

const stocks = new Set(["Inventory","Cash","Total debt","Noncurrent long-term debt"]);

export function fiscalStart(row:Fact) {
  if(stocks.has(row.metric)) return undefined;
  if(row.start) return row.start;
  if(row.fx?.method==="average") return row.fx.start;
  // Korean fiscal labels also occur on dimensionless margins, which have no FX quote.
  if(row.source==="filings_kr_dart" && /^\d{4}( Q[1-4])?$/.test(row.period)){
    const month=row.period.length===4?1:1+3*(Number(row.period.slice(-1))-1);
    return row.period.slice(0,4)+"-"+String(month).padStart(2,"0")+"-01";
  }
}

function day(date:string|undefined) {
  if(!date || !/^\d{4}-\d{2}-\d{2}$/.test(date)) return NaN;
  const time=Date.parse(date);
  return Number.isFinite(time)&&new Date(time).toISOString().slice(0,10)===date?time/86400000:NaN;
}

type Point={row?:Fact;value:number|null};
type Comparison = {reason:"missing"|"scope"|"period"|"base"|"fx"} |
  {delta:number;unit:"points"|"days"|"percent";local?:number;translation?:number};

export function compareFiscal(now:Point,prior:Point,annual:boolean):Comparison {
  const a=now.row,b=prior.row;
  if(!a||!b||now.value==null||prior.value==null||a.value==null||b.value==null) return {reason:"missing"};
  if(a.company!==b.company||a.metric!==b.metric||a.source!==b.source||a.scope!==b.scope||
    a.unit!==b.unit||a.includes_finance_leases!==b.includes_finance_leases||
    (a.company==="Western Digital"&&periodEnd(b)<"2025-02-21")) return {reason:"scope"};
  const yearApart=(n:number)=>n>=364&&n<=371;
  const stock=stocks.has(a.metric);
  const expected=annual?"annual":"quarter";
  if(!yearApart(day(periodEnd(a))-day(periodEnd(b)))||basisOf(a)!==expected||basisOf(b)!==expected)
    return {reason:"period"};
  if(!stock){
    const duration=(r:Fact)=>day(periodEnd(r))-day(fiscalStart(r))+1;
    const valid=(n:number)=>annual?yearApart(n):n>=84&&n<=98;
    if(!valid(duration(a))||!valid(duration(b))||!yearApart(day(fiscalStart(a))-day(fiscalStart(b))))
      return {reason:"period"};
  }
  if(a.unit==="%"||a.unit==="days")
    return {delta:now.value-prior.value,unit:a.unit==="%"?"points":"days"};
  if(prior.value<=0||b.value<=0) return {reason:"base"};
  const delta=100*(now.value/prior.value-1);
  if(a.unit==="USD") return {delta,unit:"percent"};
  function verified(r:Fact,usd:number){
    const fx=r.fx;
    if(!fx||!fx.series||fx.observations<1||!Number.isFinite(fx.rate)||fx.rate<=0||
       fx.end!==periodEnd(r)||fx.method!==(stock?"close":"average")||
       (!stock&&fx.start!==fiscalStart(r))||r.value==null) return false;
    return Math.abs(r.value*fx.rate-usd)<=Math.max(0.005,Math.abs(usd)*1e-10);
  }
  if(!verified(a,now.value)||!verified(b,prior.value)||a.fx?.series!==b.fx?.series) return {reason:"fx"};
  // Reprice the current amount at the prior rate. The translation term includes the interaction.
  const local=100*(a.value/b.value-1);
  return {delta,unit:"percent",local,translation:delta-local};
}
