import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// Run with npm run test:preview against the local dashboard and recovered data.
test.use({ baseURL: process.env.UX8_BASE_URL || "http://127.0.0.1:8081" });

test.describe("Part 8 UX regressions", () => {
  test("ZH language toggle satisfies WCAG label-content-name-mismatch", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/`, { waitUntil: "networkidle" });
    const toggle = page.getByRole("button", { name: /中文/ });
    await expect(toggle).toBeVisible();
    await toggle.click();
    const enToggle = page.getByRole("button", { name: /EN/ });
    await expect(enToggle).toBeVisible();
    const axe = await new AxeBuilder({ page })
      .withRules(["label-content-name-mismatch"])
      .analyze();
    expect(axe.violations).toEqual([]);
  });

  test("EvidencePage survives empty/partial API payload without crashing", async ({ page }) => {
    await page.route("**/api/evidence**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({}),
      })
    );
    await page.goto(`/evidence`, { waitUntil: "networkidle" });
    await expect(page.getByText("Something went wrong")).toHaveCount(0);
    await expect(
      page.getByText("No qualitative institutional sources are listed in this response.")
    ).toBeVisible();
    await expect(
      page.getByText("No unverified discovery leads are listed in this response.")
    ).toBeVisible();
    await expect(
      page.getByText("No source catalogue entries are available in this response.")
    ).toBeVisible();
  });

  test("EvidencePage 500 shows Retry and live view passes axe contrast + focusable table", async ({ page }) => {
    let shouldFail = true;
    await page.route("**/api/evidence**", (route) => {
      if (shouldFail) {
        return route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"boom"}' });
      }
      return route.continue();
    });
    await page.goto(`/evidence`, { waitUntil: "networkidle" });
    const alert = page.getByRole("alert");
    await expect(alert).toBeVisible();
    shouldFail = false;
    const reload = page.waitForResponse("**/api/evidence**");
    await alert.getByRole("button", { name: "Retry" }).click();
    expect((await reload).ok()).toBeTruthy();
    await expect(page.getByRole("region", { name: "Complete source catalogue" })).toBeVisible();
    const tabIndex = await page
      .getByRole("region", { name: "Complete source catalogue" })
      .getAttribute("tabindex");
    expect(tabIndex).toBe("0");
    const axe = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
    expect(axe.violations).toEqual([]);
  });

  test("TradePage handles empty payload without NaN pagination and shows error row on 500", async ({ page }) => {
    await page.route("**/api/trade/history**", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ rows: [], total: 0, page: 1, page_size: 50 }),
      })
    );
    await page.goto(`/trade`, { waitUntil: "networkidle" });
    await expect(page.getByText("Page 1 / NaN")).toHaveCount(0);
    await expect(page.getByText("Page 1 / 1")).toBeVisible();

    await page.unroute("**/api/trade/history**");
    await page.route("**/api/trade/history**", (route) =>
      route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"boom"}' })
    );
    await page.reload({ waitUntil: "networkidle" });
    await expect(page.getByRole("alert").getByRole("button", { name: "Retry" })).toBeVisible();
    await expect(page.getByText("No observations match the active filters.")).toHaveCount(0);
    await expect(
      page.getByText("Could not load observations due to a request error. Use Retry above.")
    ).toBeVisible();
  });

  test("TradePage formats large row counts with commas", async ({ page }) => {
    await page.goto(`/trade`, { waitUntil: "networkidle" });
    const tab = page.getByRole("tab", { name: /Data Table \(/ });
    await expect(tab).toBeVisible();
    const text = await tab.textContent();
    expect(text).toMatch(/Data Table \(\d{1,3}(,\d{3})*\)/);
  });

  test("OverviewPage shows Retry on 500 and keeps mobile product scope unclipped", async ({ page }) => {
    let shouldFail = true;
    await page.route("**/api/overview/history**", (route) => {
      if (shouldFail) {
        return route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"boom"}' });
      }
      return route.continue();
    });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/`, { waitUntil: "networkidle" });
    await expect(page.getByRole("alert").getByRole("button", { name: "Retry" })).toBeVisible();
    shouldFail = false;
    await page.getByRole("alert").getByRole("button", { name: "Retry" }).click();
    await expect(page.getByRole("heading", { name: "Global Memory Trade Intelligence" })).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBe(0);
  });

  test("MirrorPage input is labeled and scrollable table is keyboard focusable at 390px", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/mirror`, { waitUntil: "networkidle" });
    await expect(page.getByRole("textbox", { name: /Filter pairs or status/i })).toBeVisible();
    const region = page.getByRole("region", { name: "Mirror comparison table" });
    await expect(region).toHaveAttribute("tabindex", "0");
    const axe = await new AxeBuilder({ page })
      .withRules(["scrollable-region-focusable"])
      .analyze();
    expect(axe.violations).toEqual([]);
  });

  test("MethodologyPage shows Retry on 500 and passes axe rules when loaded", async ({ page }) => {
    let shouldFail = true;
    await page.route("**/api/methodology**", (route) => {
      if (shouldFail) {
        return route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"boom"}' });
      }
      return route.continue();
    });
    await page.goto(`/methodology`, { waitUntil: "networkidle" });
    await expect(page.getByRole("alert").getByRole("button", { name: "Retry" })).toBeVisible();
    shouldFail = false;
    await page.getByRole("alert").getByRole("button", { name: "Retry" }).click();
    await expect(page.getByRole("region", { name: "Validation rules table" })).toBeVisible();
    const axe = await new AxeBuilder({ page })
      .withRules(["color-contrast", "scrollable-region-focusable"])
      .analyze();
    expect(axe.violations).toEqual([]);
  });

  test("IndustryPage error state shows Retry and avoids misleading empty copy", async ({ page }) => {
    await page.route("**/api/industry/mix**", (route) =>
      route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"boom"}' })
    );
    await page.goto(`/industry`, { waitUntil: "networkidle" });
    await expect(page.getByRole("alert").getByRole("button", { name: "Retry" })).toBeVisible();
    await expect(page.getByText("No published observations in this dataset.")).toHaveCount(0);
    await expect(
      page.getByText("Memory IC mix data could not be loaded. Use Retry above.")
    ).toBeVisible();
  });

  test("CorridorPage invalid URL renders styled recovery card", async ({ page }) => {
    await page.goto(`/corridor/DE-HK?product=854232`, { waitUntil: "networkidle" });
    const alert = page.getByRole("alert");
    await expect(alert).toBeVisible();
    await expect(alert.getByRole("link", { name: "Back to Overview" })).toBeVisible();
    await expect(alert.getByRole("link", { name: "Open Trade Explorer" })).toBeVisible();
  });

  test("CountryPairExplorer labels summary pills as Latest month", async ({ page }) => {
    await page.goto(`/`, { waitUntil: "networkidle" });
    const heading = page.getByRole("heading", { name: "Country Pair Explorer" });
    await heading.scrollIntoViewIfNeeded();
    await expect(page.getByText(/Latest \(\d{4}-\d{2}\):/)).toBeVisible();
  });

  test("CoveragePanel download and route buttons meet 32px height", async ({ page }) => {
    await page.goto(`/evidence?tab=coverage`, { waitUntil: "networkidle" });
    const dlBtn = page.getByRole("button", { name: /Download this page/i });
    await expect(dlBtn).toBeVisible();
    const box = await dlBtn.boundingBox();
    expect(box?.height ?? 0).toBeGreaterThanOrEqual(32);
  });

  test("CoveragePanel sorts active pairs first with scope note, single-economy global sort, EN/ZH and mobile", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/evidence?tab=coverage&hs6=854232`, { waitUntil: "networkidle" });
    const sortSelect = page.getByLabel("Sort country-pair matrix");
    await expect(sortSelect).toHaveValue("observed");
    await expect(page.getByText(/All matching pairs ranked/)).toBeVisible();

    const matrixTable = page.locator("table").filter({ hasText: "Origin → Destination" });
    const firstObserved = matrixTable.locator("tbody tr").first().locator("td").nth(4);
    await expect(firstObserved).toBeVisible();
    const firstText = (await firstObserved.textContent()) ?? "";
    const match = firstText.match(/^(\d+)\s*\/\s*\d+/);
    expect(Number(match?.[1] ?? 0)).toBeGreaterThan(200);

    const activeToggle = page.getByLabel("Active pairs only");
    await activeToggle.click();
    await expect(activeToggle).toBeChecked();
    await expect(page.getByText(/Active pairs only. All matching pairs ranked/)).toBeVisible();

    // Switching back to alphabetical restores raw API order starting with 0-month pairs
    await activeToggle.click();
    await expect(activeToggle).not.toBeChecked();
    await sortSelect.selectOption("alpha");
    await expect(matrixTable.locator("tbody tr").first().locator("td").nth(4)).toContainText(/^0\s*\//);

    // Single-economy view loads all pairs for that reporter and sorts globally descending
    await page.goto(`/evidence?tab=coverage&hs6=854232&origin=JP`, { waitUntil: "networkidle" });
    await expect(page.getByText(/All matching pairs ranked/)).toBeVisible();
    const jpTop = (await matrixTable.locator("tbody tr").first().locator("td").nth(4).textContent()) ?? "";
    expect(Number(jpTop.match(/^(\d+)\s*\//)?.[1] ?? 0)).toBeGreaterThan(100);

    // ZH + 390px mobile parity and zero horizontal overflow
    await page.getByRole("button", { name: /中文/ }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByLabel("排序双边覆盖矩阵")).toBeVisible();
    await expect(page.getByText("仅显示有记录配对")).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBe(0);
  });

  test("MirrorPage clarifies KPI scope and deduplicates FOB/CIF boilerplate (EN/ZH + mobile)", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/mirror`, { waitUntil: "networkidle" });
    await expect(page.getByText(/Current page breakdown \(page 1 of/)).toBeVisible();
    await expect(page.getByText("This page", { exact: true })).toHaveCount(4);
    await expect(page.getByText(/All records \(dataset total\):/)).toBeVisible();
    await expect(page.getByText(/Valuation & reconciliation:/)).toBeVisible();

    // Flagged filter loads valid FOB/CIF rows that used to repeat boilerplate inside every row
    await page.getByLabel(/Flagged ≥10% only/).check();
    await page.waitForLoadState("networkidle");
    const bodyRows = page.locator("table tbody tr");
    await expect(bodyRows.first()).toBeVisible();
    const repeatedCount = await page
      .locator("table tbody")
      .getByText(/Informational only \(NOT applied\): exporter reports FOB/)
      .count();
    expect(repeatedCount).toBe(0);
    await expect(page.getByText(/Informational only \(NOT applied\): exporter reports FOB/)).toHaveCount(1);

    const axe = await new AxeBuilder({ page }).withRules(["color-contrast"]).analyze();
    expect(axe.violations).toEqual([]);

    // ZH + mobile 390px check
    await page.getByRole("button", { name: /中文/ }).click();
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByText(/当前页分布/)).toBeVisible();
    await expect(page.getByText("本页", { exact: true })).toHaveCount(4);
    await expect(page.getByText(/数据集全部记录：/)).toBeVisible();
    await expect(page.getByText(/估价口径与对账说明：/)).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBe(0);
  });

  test("Overview and Trade retain compatible HS6/date filters via header nav while preserving defaults and language", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(`/`, { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "854232 · Memory ICs", exact: true }).click();
    await page.getByRole("button", { name: "1Y", exact: true }).click();
    await expect(page).toHaveURL(/hs6=854232/);
    await expect(page).toHaveURL(/date_from=\d{4}-\d{2}/);
    await expect(page).toHaveURL(/date_to=\d{4}-\d{2}/);

    const overviewParams = new URL(page.url()).searchParams;
    const expectedFrom = overviewParams.get("date_from")!;
    const expectedTo = overviewParams.get("date_to")!;

    // Header navigation Overview -> Trade Explorer retains HS6 and dates
    await page.getByRole("navigation", { name: "Primary navigation" }).getByRole("link", { name: "Trade Explorer" }).click();
    await page.waitForLoadState("networkidle");
    const tradeUrl = new URL(page.url());
    expect(tradeUrl.pathname).toBe("/trade");
    expect(tradeUrl.searchParams.get("hs_code")).toBe("854232");
    expect(tradeUrl.searchParams.get("date_from")).toBe(expectedFrom);
    expect(tradeUrl.searchParams.get("date_to")).toBe(expectedTo);

    // Change HS code in Trade -> wait for Overview nav href to sync, then click back
    await page.getByLabel("HS Code").selectOption("852351");
    await expect(page).toHaveURL(/hs_code=852351/);
    const overviewNav = page.getByRole("navigation", { name: "Primary navigation" }).getByRole("link", { name: "Overview" });
    await expect(overviewNav).toHaveAttribute("href", /hs6=852351/);
    await overviewNav.click();
    await expect(page).toHaveURL(new RegExp(`^[^?]+/\\?.*hs6=852351`));
    await page.waitForLoadState("networkidle");
    const backUrl = new URL(page.url());
    expect(backUrl.pathname).toBe("/");
    expect(backUrl.searchParams.get("hs6")).toBe("852351");
    expect(backUrl.searchParams.get("date_from")).toBe(expectedFrom);
    expect(backUrl.searchParams.get("date_to")).toBe(expectedTo);
    await expect(page.getByRole("button", { name: "852351 · Solid-state storage", exact: true })).toHaveAttribute("aria-pressed", "true");

    // Unsupported Trade params (origin, product_group=dram) are stripped cleanly without breaking direct links
    await page.goto(`/trade?hs_code=854232&date_from=2025-01&date_to=2025-06&origin=JP`, { waitUntil: "networkidle" });
    await expect(overviewNav).toHaveAttribute("href", /hs6=854232/);
    await overviewNav.click();
    await expect(page).toHaveURL(/hs6=854232/);
    await page.waitForLoadState("networkidle");
    const strippedUrl = new URL(page.url());
    expect(strippedUrl.searchParams.get("hs6")).toBe("854232");
    expect(strippedUrl.searchParams.get("date_from")).toBe("2025-01");
    expect(strippedUrl.searchParams.get("date_to")).toBe("2025-06");
    expect(strippedUrl.searchParams.get("origin")).toBeNull();

    await page.goto(`/trade?product_group=dram`, { waitUntil: "networkidle" });
    await expect(overviewNav).toHaveAttribute("href", "/");
    await overviewNav.click();
    await expect(page).toHaveURL(/\/$/);
    await page.waitForLoadState("networkidle");
    expect(new URL(page.url()).search).toBe("");

    // Language preservation across header navigation Overview <-> Trade
    await page.getByRole("button", { name: /中文/ }).click();
    await page.getByRole("button", { name: "854232 · 存储芯片", exact: true }).click();
    const zhTradeNav = page.getByRole("navigation", { name: "主导航" }).getByRole("link", { name: "贸易" });
    await expect(zhTradeNav).toHaveAttribute("href", /hs_code=854232/);
    await zhTradeNav.click();
    await expect(page).toHaveURL(/\/trade\?.*hs_code=854232/);
    await page.waitForLoadState("networkidle");
    expect(new URL(page.url()).searchParams.get("hs_code")).toBe("854232");
    await expect(page.getByRole("heading", { name: "贸易明细" })).toBeVisible();
  });
});
