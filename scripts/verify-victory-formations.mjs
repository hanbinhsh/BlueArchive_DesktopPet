import assert from 'node:assert/strict';
import {mkdirSync, mkdtempSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {_electron as electron} from 'playwright';
import {openTestPanel} from './themed-menu-test-helper.mjs';

const [, , run = 'result', ...requested] = process.argv;
const out = path.resolve('test-results/victory-formations-20261211', run);
mkdirSync(out, {recursive: true});
const profile = mkdtempSync(path.join(out, 'profile-'));
writeFileSync(path.join(profile, 'settings.json'), JSON.stringify({
  character: 'reisa_magical', size: 330, soundEnabled: false, eyeFollow: false,
  position: {x: 50, y: 80}, allowOffscreen: true,
}));
const env = {...process.env, BA_TEST_DATA: profile};
delete env.ELECTRON_RUN_AS_NODE;
const executablePath = process.env.BA_EXECUTABLE;
const app = await electron.launch({executablePath, args: executablePath ? [] : ['.'], env});
try {
  const pet = await app.firstWindow();
  const errors = [];
  pet.on('pageerror', error => errors.push(error.message));
  await pet.context().setOffline(true);
  const panel = await openTestPanel(app, pet);
  await panel.locator('[data-page="multi-actions"]').click();
  const cards = panel.locator('[data-multi-preset]');
  await cards.first().waitFor();
  const ids = await cards.evaluateAll(nodes => nodes.map(n => n.dataset.multiPreset));
  const results = [];
  for (const id of requested.length ? requested : ids) {
    assert.ok(ids.includes(id), id);
    const card = panel.locator(`[data-multi-preset="${id}"]`);
    const title = await card.locator('strong').textContent();
    await card.locator('button').click();
    await pet.waitForURL('**/cafe-desktop.html');
    await pet.waitForFunction(async title => {
      const diag = window.petDiagnostics;
      if (!diag?.multiCastLoaded || diag.pending || !diag.multiPhases.every(p => p === 'start')) return false;
      const {layout} = await window.pet.cafeInit();
      return layout.name === title && diag.multiCastLoaded === layout.multiCast?.length;
    }, title, {timeout: 60000});
    const cast = await pet.evaluate(async () => (await window.pet.cafeInit()).layout.multiCast);
    const count = cast.length;
    const firstFrame = await pet.evaluate(() => window.petDiagnostics.frames);
    await pet.waitForFunction(frames => window.petDiagnostics.frames >= frames + 2, firstFrame);
    await pet.screenshot({path: path.join(out, id + '-start.png'), omitBackground: true});
    await pet.waitForFunction(n => window.petDiagnostics?.multiPhases.filter(p => p === 'end').length === n,
      count, {timeout: 60000});
    await pet.screenshot({path: path.join(out, id + '-end.png'), omitBackground: true});
    results.push({id, cast});
    console.log(id, count);
  }
  assert.deepEqual(errors, []);
  writeFileSync(path.join(out, 'formations.json'), JSON.stringify(results, null, 2));
} finally {
  await app.close();
}
