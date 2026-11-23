import { _electron as electron } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, '$1')), '..');
const OUT = path.join(ROOT, 'test-results', 'v0244-smoke');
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

await setSettings({ size: 380, outline: true });

// #1 Miyo blush (interact) & Aoba blush (interact)
await setChar('miyo');
await playAction('interact', 1400);
await snap('01_miyo_blush');

await setChar('aoba');
await playAction('interact', 1400);
await snap('01_aoba_blush');

// #5 Anna click animation glow/bokeh/flares (delay 6.10s / 6.45s -> peak at ~7.2s)
await setChar('anna');
await playAction('interact', 7200);
await snap('05_anna_interact');

// #2 Bathtub f6301: Shigure vs Megu vs Empty
await setCharFurniture('shigure_onsen', 'f6301_0', 1200);
await snap('02_shigure_bath');
await setCharFurniture('megu', 'f6301_0', 1200);
await snap('02_megu_bath');
await setEmptyFurniture('f6301', 1200);
await snap('02_empty_bath');

// #3 & #6 Kisaki fancypond (multi-frame check for zero white flash near rocks!)
await setCharFurniture('kisaki_swimsuit', 'f211308_0', 800);
await snap('03_kisaki_pond_t0');
await new Promise((r) => setTimeout(r, 2000));
await snap('03_kisaki_pond_t1');
await new Promise((r) => setTimeout(r, 2400));
await snap('03_kisaki_pond_t2');
await setEmptyFurniture('f211308', 1000);
await snap('03_empty_pond');

// #6 Shun dioramapool (interactive & empty)
await setCharFurniture('shun_swimsuit', 'f211307_0', 1000);
await snap('06_shun_pool');
await setEmptyFurniture('f211307', 1000);
await snap('06_empty_shun_pool');

// #4 Michiru & empty ramen table official vertical steam
await setCharFurniture('michiru_dress', 'f210388_0', 1200);
await snap('04_michiru_ramen');
await setEmptyFurniture('f210388', 1200);
await snap('04_empty_ramen');

console.log('ERRORS:', errors.length, errors);
await app.close();
if (errors.length > 0) process.exit(1);
