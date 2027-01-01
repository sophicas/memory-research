import type {Fact} from "./FinancialMatrix";

// The accession prefix may identify a filing agent. Use the issuer CIK from Companyfacts.
export function filingUrl(row:Fact, accession=row.filing) {
  if (!accession) return undefined;
  if (row.source==="filings_sec_edgar" && /^\d{10}-\d{2}-\d{6}$/.test(accession)) {
    const cik=/^https:\/\/data\.sec\.gov\/api\/xbrl\/companyfacts\/CIK(\d{10})\.json$/.exec(row.url??"")?.[1];
    if (cik && Number(cik)>0)
      return "https://www.sec.gov/Archives/edgar/data/"+Number(cik)+"/"+accession.replaceAll("-","")+"/"+accession+"-index.html";
  }
  if (row.source==="filings_kr_dart" && /^\d{14}$/.test(accession))
    return "https://dart.fss.or.kr/dsaf001/main.do?rcpNo="+accession;
  if (row.source==="filings_jp_edinet" && /^S[A-Z0-9]{7}$/.test(accession))
    return "https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/"+accession+".pdf";
}

export function evidenceUrl(row:Fact) {
  const link=filingUrl(row);
  if(link) return link;
  // Never forward an API query string, fragments or embedded credentials.
  try {
    const url=new URL(row.url??"");
    if(url.protocol==="https:"&&!url.username&&!url.password&&!url.search&&!url.hash)
      return url.href;
  } catch { /* No verified source URL. */ }
}

export function localReportAllowed(host:string) {
  return ["localhost","127.0.0.1","[::1]"].includes(host);
}

function cell(value:string|number|undefined) {
  if(typeof value==="number") return String(value);
  const text=(value??"").replace(/[\r\n\t]/g," ");
  const safe=/^\s*[=+@-]/.test(text)?"'"+text:text;
  return '"'+safe.replaceAll('"','""')+'"';
}

export function secReport(rows:Fact[],host:string) {
  if(!localReportAllowed(host)) return;
  const lines=["company,basis,start,period,scope,metric,value,unit,classification,source,accession,filing_date,filing_url,concept,additional_accessions,additional_urls,fx_series,fx_rate,finance_leases"];
  for(const r of rows){
    if(r.source!=="filings_sec_edgar"||r.value==null||!Number.isFinite(r.value)) continue;
    const link=filingUrl(r);
    if(!link) continue;
    const converted=!["USD","%","days"].includes(r.unit);
    if(converted && (!r.fx||!Number.isFinite(r.usd)||!Number.isFinite(r.fx.rate)||r.fx.rate<=0)) continue;
    const inputs=[...(r.cumulative_inputs??[]).map(v=>v.filing),...(r.input_filings??[])];
    if(r.opening){
      if(r.opening.source!==r.source||r.opening.company!==r.company||!r.opening.filing) continue;
      inputs.push(r.opening.filing);
    }
    const ids=[...new Set(inputs)].filter(id=>id!==r.filing);
    const links=ids.map(id=>filingUrl(r,id));
    if(links.some(url=>!url)) continue;
    const calc=r.calculated||r.derived||r.metric==="FCF"||r.metric==="Gross margin";
    lines.push([r.company,r.basis,r.start,r.period,r.scope,r.metric,converted?r.usd:r.value,
      converted?"USD":r.unit,calc?"calculated":converted?"converted":"reported","SEC EDGAR",
      r.filing,r.source_date,link,r.derived?undefined:r.concept,ids.join(" | "),links.join(" | "),
      converted?r.fx?.series:undefined,converted?r.fx?.rate:undefined,r.includes_finance_leases?.toString()
    ].map(cell).join(","));
  }
  if(lines.length>1) return {count:lines.length-1,csv:"\uFEFF"+lines.join("\r\n")+"\r\n"};
}

export function downloadReport(csv:string) {
  const href=URL.createObjectURL(new Blob([csv],{type:"text/csv;charset=utf-8"}));
  const a=document.createElement("a");
  a.href=href;
  a.download="sec-financials.csv";
  a.click();
  setTimeout(()=>URL.revokeObjectURL(href),1000);
}
