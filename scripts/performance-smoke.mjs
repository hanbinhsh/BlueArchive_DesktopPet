import assert from 'node:assert/strict';
import { mkdtemp, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { _electron as electron } from 'playwright';
import { openTestPanel } from './themed-menu-test-helper.mjs';

const executablePath = path.resolve(process.argv[2]);
const output = process.argv[3];
const profile = await mkdtemp(path.resolve('test-results/performance-profile-'));
await writeFile(path.join(profile, 'settings.json'), JSON.stringify({
  character: 'shigure_onsen', position: { x: -4000, y: 100 }, size: 340,
  allowOffscreen: true, eyeFollow: false, randomIdle: false, roaming: false, fpsLimit: 60,
}));
const env = { ...process.env, BA_TEST_DATA: profile };
delete env.ELECTRON_RUN_AS_NODE;
const start = performance.now();
const app = await electron.launch({ executablePath, env, args: [] });
const errors = [];
const report = {};
try {
  const pet = await app.firstWindow();
  await app.context().setOffline(true);
  pet.on('pageerror', error => errors.push(String(error)));
  pet.on('console', message => { if (message.type() === 'error') errors.push(message.text()); });
  await app.evaluate(({ BrowserWindow, screen }) => {
    const w = BrowserWindow.getAllWindows().find(w => w.webContents.getURL().endsWith('/index.html'));
    w.setFocusable(false);
    w.setBounds({ ...w.getBounds(), x: -4000, y: 100 });
    screen.getCursorScreenPoint = () => ({ x: -100000, y: -100000 });
  });
  await pet.waitForFunction(() => window.petDiagnostics?.frames > 3);
  report.startupMs = performance.now() - start;
  report.version = await app.evaluate(({ app }) => app.getVersion());
  await pet.evaluate(() => { window.petDiagnostics.measureFace = true; });
  const panelStarted = performance.now();
  const panel = await openTestPanel(app, pet);
  report.panelReadyMs = performance.now() - panelStarted;
  const panelSizes = await panel.evaluate(async () => {
    const bytes = value => new TextEncoder().encode(JSON.stringify(value)).length;
    const full = await window.panel.state();
    const update = await window.panelBridge.state();
    return {
      panelStateBytes: bytes(full),
      panelUpdateBytes: bytes(update),
      hasCatalog: full.characters.length > 0 && full.furnitureCatalog.length > 0,
      repeatsCatalog: 'characters' in update || 'furnitureCatalog' in update,
    };
  });
  assert.equal(panelSizes.hasCatalog, true);
  assert.equal(panelSizes.repeatsCatalog, false);
  report.panelStateBytes = panelSizes.panelStateBytes;
  report.panelUpdateBytes = panelSizes.panelUpdateBytes;
  report.thumbnailLoaded = await panel.locator('#roster img').first().evaluate(async img => {
    await img.decode();
    return img.naturalWidth > 0;
  });
  assert.equal(report.thumbnailLoaded, true);
  const sample = async () => {
    const before = await pet.evaluate(() => ({ time: performance.now(), frame: window.petDiagnostics.frames }));
    await pet.waitForTimeout(3000);
    const after = await pet.evaluate(() => ({ time: performance.now(), frame: window.petDiagnostics.frames }));
    return 1000 * (after.frame - before.frame) / (after.time - before.time);
  };
  report.idleFPS = [];
  for (const limit of [20, 30, 60, 90, 0]) {
    await panel.evaluate(fpsLimit => window.panel.command('settings', { fpsLimit }), limit);
    await pet.waitForFunction(n => window.petDiagnostics.fpsLimit === n, limit);
    report.idleFPS.push({ limit, fps: await sample() });
  }
  report.scenes = [];
  for (const [command, id] of [['furniture', 'f6301_0'], ['furniture-empty', 'f6301'], ['furniture', '']]) {
    const then = performance.now();
    await panel.evaluate(([command, id]) => window.panel.command(command, id), [command, id]);
    const action = command === 'furniture-empty' ? `__empty__:${id}` : id || 'idle';
    await pet.waitForFunction(id => window.petDiagnostics.sceneAction === id && !window.petDiagnostics.loading, action, { timeout: 30000 });
    report.scenes.push({ action, readyMs: performance.now() - then, fps: await sample() });
  }
  report.hitTest = await pet.evaluate(() => {
    const move = (x, y) => {
      window.dispatchEvent(new MouseEvent('mousemove', { clientX: x, clientY: y }));
      return window.petDiagnostics.hit;
    };
    let model = false;
    for (let y = .35; y <= .7 && !model; y += .05) {
      for (let x = .4; x <= .6 && !model; x += .025) model = move(innerWidth * x, innerHeight * y);
    }
    return { model, transparentCorner: !move(1, 1) };
  });
  assert.deepEqual(report.hitTest, { model: true, transparentCorner: true });
  report.audioBytes = await pet.evaluate(async () => (await window.pet.audio('SFX_CH0175_Shot_Ready.ogg'))?.byteLength);
  assert.ok(report.audioBytes > 0);
  await panel.evaluate(() => window.panel.command('settings', { fpsLimit: 60 }));
  const reloaded = pet.waitForEvent('load');
  await panel.evaluate(() => window.panel.command('select', 'ibuki_swimsuit'));
  await reloaded;
  await pet.waitForFunction(() => window.petDiagnostics.frames > 3);
  assert.equal(await pet.evaluate(async () => (await window.pet.init()).character.id), 'ibuki_swimsuit');
  await panel.evaluate(() => window.panel.command('furniture', 'f211311_1'));
  await pet.waitForFunction(() => window.petDiagnostics.sceneAction === 'f211311_1' && !window.petDiagnostics.loading);
  report.scenes.push({ action: 'f211311_1', fps: await sample() });
  report.errors = errors;
  assert.deepEqual(errors, []);
  await writeFile(output, JSON.stringify(report, null, 2));
  console.log(report);
} finally {
  await app.close();
}
