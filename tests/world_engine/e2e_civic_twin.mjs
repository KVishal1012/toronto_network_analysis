/**
 * Real-Browser Headless Playwright E2E QA Suite for Toronto Civic Twin
 * Tests http://127.0.0.1:5180/world.html across 1280x800 (laptop), 1024x768 (tablet),
 * and 1920x1080 (ultrawide): zero uncaught errors, single-drawer map-first layout,
 * live Data Freshness Modal, Roads / Traffic Cams / Live TTC tabs, By-law Feasibility,
 * and full Create Project -> Pin Site -> Delete Project roundtrip.
 *
 * Run: npm run test:e2e:world
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { chromium } from 'playwright-core';

const BASE_URL = process.env.WORLD_E2E_URL || 'http://127.0.0.1:5180/world.html?app=twin';
const CHROME_PATH =
  process.env.CHROME_EXECUTABLE_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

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

try {
  // 1. Laptop 1280x800 — Map-First Layout & Interactive Flows
  const context = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const page = await context.newPage();

  page.on('pageerror', (err) => pageErrors.push(String(err)));
  page.on('response', (resp) => {
    if (resp.status() >= 500) {
      serverErrors.push(`${resp.status()} ${resp.url()}`);
    }
  });

  await page.goto(BASE_URL, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForSelector('h1:has-text("ASTER")', { timeout: 20000 });
  await page.waitForSelector('h1:has-text("Twin")', { timeout: 20000 });

  // Wait for /v1/civic/summary and Yonge & Eglinton preload
  await page.waitForSelector('.freshness-pill', { timeout: 15000 });
  await page.waitForSelector('button:has-text("Inspect")', { timeout: 15000 });

  // Assert zero horizontal overflow & full-bleed floating HUD geometry at 1280x800
  const overflow1280 = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(overflow1280 <= 2, `Expected no horizontal overflow at 1280x800, got ${overflow1280}px`);

  const hudLayout1280 = await page.evaluate(() => {
    const stage = document.querySelector('.center-stage-column')?.getBoundingClientRect();
    const left = document.querySelector('.hud-top-left')?.getBoundingClientRect();
    const right = document.querySelector('.hud-top-right')?.getBoundingClientRect();
    return { stage, left, right };
  });
  assert.ok(
    hudLayout1280.stage && hudLayout1280.stage.width >= 1270 && hudLayout1280.stage.height >= 790,
    `Expected full-bleed map stage, got ${JSON.stringify(hudLayout1280.stage)}`
  );
  assert.ok(
    hudLayout1280.left && hudLayout1280.right && hudLayout1280.right.left >= hudLayout1280.left.right - 1,
    `Expected top-left and top-right HUD clusters not to overlap at 1280x800: ${JSON.stringify(hudLayout1280)}`
  );

  // Test City activity collapsible drawer + H keyboard shortcut
  await page.click('button:has-text("City activity")');
  await page.waitForSelector('[data-testid="city-activity-feed"]', { timeout: 5000 });
  await page.keyboard.press('h');
  await page.waitForFunction(() => !document.querySelector('.hud-top-left'), { timeout: 5000 });
  await page.keyboard.press('h');
  await page.waitForSelector('.hud-top-left', { timeout: 5000 });

  async function assertNoSegmentedOverlap(tabLabel) {
    const issue = await page.evaluate(() => {
      const groups = Array.from(document.querySelectorAll('.left-workbench-rail .segmented-group'));
      for (const grp of groups) {
        const grpRect = grp.getBoundingClientRect();
        if (grpRect.width === 0 || grpRect.height === 0) continue;
        const btns = Array.from(grp.querySelectorAll('.seg-btn'));
        const rects = btns.map((b) => ({
          text: (b.textContent || '').trim(),
          rect: b.getBoundingClientRect(),
          scrollW: b.scrollWidth,
          clientW: b.clientWidth,
        }));
        for (const r of rects) {
          if (r.scrollW > r.clientW + 1) {
            return `Text clipped inside '${r.text}': scrollWidth=${r.scrollW} > clientWidth=${r.clientW}`;
          }
          if (r.rect.right > grpRect.right + 1 || r.rect.left < grpRect.left - 1) {
            return `Button '${r.text}' overflows parent bounds`;
          }
        }
        for (let i = 1; i < rects.length; i += 1) {
          if (rects[i].rect.left < rects[i - 1].rect.right - 1) {
            return `Overlap between '${rects[i - 1].text}' and '${rects[i].text}'`;
          }
        }
      }
      return null;
    });
    assert.equal(issue, null, `Segmented control issue on ${tabLabel}: ${issue}`);
  }

  // Open Explore workbench if collapsed (compact viewport defaults to closed) before checking tabs
  if ((await page.locator('.left-workbench-rail').count()) === 0) {
    await page.click('button.rail-collapse-btn');
    await page.waitForSelector('.left-workbench-rail', { timeout: 5000 });
  }

  // Basemap switcher check (OpenFreeMap Light -> Toronto Map -> 2025 Aerial -> Light)
  await page.waitForSelector('[data-testid="basemap-switcher"]', { timeout: 8000 });
  await page.click('[data-testid="basemap-switcher"] button:has-text("Toronto Map")');
  await page.click('[data-testid="basemap-switcher"] button:has-text("2025 Aerial")');
  await page.click('[data-testid="basemap-switcher"] button:has-text("Light")');

  await assertNoSegmentedOverlap('Planning');

  await page.click('[role="tab"]:has-text("Energy")');
  await page.waitForSelector('span:has-text("EWRB")', { timeout: 5000 });
  await assertNoSegmentedOverlap('Energy');

  await page.click('[role="tab"]:has-text("Roads")');
  await page.waitForSelector('button:has-text("Traffic Cams")', { timeout: 5000 });
  await assertNoSegmentedOverlap('Roads');

  // Open Tools tab -> verify Shadow & Housing Study and 15-Min Access accordions & segmented controls never clip/overlap
  await page.click('[role="tab"]:has-text("Tools")');
  await page.waitForSelector('summary:has-text("Shadow, Sun-Access")', { timeout: 5000 });
  await page.click('summary:has-text("Shadow, Sun-Access")');
  await page.click('summary:has-text("15-Min Walk")');
  const toolsOverlap = await page.evaluate(() => {
    const accordions = Array.from(document.querySelectorAll('.left-workbench-rail .tool-accordion')).map((el) =>
      el.getBoundingClientRect()
    );
    for (let i = 1; i < accordions.length; i += 1) {
      if (accordions[i].top < accordions[i - 1].bottom - 1) return true;
    }
    return false;
  });
  assert.equal(toolsOverlap, false, 'Expected Tools accordions not to overlap vertically');

  await assertNoSegmentedOverlap('Tools');

  // Open Site Dossier via floating bottom-left Inspect pill -> verify single-drawer rule, Cadastral Parcel, Overlays & CoA Precedents
  await page.click('[data-testid="inspect-active-site-btn"]');
  await page.waitForSelector('[data-testid="feasibility-verdict"]', { timeout: 10000 });
  await page.waitForSelector('[data-testid="site-parcel-card"]', { timeout: 10000 });
  await page.waitForSelector('[data-testid="regulatory-overlays-section"]', { timeout: 10000 });
  await page.waitForSelector('[data-testid="coa-precedents-card"]', { timeout: 10000 });
  await page.waitForSelector('[data-testid="site-civic-life-section"]', { timeout: 10000 });
  const civicLifeTxt = (await page.locator('[data-testid="site-civic-life-section"]').innerText()).toLowerCase();
  assert.ok(civicLifeTxt.includes('nearest hospital er'), `Expected Nearest Hospital ER in Site Dossier, got: ${civicLifeTxt}`);
  assert.ok(civicLifeTxt.includes('nearest library'), `Expected Nearest Library in Site Dossier, got: ${civicLifeTxt}`);
  assert.ok(civicLifeTxt.includes('childcare (1.5 km)'), `Expected Childcare card in Site Dossier, got: ${civicLifeTxt}`);
  assert.ok(civicLifeTxt.includes('schools (1.5 km)'), `Expected Schools card in Site Dossier, got: ${civicLifeTxt}`);
  assert.ok(civicLifeTxt.includes('rentsafeto buildings (500 m)'), `Expected RentSafeTO card in Site Dossier, got: ${civicLifeTxt}`);
  const leftCountWhenDossierOpen = await page.locator('.left-workbench-rail').count();
  assert.equal(leftCountWhenDossierOpen, 0, 'Left rail should auto-close on 1280px when Site Dossier opens');

  // Test Data Freshness modal
  await page.click('.freshness-pill');
  await page.waitForSelector('h2:has-text("Data Provenance")', { timeout: 10000 });
  await page.waitForSelector('text=SIMULATED / DEMO', { timeout: 5000 });
  await page.click('.brief-modal button:has-text("Close")');

  // Test Roads -> Closures, Traffic Cams, Live TTC sub-tabs
  await page.click('button.rail-collapse-btn');
  await page.waitForSelector('.left-workbench-rail', { timeout: 5000 });
  await page.click('[role="tab"]:has-text("Roads")');
  await page.waitForSelector('button:has-text("Traffic Cams")', { timeout: 5000 });
  await page.click('button:has-text("Traffic Cams")');
  await page.waitForSelector('.camera-preview-box', { timeout: 10000 });
  await page.click('button:has-text("Live TTC")');
  await page.waitForSelector('.live-status-pill', { timeout: 10000 });

  // Test Create Project -> Pin Site -> Verify Item -> Delete Project roundtrip
  const projectName = `E2E QA ${Date.now()}`;
  await page.click('header button:has-text("Projects")');
  await page.waitForSelector('h2:has-text("Civic Projects")', { timeout: 5000 });
  await page.fill('input[placeholder*="Project name"]', projectName);
  await page.click('button:has-text("+ Create Project")');
  await page.waitForSelector(`.project-list-col button:has-text("${projectName}")`, { timeout: 10000 });
  await page.click('.brief-modal button:has-text("Close")');

  // Pin active site via floating Inspect pill -> Site Dossier
  await page.click('[data-testid="inspect-active-site-btn"]');
  await page.waitForSelector('button:has-text("+ Save to Project")', { timeout: 5000 });
  await page.click('button:has-text("+ Save to Project")');
  await page.fill('.save-to-project-popover input[placeholder*="Planner note"]', 'Playwright verified pin');
  await page.click('.save-to-project-popover button:has-text("Save Pin")');

  // Confirm item inside Projects modal and delete test project to leave DB clean
  await page.click('header button:has-text("Projects")');
  await page.waitForSelector(`.project-card:has-text("Playwright verified pin")`, { timeout: 10000 });
  await page.click('button:has-text("Delete Project")');
  await page.waitForFunction(
    (name) => !document.body.innerText.includes(name),
    projectName,
    { timeout: 10000 }
  );
  await page.click('.brief-modal button:has-text("Close")');

  // Sprint G: Grounded Civic Copilot ("Ask Civic Twin") & Workspace Account UI check
  await page.click('button:has-text("Ask Civic Twin")');
  await page.waitForSelector('h2:has-text("Ask Toronto Civic Twin")', { timeout: 8000 });
  await page.click('button:has-text("Which neighbourhoods lead in construction value?")');
  await page.waitForSelector('[data-testid="copilot-result"]', { timeout: 15000 });
  const copilotText = await page.locator('[data-testid="copilot-result"]').innerText();
  assert.ok(copilotText.toLowerCase().includes('verified civic answer'), 'Expected grounded copilot answer banner');
  await page.click('.brief-modal button:has-text("Close")');

  await page.click('header button:has-text("Sign In")');
  await page.waitForSelector('h2:has-text("Workspace Account")', { timeout: 8000 });
  await page.waitForSelector('button:has-text("Create Account")', { timeout: 5000 });
  await page.click('.brief-modal button:has-text("Close")');

  // Track 2: Command Palette (Cmd/Ctrl+K) + GTA Search
  await page.click('[data-testid="open-command-palette-btn"]');
  await page.waitForSelector('[data-testid="command-palette-modal"]', { timeout: 5000 });
  await page.fill('.command-palette-input', 'Brampton');
  await page.waitForSelector('[data-testid="command-palette-modal"] strong:has-text("Brampton")', { timeout: 8000 });
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('[data-testid="command-palette-modal"]'), { timeout: 5000 });

  // Track 2 & 4: 3D View + OGC 3D Tiles + Solar Scrubber non-overlap
  let saw3dTiles = false;
  const tiles3dPromise = page.waitForResponse(
    (resp) => resp.url().includes('/v1/3dtiles/toronto/tileset.json') && resp.status() === 200,
    { timeout: 15000 }
  );
  await page.click('header button:has-text("3D")');
  await page.waitForSelector('[data-testid="solar-scrubber-3d"]', { timeout: 15000 });
  await tiles3dPromise;
  saw3dTiles = true;
  await page.waitForFunction(
    () => {
      const bar = document.querySelector('.viewport-overlay-bar-3d');
      return Boolean(bar && bar.getBoundingClientRect().width > 0);
    },
    { timeout: 10000 }
  );
  const overlap3d = await page.evaluate(() => {
    const bar = document.querySelector('.viewport-overlay-bar-3d')?.getBoundingClientRect();
    const bl = document.querySelector('.hud-bottom-left')?.getBoundingClientRect();
    const top = document.querySelector('.hud-top-bar')?.getBoundingClientRect();
    const overlapsBl = bar && bl && !(bar.right <= bl.left + 2 || bar.left >= bl.right - 2 || bar.bottom <= bl.top + 2 || bar.top >= bl.bottom - 2);
    const overlapsTop = bar && top && bar.top < top.bottom - 2;
    return { overlapsBl: Boolean(overlapsBl), overlapsTop: Boolean(overlapsTop) };
  });
  assert.equal(overlap3d.overlapsBl, false, '3D bottom-right HUD overlapped bottom-left pills');
  assert.equal(overlap3d.overlapsTop, false, '3D bottom-right HUD overlapped top HUD bar');

  // Phase T3: Skyline preset selector + Unified Dark/Light Theme Parity toggle (defaults to Obsidian Dark)
  await page.waitForSelector('[data-testid="skyline-preset-select"]', { timeout: 8000 });
  const skylineOpts = await page.locator('[data-testid="skyline-preset-select"] option').count();
  assert.ok(skylineOpts >= 8, `Expected >=8 Toronto 3D skyline camera presets, got ${skylineOpts}`);
  await page.selectOption('[data-testid="skyline-preset-select"]', 'downtown-cn');
  assert.equal(await page.getAttribute('.civic-shell', 'data-twin-theme'), 'dark', 'Expected unified Obsidian Dark default on ASTER Twin');
  await page.click('[data-testid="twin-theme-toggle"]');
  assert.equal(await page.getAttribute('.civic-shell', 'data-twin-theme'), 'light', 'Expected Light theme after toggle');
  await page.click('[data-testid="twin-theme-toggle"]');
  assert.equal(await page.getAttribute('.civic-shell', 'data-twin-theme'), 'dark', 'Expected Dark theme restored after second toggle');

  // Track 2: Split View non-overlap
  await page.click('header button:has-text("Split")');
  await page.waitForSelector('.viewports-stage.layout-split', { timeout: 10000 });
  const overlapSplit = await page.evaluate(() => {
    const bar3d = document.querySelector('.viewport-overlay-bar-3d')?.getBoundingClientRect();
    const bl = document.querySelector('.hud-bottom-left')?.getBoundingClientRect();
    const overlapsBl =
      bar3d && bl && !(bar3d.right <= bl.left + 2 || bar3d.left >= bl.right - 2 || bar3d.bottom <= bl.top + 2 || bar3d.top >= bl.bottom - 2);
    return Boolean(overlapsBl);
  });
  assert.equal(overlapSplit, false, 'Split view 3D toolbar overlapped bottom-left HUD');

  // Return to 2D & test Layers -> GTA toggle + Track 3 (Assembly, Watch 500 m, Share Client Link)
  await page.click('header button:has-text("2D")');
  await page.waitForSelector('[data-testid="basemap-switcher"]', { timeout: 10000 });
  await page.click('button:has-text("Layers")');
  await page.waitForSelector('[data-testid="toggle-gta-layer"]', { timeout: 5000 });
  await page.click('[data-testid="toggle-gta-layer"]');
  const civicLayersPromise = page.waitForResponse(
    (resp) => resp.url().includes('/v1/civic/twin-layers') && resp.status() === 200,
    { timeout: 15000 }
  );
  await page.click('[data-testid="toggle-civic-rentsafe"]');
  await page.click('[data-testid="toggle-civic-hospitals"]');
  await civicLayersPromise;
  const wardOverlayPromise = page.waitForResponse(
    (resp) => resp.url().includes('/v1/civic/ward-metric-overlay') && resp.status() === 200,
    { timeout: 15000 }
  );
  await page.selectOption('[data-testid="ward-overlay-metric-select"]', 'rentsafe_avg_score');
  await wardOverlayPromise;
  await page.click('.layers-popover button:has-text("Done")');
  // Switch briefly to 3D with RentSafeTO + Hospitals + 25-Ward Overlay active
  await page.click('header button:has-text("3D")');
  await page.waitForSelector('[data-testid="solar-scrubber-3d"]', { timeout: 15000 });
  await page.waitForTimeout(500);
  await page.click('header button:has-text("2D")');
  await page.waitForSelector('[data-testid="basemap-switcher"]', { timeout: 10000 });

  if ((await page.locator('[data-testid="inspect-active-site-btn"]').count()) > 0) {
    await page.click('[data-testid="inspect-active-site-btn"]');
  }
  await page.waitForSelector('[data-testid="toggle-assembly-btn"]', { timeout: 8000 });
  await page.click('[data-testid="toggle-assembly-btn"]');
  await page.waitForSelector('[data-testid="parcel-assembly-card"]', { timeout: 10000 });
  await page.click('[data-testid="toggle-assembly-btn"]');

  await page.click('[data-testid="watch-radius-btn"]');
  await page.waitForSelector('[data-testid="watch-radius-status"]', { timeout: 10000 });

  await page.click('[data-testid="share-client-link-btn"]');
  await page.waitForSelector('[data-testid="shared-link-banner"]', { timeout: 10000 });
  const sharedUrl = (await page.locator('[data-testid="shared-link-banner"] code').innerText()).trim();
  assert.ok(sharedUrl.includes('?share=sh-'), `Expected ?share=sh-... URL, got ${sharedUrl}`);
  assert.ok(saw3dTiles, 'Expected /v1/3dtiles/toronto/tileset.json to load in 3D view');

  // Verify shared read-only snapshot loads cleanly
  await page.goto(sharedUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForSelector('[data-testid="shared-client-banner"]', { timeout: 15000 });

  // 2. Tablet 1024x768 check (ensure top-left & top-right floating HUD never overlap)
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.waitForTimeout(250);
  const overflow1024 = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  assert.ok(overflow1024 <= 2, `Expected no horizontal overflow at 1024x768, got ${overflow1024}px`);
  const hudLayout1024 = await page.evaluate(() => {
    const left = document.querySelector('.hud-top-left')?.getBoundingClientRect();
    const right = document.querySelector('.hud-top-right')?.getBoundingClientRect();
    return { left, right };
  });
  assert.ok(
    hudLayout1024.left && hudLayout1024.right && hudLayout1024.right.left >= hudLayout1024.left.right - 1,
    `Expected top-left and top-right HUD clusters not to overlap at 1024x768: ${JSON.stringify(hudLayout1024)}`
  );

  // 3. Desktop 1920x1080 check — both drawers open cleanly with Dock Both
  const desktopContext = await browser.newContext({ viewport: { width: 1920, height: 1080 } });
  const desktopPage = await desktopContext.newPage();
  desktopPage.on('pageerror', (err) => pageErrors.push(String(err)));
  await desktopPage.goto(BASE_URL, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await desktopPage.waitForSelector('.left-workbench-rail', { timeout: 15000 });
  await desktopPage.waitForSelector('.dossier-drawer', { timeout: 15000 });
  await desktopContext.close();

  assert.equal(pageErrors.length, 0, `Uncaught page errors: ${pageErrors.join(' | ')}`);
  assert.equal(serverErrors.length, 0, `HTTP 5xx errors: ${serverErrors.join(' | ')}`);

  console.log('✓ Playwright E2E QA passed across 1280x800, 1024x768, and 1920x1080');
} finally {
  await browser.close();
}
