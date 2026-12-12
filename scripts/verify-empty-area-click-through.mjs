import assert from 'node:assert/strict';
import {execFile} from 'node:child_process';
import {mkdirSync, mkdtempSync, readFileSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {promisify} from 'node:util';
import {_electron as electron} from 'playwright';
import {openTestPanel} from './themed-menu-test-helper.mjs';

const out = path.resolve('test-results/empty-area-click-through');
mkdirSync(out, {recursive: true});
const profile = mkdtempSync(path.join(out, 'profile-'));
const executablePath = process.env.BA_EXECUTABLE;
const env = {...process.env, BA_TEST_DATA:profile};
delete env.ELECTRON_RUN_AS_NODE;
writeFileSync(path.join(profile, 'settings.json'), JSON.stringify({
  character:'serika', size:280, alwaysOnTop:true, position:{x:200,y:180}, soundEnabled:false,
}));
const app = await electron.launch({executablePath, args:executablePath ? [] : ['.'], env});
const checks = [];
try {
  const pet = await app.firstWindow();
  await pet.waitForFunction(() => window.petDiagnostics?.frames > 5);
  const panel = await openTestPanel(app, pet);
  await app.evaluate(async ({BrowserWindow}) => {
    const desktop = BrowserWindow.getAllWindows().find(w => w.webContents.getURL().endsWith('/index.html'));
    const settings = BrowserWindow.getAllWindows().find(w => w.webContents.getURL().endsWith('/panel.html'));
    const underlay = new BrowserWindow({frame:false, show:false, webPreferences:{backgroundThrottling:false}});
    await underlay.loadURL('data:text/html,' + encodeURIComponent(
      '<body style="background:#cdf; margin:0;height:100vh"><script>window.clicks=0;addEventListener("click",()=>clicks++);</script>',
    ));
    globalThis.hitTestWindows = {desktop, settings, underlay};
  });
  const nativeInput = promisify(execFile);
  async function clickAt(x,y,target, expectedClicks) {
    const {point, hwnd} = await app.evaluate(({screen}, {x,y,target}) => {
      const {desktop, settings, underlay} = globalThis.hitTestWindows;
      settings.hide();
      const bounds = desktop.getBounds();
      underlay.setBounds(bounds);
      underlay.show();
      desktop.showInactive();
      const point = screen.dipToScreenPoint({x:bounds.x+x,y:bounds.y+y});
      return {point, hwnd:globalThis.hitTestWindows[target].getNativeWindowHandle().readBigUInt64LE().toString()};
    }, {x,y,target});
    const file = path.join(profile, 'input.json');
    writeFileSync(file, JSON.stringify([
      {type:'move', ...point}, {type:'wait', ms:350},
      {type:'down', expectedWindow:hwnd}, {type:'wait', ms:60},
      {type:'up'}, {type:'wait', ms:120},
    ]));
    await nativeInput('powershell.exe', [
      '-NoProfile','-ExecutionPolicy','Bypass','-File',path.resolve('scripts/native-input.ps1'),'-ActionsFile',file,
    ], {windowsHide:true});
    const clicks = await app.evaluate(() => globalThis.hitTestWindows.underlay.webContents.executeJavaScript('window.clicks'));
    assert.equal(clicks, expectedClicks);
  }

  await clickAt(20,20,'underlay',1);
  checks.push('Blank area of the character window passes the native click to the lower window');
  await clickAt(210,180,'desktop',1);
  await pet.waitForFunction(() => window.petDiagnostics.action === 'interact');
  checks.push('Clicking the character still plays its interaction');

  const baseline = process.argv.includes('--baseline');
  const toggle = panel.locator('#emptyAreaClickThrough');
  if (!baseline) {
    await app.evaluate(() => globalThis.hitTestWindows.settings.show());
    await panel.locator('[data-page="appearance"]').click();
    assert.ok(await toggle.isChecked());
    await toggle.uncheck();
    await pet.waitForFunction(async () => !(await window.pet.init()).settings.emptyAreaClickThrough);
    await clickAt(20,20,'desktop',1);
    assert.equal(JSON.parse(readFileSync(path.join(profile,'settings.json'),'utf8')).emptyAreaClickThrough, false);
    checks.push('Turning the checkbox off captures a blank-area click and persists the choice');
    await app.evaluate(() => globalThis.hitTestWindows.settings.show());
    await toggle.check();
    await pet.waitForFunction(async () => (await window.pet.init()).settings.emptyAreaClickThrough);
  }

  const emptyRoom = {id:'hit-test',name:'Hit test',width:8,depth:6,open:true,openFloor:false,
    floor:'',wall:'',background:'',snap:false,items:[],mode:'fixed',visitors:[]};
  await panel.evaluate(layout => window.panel.command('cafe-preview',layout), emptyRoom);
  await pet.waitForURL('**/cafe-desktop.html');
  await pet.waitForFunction(() => window.petDiagnostics?.frames > 5);
  await clickAt(20,20,'underlay',2);
  checks.push('Blank area of the cafe window passes the native click through');

  await panel.evaluate(layout => window.panel.command('cafe-preview',{
    ...layout, multiCast:[{actor:'serika',action:'idle',x:0,z:0,yaw:0}],
  }), emptyRoom);
  await pet.waitForFunction(() => window.petDiagnostics?.multiCastLoaded === 1 && window.petDiagnostics.pending === 0);
  const gap = await pet.evaluate(() => {
    const pixelsPerMeter = innerHeight / (2 * window.petDiagnostics.cameraHalfExtent);
    return [Math.round(innerWidth / 2 + .37 * pixelsPerMeter), Math.round(innerHeight / 2 - .40 * pixelsPerMeter)];
  });
  await clickAt(...gap,'underlay',3);
  checks.push('Transparent space inside the former multi-action hit box passes the native click through');
} finally {
  console.log(checks.join('\n'));
  writeFileSync(path.join(out,process.argv.includes('--baseline')?'before.json':'verified.json'),JSON.stringify(checks,null,2));
  await app.close();
}
