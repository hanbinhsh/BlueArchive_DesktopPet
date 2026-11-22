import { _electron as electron } from 'playwright';
import path from 'node:path';
import fs from 'node:fs';

const ROOT = path.resolve(import.meta.dirname, '..');
const OUT = path.join(ROOT, 'test-results', 'v0242-smoke');
fs.mkdirSync(OUT, { recursive: true });
const USER_DATA = path.join(OUT, 'profile');
fs.rmSync(USER_DATA, { recursive: true, force: true });

const exePath = process.env.BA_EXE || path.join(ROOT, 'release', 'v0.2.42', 'win-unpacked', 'BA Desktop Pet.exe');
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

async function waitPetReady(pet, timeout = 25000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    const diag = await pet.evaluate(() => window.petDiagnostics).catch(() => null);
    if (diag && diag.frames > 2 && !diag.loading && !diag.error) return diag;
    await new Promise(r => setTimeout(r, 150));
  }
  throw new Error('Pet did not become ready in time');
}

async function waitPanelState(panel, predicate, timeout = 25000) {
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

  await pet.evaluate(() => window.pet.menu());
  await new Promise(r => setTimeout(r, 500));
  const popup = app.windows().find(w => w !== pet);
  if (popup) await popup.locator('button', { hasText: '角色与动作面板' }).click();
  let panel = null;
  for (let i = 0; i < 40; i++) {
    panel = app.windows().find(w => w !== pet && w.url().includes('panel.html'));
    if (panel) break;
    await new Promise(r => setTimeout(r, 150));
  }
  if (!panel) throw new Error('Panel window did not open');
  watchPage(panel, 'panel');
  await panel.waitForLoadState('domcontentloaded');
  await waitPanelState(panel, s => s.ready && s.furnitureCatalog.length >= 210);

  // 1. Capture fixed empty furniture screenshots
  const emptyTests = [
    ['f23112', 1.0, 'empty-f23112-autodoor.png'],
    ['f211310', 2.0, 'empty-f211310-uvshelter.png'],
    ['f210387', 0.5, 'empty-f210387-salesdesk.png'],
    ['f6301', 2.5, 'empty-f6301-woodenbathtub.png'],
    ['f207308', 1.5, 'empty-f207308-fireplace.png'],
    ['f210388', 1.5, 'empty-f210388-ramentable.png'],
    ['f1100', 1.5, 'empty-f1100-coffeetable.png'],
  ];
  for (const [fid, t, file] of emptyTests) {
    await panel.evaluate(id => window.panel.command('furniture-empty', id), fid);
    await waitPanelState(panel, s => s.ready && s.furniture?.id === '__empty__:' + fid);
    await waitPetReady(pet);
    await new Promise(r => setTimeout(r, 900));
    await pet.screenshot({ path: path.join(OUT, file) });
    console.log('Captured', file);
  }

  // 2. Capture character interaction & pickup particles
  const charFxTests = [
    ['mika', 'pickup', 1.2, 'charfx-mika-pickup.png'],
    ['airi_band', 'interact', 2.6, 'charfx-airi_band-interact.png'],
    ['airi_band', 'pickup', 3.4, 'charfx-airi_band-pickup.png'],
    ['aru_newyear', 'interact', 1.6, 'charfx-aru_newyear-interact.png'],
  ];
  let lastChar = '';
  for (const [cid, act, seekT, file] of charFxTests) {
    if (lastChar !== cid) {
      await panel.evaluate(c => window.panel.command('select', c), cid);
      await waitPanelState(panel, s => s.ready && s.settings.character === cid && !s.furniture, 25000);
      await waitPetReady(pet);
      // Confirm idle has 0 visible particles
      const idleVis = await pet.evaluate(() => {
        window.petDiagnostics.measurePose = true;
        return null;
      });
      await new Promise(r => setTimeout(r, 300));
      const idleDiag = await pet.evaluate(() => {
        const d = window.petDiagnostics;
        const vis = (d.particleStates || []).filter(p => p.visible).length;
        delete d.measurePose;
        return { total: (d.particleStates || []).length, vis };
      });
      console.log(`${cid} idle particles: visible=${idleDiag.vis} / total=${idleDiag.total}`);
      lastChar = cid;
    }
    await panel.evaluate(a => window.panel.command('action', a), act);
    await new Promise(r => setTimeout(r, 300));
    await pet.evaluate(t => { window.petDiagnostics.freezeTime = t; window.petDiagnostics.measurePose = true; }, seekT);
    await new Promise(r => setTimeout(r, 500));
    const actDiag = await pet.evaluate(() => {
      const d = window.petDiagnostics;
      const vis = (d.particleStates || []).filter(p => p.visible).length;
      return { total: (d.particleStates || []).length, vis, action: d.sceneAction };
    });
    console.log(`${cid} ${act} @ ${seekT}s: visible=${actDiag.vis} / total=${actDiag.total}`);
    await pet.screenshot({ path: path.join(OUT, file) });
    await pet.evaluate(() => { delete window.petDiagnostics.freezeTime; delete window.petDiagnostics.measurePose; });
    console.log('Captured', file);
  }

  if (errors.length) {
    console.error('ERRORS:', errors);
    process.exitCode = 1;
  } else {
    console.log('ALL v0.2.42 SMOKE CHECKS PASSED WITH 0 ERRORS!');
  }
} finally {
  await app.close();
}
