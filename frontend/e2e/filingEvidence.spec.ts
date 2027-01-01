import { test,expect } from "@playwright/test";
import type { Fact } from "../src/components/FinancialMatrix";
import { filingUrl,evidenceUrl,secReport } from "../src/components/filingEvidence";

const row:Fact={company:"Microsoft",basis:"annual",source:"filings_sec_edgar",unit:"USD",
  metric:"Revenue",value:100,start:"2025-07-01",period:"2026-06-30",filing:"0001193125-26-323660",
  url:"https://data.sec.gov/api/xbrl/companyfacts/CIK0000789019.json"};
const url="https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/0001193125-26-323660-index.html";
const previous="0000950170-25-100235";
const dart={...row,company:"Samsung Electronics",source:"filings_kr_dart",filing:"20240312000736"};
test("Use issuer CIK for agent submissions and validate filing identifiers",()=>{
  expect(filingUrl(row)).toBe(url);
  expect(filingUrl(dart)).toBe("https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20240312000736");
  expect(filingUrl({...row,source:"filings_jp_edinet",filing:"S100YJ18"})).toMatch(/pdf\/S100YJ18.pdf$/);
  expect(filingUrl({...row,filing:"../../file"})).toBeUndefined();
  expect(filingUrl({...row,url:row.url!.replace("data.sec.gov","data.sec.gov.example.org")})).toBeUndefined();
  expect(evidenceUrl({...row,url:row.url+"?key=sentinel"})).toBeUndefined();
});
test("Personal SEC report fails closed on host, provenance and incomplete conversions",()=>{
  for(const host of ["localhost.example","example.org","dashboard.run.app"])
    expect(secReport([row],host)).toBeUndefined();
  expect(secReport([dart,{...row,unit:"EUR"},{...row,filing:"invalid"},
    {...row,input_filings:["unknown"]},{...row,value:null}],"localhost")).toBeUndefined();
  const report=secReport([{...row,value:-5,company:" =formula",input_filings:[row.filing!,previous],calculated:true},
    {...row,value:0},{...row,unit:"EUR",usd:115,fx:{series:"DEXUSEU",method:"average",
      start:row.start!,end:row.period,last:row.period,rate:1.15,observations:250}}],"127.0.0.1")!;
  expect(report.count).toBe(3);
  expect(report.csv).toContain("' =formula");
  expect(report.csv).toContain(',-5,"USD","calculated"');
  expect(report.csv).toContain(',0,"USD","reported"');
  expect(report.csv).toContain(',115,"USD","converted"');
  expect(report.csv).toContain(previous+"-index.html");
});

for(const zh of [false,true]) test("Cited financial download follows issuer filters "+(zh?"ZH":"EN"),async({page})=>{
  if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
  const financials=[dart,{...row,prior_filings:[{filing:previous,value:90,form:"10-K"}]}];
  await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
  await page.route("**/api/industry/mix",r=>r.fulfill({json:{rows:[]}}));
  await page.goto("/industry");
  const table=page.getByRole("table",{name:zh?"财务历史":"Financial history"});
  await table.getByRole("button",{name:/Microsoft/}).click();
  await expect(table.getByRole("link",{name:"filings_sec_edgar"})).toHaveAttribute("href",url);
  await table.locator("summary").first().click();
  await expect(table.getByRole("link",{name:previous})).toHaveAttribute("href",filingUrl(row,previous)!);
  const csv=page.getByRole("button",{name:zh?/下载 SEC 报告/:/Download SEC report/});
  const waiting=page.waitForEvent("download");
  await csv.click();
  const download=await waiting;
  expect(download.suggestedFilename()).toBe("sec-financials.csv");
  const stream=await download.createReadStream();
  let text="";
  for await(const chunk of stream) text+=chunk.toString();
  expect(text).toContain(url);
  expect(text).not.toContain("Samsung");
  await page.getByLabel(zh?"公司":"Company",{exact:true}).selectOption("Samsung Electronics");
  await expect(csv).toHaveCount(0);
});
