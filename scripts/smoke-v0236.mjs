import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const exe = path.resolve('release/v0.2.36/win-unpacked/BA Desktop Pet.exe');
const profile = path.resolve('test-results/smoke-v0236-profile');
mkdirSync(profile, { recursive: true });
writeFileSync(
  path.join(profile, 'settings.json'),
  JSON.stringify({
    character: 'yuzu_maid',
    size: 360,
    position: { x: 450, y: 180 },
    eyeFollow: false,
    allowOffscreen: true,
    outline: true,
    outlineWidth: 38,
    soundEnabled: true,
    soundVolume: 80,
  }),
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

  // 1. Yuzu Maid EX Skill multi-SFX timeline playback
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, { timeout: 20000 });
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null, 'yuzu_maid idle');
  await panel.evaluate(() => window.panel.command('action', 'original_exs'));
  await page.waitForFunction(
    () => window.petDiagnostics?.audio?.scheduled >= 5 && window.petDiagnostics?.audio?.loadedBuffers >= 1 && window.petDiagnostics?.audio?.fired >= 1,
    { timeout: 15000 }
  );
  const yuzuAudio = await page.evaluate(() => window.petDiagnostics.audio);
  assert.equal(yuzuAudio.enabled, true);
  assert.equal(yuzuAudio.volume, 80);
  assert.ok(yuzuAudio.lastClips.includes('SFX_CH0203_Ex_Box_Roll_Out.ogg'), `Expected SFX_CH0203_Ex_Box_Roll_Out.ogg in ${JSON.stringify(yuzuAudio)}`);
  checked.push(`yuzu_maid:original_exs(${yuzuAudio.scheduled} events, ${yuzuAudio.loadedBuffers} decoded)`);
  console.log('OK: yuzu_maid original_exs audio =', yuzuAudio);

  // 2. Settings panel volume slider & mute toggle
  await panel.click('nav [data-page="appearance"]');
  await panel.waitForTimeout(100);
  assert.equal(await panel.isChecked('#soundEnabled'), true);
  assert.equal(await panel.inputValue('#soundVolumeNumber'), '80');

  await panel.fill('#soundVolumeNumber', '45');
  await panel.dispatchEvent('#soundVolumeNumber', 'input');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.volume === 45, { timeout: 5000 });
  checked.push('panel:soundVolume(45)');
  console.log('OK: panel soundVolume updated to 45%');

  await panel.click('#soundEnabled');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.enabled === false && window.petDiagnostics?.audio?.playing === 0, { timeout: 5000 });
  assert.equal(await panel.isDisabled('#soundVolume'), true);
  checked.push('panel:soundMute(false)');
  console.log('OK: panel soundEnabled muted and stopped active sources');

  await panel.click('#soundEnabled');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.enabled === true, { timeout: 5000 });

  // 3. Hina Dress piano furniture looping BGM (Hina_Piano_40sec.ogg)
  const l2 = page.waitForEvent('load');
  await panel.evaluate(() => window.panel.command('select', 'hina_dress'));
  await l2;
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, { timeout: 20000 });
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f15305_0"]');
    return Boolean(b && !b.disabled);
  }, { timeout: 15000 });
  const fState = await panel.evaluate(() => window.panel.command('furniture', 'f15305_0'));
  console.log('furniture command returned:', { ready: fState.ready, furniture: fState.furniture?.id, error: fState.error });
  await page.waitForFunction(
    () => window.petDiagnostics?.sceneKey === 'f15305_0.glb' && !window.petDiagnostics.loading,
    null,
    { timeout: 25000 }
  );
  await page.waitForFunction(
    () =>
      window.petDiagnostics?.audio?.lastClips?.includes('Hina_Piano_40sec.ogg') &&
      window.petDiagnostics?.audio?.playing >= 1,
    null,
    { timeout: 15000 }
  ).catch(async (e) => {
    console.error('Audio wait failed, current petDiagnostics =', await page.evaluate(() => window.petDiagnostics));
    throw e;
  });
  const hinaDiag = await page.evaluate(() => ({ sceneKey: window.petDiagnostics.sceneKey, error: window.petDiagnostics.error, audio: window.petDiagnostics.audio }));
  console.log('Hina f15305_0 diag:', hinaDiag);
  assert.ok(hinaDiag.audio?.lastClips?.includes('Hina_Piano_40sec.ogg') && hinaDiag.audio?.playing >= 1, `Expected Hina_Piano_40sec.ogg playing in ${JSON.stringify(hinaDiag)}`);
  const hinaAudio = hinaDiag.audio;
  checked.push(`hina_dress:f15305_0(Hina_Piano_40sec.ogg, playing=${hinaAudio.playing})`);
  console.log('OK: hina_dress f15305_0 piano BGM =', hinaAudio);

  assert.deepEqual(errors, []);
  writeFileSync('test-results/smoke-v0236.json', JSON.stringify({ exe, checked, errors }, null, 2));
  console.log(`SMOKE TEST PASSED: ${checked.length} checks, 0 errors`);
} finally {
  await app.close();
}
