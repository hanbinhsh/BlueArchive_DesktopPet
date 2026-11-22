import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import path from 'node:path';
import { validateCharacter, type Character } from '../src/shared';
import {
  baseFurnitureId,
  buildFurnitureCatalog,
  characterMeta,
  filterCharacters,
  filterFurnitureCatalog,
  type EmptyFurnitureRecord,
} from '../src/catalog';
import { characterGroup } from '../src/library';

const ROOT = path.resolve(__dirname, '..');

function loadChar(id: string): Character {
  return validateCharacter(JSON.parse(readFileSync(path.join(ROOT, 'characters', id, 'character.json'), 'utf8')));
}

function readGlbJson(filePath: string) {
  const bytes = readFileSync(filePath);
  assert.equal(bytes.toString('ascii', 0, 4), 'glTF', `${filePath} should be valid GLB`);
  assert.equal(bytes.readUInt32LE(4), 2);
  assert.equal(bytes.readUInt32LE(8), bytes.length);
  const jsonLen = bytes.readUInt32LE(12);
  return JSON.parse(bytes.subarray(20, 20 + jsonLen).toString('utf8'));
}

test('v0.2.41: all 23 open-eyed static-idle costumes now have extended official blink idle clips', () => {
  const patched = [
    'akane', 'asuna_bunnygirl', 'ayane', 'azusa', 'azusa_racing', 'haruna',
    'hasumi', 'kei_story', 'kei_combat_story', 'kisaki_swimsuit', 'koharu',
    'mari', 'midori_maid', 'nodoka_onsen', 'nonomi', 'rei', 'rio_battle',
    'satsuki_swimsuit', 'sena', 'shizuko', 'shun_swimsuit', 'toki_combat', 'yukino',
  ];
  for (const cid of patched) {
    const c = loadChar(cid);
    const glb = readGlbJson(path.join(ROOT, 'characters', cid, c.model));
    const idle = glb.animations.find((a: any) => a.name === c.animations.idle);
    assert.ok(idle, `${cid}: idle clip missing`);
    const dur = Math.max(...idle.samplers.map((s: any) => glb.accessors[s.input].max?.[0] || 0));
    assert.ok(dur >= 3.1, `${cid}: expected extended blink idle >= 3.1s, got ${dur}`);
    const eyeChannels = idle.channels.filter((ch: any) => {
      const name = (glb.nodes[ch.target.node]?.name || '').toLowerCase();
      return name.includes('eye_') && !name.includes('xtra');
    });
    assert.ok(eyeChannels.length >= 6, `${cid}: expected >= 6 eye channels in idle, got ${eyeChannels.length}`);
  }
});

test('v0.2.41: all 4 missing multi-character furniture scenes are installed and valid', () => {
  const expected: [string, string, string][] = [
    ['sakurako', 'f207314_multi3', '祈祷椅（三人）'],
    ['mari', 'f207314_multi3', '祈祷椅（三人）'],
    ['hinata', 'f207314_multi3', '祈祷椅（三人）'],
    ['nagisa', 'f207312_multi3', '茶话会桌子（三人）'],
    ['mika', 'f207312_multi3', '茶话会桌子（三人）'],
    ['seia', 'f207312_multi3', '茶话会桌子（三人）'],
    ['asuna_uniform', 'f19307_multi2', '千禧年双人书桌（双人）'],
    ['karin_uniform', 'f19307_multi2', '千禧年双人书桌（双人）'],
    ['niko', 'f211303_multi3', '作战桌（三人）'],
    ['kurumi', 'f211303_multi3', '作战桌（三人）'],
    ['otogi', 'f211303_multi3', '作战桌（三人）'],
  ];
  for (const [cid, fid, title] of expected) {
    const c = loadChar(cid);
    const f = c.furniture?.find(item => item.id === fid);
    assert.ok(f, `${cid} should have ${fid}`);
    assert.equal(f.name, title);
    assert.ok(f.note && f.note.includes('同步互动'), `${cid}/${fid} should describe partner interaction`);
    const glbPath = path.join(ROOT, 'characters', cid, f.model);
    assert.ok(existsSync(glbPath), `${glbPath} should exist`);
    const glb = readGlbJson(glbPath);
    assert.ok(glb.animations.some((a: any) => a.name === f.clip), `${cid}/${fid} animation clip missing`);
    if (fid === 'f207314_multi3') {
      const fxNodes = glb.nodes.filter((n: any) => n.extras?.BA_cafeParticle);
      assert.ok(fxNodes.length >= 50, `${cid}/${fid} should include multi-track CafeFX particles`);
    }
  }
});

test('v0.2.41: standalone empty furniture catalog covers all 211 cafe furniture GLBs', () => {
  const catalogPath = path.join(ROOT, 'furniture', 'catalog.json');
  assert.ok(existsSync(catalogPath), 'furniture/catalog.json must exist');
  const entries: EmptyFurnitureRecord[] = JSON.parse(readFileSync(catalogPath, 'utf8'));
  assert.ok(entries.length >= 210, `expected >= 210 empty furniture entries, got ${entries.length}`);
  const sampleIds = ['f207314', 'f207312', 'f19307', 'f211303', 'f211302', 'fevent097_racinggame'];
  for (const id of sampleIds) {
    const entry = entries.find(e => e.id === id);
    assert.ok(entry, `empty catalog should include ${id}`);
    const glb = readGlbJson(path.join(ROOT, 'furniture', 'models', entry.model));
    assert.ok(glb.animations.some((a: any) => a.name === entry.clip), `${id} empty GLB missing idle clip`);
  }
});

test('v0.2.41: catalog metadata, furniture overview grouping, and school/club/tag filters work', () => {
  assert.equal(baseFurnitureId('f207314_multi3'), 'f207314');
  assert.equal(baseFurnitureId('f207314_0'), 'f207314');
  assert.equal(baseFurnitureId('bedroom_bed_day01_ing'), 'bedroom_bed');
  assert.equal(baseFurnitureId('field_piano_ing'), 'field_piano');

  const mariMeta = characterMeta('mari');
  assert.equal(mariMeta.school, '崔尼蒂');
  assert.equal(mariMeta.club, '修女会');
  assert.ok(mariMeta.tags.includes('多人家具'));

  const emptyEntries: EmptyFurnitureRecord[] = JSON.parse(
    readFileSync(path.join(ROOT, 'furniture', 'catalog.json'), 'utf8'),
  );
  const costumes = ['sakurako', 'mari', 'hinata', 'asuna_uniform', 'karin_uniform'].map(id => {
    const c = loadChar(id);
    return { directory: id, name: c.name, furniture: c.furniture || [] };
  });
  const catalog = buildFurnitureCatalog(costumes, emptyEntries);
  const prayer = catalog.find(i => i.id === 'f207314');
  assert.ok(prayer, 'catalog should contain f207314');
  assert.equal(prayer.hasEmpty, true);
  const multi3 = prayer.variants.find(v => v.multi && v.partySize === 3);
  assert.ok(multi3, 'f207314 should expose deduplicated 3-person variant');
  assert.equal(multi3.participants.length, 3);

  const multiOnly = filterFurnitureCatalog(catalog, { occupancy: 'multi', school: '崔尼蒂', club: '修女会' });
  assert.ok(multiOnly.some(i => i.id === 'f207314'));
  assert.ok(!multiOnly.some(i => i.id === 'f19307'));

  const summaries = ['mari', 'sakurako', 'asuna_uniform'].map(id => {
    const c = loadChar(id);
    const m = characterMeta(id);
    return { id, name: c.name, thumbnail: null, ...m };
  });
  const trinitySisterhood = filterCharacters(summaries, {
    school: '崔尼蒂',
    club: '修女会',
    tag: '多人家具',
    groupOf: characterGroup,
  });
  assert.deepEqual(trinitySisterhood.map(c => c.id), ['mari', 'sakurako']);
});
