import assert from 'node:assert/strict';
import {mkdirSync, mkdtempSync, readFileSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {_electron as electron} from 'playwright';
import {openTestPanel} from './themed-menu-test-helper.mjs';

const out = path.resolve('test-results/prop-transparency-20261211');
mkdirSync(out, {recursive: true});
const profile = mkdtempSync(path.join(out, 'profile-'));
writeFileSync(path.join(profile, 'settings.json'), JSON.stringify({
  character: 'hoshino_swimsuit', size: 360, eyeFollow: false, soundEnabled: false,
  position: {x: 100, y: 90},
}));
const env = {...process.env, BA_TEST_DATA: profile};
delete env.ELECTRON_RUN_AS_NODE;
const executablePath = process.env.BA_EXECUTABLE;
const app = await electron.launch({executablePath, args: executablePath ? [] : ['.'], env});
try {
  const pet = await app.firstWindow();
  await pet.context().setOffline(true);
  const panel = await openTestPanel(app, pet);
  await pet.waitForFunction(() => window.petDiagnostics?.frames > 10);
  await panel.evaluate(() => window.panel.command('action', 'pickup'));
  await pet.waitForFunction(() => window.petDiagnostics?.sceneAction === 'pickup');
  await pet.evaluate(() => {window.petDiagnostics.freezeTime = 0.85;});
  for (const [label, yaw] of [['front', 0], ['side', 0.8], ['back', Math.PI]]) {
    await panel.evaluate(y => window.panel.command('settings', {yaw:y}), yaw);
    await pet.waitForFunction(y => Math.abs(Math.cos(window.petDiagnostics.orientation[1]) - Math.cos(y)) < .01, yaw);
    await pet.screenshot({path:path.join(out, `hoshino-${process.argv[2] || 'result'}-${label}.png`), omitBackground:true});
  }
  assert.equal(await pet.evaluate(() => window.petDiagnostics.error), null);
  if (process.argv.includes('--audit-scenes')) {
    await pet.evaluate(() => {delete window.petDiagnostics.freezeTime;});
    const audit = JSON.parse(readFileSync(path.join(out, 'applied.json'), 'utf8'));
    const files = new Set(audit.changes.map(row => row.path));
    for (const cid of ['hoshino_swimsuit', 'aris_battle', 'aris_battle_carrier', 'izuna']) {
      const character = JSON.parse(readFileSync(`characters/${cid}/character.json`, 'utf8'));
      for (const model of [character.model, ...(character.furniture || []).map(item => item.model)]) {
        files.add(`characters/${cid}/${model}`);
      }
    }
    const scenes = Array.from(files, file => {
      const [,cid,model] = file.split('/');
      const character = JSON.parse(readFileSync(`characters/${cid}/character.json`, 'utf8'));
      const item = character.furniture?.find(f => f.model === model);
      if (!item) assert.equal(model, character.model);
      return {file, cid, model, item, clip: item?.clip || character.animations.idle};
    });
    // Selecting the active costume leaves its furniture open. Load each base model first.
    scenes.sort((a,b) => a.cid.localeCompare(b.cid) || Number(!!a.item) - Number(!!b.item));
    const checked = [];
    for (const {file,cid,model,item,clip} of scenes) {
      if (item) {
        await panel.evaluate(arg => window.panel.command('furniture-open', arg), {characterId:cid, furnitureId:item.id});
      } else {
        await panel.evaluate(id => window.panel.command('select', id), cid);
      }
      await pet.waitForFunction(({model,clip}) => {
        const d = window.petDiagnostics;
        return d?.error || (!d?.loading && d?.sceneKey === model && d.animations?.includes(clip) && d.actionTime > 0);
      }, {model,clip}, {timeout:30000}).catch(async err => {
        const actual = await pet.evaluate(() => {
          const d = window.petDiagnostics || {};
          return {model:d.sceneKey, action:d.sceneAction, clips:d.animations?.slice(0,3), time:d.actionTime, error:d.error};
        });
        throw new Error(`${file}: expected ${clip}, observed ${JSON.stringify(actual)}`, {cause:err});
      });
      assert.equal(await pet.evaluate(() => window.petDiagnostics.error), null, file);
      checked.push(file);
      if (checked.length % 20 === 0) console.log(`Loaded ${checked.length}/${scenes.length}`);
    }
    writeFileSync(path.join(out, 'offline-scenes.json'), JSON.stringify(checked, null, 2));
    console.log('Offline scenes loaded and animated:', checked.length);
  }
} finally {
  await app.close();
}
