import { test,expect } from "@playwright/test";

for(const width of [390,1440]) for(const zh of [false,true]){
  test("Issuer previews "+width+(zh?" ZH":" EN"),async({page})=>{
    const errors:string[]=[];
    page.on("pageerror",err=>errors.push(err.message));
    await page.setViewportSize({width,height:900});
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const base={basis:"annual",unit:"USD",metric:"Revenue",period:"2025-12-31",start:"2025-01-01",source:"SEC",filing:"example"};
    const financials=[
      {...base,company:"Micron",value:500},
      {...base,company:"Micron",value:400,period:"2024-12-31",start:"2024-01-01"},
      {...base,company:"Micron",metric:"Gross profit",value:100},
      {...base,company:"Micron",value:600,period:"2026-12-31",start:"2026-01-01"},
      {...base,company:"Sandisk",value:0},
      {...base,company:"Kioxia",unit:"JPY",value:55555},
      {...base,company:"SK hynix",unit:"KRW",value:500000,usd:400},
      {...base,company:"Macronix",value:12},
      {...base,company:"Macronix",value:13}
    ];
    await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
    await page.goto("/industry?companies=peers");
    const fits=async()=>expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
    await expect(page.getByRole("heading",{name:/2025/})).toBeVisible();
    await expect(page.getByText(/3 \/ 8/)).toBeVisible();
    const peer=(name:RegExp)=>page.getByRole("button",{name}).first();
    await expect(peer(/Sandisk/)).toContainText("0 USD");
    await expect(peer(/Kioxia/)).toContainText(zh?"缺少汇率":"FX unavailable");
    await expect(peer(/SK hynix/)).toContainText("400 USD");
    await expect(peer(/Macronix/)).toContainText(zh?"多条记录":"Multiple records");
    await expect(page.getByText(/\+25%/)).toBeVisible();
    await fits();
    await peer(/SK hynix/).click();
    await expect(page.getByRole("heading",{name:"SK hynix"})).toBeVisible();
    await peer(/Micron/).click();
    await peer(zh?/查看公司详情/:/Explore company/).click();
    await expect(page).toHaveURL(/companies=profile/);
    await expect(page.getByRole("heading",{name:/Micron.*2025/})).toBeVisible();
    await fits();
    await page.getByRole("button",{name:"20%",exact:true}).click();
    await expect(page.getByRole("table",{name:zh?"财务历史":"Financial history"})).toContainText("example");
    await fits();
    expect(errors).toEqual([]);
  });
}

test("SK hynix quarterly evidence stays separate when windows or values disagree",async()=>{
  const base={basis:"quarterly",unit:"KRW",metric:"Revenue",company:"SK hynix",fx:{start:"2026-01-01",end:"2026-03-31"}};
  const dart={...base,source:"filings_kr_dart",period:"2026 Q1",value:220046000000,usd:170000000};
  const news={...base,source:"SK hynix newsroom",period:"2026-03-31",value:220000000000,usd:169990000};
  const {buildSeries}=await import("../src/components/companySeries");
  for(const row of [news,{...news,value:220100000000},{...news,fx:{...news.fx,start:"2026-01-02"}}]){
    const data=buildSeries([dart,row] as any,false);
    const result=data.get("SK hynix","Revenue",data.periods[0]);
    expect(result.value).toBe(row===news?dart.usd:null);
  }
});
