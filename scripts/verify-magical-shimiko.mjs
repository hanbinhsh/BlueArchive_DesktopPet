import assert from 'node:assert/strict';
import {mkdirSync, mkdtempSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {_electron as electron} from 'playwright';
import {openTestPanel} from './themed-menu-test-helper.mjs';

const out = path.resolve('test-results/shimiko-20261209');
mkdirSync(out, {recursive: true});
const profile = mkdtempSync(path.join(out, 'profile-'));
writeFileSync(path.join(profile, 'settings.json'), JSON.stringify({
  character: 'shimiko_magical', size: 365, eyeFollow: false, soundEnabled: false,
  position: {x: 100, y: 90}, allowOffscreen: true,
}));
const env = {...process.env, BA_TEST_DATA: profile};
delete env.ELECTRON_RUN_AS_NODE;
const executablePath = process.env.BA_EXECUTABLE;
const app = await electron.launch({executablePath, args: executablePath ? [] : ['.'], env});
try {
  const pet = await app.firstWindow();
  const errors = [];
  pet.on('pageerror', err => errors.push(err.message));
  await pet.context().setOffline(true);
  const panel = await openTestPanel(app, pet);
  await app.evaluate(({screen}) => { screen.getCursorScreenPoint = () => ({x: -5000, y: -5000}); });
  await pet.waitForFunction(() => window.petDiagnostics?.frames > 10 && !window.petDiagnostics.error);
  await pet.screenshot({path:path.join(out, 'idle.png'), omitBackground:true});
  if (!executablePath) {
    const png = await pet.evaluate(() => {
      const image = document.querySelector('#pet');
      const source = document.createElement('canvas');
      source.width = image.width;
      source.height = image.height;
      const ctx = source.getContext('2d');
      ctx.drawImage(image,0,0);
      const pixels = ctx.getImageData(0,0,source.width,source.height).data;
      let left=source.width, top=source.height, right=-1, bottom=-1;
      for(let y=0;y<source.height;y++) for(let x=0;x<source.width;x++) {
        if(pixels[4*(y*source.width+x)+3]<32) continue;
        left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y);
      }
      if(right<=left || bottom<=top) throw Error('Empty thumbnail');
      const target = document.createElement('canvas');
      target.width=240; target.height=280;
      const w=right-left+1, h=bottom-top+1, scale=Math.min(220/w,260/h);
      target.getContext('2d').drawImage(source,left,top,w,h,(240-w*scale)/2,(280-h*scale)/2,w*scale,h*scale);
      return target.toDataURL('image/png').split(',')[1];
    });
    writeFileSync('characters/shimiko_magical/thumbnail.png',Buffer.from(png,'base64'));
  }
  for (const id of ['interact', 'pickup']) {
    await panel.evaluate(action => window.panel.command('action', action), id);
    await pet.waitForFunction(action => window.petDiagnostics?.sceneAction === action &&
      window.petDiagnostics.actionTime > 0, id);
  }
  await panel.evaluate(() => window.panel.command('furniture','fevent098_blanketset_0'));
  await pet.waitForFunction(() => window.petDiagnostics?.sceneKey==='f211325_0.glb' && !window.petDiagnostics.loading);
  for (const time of [2,9,16]) {
    await pet.evaluate(t => { window.petDiagnostics.freezeTime=t; },time);
    await pet.waitForTimeout(200);
    await pet.screenshot({path:path.join(out,`bedding-${time}.png`),omitBackground:true});
  }
  await panel.evaluate(() => window.panel.command('furniture-empty','fevent098_blanketset'));
  await pet.waitForFunction(() => window.petDiagnostics?.sceneKey?.includes('fevent098_blanketset.glb'));
  await panel.locator('[data-page="multi-actions"]').click();
  for(const [id,actors] of [['magical-trio',3],['magical-duo',2]]) {
    await panel.locator(`[data-multi-preset="${id}"] button`).click();
    await pet.waitForURL('**/cafe-desktop.html');
    await pet.waitForFunction(n => window.petDiagnostics?.multiCastLoaded===n && window.petDiagnostics.pending===0,actors,{timeout:60000});
    if (id === 'magical-trio') {
      assert.deepEqual(await pet.evaluate(() => window.petDiagnostics.multiPhases), ['start','start','start']);
      await pet.screenshot({path:path.join(out,'magical-trio-start.png'),omitBackground:true});
    }
    await pet.waitForFunction(n => window.petDiagnostics?.multiPhases?.filter(p=>p==='end').length===n,actors,{timeout:60000});
    await pet.screenshot({path:path.join(out,id+'.png'),omitBackground:true});
    assert.equal(await pet.evaluate(() => window.petDiagnostics.multiCastCount), actors);
  }
  assert.deepEqual(errors,[]);
  console.log('Offline costume, occupied and empty bedding, trio and original duo passed.');
} finally {
  await app.close();
}
