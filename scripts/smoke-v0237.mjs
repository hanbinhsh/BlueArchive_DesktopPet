import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const exe = path.resolve('release/v0.2.37/win-unpacked/BA Desktop Pet.exe');
const outDir = 'C:/Users/ASUS/.gemini/antigravity/brain/f7f45bc6-8464-4b93-a7b9-71cf8d871669/scratch';
const profile = path.resolve('test-results/smoke-v0237-profile');
mkdirSync(profile, { recursive: true });
mkdirSync(outDir, { recursive: true });
writeFileSync(
  path.join(profile, 'settings.json'),
  JSON.stringify({
    character: 'hanae_christmas',
    size: 360,
    position: { x: 450, y: 180 },
    eyeFollow: false,
    allowOffscreen: true,
    outline: true,
    outlineWidth: 38,
    soundEnabled: true,
    soundVolume: 80,
    voiceVolume: 90,
    bgmVolume: 70,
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

  // 1. Hanae Christmas: JP voice on interact (no Respond boing!)
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  assert.equal(await page.evaluate(() => window.petDiagnostics.fpsLimit), 30);
  await panel.evaluate(() => window.panel.command('action', 'interact'));
  await page.waitForFunction(
    () => window.petDiagnostics?.audio?.lastClips?.some(c => c.startsWith('voice/ch0195_cafe_monolog_')),
    null,
    { timeout: 15000 }
  );
  const hanaeAudio = await page.evaluate(() => window.petDiagnostics.audio);
  assert.ok(!hanaeAudio.lastClips.includes('SFX_Emoticon_Motion_Respond.ogg'), 'Must not play synthetic Respond boing on interact');
  checked.push(`hanae_christmas:interact(${hanaeAudio.lastClips.join(',')})`);
  console.log('OK: hanae_christmas JP voice on interact =', hanaeAudio);

  // 2. Settings panel: 3 independent volume sliders + mute + fpsLimit
  await panel.click('nav [data-page="appearance"]');
  await panel.waitForTimeout(100);
  assert.equal(await panel.inputValue('#voiceVolumeNumber'), '90');
  assert.equal(await panel.inputValue('#soundVolumeNumber'), '80');
  assert.equal(await panel.inputValue('#bgmVolumeNumber'), '70');
  assert.equal(await panel.inputValue('#fpsLimit'), '30');

  await panel.fill('#voiceVolumeNumber', '65');
  await panel.dispatchEvent('#voiceVolumeNumber', 'input');
  await panel.fill('#soundVolumeNumber', '50');
  await panel.dispatchEvent('#soundVolumeNumber', 'input');
  await panel.fill('#bgmVolumeNumber', '35');
  await panel.dispatchEvent('#bgmVolumeNumber', 'input');
  await panel.selectOption('#fpsLimit', '60');
  await page.waitForFunction(
    () =>
      window.petDiagnostics?.audio?.voiceVolume === 65 &&
      window.petDiagnostics?.audio?.volume === 50 &&
      window.petDiagnostics?.audio?.bgmVolume === 35 &&
      window.petDiagnostics?.fpsLimit === 60,
    null,
    { timeout: 5000 }
  );
  await panel.selectOption('#fpsLimit', '0');
  await page.waitForFunction(() => window.petDiagnostics?.fpsLimit === 0, null, { timeout: 5000 });
  await panel.selectOption('#fpsLimit', '30');
  checked.push('panel:3-bus-volumes(65/50/35)+fpsLimit(60/0/30)');
  console.log('OK: panel 3-bus volume sliders and fpsLimit verified');

  await panel.click('#soundEnabled');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.enabled === false, null, { timeout: 5000 });
  assert.equal(await panel.isDisabled('#voiceVolume'), true);
  assert.equal(await panel.isDisabled('#soundVolume'), true);
  assert.equal(await panel.isDisabled('#bgmVolume'), true);
  await panel.click('#soundEnabled');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.enabled === true, null, { timeout: 5000 });

  // 3. Hina Dress piano furniture looping BGM (with bgmVolume=35)
  await selectChar('hina_dress');
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f15305_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f15305_0'));
  await page.waitForFunction(
    () =>
      window.petDiagnostics?.sceneKey === 'f15305_0.glb' &&
      !window.petDiagnostics.loading &&
      window.petDiagnostics?.audio?.lastClips?.includes('Hina_Piano_40sec.ogg') &&
      window.petDiagnostics?.audio?.playing >= 1,
    null,
    { timeout: 25000 }
  );
  const hinaAudio = await page.evaluate(() => window.petDiagnostics.audio);
  assert.equal(hinaAudio.bgmVolume, 35);
  checked.push(`hina_dress:f15305_0(bgmVolume=${hinaAudio.bgmVolume},playing=${hinaAudio.playing})`);
  console.log('OK: hina_dress piano BGM =', hinaAudio);

  // 4. Eri pickup transition (hat excluded from prop matrix blending)
  await selectChar('eri');
  await panel.evaluate(() => window.panel.command('action', 'pickup'));
  await page.waitForTimeout(200);
  const eriDiag = await page.evaluate(() => ({ props: window.petDiagnostics.transition?.props, error: window.petDiagnostics.error }));
  assert.equal(eriDiag.error, null);
  assert.ok(!eriDiag.props.some(p => /hat/i.test(p)), `CH0304_Hat must not be in PropTransitions: ${eriDiag.props}`);
  checked.push('eri:pickup(no-hat-in-props)');
  console.log('OK: eri hat excluded from PropTransitions');

  // 5. Airi Halloween counter at exact Bilibili front-left angle (+Math.PI/2)
  await selectChar('airi');
  await panel.evaluate(() => window.panel.command('settings', { yaw: Math.PI / 2 }));
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f5205_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f5205_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f5205_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.evaluate(() => { window.petDiagnostics.freezeTime = 11.2; });
  await page.waitForTimeout(200);
  await page.screenshot({ path: path.join(outDir, 'v0237_airi_bilibili_t112.png'), omitBackground: false });
  await page.evaluate(() => { delete window.petDiagnostics.freezeTime; });
  await panel.evaluate(() => window.panel.command('settings', { yaw: 0 }));
  checked.push('airi:f5205_0(ghost-bilibili-angle)');
  console.log('OK: airi f5205_0 captured at Bilibili angle');

  // 6. Junko Halloween dessert table cookie ghost fire
  await selectChar('junko');
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f5203_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f5203_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f5203_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.evaluate(() => { window.petDiagnostics.freezeTime = 26.8; });
  await page.waitForTimeout(200);
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null);
  checked.push('junko:f5203_0(cookie-ghost-fire)');
  console.log('OK: junko f5203_0 cookie ghost fire verified');

  assert.deepEqual(errors, []);
  writeFileSync('test-results/smoke-v0237.json', JSON.stringify({ exe, checked, errors }, null, 2));
  console.log(`SMOKE TEST PASSED: ${checked.length} checks, 0 errors`);
} finally {
  await app.close();
}
