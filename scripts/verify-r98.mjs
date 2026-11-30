import { openTestPanel } from './themed-menu-test-helper.mjs';
import { _electron as electron } from 'playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import path from 'node:path';

const outDir = 'C:/Users/ASUS/.gemini/antigravity/brain/f7f45bc6-8464-4b93-a7b9-71cf8d871669/scratch';
const profile = path.resolve('test-results/verify-r98-profile');
mkdirSync(profile, { recursive: true });
mkdirSync(outDir, { recursive: true });

writeFileSync(
  path.join(profile, 'settings.json'),
  JSON.stringify({
    character: 'manami',
    size: 360,
    position: { x: 450, y: 180 },
    eyeFollow: false,
    allowOffscreen: true,
    outline: false,
    outlineWidth: 38,
    soundEnabled: false,
  })
);

const env = { ...process.env, BA_TEST_DATA: profile };
delete env.ELECTRON_RUN_AS_NODE;

const app = await electron.launch({ args: ['.'], env });
try {
  const page = await app.firstWindow();
  const panel = await openTestPanel(app, page);
  await app.evaluate(({ screen, BrowserWindow }) => {
    screen.getCursorScreenPoint = () => ({ x: -100000, y: -100000 });
    const w = BrowserWindow.getAllWindows().find(w => w.webContents.getURL().endsWith('/index.html'));
    w.setFocusable(false);
    w.setBounds({ ...w.getBounds(), x: -4000, y: 180 });
  });

  async function selectChar(id) {
    const l = page.waitForEvent('load');
    await panel.evaluate(c => window.panel.command('select', c), id);
    await l;
    await page.waitForFunction(() => window.petDiagnostics?.frames > 10 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  }

  async function saveThumbnail(charId) {
    const thumb = await page.evaluate(() => {
      const original = document.querySelector('#pet');
      const scratch = document.createElement('canvas');
      scratch.width = original.width;
      scratch.height = original.height;
      const context = scratch.getContext('2d');
      context.drawImage(original, 0, 0);
      const pixels = context.getImageData(0, 0, scratch.width, scratch.height).data;
      let left = scratch.width, top = scratch.height, right = -1, bottom = -1;
      for (let y = 0; y < scratch.height; y++)
        for (let x = 0; x < scratch.width; x++)
          if (pixels[(y * scratch.width + x) * 4 + 3] > 16) {
            left = Math.min(left, x); top = Math.min(top, y);
            right = Math.max(right, x); bottom = Math.max(bottom, y);
          }
      if (right < left) throw Error('Empty render');
      const target = document.createElement('canvas');
      target.width = 240; target.height = 280;
      const w = right - left + 1, h = bottom - top + 1, scale = Math.min(220 / w, 260 / h);
      target.getContext('2d').drawImage(scratch, left, top, w, h, (240 - w * scale) / 2, (280 - h * scale) / 2, w * scale, h * scale);
      return target.toDataURL();
    });
    const outPath = path.resolve('characters', charId, 'thumbnail.png');
    writeFileSync(outPath, Buffer.from(thumb.split(',')[1], 'base64'));
    console.log('Saved thumbnail:', outPath);
  }

  // 1. Generate clean thumbnails for manami, urara, asuka (outline: false)
  await page.waitForFunction(() => window.petDiagnostics?.frames > 10 && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await saveThumbnail('manami');
  await selectChar('urara');
  await saveThumbnail('urara');
  await selectChar('asuka');
  await saveThumbnail('asuka');

  // 2. Enable outline and capture character + interactive furniture verification screenshots
  await panel.evaluate(() => window.panel.command('settings', { outline: true, outlineWidth: 38 }));
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(outDir, 'verify_asuka_idle.png'), omitBackground: false });

  await selectChar('manami');
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(outDir, 'verify_manami_idle.png'), omitBackground: false });
  await panel.evaluate(() => window.panel.command('furniture', 'f211323_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f211323_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.evaluate(() => { window.petDiagnostics.freezeTime = 1.8; });
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(outDir, 'verify_manami_f211323_t18.png'), omitBackground: false });
  await page.evaluate(() => { window.petDiagnostics.freezeTime = 13.0; });
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(outDir, 'verify_manami_f211323_t130.png'), omitBackground: false });
  await page.evaluate(() => { delete window.petDiagnostics.freezeTime; });

  await selectChar('urara');
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(outDir, 'verify_urara_idle.png'), omitBackground: false });
  await panel.evaluate(() => window.panel.command('furniture', 'f211324_0'));
  await page.waitForFunction(() => window.petDiagnostics?.sceneKey === 'f211324_0.glb' && !window.petDiagnostics.loading, null, { timeout: 25000 });
  await page.evaluate(() => { window.petDiagnostics.freezeTime = 5.0; });
  await page.waitForTimeout(250);
  await page.screenshot({ path: path.join(outDir, 'verify_urara_f211324_t50.png'), omitBackground: false });
  await page.evaluate(() => { delete window.petDiagnostics.freezeTime; });

  // 3. Capture standalone empty furniture renders (all 4!)
  for (const fid of ['f211322', 'f211323', 'f211324', 'fevent098_blanketset']) {
    await panel.evaluate(id => window.panel.command('furniture-empty', id), fid);
    await page.waitForFunction(id => window.petDiagnostics?.sceneKey?.includes(`${id}.glb`) && !window.petDiagnostics.loading, fid, { timeout: 25000 });
    await page.waitForTimeout(250);
    await page.screenshot({ path: path.join(outDir, `verify_empty_${fid}.png`), omitBackground: false });
    console.log('Captured empty furniture:', fid);
  }
  console.log('ALL VERIFICATION SCREENSHOTS & THUMBNAILS COMPLETE!');
} finally {
  await app.close();
}
