import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const exe = path.resolve('release/v0.2.40/win-unpacked/BA Desktop Pet.exe');
const outDir = 'C:/Users/ASUS/.gemini/antigravity/brain/f7f45bc6-8464-4b93-a7b9-71cf8d871669/scratch';
const profile = path.resolve('test-results/smoke-v0240-profile');
mkdirSync(profile, { recursive: true });
mkdirSync(outDir, { recursive: true });
writeFileSync(
  path.join(profile, 'settings.json'),
  JSON.stringify({
    character: 'akane_uniform',
    size: 420,
    position: { x: 450, y: 180 },
    yaw: Math.PI / 2,
    eyeFollow: false,
    allowOffscreen: true,
    outline: true,
    outlineWidth: 38,
    soundEnabled: true,
    soundVolume: 80,
    voiceVolume: 90,
    bgmVolume: 70,
    pickupAudioRepeat: false,
    fpsLimit: 30,
  })
);

const env = { ...process.env, BA_TEST_DATA: profile };
delete env.ELECTRON_RUN_AS_NODE;

const app = await electron.launch({ executablePath: exe, args: [], env });
const errors = [];
const checked = [];

try {
  const page = await app.firstWindow();
  await app.context().setOffline(true);
  page.on('pageerror', e => { errors.push('PAGEERROR: ' + String(e)); console.error('PAGEERROR', e); });
  page.on('console', e => { if (e.type() === 'error') { errors.push('CONSOLE: ' + e.text()); console.error('CONSOLE', e.text()); } });

  const panel = await openTestPanel(app, page);
  await app.evaluate(({ BrowserWindow }) => {
    const w = BrowserWindow.getAllWindows().find(w => w.webContents.getURL().endsWith('/index.html'));
    w.setFocusable(false);
    w.setBounds({ ...w.getBounds(), x: -4000, y: 180 });
  });

  async function selectChar(id) {
    const l = page.waitForEvent('load');
    await panel.evaluate(c => window.panel.command('select', c), id);
    await l;
    await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  }

  // 1. Akane Uniform ticket gate at exact user back-right angle: HUD_01/Light must sit ABOVE scanner, NOT buried in gate wall
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f211302_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f211302_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.evaluate(() => { window.petDiagnostics.freezeTime = 5.0; window.petDiagnostics.measurePose = true; });
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(outDir, 'v0240_akane_gate_fixed.png'), omitBackground: false });
  const akaneCheck = await page.evaluate(() => {
    const ps = (window.petDiagnostics.particleStates || []).filter(p => p.visible);
    const ground = ps.find(p => p.source.endsWith('/Light_Ground'));
    const lights = ps.filter(p => p.source.endsWith('_HUD_01/Light'));
    const minLightScreenY = Math.min(...lights.map(p => p.screenBounds[0][1]));
    const maxLightScreenY = Math.max(...lights.map(p => p.screenBounds[1][1]));
    return {
      groundMinY: ground?.screenBounds[0][1],
      groundMaxY: ground?.screenBounds[1][1],
      lightCount: lights.length,
      minLightScreenY,
      maxLightScreenY,
    };
  });
  assert.ok(akaneCheck.lightCount >= 5, 'Expected active HUD_01/Light particles');
  assert.ok(
    akaneCheck.minLightScreenY >= akaneCheck.groundMinY - 0.05,
    `HUD_01/Light must not clip below scanner (${akaneCheck.groundMinY}), got ${akaneCheck.minLightScreenY}`
  );
  assert.ok(akaneCheck.maxLightScreenY > akaneCheck.groundMaxY + 0.15, 'HUD_01/Light must project upward toward HUD card');
  checked.push(`akane_uniform:f211302_0(lightY=${akaneCheck.minLightScreenY.toFixed(3)}..${akaneCheck.maxLightScreenY.toFixed(3)},ground=${akaneCheck.groundMinY.toFixed(3)})`);
  console.log('OK: akane_uniform gate light fixed =', akaneCheck);

  // 2. Kanoe cauldron (Smoke_Line pivotY=0.48, Smoke_Wave pivotY=0.42, lengthScale=1)
  await selectChar('kanoe');
  await panel.evaluate(() => window.panel.command('settings', { yaw: 0 }));
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f210379_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f210379_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f210379_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.waitForTimeout(250);
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null);
  checked.push('kanoe:f210379_0(stretched-pivot-smoke)');
  console.log('OK: kanoe f210379_0 verified');

  // 3. Himari Battle simple kitchen (Smoke_Wave pivotY=0.42, lengthScale=1)
  await selectChar('himari_battle');
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f210392_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f210392_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f210392_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.waitForTimeout(250);
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null);
  checked.push('himari_battle:f210392_0(stretched-pivot-steam)');
  console.log('OK: himari_battle f210392_0 verified');

  assert.deepEqual(errors, []);
  writeFileSync('test-results/smoke-v0240.json', JSON.stringify({ exe, checked, errors }, null, 2));
  console.log(`SMOKE TEST v0.2.40 PASSED: ${checked.length} checks, 0 errors`);
} finally {
  await app.close();
}
