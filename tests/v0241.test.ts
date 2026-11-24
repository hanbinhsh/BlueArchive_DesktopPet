import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import path from 'node:path';
import { normalizeSettings, validateCharacter, type Character } from '../src/shared';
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

  const emptyOnly = filterFurnitureCatalog(catalog, { occupancy: 'empty-only' });
  assert.ok(emptyOnly.some(i => i.id === 'f4'));
  assert.ok(emptyOnly.every(i => i.hasEmpty && !i.variants.length));
  assert.ok(!emptyOnly.some(i => i.id === prayer.id));
  const interactive = filterFurnitureCatalog(catalog, { occupancy: 'interactive' });
  assert.ok(interactive.some(i => i.id === prayer.id));
  assert.ok(interactive.every(i => i.variants.length > 0));
  assert.equal(emptyOnly.length + interactive.length, catalog.length);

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

  const models = [summaries[0],
    { id: 'npc_police_valkyrie_ar', name: '瓦尔基里警员', thumbnail: null, modelKind: 'sd' as const },
    { id: 'npc_binah_original', name: '比纳', thumbnail: null, modelKind: 'other' as const },
  ];
  assert.deepEqual(filterCharacters(models, { modelKind: 'sd', groupOf: characterGroup }).map(c => c.id),
    ['mari', 'npc_police_valkyrie_ar']);
  assert.deepEqual(filterCharacters(models, { modelKind: 'other', groupOf: characterGroup }).map(c => c.id),
    ['npc_binah_original']);
  assert.deepEqual(filterCharacters(models, { recruitable: false, groupOf: characterGroup }).map(c => c.id),
    ['npc_police_valkyrie_ar', 'npc_binah_original']);
  const storyModels = [
    { id: 'npc_battle_npc_np0184', name: '风香 · 被绑（剧情）', thumbnail: null },
    { id: 'npc_armoredcar_wakamo_mg', name: '若藻 · 装甲车（首领）', thumbnail: null },
    { id: 'npc_battle_npc_np0185', name: 'Battle NPC NP0185', thumbnail: null },
  ];
  assert.deepEqual(filterCharacters(storyModels, { recruitable: true, groupOf: characterGroup }).map(c => c.id),
    ['npc_battle_npc_np0184', 'npc_armoredcar_wakamo_mg']);
  assert.deepEqual(filterCharacters(models, {
    modelKind: 'sd', query: '警员', onlyFavorites: true, favoriteGroups: ['瓦尔基里警员'], groupOf: characterGroup,
  }).map(c => c.id), ['npc_police_valkyrie_ar']);
});

test('furniture differences share their catalog entry and outline settings migrate independently', () => {
  const old = normalizeSettings({ outline: true, outlineWidth: 72 });
  const split = normalizeSettings({ ...old, furnitureOutline: false, furnitureOutlineWidth: 21 });
  assert.equal(old.furnitureOutline, true);
  assert.equal(old.furnitureOutlineWidth, 72);
  assert.equal(split.outline, true);
  assert.equal(split.outlineWidth, 72);
  assert.equal(split.furnitureOutline, false);
  assert.equal(split.furnitureOutlineWidth, 21);

  const entries = JSON.parse(readFileSync(path.join(ROOT, 'furniture', 'catalog.json'), 'utf8')) as EmptyFurnitureRecord[];
  const catalog = buildFurnitureCatalog([], entries);
  const wall = catalog.find(item => item.id === 'f20212');
  assert.equal(wall?.set?.name, '海兰德系列');
  assert.deepEqual(wall?.emptyVariants?.map(v => v.id).sort(), ['f20212', 'f20212-left', 'f20212-side']);
  assert.ok(!catalog.some(item => item.id === 'f20212-left'));
});

test('furniture click defaults to replay and targets an installed variant of the same scene', () => {
  assert.equal(normalizeSettings({}).furnitureClickMode, 'replay');
  assert.equal(normalizeSettings({ furnitureClickMode: 'interact' }).furnitureClickMode, 'interact');
  const supported = [
    ['hina_dress', 'f15305_0'], ['saori_swimsuit', 'f17304_0'],
    ['mari_idol', 'f210354_0'], ['sakurako_idol', 'f210354_0'], ['mine_idol', 'f210354_0'],
  ];
  for (const [id, regularId] of supported) {
    const character = loadChar(id);
    const regular = character.furniture!.find(item => item.id === regularId)!;
    const performance = character.furniture!.find(item => item.id === regular.clickAction);
    assert.ok(performance && performance.duration > regular.duration && performance.sourceTimeline === regular.sourceTimeline);
    regular.clickAction = '../other-scene';
    assert.throws(() => validateCharacter(character), /家具点击互动配置无效/);
  }
});
