import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';

const exe = path.resolve('release/v0.2.39/win-unpacked/BA Desktop Pet.exe');
const outDir = 'C:/Users/ASUS/.gemini/antigravity/brain/f7f45bc6-8464-4b93-a7b9-71cf8d871669/scratch';
const profile = path.resolve('test-results/smoke-v0239-profile');
mkdirSync(profile, { recursive: true });
mkdirSync(outDir, { recursive: true });
// Seed deprecated 'midori_battle' to verify automatic migration -> 'midori_coat'
writeFileSync(
  path.join(profile, 'settings.json'),
  JSON.stringify({
    character: 'midori_battle',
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
    fpsLimit: 144,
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

  // 1. Verify legacy midori_battle migrated seamlessly to midori_coat, and duplicates are absent from roster
  await page.waitForFunction(() => window.petDiagnostics?.frames > 5 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  const state = await panel.evaluate(() => window.panel.state());
  assert.equal(state.settings.character, 'midori_coat', 'midori_battle must migrate to midori_coat');
  assert.equal(state.settings.fpsLimit, 144, '144 FPS must persist from settings.json');
  assert.equal(await page.evaluate(() => window.petDiagnostics.fpsLimit), 144);
  assert.ok(!state.characters.some(c => c.id === 'midori_battle' || c.id === 'momoi_battle'), 'Duplicate Midori/Momoi entries must not exist');
  assert.ok(state.characters.some(c => c.id === 'midori_coat') && state.characters.some(c => c.id === 'momoi_coat'));
  checked.push(`migration:midori_battle->midori_coat(total=${state.characters.length})`);
  console.log('OK: migration & duplicate removal verified, roster count =', state.characters.length);

  // 2. Verify dedicated Sound Settings card and all new FPS options (90/120/144/160/240)
  await panel.click('nav [data-page="appearance"]');
  await panel.waitForTimeout(150);
  const cardCheck = await panel.evaluate(() => {
    const soundCard = document.querySelector('#soundSettings');
    const winCard = document.querySelector('.window-settings');
    const fpsOptions = [...document.querySelectorAll('#fpsLimit option')].map(o => o.value);
    return {
      hasSoundCard: Boolean(soundCard),
      heading: soundCard?.querySelector('h3')?.textContent,
      soundControlsInsideSoundCard: ['soundEnabled', 'voiceVolume', 'soundVolume', 'bgmVolume', 'pickupAudioRepeat'].every(id => soundCard?.contains(document.getElementById(id))),
      soundControlsNotInWinCard: ['soundEnabled', 'voiceVolume', 'soundVolume', 'bgmVolume', 'pickupAudioRepeat'].every(id => !winCard?.contains(document.getElementById(id))),
      fpsOptions,
    };
  });
  assert.equal(cardCheck.hasSoundCard, true);
  assert.equal(cardCheck.heading, '声音设置');
  assert.equal(cardCheck.soundControlsInsideSoundCard, true);
  assert.equal(cardCheck.soundControlsNotInWinCard, true);
  for (const v of ['20', '30', '60', '90', '120', '144', '160', '240', '0']) {
    assert.ok(cardCheck.fpsOptions.includes(v), `Missing FPS option ${v}`);
  }
  for (const fps of [90, 120, 144, 160, 240]) {
    await panel.selectOption('#fpsLimit', String(fps));
    await page.waitForFunction(v => window.petDiagnostics?.fpsLimit === v, fps, { timeout: 5000 });
  }
  await panel.selectOption('#fpsLimit', '30');
  await panel.screenshot({ path: path.join(outDir, 'v0239_panel_appearance_sound_card.png') });
  checked.push('panel:dedicated-sound-card+fps(90/120/144/160/240)');
  console.log('OK: dedicated sound card & high-refresh FPS options verified');

  // 3. Verify nagisa_swimsuit swing chair has Zzz and NO spurious SFX_Swing_01.ogg
  await selectChar('nagisa_swimsuit');
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f210374_0"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f210374_0'));
  await page.waitForFunction(
    () => window.petDiagnostics?.sceneKey === 'f210374_0.glb' && !window.petDiagnostics.loading && window.petDiagnostics?.audio?.lastClips?.includes('SFX_Emoticon_Motion_Zzz.ogg'),
    null,
    { timeout: 25000 }
  );
  const nagisaAudio = await page.evaluate(() => window.petDiagnostics.audio);
  assert.ok(!nagisaAudio.lastClips.includes('SFX_Swing_01.ogg'), 'Nagisa swing chair must not play spurious SFX_Swing_01.ogg');
  checked.push('nagisa_swimsuit:f210374_0(no-swing-sfx)');
  console.log('OK: nagisa_swimsuit audio verified =', nagisaAudio.lastClips);

  // 4. Verify aris_battle maintenance station pure-additive HUD renders cleanly without errors
  await selectChar('aris_battle');
  await panel.waitForFunction(() => {
    const b = document.querySelector('[data-furniture="f210390_1"]');
    return Boolean(b && !b.disabled);
  }, null, { timeout: 15000 });
  await panel.evaluate(() => window.panel.command('furniture', 'f210390_1'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f210390_1.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.waitForTimeout(300);
  assert.equal(await page.evaluate(() => window.petDiagnostics.error), null);
  checked.push('aris_battle:f210390_1(pure-additive-hud)');
  console.log('OK: aris_battle f210390_1 verified');

  assert.deepEqual(errors, []);
  writeFileSync('test-results/smoke-v0239.json', JSON.stringify({ exe, checked, errors }, null, 2));
  console.log(`SMOKE TEST v0.2.39 PASSED: ${checked.length} checks, 0 errors`);
} finally {
  await app.close();
}
