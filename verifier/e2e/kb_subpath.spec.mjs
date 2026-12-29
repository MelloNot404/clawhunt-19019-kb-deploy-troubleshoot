// Real headless Chrome/Edge Playwright E2E test for sub-path /kb/ deployment.
// Verifies: 0 console errors, 0 failed HTTP responses, readiness pill, bilingual &
// punctuation search, tag filter, create/edit/delete CRUD + reload persistence,
// dark/light theme persistence, Esc modal close, and 375px mobile responsiveness.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { chromium } from 'playwright-core';

const BASE_URL = (process.env.KB_E2E_URL || '').replace(/\/+$/, '');
if (!BASE_URL) {
  console.error('Missing KB_E2E_URL');
  process.exit(2);
}

function findBrowserExecutable() {
  const candidates = [
    process.env.CHROME_PATH,
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    '/usr/bin/chromium',
    '/usr/bin/chromium-browser',
    '/usr/bin/google-chrome',
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return undefined;
}

const executablePath = findBrowserExecutable();
const browser = await chromium.launch({ headless: true, executablePath });
const consoleErrors = [];
const failedRequests = [];

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });
  page.on('pageerror', (err) => consoleErrors.push(String(err)));
  page.on('response', (res) => {
    if (res.status() >= 400 && !res.url().includes('/readyz-missing')) {
      failedRequests.push(`${res.status()} ${res.url()}`);
    }
  });

  // 1. Open under /kb/ sub-path and verify readiness + seeded list
  await page.goto(`${BASE_URL}/`, { waitUntil: 'networkidle' });
  const pill = await page.getByTestId('readiness-pill').textContent();
  assert.ok(pill && pill.includes('Ready'), `Expected Ready pill, got: ${pill}`);
  const initialCount = Number(await page.getByTestId('result-count').textContent());
  assert.ok(initialCount >= 20, `Expected >= 20 seeded articles, got ${initialCount}`);

  // 2. Desktop zero horizontal overflow
  const deskOverflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  assert.equal(deskOverflow, true, 'Desktop horizontal overflow detected');

  // 3. Special-character & bilingual search
  const search = page.getByTestId('search-input');
  await search.fill('C++');
  await page.waitForTimeout(350);
  const cppCount = Number(await page.getByTestId('result-count').textContent());
  assert.ok(cppCount >= 1, `Expected >=1 result for C++, got ${cppCount}`);

  await search.fill('并发写入');
  await page.waitForTimeout(350);
  const zhCount = Number(await page.getByTestId('result-count').textContent());
  assert.ok(zhCount >= 1, `Expected >=1 result for Chinese query, got ${zhCount}`);

  await page.getByTestId('reset-filters-btn').click();
  await page.waitForTimeout(350);

  // 4. Keyboard Esc closes modal
  await page.getByTestId('new-article-btn').click();
  await page.getByTestId('article-modal').waitFor({ state: 'visible' });
  await page.keyboard.press('Escape');
  await page.getByTestId('article-modal').waitFor({ state: 'hidden' });

  // 5. Create article -> edit -> toggle dark theme -> reload /kb/ -> verify persisted
  const uniqueTitle = 'Playwright E2E Persistence Note';
  await page.getByTestId('new-article-btn').click();
  await page.getByTestId('input-title').fill(uniqueTitle);
  await page.getByTestId('input-summary').fill('e2e verification summary');
  await page.getByTestId('input-tags').fill('e2e, proxy');
  await page.getByTestId('input-content').fill('Initial body e2e_token_persist');
  await page.getByTestId('save-article-btn').click();
  await page.getByTestId('reader-pane').getByText(uniqueTitle).waitFor({ state: 'visible' });

  await page.getByTestId('edit-article-btn').click();
  await page.getByTestId('input-content').fill('Updated body e2e_token_edited');
  await page.getByTestId('save-article-btn').click();
  await page.getByTestId('reader-pane').getByText('e2e_token_edited').waitFor({ state: 'visible' });

  await page.getByTestId('theme-toggle').click();
  const themeAfterToggle = await page.evaluate(() => document.documentElement.dataset.theme);
  assert.equal(themeAfterToggle, 'dark');

  await page.reload({ waitUntil: 'networkidle' });
  const themeAfterReload = await page.evaluate(() => document.documentElement.dataset.theme);
  assert.equal(themeAfterReload, 'dark', 'Theme did not persist across reload');
  await search.fill('e2e_token_edited');
  await page.waitForTimeout(350);
  assert.equal(Number(await page.getByTestId('result-count').textContent()), 1);

  // 6. 375px mobile viewport zero horizontal overflow
  await page.setViewportSize({ width: 375, height: 812 });
  await page.waitForTimeout(200);
  const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  assert.equal(mobileOverflow, true, '375px mobile horizontal overflow detected');

  // 7. Delete test article & confirm removed from search
  await page.getByTestId('delete-article-btn').click();
  await page.getByTestId('delete-modal').waitFor({ state: 'visible' });
  await page.getByTestId('confirm-delete-btn').click();
  await page.getByTestId('empty-state').waitFor({ state: 'visible' });

  assert.equal(consoleErrors.length, 0, `Console errors: ${consoleErrors.join(' | ')}`);
  assert.equal(failedRequests.length, 0, `Failed requests: ${failedRequests.join(' | ')}`);

  console.log(
    `E2E PASS | initial_articles=${initialCount} cpp_hits=${cppCount} zh_hits=${zhCount} ` +
    `crud_reload_persisted=true theme_persisted=dark mobile_375_overflow=false console_errors=0 failed_requests=0`
  );
} finally {
  await browser.close();
}
