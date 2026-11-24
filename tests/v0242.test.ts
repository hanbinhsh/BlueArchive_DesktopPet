import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { validateCharacter, type Character } from '../src/shared';
import type { EmptyFurnitureRecord } from '../src/catalog';

const ROOT = path.resolve(__dirname, '..');

function readGlbJson(filePath: string) {
  const bytes = readFileSync(filePath);
  assert.equal(bytes.toString('ascii', 0, 4), 'glTF', `${filePath} must be valid GLB`);
  assert.equal(bytes.readUInt32LE(4), 2);
  assert.equal(bytes.readUInt32LE(8), bytes.length);
  const jsonLen = bytes.readUInt32LE(12);
  return JSON.parse(bytes.subarray(20, 20 + jsonLen).toString('utf8'));
}

test('v0.2.42: empty furniture models have official Object_Idle animations, path-accurate visibility, and idle FX', () => {
  const catalog: EmptyFurnitureRecord[] = JSON.parse(
    readFileSync(path.join(ROOT, 'furniture', 'catalog.json'), 'utf8'),
  );
  assert.ok(catalog.length >= 1061, `expected the r97 catalog, got ${catalog.length} furniture entries`);
  assert.equal(new Set(catalog.map(entry => entry.id)).size, catalog.length);

  let animatedCount = 0;
  let fxFurnitureCount = 0;
  for (const entry of catalog) {
    const glb = readGlbJson(path.join(ROOT, 'furniture', 'models', entry.model));
    const idle = glb.animations.find((a: any) => a.name === 'idle');
    assert.ok(idle, `${entry.id} missing idle clip`);
    assert.ok(idle.channels.length, `${entry.id} idle has no channels`);
    assert.ok(glb.meshes.length && glb.images.length, `${entry.id} missing geometry or textures`);
    assert.ok([...glb.images, ...glb.buffers].every((asset: { uri?: string }) => !asset.uri), `${entry.id} includes external assets`);
    if (idle.channels.length > 1) animatedCount++;
    const fxNodes = (glb.nodes || []).filter((n: any) => n.extras?.BA_cafeParticle);
    if (fxNodes.length > 0) fxFurnitureCount++;
  }
  assert.ok(animatedCount >= 195, `expected >= 195 animated empty furniture, got ${animatedCount}`);
  assert.ok(fxFurnitureCount >= 30, `expected >= 30 empty furniture with idle FX, got ${fxFurnitureCount}`);

  // Specific user-reported empty furniture regressions
  for (const [id, minChannels] of [
    ['f23112', 10], // 自动门样式1
    ['f211310', 50], // 紫外线避难所
    ['f210387', 80], // 销售桌
    ['f6301', 30], // 柏木治愈套装浴缸
    ['f207308', 30], // 温暖的圣诞壁炉
    ['f210388', 50], // 拉面桌
    ['f1100', 10], // 白色咖啡桌
  ] as const) {
    const glb = readGlbJson(path.join(ROOT, 'furniture', 'models', `${id}.glb`));
    const ch = glb.animations[0].channels.length;
    assert.ok(ch >= minChannels, `${id}: expected >= ${minChannels} Object_Idle channels, got ${ch}`);
  }

  // f6301 wooden bathtub: active idle waterfall/foam/steam visible, inactive _Play hidden, duck ripples attached
  const tub = readGlbJson(path.join(ROOT, 'furniture', 'models', 'f6301.glb'));
  const vis: Record<string, boolean> = tub.scenes[0].extras.BA_pet_visibility.defaults;
  const visibleWaterfall = tub.nodes.some((n: any, i: number) => n.name === 'waterfall' && vis[String(i)] === true);
  const visibleWhitefoam = tub.nodes.some((n: any, i: number) => n.name === 'water_whitefoam' && vis[String(i)] === true);
  const visibleSmoke = tub.nodes.some((n: any, i: number) => n.name === 'smoke' && vis[String(i)] === true);
  assert.ok(visibleWaterfall, 'f6301 idle waterfall must be visible');
  assert.ok(visibleWhitefoam, 'f6301 idle water_whitefoam splash must be visible');
  assert.ok(visibleSmoke, 'f6301 idle hot-spring smoke must be visible');
  const tubFx = tub.nodes.filter((n: any) => n.extras?.BA_cafeParticle);
  assert.ok(tubFx.length >= 10, `f6301 should include duck water-ripple particles, got ${tubFx.length}`);
});

test('v0.2.42: character interaction and pickup particles are attached with valid clip bindings', () => {
  const checks: [string, string[]][] = [
    ['mika', ['pickup']],
    ['airi_band', ['interact', 'pickup']],
    ['aru_newyear', ['interact']],
    ['moe_swimsuit', ['pickup']],
  ];
  for (const [cid, expectedActions] of checks) {
    const manifest: Character = validateCharacter(
      JSON.parse(readFileSync(path.join(ROOT, 'characters', cid, 'character.json'), 'utf8')),
    );
    const glb = readGlbJson(path.join(ROOT, 'characters', cid, manifest.model));
    const clipNames = new Set((glb.animations || []).map((a: any) => a.name));
    const particleMats = (glb.materials || []).filter((m: any) => m.extras?.BA_cafeParticle);
    assert.ok(particleMats.length > 0, `${cid} should have attached interaction particles`);
    const boundClips = new Set<string>();
    for (const m of particleMats) {
      const clip = m.extras.BA_cafeParticle.clip;
      assert.ok(clipNames.has(clip), `${cid} particle references unknown clip ${clip}`);
      boundClips.add(clip);
    }
    for (const actId of expectedActions) {
      const targetClip =
        actId === 'interact'
          ? manifest.animations.interact
          : manifest.actions?.find(a => a.id === actId)?.clip;
      assert.ok(targetClip, `${cid} missing action ${actId}`);
      assert.ok(boundClips.has(targetClip), `${cid} missing particle binding for ${actId} (${targetClip})`);
    }
  }
});
