/**
 * Real-Browser Headless Playwright E2E + Screenshot QA Suite for Toronto Civic Operations Dashboard.
 * Verifies default /world.html loads Civic Dashboard with zero page errors and zero 5xx responses,
 * validates all 6 official-data pillars, Ward cross-filter chip, Dark/Light toggle, Provenance modal,
 * and Unified App Shell switching (Civic Dashboard <-> 3D Twin).
 *
 * Run: npm run test:e2e:dashboard
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { chromium } from 'playwright-core';

const BASE_URL = process.env.WORLD_E2E_URL || 'http://127.0.0.1:5180/world.html';
const CHROME_PATH =
  process.env.CHROME_EXECUTABLE_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const SHOT_DIR = process.env.SHOT_DIR || '';

if (!fs.existsSync(CHROME_PATH)) {
  throw new Error(`Google Chrome binary not found at ${CHROME_PATH}`);
}

const browser = await chromium.launch({
  executablePath: CHROME_PATH,
  headless: true,
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--use-gl=angle', '--use-angle=swiftshader'],
});

const pageErrors = [];
const serverErrors = [];

async function saveShot(page, name) {
  if (!SHOT_DIR) return;
  fs.mkdirSync(SHOT_DIR, { recursive: true });
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(SHOT_DIR, name), fullPage: true });
}

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  page.on('pageerror', (err) => pageErrors.push(String(err)));
  page.on('response', (resp) => {
    if (resp.status() >= 500) {
      serverErrors.push(`${resp.status()} ${resp.url()}`);
    }
  });

  await page.goto(BASE_URL, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForSelector('h1:has-text("ASTER Civic")', { timeout: 20000 });
  await page.waitForSelector('.cd-kpi-card', { timeout: 15000 });
  await page.waitForSelector('svg.recharts-surface', { timeout: 15000 });
  await page.waitForTimeout(1000);
  const heroTitle = await page.locator('[data-testid="pillar-hero"]').innerText();
  assert.ok(heroTitle.includes('Toronto Civic Pulse'), `Expected PillarHero title, got: ${heroTitle}`);
  const twinBtnText = await page.locator('[data-testid="twin-switch-btn"]').innerText();
  assert.ok(twinBtnText.includes('ASTER Twin'), `Expected ASTER Twin button, got: ${twinBtnText}`);
  assert.ok(twinBtnText.toLowerCase().includes('coming soon'), `Expected Coming Soon pill on ASTER Twin button, got: ${twinBtnText}`);
  assert.ok(await page.locator('[data-testid="twin-coming-soon-banner"]').isVisible(), 'Expected Overview ASTER Twin Coming Soon banner');
  const reportBtn = page.locator('button[aria-label="Export ASTER Civic PDF report"]');
  assert.ok(await reportBtn.isVisible(), 'Expected Export Report button visible');
  assert.ok(await reportBtn.isEnabled(), 'Expected Export Report button enabled');

  // Verify OpenGraph social card metadata, Twitter Card & favicon
  const headMeta = await page.evaluate(() => ({
    ogImage: document.querySelector('meta[property="og:image"]')?.getAttribute('content') || '',
    twitterCard: document.querySelector('meta[name="twitter:card"]')?.getAttribute('content') || '',
    favicon: document.querySelector('link[rel="icon"]')?.getAttribute('href') || '',
  }));
  assert.ok(headMeta.ogImage.includes('/og-card.png'), `Expected og:image to include /og-card.png, got: ${headMeta.ogImage}`);
  assert.equal(headMeta.twitterCard, 'summary_large_image', `Expected summary_large_image twitter card`);
  assert.ok(headMeta.favicon.includes('favicon.svg'), `Expected favicon.svg link, got: ${headMeta.favicon}`);

  // Verify Share Link button feedback
  await page.click('[data-testid="share-link-btn"]');
  await page.waitForSelector('[data-testid="share-link-btn"]:has-text("Link Copied!")', { timeout: 5000 });

  // Verify Grounded Civic Q&A ("Ask ASTER Civic") + Jump to View navigation
  await page.waitForSelector('[data-testid="ask-civic-bar"]', { timeout: 10000 });
  await page.fill('input[aria-label="Ask ASTER Civic a question"]', 'Which hospital has the shortest ER wait time?');
  await page.click('[data-testid="ask-civic-submit"]');
  await page.waitForSelector('[data-testid="ask-civic-answer"]', { timeout: 15000 });
  const askAnswerText = await page.locator('[data-testid="ask-civic-answer"]').innerText();
  assert.ok(askAnswerText.toLowerCase().includes('verified from official postgres data'), `Expected verified badge in Ask answer, got: ${askAnswerText}`);
  assert.ok(askAnswerText.toLowerCase().includes('hrs'), `Expected grounded ER wait hours in answer, got: ${askAnswerText}`);
  await saveShot(page, 'dash_ask_civic_1440.png');
  await page.click('[data-testid="ask-civic-jump-btn"]');
  await page.waitForSelector('.cd-pillar-hero:has-text("Hospitals")', { timeout: 10000 });
  await page.click('.cd-pillar-tabs button:has-text("Overview")');
  await page.waitForSelector('.cd-pillar-hero:has-text("Toronto Civic Pulse")', { timeout: 10000 });

  const overflow1440 = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  assert.ok(overflow1440 <= 2, `Horizontal overflow at 1440x900: ${overflow1440}px`);

  // Verify 6 KPI cards on Overview & default Futuristic Dark theme
  const initialTheme = await page.getAttribute('.cd-root', 'data-theme');
  assert.equal(initialTheme, 'dark', `Expected dark theme by default, got ${initialTheme}`);
  const kpiCount = await page.locator('.cd-kpi-card').count();
  assert.equal(kpiCount, 6, `Expected 6 Overview KPI cards, got ${kpiCount}`);
  await page.waitForTimeout(800);
  await saveShot(page, 'dash_overview_dark_1440.png');

  // Verify vertical page scrolling over main content / map and sticky filter bar
  const scrollHeight = await page.evaluate(() => document.documentElement.scrollHeight);
  const innerHeight = await page.evaluate(() => window.innerHeight);
  assert.ok(
    scrollHeight > innerHeight + 200,
    `Expected scrollable Overview height (${scrollHeight}) > viewport (${innerHeight}) + 200`
  );
  await page.waitForTimeout(300);
  await page.mouse.move(250, 220);
  await page.mouse.wheel(0, 900);
  await page.waitForTimeout(400);
  const scrollAfterWheel = await page.evaluate(() => window.scrollY);
  assert.ok(scrollAfterWheel > 200, `Expected window.scrollY > 200 after wheel, got ${scrollAfterWheel}`);
  const filterBarTop = await page.evaluate(
    () => document.querySelector('.cd-filter-bar')?.getBoundingClientRect().top ?? 999
  );
  assert.ok(
    Math.abs(filterBarTop) <= 2,
    `Expected sticky .cd-filter-bar pinned near top (<= 2px), got ${filterBarTop}`
  );
  await page.click('.cd-pillar-tabs button:has-text("Roads")');
  await page.waitForSelector('svg.recharts-surface', { timeout: 15000 });
  const scrollAfterPillar = await page.evaluate(() => window.scrollY);
  assert.equal(scrollAfterPillar, 0, `Expected pillar click to scroll back to top, got ${scrollAfterPillar}`);
  await page.click('.cd-pillar-tabs button:has-text("Overview")');
  await page.waitForSelector('.cd-kpi-card', { timeout: 15000 });

  // Toggle Light theme and back to Dark default
  await page.click('button[aria-label="Toggle dark or light theme"]');
  const themeAfter = await page.getAttribute('.cd-root', 'data-theme');
  assert.equal(themeAfter, 'light', 'Expected light theme after toggle');
  await page.waitForTimeout(900);
  await saveShot(page, 'dash_overview_light_1440.png');
  await page.click('button[aria-label="Toggle dark or light theme"]');
  assert.equal(await page.getAttribute('.cd-root', 'data-theme'), 'dark');
  await page.waitForTimeout(700);

  // Verify Ward filter dropdown cross-filters & displays active chip
  await page.selectOption('select[aria-label="Filter by Toronto Ward"]', '10');
  await page.waitForSelector('[data-testid="active-ward-chip"]', { timeout: 10000 });
  await page.click('button[aria-label="Clear ward filter"]');
  await page.waitForFunction(() => !document.querySelector('[data-testid="active-ward-chip"]'));

  // Verify individual year selector (no preset ranges) & Year Comparison mode
  const yearOptions = await page.locator('select[aria-label="Select year"] option').allTextContents();
  assert.ok(yearOptions.includes('2025'), `Expected individual year 2025 option, got ${yearOptions}`);
  assert.ok(yearOptions.includes('2024'), `Expected individual year 2024 option, got ${yearOptions}`);
  assert.ok(
    !yearOptions.some((o) => o.includes('–') || o.includes('Only')),
    `Unexpected year range option found: ${yearOptions}`
  );
  await page.selectOption('select[aria-label="Select year"]', '2025');
  await page.waitForSelector('.cd-kpi-card', { timeout: 10000 });
  await page.click('button[aria-label="Compare two years"]');
  await page.waitForSelector('[data-testid="year-compare-panel"]', { timeout: 10000 });
  await page.waitForSelector('h2:has-text("Year Comparison: 2025 vs 2024")', { timeout: 10000 });
  await page.waitForSelector('[data-testid="year-compare-panel"] svg.recharts-surface', { timeout: 10000 });
  await saveShot(page, 'dash_compare_years_1440.png');
  await page.selectOption('select[aria-label="Select second comparison year"]', '2023');
  await page.waitForSelector('h2:has-text("Year Comparison: 2025 vs 2023")', { timeout: 10000 });
  await page.waitForSelector('[data-testid="year-compare-continuity"]', { timeout: 10000 });
  const ycContText = await page.locator('[data-testid="year-compare-continuity"]').innerText();
  assert.ok(ycContText.includes('2023'), `Expected 2023 continuity notice in Year Compare, got: ${ycContText}`);
  // Switch to Roads tab and verify Year Comparison panel scopes strictly to Roads
  await page.click('.cd-pillar-tabs button:has-text("Roads")');
  await page.waitForSelector('h2:has-text("Roads Year Comparison: 2025 vs 2023")', { timeout: 10000 });
  await page.waitForSelector('[data-testid="year-compare-panel"] button:has-text("Pedestrians")', { timeout: 10000 });
  const roadsCmpText = await page.locator('[data-testid="year-compare-panel"]').innerText();
  assert.ok(!roadsCmpText.includes('TTC Delay Minutes'), 'Roads comparison should not list Transit rows');
  assert.ok(!roadsCmpText.includes('Waste 311'), 'Roads comparison should not show Waste 311 option');
  await saveShot(page, 'dash_roads_compare_1440.png');
  await page.click('.cd-pillar-tabs button:has-text("Overview")');
  await page.waitForSelector('h2:has-text("Year Comparison: 2025 vs 2023")', { timeout: 10000 });
  await page.click('button[aria-label="Close year comparison"]');
  await page.waitForFunction(() => !document.querySelector('[data-testid="year-compare-panel"]'));
  await page.selectOption('select[aria-label="Select year"]', '');
  await page.waitForSelector('.cd-kpi-card', { timeout: 10000 });

  // Verify 158-Neighbourhood drill-down selector + map toggle + honest scope banner
  await page.selectOption('select[aria-label="Filter by Toronto Neighbourhood"]', 'Yonge-Eglinton');
  await page.waitForSelector('[data-testid="active-nbhd-chip"]', { timeout: 10000 });
  await page.waitForSelector('[data-testid="scope-note-banner"]', { timeout: 10000 });
  await page.waitForSelector('h3:has-text("Neighbourhood Comparison Map")', { timeout: 10000 });
  await saveShot(page, 'dash_neighbourhood_1440.png');
  await page.click('button[aria-label="Clear neighbourhood filter"]');
  await page.waitForFunction(() => !document.querySelector('[data-testid="active-nbhd-chip"]'));
  await page.click('.cd-seg-toggle button:has-text("25 Wards")');

  // Verify Phase 2 Find My Area lookup ("Yonge-Eglinton") -> active-nbhd-chip
  await page.fill('[data-testid="find-my-area-input"]', 'Yonge-Eglinton');
  await page.click('[data-testid="find-my-area-btn"]');
  await page.waitForSelector('[data-testid="active-nbhd-chip"]', { timeout: 10000 });
  await page.click('button[aria-label="Clear neighbourhood filter"]');
  await page.waitForFunction(() => !document.querySelector('[data-testid="active-nbhd-chip"]'));

  // Verify Phase 2 8-Domain Report Card Modal + RadarChart SVG
  await page.click('[data-testid="report-card-btn"]');
  await page.waitForSelector('[data-testid="report-card-modal"]', { timeout: 10000 });
  await page.waitForSelector('[data-testid="report-card-modal"] svg.recharts-surface', { timeout: 10000 });
  await page.click('[data-testid="report-card-modal"] button:has-text("Close")');
  await page.waitForFunction(() => !document.querySelector('[data-testid="report-card-modal"]'));

  // Verify Phase 2 Side-by-Side Area Comparison panel
  await page.click('[data-testid="compare-areas-btn"]');
  await page.waitForSelector('[data-testid="area-compare-panel"]', { timeout: 10000 });
  await page.waitForSelector('[data-testid="area-compare-panel"] svg.recharts-surface', { timeout: 10000 });
  await page.click('button[aria-label="Close area comparison"]');
  await page.waitForFunction(() => !document.querySelector('[data-testid="area-compare-panel"]'));
  await page.click('button[aria-label="Clear ward filter"]');
  await page.waitForFunction(() => !document.querySelector('[data-testid="active-ward-chip"]'));

  const FORBIDDEN_JARGON = ['EPSG:2952', 'MOHSERLO', 'GBFS', 'XML v3', 'RESCU', 'Pareto', 'DBH', 'Speed Cameras'];
  const checkNoJargon = async (contextName) => {
    const bodyText = await page.evaluate(() => document.body.innerText || '');
    for (const term of FORBIDDEN_JARGON) {
      assert.ok(!bodyText.includes(term), `Found jargon "${term}" on ${contextName}`);
    }
  };
  await checkNoJargon('Overview');

  // Visit every single one of the 8 pillar tabs
  const pillars = [
    { label: 'Roads', shot: 'dash_roads_1440.png' },
    { label: 'Transit', shot: 'dash_transit_1440.png' },
    { label: 'Waste', shot: 'dash_waste_1440.png' },
    { label: 'Infrastructure', shot: 'dash_infra_1440.png' },
    { label: 'Hospitals', shot: 'dash_hospitals_1440.png' },
    { label: 'Parks', shot: 'dash_parks_1440.png' },
    { label: 'Safety', shot: 'dash_safety_1440.png' },
    { label: 'Housing', shot: 'dash_housing_1440.png' },
  ];
  for (const p of pillars) {
    await page.click(`.cd-pillar-tabs button:has-text("${p.label}")`);
    await page.waitForSelector('svg.recharts-surface', { timeout: 15000 });
    await page.waitForTimeout(600);
    const ov = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    assert.ok(ov <= 2, `Horizontal overflow on ${p.label} tab: ${ov}px`);
    const chartCount = await page.locator('svg.recharts-surface').count();
    assert.ok(chartCount >= 2, `Expected >=2 Recharts graphs on ${p.label}, got ${chartCount}`);
    await checkNoJargon(p.label);
    if (['Roads', 'Transit', 'Waste', 'Infrastructure', 'Safety', 'Housing'].includes(p.label)) {
      await page.waitForSelector('[data-testid="continuity-notes-strip"]', { timeout: 10000 });
    }
    if (p.label === 'Infrastructure') {
      const infraYearOpts = await page.locator('select[aria-label="Select year"] option').allTextContents();
      assert.ok(infraYearOpts.includes('2016'), `Expected 2016 in Infrastructure years: ${infraYearOpts}`);
      assert.ok(
        !infraYearOpts.includes('1990') && !infraYearOpts.includes('2015'),
        `Infrastructure dropdown must not list pre-2016 years: ${infraYearOpts}`
      );
      await page.selectOption('select[aria-label="Select year"]', '2016');
      await page.waitForTimeout(700);
      const srKpi2016 = await page.locator('.cd-kpi-card .cd-kpi-value').first().innerText();
      assert.notEqual(srKpi2016.trim(), '0', 'Expected non-zero 311 requests for Infrastructure 2016');
      await saveShot(page, 'dash_infra_2016_1440.png');
      await page.selectOption('select[aria-label="Select year"]', '');
      await page.waitForTimeout(500);
    }
    if (p.label === 'Roads') {
      await page.waitForSelector('[data-testid="traffic-cameras-viewer"]', { timeout: 10000 });
      const camOptionCount = await page.locator('[data-testid="traffic-cameras-viewer"] select option').count();
      assert.ok(camOptionCount >= 10, `Expected >=10 live traffic cameras listed, got ${camOptionCount}`);
      await page.selectOption('select[aria-label="Select year"]', '2024');
      await page.waitForSelector('h3:has-text("Serious & Fatal Collisions in 2024 (Monthly)")', { timeout: 10000 });
      await saveShot(page, 'dash_roads_2024_1440.png');
      await page.selectOption('select[aria-label="Select year"]', '');
      await page.waitForSelector('h3:has-text("Serious & Fatal Collisions by Year")', { timeout: 10000 });
    }
    if (p.label === 'Transit') {
      await page.selectOption('select[aria-label="Select year"]', '2024');
      await page.waitForTimeout(700);
      await page.selectOption('select[aria-label="Select year"]', '');
      await page.waitForTimeout(500);
    }
    if (p.label === 'Waste') {
      await page.waitForSelector('[data-testid="waste-operations-panel"]', { timeout: 10000 });
      await page.waitForSelector('[data-testid="waste-operations-panel"] svg.recharts-surface', { timeout: 10000 });
      await page.selectOption('select[aria-label="Select year"]', '2024');
      await page.waitForTimeout(700);
      await page.selectOption('select[aria-label="Select year"]', '');
      await page.waitForTimeout(500);
    }
    if (p.label === 'Hospitals') {
      await page.selectOption('select[aria-label="Select year"]', '2024');
      await page.waitForTimeout(700);
      await saveShot(page, 'dash_hospitals_2024_1440.png');
      await page.selectOption('select[aria-label="Select year"]', '');
      await page.waitForTimeout(500);
      await page.waitForSelector('h3:has-text("Toronto Hospital ER Wait Times")', { timeout: 10000 });
      await page.selectOption('select[aria-label="Select ER wait time indicator"]', 'admit_mean_hrs');
      await page.waitForTimeout(300);
      await saveShot(page, 'dash_hospitals_er_1440.png');
    }
    await saveShot(page, p.shot);
  }

  // Provenance & Scheduled Sync History modal
  await page.click('button:has-text("Data Sources (")');
  await page.waitForSelector('[role="dialog"]', { timeout: 5000 });
  const srcRows = await page.locator('[role="dialog"] tbody tr').count();
  assert.ok(srcRows >= 20, `Expected >=20 dataset rows in Data Sources modal, got ${srcRows}`);
  await page.click('[role="dialog"] button:has-text("Scheduled Sync History")');
  await page.waitForSelector('[role="dialog"] td:has-text("scheduled_fast")', { timeout: 8000 });
  await saveShot(page, 'dash_sync_modal_1440.png');
  await page.click('[role="dialog"] button:has-text("Close")');

  // Verify ASTER Twin Coming Soon modal from header switcher & Overview banner
  await page.click('.cd-pillar-tabs button:has-text("Overview")');
  await page.waitForSelector('.cd-pillar-hero:has-text("Toronto Civic Pulse")', { timeout: 10000 });
  await page.waitForSelector('.cd-kpi-card', { timeout: 10000 });
  await page.click('[data-testid="twin-switch-btn"]');
  await page.waitForSelector('[data-testid="twin-coming-soon-modal"]', { timeout: 10000 });
  const modalText = await page.locator('[data-testid="twin-coming-soon-modal"]').innerText();
  assert.ok(modalText.includes('ASTER Twin · 3D Urban Explorer'), `Expected modal heading, got: ${modalText}`);
  assert.ok(modalText.toLowerCase().includes('coming soon'), `Expected Coming Soon badge in modal, got: ${modalText}`);
  assert.ok(!modalText.toLowerCase().includes('public release'), `Must not promise public release in modal, got: ${modalText}`);
  await saveShot(page, 'dash_twin_soon_1440.png');
  await page.click('button:has-text("Continue Exploring ASTER Civic")');
  await page.waitForFunction(() => !document.querySelector('[data-testid="twin-coming-soon-modal"]'));
  await page.waitForTimeout(300);
  const dashMode = await page.evaluate(() => document.documentElement.dataset.appMode);
  assert.equal(dashMode, 'dashboard', `Expected data-app-mode='dashboard', got ${dashMode}`);
  await page.click('.cd-pillar-hero-title');
  await page.mouse.wheel(0, 700);
  await page.waitForTimeout(400);
  const scrollAfterReturn = await page.evaluate(() => window.scrollY);
  if (scrollAfterReturn <= 150) {
    const dbg = await page.evaluate(() => ({
      scrollY: window.scrollY,
      scrollHeight: document.documentElement.scrollHeight,
      innerHeight: window.innerHeight,
      bodyScrollY: document.body.scrollTop,
      htmlScrollTop: document.documentElement.scrollTop,
      activeEl: document.activeElement?.tagName + '.' + document.activeElement?.className,
    }));
    console.error('SCROLL DEBUG:', JSON.stringify(dbg));
  }
  assert.ok(
    scrollAfterReturn > 150,
    `Expected dashboard scrollable after closing ASTER Twin modal, got scrollY=${scrollAfterReturn}`
  );
  await page.evaluate(() => window.scrollTo(0, 0));

  // Laptop 1280x800 quick check
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.click('.cd-pillar-tabs button:has-text("Overview")');
  await page.waitForSelector('.cd-kpi-card', { timeout: 10000 });
  const ov1280 = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  assert.ok(ov1280 <= 2, `Horizontal overflow at 1280x800: ${ov1280}px`);

  // Mobile 390x844 responsive HUD QA check (Overview, Roads, Hospitals, collapsible Filters & Ask HUD)
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(500);
  const mobileOverviewOverflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  assert.ok(mobileOverviewOverflow <= 2, `Horizontal overflow on mobile Overview (390px): ${mobileOverviewOverflow}px`);
  await page.waitForSelector('[data-testid="mobile-filters-toggle"]', { timeout: 5000 });
  await page.click('[data-testid="mobile-filters-toggle"]');
  await page.selectOption('select[aria-label="Filter by Toronto Ward"]', '10');
  await page.waitForSelector('[data-testid="active-ward-chip"]', { timeout: 10000 });
  await saveShot(page, 'dash_mobile_overview_390.png');
  await page.click('button[aria-label="Clear ward filter"]');
  await page.waitForFunction(() => !document.querySelector('[data-testid="active-ward-chip"]'));
  for (const mobPillar of ['Roads', 'Hospitals', 'Safety', 'Housing']) {
    await page.click(`.cd-pillar-tabs button:has-text("${mobPillar}")`);
    await page.waitForSelector('svg.recharts-surface', { timeout: 15000 });
    await page.waitForTimeout(400);
    const mobOv = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    assert.ok(mobOv <= 2, `Horizontal overflow on mobile ${mobPillar} (390px): ${mobOv}px`);
  }

  assert.equal(pageErrors.length, 0, `Page errors: ${pageErrors.join(' | ')}`);
  assert.equal(serverErrors.length, 0, `5xx responses: ${serverErrors.join(' | ')}`);

  console.log('✓ Playwright E2E Dashboard QA passed across 1440x900, 1280x800 & 390x844 mobile (all 8 pillars, Find My Area, Report Card, Area Compare, Traffic Cameras, Ask ASTER Civic, Share Link, OG tags, Filters, ASTER Twin modal)');
} finally {
  await browser.close();
}
