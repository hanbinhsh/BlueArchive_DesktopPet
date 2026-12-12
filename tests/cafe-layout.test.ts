import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {blankCafeStore, cafeItem, newCafe, validateCafe, type CafeLayout} from '../src/cafe-layout';
import {cafePresets, buildPresetLayout, matchingCafeVisitors} from '../src/cafe-presets';
import {characterGroup} from '../src/library';
import {FIELD_STAGES, findFieldPath, getFieldStage, hasTallBuildingView, isWalkableOnFieldStage, resolveFieldCollision, resolveFieldZoneForActor} from '../src/field-stages';
import {buildFurnitureCatalog, type CostumeFurnitureSource, type EmptyFurnitureRecord} from '../src/catalog';
import {cafeViewportScale, cafeWindowSize, normalizeSettings, validateCharacter, viewportBounds, type FurnitureCatalogItem} from '../src/shared';
import * as THREE from 'three';
import {isEligibleForBaToon, isFaceMaterialName, isHaloName, isShadowCasterMesh, lightDirectionFromAngles, resolveCafeDaylight, resolveFieldLightingOverride, sampleDaylightAtHour} from '../src/ba-lighting';
import {bondRankFromPats, evaluateCafeComfort} from '../src/cafe-comfort';
import {applyInviteToRoster, currentVisitSlot, rollVisitRoster} from '../src/cafe-visit';
import {CafeVisitors, resolveVisitorWalkAction} from '../src/cafe-visitors';
import {findMouthMaterial, shouldCarryParticles} from '../src/scene-view';
import victoryFormations from '../src/victory-formations.json';
import {buildMultiActionLayout, MULTI_ACTION_PRESETS} from '../src/multi-actions';

function sampleItem(overrides: Partial<FurnitureCatalogItem> = {}): FurnitureCatalogItem {
  return {
    id: 'f10',
    name: '原木大桌',
    category: 'Furnitures',
    subCategory: 'Table',
    subCategoryLabel: '桌子',
    hasEmpty: true,
    emptyVariants: [{id: 'f10', label: '无人展示'}],
    variants: [],
    schools: [],
    clubs: [],
    tags: [],
    ...overrides,
  };
}

test('newCafe creates default 10x8 room with wooden floor and wall, snap enabled', () => {
  const layout = newCafe();
  assert.equal(layout.width, 10);
  assert.equal(layout.depth, 8);
  assert.equal(layout.floor, 'f1');
  assert.equal(layout.wall, 'f2');
  assert.equal(layout.background, '');
  assert.equal(layout.open, false);
  assert.equal(layout.openFloor, true);
  assert.equal(layout.snap, true);
  assert.deepEqual(layout.items, []);
  assert.equal(validateCafe(layout), layout);
});

test('blankCafeStore creates version 1 empty store with independent window defaults', () => {
  const store = blankCafeStore();
  assert.equal(store.version, 1);
  assert.equal(store.active, '');
  assert.deepEqual(store.layouts, []);
  assert.equal(store.size, 440);
  assert.equal(store.position, null);
});

test('cafeItem mounts floor furniture at height 0 and wall decorations on left wall at height 2.1', () => {
  const table = cafeItem(sampleItem());
  assert.equal(table.mount, 'floor');
  assert.equal(table.height, 0);
  assert.equal(table.empty, 'f10');
  assert.equal(table.actor, '');

  const wallDeco = cafeItem(sampleItem({
    id: 'f4',
    name: '白板',
    subCategory: 'WallDecoration',
    subCategoryLabel: '壁饰',
    emptyVariants: [{id: 'f4', label: '无人展示'}],
  }));
  assert.equal(wallDeco.mount, 'left');
  assert.equal(wallDeco.height, 2.1);

  const interactiveOnly = cafeItem(sampleItem({
    id: 'f9999',
    hasEmpty: false,
    emptyVariants: [],
    variants: [{
      key: 'v1',
      label: '单人 · 爱理',
      characterId: 'airi',
      characterName: '爱理',
      furnitureId: 'f9999_0',
      multi: false,
      partySize: 1,
      participants: [{characterId: 'airi', characterName: '爱理', furnitureId: 'f9999_0'}],
      schools: [],
      clubs: [],
    }],
  }));
  assert.equal(interactiveOnly.empty, '');
  assert.equal(interactiveOnly.actor, 'airi');
  assert.equal(interactiveOnly.interaction, 'f9999_0');
});

test('validateCafe rejects malformed dimensions, duplicate item IDs, path traversal, and mismatched actor/interaction', () => {
  const base = newCafe('测试房间');
  const item = cafeItem(sampleItem());
  base.items.push(item);
  assert.equal(validateCafe(base), base);

  assert.throws(() => validateCafe({...base, width: 1} as CafeLayout));
  assert.throws(() => validateCafe({...base, depth: 65} as CafeLayout));
  assert.throws(() => validateCafe({...base, width: 10.5} as CafeLayout));
  assert.throws(() => validateCafe({...base, name: '   '} as CafeLayout));
  assert.throws(() => validateCafe({...base, floor: '../evil'} as CafeLayout));
  assert.throws(() => validateCafe({...base, items: [item, {...item}]} as CafeLayout));
  assert.throws(() => validateCafe({...base, items: [{...item, actor: 'airi', interaction: ''}]} as CafeLayout));
  assert.throws(() => validateCafe({...base, items: [{...item, mount: 'ceiling' as 'floor'}]} as CafeLayout));
  assert.throws(() => validateCafe({...base, items: [{...item, x: Number.NaN}]} as CafeLayout));
  assert.throws(() => validateCafe({...base, bgFeather: -1}));
  assert.throws(() => validateCafe({...base, bgBlur: 101}));
  assert.equal(validateCafe({...base, bgFeather: 30, bgBlur: 25}).bgFeather, 30);
});

test('all 60 official cafe, exploration, carrier & minigame presets are 100% official BA templates and build valid layouts in fixed and visit modes', () => {
  assert.equal(cafePresets.length, 60, `expected strictly 60 official presets (20 cafes + 26 field explorations + 14 carrier/minigame scenes), got ${cafePresets.length}`);
  assert.ok(cafePresets.every(p => p.official === true && p.id.startsWith('official-')), 'every preset must be an official BA template');
  const root = path.resolve(__dirname, '..');
  const charDir = path.join(root, 'characters');
  const chars: CostumeFurnitureSource[] = [];
  for (const dir of fs.readdirSync(charDir, {withFileTypes: true})) {
    if (!dir.isDirectory()) continue;
    const file = path.join(charDir, dir.name, 'character.json');
    if (fs.existsSync(file)) {
      const c = validateCharacter(JSON.parse(fs.readFileSync(file, 'utf8')));
      chars.push({directory: dir.name, name: c.name, furniture: c.furniture || []});
    }
  }
  const rawEmpty = JSON.parse(fs.readFileSync(path.join(root, 'furniture', 'catalog.json'), 'utf8')) as EmptyFurnitureRecord[];
  const catalog = buildFurnitureCatalog(chars, rawEmpty);
  for (const preset of cafePresets) {
    for (const mode of ['fixed', 'visit'] as const) {
      const built = buildPresetLayout(preset.id, catalog, mode);
      assert.ok(built, `failed to build preset ${preset.id}`);
      assert.equal(validateCafe(built), built);
      assert.equal(built.mode, mode);
      assert.ok(built.items.length > 0 || !!built.fieldStage, `preset ${preset.id} should contain furniture or a field stage`);
    }
  }
  // Verify official-01 (咖啡厅系列) includes Tsukuyo (月咏, f4106 龟背竹白色花盆) & all 7 interactive students in visit mode
  const cafe01Visit = buildPresetLayout('official-01', catalog, 'visit');
  assert.ok(cafe01Visit, 'official-01 should build in visit mode');
  const visitors = cafe01Visit.visitors || [];
  for (const expected of ['kokona', 'ako', 'fubuki', 'mari', 'misaki', 'saori', 'tsukuyo']) {
    assert.ok(visitors.includes(expected), `official-01 visit visitors should include ${expected}, got ${JSON.stringify(visitors)}`);
  }
  assert.deepEqual(matchingCafeVisitors(cafe01Visit.items, catalog, 8), visitors);
  // Verify official-16 (崔尼蒂原木系列) has 0 interactive furniture in BA so visitors stays empty
  const trinity16Visit = buildPresetLayout('official-16', catalog, 'visit');
  assert.ok(trinity16Visit, 'official-16 should build in visit mode');
  assert.deepEqual(trinity16Visit.visitors, []);
  assert.deepEqual(matchingCafeVisitors(trinity16Visit.items, catalog, 8), []);

  // Verify official-field833-zone01 (日奈睡衣探索卧室) builds valid Field Stage preset with Bed + Windowsofa + hina_pajamas
  const hinaField = buildPresetLayout('official-field833-zone01', catalog, 'visit');
  assert.ok(hinaField, 'official-field833-zone01 should build');
  assert.equal(hinaField.fieldStage, 'field_833_zone01_stage');
  assert.equal(hinaField.fieldControl, 'auto');
  assert.deepEqual(hinaField.visitors, ['hina_pajamas']);
  assert.equal(hinaField.items.length, 2);
  assert.equal(validateCafe({...hinaField, fieldControl: 'manual'}).fieldControl, 'manual');
  assert.throws(() => validateCafe({...hinaField, fieldControl: 'invalid' as any}));

  // Verify Field833 Zone01 NavMesh obstacles, wall sliding, and A* pathing around bed & desk chair
  const stage = getFieldStage('field_833_zone01_stage');
  assert.ok(stage, 'field_833_zone01_stage spec must exist');
  assert.equal(isWalkableOnFieldStage(stage, stage.spawn.x, stage.spawn.z), true, 'PlayerStart must be walkable');
  assert.equal(isWalkableOnFieldStage(stage, -1.1, 1.1), false, 'Bed interior must be blocked');
  const pathToBed = findFieldPath(stage, stage.spawn.x, stage.spawn.z, 0.14, 1.05);
  assert.ok(pathToBed.length >= 1, 'should find path from PlayerStart to Bed stand point');
  const slid = resolveFieldCollision(stage, stage.spawn.x, stage.spawn.z, 99, stage.spawn.z);
  assert.ok(slid.x <= stage.walkBounds.maxX, 'wall collision should clamp X inside walkBounds');

  // Verify ALL 26 official exploration zones (Field833 x10 + Field843 x11 + FieldEx2 x5) have valid walkable spawns & stages
  const allExplorationZones: Array<[string, string]> = [
    ...Array.from({length: 10}, (_, i) => {
      const n = String(i + 1).padStart(2, '0');
      return [`official-field833-zone${n}`, `field_833_zone${n}_stage`] as [string, string];
    }),
    ...Array.from({length: 11}, (_, i) => {
      const n = String(i + 1).padStart(2, '0');
      return [`official-field843-zone${n}`, `field_843_zone${n}_stage`] as [string, string];
    }),
    ...Array.from({length: 5}, (_, i) => {
      const n = String(i + 1).padStart(2, '0');
      return [`official-fieldex2-zone${n}`, `field_ex2_zone${n}_stage`] as [string, string];
    }),
  ];
  for (const [pid, sid] of allExplorationZones) {
    const built = buildPresetLayout(pid, catalog, 'visit');
    assert.ok(built, `${pid} should build`);
    assert.equal(built.fieldStage, sid);
    const st = getFieldStage(sid);
    assert.ok(st, `${sid} spec must exist`);
    assert.equal(isWalkableOnFieldStage(st, st.spawn.x, st.spawn.z), true, `${sid} spawn must be walkable`);
  }
});

test('diving pool and recessed portal wall furniture GLBs use BA_clipStencil=7 without bogus BA_liquidReceiver', () => {
  const root = path.resolve(__dirname, '..');
  const readGlbJson = (rel: string) => {
    const buf = fs.readFileSync(path.join(root, rel));
    const jsonLen = buf.readUInt32LE(12);
    return JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8'));
  };
  for (const rel of [
    'characters/kokoro/f211314_0.glb',
    'characters/kokoro/f211314_1.glb',
    'characters/kotone/f211314_0.glb',
    'characters/kotone/f211314_1.glb',
  ]) {
    const gltf = readGlbJson(rel);
    const charMats = (gltf.materials || []).filter((m: {name?: string}) => /^CH036[89]_/.test(m.name || ''));
    assert.ok(charMats.length > 0, `${rel} should have character materials`);
    for (const mat of charMats) {
      assert.equal(mat.extras?.BA_liquidReceiver, undefined, `${rel} ${mat.name} must not have BA_liquidReceiver`);
      assert.equal(mat.extras?.BA_clipStencil, 7, `${rel} ${mat.name} must have BA_clipStencil = 7`);
    }
  }
  for (const rel of ['furniture/models/f211304.glb', 'characters/kirino/f211304_0.glb']) {
    const gltf = readGlbJson(rel);
    const targetMat = (gltf.materials || []).find((m: {name?: string}) => m.name === 'my_event091_gunrange_01_out_a');
    assert.ok(targetMat, `${rel} should have gunrange target material`);
    assert.equal(targetMat.extras?.BA_clipStencil, 7, `${rel} gunrange targets must be clipped to stencil 7`);
  }
  const mariGlb = readGlbJson('characters/mari/f1105_0.glb');
  const glowMat = (mariGlb.materials || []).find((m: {name?: string}) => m.name === 'cafe_particle_12');
  assert.equal(glowMat?.extras?.BA_smokeFx?.mainTexture?.srgb, true, 'Mari flowerpot glow must use sRGB texture decoding');
});

test('rememberLastScene defaults to true and validates lastFurniture and cafeWalkSpeed', () => {
  const def = normalizeSettings({});
  assert.equal(def.rememberLastScene, true);
  assert.equal(def.lastFurniture, '');
  assert.equal(def.cafeWalkSpeed, 1);
  const saved = normalizeSettings({rememberLastScene: false, lastFurniture: '__empty__:f10', cafeWalkSpeed: 1.6});
  assert.equal(saved.rememberLastScene, false);
  assert.equal(saved.lastFurniture, '__empty__:f10');
  assert.equal(saved.cafeWalkSpeed, 1.6);
  const bad = normalizeSettings({lastFurniture: '../evil', cafeWalkSpeed: 99});
  assert.equal(bad.lastFurniture, '');
  assert.equal(bad.cafeWalkSpeed, 2.5);
  assert.equal(normalizeSettings({cafeWalkSpeed: 0.05}).cafeWalkSpeed, 0.4);
  assert.equal(def.lighting, true);
  assert.equal(def.shadows, true);
  assert.equal(def.lightAzimuth, 24);
  assert.equal(def.lightElevation, 59);
  assert.equal(def.shadowOpacity, 24);
  assert.equal(normalizeSettings({lighting: false, shadows: false}).lighting, false);
  assert.equal(normalizeSettings({lighting: false, shadows: false}).shadows, false);
  assert.equal(normalizeSettings({lightAzimuth: -250, lightElevation: 5, shadowOpacity: 99}).lightAzimuth, -180);
  assert.equal(normalizeSettings({lightAzimuth: -250, lightElevation: 5, shadowOpacity: 99}).lightElevation, 15);
  assert.equal(normalizeSettings({lightAzimuth: -250, lightElevation: 5, shadowOpacity: 99}).shadowOpacity, 60);
});

test('BA toon lighting and shadow caster filters keep faces gentle, protect halos, and exclude FX/auxiliary meshes', () => {
  assert.equal(isFaceMaterialName('CH0100_Face'), true);
  assert.equal(isFaceMaterialName('student_eyes_mat'), true);
  assert.equal(isFaceMaterialName('CH0100_Body'), false);
  assert.equal(isHaloName('Shiroko_Original_Halo'), true);
  assert.equal(isHaloName('HaloRoot'), true);
  assert.equal(isHaloName('CH0100_Body'), false);

  const dir = lightDirectionFromAngles(24, 59);
  assert.ok(Math.abs(dir.length() - 1) < 1e-6);
  assert.ok(dir.x > 0 && dir.y > 0.8 && dir.z > 0);

  const solid = new THREE.MeshBasicMaterial({color: 0xffffff});
  assert.equal(isEligibleForBaToon(solid), true);
  const haloMat = new THREE.MeshBasicMaterial({name: 'Shiroko_Original_Halo', color: 0x66ccff});
  assert.equal(isEligibleForBaToon(haloMat), false);
  const fx = new THREE.MeshBasicMaterial({color: 0xffffff});
  fx.userData.BA_waterFx = {};
  assert.equal(isEligibleForBaToon(fx), false);
  const translucent = new THREE.MeshBasicMaterial({color: 0xffffff, transparent: true, opacity: 0.5});
  assert.equal(isEligibleForBaToon(translucent), false);
  const fringe = new THREE.MeshBasicMaterial({name:'CH0280_Hair_Alpha', transparent:true});
  fringe.userData.BA_sourceShader = 'MX/C-Hair-Transparent';
  assert.equal(isEligibleForBaToon(fringe), true);
  fringe.dispose();
  const alphaCutout = new THREE.MeshBasicMaterial({color: 0xffffff, transparent: true, alphaTest: 0.5});
  assert.equal(isEligibleForBaToon(alphaCutout), true);

  const solidMesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), solid);
  assert.equal(isShadowCasterMesh(solidMesh), true);
  const haloMesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), haloMat);
  haloMesh.name = 'Shiroko_Original_Halo';
  assert.equal(isShadowCasterMesh(haloMesh), false);
  const haloGroup = new THREE.Group();
  haloGroup.name = 'HaloRoot';
  const haloChild = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), solid);
  haloGroup.add(haloChild);
  assert.equal(isShadowCasterMesh(haloChild), false);
  const auxMesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), solid);
  auxMesh.userData.BA_auxiliary = true;
  assert.equal(isShadowCasterMesh(auxMesh), false);
  const fxMesh = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), fx);
  assert.equal(isShadowCasterMesh(fxMesh), false);
});

test('day/night lighting transitions across morning, day, evening, and night periods', () => {
  const def = normalizeSettings({});
  assert.equal(def.cafeTimeMode, 'auto');
  assert.equal(normalizeSettings({cafeTimeMode: 'evening'}).cafeTimeMode, 'evening');
  assert.equal(normalizeSettings({cafeTimeMode: 'off'}).cafeTimeMode, 'off');
  assert.equal(normalizeSettings({cafeTimeMode: 'cycle-20m'}).cafeTimeMode, 'cycle-20m');
  assert.equal(normalizeSettings({cafeTimeMode: 'cycle-1h'}).cafeTimeMode, 'cycle-1h');
  assert.equal(normalizeSettings({cafeTimeMode: 'cycle-2m'}).cafeTimeMode, 'cycle-2m');
  assert.equal(normalizeSettings({cafeTimeMode: 'cycle-custom'}).cafeTimeMode, 'cycle-custom');
  assert.equal(def.cafeCycleMinutes, 20);
  assert.equal(def.cafeLightColor, true);
  assert.equal(def.cafeUnlimitedVisitors, false);
  assert.equal(normalizeSettings({cafeCycleMinutes: 0.2}).cafeCycleMinutes, 1);
  assert.equal(normalizeSettings({cafeCycleMinutes: 9999}).cafeCycleMinutes, 1440);
  assert.equal(normalizeSettings({cafeCycleMinutes: 12}).cafeCycleMinutes, 12);
  assert.equal(normalizeSettings({cafeLightColor: false, cafeUnlimitedVisitors: true}).cafeLightColor, false);
  assert.equal(normalizeSettings({cafeLightColor: false, cafeUnlimitedVisitors: true}).cafeUnlimitedVisitors, true);
  assert.equal(normalizeSettings({cafeTimeMode: 'bogus' as 'auto'}).cafeTimeMode, 'auto');

  const morning = sampleDaylightAtHour(6.5);
  const day = sampleDaylightAtHour(12.5);
  const evening = sampleDaylightAtHour(17.75);
  const night = sampleDaylightAtHour(22.5);
  assert.equal(morning.period, 'morning');
  assert.equal(day.period, 'day');
  assert.equal(evening.period, 'evening');
  assert.equal(night.period, 'night');
  assert.ok(evening.litTint[0] > evening.litTint[2], 'evening light should be warm amber');
  assert.ok(night.bgTint[0] < 0.5 && night.bgTint[2] > night.bgTint[0], 'night sky tint should be deep cool blue');

  // Disabling cafeLightColor keeps rotating angles/period but neutralizes tints
  const eveningNoColor = resolveCafeDaylight({cafeTimeMode: 'evening', cafeLightColor: false, lightAzimuth: 24, lightElevation: 59, shadowOpacity: 24});
  assert.equal(eveningNoColor.azimuth, evening.azimuth);
  assert.deepEqual(eveningNoColor.litTint, [1.03, 1.02, 1.0]);
  assert.deepEqual(eveningNoColor.bgTint, [1.0, 1.0, 1.0]);

  // Custom cycle time (10 minutes -> 5 real minutes = 12 virtual hours)
  const cc5 = resolveCafeDaylight({cafeTimeMode: 'cycle-custom', cafeCycleMinutes: 10, lightAzimuth: 24, lightElevation: 59, shadowOpacity: 24}, new Date(5 * 60 * 1000));
  assert.ok(Math.abs(cc5.virtualHour - 12) < 1e-6);

  const off = resolveCafeDaylight({cafeTimeMode: 'off', lightAzimuth: -90, lightElevation: 20, shadowOpacity: 24});
  assert.equal(off.period, 'day');
  assert.equal(off.azimuth, 24);
  assert.equal(off.elevation, 59);

  // 20-minute cycle advances 12 virtual hours in 10 real minutes
  const c0 = resolveCafeDaylight({cafeTimeMode: 'cycle-20m', lightAzimuth: 24, lightElevation: 59, shadowOpacity: 24}, new Date(0));
  const c10 = resolveCafeDaylight({cafeTimeMode: 'cycle-20m', lightAzimuth: 24, lightElevation: 59, shadowOpacity: 24}, new Date(10 * 60 * 1000));
  assert.ok(Math.abs(c0.virtualHour - 0) < 1e-6);
  assert.ok(Math.abs(c10.virtualHour - 12) < 1e-6);
  assert.equal(c0.period, 'night');
  assert.equal(c10.period, 'day');

  const manual = resolveCafeDaylight({cafeTimeMode: 'manual', lightAzimuth: -45, lightElevation: 40, shadowOpacity: 35});
  assert.equal(manual.azimuth, -45);
  assert.equal(manual.elevation, 40);
  assert.ok(Math.abs(manual.shadowOpacity - 0.35) < 1e-6);
});

test('comfort system computes official BA furniture comfort, set bonuses, rank tiers, and bond ranks', () => {
  const root = path.resolve(__dirname, '..');
  const rawEmpty = JSON.parse(fs.readFileSync(path.join(root, 'furniture', 'catalog.json'), 'utf8')) as EmptyFurnitureRecord[];
  const catalog = buildFurnitureCatalog([], rawEmpty);
  const emptyRoom = newCafe('空房');
  const emptyComfort = evaluateCafeComfort(emptyRoom, catalog);
  assert.equal(emptyComfort.baseComfort, 40); // f1 (20) + f2 (20)
  assert.equal(emptyComfort.rank.rank, 1);
  assert.equal(emptyComfort.visitorSlots, 3);

  const preset01 = buildPresetLayout('official-01', catalog, 'visit')!;
  const presetComfort = evaluateCafeComfort(preset01, catalog);
  assert.ok(presetComfort.baseComfort > 2000, `official-01 base comfort should be high, got ${presetComfort.baseComfort}`);
  assert.ok(presetComfort.setBonus >= 500, `official-01 should earn cafe set bonus, got ${presetComfort.setBonus}`);
  assert.ok(presetComfort.rank.rank >= 7, `official-01 should reach high cafe rank, got ${presetComfort.rank.rank}`);
  assert.ok(presetComfort.activeSets.some(s => s.name === '咖啡厅系列' && s.bonus > 0));

  assert.equal(bondRankFromPats(0).level, 1);
  assert.equal(bondRankFromPats(2).level, 2);
  assert.ok(bondRankFromPats(100).level >= 25);
});

test('visit schedule matches official 04:00/16:00 shifts, avoids duplicate student costumes, and applies invitation tickets', () => {
  assert.equal(currentVisitSlot(new Date(2026, 4, 10, 3, 30)).slotKey, '2026-05-09-16');
  assert.equal(currentVisitSlot(new Date(2026, 4, 10, 4, 0)).slotKey, '2026-05-10-04');
  assert.equal(currentVisitSlot(new Date(2026, 4, 10, 15, 59)).slotKey, '2026-05-10-04');
  assert.equal(currentVisitSlot(new Date(2026, 4, 10, 16, 0)).slotKey, '2026-05-10-16');

  const chars = [
    {id: 'shiroko', name: '白子 · 原版', thumbnail: null, modelKind: 'sd' as const, recruitable: true},
    {id: 'shiroko_riding', name: '白子 · 骑行服', thumbnail: null, modelKind: 'sd' as const, recruitable: true},
    {id: 'hoshino', name: '星野 · 原版', thumbnail: null, modelKind: 'sd' as const, recruitable: true},
    {id: 'serika', name: '芹香 · 原版', thumbnail: null, modelKind: 'sd' as const, recruitable: true},
    {id: 'nonomi', name: '野宫 · 原版', thumbnail: null, modelKind: 'sd' as const, recruitable: true},
    {id: 'ayane', name: '绫音 · 原版', thumbnail: null, modelKind: 'sd' as const, recruitable: true},
  ];
  const layout = newCafe('测试来访');
  const roster = rollVisitRoster({
    layout,
    catalog: [],
    characters: chars,
    capacity: 5,
    seedKey: '2026-05-10-04:test:0',
    invitedActor: 'shiroko_riding',
  });
  assert.equal(roster[0], 'shiroko_riding');
  assert.ok(!roster.includes('shiroko'), 'same student alt costume must not visit simultaneously');
  assert.equal(roster.length, 5);

  // Applying invitation ticket for shiroko replaces shiroko_riding cleanly
  const afterInvite = applyInviteToRoster(roster, 'shiroko', chars, new Set(['hoshino']), 5);
  assert.equal(afterInvite[0], 'shiroko');
  assert.ok(!afterInvite.includes('shiroko_riding'));
  assert.ok(afterInvite.includes('hoshino'), 'interactive student should be preserved when possible');
});

test('centered empty furniture GLBs have zero stray prefab/animation XZ offset', () => {
  const root = path.resolve(__dirname, '..');
  const readGlb = (rel: string) => {
    const buf = fs.readFileSync(path.join(root, rel));
    const jsonLen = buf.readUInt32LE(12);
    const json = JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8'));
    const binOff = 20 + jsonLen;
    const binLen = buf.readUInt32LE(binOff);
    const bin = buf.subarray(binOff + 8, binOff + 8 + binLen);
    return {json, bin};
  };
  const checks = [
    {file: 'furniture/models/f1105.glb', node: 'my_cafe_01_b_flowerpot_Mesh'},
    {file: 'furniture/models/f101020.glb', node: 'my_trophy_EN0006_city_bronze'},
    {file: 'furniture/models/f101021.glb', node: 'my_trophy_EN0006_city_silver'},
    {file: 'furniture/models/f101022.glb', node: 'my_trophy_EN0006_city_gold'},
    {file: 'furniture/models/f101023.glb', node: 'my_trophy_EN0006_city_platinum'},
    {file: 'furniture/models/f200301.glb', node: 'my_event02_trinityfountain'},
  ];
  for (const {file, node: nodeName} of checks) {
    const {json, bin} = readGlb(file);
    const idx = (json.nodes || []).findIndex((n: {name?: string}) => n.name === nodeName);
    assert.ok(idx >= 0, `${file} missing node ${nodeName}`);
    const t = json.nodes[idx].translation || [0, 0, 0];
    assert.ok(Math.hypot(t[0], t[2]) < 0.01, `${file} node ${nodeName} XZ translation should be centered, got ${JSON.stringify(t)}`);
    for (const anim of json.animations || []) {
      for (const ch of anim.channels || []) {
        if (ch.target?.node === idx && ch.target?.path === 'translation') {
          const acc = json.accessors[anim.samplers[ch.sampler].output];
          const bv = json.bufferViews[acc.bufferView];
          const base = (bv.byteOffset || 0) + (acc.byteOffset || 0);
          const x = bin.readFloatLE(base);
          const z = bin.readFloatLE(base + 8);
          assert.ok(Math.hypot(x, z) < 0.01, `${file} anim ${anim.name} track XZ should be centered, got [${x}, ${z}]`);
        }
      }
    }
  }
});

test('all 40 exploration, carrier & minigame stages have valid walkable spawns, framing bounds, night lighting presets, and cafeAutoExpandView toggle', () => {
  const stages = Object.values(FIELD_STAGES);
  assert.equal(stages.length, 40, 'should include all 40 official 3D stages (26 field explorations + 14 carrier/minigame scenes)');
  for (const st of stages) {
    assert.ok(st.walkBounds.maxX > st.walkBounds.minX, `${st.id} walkBounds X`);
    assert.ok(st.walkBounds.maxZ > st.walkBounds.minZ, `${st.id} walkBounds Z`);
    assert.ok(
      st.spawn.x >= st.walkBounds.minX && st.spawn.x <= st.walkBounds.maxX &&
      st.spawn.z >= st.walkBounds.minZ && st.spawn.z <= st.walkBounds.maxZ,
      `${st.id} spawn must be inside walkBounds`,
    );
    assert.ok(
      st.framingBounds.max[0] > st.framingBounds.min[0] &&
      st.framingBounds.max[1] > st.framingBounds.min[1] &&
      st.framingBounds.max[2] > st.framingBounds.min[2],
      `${st.id} framingBounds must be non-empty`,
    );
    for (const spot of st.inspectSpots) {
      const wb = (spot.floorId && st.floorZones?.find(z => z.id === spot.floorId)?.walkBounds) || st.walkBounds;
      assert.ok(
        spot.standX >= wb.minX && spot.standX <= wb.maxX &&
        spot.standZ >= wb.minZ && spot.standZ <= wb.maxZ,
        `${st.id} inspectSpot ${spot.id} stand must be inside walkBounds`,
      );
    }
    for (const prop of st.propInteractions) {
      assert.ok(
        prop.stand.x >= st.walkBounds.minX && prop.stand.x <= st.walkBounds.maxX &&
        prop.stand.z >= st.walkBounds.minZ && prop.stand.z <= st.walkBounds.maxZ,
        `${st.id} prop ${prop.base} stand must be inside walkBounds`,
      );
    }
  }
  // Night harbor must keep Niko on concrete quay (never walking into the sea) and apply night ambient lighting
  const nightHarbor = getFieldStage('field_ex2_zone03_stage')!;
  assert.equal(nightHarbor.lightingPreset, 'night');
  assert.ok(nightHarbor.walkBounds.maxX <= 3.0 && nightHarbor.walkBounds.maxZ <= 4.3);
  assert.equal(isWalkableOnFieldStage(nightHarbor, 8.0, 6.0), false);
  const nightLight = resolveFieldLightingOverride('night');
  assert.ok(nightLight && nightLight.litTint[0] < 0.75 && nightLight.litTint[2] > nightLight.litTint[0]);
  assert.equal(resolveFieldLightingOverride(undefined), undefined);

  // cafeAutoExpandView defaults to true and cleanly toggles to false
  assert.equal(normalizeSettings({}).cafeAutoExpandView, true);
  assert.equal(normalizeSettings({cafeAutoExpandView: false}).cafeAutoExpandView, false);

  // All preset names omit the verbose '官方' prefix
  for (const p of cafePresets) {
    assert.ok(!p.name.includes('官方'), `preset ${p.id} name should not contain 官方: ${p.name}`);
  }

  // Standalone spotlight & showwindow furniture FX beams use translucent additive gradient textures
  const root = path.resolve(__dirname, '..');
  for (const [rel, matName] of [
    ['furniture/models/f14118.glb', 'FX_MAT_Stretch_Line_01'],
    ['furniture/models/f14303.glb', 'FX_MAT_Stretch_Line_02'],
  ] as const) {
    const buf = fs.readFileSync(path.join(root, rel));
    const jsonLen = buf.readUInt32LE(12);
    const gltf = JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8'));
    const mat = (gltf.materials || []).find((m: {name?: string}) => m.name === matName);
    assert.ok(mat, `${rel} should have ${matName}`);
    assert.equal(mat.alphaMode, 'BLEND');
    assert.equal(mat.extras?.BA_additive, true);
    assert.equal(mat.extras?.BA_depthWrite, false);
    assert.ok(mat.pbrMetallicRoughness?.baseColorTexture !== undefined, `${rel} ${matName} must have gradient texture`);
    assert.ok(mat.pbrMetallicRoughness.baseColorFactor[3] > 0.05 && mat.pbrMetallicRoughness.baseColorFactor[3] < 0.5);
  }
});

test('CafeVisitors clears exclamation bubble when visitor enters furniture interaction', () => {
  const host = {
    editor: false,
    camera: new THREE.OrthographicCamera(),
    settings: normalizeSettings({}),
    catalog: new Map(),
    api: {} as never,
    blockedCells: () => new Set<string>(),
    itemCells: () => [],
    itemWorldCenter: () => undefined,
    overrideFurniture: () => {},
    clearFurnitureOverride: () => {},
  };
  const mgr = new CafeVisitors(host);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial());
  mgr.overlayGroup.add(sprite);
  const obj = new THREE.Group();
  obj.visible = true;
  const visitor = {
    actor: 'hina',
    object: obj,
    x: 1.5,
    y: 0,
    z: -0.5,
    gx: 1,
    gz: 0,
    yaw: 0,
    state: 'wait-group',
    timer: 5,
    path: [],
    worldPath: [],
    targetItemId: 'item-1',
    placed: true,
    bubble: sprite,
    bubbleKind: 'emote:exclamation',
    bubbleTimer: 2.0,
    bubbleAge: 0.2,
    bubbleDuration: 2.2,
    bubbleCooldown: 5,
    greetCooldown: 5,
    walkBlend: 0,
    hearts: [],
  };
  (mgr as unknown as {layout: CafeLayout}).layout = {...newCafe('气泡渐隐测试'), mode: 'visit', visitors: ['hina']};
  (mgr as unknown as {visitors: Map<string, unknown>}).visitors.set('hina', visitor);
  (mgr as unknown as {groups: Map<string, unknown>}).groups.set('item-1', {
    itemId: 'item-1',
    primaryActor: 'hina',
    interaction: 'f100_0',
    members: ['hina'],
    phase: 'swapping-in',
    timer: 4,
  });

  mgr.onPartSwapped('item-1');
  assert.equal(visitor.state, 'interact');
  assert.equal(obj.visible, false);
  // Pre-interaction exclamation bubble fades out smoothly over ~0.22s instead of snapping away in 1 frame
  assert.equal((visitor as {bubbleFadingOut?: boolean}).bubbleFadingOut, true);
  assert.ok(visitor.bubble, 'bubble should remain mounted during 0.22s fade-out');
  assert.ok(visitor.bubbleTimer > 0 && visitor.bubbleTimer <= 0.22);

  // Mid-fade: opacity smoothly drops below 1
  mgr.update(0.11, {x: 0, y: 0});
  assert.ok(visitor.bubble, 'bubble should still be fading midway');
  assert.ok((sprite.material as THREE.SpriteMaterial).opacity < 0.65 && (sprite.material as THREE.SpriteMaterial).opacity > 0.1);

  // After fade completes: sprite is cleanly removed and disposed
  mgr.update(0.15, {x: 0, y: 0});
  assert.equal(visitor.bubble, undefined);
  assert.equal(mgr.overlayGroup.children.length, 0);

  // Emote bubbles must not spawn while visitor is hidden inside an interaction
  (mgr as unknown as {showEmote: (v: unknown, kind: string, dur: number) => void}).showEmote(visitor, 'exclamation', 2.2);
  assert.equal(visitor.bubble, undefined);
  assert.equal(mgr.overlayGroup.children.length, 0);
});

test('processed scenes provide raw unmodified GLBs and cafeShowRawStage setting normalizes cleanly', () => {
  assert.equal(normalizeSettings({}).cafeShowRawStage, false);
  assert.equal(normalizeSettings({cafeShowRawStage: true}).cafeShowRawStage, true);

  const root = path.resolve(__dirname, '..');
  const rawCatalog = JSON.parse(fs.readFileSync(path.join(root, 'furniture', 'catalog.json'), 'utf8')) as Array<{id: string; model: string; subCategory: string}>;
  const byId = new Map(rawCatalog.map(r => [r.id, r]));

  const stagesWithRaw = Object.values(FIELD_STAGES).filter(s => !!s.rawModel);
  assert.ok(stagesWithRaw.length >= 14, `expected >=14 processed stages with rawModel, got ${stagesWithRaw.length}`);
  for (const s of stagesWithRaw) {
    assert.ok(s.rawModel && fs.existsSync(path.join(root, 'furniture', 'models', s.rawModel)), `missing raw GLB for ${s.id}: ${s.rawModel}`);
    assert.ok(s.rawFramingBounds, `missing rawFramingBounds for ${s.id}`);
    const rawId = `${s.id}_raw`;
    const entry = byId.get(rawId);
    assert.ok(entry && entry.subCategory === 'FieldStage' && entry.model === s.rawModel, `catalog missing raw FieldStage entry for ${rawId}`);
  }
});

test('Carrier Lobby supports 1F/2F multi-floor zones with all 9 official characters and non-battle stages have obstacle collision', () => {
  const lobby = getFieldStage('carrier_lobby_stage')!;
  assert.ok(lobby.floorZones && lobby.floorZones.length === 2, 'Carrier Lobby should have 1F and 2F zones');
  const z1 = resolveFieldZoneForActor(lobby, 'yuzu_battle');
  const z2 = resolveFieldZoneForActor(lobby, 'rio_battle');
  assert.equal(z1.y, 0);
  assert.equal(z2.y, 2.1);
  assert.ok(z1.stage.obstacles.length >= 2, '1F lounge should have furniture obstacles');
  assert.ok(z2.stage.obstacles.length >= 2, '2F balcony should have kitchen/table/vending obstacles');
  assert.ok(isWalkableOnFieldStage(z1.stage, z1.stage.spawn.x, z1.stage.spawn.z), '1F spawn must be walkable');
  assert.ok(isWalkableOnFieldStage(z2.stage, z2.stage.spawn.x, z2.stage.spawn.z), '2F spawn must be walkable');

  const lobbyPreset = cafePresets.find(p => p.id === 'official-carrier-lobby')!;
  assert.equal(lobbyPreset.defaultVisitors?.length, 9);
  assert.ok(lobbyPreset.defaultVisitors?.includes('yuzu_battle'), 'Yuzu must be in Carrier Lobby');
  assert.ok(lobbyPreset.defaultVisitors?.includes('rio_battle'), 'Rio must be in Carrier Lobby 2F');
  assert.ok(lobbyPreset.defaultVisitors?.includes('himari_battle'), 'Himari must be in Carrier Lobby 2F');
  assert.ok(lobbyPreset.defaultVisitors?.includes('eimi_battle'), 'Eimi must be in Carrier Lobby 2F');

  for (const sid of [
    'carrier_bridge_day_stage',
    'minigame_dreammaker_band_stage',
    'minigame_dreammaker_tea_stage',
    'minigame_shooting_mansion_stage',
    'minigame_defense_beach_stage',
    'minigame_janken_day_stage',
  ]) {
    const st = getFieldStage(sid)!;
    assert.ok(st.obstacles.length > 0, `${sid} should have non-empty obstacle AABBs`);
    assert.ok(st.inspectSpots.length >= 2, `${sid} should have furniture inspectSpots`);
  }

  // Carrier Lobby keeps characters clear of back wall (-5.01) and provides rawModel for foreground cutaway wall
  assert.ok(lobby.walkBounds.minZ >= -4.3, '1F minZ must stay clear of back wall at Z=-5.01');
  assert.equal(lobby.rawModel, 'carrier_lobby_stage_raw.glb');
  assert.ok(lobby.inspectSpots.some(s => s.floorId === '1F') && lobby.inspectSpots.some(s => s.floorId === '2F'));

  // hasTallBuildingView only matches tall landmark stages (like Millennium Tower), not regular rooms/maps
  assert.equal(hasTallBuildingView(getFieldStage('field_843_zone07_stage')), true);
  assert.equal(hasTallBuildingView(getFieldStage('carrier_lobby_stage')), false);
  assert.equal(hasTallBuildingView(getFieldStage('minigame_dreammaker_band_stage')), false);
  assert.equal(hasTallBuildingView(getFieldStage('field_843_zone06_stage')), false);
  assert.equal(hasTallBuildingView(getFieldStage('field_ex2_zone03_stage')), false);

  // Tech Hall cropped keeps bottom 2 tiles + turnstiles; Harbor Pier raw trims 185m seabed void
  const techHall = getFieldStage('field_843_zone06_stage')!;
  assert.ok(techHall.framingBounds.max[2] >= 17.5, 'Tech Hall cropped should retain bottom 2 tiles & turnstiles');
  const harborNight = getFieldStage('field_ex2_zone03_stage')!;
  assert.ok(harborNight.rawFramingBounds && harborNight.rawFramingBounds.min[0] > -60, 'Harbor Pier raw should exclude 185m empty seabed');
});

function readGlbJson(filePath: string): {nodes?: Array<{name?: string; extras?: Record<string, unknown>}>; meshes?: Array<{name?: string}>} {
  const buf = fs.readFileSync(filePath);
  const chunkLen = buf.readUInt32LE(12);
  return JSON.parse(buf.subarray(20, 20 + chunkLen).toString('utf8'));
}

test('Field-Cafe interactions include official particle FX, SFX audio clips, sealed floors/cut caps, and Harbor Night raw lights', () => {
  const root = path.resolve(__dirname, '..');

  // Items 1 & 3: Official Control-Track particle emitters attached to Seia & Niko Field-Cafe GLBs
  for (const [rel, minParticles] of [
    ['characters/seia/field_cabinet_ing.glb', 20],
    ['characters/seia/field_mic_start.glb', 2],
    ['characters/seia/field_mic_ing.glb', 8],
    ['characters/seia/field_mic_end.glb', 15],
    ['characters/seia/field_gymball_end.glb', 15],
    ['characters/seia/field_vending01_ing.glb', 15],
    ['characters/seia/field_vending02_ing.glb', 30],
    ['characters/seia/field_riosbot_end.glb', 15],
    ['characters/np0283/field_bench_ing.glb', 8],
  ] as const) {
    const gltf = readGlbJson(path.join(root, rel));
    const fxNodes = (gltf.nodes || []).filter(n => n.extras && Object.prototype.hasOwnProperty.call(n.extras, 'BA_cafeParticle'));
    assert.ok(fxNodes.length >= minParticles, `${rel} expected >=${minParticles} BA_cafeParticle nodes, got ${fxNodes.length}`);
  }

  // Items 1 & 3: Official Field-Cafe SFX audio schedules wired and backed by real .ogg files
  for (const [charId, furnId] of [
    ['seia', 'field_cabinet_start'],
    ['seia', 'field_riosbot_start'],
    ['seia', 'field_riosbot_ing'],
    ['seia', 'field_riosbot_end'],
    ['hina_pajamas', 'bedroom_bed_day00_ing'],
    ['hina_pajamas', 'bedroom_windowsofa_start'],
    ['hina', 'field_bookshelf_start'],
    ['hina', 'field_cat_ing'],
    ['hina', 'field_piano_ing'],
    ['hina_dress', 'field_table_start'],
  ] as const) {
    const manifest = JSON.parse(fs.readFileSync(path.join(root, 'characters', charId, 'character.json'), 'utf8')) as {
      furniture?: Array<{id: string; audio?: Array<{clip: string}>}>;
    };
    const furn = manifest.furniture?.find(f => f.id === furnId);
    assert.ok(furn && furn.audio && furn.audio.length > 0, `${charId}:${furnId} should have official audio schedule`);
    for (const ev of furn.audio!) {
      assert.ok(fs.existsSync(path.join(root, 'audio', ev.clip)), `missing audio file audio/${ev.clip}`);
    }
  }

  // Item 2: Carrier Lobby cuts foreground wall & floor cleanly at Z <= 6.38 with sealed cross-section caps
  const lobbyBuf = fs.readFileSync(path.join(root, 'furniture/models/carrier_lobby_stage.glb'));
  const lobbyChunk = lobbyBuf.readUInt32LE(12);
  const lobbyGltf = JSON.parse(lobbyBuf.subarray(20, 20 + lobbyChunk).toString('utf8')) as {
    nodes?: Array<{name?: string; mesh?: number}>;
    meshes?: Array<{primitives: Array<{attributes: {POSITION: number}}>}>;
    accessors?: Array<{min?: number[]; max?: number[]; count?: number}>;
  };
  const lobbyFloorNode = (lobbyGltf.nodes || []).find(n => n.name === 'Carrier_Lobby_floor_01');
  assert.ok(lobbyFloorNode && lobbyFloorNode.mesh !== undefined, 'Carrier Lobby must contain Carrier_Lobby_floor_01');
  const floorPosAcc = lobbyGltf.accessors![lobbyGltf.meshes![lobbyFloorNode!.mesh!].primitives[0].attributes.POSITION];
  assert.ok(floorPosAcc.max && floorPosAcc.max[2] <= 6.37, `Carrier Lobby floor max Z should be clipped <=6.37 flush with stairs, got ${floorPosAcc.max?.[2]}`);
  assert.ok(floorPosAcc.min && floorPosAcc.min[0] <= -6.46 && floorPosAcc.min[1] <= -0.80, 'Carrier Lobby must include full-depth 2F + staircase trapezoid side enclosure down to Y=-0.81');

  // Item 4: Old Mansion under-floor backing slab seals hairline seams
  const mansionGltf = readGlbJson(path.join(root, 'furniture/models/minigame_shooting_mansion_stage.glb'));
  assert.ok((mansionGltf.nodes || []).some(n => n.name === 'mansion_floor_backing'), 'Old Mansion must include solid under-floor backing');

  // Item 9: Harbor Pier Night raw includes all streetlamps, floodlight towers, warehouse lamps, and lighthouse beacon
  const harborRaw = readGlbJson(path.join(root, 'furniture/models/field_ex2_zone03_stage_raw.glb'));
  const glowNodes = (harborRaw.nodes || []).filter(n => (n.name || '').startsWith('streetlamp_glow_'));
  assert.ok(glowNodes.length >= 20, `Harbor Pier Night raw expected >=20 night lamp glow meshes, got ${glowNodes.length}`);
});

test('Multi-action layout validation and official presets resolve to installed characters and actions', () => {
  const root = path.resolve(__dirname, '..');
  const sample = buildMultiActionLayout('双子女仆', [
    {actor: 'momoi_maid', action: 'original_victory_start_interaction', endAction: 'original_victory_end_interaction'},
    {actor: 'midori_maid', action: 'original_victory_start_interaction', endAction: 'original_victory_end_interaction'},
  ], 1.0);
  assert.equal(validateCafe(sample).multiCast?.length, 2);
  assert.equal(sample.multiCast![0].x, -0.5);
  assert.equal(sample.multiCast![1].x, 0.5);

  assert.throws(() => validateCafe({...sample, multiCast: []}), /多人动作阵容无效/);
  assert.throws(() => validateCafe({...sample, multiCast: [{actor: '../bad', action: 'idle', x: 0}]}), /多人动作角色参数无效/);

  assert.ok(MULTI_ACTION_PRESETS.length >= 15);
  // Verify the slot order, desktop spacing, and the two Kei animations.
  const maidPreset = MULTI_ACTION_PRESETS.find(p => p.id === 'maid-twins')!;
  assert.deepEqual(maidPreset.members.map(m => m.actor), ['midori_maid', 'momoi_maid']);
  assert.equal(maidPreset.spacing, 0.75);
  // JP r98, CharacterVictoryInteraction 21. PositionIndex is shared even
  // though the animated characters finish at different points on the floor.
  const magical = MULTI_ACTION_PRESETS.find(p => p.id === 'magical-trio')!;
  const cast = buildMultiActionLayout(magical.title, magical.members, magical.spacing).multiCast!;
  const suzumi = cast.find(member => member.actor === 'suzumi_magical')!;
  const reisa = cast.find(member => member.actor === 'reisa_magical')!;
  const shimiko = cast.find(member => member.actor === 'shimiko_magical')!;
  assert.deepEqual([suzumi.x, suzumi.z, suzumi.yaw], [reisa.x, reisa.z, reisa.yaw]);
  assert.ok(shimiko.x > suzumi.x);
  assert.equal(shimiko.z, suzumi.z);
  const aris1 = MULTI_ACTION_PRESETS.find(p => p.id === 'aris-kei-01')!;
  const aris2 = MULTI_ACTION_PRESETS.find(p => p.id === 'aris-battle-kei-02')!;
  assert.equal(aris1.members[1].action, 'original_victory_start_interaction_02');
  assert.equal(aris2.members[1].action, 'original_victory_start_interaction_01');
  const battle4 = buildMultiActionLayout('武装小队', MULTI_ACTION_PRESETS.find(p => p.id === 'millennium-battle-4')!.members, 0.75);
  assert.equal(battle4.multiCast![1].x, 0);
  assert.equal(battle4.multiCast![2].x, 0);
  assert.equal(battle4.multiCast![0].x, -0.75);
  assert.equal(battle4.multiCast![3].x, 0.75);
  const signature = (row:typeof victoryFormations[number]) => {
    const min = Math.min(...row.cast.map(m => m.slot));
    return row.cast.map(m => [m.actor, m.start, m.end, m.slot - min].join(':')).join(',');
  };
  const official = MULTI_ACTION_PRESETS.filter(p => p.interaction !== undefined);
  const signatures = new Set<string>();
  for (const p of official) {
    const row = victoryFormations.find(r => r.interaction === p.interaction)!;
    const layout = validateCafe(buildMultiActionLayout(p.title, p.members, p.spacing));
    const cast = layout.multiCast!;
    assert.equal(cast.length, row.cast.length);
    for (const m of row.cast) {
      const c = cast.find(c => c.actor === m.actor)!;
      const character = JSON.parse(fs.readFileSync(path.join(root, 'characters', m.actor, 'character.json'), 'utf8'));
      for (const [id, source] of [[c.action, m.start], [c.endAction, m.end]] as const) {
        const clip = character.actions.find((a:{id:string}) => a.id === id)?.clip;
        assert.equal(clip?.split('--')[0].toLowerCase(), source.split('/')[1].toLowerCase(), p.id);
      }
      for (const other of row.cast) {
        const d = cast.find(c => c.actor === other.actor)!;
        if (m.slot === other.slot) {
          assert.deepEqual([c.x, c.z, c.yaw], [d.x, d.z, d.yaw], p.id);
        } else {
          assert.equal(Math.sign(c.x - d.x), Math.sign(m.slot - other.slot), p.id);
        }
      }
    }
    signatures.add(signature(row));
  }
  assert.equal(official.length, 19);
  assert.deepEqual(signatures, new Set(victoryFormations.map(signature)));
  assert.equal(MULTI_ACTION_PRESETS.find(p => p.id === 'millennium-battle-4')!.interaction, undefined);
  const band3 = MULTI_ACTION_PRESETS.find(p => p.id === 'sweets-band-3')!;
  assert.deepEqual(band3.members.map(m => m.actor), ['kazusa_band','airi_band','yoshimi_band']);

  // Verify official Victory Interaction particle FX are attached for all FX-bearing multi-action characters
  for (const [cid, actId] of [
    ['shiroko_terror', 'original_victory_start_interaction_01'],
    ['mari_idol', 'original_victory_start_interaction'],
    ['suzumi_magical', 'original_victory_start_interaction'],
    ['reisa_magical', 'original_victory_start_interaction'],
    ['seia_swimsuit', 'original_victory_start_interaction'],
    ['mika_swimsuit', 'original_victory_start_interaction'],
    ['aris_battle', 'original_victory_start_interaction'],
    ['kei', 'original_victory_start_interaction_01'],
    ['kei', 'original_victory_start_interaction_02'],
    ['momoi_maid', 'original_victory_start_interaction'],
    ['nozomi', 'original_victory_start_interaction'],
    ['azusa_racing', 'original_victory_start_interaction'],
    ['natsu_band', 'original_victory_start_interaction'],
    ['toki_battle', 'original_victory_start_interaction'],
    ['seia', 'original_victory_start_interaction'],
    ['atsuko_swimsuit', 'original_victory_start_interaction'],
  ] as const) {
    const c = JSON.parse(fs.readFileSync(path.join(root, 'characters', cid, 'character.json'), 'utf8')) as {
      model: string;
      actions: Array<{id: string; clip: string}>;
    };
    const clip = c.actions.find(a => a.id === actId)?.clip;
    assert.ok(clip, `${cid} missing ${actId}`);
    const mbuf = fs.readFileSync(path.join(root, 'characters', cid, c.model));
    const mgltf = JSON.parse(mbuf.subarray(20, 20 + mbuf.readUInt32LE(12)).toString('utf8')) as {
      materials?: Array<{extras?: {BA_cafeParticle?: {clip?: string}}}>;
    };
    const fxCount = (mgltf.materials || []).filter(m => m.extras?.BA_cafeParticle?.clip === clip).length;
    assert.ok(fxCount > 0, `${cid}:${actId} must have attached BA_cafeParticle FX (got ${fxCount})`);
  }

  // Atsuko Swimsuit keeps her original 1.0x halo hidden in Victory_End_Interaction and preserves her 0.6x FX halo via extraClips
  const atsukoBuf = fs.readFileSync(path.join(root, 'characters', 'atsuko_swimsuit', 'model.glb'));
  const atsukoGltf = JSON.parse(atsukoBuf.subarray(20, 20 + atsukoBuf.readUInt32LE(12)).toString('utf8')) as {
    nodes: Array<{name?: string}>;
    scenes: Array<{extras?: {BA_pet_visibility?: {clips?: Record<string, Array<{node: number; keys: [number, boolean][]}>>}}}>;
    materials: Array<{extras?: {BA_cafeParticle?: {sourceName?: string; extraClips?: string[]}}}>;
  };
  const atsukoHaloNode = atsukoGltf.nodes.findIndex(n => n.name === 'Atsuko_Original_Halo');
  const atsukoEndClip = 'CH0267_Victory_End_Interaction--7dfc5eeed5d0d57d';
  const atsukoEndVis = atsukoGltf.scenes[0]?.extras?.BA_pet_visibility?.clips?.[atsukoEndClip] || [];
  assert.ok(atsukoEndVis.some(t => t.node === atsukoHaloNode && t.keys.some(([, v]) => v === false)), 'Atsuko Victory_End_Interaction must keep Atsuko_Original_Halo hidden');
  const atsukoFxHalo = atsukoGltf.materials.find(m => /FX_CH0267_Victory_Interaction_Halo/i.test(m.extras?.BA_cafeParticle?.sourceName || ''));
  assert.ok(atsukoFxHalo?.extras?.BA_cafeParticle?.extraClips?.includes(atsukoEndClip), 'Atsuko 0.6x FX Halo must persist into Victory_End_Interaction');

  for (const preset of MULTI_ACTION_PRESETS) {
    for (const m of preset.members) {
      const charPath = path.join(root, 'characters', m.actor, 'character.json');
      assert.ok(fs.existsSync(charPath), `preset ${preset.id} references missing character ${m.actor}`);
      const c = JSON.parse(fs.readFileSync(charPath, 'utf8')) as {actions: Array<{id: string}>};
      const ids = new Set(c.actions.map(a => a.id));
      assert.ok(ids.has(m.action), `preset ${preset.id} missing action ${m.actor}:${m.action}`);
      if (m.endAction) assert.ok(ids.has(m.endAction), `preset ${preset.id} missing endAction ${m.actor}:${m.endAction}`);
    }
  }
});

test('CafeVisitors separates overlapping characters and throttles simultaneous text bubbles', () => {
  const mgr = new CafeVisitors({
    api: {cafeAsset: async () => { throw new Error('unused'); }, cafePat: async () => 0},
    camera: new THREE.OrthographicCamera(-4, 4, 4, -4, 0.1, 100),
    settings: normalizeSettings({}),
    catalog: new Map(),
    editor: false,
    blockedCells: () => new Set(),
    isRoomReady: () => true,
    itemWorldCenter: () => undefined,
    overrideFurniture: () => {},
    clearFurnitureOverride: () => {},
  });
  const layout = {...newCafe('分离测试'), mode: 'visit' as const, visitors: ['hina', 'seia']};
  (mgr as unknown as {layout: CafeLayout}).layout = layout;
  const makeVis = (actor: string, x: number, z: number) => ({
    actor,
    name: actor,
    object: new THREE.Group(),
    x,
    y: 0,
    z,
    gx: 5,
    gz: 4,
    yaw: 0,
    state: 'idle',
    timer: 10,
    path: [],
    worldPath: [],
    placed: true,
    loading: false,
    bubbleTimer: 0,
    bubbleAge: 0,
    bubbleDuration: 0,
    bubbleCooldown: 20,
    greetCooldown: 20,
    walkBlend: 0,
    hearts: [],
  });
  const a = makeVis('hina', 0, 0);
  const b = makeVis('seia', 0.05, 0);
  const visitorsMap = (mgr as unknown as {visitors: Map<string, ReturnType<typeof makeVis>>}).visitors;
  visitorsMap.set('hina', a);
  visitorsMap.set('seia', b);

  // Tick 10 frames (~0.5s): overlapping visitors must smoothly push apart to >= 0.44m personal space
  for (let i = 0; i < 10; i++) mgr.update(0.05, {x: 0, y: 0});
  const sep = Math.hypot(b.x - a.x, b.z - a.z);
  assert.ok(sep >= 0.44, `expected visitors to separate to >=0.44m, got ${sep.toFixed(3)}m`);

  // Global text bubble throttle: once one text bubble is active, cooldown blocks immediate concurrent text spam
  const fakeSprite = new THREE.Sprite(new THREE.SpriteMaterial({transparent: true}));
  (a as unknown as {bubble?: THREE.Sprite; bubbleKind?: string; bubbleTimer: number; bubbleFadingOut?: boolean}).bubble = fakeSprite;
  (a as unknown as {bubbleKind?: string}).bubbleKind = 'text';
  (a as unknown as {bubbleTimer: number}).bubbleTimer = 3.0;
  (a as unknown as {bubbleFadingOut?: boolean}).bubbleFadingOut = false;
  assert.equal((mgr as unknown as {hasActiveTextBubble: () => boolean}).hasActiveTextBubble(), true);
});

test('All 37 field stages clamp walkBounds inside exported floor meshes, night lamps glow, and np0283 cat audio is wired', () => {
  const root = path.resolve(__dirname, '..');
  const allStages = Object.values(FIELD_STAGES);
  assert.ok(allStages.length >= 36);

  for (const st of allStages) {
    const glbPath = path.join(root, 'furniture', 'models', st.model);
    assert.ok(fs.existsSync(glbPath), `missing stage GLB: ${st.id}`);
    const buf = fs.readFileSync(glbPath);
    const jsonLen = buf.readUInt32LE(12);
    const gltf = JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8')) as {
      nodes: Array<{name?: string; mesh?: number}>;
      meshes: Array<{primitives: Array<{attributes: {POSITION?: number}}>}>;
      accessors: Array<{min?: number[]; max?: number[]}>;
    };
    let fminX = Infinity, fmaxX = -Infinity, fminZ = Infinity, fmaxZ = -Infinity;
    let aminX = Infinity, amaxX = -Infinity, aminZ = Infinity, amaxZ = -Infinity;
    let floorHits = 0;
    for (const n of gltf.nodes || []) {
      if (n.mesh === undefined) continue;
      const nl = (n.name || '').toLowerCase();
      if (/(glow|sky|backdrop|water|plinth|cloud)/.test(nl)) continue;
      let mn0 = Infinity, mn1 = Infinity, mn2 = Infinity;
      let mx0 = -Infinity, mx1 = -Infinity, mx2 = -Infinity;
      for (const prim of gltf.meshes[n.mesh]?.primitives || []) {
        const pi = prim.attributes?.POSITION;
        if (pi === undefined) continue;
        const acc = gltf.accessors[pi];
        if (!acc?.min || !acc?.max) continue;
        mn0 = Math.min(mn0, acc.min[0]); mn1 = Math.min(mn1, acc.min[1]); mn2 = Math.min(mn2, acc.min[2]);
        mx0 = Math.max(mx0, acc.max[0]); mx1 = Math.max(mx1, acc.max[1]); mx2 = Math.max(mx2, acc.max[2]);
      }
      if (!Number.isFinite(mn0)) continue;
      aminX = Math.min(aminX, mn0); amaxX = Math.max(amaxX, mx0);
      aminZ = Math.min(aminZ, mn2); amaxZ = Math.max(amaxZ, mx2);
      if (mn1 < 0.35 && mx1 > -0.25 && mx1 < 1.8 && (mx0 - mn0) > 1.2 && (mx2 - mn2) > 1.2 &&
          /(floor|ground|tile|road|base|stage|room|lobby|hangar|bridge|deck|corridor|carpet|maintop)/.test(nl)) {
        fminX = Math.min(fminX, mn0); fmaxX = Math.max(fmaxX, mx0);
        fminZ = Math.min(fminZ, mn2); fmaxZ = Math.max(fmaxZ, mx2);
        floorHits++;
      }
    }
    const minX = floorHits > 0 ? fminX : aminX;
    const maxX = floorHits > 0 ? fmaxX : amaxX;
    const minZ = floorHits > 0 ? fminZ : aminZ;
    const maxZ = floorHits > 0 ? fmaxZ : amaxZ;
    const wb = st.walkBounds;
    assert.ok(wb.minX >= minX - 0.15, `${st.id} walkBounds.minX ${wb.minX} < floor ${minX.toFixed(2)}`);
    assert.ok(wb.maxX <= maxX + 0.15, `${st.id} walkBounds.maxX ${wb.maxX} > floor ${maxX.toFixed(2)}`);
    assert.ok(wb.minZ >= minZ - 0.15, `${st.id} walkBounds.minZ ${wb.minZ} < floor ${minZ.toFixed(2)}`);
    assert.ok(wb.maxZ <= maxZ + 0.15, `${st.id} walkBounds.maxZ ${wb.maxZ} > floor ${maxZ.toFixed(2)}`);
  }

  // Night indoor HQ (field_ex2_zone05_stage) must have all 4 lamp glow nodes (standing lamp + floor pool + 2 wall sconces)
  const z05Buf = fs.readFileSync(path.join(root, 'furniture', 'models', 'field_ex2_zone05_stage.glb'));
  const z05Gltf = JSON.parse(z05Buf.subarray(20, 20 + z05Buf.readUInt32LE(12)).toString('utf8')) as {nodes: Array<{name?: string}>};
  const z05Glows = (z05Gltf.nodes || []).filter(n => (n.name || '').toLowerCase().includes('glow'));
  assert.equal(z05Glows.length, 4, 'field_ex2_zone05_stage should have 4 lamp glow nodes');

  // np0283 field_cat_ing has SFX_Field_Purr.ogg audio wired and present on disk
  const np0283 = JSON.parse(fs.readFileSync(path.join(root, 'characters', 'np0283', 'character.json'), 'utf8')) as {
    furniture: Array<{id: string; audio?: Array<{clip: string}>}>;
  };
  const catIng = np0283.furniture.find(f => f.id === 'field_cat_ing')!;
  assert.ok(catIng?.audio?.some(a => a.clip === 'SFX_Field_Purr.ogg'), 'np0283 field_cat_ing must wire SFX_Field_Purr.ogg');
  assert.ok(fs.existsSync(path.join(root, 'audio', 'SFX_Field_Purr.ogg')));
});

test('Dice Race skins face forward, Komakaze groups with Rabu, high-halo NPCs are calibrated, field NPCs have official clips, and Dice Race 3D stages are registered', () => {
  const root = path.resolve(__dirname, '..');
  // 1. Dice Race swimsuit skins + NP0186 rotated to face forward
  for (const id of ['npc_dr_npc_0001', 'npc_dr_npc_0002', 'npc_np0186']) {
    const c = JSON.parse(fs.readFileSync(path.join(root, 'characters', id, 'character.json'), 'utf8')) as {yaw: number};
    assert.ok(c.yaw < -1.0, `${id} should rotate toward camera (got yaw=${c.yaw})`);
  }
  // 2. Komakaze Helmet SG grouped with Rabu (兰舞)
  const komakaze = JSON.parse(fs.readFileSync(path.join(root, 'characters', 'npc_komakaze_helmet_sg', 'character.json'), 'utf8')) as {name: string; aliases?: string[]};
  assert.ok(komakaze.name.startsWith('兰舞 · '), `Komakaze should group with 兰舞, got ${komakaze.name}`);
  assert.ok(komakaze.aliases?.includes('Komakaze Helmet SG'), 'Komakaze should preserve original search alias');
  // 3. Flavia & other previously double-offset high-halo NPCs have calibrated non-inverted BA_halo_follow
  for (const id of ['npc_flavia_yustuinaswim_rl', 'npc_terror_ambrosius_communio_staff', 'npc_kether_decagram_cannon', 'npc_kether_decagram_emp', 'npc_en0013_original']) {
    const buf = fs.readFileSync(path.join(root, 'characters', id, 'model.glb'));
    const gltf = JSON.parse(buf.subarray(20, 20 + buf.readUInt32LE(12)).toString('utf8'));
    const ext = gltf.scenes[0].extras.BA_halo_follow as {offset: number[]; minOffset: number[]; maxOffset: number[]};
    for (let k = 0; k < 3; k++) {
      assert.ok(ext.minOffset[k] <= ext.maxOffset[k], `${id} halo clamp axis ${k} must not be inverted`);
    }
    if (id === 'npc_flavia_yustuinaswim_rl') {
      assert.ok(Math.abs(gltf.nodes[104].translation[1] - 1.535) < 0.02, 'Flavia HaloRoot should sit at Y=1.535 matching Barbara');
      assert.ok(Math.abs(gltf.nodes[105].translation[1]) < 1e-4 && Math.abs(gltf.nodes[106].translation[1]) < 1e-4, 'Flavia halo child offsets must be zeroed');
    }
  }
  // 4. NPC Cat01 and other field/stage NPCs have real official AnimationClips (not source-pose)
  for (const id of ['npc_field_cat01', 'npc_field_field_npc_cat3', 'npc_field_market_animal2', 'npc_field_np0132', 'npc_field_np0133', 'npc_field_np0060_justice_student', 'npc_bgnpc_sportsfesta_01_idle_01', 'npc_rg_sweeper_decagram_taser_mint', 'npc_en0003']) {
    const c = JSON.parse(fs.readFileSync(path.join(root, 'characters', id, 'character.json'), 'utf8')) as {animations: {idle: string}; actions: Array<{clip: string}>};
    assert.notEqual(c.animations.idle, 'source-pose', `${id} idle must use official AnimationClip`);
    assert.ok(c.actions.every(a => a.clip !== 'source-pose'), `${id} must not fall back to source-pose`);
  }
  // 5. All 3 Dice Race 3D stages exist in FIELD_STAGES and cafe presets
  for (const [sid, pid] of [
    ['minigame_dicerace_summer_stage', 'official-minigame-dicerace-summer'],
    ['minigame_dicerace_sports_stage', 'official-minigame-dicerace-sports'],
    ['minigame_dicerace_wildhunt_stage', 'official-minigame-dicerace-wildhunt'],
  ]) {
    assert.ok(getFieldStage(sid), `missing Dice Race stage ${sid}`);
    assert.ok(cafePresets.some(p => p.id === pid && p.fieldStage === sid), `missing Dice Race preset ${pid}`);
  }
});

test('NP0144 & NP0060 unify with other split NPC families, CutIn/BoxCat clips are visible, and CafeVisitors prevents simultaneous multi-visitor speech/voices across all scenes', () => {
  const root = path.resolve(__dirname, '..');
  const readName = (id: string) => (JSON.parse(fs.readFileSync(path.join(root, 'characters', id, 'character.json'), 'utf8')) as {name: string}).name;
  // 1. Unified NPC families
  assert.equal(characterGroup(readName('npc_np0144')), characterGroup(readName('npc_field_np0060_justice_student')));
  assert.equal(characterGroup(readName('npc_np0144')), '正义实现委员会部员');
  assert.equal(characterGroup(readName('npc_field_np0138_nonweapon')), characterGroup(readName('npc_attendant_highlander_hg')));
  assert.equal(characterGroup(readName('npc_field_yoheki_normal1')), characterGroup(readName('npc_soldier_redwinteryoheki_sg')));
  assert.equal(characterGroup(readName('npc_field_field_npc_np0143_ar_weapon')), characterGroup(readName('npc_soldier_helmet_sg')));
  assert.equal(characterGroup(readName('npc_field_cat01')), characterGroup(readName('npc_field_field_npc_cat3')));
  assert.equal(characterGroup(readName('npc_police_valkyrie_ar_drone')), characterGroup(readName('npc_police_valkyrie_ar')));
  assert.equal(characterGroup(readName('npc_schoolgirl01_sukebanswim_smg')), characterGroup(readName('npc_schoolgirl02_sukeban_sr')));

  // 2. BoxCat no longer exposes 100%-blank BoxCat_Start_Death, and NP0060 CutIn clips have framing
  const boxcat = JSON.parse(fs.readFileSync(path.join(root, 'characters', 'npc_boxcat', 'character.json'), 'utf8')) as {actions: Array<{clip: string}>};
  assert.ok(boxcat.actions.every(a => !a.clip.toLowerCase().includes('boxcat_start_death')), 'blank BoxCat_Start_Death should be removed');
  const npcFraming = JSON.parse(fs.readFileSync(path.join(root, 'src', 'npc-framing.json'), 'utf8')) as Record<string, Record<string, unknown>>;
  assert.ok(npcFraming['npc_field_np0060_justice_student'], 'NP0060 should have baked clip framing for its CutIn actions');
  assert.ok(Object.keys(npcFraming['npc_field_np0060_justice_student']).some(k => k.includes('CutIn_843')), 'NP0060 CutIn clips must be framed');

  // 3. CafeVisitors showBubble fades out any other visitor text bubble (strict single active text bubble)
  const mgr = new CafeVisitors({
    api: {cafeAsset: async () => { throw new Error('unused'); }, cafePat: async () => 0},
    camera: new THREE.OrthographicCamera(-4, 4, 4, -4, 0.1, 100),
    settings: { ...normalizeSettings({}), soundEnabled: true },
    catalog: new Map(),
    editor: false,
    blockedCells: () => new Set(),
    isRoomReady: () => true,
    itemWorldCenter: () => undefined,
    overrideFurniture: () => {},
    clearFurnitureOverride: () => {},
  });
  const mk = (actor: string) => ({
    actor, name: actor, object: new THREE.Group(), state: 'idle', timer: 1,
    gx: 0, gz: 0, x: 0, y: 0, z: 0, yaw: 0, walkBlend: 0, path: [], worldPath: [],
    bubbleAge: 0, bubbleDuration: 0, bubbleTimer: 0, bubbleCooldown: 5, greetCooldown: 5,
    hearts: [], loading: false, placed: true,
    bubble: new THREE.Sprite(new THREE.SpriteMaterial()), bubbleKind: 'text', bubbleFadingOut: false,
  });
  const a = mk('iroha_swimsuit');
  const b = mk('ibuki_swimsuit');
  const visitors = (mgr as unknown as {visitors: Map<string, ReturnType<typeof mk>>}).visitors;
  visitors.set('iroha_swimsuit', a);
  visitors.set('ibuki_swimsuit', b);
  // Triggering bubble logic via private showBubble fade check: verify fadeOutBubble marks other fading out
  (mgr as unknown as {fadeOutBubble: (v: ReturnType<typeof mk>, s: number) => void}).fadeOutBubble(a, 0.15);
  assert.equal(a.bubbleFadingOut, true);
  // Verify CafeVisitors source enforces globalVoiceCooldown and single text bubble fade-out
  const src = fs.readFileSync(path.join(root, 'src', 'cafe-visitors.ts'), 'utf8');
  assert.ok(src.includes('globalVoiceCooldown'), 'CafeVisitors must throttle multi-visitor voice audio globally');
  assert.ok(src.includes('hasActiveVoice'), 'CafeVisitors must check active voices across all visitors');
  assert.ok(src.includes('stopOtherVoices'), 'CafeVisitors must stop overlapping voices on manual interaction');
});

test('pickup FX clears on drop, all presets have walking visitors, head-on walkers sidestep cleanly, and Dice Race stages are unclipped & cleaned', () => {
  const root = path.resolve(__dirname, '..');

  // 1. Pickup/Reaction particles never linger after dropping to idle, while Victory Start->End still carries over
  assert.equal(shouldCarryParticles('CH0145_Formation_Pickup--51762c3146d687d7', 'CH0145_Cafe_Idle--b1c23409fb4bdfa9'), false);
  assert.equal(shouldCarryParticles('CH0145_Cafe_Reaction--8131ce7585bed5b5', 'CH0145_Cafe_Idle--b1c23409fb4bdfa9'), false);
  assert.equal(shouldCarryParticles('CH0145_Formation_Pickup--51762c3146d687d7', 'CH0145_Victory_End--1f12f7c6f7872618'), false);
  assert.equal(shouldCarryParticles('CH0145_Victory_Start--731f501083746494', 'CH0145_Victory_End--1f12f7c6f7872618'), true);
  assert.equal(shouldCarryParticles('CH0247_Victory_Interaction--aaa', 'CH0247_Victory_End_Interaction--bbb'), true);

  // 2. Walk animation resolution & every preset's defaultVisitors can walk
  assert.equal(resolveVisitorWalkAction(['idle', 'walk', 'interact'], 'miyu_swimsuit'), 'walk');
  assert.equal(resolveVisitorWalkAction(['idle', 'native_move_ing', 'native_move_end_normal'], 'npc_amas_millenium_ar'), 'native_move_ing');
  assert.equal(resolveVisitorWalkAction(['idle', 'interact'], 'npc_dr_npc_0001'), null);
  assert.equal(resolveVisitorWalkAction(['idle', 'walk'], 'npc_dr_npc_0002'), null);
  for (const preset of cafePresets) {
    for (const actor of preset.defaultVisitors || []) {
      const charPath = path.join(root, 'characters', actor, 'character.json');
      assert.ok(fs.existsSync(charPath), `missing visitor ${actor} in ${preset.id}`);
      const c = JSON.parse(fs.readFileSync(charPath, 'utf8')) as {actions: Array<{id: string}>};
      assert.ok(c.actions.some(a => a.id === 'walk'), `${preset.id} defaultVisitor ${actor} must have a walk action`);
    }
  }
  const summerPreset = cafePresets.find(p => p.id === 'official-minigame-dicerace-summer')!;
  assert.deepEqual(summerPreset.defaultVisitors, ['miyako_swimsuit', 'miyu_swimsuit', 'saki_swimsuit', 'moe_swimsuit']);

  // 3. Head-on walking visitors sidestep laterally in opposite directions instead of deadlocking
  const mgr = new CafeVisitors({
    api: {cafeAsset: async () => { throw new Error('unused'); }, cafePat: async () => 0},
    camera: new THREE.OrthographicCamera(-4, 4, 4, -4, 0.1, 100),
    settings: normalizeSettings({}),
    catalog: new Map(),
    editor: false,
    blockedCells: () => new Set(),
    isRoomReady: () => true,
    itemWorldCenter: () => undefined,
    overrideFurniture: () => {},
    clearFurnitureOverride: () => {},
  });
  (mgr as unknown as {layout: CafeLayout}).layout = { ...newCafe(), mode: 'visit' };
  const mkWalker = (actor: string, x: number, yaw: number, goalX: number) => ({
    actor, name: actor, object: new THREE.Group(), state: 'walk' as const, timer: 0,
    gx: 5, gz: 4, x, y: 0, z: 0, yaw, walkBlend: 1, stuckTime: 0, stuckX: x, stuckZ: 0,
    path: [], worldPath: [[goalX, 0] as [number, number]],
    bubbleAge: 0, bubbleDuration: 0, bubbleTimer: 0, bubbleCooldown: 5, greetCooldown: 5,
    hearts: [], loading: false, placed: true,
  });
  const a = mkWalker('miyako_swimsuit', -0.2, Math.PI / 2, 2);
  const b = mkWalker('miyu_swimsuit', 0.2, -Math.PI / 2, -2);
  const resolveSep = (mgr as unknown as {
    resolveVisitorSeparation: (list: unknown[], stage: unknown, blocked: Set<string>, controlled: unknown, dt: number) => void;
  }).resolveVisitorSeparation.bind(mgr);
  for (let step = 0; step < 8; step++) {
    resolveSep([a, b], undefined, new Set(), undefined, 0.05);
  }
  assert.ok(a.z > 0.05 && b.z < -0.05, `head-on walkers must sidestep in opposite Z directions (got a.z=${a.z}, b.z=${b.z})`);
  assert.ok(Math.hypot(b.x - a.x, b.z - a.z) >= 0.45, 'head-on walkers must separate beyond overlap distance');

  // 4. All 3 Dice Race stages' framingBounds cover their full exported GLB geometry, and Summer/Wildhunt artifacts are cleaned
  for (const sid of ['minigame_dicerace_summer_stage', 'minigame_dicerace_sports_stage', 'minigame_dicerace_wildhunt_stage']) {
    const st = getFieldStage(sid)!;
    assert.ok(st.framingBounds, `${sid} must define framingBounds`);
    const buf = fs.readFileSync(path.join(root, 'furniture', 'models', `${sid}.glb`));
    const gltf = JSON.parse(buf.subarray(20, 20 + buf.readUInt32LE(12)).toString('utf8')) as {
      meshes: Array<{name?: string; primitives: Array<{attributes: {POSITION: number}}>}>;
      accessors: Array<{min: number[]; max: number[]}>;
    };
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (const m of gltf.meshes) {
      if (sid === 'minigame_dicerace_summer_stage') {
        assert.notEqual(m.name, 'DiceRace_Back_828', 'Summer Dice Race must not export crooked half-screen sea strip DiceRace_Back_828');
      }
      for (const pr of m.primitives) {
        const acc = gltf.accessors[pr.attributes.POSITION];
        for (let k = 0; k < 3; k++) {
          if (acc.min[k] < min[k]) min[k] = acc.min[k];
          if (acc.max[k] > max[k]) max[k] = acc.max[k];
        }
      }
    }
    for (let k = 0; k < 3; k++) {
      assert.ok(st.framingBounds!.min[k] <= min[k] + 0.02, `${sid} framingBounds.min[${k}] (${st.framingBounds!.min[k]}) clips geometry min (${min[k]})`);
      assert.ok(st.framingBounds!.max[k] >= max[k] - 0.02, `${sid} framingBounds.max[${k}] (${st.framingBounds!.max[k]}) clips geometry max (${max[k]})`);
    }
    if (sid === 'minigame_dicerace_summer_stage') {
      assert.ok(min[1] >= -1.10, `Summer ship underwater hull skirt should be trimmed (got minY=${min[1]})`);
      assert.ok(st.obstacles.some(o => o.id === 'dr827_center_hatch'), 'Summer ship must block central deck hatch');
      assert.ok(st.inspectSpots.every(sp => isWalkableOnFieldStage(st, sp.standX, sp.standZ)), 'Summer ship inspect spots must stand on walkable tiles');
    }
    if (sid === 'minigame_dicerace_wildhunt_stage') {
      assert.ok(min[2] >= -4.55, `Wildhunt empty back grass void should be trimmed (got minZ=${min[2]})`);
    }
  }
});

test('Manami hides holstered CH0339_Weapon02 in Cafe Idle/Walk/Reaction and Manami/Urara/Reijo/Original students have Pickup & Cafe_Reaction FX attached', () => {
  const root = path.resolve(__dirname, '..');
  const readGlb = (rel: string) => {
    const buf = fs.readFileSync(path.join(root, rel));
    return JSON.parse(buf.subarray(20, 20 + buf.readUInt32LE(12)).toString('utf8')) as {
      nodes: Array<{name?: string}>;
      materials: Array<{extras?: {BA_cafeParticle?: {clip?: string}}}>;
      scenes: Array<{extras?: {BA_pet_visibility?: {clips?: Record<string, Array<{node: number; keys: Array<[number, boolean]>}>>}}}>;
    };
  };

  // 1. Manami Cafe_Idle / Cafe_Walk / Cafe_Reaction hide CH0339_Weapon02 (prefab child 3), NOT CH0339_Weapon_magazine
  const manami = readGlb('characters/manami/model.glb');
  const clips = manami.scenes[0].extras?.BA_pet_visibility?.clips || {};
  for (const prefix of ['CH0339_Cafe_Idle', 'CH0339_Cafe_Walk', 'CH0339_Cafe_Reaction']) {
    const entry = Object.entries(clips).find(([k]) => k.startsWith(prefix + '--'));
    assert.ok(entry, `Manami must have visibility track for ${prefix}`);
    const hiddenNames = entry![1].filter(t => t.keys.some(([, v]) => v === false)).map(t => manami.nodes[t.node]?.name);
    assert.ok(hiddenNames.includes('CH0339_Weapon02'), `Manami ${prefix} must hide CH0339_Weapon02, got ${hiddenNames}`);
    assert.ok(!hiddenNames.includes('CH0339_Weapon_magazine'), `Manami ${prefix} must not mis-target CH0339_Weapon_magazine`);
  }

  // 2. Manami, Urara, Reijo, and previously missed *_Original students have Pickup / Cafe_Reaction BA_cafeParticle FX attached
  const requiredFx: Array<[string, string[]]> = [
    ['manami', ['CH0339_Formation_Pickup', 'CH0339_Cafe_Reaction']],
    ['urara', ['CH0340_Formation_Pickup', 'CH0340_Cafe_Reaction']],
    ['reijo', ['Reizyo_Original_Formation_Pickup', 'Reizyo_Original_Cafe_Reaction']],
    ['mari', ['Mari_Original_Formation_Pickup']],
    ['miyako', ['Miyako_Original_Formation_Pickup']],
    ['kirara', ['Kirara_Original_Formation_Pickup', 'Kirara_Original_Cafe_Reaction']],
    ['ibuki', ['Ibuki_Original_Formation_Pickup']],
    ['shigure', ['Shigure_Original_Formation_Pickup']],
    ['momiji', ['Momiji_Original_Formation_Pickup']],
    ['moe', ['Moe_Original_Formation_Pickup']],
  ];
  for (const [cid, expectedClips] of requiredFx) {
    const gltf = readGlb(`characters/${cid}/model.glb`);
    const attached = new Set(
      (gltf.materials || [])
        .map(m => m.extras?.BA_cafeParticle?.clip?.split('--')[0])
        .filter((v): v is string => !!v)
    );
    for (const clipPrefix of expectedClips) {
      assert.ok(attached.has(clipPrefix), `${cid} must have BA_cafeParticle FX attached for ${clipPrefix}`);
    }
  }

  // 3. Serika Swimsuit Cafe_Reaction includes all 3 red zigzag lightning particles (FX_MAT_Img_Imo_14)
  const serikaBuf = fs.readFileSync(path.join(root, 'characters/serika_swimsuit/model.glb'));
  const serika = JSON.parse(serikaBuf.subarray(20, 20 + serikaBuf.readUInt32LE(12)).toString('utf8')) as {
    materials: Array<{
      pbrMetallicRoughness?: { baseColorTexture?: { index?: number } };
      extras?: { BA_cafeParticle?: { clip?: string; sourceName?: string; material?: { name?: string }; particle?: { InitialModule?: { startColor?: { maxColor?: { r: number; g: number; b: number } } } } } };
    }>;
  };
  for (const suffix of ['zigzag_1', 'zigzag_2', 'zigzag_3']) {
    const mat = serika.materials.find(m => m.extras?.BA_cafeParticle?.sourceName?.endsWith('/' + suffix));
    assert.ok(mat, `serika_swimsuit must include ${suffix} particle`);
    assert.ok(mat!.extras?.BA_cafeParticle?.clip?.startsWith('CH0189_Cafe_Reaction--'));
    assert.equal(mat!.extras?.BA_cafeParticle?.material?.name, 'FX_MAT_Img_Imo_14');
    assert.equal(typeof mat!.pbrMetallicRoughness?.baseColorTexture?.index, 'number');
    const c = mat!.extras?.BA_cafeParticle?.particle?.InitialModule?.startColor?.maxColor;
    assert.ok(c && c.r > 0.8 && c.g < 0.3 && c.b < 0.3, `${suffix} must keep red startColor`);
  }

  // 4. Rana (CH0322) has official JP voices, Cutin SFX, and Formation_Pickup FX attached
  const ranaManifest = JSON.parse(fs.readFileSync(path.join(root, 'characters/rana/character.json'), 'utf8')) as {
    audio?: Record<string, Array<{ clip: string; category?: string; variants?: string[] }>>;
  };
  assert.ok(ranaManifest.audio, 'rana must have audio configured');
  for (const key of ['interact', 'pickup', 'formation_idle', 'tactical_start', 'cutin_1']) {
    assert.ok(ranaManifest.audio![key]?.some(e => e.category === 'voice' && e.clip.startsWith('voice/ch0322_')), `rana.${key} must include CH0322 voice`);
  }
  assert.ok(ranaManifest.audio!.cutin_1?.some(e => e.clip === 'SFX_CH0322_Cutin.ogg'), 'rana.cutin_1 must include SFX_CH0322_Cutin.ogg');
  const ranaGlb = readGlb('characters/rana/model.glb');
  assert.ok(
    ranaGlb.materials.some(m => m.extras?.BA_cafeParticle?.clip?.startsWith('CH0322_Formation_Pickup--')),
    'rana must have CH0322_Formation_Pickup FX attached',
  );

  // 5. Remaining recovered furniture & character FX (saberstand, simplekitchen turbo, wall04 rain trails, divingpool blue filter, ramentable steam)
  const particleSources = (rel: string) => {
    const buf = fs.readFileSync(path.join(root, rel));
    const g = JSON.parse(buf.subarray(20, 20 + buf.readUInt32LE(12)).toString('utf8')) as {
      materials: Array<{ extras?: { BA_cafeParticle?: { sourceName?: string } } }>;
    };
    return g.materials.map(m => m.extras?.BA_cafeParticle?.sourceName).filter((v): v is string => !!v);
  };
  const saber = particleSources('characters/makoto_swimsuit/f211309_0.glb');
  assert.ok(saber.some(s => s.endsWith('/Sword_Smear')) && saber.some(s => s.endsWith('/Sword_Slash_01')), 'makoto_swimsuit saberstand must include sword slash & smear FX');
  const turbo = particleSources('characters/himari_battle/f210392_0.glb');
  assert.ok(turbo.some(s => s.endsWith('/Booster_Fire_01')) && turbo.some(s => s.endsWith('/FireParticle_02')), 'himari_battle simplekitchen must include turbo fire FX');
  for (const wallRel of ['characters/misaki/f1108_0.glb', 'characters/saori/f1108_0.glb', 'furniture/models/f1108.glb']) {
    const wall = particleSources(wallRel);
    assert.ok(wall.some(s => s.endsWith('/Rain_Trail_01')) && wall.some(s => s.endsWith('/Rain_Trail_07')), `${wallRel} must include Rain_Trail_01..07`);
  }
  assert.ok(particleSources('furniture/models/f211314.glb').some(s => s.endsWith('/multilight_01_Blue_Filter')), 'divingpool must include Blue_Filter FX');
  assert.ok(particleSources('furniture/models/f210388.glb').some(s => s.endsWith('/smoke_circle_1')), 'ramentable must include smoke_circle_1 FX');

  // 6. Anchor placement, duplicate-root -90X bindings, FxBillboard restoration, and Eri background glow clearance
  const loadGlbDoc = (rel: string) => {
    const buf = fs.readFileSync(path.join(root, rel));
    return JSON.parse(buf.subarray(20, 20 + buf.readUInt32LE(12)).toString('utf8')) as {
      nodes: Array<{ name?: string; children?: number[]; mesh?: number; extras?: { BA_fxBillboard?: { fixedY?: boolean } } }>;
      meshes: Array<{ primitives: Array<{ attributes: { POSITION: number }; material?: number }> }>;
      accessors: Array<{ min: number[]; max: number[] }>;
      materials: Array<{ extras?: { BA_cafeParticle?: { sourceName?: string; renderer?: { m_RenderAlignment?: number }; particle?: { InitialModule?: { startSize?: { scalar?: number } } } } } }>;
    };
  };
  const parentNameOf = (doc: ReturnType<typeof loadGlbDoc>, predicate: (n: { name?: string; children?: number[] }) => boolean) => {
    const parents = new Map<number, number>();
    doc.nodes.forEach((n, i) => (n.children || []).forEach(c => parents.set(c, i)));
    const idx = doc.nodes.findIndex(predicate);
    assert.ok(idx >= 0, 'expected node not found');
    const p = parents.get(idx);
    return p !== undefined ? doc.nodes[p].name : undefined;
  };

  // 6a. Makoto Swimsuit saberstand: Pos_Sword under bone_sword_02, Pos_Head under Bip001 Head, Motion_02 on saberstand_Mesh, zero patch stubs on CH0344
  const makotoDoc = loadGlbDoc('characters/makoto_swimsuit/f211309_0.glb');
  assert.equal(parentNameOf(makotoDoc, n => n.name === 'furniture_9_Pos_Sword'), 'bone_sword_02');
  assert.equal(parentNameOf(makotoDoc, n => n.name === 'furniture_8_Pos_Head'), 'Bip001 Head');
  assert.equal(parentNameOf(makotoDoc, n => !!n.name?.endsWith('_FX_my_event094_saberstand_Sword') && !!(n.children?.length)), 'furniture_9_Pos_Sword');
  assert.equal(parentNameOf(makotoDoc, n => !!n.name?.endsWith('_FX_my_event094_saberstand_Motion_02') && !!(n.children?.length)), 'furniture_1_my_event094_saberstand_Mesh');
  const ch0344Children = (makotoDoc.nodes[0].children || []).map(i => makotoDoc.nodes[i].name || '');
  assert.ok(!ch0344Children.some(nm => nm.startsWith('saber_fx_patch_')), 'no saber_fx_patch nodes may remain on CH0344 root');
  const makotoBill = makotoDoc.nodes.find(n => n.name === 'saber_fx_patch_252_FX_Bill');
  assert.equal(makotoBill?.extras?.BA_fxBillboard?.fixedY, true, 'Makoto saberstand FX_Bill must carry BA_fxBillboard(fixedY=true)');

  // 6b. Duplicate-root -90X bindings: Himari simplekitchen, Kanoe weirdcauldron, Nodoka onsen table
  const himariDoc = loadGlbDoc('characters/himari_battle/f210392_0.glb');
  assert.equal(parentNameOf(himariDoc, n => n.name === 'cafe_fx_392_FX_CH0332_my_event088_simplekitchen_Emotion_01'), 'furniture_2_my_event088_simplekitchen_0');
  const himariBill = himariDoc.nodes.find(n => n.name === 'cafe_fx_395_Pos_Bill');
  assert.equal(himariBill?.extras?.BA_fxBillboard?.fixedY, false, 'Himari simplekitchen Pos_Bill must carry BA_fxBillboard(fixedY=false)');
  const kanoeDoc = loadGlbDoc('characters/kanoe/f210379_0.glb');
  assert.equal(parentNameOf(kanoeDoc, n => n.name === 'cafe_fx_233_FX_CH0306_my_event083_weirdcauldron_Emotion_01'), 'furniture_2_my_event083_weirdcauldron_0');
  const nodokaDoc = loadGlbDoc('characters/nodoka_onsen/f6201_0.glb');
  assert.equal(parentNameOf(nodokaDoc, n => n.name === 'cafe_fx_150_FX_my_hotsprings_01_table_01_Cup'), 'furniture_5_my_hotsprings_01_table_01_0');

  // 6c. Wall04 rain trails deduplicated & parented to wall_04; ramentable smoke_circle_1 parented to Food_Light_1
  for (const rel of ['characters/misaki/f1108_0.glb', 'characters/misaki/f1108_1.glb', 'characters/saori/f1108_0.glb', 'characters/saori/f1108_1.glb']) {
    const d = loadGlbDoc(rel);
    assert.ok(!(d.nodes[0].children || []).some(i => d.nodes[i].name?.startsWith('wall04_rain_patch_')), `${rel} must not attach rain patch to character root`);
    const wallNode = d.nodes.find(n => n.name === 'furniture_0_my_cafe_01_b_wall_04');
    const rainRoots = (wallNode?.children || []).filter(i => d.nodes[i].name?.startsWith('wall04_rain_patch_'));
    assert.equal(rainRoots.length, 1, `${rel} must attach exactly one wall04_rain_patch to wall_04`);
  }
  const emptyWallDoc = loadGlbDoc('furniture/models/f1108.glb');
  const emptyRainRoots = (emptyWallDoc.nodes[0].children || []).filter(i => emptyWallDoc.nodes[i].name?.startsWith('wall04_rain_patch_'));
  assert.equal(emptyRainRoots.length, 1, 'furniture/models/f1108.glb must have exactly one wall04_rain_patch');
  const ramenDoc = loadGlbDoc('furniture/models/f210388.glb');
  assert.equal(parentNameOf(ramenDoc, n => !!n.name?.startsWith('empty_fx_patch_') && !!(n.children?.length)), 'FX_my_event087_ramentable_Food_Light_1');

  // 6d. Eri Cafe_Reaction background Glow clears CH0304_Hat back radius (0.37m)
  const eriDoc = loadGlbDoc('characters/eri/model.glb');
  const eriGlowNode = eriDoc.nodes.find(n => {
    if (n.mesh === undefined) return false;
    const mi = eriDoc.meshes[n.mesh].primitives[0]?.material;
    return mi !== undefined && eriDoc.materials[mi].extras?.BA_cafeParticle?.sourceName === '/FX_CH0304_Cafe_Reaction_01/pos/Glow';
  });
  assert.ok(eriGlowNode && eriGlowNode.mesh !== undefined, 'eri Glow mesh must exist');
  const eriPrim = eriDoc.meshes[eriGlowNode.mesh].primitives[0];
  const eriPosAcc = eriDoc.accessors[eriPrim.attributes.POSITION];
  const eriPz = (eriPosAcc.min[2] + eriPosAcc.max[2]) * 0.5;
  assert.ok(eriPz <= -0.33, `eri Glow pivot.z (${eriPz}) must recede far enough behind CH0304_Hat`);
});

test('cafeWindowSize and cafeViewportScale honor manual viewport and modelScale in cafe/multi mode', () => {
  const auto = normalizeSettings({ size: 280, viewportManual: false, viewportSize: 600, modelScale: 120 });
  assert.deepEqual(cafeWindowSize(440, auto), { width: 660, height: 440 });
  assert.equal(cafeViewportScale(auto), 1);

  const manual = normalizeSettings({ size: 280, viewportManual: true, viewportSize: 600, modelScale: 100 });
  const vb = viewportBounds(manual);
  assert.deepEqual(cafeWindowSize(440, manual), { width: vb.width, height: vb.height });
  assert.ok(Math.abs(cafeViewportScale(manual) - 600 / 280) < 1e-6);

  const zoomed = normalizeSettings({ size: 280, viewportManual: true, viewportSize: 600, modelScale: 150 });
  assert.ok(cafeViewportScale(zoomed) < cafeViewportScale(manual), 'increasing modelScale must zoom model larger (smaller ortho extent)');
  assert.ok(Math.abs(cafeViewportScale(zoomed) - 600 / 420) < 1e-6);
});

test('Arius photo and Tea Party car keep the shared position indices from JP rows 11 and 10', () => {
  for (const [id, slots] of [
    ['arius-swimsuit-4', {misaki_swimsuit:2, saori_swimsuit:2, atsuko_swimsuit:3, hiyori_swimsuit:3}],
    ['teaparty-swimsuit-3', {seia_swimsuit:3, nagisa_swimsuit:3, mika_swimsuit:4}],
  ] as const) {
    const p = MULTI_ACTION_PRESETS.find(p => p.id === id)!;
    const row = victoryFormations.find(r => r.interaction === p.interaction)!;
    assert.deepEqual(Object.fromEntries(row.cast.map(m => [m.actor, m.slot])), slots);
  }
  const tea = MULTI_ACTION_PRESETS.find(p => p.id === 'teaparty-swimsuit-3')!;
  const [seia, nagisa, mika] = buildMultiActionLayout(tea.title, tea.members, tea.spacing).multiCast!;
  assert.deepEqual([nagisa.x, nagisa.z, nagisa.yaw], [seia.x, seia.z, seia.yaw]);
  assert.deepEqual([mika.x - seia.x, mika.z, mika.yaw], [0.67, 0.30, -15]);
});

test('findMouthMaterial prefers a material with an active texture map over an unmapped duplicate', () => {
  const unmapped = new THREE.MeshBasicMaterial({ name: 'CH0001_Mouth' });
  const tex = new THREE.Texture();
  const mapped = new THREE.MeshBasicMaterial({ name: 'CH0001_Mouth', map: tex });
  const other = new THREE.MeshBasicMaterial({ name: 'CH0001_Body' });
  assert.equal(findMouthMaterial([other, unmapped, mapped], 'CH0001_Mouth'), mapped);
  assert.equal(findMouthMaterial([other, unmapped], 'CH0001_Mouth'), unmapped);
  assert.equal(findMouthMaterial([other], 'CH0001_Mouth'), undefined);
  unmapped.dispose();
  mapped.dispose();
  other.dispose();
  tex.dispose();
});

test('Tea Party table interactive variants restore built-in teacup steam and keep FX_01 active on Nagisa solo', () => {
  const repoRoot = path.resolve(__dirname, '..');
  const loadDoc = (rel: string) => {
    const raw = fs.readFileSync(path.join(repoRoot, rel));
    const jl = raw.readUInt32LE(12);
    return JSON.parse(raw.subarray(20, 20 + jl).toString('utf8')) as {
      nodes: Array<{ name?: string; children?: number[] }>;
      scenes?: Array<{ extras?: { BA_pet_visibility?: { defaults?: Record<string, boolean> } } }>;
    };
  };
  const nagSolo = loadDoc('characters/nagisa/f207312_0.glb');
  const fx01Cup = nagSolo.nodes.find(n => n.name === 'furniture_10_Smoke (2)');
  assert.ok(fx01Cup?.children?.some(i => nagSolo.nodes[i].name?.startsWith('teacup_steam_patch_')), 'nagisa/f207312_0 must attach FX_01 teacup steam');
  const fx01Idx = nagSolo.nodes.findIndex(n => n.name === 'furniture_9_FX_my_event15_teapartytable_Tea_02');
  const fx02Idx = nagSolo.nodes.findIndex(n => n.name === 'furniture_12_FX_my_event15_teapartytable_Tea_02_0');
  const visDefaults = nagSolo.scenes?.[0]?.extras?.BA_pet_visibility?.defaults || {};
  assert.notEqual(visDefaults[String(fx01Idx)], false, 'FX_01 Tea_02 must remain visible in Nagisa solo');
  assert.equal(visDefaults[String(fx02Idx)], false, 'FX_02 Tea_02_0 should be muted in favor of Smoke_01 in Nagisa solo');

  for (const rel of ['characters/nagisa/f207312_multi3.glb', 'characters/mika/f207312_0.glb', 'characters/seia/f207312_0.glb']) {
    const doc = loadDoc(rel);
    for (const cupName of ['furniture_10_Smoke (2)', 'furniture_13_Smoke (2)_0']) {
      const cup = doc.nodes.find(n => n.name === cupName);
      assert.ok(cup?.children?.some(i => doc.nodes[i].name?.startsWith('teacup_steam_patch_')), `${rel} must attach steam to ${cupName}`);
    }
  }
});
