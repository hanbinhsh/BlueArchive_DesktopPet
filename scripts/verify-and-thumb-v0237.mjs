import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const outDir = 'C:/Users/ASUS/.gemini/antigravity/brain/f7f45bc6-8464-4b93-a7b9-71cf8d871669/scratch';
const profile = path.resolve('test-results/verify-v0237-profile');
mkdirSync(profile, { recursive: true });
mkdirSync(outDir, { recursive: true });
writeFileSync(
  path.join(profile, 'settings.json'),
  JSON.stringify({
    character: 'erina',
    size: 360,
    position: { x: 450, y: 180 },
    eyeFollow: false,
    allowOffscreen: true,
    outline: false,
    outlineWidth: 38,
    soundEnabled: false,
  })
);

const env = { ...process.env, BA_TEST_DATA: profile };
delete env.ELECTRON_RUN_AS_NODE;

const app = await electron.launch({ args: ['.'], env });
try {
  const page = await app.firstWindow();
  const panel = await openTestPanel(app, page);
  await app.evaluate(({ screen, BrowserWindow }) => {
    screen.getCursorScreenPoint = () => ({ x: -100000, y: -100000 });
    const w = BrowserWindow.getAllWindows().find(w => w.webContents.getURL().endsWith('/index.html'));
    w.setFocusable(false);
    w.setBounds({ ...w.getBounds(), x: -4000, y: 180 });
  });

  async function selectChar(id) {
    const l = page.waitForEvent('load');
    await panel.evaluate(c => window.panel.command('select', c), id);
    await l;
    await page.waitForFunction(() => window.petDiagnostics?.frames > 10 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  }

  async function saveThumbnail(charId) {
    const thumb = await page.evaluate(() => {
      const original = document.querySelector('#pet');
      const scratch = document.createElement('canvas');
      scratch.width = original.width;
      scratch.height = original.height;
      const context = scratch.getContext('2d');
      context.drawImage(original, 0, 0);
      const pixels = context.getImageData(0, 0, scratch.width, scratch.height).data;
      let left = scratch.width, top = scratch.height, right = -1, bottom = -1;
      for (let y = 0; y < scratch.height; y++)
        for (let x = 0; x < scratch.width; x++)
          if (pixels[(y * scratch.width + x) * 4 + 3] > 16) {
            left = Math.min(left, x); top = Math.min(top, y);
            right = Math.max(right, x); bottom = Math.max(bottom, y);
          }
      if (right < left) throw Error('Empty render');
      const target = document.createElement('canvas');
      target.width = 240; target.height = 280;
      const w = right - left + 1, h = bottom - top + 1, scale = Math.min(220 / w, 260 / h);
      target.getContext('2d').drawImage(scratch, left, top, w, h, (240 - w * scale) / 2, (280 - h * scale) / 2, w * scale, h * scale);
      return target.toDataURL();
    });
    const outPath = path.resolve('characters', charId, 'thumbnail.png');
    writeFileSync(outPath, Buffer.from(thumb.split(',')[1], 'base64'));
    console.log('Saved thumbnail:', outPath);
  }

  // 1. Thumbnails for erina and karin_bunnygirl (outline: false)
  await page.waitForFunction(() => window.petDiagnostics?.frames > 10 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  assert.equal(await page.evaluate(() => window.petDiagnostics.mouthTile), 404);
  await saveThumbnail('erina');

  await selectChar('karin_bunnygirl');
  await saveThumbnail('karin_bunnygirl');

  // Enable outline for visual checks
  await panel.evaluate(() => window.panel.command('settings', { outline: true, outlineWidth: 38, transitionSpeed: 0.25 }));

  // 2. Eri mid-transition check (slow transitionSpeed=0.25 -> 0.72s crossfade so we catch midpoint cleanly!)
  await selectChar('eri');
  await panel.evaluate(() => window.panel.command('action', 'pickup'));
  await page.waitForTimeout(340);
  const eriMid = await page.evaluate(() => ({ transition: window.petDiagnostics.transition, action: window.petDiagnostics.sceneAction }));
  await page.screenshot({ path: path.join(outDir, 'v0237_eri_mid_transition.png'), omitBackground: false });
  console.log('Eri mid-transition:', eriMid);
  await panel.evaluate(() => window.panel.command('settings', { transitionSpeed: 1 }));

  // 3. Airi Halloween counter f5205_0 ghost particles (front view yaw = Math.PI)
  await selectChar('airi');
  await panel.evaluate(() => window.panel.command('settings', { yaw: Math.PI }));
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f5205_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f5205_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f5205_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  for (const [label, t] of [['t72', 7.2], ['t112', 11.2], ['t160', 16.0]]) {
    await page.evaluate(time => { window.petDiagnostics.freezeTime = time; }, t);
    await page.waitForTimeout(200);
    await page.screenshot({ path: path.join(outDir, `v0237_airi_front_${label}.png`), omitBackground: false });
  }
  await page.evaluate(() => { delete window.petDiagnostics.freezeTime; });
  await panel.evaluate(() => window.panel.command('settings', { yaw: 0 }));
  console.log('Captured Airi f5205_0 front ghost screenshots');

  // 4. Junko Halloween dessert table f5203_0 cookie ghost fire
  await selectChar('junko');
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f5203_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f5203_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f5203_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.evaluate(() => { window.petDiagnostics.freezeTime = 26.8; });
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(outDir, 'v0237_junko_cookie_fire_t268.png'), omitBackground: false });
  await page.evaluate(() => { delete window.petDiagnostics.freezeTime; });
  console.log('Captured Junko f5203_0 cookie ghost fire screenshot');
} finally {
  await app.close();
}
