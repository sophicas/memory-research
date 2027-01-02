import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

for (const width of [1440, 1024, 768, 390]) {
  test('synthetic dashboard at ' + width, async ({ page, request }) => {
    test.setTimeout(120000);
    await page.setViewportSize({ width, height: 900 });
    const health = await (await request.get('/api/health')).json();
    expect(health).toMatchObject({
      is_synthetic: true, gate_1_approved: true, live_ingestion_enabled: true,
      frontend_built: true, validation_summary: expect.any(Object),
    });
    const errors: string[] = [];
    page.on('pageerror', err => errors.push(err.message));
    page.on('response', r => { if (r.status() >= 400) errors.push(r.url()); });
    for (const route of ['/', '/trade', '/mirror', '/evidence', '/methodology', '/industry', '/operator']) {
      await page.goto(route, { waitUntil: 'networkidle' });
      await expect(page.locator('main h1').first()).toBeVisible();
      await expect(page.locator('body')).toContainText(/synthetic/i);
      if (route === '/') {
        await expect(page.locator('canvas').first()).toBeVisible();
        const storageButton = page.getByRole('button', { name: /^852351/ });
        const memoryButton = page.getByRole('button', { name: /^854232/ });
        await storageButton.focus();
        await page.keyboard.press('Enter');
        await expect(storageButton).toHaveAttribute('aria-pressed', 'true');
        await page.keyboard.press('Shift+Tab');
        await expect(memoryButton).toBeFocused();
        await page.keyboard.press('Space');
        await expect(memoryButton).toHaveAttribute('aria-pressed', 'true');
        await page.evaluate(() => window.scrollTo(0, 0));
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
        await expect(page.getByRole('button',{name:'Apply dates'})).toBeVisible();

        await page.screenshot({ path: 'test-results/overview-' + width + '.png', fullPage: true });
      }
      const result = await new AxeBuilder({ page }).withRules([
        'button-name', 'image-alt', 'link-name', 'document-title', 'html-has-lang', 'aria-valid-attr',
      ]).analyze();
      expect.soft(result.violations.map(v => [v.id, v.nodes.map(n => n.target)]), route).toEqual([]);
    }
    expect(errors).toEqual([]);
  });
}

test('overview failure is visible and a reload recovers', async ({ page }) => {
  await page.route('**/api/overview/history**', route => route.fulfill({ status: 503, body: 'offline' }));
  await page.goto('/');
  await expect(page.getByText(/Failed to load Executive Overview/)).toBeVisible();
  await page.unroute('**/api/overview/history**');
  await page.reload();
  await expect(page.locator('canvas').first()).toBeVisible();
});

test('overview explains coarse historical weights in both languages', async ({ page }) => {
  const json = await (await page.request.get('/api/overview/history?compact=true')).json();
  await page.route('**/api/overview/history**', route => route.fulfill({ json: {
    ...json,
    mass_values: [{ hs6: '854232', flow: 'export', period: '2009-12', usd_per_kg: 75, coarse_comext: true }],
  }}));
  await page.goto('/');
  await expect(page.getByText(/Some EU weights appear in 100 kg steps/)).toBeVisible();
  await page.getByRole('button', { name: '中文 · 切换中文' }).click();
  await expect(page.getByText(/小批量货物可能未计入这一比值/)).toBeVisible();
});

test('overview rejects reversed dates', async ({ page }) => {
  const json = await (await page.request.get('/api/overview/history?compact=true')).json();
  await page.route('**/api/overview/history**', async route => {
    await route.fulfill({json:{...json, available_periods:['2025-10','2025-11']}});
  });
  await page.goto('/', { waitUntil: 'networkidle' });
  const from = page.getByLabel('From month', { exact: true });
  const to = page.getByLabel('To month', { exact: true });
  const first = await from.getAttribute('min');
  const last = await to.getAttribute('max');
  expect(first).toBeTruthy();
  expect(first).not.toBe(last);
  await from.fill(last!);
  await to.fill(first!);
  await page.getByRole('button', { name: 'Apply dates' }).click();
  expect(await to.evaluate((el: HTMLInputElement) => el.validationMessage)).toContain('End month');
  await to.fill(last!);
  await page.getByRole('button', { name: 'Apply dates' }).click();
  await expect(to).toHaveValue(last!);
});

test('globe shows the leading route once and exposes its coverage on hover', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/', { waitUntil: 'networkidle' });
  const card = page.locator('[data-map-expanded]');
  await expect(card.getByRole('button',{name:'2D Map'})).toHaveCount(0);
  await expect(card.getByRole('combobox',{name:'Route ranks'})).toHaveCount(0);
  await expect(card.locator('[aria-live]')).toContainText(/^1 route/);
  const globe = card.locator('canvas[aria-label*="rotatable"]');
  await globe.evaluate(el => el.scrollIntoView({ block: 'center' }));
  const box = (await globe.boundingBox())!;
  const radius = Math.min(box.height,box.width) * .43;
  // Projected midpoint of the fixture's Korea → China arc at default rotation.
  const position = { x: box.width/2 + .685*radius, y: box.height/2 - .407*radius };
  await globe.hover({ position });
  const tip = page.getByRole('tooltip');
  await expect(tip).toContainText('Korea');
  await expect(tip).toContainText('China');
  await expect(tip).toContainText('$10');
  await expect(tip).toContainText('2025-11');
  await expect(tip).toContainText('Top import source');
  await expect(tip).toContainText('Top export destination');
  // The snapshot fixture has no history parquet. Supply a separate bilateral fixture.
  await page.route("**/api/overview/history?*corridor=KOR-CHN", request => request.fulfill({
    json: {vintage:"v20261201_000000", previous:null, products:["854232"],
      coverage:[{reporter:"KOR",flow:"export",hs6:"854232",source_id:"trade_test",
        revision:"HS2022",reporter_first:"2025-10",reporter_last:"2025-11",
        pair_first:"2025-11",pair_last:"2025-11",pair_months:1}],
      memory_detail:[{month:"2025-11",origin:"KOR",code:"85423231",label:"DRAM",usd:7}],
      periods:new URL(request.request().url()).searchParams.get("date_from")==="2025-11"
        ? ["2025-11"] : ["2025-10","2025-11"], rows:[
      {month:"2025-11",origin:"KOR",destination:"CHN",hs6:"854232",revision:"HS2022",
        exporter_evidence:{revision:"HS2022"},importer_evidence:{revision:"HS2022"},
        value_usd:10,exporter_usd:10,importer_usd:11},
      {month:"2025-11",origin:"CHN",destination:"KOR",hs6:"854232",revision:"HS2022",value_usd:4,exporter_usd:null,importer_usd:4},
    ]},
  }));
  await globe.click({ position });
  await expect(card.getByText("Monthly corridor trend")).toBeVisible();
  await card.getByText("Previous period · Unavailable").click();
  await expect(card.getByText(/Requires equal-length/)).toBeVisible();
  const month = card.getByRole("slider",{name:"Inspect month"});
  await expect(card.getByRole("group",{name:"View trade from"})).toHaveCount(0);
  await expect(month).toHaveAttribute("aria-valuetext",/CHN → KOR .*KOR → CHN .*Net -\$6$/);
  await page.mouse.move(5,5);
  await expect(globe).toHaveAttribute("data-selected-pair","CHN-KOR");
  await expect(card.getByText("Mirror",{exact:true})).toBeVisible();
  await card.getByText("Memory ICs · customs detail").click();
  await expect(card.getByText("DRAM · EU CN8 85423231")).toBeHidden();
  await expect(card.getByText("Native customs codes")).toHaveCount(0);
  await month.press("Home");
  await expect(card.getByText("No reports for this month")).toBeVisible();
  await expect(card.getByText("DRAM · EU CN8 85423231")).toHaveCount(0);
  await card.getByLabel("Product month").selectOption("all");
  await expect(card.getByText("Memory ICs · customs detail")).toBeVisible();
  await expect(month).toHaveAttribute("aria-valuetext",/^2025-10 .*Net —$/);
  const download = page.waitForEvent("download");
  await card.getByText("Download corridor CSV").click();
  expect((await download).suggestedFilename()).toBe("KOR-CHN-v20261201_000000.csv");
  await expect(card.getByText("Matched mirror gap · 10.0%")).toBeVisible();
  await expect(card.getByText("Comparable months 1 / 2")).toBeVisible();
  await card.getByRole("button",{name:/Longest available history/}).click();
  await expect(card.getByText("Comparable months 1 / 1")).toBeVisible();
  await expect(month).toHaveAttribute("aria-valuemax","0");
  await card.getByRole("button",{name:"Return to selected dates"}).click();
  await expect(month).toHaveAttribute("aria-valuemax","1");
  await expect(globe).toHaveAttribute("data-selected-pair","CHN-KOR");
  await expect(page.getByText('Corridor breakdown', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Close corridor details' })).toBeVisible();
  await page.getByRole('button', { name: 'Close corridor details' }).click();
  await expect(page.getByText('Corridor breakdown', { exact: true })).toHaveCount(0);
  await expect(globe).not.toHaveAttribute("data-selected-pair","CHN-KOR");
  await page.mouse.move(1,1);
  await expect(tip).toHaveCount(0);
  // Reopen a fully covered pair and exercise a matched previous period.
  await page.route("**/api/overview/history?*corridor=KOR-CHN", request => request.fulfill({
    json: {vintage:"v20261201_000000", preview:"v20261201_000000", periods:["2025-11"],
      previous:{start:"2025-10",end:"2025-10",totals:{KOR:8}},
      rows:[{month:"2025-11",origin:"KOR",destination:"CHN",hs6:"854232",
        value_usd:10,exporter_usd:10,importer_usd:null}]},
  }));
  await globe.click({position});
  await card.getByText(/Previous period · 2025-10/).click();
  await card.getByRole("button",{name:"Zoom in", exact:true}).click();
  await expect(globe).toHaveAttribute("data-selected-pair","CHN-KOR");
  await card.getByRole("button",{name:"Zoom out", exact:true}).click();
  await expect(card.getByText("25.0%",{exact:true})).toBeVisible();
  await expect(card.getByText("Download corridor CSV")).toHaveCount(0);
  const inspect = card.getByRole("button",{name:/Line details/});
  await inspect.click();
  await expect(card.getByText("Corridor breakdown")).toHaveCount(0);
  await globe.click({position});
  await expect(card.getByText("Corridor breakdown")).toHaveCount(0);
  const selected = card.getByRole("button",{name:/^Remove /});
  await expect(selected).toHaveCount(1);
  await selected.click();
  await expect(selected).toHaveCount(0);
  // Selecting a country changes the camera. Restore the fixture projection.
  await page.reload({waitUntil:"networkidle"});
  await globe.evaluate(el => el.scrollIntoView({block:"center"}));
  await card.getByRole('button',{name:'Flows',exact:true}).click();
  await globe.hover({position});
  await expect(page.getByText('Top export destination',{exact:false})).toHaveCount(0);
  await globe.click({position:{x:box.width/2+.575*radius,y:box.height/2-.323*radius}});
  await expect(card.getByRole('button',{name:/^Remove /})).toHaveCount(1);
  await card.getByRole('button',{name:/^Remove /}).click();
  await expect(card.getByRole('button',{name:/^Remove /})).toHaveCount(0);
});

for (const fallback of [false, true]) {
  test('expand the globe, zoom and exit with Escape, fallback=' + fallback, async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    if (fallback) await page.addInitScript(() => {
      Object.defineProperty(Element.prototype, 'requestFullscreen', { value: undefined });
    });
    await page.goto('/');
    const button = (name: string) => page.getByRole('button', { name, exact: true });
    await button('Fullscreen').click();
    await expect(button('Exit fullscreen')).toBeVisible();
    await expect.poll(() => page.evaluate(() => !!document.fullscreenElement)).toBe(!fallback);
    const globe = page.locator('canvas[aria-label*="rotatable"]');
    await expect.poll(() => globe.evaluate(el => el.clientHeight)).toBeGreaterThan(600);
    const period = page.locator('[data-globe-period]');
    await button('1M').click();
    await expect(period).toHaveText(/^(\d{4}-\d{2})-01 – \1-\d{2}$/);
    await button('854232 · Memory ICs').click();
    await expect(period).not.toHaveText('Updating…');
    await expect(button('Exit fullscreen')).toBeVisible();
    await button('Zoom in').click();
    await button('Reset').first().click();
    await page.keyboard.press('Escape');
    await expect(button('Fullscreen')).toBeVisible();
    await button('Fullscreen').click();
    await button('Exit fullscreen').click();
    await expect(button('Fullscreen')).toBeVisible();
  });
}

test('economy selection expands to all partners, including non-leaders and small islands', async ({page}) => {
  await page.route('**/api/overview/history**', async route=>{
    const response=await route.fetch();
    const json=await response.json();
    json.partner_map_values = [...(json.partner_map_values ?? []),
      ...['REU','CXR','CCK','MYT','SGP','HKG','MAC'].map(code=>({adm0_a3:code,name:code,entity_id:code,total_usd:150,obs_count:1,export_usd:150,import_usd:0}))];
    json.partner_routes=[
      ['KOR','MDV',100,1,'2025-11','2025-11',100,0,1,1],
      ['MDV','KOR',200,1,'2025-11','2025-11',200,0,1,1],
    ];
    await route.fulfill({response,json});
  });
  await page.goto('/', {waitUntil:'networkidle'});
  const card=page.locator('[data-map-expanded]');
  const count=card.locator('[aria-live]');
  const search=card.getByRole('combobox',{name:/Find economy|查找经济体/});
  await expect(count).toContainText(/^1 route/);
  const globe=card.locator('canvas[aria-label*="rotatable"]');
  await expect(globe).toHaveAttribute("data-visible-pins",/\bSGP\b/);
  await expect(globe).not.toHaveAttribute("data-visible-pins",/\b(CHN|KOR|AUS|JPN)\b/);
  for (const code of ['REU','CXR','CCK','MYT']) {
    await expect(globe).toHaveAttribute("data-visible-pins",new RegExp(code));
  }
  const bounds = (await globe.boundingBox())!;
  const radius = Math.min(bounds.width,bounds.height)*.43;
  // Midpoint of Hong Kong and Macau at the initial camera rotation.
  await globe.click({position:{x:bounds.width/2+.726*radius,y:bounds.height/2-.186*radius}});
  const chooser = card.getByRole("dialog",{name:"Choose an economy"});
  await expect(chooser.getByRole("button",{name:/HKG/})).toBeVisible();
  await expect(chooser.getByRole("button",{name:/MAC/})).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(chooser).toHaveCount(0);
  await search.fill('MDV');
  await search.press('Enter');
  await expect(count).toContainText(/^2 routes/);
  await expect(card.locator('[data-globe-flag="MDV"]')).toBeVisible();
  await card.getByLabel("Minimum directional value").selectOption("1000000000");
  await expect(count).toContainText(/^0 routes/);
  await card.getByLabel("Minimum directional value").selectOption("0");
  await expect(globe).toHaveAttribute("data-visible-pins",/\bMDV\b/);
  await card.getByRole('button',{name:'Outgoing',exact:true}).click();
  await expect(count).toContainText(/^1 route/);
  await card.getByRole('button',{name:'Remove MDV'}).click();
  await search.fill('KOR');
  await search.press('Enter');
  await expect(count).toContainText(/^3 routes/);
  await expect(globe).toHaveAttribute("data-visible-pins",/\bKOR\b/);
  await card.getByRole("button",{name:"Remove KOR"}).click();
  await expect(globe).not.toHaveAttribute("data-visible-pins",/\bKOR\b/);
});


test("editing a month waits for an explicit submission", async ({page}) => {
  await page.goto("/");
  const start = page.getByLabel("From month", {exact:true});
  const finish = page.getByLabel("To month", {exact:true});
  const period = page.locator("[data-globe-period]");
  await expect(period).toContainText(/\d{4}-\d{2}/);
  const previous = await period.innerText();
  const last = await finish.inputValue();
  const queries: string[] = [];
  page.on("request", req => {
    if (req.url().includes("/api/overview/history")) queries.push(req.url());
  });
  await start.fill("");
  await start.fill(last);
  await finish.focus();
  await expect(period).toHaveText(previous);
  expect(queries).toHaveLength(0);
  await page.getByRole("button", {name:"Apply dates"}).click();
  await expect(period).toContainText(last + "-01");
  await expect.poll(() => queries.length).toBe(1);
});

test("chart controls isolate series and dates without reloading the globe", async ({page})=>{
  await page.route("**/api/overview/history**",async route=>{
    const response=await route.fetch();
    const data=await response.json();
    data.monthly_trend=Array.from({length:24},(_,i)=>({
      period_key:new Date(Date.UTC(2024,i,1)).toISOString().slice(0,7),
      export_usd:i, import_usd:1,total_usd:i+1,
    }));
    await route.fulfill({response,json:data});
  });
  await page.goto("/",{waitUntil:"networkidle"});
  const period=page.locator("[data-globe-period]");
  const scope=await period.innerText();
  const chart=page.locator('[data-chart="time"]').first();
  await expect(chart.locator("..").getByText(/^[0-9]{4}-[0-9]{2} → [0-9]{4}-[0-9]{2}$/)).toHaveCount(0);
  const start=chart.getByLabel("Chart from");
  await chart.getByLabel("Chart window").selectOption("12");
  await expect(start).toHaveValue("12");
  await chart.getByLabel("Chart to").selectOption("17");
  await expect(chart.getByLabel("Chart window")).toHaveValue("custom");
  await expect(start.locator("option")).toHaveCount(18);
  await chart.getByLabel("Chart style").selectOption("line");
  const exports=chart.getByRole("button",{name:/Exports/});
  await exports.click();
  await expect(exports).toHaveAttribute("aria-pressed","false");
  await chart.getByText("Enlarge").click();
  await expect(chart.locator("canvas")).toHaveCSS("height","460px");
  const language = page.getByRole("button",{name:/^(中文 · 切换中文|EN · Switch to English)$/});
  await language.click();
  await page.setViewportSize({width:390,height:844});
  await expect(chart.getByLabel("图表起始")).toHaveValue("12");
  await expect(chart.getByLabel("图表结束")).toHaveValue("17");
  await expect(chart.getByLabel("图表类型")).toHaveValue("line");
  const zhExports = chart.getByRole("button",{name:/出口/});
  await expect(zhExports).toHaveAttribute("aria-pressed","false");
  await expect(chart.locator("canvas")).toHaveCSS("height","460px");
  await page.setViewportSize({width:1440,height:900});
  await language.click();
  await expect(exports).toHaveAttribute("aria-pressed","false");
  await expect(start).toHaveValue("12");
  await expect(chart.getByLabel("Chart to")).toHaveValue("17");
  await expect(chart.getByLabel("Chart style")).toHaveValue("line");
  await chart.getByLabel("Reset chart").click();
  await expect(start).toHaveValue("0");
  await expect(exports).toHaveAttribute("aria-pressed","true");
  await expect(period).toHaveText(scope);
});

test("Flows off clears both moving and static arrows at deep zoom",async ({page})=>{
  await page.goto("/",{waitUntil:"networkidle"});
  const card=page.locator("[data-map-expanded]");
  const globe=card.locator('canvas[aria-label*="rotatable"]');
  await globe.scrollIntoViewIfNeeded();
  const visiblePixels=()=>globe.evaluate(el=>{
    const canvas=el as HTMLCanvasElement;
    return canvas.getContext("2d")!.getImageData(0,0,canvas.width,canvas.height).data.some(v=>v!==0);
  });
  await expect.poll(visiblePixels).toBe(true);
  const flow=card.getByRole("button",{name:"Flows",exact:true});
  await flow.click();
  await expect.poll(visiblePixels).toBe(false);
  const search=card.getByRole("combobox",{name:"Find economy"});
  await search.fill("SGP");
  await search.press("Enter");
  await expect(card.locator('[data-globe-flag="SGP"]')).toBeVisible();
  await expect(flow).toHaveAttribute("aria-pressed","false");
  for(let i=0;i<12;i++) await card.getByRole("button",{name:"Zoom in",exact:true}).click();
  await expect(globe).toHaveAttribute("data-zoom","10.00");
  await page.emulateMedia({reducedMotion:"reduce"});
  await globe.press("ArrowLeft");
  await expect.poll(visiblePixels).toBe(false);
  await card.getByRole("button",{name:"Remove SGP"}).click();
  await expect(card.locator("[data-globe-flag]")).toHaveCount(0);
});

test("landscape fullscreen leaves room for the globe",async({page})=>{
  await page.setViewportSize({width:844,height:390});
  await page.goto("/",{waitUntil:"networkidle"});
  const card=page.locator("[data-map-expanded]");
  await card.getByRole("button",{name:"Fullscreen",exact:true}).click();
  const globe=card.locator('canvas[aria-label*="rotatable"]');
  await expect.poll(()=>globe.evaluate(el=>el.clientHeight)).toBeGreaterThan(300);
  await card.getByRole("button",{name:"Filters",exact:true}).click();
  await card.getByLabel("Route filter").selectOption("mirror");
  await card.getByRole("button",{name:"Close filters"}).click();
  await card.getByRole("button",{name:"Exit fullscreen"}).click();
  await expect(card.getByLabel("Route filter")).toHaveValue("mirror");
});

test('Chinese corridor keeps HS revisions separate and marks absent products', async ({page}) => {
  const errors:string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.setViewportSize({width:1440,height:900});
  await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
  await page.route("**/api/overview/history?*corridor=KOR-CHN", request => request.fulfill({
    json:{vintage:"v20261201_000000", periods:["2021-12","2022-01"],products:["854232","852351"],
      rows:["2021-12","2022-01"].flatMap((month,i)=>["KOR","CHN"].map((origin,j)=>({
        month,origin,destination:j?"KOR":"CHN",hs6:"854232",revision:i?"HS2022":"HS2017",
        exporter_usd:10+i,importer_usd:15,value_usd:10+i,
        exporter_evidence:{revision:i?"HS2022":"HS2017"},importer_evidence:{revision:"HS2022"}
      })))}
  }));
  await page.goto('/',{waitUntil:'networkidle'});
  const globe=page.locator('canvas[aria-label*="可旋转"]');
  await globe.evaluate(el=>el.scrollIntoView({block:'center'}));
  const box=(await globe.boundingBox())!;
  const radius=Math.min(box.height,box.width)*.43;
  await globe.click({position:{x:box.width/2+.685*radius,y:box.height/2-.407*radius}});
  await expect(page.getByText("可比月份 0 / 2")).toBeVisible();
  await expect(page.getByText(/此时段跨越 HS 版本/)).toBeVisible();
  await page.getByLabel("产品月份").selectOption("all");
  const table=page.getByRole("table",{name:"按产品贸易额"});
  await expect(table).toContainText("$11");
  await expect(table).toContainText("852351");
  await page.getByRole("button",{name:"HS2017",exact:true}).click();
  await expect(table).toContainText("$10");
  await expect(table).not.toContainText("$21");
  await page.getByText("匹配申报差异 · 暂无").click();
  await expect(page.getByText(/2 组申报因 HS 版本/)).toBeVisible();
  expect(errors).toEqual([]);
});

for (const zh of [false,true]) {
  test("Coverage matrix, investigation and download rights "+(zh?"ZH":"EN"),async({page})=>{
    await page.setViewportSize({width:1440,height:900});
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const errors:string[]=[];
    page.on("pageerror",e=>errors.push(e.message));
    await page.route("**/api/coverage/**",request=>{
      const url=new URL(request.request().url());
      const meta={hs6:url.searchParams.get('hs6'),history_vintage:"v20261231_000001",national_vintage:null,restricted:zh};
      const span={first_seen:"2026-09",last_seen:"2026-10",observed_months:2};
      const route={origin:"JP",destination:"US",exports:1,imports:2,...span};
      const payload:Record<string,object>={
        summary:{...span,first_seen:"2026-07",observed_months:3,review_threshold_pct:10,codes:["JP","US","DE"],reporters:2,observed_pairs:1,possible_pairs:6,
          calendar:{start_month:"2026-07",end_month:"2026-10",months:4}},
        matrix:{rows:[route],total:1},
        "reporter-gaps":{total:2,rows:[
          {month:"2026-09",partners:[
            {reporter:"US",usd:12,source_id:"trade_us_census",revision:"HS2022",valuation:"CUSTOMS"},
            {reporter:"DE",usd:0,source_id:"trade_eurostat_comext",revision:"HS2022",valuation:"CIF"}]},
          {month:"2026-08",partners:[]}]},
        countries:{calendar_end:"2026-10",freshness:[{reporter:"JP",source_id:"trade_jp_estat",flow:"export",
          first_seen:"2026-07",last_seen:"2026-10",observed_months:2,internal_gaps:["2026-08","2026-09"],months_behind_calendar:0}],
          rows:[{...span,first_seen:"2026-07",reporter:"JP",flow:"export",source_id:"trade_jp_estat",revision:"HS2022",partners:2}]},
        pair:{rows:[
          {month:"2026-07",exporter_usd:null,importer_usd:null,comparison:"unpaired",symmetric_pct:null},
          {month:"2026-08",exporter_usd:null,importer_usd:null,comparison:"unpaired",symmetric_pct:null},
          {month:"2026-09",exporter_usd:null,importer_usd:12,export_status:"partner_absent",comparison:"unpaired",symmetric_pct:null},
          {month:"2026-10",exporter_usd:0,importer_usd:2,comparison:"same_revision",symmetric_pct:200,different_valuation:true}
        ]}
      };
      return request.fulfill({json:{...meta,...payload[url.pathname.split("/").at(-1)!]}});
    });
    await page.goto("/evidence");
    await page.getByRole("button",{name:zh?"数据覆盖":"Coverage",exact:true}).click();
    const origin=page.getByRole("searchbox",{name:zh?"始发地":"Origin"});
    await origin.fill("jp");
    await origin.press("Enter");
    await expect(origin).toHaveValue(/JP/);
    await page.getByText(zh?/来源时效 ·/:/Source freshness ·/).click();
    await page.getByText(zh?/2 · 查看月份/:/2 · Show months/).click();
    await expect(page.getByRole("button",{name:"2026-08",exact:true})).toBeVisible();
    const sources=page.getByRole("button",{name:/Download source coverage|下载来源覆盖/});
    if(zh) await expect(sources).toHaveCount(0);
    else {
      const pending=page.waitForEvent("download");
      await sources.click();
      const file=await pending;
      expect(file.suggestedFilename()).toBe("sources-854232-JP-all.json");
      const report=JSON.parse(await (await import("node:fs/promises")).readFile(await file.path(),"utf8"));
      expect(report.freshness[0].internal_gaps).toEqual(["2026-08","2026-09"]);
      expect(report.revisions[0].revision).toBe("HS2022");
    }
    await page.getByText(zh?/按来源与 HS 版本/:/Reporter history by source/).click();
    await expect(page.getByText("trade_jp_estat").first()).toBeVisible();
    await page.getByRole("button",{name:"2026-09",exact:true}).click();
    await expect(page).toHaveURL(/month=2026-09/);
    await expect(page.locator("#reporter-gap-heading")).toBeFocused();
    const gapMonth=page.getByRole("combobox",{name:zh?"缺失月份":"Missing month",exact:true});
    await expect(gapMonth).toHaveValue("2026-09");
    await expect(page.getByRole("cell",{name:zh?/申报零值/:/reported zero/})).toBeVisible();
    await expect(page.getByRole("button",{name:zh?/下载缺失月份/:/Download gaps/})).toHaveCount(zh?0:1);
    await gapMonth.selectOption("2026-08");
    await expect(page.getByText(zh?/已载入来源中无伙伴方/:/No partner report/)).toBeVisible();
    await gapMonth.selectOption("2026-09");
    if(!zh){
      const pending=page.waitForEvent("download");
      await page.getByRole("button",{name:/Download gaps/}).click();
      expect((await pending).suggestedFilename()).toBe("gaps-JP-export-854232.json");
    }
    await page.getByRole("button",{name:/· US$/}).click();
    await expect(page.getByText("200.0%")).toBeVisible();
    await expect(page).toHaveURL(/pair=JP-US/);
    await page.reload();
    await expect(gapMonth).toHaveValue("2026-09");
    const counts=page.locator("dl").filter({hasText:zh?"双方均无记录":"Neither reported"});
    await expect(counts.locator("dd")).toHaveText(zh?["1 个月","0 个月","1 个月","2 个月"]:["1 month","0 months","1 month","2 months"]);
    await expect(page.getByText("200.0%")).toBeVisible();
    await page.getByRole("button",{name:zh?"关闭明细":"Close detail"}).click();
    await page.getByRole("button",{name:/JP.*US/}).click();
    await expect(page.getByText("200.0%")).toBeVisible();
    await expect(page.getByText(zh?"仅有其他伙伴记录":"Other partners only",{exact:true})).toBeVisible();
    await expect(page.getByText(zh?"估值口径不同":"Different valuations")).toBeVisible();
    if(zh){
      await expect(page.getByText(/受限预览/)).toBeVisible();
      await expect(page.getByRole("button",{name:/下载全部月份|下载本页/})).toHaveCount(0);
    }else{
      const pending=page.waitForEvent("download");
      await page.getByRole("button",{name:/Download all months/}).click();
      expect((await pending).suggestedFilename()).toBe("coverage-JP-US-854232.json");
    }
    await page.getByLabel(zh?"覆盖产品":"Coverage product").selectOption("848620");
    await expect(page.getByText("200.0%")).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}


for (const zh of [false, true]) {
  test("Provisional Japan imports follow the selected source and flow " + (zh ? "ZH" : "EN"), async ({page}) => {
    await page.setViewportSize({width:1440,height:900});
    if (zh) await page.addInitScript(() => localStorage.setItem("language", "zh-CN"));
    const errors:string[]=[];
    page.on("pageerror", e => errors.push(e.message));
    page.on("console", m => { if (m.type() === "error") errors.push(m.text()); });
    await page.route("**/api/industry/mix", r => r.fulfill({json:{
      provisional_jp_imports:["2026-11"], proxies:[],
      rows:["trade_jp_estat","trade_us_census"].flatMap(source =>
        ["export","import"].map(flow => ({
          source, flow, month:source==="trade_jp_estat"?"2026-11":"2026-10",label:"DRAM",usd:1234
        })))
    }}));
    await page.goto("/industry",{waitUntil:"networkidle"});
    const notice=page.getByText(zh ? /九位商品编码暂定数据/ : /Provisional nine-digit data/);
    await expect(notice).toHaveCount(0);
    await page.getByLabel(zh?"流向":"Flow",{exact:true}).selectOption("import");
    await expect(notice).toBeVisible();
    await expect(notice).toContainText("2026-11");
    await page.getByLabel(zh?"数据源":"Source",{exact:true}).selectOption("trade_us_census");
    await expect(notice).toHaveCount(0);
    expect(errors).toEqual([]);
  });
}

for (const zh of [false, true]) {
  test('pair explorer keeps A as the reference country ' + (zh ? 'ZH' : 'EN'), async ({page}) => {
    await page.setViewportSize({width:1440,height:900});
    if (zh) await page.addInitScript(() => localStorage.setItem("language", "zh-CN"));
    await page.route("**/api/history/pair?*", route => {
      const q = new URL(route.request().url()).searchParams;
      const selected = q.get("country") === "US" && q.get("partner") === "JP";
      const outgoing = q.get("flow") === "export";
      return route.fulfill({json:{
        countries:["US","JP","NL"], partners:[],
        series:selected ? [["2026-01", outgoing ? 10 : 22]] : [],
        sources:selected ? [["trade_jp_estat", outgoing ? "CIF" : "FOB", outgoing ? "import" : "export"]] : [],
      }});
    });
    await page.goto("/");
    const card=page.locator("section").filter({has:page.getByRole("heading",{name:zh?"国别贸易配对查询":"Country Pair Explorer"})}).last();
    await card.getByRole("combobox",{name:zh?"经济体 A":"Country A"}).selectOption("US");
    await card.getByRole("combobox",{name:zh?"经济体 B":"Country B"}).selectOption("JP");
    await expect(card).toContainText(zh?"进口补缺":"Import fill");
    await expect(card).toContainText("-$12");
    await expect(card.getByRole("link",{name:zh?"打开可分享的贸易走廊":"Open shareable corridor"}))
      .toHaveAttribute("href","/corridor/USA-JPN?hs6=854232");
    await expect(card.locator('[title="trade_jp_estat"]').filter({hasText:"CIF"})).toContainText("US → JP");
    await expect(card.locator('[title="trade_jp_estat"]').filter({hasText:"FOB"})).toContainText("JP → US");
    const year = page.getByRole("button",{name:zh?"1年":"1Y",exact:true}).first();
    await year.click();
    await expect(year).toHaveAttribute("aria-pressed","true");
    await card.getByRole("link",{name:zh?"打开可分享的贸易走廊":"Open shareable corridor"}).click();
    await expect(page).toHaveURL(/corridor\/USA-JPN/);
    await page.goBack();
    await expect(year).toHaveAttribute("aria-pressed","true");
    await expect(card.getByRole("combobox",{name:zh?"经济体 A":"Country A"})).toHaveValue("US");
    await expect(card.getByRole("combobox",{name:zh?"经济体 B":"Country B"})).toHaveValue("JP");
    await expect(card).toContainText("-$12");
    await card.getByRole("button",{name:zh?"交换 A 和 B":"Swap A and B"}).click();
    await expect(card.getByRole("combobox",{name:zh?"经济体 A":"Country A"})).toHaveValue("JP");
    if (zh) await expect(page.getByLabel("起始月份").first()).toContainText("年");
  });
}

for (const zh of [false, true]) {
  test('point territories and coverage codes select distinct globe routes ' + (zh ? 'ZH' : 'EN'), async ({page}) => {
    const cases = {BES:'BES', BVT:'BVT', UMI:'UMI', GIB:'GIB', CCK:'CCK', CXR:'CXR',
      MYT:'MYT', TKL:'TKL', PSE:'PSX', SSD:'SDS', XKK:'KOS', ALA:'ALD', ESH:'SAH'};
    if (zh) await page.addInitScript(() => localStorage.setItem("language","zh-CN"));
    await page.route("**/api/overview/history**", async route => {
      const response = await route.fetch();
      const json = await response.json();
      json.country_map_values = [{adm0_a3:"MYT",name:"Mayotte",entity_id:"MYT",total_usd:0,
        obs_count:2,export_usd:0,import_usd:0,flow_coverage:{export:{first:"2025-01",last:"2025-03",count:2}}}];
      json.leading_routes = [];
      json.partner_routes = Object.values(cases).map(code =>
        ['DEU',code,10,1,'2026-01','2026-01',10,0,1,1]);
      await route.fulfill({response,json});
    });
    await page.goto('/',{waitUntil:'networkidle'});
    const card=page.locator('[data-map-expanded]');
    const search=card.getByRole('combobox',{name:/Find economy|查找经济体/});
    for (const [query,target] of Object.entries(cases)) {
      await search.fill(query);
      await search.press("Enter");
      await expect(card.locator('span[aria-live=polite]')).toContainText(/^1 /);
      if (query === "MYT") {
        const panel = card.locator("aside[role=region]");
        await expect(panel).toContainText(zh?"已申报 2 个月":"2 reported months");
        await expect(panel).toContainText("2025-01 – 2025-03");
        await expect(panel).toContainText(zh?"出口$0":"Exports$0");
        await expect(panel).toContainText(zh?"进口—":"Imports—");
        await expect(panel.getByRole("link",{name:zh?"进口缺失月份":"Import gaps"})).toHaveAttribute("href",/destination=YT&gaps=1/);
        await expect(panel).toContainText("HHI 10000");
        await expect(panel.getByRole("link",{name:/DEU/})).toHaveAttribute("href",/corridor\/MYT-DEU/);
      }
      await card.getByRole("button",{name:(zh?"移除 ":"Remove ")+target,exact:true}).click();
    }
  });
}

for (const zh of [false,true]) {
  test('corridor preserves both sides of a zero conflict ' + (zh?'ZH':'EN'), async ({page}) => {
    await page.setViewportSize({width:1440,height:900});
    if (zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const conflict={month:"2025-10",hs6:"854232",origin:"KOR",destination:"CHN",
      revision:"HS2022",value_usd:0,exporter_usd:0,importer_usd:2345.67,zero_side:"export",
      exporter_evidence:{revision:"HS2022",source_id:"trade_a",valuation:"FOB"},
      importer_evidence:{revision:"HS2022",source_id:"trade_b",valuation:"CIF"}};
    await page.route("**/api/overview/history?*corridor=KOR-CHN", request=>request.fulfill({
      json:{vintage:"v20261201_000000",periods:["2025-10","2025-11"],products:["854232"],
        rows:[conflict,{...conflict,month:"2025-11",zero_side:null,value_usd:12,exporter_usd:12,importer_usd:12}]}
    }));
    await page.goto("/",{waitUntil:"networkidle"});
    const globe=page.locator("canvas[data-visible-pins]");
    await globe.evaluate(el=>el.scrollIntoView({block:"center"}));
    const box=(await globe.boundingBox())!;
    const radius=Math.min(box.height,box.width)*.43;
    await globe.click({position:{x:box.width/2+.685*radius,y:box.height/2-.407*radius}});
    const warning=page.locator("details").filter({hasText:zh?"零值与正值申报不一致":"Zero and positive reports disagree"});
    await warning.locator("summary").click();
    await expect(warning).toContainText("trade_a · FOB");
    await expect(warning).toContainText("trade_b · CIF");
    await expect(warning).toContainText("$2,345.67");
    await warning.getByRole("button").click();
    await expect(page.getByLabel(zh?"产品月份":"Product month")).toHaveValue("2025-10");
    const pending=page.waitForEvent("download");
    await page.getByText(zh?"下载走廊 CSV":"Download corridor CSV").click();
    const stream=await (await pending).createReadStream();
    let csv="";
    for await (const chunk of stream) csv+=chunk.toString();
    expect(csv).toContain("0,2345.67,0,");
    expect(csv).toContain("trade_a,FOB,HS2022,trade_b,CIF,HS2022,export");
  });
}

for (const zh of [false, true]) {
  test("Industry full history and unreported months " + (zh ? "ZH" : "EN"), async ({page}) => {
    await page.setViewportSize({width:1440,height:900});
    if (zh) await page.addInitScript(() => localStorage.setItem("language", "zh-CN"));
    const rows = Array.from({length:202}, (_,i) => ({
      month:new Date(Date.UTC(2010,i,1)).toISOString().slice(0,7),
      flow:"export", source:"trade_eurostat_comext", label:"DRAM", usd:i === 0 ? 0 : 100,
    })).filter(r => r.month !== "2010-02");
    rows.push({...rows[0],month:"2010-01",label:"SRAM",usd:50});
    const comparison = [
      {month:"2010-03",flow:"export",source:"trade_us_census",native_code:"8542320015",label:"DRAM",usd:80},
      {month:"2010-03",flow:"export",source:"trade_us_census",native_code:"8542320050",label:"Unspecified ICs",usd:20},
      {month:"2010-01",flow:"import",source:"trade_us_census",label:"Flash",usd:90}
    ];
    await page.route("**/api/industry/mix", r => r.fulfill({json:{rows:[...rows,...comparison]}}));
    await page.goto("/industry");
    const chart = page.getByRole("region", {name:zh?"月度结构":"Monthly mix"});
    await expect(page.getByText(zh?"未单独申报":"Not reported separately",{exact:true})).toBeVisible();
    await expect(chart.locator(":scope > div")).toHaveCount(12);
    const range = page.getByLabel(zh?"结构统计时段":"Mix period");
    await range.selectOption("36");
    await expect(chart.locator(":scope > div")).toHaveCount(36);
    await range.selectOption("0");
    await expect(chart.locator(":scope > div")).toHaveCount(202);
    await expect(chart.locator(":scope > div").first()).toContainText("2010-01");
    await expect(chart.locator(":scope > div").nth(1)).toContainText(zh?"暂无观测值":"No observation");
    await expect(page.getByText(/201\/202/)).toBeVisible();
    await expect(page.getByText(/85423210/)).toBeVisible();
    await range.selectOption("12");
    await expect(page.getByText(/85423210/)).toHaveCount(0);
    await range.selectOption("0");
    const group=page.getByLabel(zh?"结构汇总频率":"Group mix by");
    const scale=page.getByLabel(zh?"结构图刻度":"Mix scale");
    await group.selectOption("3");
    const quarters=page.getByRole("region",{name:zh?"季度结构":"Quarterly mix"});
    await expect(quarters.locator(":scope > div")).toHaveCount(68);
    const first=quarters.getByRole("button").first();
    await expect(first).toContainText("2/3");
    await expect(first).toContainText(zh?"不完整":"Partial");
    await expect(first).toContainText("$150");
    await first.press("Enter");
    await expect(quarters).toContainText("2010-01, 2010-03");
    await expect(quarters).toContainText("$100 · 66.7%");
    await expect(quarters).toContainText("$50 · 33.3%");
    await expect(quarters).toContainText("HS2017 → HS2022");
    const comparisonPanel=page.locator("details").filter({hasText:zh?"按共同月份比较来源":"Compare sources over shared months"});
    await expect(comparisonPanel.locator("summary")).toContainText("1/2");
    await comparisonPanel.locator("summary").click();
    await expect(comparisonPanel).toContainText("2010-03");
    const us=comparisonPanel.getByRole("row").filter({hasText:"HTS"});
    await expect(us).toContainText("80.0%");
    await expect(us).toContainText("20.0%");
    const eu=comparisonPanel.getByRole("row").filter({hasText:"CN8"});
    await expect(eu.getByRole("cell").nth(1)).toHaveText("$100");
    await expect(eu.getByRole("cell").nth(4)).toHaveText("100.0%");
    await expect(eu.getByRole("cell").nth(5)).toHaveText("—");
    await expect(first).toHaveAttribute("aria-pressed","true");
    await scale.selectOption("usd");
    await expect(first).toHaveAttribute("aria-pressed","true");
    const width=await first.locator("[title^=DRAM]").evaluate(el=>parseFloat((el as HTMLElement).style.width));
    expect(width).toBeCloseTo(100/3,2);
    await group.selectOption("12");
    const years=page.getByRole("region",{name:zh?"年度结构":"Annual mix"});
    await expect(years.getByRole("button")).toHaveCount(17);
    await expect(years.getByRole("button").first()).toContainText("11/12");
    await expect(years.getByRole("button").last()).toContainText("10/12");
  });
}

for (const zh of [false, true]) {
  test("Eurostat XX is separate from numeric other " + (zh ? "ZH" : "EN"), async ({page}) => {
    await page.setViewportSize({width:1440,height:900});
    if (zh) await page.addInitScript(() => localStorage.setItem("language", "zh-CN"));
    const rows = ["Unspecified ICs", "Unallocated (XX)"].map((label, i) => ({
      source:"trade_eurostat_comext", flow:"import", month:"2026-10", native_code:i?"854232XX":"85423290", label, usd:i ? 10 : 90
    }));
    await page.route("**/api/industry/mix", r => r.fulfill({json:{rows}}));
    await page.goto("/industry");
    await page.getByLabel(zh?"流向":"Flow",{exact:true}).selectOption("import");
    await expect(page.locator('p').filter({hasText:/854232XX/})).toBeVisible();
    await expect(page.getByText(zh?"未分配（XX）":"Unallocated (XX)",{exact:false}).first()).toContainText("10.0%");
    await expect(page.locator("strong").filter({hasText:"90.0%"})).toBeVisible();
    await page.getByLabel(zh?"结构汇总频率":"Group mix by").selectOption("3");
    await page.getByLabel(zh?"结构图刻度":"Mix scale").selectOption("usd");
    await expect(page.getByText("$10",{exact:true}).first()).toBeVisible();
    await expect(page.getByText("$90",{exact:true}).first()).toBeVisible();
    await expect(page.getByText(zh?/混合或未细分 100/:/Mixed or unspecified 100/)).toBeVisible();
    await page.locator("summary").filter({hasText:zh?"原始海关编码":"Native customs codes"}).click();
    await expect(page.getByRole("row").filter({hasText:"854232XX"})).toContainText("10.0%");
  });
}

for (const zh of [false, true]) {
  test("trade route preserves importer evidence " + (zh ? "ZH" : "EN"), async ({page}) => {
    if (zh) await page.addInitScript(() => localStorage.setItem("language", "zh-CN"));
    await page.route("**/api/trade/history*", async route => {
      const response = await route.fetch();
      const data = await response.json();
      data.counting = new URL(route.request().url()).searchParams.get("counting") || "routes";
      data.rows = [{...data.rows[0], flow_code:"import", reporter_code_native:"JP",
        partner_code_native:"US", source_id:"trade_jp_estat", valuation_basis:"CIF"}];
      await route.fulfill({json:data});
    });
    await page.goto("/trade");
    const row = page.locator("main table tbody tr").first();
    await expect(row.locator("td").nth(1)).toHaveText(/US.*→.*JP/);
    await expect(row.locator('[title="trade_jp_estat"]')).toContainText(zh?"CIF · 进口补缺":"CIF · Import fill");
    await page.getByRole("combobox",{name:zh?"统计口径":"Counting"}).selectOption("declarations");
    await expect(row.locator("td").nth(1)).toContainText("JP");
    await expect(row.locator("td").nth(2)).toContainText("US");
    await expect(row).toContainText("trade_jp_estat");
  });
}

for (const zh of [false,true]) {
  test("share corridor and keep filters " + (zh ? "ZH" : "EN"), async ({page, context}) => {
    await page.setViewportSize({width:390,height:850});
    await context.grantPermissions(["clipboard-read","clipboard-write"]);
    if (zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    let calls = 0;
    await page.route("**/api/overview/history?*", async route=>{
      const q = new URL(route.request().url()).searchParams;
      expect(q.get("hs6")).toBe("854232");
      expect(q.get("date_from")).toBe("2025-02");
      expect(q.get("date_to")).toBe("2025-02");
      expect(q.get("corridor")).toMatch(/^(USA-JPN|JPN-USA)$/);
      calls++;
      await route.fulfill({json:{vintage:"v20250101_000000",periods:["2025-02"],products:["854232"],
        rows:[{month:"2025-02",origin:"USA",destination:"JPN",hs6:"854232",revision:"HS2022",
          exporter_usd:null,importer_usd:20,value_usd:20}]}});
    });
    const params="?hs6=854232&date_from=2025-02&date_to=2025-02";
    await page.goto("/corridor/USA-JPN"+params);
    await expect(page.getByText(zh?"净额视角 USA":"Net from USA")).toBeVisible();
    await page.getByRole("button",{name:zh?"复制链接":"Copy link"}).click();
    await expect.poll(()=>page.evaluate(()=>navigator.clipboard.readText())).toBe(page.url());
    await page.getByRole("link",{name:zh?"交换 A 和 B":"Swap A and B"}).click();
    await expect(page.getByText(zh?"净额视角 JPN":"Net from JPN")).toBeVisible();
    await page.reload();
    await expect(page.getByText(zh?"净额视角 JPN":"Net from JPN")).toBeVisible();
    expect(calls).toBe(3);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth <= window.innerWidth)).toBeTruthy();
    const link = page.getByRole("link",{name:"USA → JPN"});
    const trade = new URL((await link.getAttribute("href"))!, page.url());
    expect(Object.fromEntries(trade.searchParams)).toEqual({origin:"US",destination:"JP",
      date_from:"2025-02",date_to:"2025-02",hs_code:"854232",counting:"routes"});
    await page.goto("/corridor/USA-USA"+params);
    await expect(page.locator("main").getByRole("alert")).toBeVisible();
    expect(calls).toBe(3);
  });
}

for (const zh of [false,true]) {
  test("globe search by keyboard and touch " + (zh?"ZH":"EN"), async ({browser})=>{
    const page=await browser.newPage({viewport:{width:390,height:850},hasTouch:true});
    try {
      if (zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
      await page.goto("/",{waitUntil:"networkidle"});
      const card=page.locator("[data-map-expanded]");
      const country=card.getByRole("combobox",{name:zh?"查找经济体":"Find economy"});
      await country.fill("A");
      await country.press("ArrowDown");
      const selected=card.getByRole("option",{selected:true}).and(card.locator('[role="option"]'));
      await expect(selected).toHaveCount(1);
      const code=(await selected.innerText()).split(" · ").at(-1)!;
      await country.press("Enter");
      const remove=card.getByRole("button",{name:(zh?"移除 ":"Remove ")+code});
      const details = card.getByRole("button",{name:zh?"关闭经济体明细":"Close country details"});
      await page.mouse.move(1,1);
      await expect(details).toBeVisible();
      await details.tap();
      await expect(details).toBeHidden();
      await expect(remove).toBeVisible();
      await remove.tap();
      const routes=card.getByRole("combobox",{name:zh?"查找路线":"Find route"});
      await routes.fill("KOR CHN");
      const option=card.getByRole("option",{name:/KOR.*CHN/});
      await expect(option).toBeVisible();
      const box=(await option.boundingBox())!;
      expect(box.height).toBeGreaterThanOrEqual(44);
      expect(box.x+box.width).toBeLessThanOrEqual(390);
      await option.tap();
      const close=card.getByRole("button",{name:zh?"关闭走廊明细":"Close corridor details"});
      await expect(close).toBeFocused();
      await page.keyboard.press("Escape");
      await expect(routes).toBeFocused();
      await routes.fill("CHN KOR");
      await routes.press("Enter");
      await expect(card.locator("canvas[data-selected-pair=CHN-KOR]")).toHaveCount(1);
      await close.tap();
      await expect(routes).toBeFocused();
      await routes.fill("zzzz");
      await expect(card.getByText(zh?"没有匹配的路线":"No matching routes")).toBeVisible();
      await routes.press("Escape");
      await expect(routes).toHaveAttribute("aria-expanded","false");
    } finally { await page.close(); }
  });
}

for (const zh of [false,true]) {
  test("pair request failure preserves the available direction " + (zh?"ZH":"EN"), async ({page})=>{
    if (zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    let attempt=0;
    await page.route("**/api/history/pair?*", route=>{
      const importing=new URL(route.request().url()).searchParams.get("flow")==="import";
      if (!attempt || (attempt===1 && importing)) return route.fulfill({status:503,json:{}});
      return route.fulfill({json:{countries:["NL","JP"],partners:[],sources:[],
        series:attempt===3?[]:[["2026-01",importing?22:10]]}});
    });
    await page.goto("/");
    const card=page.locator("section").filter({has:page.getByRole("heading",{name:zh?"国别贸易配对查询":"Country Pair Explorer"})}).last();
    const retry=card.getByRole("button",{name:zh?"重试":"Retry"});
    const empty=card.getByText(zh?"该配对暂无贸易观测值。":"No observations for this pair.");
    await expect(card.getByRole("alert")).toContainText(zh?"两个方向":"either direction");
    await expect(empty).toHaveCount(0);
    attempt++;
    await retry.click();
    await expect(card.getByRole("alert")).toContainText(zh?"进口数据":"load imports");
    await expect(card).toContainText("$10");
    await expect(card).not.toContainText(zh?"差额:":"Gap:");
    attempt++;
    await retry.click();
    await expect(card).toContainText("-$12");
    await expect(card.getByRole("alert")).toHaveCount(0);
    attempt++;
    await card.getByRole("combobox",{name:zh?"经济体 B":"Country B"}).selectOption("JP");
    await expect(empty).toBeVisible();
  });
}

for (const zh of [false,true]) {
  test("memory types combine customs codes and preserve unknowns " + (zh?"ZH":"EN"), async ({page})=>{
    await page.setViewportSize({width:320,height:760});
    if (zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const month="2025-01";
    await page.route("**/api/overview/history?*", route=>route.fulfill({json:{
      vintage:"v20250101_000000",periods:[month],products:["854232"],
      rows:["KOR","USA"].map((origin,i)=>({month,origin,destination:i?"KOR":"USA",hs6:"854232",
        revision:"HS2022",exporter_usd:null,importer_usd:i?15:36,value_usd:i?15:36})),
      memory_detail:[
        ["KOR","002","DRAM",10],["KOR","024","DRAM",20],["USA","023","DRAM",15],
        ["KOR","041","SRAM",0],["USA","040","SRAM",0],["KOR","051","Unspecified ICs",5],
        ["KOR","061","Flash",1],["USA","060","Flash",0]
      ].map(([origin,suffix,label,usd])=>({month,origin,code:"8542320"+suffix,source_id:"trade_us_census",label,usd}))
    }}));
    await page.goto("/corridor/KOR-USA?hs6=854232");
    await page.getByText(zh?"存储芯片 · 海关明细":"Memory ICs · customs detail").click();
    const table=page.getByRole("table",{name:zh?"按存储类型汇总":"Memory by type"});
    const cells=(name:string)=>table.getByRole("row").filter({hasText:name}).getByRole("cell");
    await expect(cells("DRAM")).toHaveText(["$30","$15","+66.7%"]);
    await expect(cells("SRAM")).toHaveText(["$0","$0","—"]);
    await expect(cells(zh?"未细分":"Unspecified")).toHaveText(["$5","—","—"]);
    await expect(cells(zh?"闪存":"Flash")).toHaveText(["$1","$0","+200.0%"]);
    await page.getByText(zh?"原始海关编码":"Native customs codes").click();
    await expect(page.getByText("DRAM · US HTS/B 8542320024")).toBeVisible();
    await page.getByRole("link",{name:zh?"交换 A 和 B":"Swap A and B"}).click();
    await page.getByText(zh?"存储芯片 · 海关明细":"Memory ICs · customs detail").click();
    await expect(cells("DRAM")).toHaveText(["$15","$30","-66.7%"]);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBe(320);
    const toggle=page.getByRole("button",{name:zh?"切换导航菜单":"Toggle navigation menu"});
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-expanded","true");
    await page.keyboard.press("Escape");
    await expect(toggle).toBeFocused();
    await expect(toggle).toHaveAttribute("aria-expanded","false");
  });
}

for(const zh of [false,true]){
  test("Issuer history separates fiscal bases and conflicting evidence "+(zh?"ZH":"EN"),async({page})=>{
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const base={company:"Issuer A",metric:"Revenue",unit:"USD",period:"2025-06-30",basis:"annual",source:"SEC",
      filing:"annual-a",start:"2024-07-01",url:"https://example.org/report",value:200};
    const financials=[{...base,form:"10-K/A",source_date:"2025-09-22",concept:"Revenues",
      prior_filings:[{form:"10-K",filing:"original",concept:"Revenues",source_date:"2025-08-01",value:180}]},
      {...base,metric:"Operating income",value:50},
      {...base,metric:"Gross profit",value:120,filing:"different"},
      {...base,metric:"Capex",value:0},{...base,metric:"Capex",value:5,filing:"other"},
      {...base,period:"2024-06-30",start:"2023-07-01",metric:"Inventory",value:12},
      {...base,basis:"ytd",value:99},{...base,basis:"quarterly",value:15},
      {...base,basis:"quarterly",start:"2025-04-01",metric:"Capex",value:12,calculated:true,
        filing:"q2",concept:"PaymentsToAcquireProductiveAssets",cumulative_inputs:[
          {start:"2025-01-01",period:"2025-06-30",form:"10-Q",filing:"q2",source_date:"2025-08-08",value:30},
          {start:"2025-01-01",period:"2025-03-31",form:"10-Q",filing:"q1",source_date:"2025-05-05",value:18}]},
      {...base,company:"Lam Research",metric:"Capex including intangibles",value:15,
        concept:"PaymentsToAcquireProductiveAssets"},
      {...base,basis:"instant",metric:"Total equity",value:81}];
    await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
    await page.route("**/api/industry/mix",r=>r.fulfill({json:{rows:[]}}));
    await page.goto("/industry");
    const table=page.getByRole("table",{name:zh?"财务历史":"Financial history"});
    await expect(table).toContainText("25 %");
    await expect(table).not.toContainText("60 %");
    await expect(table).toContainText(zh?"待核查":"Review");
    await expect(table).not.toContainText("12 USD");
    await table.getByRole("button",{name:/Lam Research/}).click();
    await expect(table).toContainText(zh?"泛林将资本开支":"Lam combines capital expenditures");
    await expect(table).not.toContainText(zh?"亚马逊":"Amazon");
    await table.getByRole("button",{name:/Issuer A/}).click();
    await expect(table).toContainText("0 USD");
    await expect(table).toContainText("2024-07-01 – 2025-06-30");
    await expect(table).toContainText("2025-09-22");
    await expect(table.locator("summary")).toHaveCount(1);
    await table.getByText(zh?"早期申报":"Earlier filings",{exact:false}).first().click();
    await expect(table.getByText(/2025-08-01.*original/)).toBeVisible();
    await expect(table.getByText(/Revenues.*180 USD/)).toBeVisible();
    await expect(table.getByRole("link").first()).toHaveAttribute("href",base.url);
    await page.getByLabel(zh?"报告期结束年份":"Period end year").selectOption("2024");
    await expect(table).toContainText("12 USD");
    const basis=page.getByLabel(zh?"报告期":"Reporting period",{exact:true});
    await basis.selectOption("ytd");
    await expect(table).toContainText("99 USD");
    await expect(table).not.toContainText("15 USD");
    await basis.selectOption("quarter");
    await expect(table).toContainText("15 USD");
    await expect(table.getByText(zh?"计算值":"Calculated",{exact:true})).toBeVisible();
    await table.getByRole("button",{name:/Issuer A/}).click();
    await expect(table).toContainText(zh?"扣除出售所得与激励款":"net of sale proceeds and incentives");
    await table.getByText(zh?"单季计算":"Quarter calculation",{exact:true}).click();
    await expect(table.getByText(/30 USD.*2025-06-30/)).toBeVisible();
    await expect(table.getByText(/− 18 USD.*2025-03-31/)).toBeVisible();
    await basis.selectOption("instant");
    await expect(table).toContainText("81 USD");
  });
}

for(const zh of [false,true]){
  test("Kioxia comparative links preserve original and later filing "+(zh?"ZH":"EN"),async({page})=>{
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const financials=[{company:"Kioxia",metric:"Revenue",value:25,unit:"JPY",period:"2025-03-31",
      basis:"annual",context:"Prior1YearDuration",source:"filings_jp_edinet",filing:"S100YJ18",
      source_date:"2026-06-24",url:"https://disclosure2dl.edinet-fsa.go.jp/searchdocument/pdf/S100YJ18.pdf",
      prior_filings:[{filing:"S100TEST",form:"120",source_date:"2025-06-26",value:24,concept:"RevenueIFRS"}]}];
    await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
    await page.route("**/api/industry/mix",r=>r.fulfill({json:{rows:[]}}));
    await page.goto("/industry");
    const table=page.getByRole("table",{name:zh?"财务历史":"Financial history"});
    await expect(table.getByRole("button")).toHaveCount(1);
    await table.getByRole("button").click();
    await expect(table).toContainText(zh?"比较期数据":"Comparative figure");
    await table.locator("summary").click();
    await expect(table.getByRole("link",{name:"S100TEST"})).toHaveAttribute("href",/S100TEST.pdf$/);
    await expect(table.getByRole("link",{name:"filings_jp_edinet"})).toHaveAttribute("href",/S100YJ18.pdf$/);
  });
}

for(const zh of [false,true]){
  test("Taiwan history distinguishes earlier snapshots and corrected zero "+(zh?"ZH":"EN"),async({page})=>{
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const financials=[{company:"Phison",metric:"Revenue",value:0,unit:"TWD",period:"2026-10-01",
      basis:"month",source:"TPEx MOPS",retained:true,source_date:"2026-11-12",
      revisions:[{value:100,source_date:"2026-11-10",retrieved:"2026-11-11T00:00:00Z"}]}];
    await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
    await page.route("**/api/industry/mix",r=>r.fulfill({json:{rows:[]}}));
    await page.goto("/industry");
    await page.getByLabel(zh?"报告期":"Reporting period",{exact:true}).selectOption("month");
    const table=page.getByRole("table",{name:zh?"财务历史":"Financial history"});
    await expect(table).toContainText(zh?"历史快照":"Earlier snapshot");
    await expect(table).toContainText("0 USD");
    await table.getByRole("button",{name:/Phison/}).click();
    await table.locator("summary").click();
    await expect(table.getByText(/2026-11-10.*100 TWD/)).toBeVisible();
  });
}

for(const zh of [false,true]){
  test("USD comparisons retain original evidence "+(zh?"ZH":"EN"),async({page})=>{
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const row={company:"Example",period:"2025-12-31",basis:"annual",source:"TWSE MOPS",unit:"TWD"};
    const financials=[{...row,metric:"Revenue",value:4000,usd:125,
      fx:{method:"average",start:"2025-01-01",end:row.period,observations:250,rate:0.03125,series:"DEXTAUS"}},
      {...row,metric:"Cash",value:900}];
    await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
    await page.route("**/api/industry/mix",r=>r.fulfill({json:{rows:[]}}));
    await page.goto("/industry");
    const table=page.getByRole("table",{name:zh?"财务历史":"Financial history"});
    await expect(table).toContainText("125 USD");
    await expect(table).toContainText(zh?"汇率缺失":"FX unavailable");
    await expect(table).not.toContainText("TWD");
    await table.getByRole("button",{name:/Example/}).click();
    await expect(table).toContainText("4,000 TWD");
    await expect(table.getByRole("link",{name:/DEXTAUS/})).toHaveAttribute("href","https://fred.stlouisfed.org/series/DEXTAUS");
  });
}

for(const zh of [false,true]){
  test("Flash separation scope "+(zh?"ZH":"EN"),async({page})=>{
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const row={basis:"annual",source:"SEC EDGAR",unit:"USD",metric:"Revenue",value:120};
    const financials=[
      {...row,company:"Sandisk",start:"2024-06-29",period:"2025-06-27"},
      {...row,company:"Western Digital",start:"2023-07-01",period:"2024-06-28"}];
    await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
    await page.route("**/api/industry/mix",r=>r.fulfill({json:{rows:[]}}));
    await page.goto("/industry");
    const table=page.getByRole("table",{name:zh?"财务历史":"Financial history"});
    await expect(table.getByRole("button",{name:/Western Digital/})).toContainText(zh?"分拆前":"Before separation");
    await expect(table.getByRole("button",{name:/Western Digital/})).toContainText(zh?"核对披露口径":"Check filing scope");
    const button=table.getByRole("button",{name:/Sandisk/});
    await expect(button).toContainText(zh?"跨分拆日":"Spans separation");
    await button.click();
    await expect(table).toContainText(zh?"终止经营业务":"discontinued operations");
  });
}

for(const zh of [false,true]){
  test("Debt coverage and lease scope "+(zh?"ZH":"EN"),async({page})=>{
    if(zh) await page.addInitScript(()=>localStorage.setItem("language","zh-CN"));
    const row={basis:"annual",period:"2026-06-30",source:"SEC EDGAR",unit:"USD",metric:"Total debt",calculated:true};
    const financials=[
      {...row,company:"Microsoft",value:1234,includes_finance_leases:false,
        debt_inputs:{LongTermDebtCurrent:234,LongTermDebtNoncurrent:1000}},
      {...row,company:"Micron",value:200,includes_finance_leases:true,
        debt_inputs:{LongTermDebtAndFinanceLeaseObligationsCurrent:200,LongTermDebtAndFinanceLeaseObligationsNoncurrent:0}}];
    await page.route("**/api/context",r=>r.fulfill({json:{financials}}));
    await page.route("**/api/industry/mix",r=>r.fulfill({json:{rows:[]}}));
    await page.goto("/industry");
    const table=page.getByRole("table",{name:zh?"财务历史":"Financial history"});
    await expect(table).toContainText(zh?"债务总额":"Total debt");
    await expect(table.getByText(zh?"含融资租赁":"Incl. finance leases",{exact:true})).toBeVisible();
    await expect(table.getByText(zh?"不含融资租赁":"Excl. finance leases",{exact:true})).toBeVisible();
    await table.getByRole("button",{name:/Microsoft/}).click();
    await expect(table).toContainText("LongTermDebtCurrent · 234 USD");
  });
}

test("Mirror reloads the first page when its page size changes", async({page})=>{
  await page.goto("/mirror");
  const size=page.locator('select').filter({has:page.locator('option[value="500"]')}).first();
  await expect(size).toHaveValue("100");
  for(const n of ["25","250"]){
    const response=page.waitForResponse(r=>{
      const url=new URL(r.url());
      return url.pathname==="/api/mirror"&&url.searchParams.get("page_size")===n;
    });
    await size.selectOption(n);
    const res=await response;
    expect(res.ok()).toBeTruthy();
    expect(new URL(res.url()).searchParams.get("page")).toBe("1");
  }
});
