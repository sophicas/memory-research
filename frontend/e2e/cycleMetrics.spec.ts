import { test, expect } from "@playwright/test";
import { cycleMetrics } from "../src/components/cycleMetrics";
import type { Fact } from "../src/components/FinancialMatrix";

const revenue:Fact={company:"A",source:"SEC",scope:"issuer",filing:"Q1",basis:"quarterly",unit:"USD",
  start:"2024-01-01",period:"2024-03-31",metric:"Revenue",value:200};
const gross={...revenue,metric:"Gross profit",value:100};
const capex={...revenue,metric:"Capex",value:0};
const close={...revenue,start:undefined,metric:"Inventory",value:30};
const open={...close,period:"2023-12-31",basis:"annual",filing:"FY",value:20};
function run(prior:Fact[], group=[revenue,gross,capex,close]){
  return Object.fromEntries(cycleMetrics([...prior,...group])(group).map(f=>[f.metric,f.value]));
}

test("Fiscal Q1 uses the prior year end, leap day and reported zero",()=>{
  expect(run([open])).toEqual({"Inventory days":22.75,"Inventory growth":50,"Capex / revenue":0});
  expect(run([{...open,value:0}])).toEqual({"Inventory days":13.65,"Capex / revenue":0});
  expect(run([open],[revenue,{...gross,value:200},close])).toEqual({"Inventory growth":50});
});

test("Cycle comparisons require contiguous, consistent inventory evidence",()=>{
  for(const patch of [{company:"B"},{scope:"segment"},{period:"2023-12-30"},{source:"other"},
    {filing:""},{unit:"EUR"},{value:null},{value:-1}])
    expect(run([{...open,...patch}])).toEqual({"Capex / revenue":0});
  expect(run([open,{...open,value:22}])).toEqual({"Capex / revenue":0});
});

test("Flow ratios require matching periods, currencies and filings",()=>{
  for(const patch of [{start:"2024-01-02"},{unit:"EUR"},{filing:"other"}])
    expect(run([open],[revenue,{...gross,...patch},{...capex,...patch},close])).toEqual({"Inventory growth":50});
  expect(run([open],[revenue,{...revenue,value:201},gross,close,capex])).toEqual({});
  expect(run([open],[revenue,gross,capex,close].map(f=>({...f,period:"2024-06-30"})))).toEqual({});
});


test("Quarter ratios require compatible cumulative inputs",()=>{
  const inputs=[{filing:"Q1",form:"10-K",start:"2023-04-01",period:"2024-03-31",value:300},
    {filing:"prior",form:"10-Q",start:"2023-04-01",period:"2023-12-31",value:100}];
  const rev={...revenue,cumulative_inputs:inputs};
  const profit={...gross,cumulative_inputs:inputs.map(x=>({...x,value:x.value/2}))};
  expect(run([open],[rev,profit,capex,close])).toEqual({"Inventory days":22.75,"Inventory growth":50});
  const other=inputs.map(x=>({...x,filing:"changed"}));
  expect(run([open],[rev,{...profit,cumulative_inputs:other},close])).toEqual({"Inventory growth":50});
});

test("skip inventory comparisons across the flash separation only for affected issuers",()=>{
  for(const company of ["Western Digital","Sandisk","Other"]){
    const group=[revenue,gross,capex,close].map(row=>({...row,company,period:"2025-03-31",
      start:row.start?"2025-01-01":undefined}));
    const metrics=run([{...open,company,period:"2024-12-31"}],group);
    expect(metrics).toEqual(company==="Other"
      ? {"Inventory growth":50,"Inventory days":22.5,"Capex / revenue":0}
      : {"Capex / revenue":0});
  }
});

test("WDC historical inventory comparisons require compatible filing dates",()=>{
  const company="Western Digital";
  const group=[revenue,gross,capex,close].map(row=>({...row,company,source_date:"2025-04-30"}));
  for(const source_date of [undefined,"2024-01-30","2025-01-30"]){
    expect(run([{...open,company,source_date}],group)).toEqual({"Capex / revenue":0});
  }
  expect(run([{...open,company,source_date:"2025-03-31"}],group)["Inventory growth"]).toBe(50);
});
