import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const exe = path.resolve('release/v0.2.38/win-unpacked/BA Desktop Pet.exe');
const profile = path.resolve('test-results/smoke-v0238-profile');
mkdirSync(profile, { recursive: true });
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

  // 1. Hanae Christmas: voice must NOT cut off when action finishes and returns to idle
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await panel.evaluate(() => window.panel.command('action', 'interact'));
  await page.waitForFunction(
    () => window.petDiagnostics?.audio?.lastClips?.some(c => c.startsWith('voice/ch0195_cafe_monolog_')),
    null,
    { timeout: 15000 }
  );
  const duringInteract = await page.evaluate(() => window.petDiagnostics.audio);
  assert.equal(duringInteract.voicePlaying, true, 'JP voice should be playing during interact');
  await panel.evaluate(() => window.panel.command('action', 'idle'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneAction === 'idle', null, { timeout: 5000 });
  const afterIdle = await page.evaluate(() => window.petDiagnostics.audio);
  assert.equal(afterIdle.voicePlaying, true, 'Voice must continue smoothly after returning to idle');
  checked.push(`hanae_christmas:voice-preserved-after-idle(${afterIdle.lastClips.slice(-1)[0]})`);
  console.log('OK: voice preserved across idle =', afterIdle);

  // 2. Panel #pickupAudioRepeat control + mute disabling
  await panel.click('nav [data-page="appearance"]');
  await panel.waitForTimeout(100);
  assert.equal(await panel.inputValue('#pickupAudioRepeat'), 'once');
  await panel.selectOption('#pickupAudioRepeat', 'repeat');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.pickupAudioRepeat === true, null, { timeout: 5000 });
  await panel.click('#soundEnabled');
  await page.waitForFunction(
    () => window.petDiagnostics?.audio?.enabled === false && window.petDiagnostics?.audio?.voicePlaying === false,
    null,
    { timeout: 5000 }
  );
  assert.equal(await panel.isDisabled('#pickupAudioRepeat'), true);
  await panel.click('#soundEnabled');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.enabled === true, null, { timeout: 5000 });
  assert.equal(await panel.isDisabled('#pickupAudioRepeat'), false);
  await panel.selectOption('#pickupAudioRepeat', 'once');
  await page.waitForFunction(() => window.petDiagnostics?.audio?.pickupAudioRepeat === false, null, { timeout: 5000 });
  checked.push('panel:pickupAudioRepeat(once/repeat)+mute-disable');
  console.log('OK: panel #pickupAudioRepeat verified');

  // 3. Junko (0.667s pickup clip) with pickupAudioRepeat=false: plays ONLY ONCE across multiple loops
  await selectChar('junko');
  await panel.evaluate(() =>
    window.panel.command('preview', {
      id: 'smoke-pickup-once',
      name: 'Smoke Pickup Once',
      enabled: true,
      steps: [{ kind: 'action', id: 'pickup', mode: 'seconds', value: 2.2, gap: 0 }],
    })
  );
  await page.waitForFunction(
    () => window.petDiagnostics?.audio?.lastClips?.includes('voice/zunko_formation_select.ogg'),
    null,
    { timeout: 15000 }
  );
  // Wait across >2 full 0.667s animation loops
  await page.waitForTimeout(1500);
  const junkoOnceAudio = await page.evaluate(() => window.petDiagnostics.audio);
  const voiceCountOnce = junkoOnceAudio.lastClips.filter(c => c === 'voice/zunko_formation_select.ogg').length;
  const clothCountOnce = junkoOnceAudio.lastClips.filter(c => c === 'SFX_Common_Cloth_01.ogg').length;
  assert.equal(voiceCountOnce, 1, `Expected pickup voice once, got ${voiceCountOnce}: ${junkoOnceAudio.lastClips}`);
  assert.equal(clothCountOnce, 1, `Expected pickup cloth SFX once, got ${clothCountOnce}: ${junkoOnceAudio.lastClips}`);
  checked.push(`junko:pickup-once(voice=${voiceCountOnce},cloth=${clothCountOnce})`);
  console.log('OK: junko pickup once verified =', junkoOnceAudio);

  // 4. Junko New Year (0.667s pickup clip) with pickupAudioRepeat=true:
  // must NOT restart every 0.667s while voice is still playing, and should repeat after voice ends
  await selectChar('junko_newyear');
  await panel.evaluate(() => window.panel.command('settings', { pickupAudioRepeat: true }));
  await page.waitForFunction(() => window.petDiagnostics?.audio?.pickupAudioRepeat === true, null, { timeout: 5000 });
  await panel.evaluate(() =>
    window.panel.command('preview', {
      id: 'smoke-pickup-repeat',
      name: 'Smoke Pickup Repeat',
      enabled: true,
      steps: [{ kind: 'action', id: 'pickup', mode: 'seconds', value: 4.5, gap: 0 }],
    })
  );
  await page.waitForFunction(
    () => window.petDiagnostics?.audio?.lastClips?.includes('voice/ch0192_formation_select.ogg'),
    null,
    { timeout: 15000 }
  );
  // After 850ms (> 1 full 0.667s loop), voice is still playing so count must still be 1!
  await page.waitForTimeout(850);
  const midRepeat = await page.evaluate(() => window.petDiagnostics.audio);
  const midCount = midRepeat.lastClips.filter(c => c === 'voice/ch0192_formation_select.ogg').length;
  assert.equal(midCount, 1, `Expected repeat mode to wait for active voice instead of spamming every 0.667s, got ${midCount}`);
  checked.push(`junko_newyear:pickup-repeat-waits-voice(midCount=${midCount},voicePlaying=${midRepeat.voicePlaying})`);
  console.log('OK: junko_newyear pickup repeat waits for voice =', midRepeat);

  // Reset setting back to default 'once'
  await panel.evaluate(() => window.panel.command('settings', { pickupAudioRepeat: false }));

  assert.deepEqual(errors, []);
  writeFileSync('test-results/smoke-v0238.json', JSON.stringify({ exe, checked, errors }, null, 2));
  console.log(`SMOKE TEST v0.2.38 PASSED: ${checked.length} checks, 0 errors`);
} finally {
  await app.close();
}
