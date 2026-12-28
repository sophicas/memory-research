import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

for (const width of [1440, 1024, 768, 390]) {
  test('synthetic dashboard at ' + width, async ({ page, request }) => {
    test.setTimeout(120000);
    await page.setViewportSize({ width, height: 900 });
    const health = await (await request.get('/api/health')).json();
    expect(health).toMatchObject({
      is_synthetic: true, gate_1_approved: false, live_ingestion_enabled: false,
      frontend_built: true, validation_summary: expect.any(Object),
    });
    const errors: string[] = [];
    page.on('pageerror', err => errors.push(err.message));
    page.on('response', r => { if (r.status() >= 400) errors.push(r.url()); });
    for (const route of ['/', '/trade', '/mirror', '/evidence', '/methodology', '/briefing', '/operator']) {
      await page.goto(route, { waitUntil: 'networkidle' });
      await expect(page.locator('main h1').first()).toBeVisible();
      await expect(page.locator('body')).toContainText(/synthetic/i);
      if (route === '/') {
        await expect(page.locator('canvas').first()).toBeVisible();
        const partner = page.getByRole('button', { name: /^Partner \(/ });
        const reporter = page.getByRole('button', { name: /^Reporter \(/ });
        await partner.focus();
        await page.keyboard.press('Enter');
        await expect(partner).toHaveAttribute('aria-pressed', 'true');
        await page.keyboard.press('Shift+Tab');
        await expect(reporter).toBeFocused();
        await page.keyboard.press('Space');
        await expect(reporter).toHaveAttribute('aria-pressed', 'true');
        await page.evaluate(() => window.scrollTo(0, 0));
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
        await expect(page.getByText('China ← Republic of Korea')).toBeVisible();
        await expect(page.getByText('Republic of Korea → China')).toBeVisible();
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
  await page.route('**/api/overview*', route => route.fulfill({ status: 503, body: 'offline' }));
  await page.goto('/');
  await expect(page.getByText(/Failed to load Executive Overview/)).toBeVisible();
  await page.unroute('**/api/overview*');
  await page.reload();
  await expect(page.locator('canvas').first()).toBeVisible();
});
