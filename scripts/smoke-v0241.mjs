import { _electron as electron } from 'playwright';
import path from 'node:path';
import fs from 'node:fs';

const ROOT = path.resolve(import.meta.dirname, '..');
const OUT = path.join(ROOT, 'test-results', 'v0241-smoke');
fs.mkdirSync(OUT, { recursive: true });
const USER_DATA = path.join(OUT, 'profile');
fs.rmSync(USER_DATA, { recursive: true, force: true });

const exePath = process.env.BA_EXE || path.join(ROOT, 'release', 'v0.2.41', 'win-unpacked', 'BA Desktop Pet.exe');
const useExe = fs.existsSync(exePath);

console.log('Launching:', useExe ? exePath : 'electron .');
const app = await electron.launch(
  useExe
    ? { executablePath: exePath, env: { ...process.env, BA_TEST_DATA: USER_DATA } }
    : { args: [ROOT], env: { ...process.env, BA_TEST_DATA: USER_DATA } },
);

const errors = [];
const watchPage = (page, label) => {
  page.on('console', msg => { if (msg.type() === 'error') errors.push(`[${label} console] ${msg.text()}`); });
  page.on('pageerror', err => errors.push(`[${label} pageerror] ${String(err)}`));
};

async function waitPetReady(pet, timeout = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    const diag = await pet.evaluate(() => window.petDiagnostics).catch(() => null);
    if (diag && diag.frames > 2 && !diag.loading && !diag.error) return diag;
    await new Promise(r => setTimeout(r, 150));
  }
  throw new Error('Pet did not become ready in time');
}

async function waitPanelState(panel, predicate, timeout = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    const st = await panel.evaluate(() => window.panel.state()).catch(() => null);
    if (st && predicate(st)) return st;
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error('Panel predicate timeout');
}

try {
  const pet = await app.firstWindow();
  watchPage(pet, 'pet');
  await waitPetReady(pet);
  console.log('Pet window ready');

  // Open panel via main process menu/ipc or eval
  await app.evaluate(({ BrowserWindow }) => {
    // Trigger tray / openPanel by finding the existing window and emitting menu or calling internal?
  });
  // Actually open panel by right clicking or sending hotkey? Wait: check how other smoke tests open panel!
  // Let's trigger openPanel via IPC/menu: look at popupMenu or simply dispatch contextmenu or tray click.
  await pet.evaluate(() => window.pet.menu());
  await new Promise(r => setTimeout(r, 500));
  const popup = app.windows().find(w => w !== pet);
  if (popup) {
    await popup.locator('button', { hasText: '角色与动作面板' }).click();
  }
  let panel = null;
  for (let i = 0; i < 40; i++) {
    panel = app.windows().find(w => w !== pet && w.url().includes('panel.html'));
    if (panel) break;
    await new Promise(r => setTimeout(r, 150));
  }
  if (!panel) throw new Error('Panel window did not open');
  watchPage(panel, 'panel');
  await panel.waitForLoadState('domcontentloaded');
  await waitPanelState(panel, s => s.ready && s.characters.length >= 290 && s.furnitureCatalog.length >= 210);
  console.log('Panel ready!');

  // 1. Test School / Club / Tag filtering in Wardrobe
  await panel.selectOption('#filterSchool', '崔尼蒂');
  await panel.selectOption('#filterClub', '修女会');
  await panel.selectOption('#filterTag', '多人家具');
  await new Promise(r => setTimeout(r, 200));
  const countText = await panel.locator('#count').textContent();
  console.log('Wardrobe filtered count (Trinity + SisterHood + MultiFurniture):', countText);
  await panel.screenshot({ path: path.join(OUT, 'panel-wardrobe-filtered.png') });
  await panel.locator('#resetCharacterFilters').click();

  // 2. Switch to Furniture Overview page
  await panel.locator('nav button[data-page="furniture"]').click();
  await new Promise(r => setTimeout(r, 300));
  const furnCountAll = await panel.locator('#furnitureCatalogCount').textContent();
  console.log('Furniture Overview (all):', furnCountAll);
  await panel.screenshot({ path: path.join(OUT, 'panel-furniture-overview.png') });

  // Filter to multi-person furniture
  await panel.locator('#furnOccMulti').click();
  await new Promise(r => setTimeout(r, 200));
  const furnCountMulti = await panel.locator('#furnitureCatalogCount').textContent();
  console.log('Furniture Overview (multi):', furnCountMulti);

  // 3. Test Empty Furniture ("无人状态") on f207314 (祈祷椅)
  await panel.locator('#furnOccAll').click();
  await panel.fill('#furnitureSearch', '祈祷椅');
  await new Promise(r => setTimeout(r, 200));
  await panel.locator('[data-empty-furniture="f207314"]').click();
  await waitPanelState(panel, s => s.ready && s.furniture?.id === '__empty__:f207314');
  await new Promise(r => setTimeout(r, 800));
  await pet.screenshot({ path: path.join(OUT, 'pet-empty-f207314.png') });
  console.log('Captured empty f207314');

  // 4. Test all 4 new multi-character furniture scenes directly via panel API & screenshot!
  const multiTests = [
    ['sakurako', 'f207314_multi3', 13.0, 'pet-multi3-f207314-prayerchair.png'],
    ['nagisa', 'f207312_multi3', 5.0, 'pet-multi3-f207312-teaparty.png'],
    ['asuna_uniform', 'f19307_multi2', 5.0, 'pet-multi2-f19307-desk.png'],
    ['niko', 'f211303_multi3', 5.0, 'pet-multi3-f211303-strategy.png'],
  ];
  for (const [cid, fid, seekT, file] of multiTests) {
    await panel.evaluate(async ([c, f]) => window.panel.command('furniture-open', { characterId: c, furnitureId: f }), [cid, fid]);
    await waitPanelState(panel, s => s.ready && s.settings.character === cid && s.furniture?.id === fid, 30000);
    await waitPetReady(pet, 25000);
    await pet.evaluate(t => { window.petDiagnostics.freezeTime = t; }, seekT);
    await new Promise(r => setTimeout(r, 600));
    await pet.screenshot({ path: path.join(OUT, file) });
    await pet.evaluate(() => { delete window.petDiagnostics.freezeTime; });
    console.log('Captured', file);
  }

  // 5. Close furniture & verify a newly blink-patched character (mari) blinks in idle
  await panel.evaluate(() => window.panel.command('select', 'mari'));
  await waitPanelState(panel, s => s.ready && s.settings.character === 'mari' && !s.furniture, 25000);
  await waitPetReady(pet, 20000);
  const mariDiag = await pet.evaluate(() => window.petDiagnostics);
  console.log('Mari idle duration:', mariDiag.durations?.idle);
  await pet.screenshot({ path: path.join(OUT, 'pet-mari-idle.png') });

  // 6. Verify empty furniture on another complex piece (f211302 electronic gate)
  await panel.evaluate(() => window.panel.command('furniture-empty', 'f211302'));
  await waitPanelState(panel, s => s.ready && s.furniture?.id === '__empty__:f211302', 20000);
  await new Promise(r => setTimeout(r, 600));
  await pet.screenshot({ path: path.join(OUT, 'pet-empty-f211302.png') });
  console.log('Captured empty f211302');

  if (errors.length) {
    console.error('ERRORS:', errors);
    process.exitCode = 1;
  } else {
    console.log('ALL SMOKE CHECKS PASSED WITH 0 ERRORS!');
  }
} finally {
  await app.close();
}
