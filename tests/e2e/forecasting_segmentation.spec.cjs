const { test, expect } = require('@playwright/test');

test.describe('Demand Forecasting Net Replenishment and Live Store SKU Segmentation E2E', () => {

  test('Verify Net Replenishment Calculator and Live Store SKU Segmentation', async ({ page }) => {
    test.setTimeout(90000);

    // =========================================================================
    // 1. LOGIN AS STORE OWNER (owner@sharmakirana.in)
    // =========================================================================
    console.log('[E2E TEST] Logging in as store owner...');
    await page.goto('http://localhost:3000/screens/01_signin.html');
    await page.fill('#merchant-email', 'owner@sharmakirana.in');
    await page.fill('#merchant-password', 'terminal123');
    await page.click('#submit-auth-btn');

    await page.waitForURL('**/02_overview.html');
    const token = await page.evaluate(() => localStorage.getItem('smartstock_token'));
    expect(token).toBeTruthy();

    // =========================================================================
    // 2. DEMAND FORECASTING ORDER CALCULATOR VERIFICATION
    // =========================================================================
    console.log('[E2E TEST] Navigating to 04_forecasts.html...');
    await page.goto('http://localhost:3000/screens/04_forecasts.html');
    await page.waitForSelector('#fc-item-heading');
    await page.waitForTimeout(1000);

    // Verify all 7 Order Calculator metrics are rendered
    await page.waitForSelector('#fc-on-hand');
    await page.waitForSelector('#fc-horizon-need');
    await page.waitForSelector('#fc-incoming-pos');
    await page.waitForSelector('#fc-safety-target');
    await page.waitForSelector('#fc-available-supply');
    await page.waitForSelector('#fc-projected-ending');
    await page.waitForSelector('#order-qty-input');
    await page.waitForSelector('#fc-replenish-banner');

    const onHandText = await page.textContent('#fc-on-hand');
    const demandText = await page.textContent('#fc-horizon-need');
    const recQtyText = await page.inputValue('#order-qty-input');
    const bannerText = await page.textContent('#fc-replenish-banner');

    console.log(`[E2E TEST] Forecasts: On-Hand=${onHandText}, Demand=${demandText}, RecOrder=${recQtyText}`);
    console.log(`[E2E TEST] Replenishment Banner: ${bannerText.replace(/\s+/g, ' ').slice(0, 100)}...`);

    // Verify that calculation does not blindly order the horizon demand
    const onHandNum = parseInt(onHandText, 10) || 0;
    const demandNum = parseInt(demandText, 10) || 0;
    const recQtyNum = parseInt(recQtyText, 10) || 0;

    if (onHandNum >= demandNum) {
      expect(recQtyNum).toBe(0);
      expect(bannerText).toContain('Stock Sufficient — No Order Recommended');
      const poBtn = await page.$('#po-action-btn');
      expect(poBtn).toBeTruthy();
    }

    // Test Stepper Manual Adjustment
    const plusBtn = await page.$('#btn-increase');
    if (plusBtn) {
      console.log('[E2E TEST] Testing manual stepper override (+6)...');
      await plusBtn.click();
      await page.waitForTimeout(300);
      const updatedQty = await page.evaluate(() => {
        const inp = document.getElementById('order-qty-input');
        return inp ? parseInt(inp.value, 10) : 0;
      });
      expect(updatedQty).toBeGreaterThan(0);
      const poBtnText = await page.textContent('#po-btn-label');
      expect(poBtnText).toContain('Purchase Order');
    }

    // =========================================================================
    // 3. LIVE STORE SKU SEGMENTATION VERIFICATION
    // =========================================================================
    console.log('[E2E TEST] Navigating to 09_segmentation.html...');
    await page.goto('http://localhost:3000/screens/09_segmentation.html');
    await page.waitForSelector('#seg-source-select');
    await page.waitForTimeout(1500);

    // Verify Data Source selector is present and defaults to catalog
    const selectedSource = await page.$eval('#seg-source-select', el => el.value);
    console.log(`[E2E TEST] Initial Data Source: ${selectedSource}`);
    expect(['catalog', 'benchmark']).toContain(selectedSource);

    // If not catalog, select it
    if (selectedSource !== 'catalog') {
      await page.selectOption('#seg-source-select', 'catalog');
      await page.waitForTimeout(1000);
    }

    // Verify that real store product names appear in the table
    await page.waitForSelector('#seg-tbody tr');
    const firstRowText = await page.textContent('#seg-tbody tr:first-child');
    console.log(`[E2E TEST] First SKU Table Row: ${firstRowText.replace(/\s+/g, ' ').slice(0, 120)}`);
    expect(firstRowText).not.toContain('Store #5 · Item #9');

    // Direct client-side JavaScript engine validation
    const jsCalc = await page.evaluate(() => {
      return window.SmartStock.calculateNetReplenishment(
        { id: 'fc-test-1', stock_on_hand: 55, safety_stock: 5 },
        50,
        14
      );
    });
    expect(jsCalc.available_supply).toBe(55);
    expect(jsCalc.forecast_horizon_demand).toBe(50);
    expect(jsCalc.projected_ending_stock).toBe(5);
    expect(jsCalc.net_recommended_order_qty).toBe(0);
    expect(jsCalc.coversDemand).toBe(true);

    const jsZeroSS = await page.evaluate(() => {
      return window.SmartStock.calculateNetReplenishment(
        { id: 'fc-test-2', stock_on_hand: 50, safety_stock: 0 },
        50,
        14
      );
    });
    expect(jsZeroSS.safety_stock_target).toBe(0);
    expect(jsZeroSS.net_recommended_order_qty).toBe(0);

    // Verify matrix cell click filters table
    console.log('[E2E TEST] Clicking matrix cell AX to test table filter...');
    const matrixCell = await page.waitForSelector('[data-matrix-cell="AX"]');
    await matrixCell.click();
    await page.waitForTimeout(400);

    const filterBadgeWrap = await page.waitForSelector('#seg-filter-badge-wrap:not(.hidden)');
    expect(filterBadgeWrap).toBeTruthy();
    const badgeText = await page.textContent('#seg-matrix-filter-badge');
    expect(badgeText).toContain('AX');

    // Click clear filter button
    const clearBtn = await page.waitForSelector('#seg-clear-filter-btn');
    await clearBtn.click();
    await page.waitForTimeout(300);
    const filterBadgeHidden = await page.$eval('#seg-filter-badge-wrap', el => el.classList.contains('hidden'));
    expect(filterBadgeHidden).toBe(true);

    // Switch Data Source to benchmark and verify benchmark mode
    console.log('[E2E TEST] Switching to Benchmark Dataset...');
    await page.selectOption('#seg-source-select', 'benchmark');
    await page.waitForTimeout(1000);
    await page.waitForSelector('#seg-tbody tr');

    const benchmarkRowText = await page.textContent('#seg-tbody tr:first-child');
    console.log(`[E2E TEST] Benchmark SKU Row: ${benchmarkRowText.replace(/\s+/g, ' ').slice(0, 120)}`);
    expect(benchmarkRowText).toContain('Store #');

    const totalSkusBadge = await page.textContent('#seg-total-skus');
    expect(totalSkusBadge).toContain('500');

    // Switch back to catalog
    console.log('[E2E TEST] Switching back to My Store Catalog...');
    await page.selectOption('#seg-source-select', 'catalog');
    await page.waitForTimeout(1000);
    await page.waitForSelector('#seg-tbody tr');

    const restoredRowText = await page.textContent('#seg-tbody tr:first-child');
    expect(restoredRowText).not.toContain('Store #5 · Item #9');

    console.log('[E2E TEST] All Playwright browser assertions PASSED successfully!');
  });
});
