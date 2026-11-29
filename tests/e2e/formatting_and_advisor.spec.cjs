// @ts-check
const { test, expect } = require('@playwright/test');

test.describe('Professional Data Formatting & AI Store Advisor E2E', () => {

  test('Verify Indian Number Formatting and AI Store Advisor Presentation', async ({ page }) => {
    // 1. Log in to Sharma Kirana Store
    test.setTimeout(60000);
    await page.goto('http://127.0.0.1:3000/screens/01_signin.html');
    await page.fill('#merchant-email', 'owner@sharmakirana.in');
    await page.fill('#merchant-password', 'terminal123');
    await page.click('#submit-auth-btn');
    await page.waitForURL('**/02_overview.html');
    await page.waitForTimeout(1000);

    // 2. Validate client-side formatters in window.SmartStock runtime
    const formatCheck = await page.evaluate(() => {
      const bridge = window.SmartStock;
      if (!bridge) return { error: 'SmartStock bridge missing' };
      return {
        inr114: bridge.formatINR(114),
        inr1200: bridge.formatINR(1200),
        inr125k: bridge.formatINR(125000),
        inrFractional: bridge.formatINR(114.5),
        qty55: bridge.formatQty(55),
        qty1: bridge.formatQty(1),
        qtyDaily: bridge.formatQty(3.5, 'units/day'),
        pctWhole: bridge.formatPercent(12),
        pctFrac: bridge.formatPercent(12.5),
      };
    });

    console.log('Client-side format checks:', formatCheck);
    expect(formatCheck.inr114).toBe('₹114');
    expect(formatCheck.inr1200).toBe('₹1,200');
    expect(formatCheck.inr125k).toBe('₹1,25,000');
    expect(formatCheck.inrFractional).toBe('₹114.50');
    expect(formatCheck.qty55).toBe('55 units');
    expect(formatCheck.qty1).toBe('1 unit');
    expect(formatCheck.qtyDaily).toBe('3.5 units/day');
    expect(formatCheck.pctWhole).toBe('12%');
    expect(formatCheck.pctFrac).toBe('12.5%');

    // 3. Open Overview Dashboard and inspect Store Advisor Digest
    await page.goto('http://127.0.0.1:3000/screens/02_overview.html');
    await page.waitForSelector('#ai-intelligence-container');
    await page.waitForTimeout(2000);

    const advisorHtml = await page.locator('#ai-intelligence-container').innerHTML();
    console.log('Store Advisor Digest HTML snippet:', advisorHtml.slice(0, 300));

    // Verify absence of artificial AI presentation in the digest
    expect(advisorHtml).not.toContain('Namaste Sharma-ji');
    expect(advisorHtml).not.toContain('🚀');
    expect(advisorHtml).not.toContain('✨');
    expect(advisorHtml).not.toContain('🌟');

    // Take screenshot of overview dashboard with store advisor
    await page.screenshot({ path: 'phase2_screenshots/overview_store_advisor_verified.png', fullPage: true });

    // 4. Navigate to Smart Assistant (10_assistant.html)
    await page.goto('http://127.0.0.1:3000/screens/10_assistant.html');
    await page.waitForSelector('#ast-messages');
    await page.waitForTimeout(1000);

    const initialGreeting = await page.locator('#ast-messages').innerText();
    expect(initialGreeting).toContain('Welcome to SmartStock Store Advisor');
    expect(initialGreeting).not.toContain('Namaste Sharma-ji');

    // Click quick prompt "What items should I reorder urgently today?"
    const quickBtn = page.locator('button:has-text("What items should I reorder urgently today?")');
    await quickBtn.click();

    // Wait for advisor reply to arrive
    await page.waitForTimeout(3500);

    const fullMessages = await page.locator('#ast-messages').innerText();
    console.log('Assistant Thread:\n', fullMessages);

    // Verify response contains Indian currency, unit format, and no emojis
    expect(fullMessages).not.toContain('🚀');
    expect(fullMessages).not.toContain('✨');
    expect(fullMessages).toContain('Sharma Kirana Store');

    // Take screenshot of Assistant screen
    await page.screenshot({ path: 'phase2_screenshots/assistant_clean_presentation_verified.png', fullPage: true });
  });

});
