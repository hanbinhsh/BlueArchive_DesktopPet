import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const exe = path.resolve('release/v0.2.35/win-unpacked/BA Desktop Pet.exe');
const profile = path.resolve('test-results/smoke-v0235-profile');
mkdirSync(profile, { recursive: true });
writeFileSync(
  path.join(profile, 'settings.json'),
  JSON.stringify({ character: 'erina', size: 360, position: { x: 450, y: 180 }, eyeFollow: false, allowOffscreen: true, outline: true, outlineWidth: 38 }),
);

const env = { ...process.env, BA_TEST_DATA: profile };
delete env.ELECTRON_RUN_AS_NODE;

const app = await electron.launch({ executablePath: exe, args: [], env });
const errors = [];
const checked = [];

try {
  const page = await app.firstWindow();
  await app.context().setOffline(true);
  page.on('pageerror', (e) => { errors.push('PAGEERROR: ' + String(e)); console.error('PAGEERROR', e); });
  page.on('console', (e) => { if (e.type() === 'error') { errors.push('CONSOLE: ' + e.text()); console.error('CONSOLE', e.text()); } });

  const panel = await openTestPanel(app, page);
  await app.evaluate(({ BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows().find((w) => w.webContents.getURL().endsWith('/index.html'));
    w.setFocusable(false);
    w.setBounds({ ...w.getBounds(), x: -4000, y: 180 });
  });

  // 1. Erina idle mouthTile == 404
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, { timeout: 20000 });
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null, 'erina idle');
  assert.equal(await page.evaluate(() => window.petDiagnostics.mouthTile), 404, 'Erina idle mouthTile must be 404');
  checked.push('erina:idle(404)');
  console.log('OK: erina idle mouthTile=404');

  // 2. Hanae Christmas pickup
  const l2 = page.waitForEvent('load');
  await panel.evaluate(() => window.panel.command('select', 'hanae_christmas'));
  await l2;
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, { timeout: 20000 });
  await panel.evaluate(() => window.panel.command('action', 'pickup'));
  await page.waitForTimeout(250);
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null, 'hanae_christmas pickup');
  checked.push('hanae_christmas:pickup');
  console.log('OK: hanae_christmas pickup');

  // 3. Eri pickup
  const l3 = page.waitForEvent('load');
  await panel.evaluate(() => window.panel.command('select', 'eri'));
  await l3;
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, { timeout: 20000 });
  await panel.evaluate(() => window.panel.command('action', 'pickup'));
  await page.waitForTimeout(250);
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null, 'eri pickup');
  checked.push('eri:pickup');
  console.log('OK: eri pickup');

  // 4 & 5. Panel locate button & sticky header + Junko idle 4s blink
  const l4 = page.waitForEvent('load');
  await panel.evaluate(() => window.panel.command('select', 'junko'));
  await l4;
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, { timeout: 20000 });
  const junkoDur = await page.evaluate(() => window.petDiagnostics.durations?.idle);
  assert.ok(junkoDur >= 3.9, `Junko idle duration must be ~4.0s with blink, got ${junkoDur}`);
  checked.push(`junko:idle(${junkoDur.toFixed(2)}s)`);
  console.log('OK: junko idle duration =', junkoDur);

  await panel.fill('#search', '爱丽丝');
  await panel.waitForTimeout(80);
  assert.equal(await panel.locator('[data-character="junko"]').count(), 0);
  await panel.click('#locateCharacter');
  await panel.waitForTimeout(120);
  assert.equal(await panel.inputValue('#search'), '');
  const loc = await panel.evaluate(() => {
    const w = document.getElementById('wardrobe');
    const h = w.querySelector('.wardrobe-head');
    const c = document.querySelector('[data-character="junko"]');
    const wr = w.getBoundingClientRect();
    const hr = h.getBoundingClientRect();
    const cr = c.getBoundingClientRect();
    return { scrollTop: w.scrollTop, inView: cr.top >= hr.bottom - 4 && cr.bottom <= wr.bottom + 4 };
  });
  assert.ok(loc.scrollTop > 0 && loc.inView, `Junko must be scrolled below sticky header: ${JSON.stringify(loc)}`);
  checked.push('panel:locateCharacter');
  console.log('OK: panel locateCharacter', loc);

  assert.deepEqual(errors, []);
  writeFileSync('test-results/smoke-v0235.json', JSON.stringify({ exe, checked, errors }, null, 2));
  console.log(`SMOKE TEST PASSED: ${checked.length} checks, 0 errors`);
} finally {
  await app.close();
}
