import { _electron as electron } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..');
const OUT = path.join(ROOT, 'test-results', 'v0243-smoke');
fs.mkdirSync(OUT, { recursive: true });

const exePath = process.env.BA_EXE || '';
const userData = path.join(OUT, 'userdata');
fs.rmSync(userData, { recursive: true, force: true });
fs.mkdirSync(userData, { recursive: true });

const launchOpts = exePath
  ? { executablePath: exePath, env: { ...process.env, BA_TEST_DATA: userData } }
  : { args: [ROOT], env: { ...process.env, BA_TEST_DATA: userData } };

const app = await electron.launch(launchOpts);
const errors = [];
const pet = await app.firstWindow();
pet.on('console', (m) => { if (m.type() === 'error') errors.push('pet console: ' + m.text()); });
pet.on('pageerror', (e) => errors.push('pet pageerror: ' + e.message));

async function waitReady(ms = 18000) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    const d = await pet.evaluate(() => window.petDiagnostics).catch(() => null);
    if (d && d.frames > 2 && !d.loading) return d;
    await new Promise((r) => setTimeout(r, 120));
  }
  throw new Error('Timed out waiting for pet ready');
}

await waitReady();
await pet.evaluate(() => window.pet.menu());
await new Promise((r) => setTimeout(r, 400));
const popup = app.windows().find((w) => w !== pet);
if (popup) await popup.locator('button', { hasText: '角色与动作面板' }).click();
let panel;
for (let i = 0; i < 40 && !panel; i++) {
  await new Promise((r) => setTimeout(r, 150));
  panel = app.windows().find((w) => w !== pet && w.url().includes('panel.html'));
}
if (!panel) throw new Error('Panel window failed to open');
panel.on('console', (m) => { if (m.type() === 'error') errors.push('panel console: ' + m.text()); });
panel.on('pageerror', (e) => errors.push('panel pageerror: ' + e.message));
await panel.waitForLoadState('domcontentloaded');
await new Promise((r) => setTimeout(r, 500));

async function setSettings(patch) {
  await panel.evaluate((p) => window.panel.command('settings', p), patch);
  await new Promise((r) => setTimeout(r, 250));
}

async function setChar(cid) {
  await panel.evaluate((id) => window.panel.command('select', id), cid);
  await waitReady();
  await new Promise((r) => setTimeout(r, 350));
}

async function playAction(actionId, waitMs = 800) {
  await panel.evaluate((a) => window.panel.command('action', a), actionId);
  await new Promise((r) => setTimeout(r, waitMs));
}

async function setEmptyFurniture(fid, waitMs = 1000) {
  await panel.evaluate((id) => window.panel.command('furniture-empty', id), fid);
  await waitReady();
  await new Promise((r) => setTimeout(r, waitMs));
}

async function setCharFurniture(characterId, furnitureId, waitMs = 1000) {
  await panel.evaluate((arg) => window.panel.command('furniture-open', arg), { characterId, furnitureId });
  await waitReady();
  await new Promise((r) => setTimeout(r, waitMs));
}

async function snap(name) {
  await pet.screenshot({ path: path.join(OUT, name + '.png') });
}

// 1. #18 Benchmark Erina & Himari_Battle reaction frame times (must have NO 160ms shader stall!)
await setSettings({ fpsLimit: 60, size: 320 });
for (const cid of ['erina', 'himari_battle']) {
  await setChar(cid);
  const measure = (ms) => pet.evaluate((dur) => new Promise((res) => {
    const times = [];
    let prev = performance.now();
    const start = prev;
    function step(now) {
      times.push({ t: Math.round(now - start), dt: Math.round((now - prev) * 10) / 10, action: window.petDiagnostics.sceneAction, at: Math.round((window.petDiagnostics.actionTime || 0) * 100) / 100 });
      prev = now;
      if (now - start < dur) requestAnimationFrame(step);
      else res(times);
    }
    requestAnimationFrame(step);
  }), ms);
  const idle = await measure(800);
  const pReact = measure(3200);
  await new Promise((r) => setTimeout(r, 120));
  await panel.evaluate(() => window.panel.command('action', 'interact'));
  const react = await pReact;
  const stats = (arr) => {
    const s = arr.map((x) => x.dt).sort((a, b) => a - b);
    return {
      n: s.length,
      med: s[s.length >> 1],
      p95: s[Math.floor(s.length * 0.95)],
      max: s.at(-1),
      spikes35: arr.filter((x) => x.dt > 35).length,
      topSpikes: arr.filter((x) => x.dt > 35).sort((a, b) => b.dt - a.dt).slice(0, 5),
    };
  };
  console.log(`[#18] ${cid}:`, JSON.stringify({ idle: stats(idle), react: stats(react) }));
}

// 2. #22 Hikari pickup glow FX (sRGB + bilinear)
await setSettings({ size: 380 });
await setChar('hikari');
await playAction('pickup', 420);
await snap('22_hikari_pickup');

// 3. #20 Hibiki Cheerleader & Hoshino Swimsuit blush close-up
await setChar('hibiki_cheerleader');
await playAction('interact', 2500);
await snap('20_hibiki_blush');

await setChar('hoshino_swimsuit');
await playAction('interact', 1400);
await snap('20_hoshino_blush');

// 4. #21 Hanae original pickup
await setChar('hanae');
await playAction('pickup', 900);
await snap('21_hanae_pickup');

// 5. #19 Manual viewport size + model scale toggle
await setSettings({ viewportManual: true, viewportSize: 520, modelScale: 68 });
await setChar('asuna_uniform');
await playAction('interact', 900);
const winSizeManual = await pet.evaluate(() => ({ w: window.innerWidth, h: window.innerHeight }));
console.log('[#19] Manual viewport window:', JSON.stringify(winSizeManual));
await snap('19_manual_viewport_asuna');
await setSettings({ viewportManual: false, size: 380 });

// 6. #3 Furniture overview card for f19307 (千禧年双人书桌)
const f19307Summary = await panel.evaluate(async () => {
  const st = await window.panel.state();
  const item = st.furnitureCatalog.find((f) => f.id === 'f19307');
  return item ? { id: item.id, name: item.name, hasEmpty: item.hasEmpty, variants: item.variants.map((v) => ({ label: v.label, multi: v.multi, partySize: v.partySize, participants: v.participants.map((p) => p.characterId) })) } : null;
});
console.log('[#3] f19307 catalog:', JSON.stringify(f19307Summary));

// 7. Interactive furniture checks (#5, #6, #8, #9, #10)
await setCharFurniture('megu', 'f6301_0', 1400);
await snap('05_megu_bathtub');

await setCharFurniture('tsurugi_swimsuit', 'f4302_0', 1000);
await snap('06_tsurugi_pool');

await setCharFurniture('michiru_dress', 'f210388_0', 1400);
await snap('09_michiru_ramen');

await setCharFurniture('miyako_swimsuit', 'f210310_0', 1400);
await snap('10_miyako_shower');

await setCharFurniture('kisaki_swimsuit', 'f211308_0', 900);
await snap('08_kisaki_pond_t0');
await new Promise((r) => setTimeout(r, 1600));
await snap('08_kisaki_pond_t1');

// 8. Empty furniture checks (#1, #2, #4, #6, #7, #8, #9, #11, #12, #13, #14, #15, #16)
const emptyShots = [
  ['01_empty_f210376_watermelon', 'f210376', 1200],
  ['02_empty_f1108_wall04', 'f1108', 1000],
  ['04_empty_f1100_coffeetable', 'f1100', 1200],
  ['06_empty_f4302_pool', 'f4302', 900],
  ['07_empty_f203303_window', 'f203303', 700],
  ['08_empty_f211308_pond', 'f211308', 1000],
  ['09_empty_f210388_ramen', 'f210388', 1200],
  ['11_empty_f210372_duckpool', 'f210372', 1000],
  ['12_empty_f210356_noticeboard', 'f210356', 700],
  ['13_empty_f210371_watergun', 'f210371', 700],
  ['14_empty_f13302_sunpool', 'f13302', 900],
  ['15_empty_f4301_minipool', 'f4301', 900],
  ['16_empty_f210394_shipwindow', 'f210394', 900],
];
for (const [label, fid, wait] of emptyShots) {
  await setEmptyFurniture(fid, wait);
  await snap(label);
}

console.log('ERRORS:', errors.length, errors);
await app.close();
if (errors.length > 0) process.exit(1);
