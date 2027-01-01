import {expect,test} from "@playwright/test";
import {compareFiscal, fiscalStart} from "../src/components/companySeries";
import type {Fact} from "../src/components/FinancialMatrix";

function amount(year:number,value:number,rate:number):Fact{
  const start=year+"-01-01",period=year+"-12-31";
  return {company:"Samsung Electronics",metric:"Revenue",period,basis:"annual",source:"filings_kr_dart",
    scope:"consolidated",start,value,usd:value*rate,unit:"KRW",
    fx:{start,end:period,series:"DEXKOUS",method:"average",rate,last:period,observations:250}};
}
const old=amount(2024,100000,0.001);
const latest=amount(2025,120000,0.00075);
function compare(a:Fact,b=old){
  return compareFiscal({row:a,value:a.usd??null},{row:b,value:b.usd??null},true);
}

test("currency contribution reconciles growth even when its sign reverses",()=>{
  const result=compare(latest);
  if("reason" in result) throw Error(result.reason);
  expect(result.delta).toBeCloseTo(-10);
  expect(result.local).toBeCloseTo(20);
  expect(result.translation).toBeCloseTo(-30);
  expect(compare(amount(2025,0,0.00075))).toMatchObject({delta:-100,translation:0});
  expect(compare(latest,amount(2024,0,0.001))).toEqual({reason:"base"});
});

test("invalid comparisons stay unavailable",()=>{
  expect(compare({...latest,scope:"segment"})).toEqual({reason:"scope"});
  expect(compare({...latest,start:"2025-04-01"})).toEqual({reason:"period"});
  expect(compare({...latest,period:"2025-12-40"})).toEqual({reason:"period"});
  expect(compare({...latest,usd:900})).toEqual({reason:"fx"});
  expect(compare({...latest,fx:undefined})).toEqual({reason:"fx"});
  expect(compare({...latest,fx:{...latest.fx!,method:"close"}})).toEqual({reason:"fx"});
  expect(compare({...latest,fx:{...latest.fx!,series:"other"}})).toEqual({reason:"fx"});
});

test("closing balances do not use the quote search window as a fiscal start",()=>{
  const balance=(f:Fact):Fact=>({...f,metric:"Inventory",start:undefined,
    fx:{...f.fx!,start:f.period.slice(0,7)+"-01",method:"close",observations:1}});
  expect(fiscalStart(balance(latest))).toBeUndefined();
  expect(compare(balance(latest),balance(old))).toHaveProperty("translation");
});

for(const zh of [false,true]) test("FX explanation and prior evidence "+(zh?"ZH":"EN"),async({page})=>{
  if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
  const financials=[{...old,filing:"older"},{...latest,filing:"newer"}];
  await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
  await page.goto("/industry?companies=peers");
  await page.getByRole("button",{name:/Samsung Electronics/}).click();
  await expect(page.getByText(/KRW \+20%/)).toContainText(zh?"汇率影响 -30 个百分点":"FX effect -30 pp");
  await page.getByText(zh?"同比计算依据":"How this changed").click();
  await page.getByRole("button",{name:/older/}).click();
  await expect(page.getByRole("table",{name:zh?"财务历史":"Financial history"})).toContainText("older");
});
