const { test } = require('@playwright/test');
const path = require('path');

test('Capture Screenshots for Forecasting and Segmentation Audit', async ({ page }) => {
  const artifactDir = '/Users/snnaniswarnababu/.gemini/antigravity/brain/bb8639e7-c0b2-4c49-b156-0cc805557c57/phase2_screenshots';
  await page.setViewportSize({ width: 1440, height: 900 });

  // Login
  await page.goto('http://localhost:3000/screens/01_signin.html');
  await page.fill('#merchant-email', 'owner@sharmakirana.in');
  await page.fill('#merchant-password', 'terminal123');
  await page.click('#submit-auth-btn');
  await page.waitForURL('**/02_overview.html');

  // 1. Forecasts Screen
  await page.goto('http://localhost:3000/screens/04_forecasts.html');
  await page.waitForSelector('#fc-item-heading');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(artifactDir, 'forecasts_net_replenishment_verified.png'), fullPage: true });

  // 2. Segmentation - Store Catalog Mode
  await page.goto('http://localhost:3000/screens/09_segmentation.html');
  await page.waitForSelector('#seg-source-select');
  await page.selectOption('#seg-source-select', 'catalog');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(artifactDir, 'segmentation_store_catalog_verified.png'), fullPage: true });

  // 3. Segmentation - Benchmark Mode
  await page.selectOption('#seg-source-select', 'benchmark');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(artifactDir, 'segmentation_benchmark_verified.png'), fullPage: true });

  // 4. Replenishment Screen
  await page.goto('http://localhost:3000/screens/05_replenishment.html');
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(artifactDir, 'replenishment_queue_verified.png'), fullPage: true });

  console.log('[E2E TEST] Screenshots captured cleanly.');
});
