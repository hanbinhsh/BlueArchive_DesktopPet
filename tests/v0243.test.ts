import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { buildFurnitureCatalog, type EmptyFurnitureRecord } from '../src/catalog';
import { defaults, viewportBounds, type Character } from '../src/shared';

const ROOT = path.resolve(__dirname, '..');

function loadGlbJson(relPath: string): any {
  const buf = fs.readFileSync(path.join(ROOT, relPath));
  const jsonLen = buf.readUInt32LE(12);
  return JSON.parse(buf.subarray(20, 20 + jsonLen).toString('utf8'));
}

function loadChar(id: string): Character {
  return JSON.parse(fs.readFileSync(path.join(ROOT, 'characters', id, 'character.json'), 'utf8'));
}

test('both swimsuit Wakamo rigs retain the native halo anchor and transparent parasol depth', () => {
  for (const id of ['wakamo_swimsuit', 'npc_wakamo_swimsuit_original']) {
    const scene=loadGlbJson(`characters/${id}/model.glb`);
    const halo=scene.scenes[0].extras.BA_halo_follow;
    assert.deepEqual(halo.offset.map((v:number)=>Math.abs(v)),[0,0,0]);
    assert.equal(halo.avoidNode,undefined);
    assert.equal(scene.nodes[halo.target].name,'Halo_Position');
    const canopy=scene.materials.filter((m:{name:string})=>/^CH0175_Umbrella_Alpha\d?$/.test(m.name));
    assert.equal(canopy.length,2);
    assert.ok(canopy.every((m:any)=>m.alphaMode==='BLEND'&&m.extras.BA_depthWrite===false));
  }
  const furniture=loadGlbJson('characters/wakamo_swimsuit/f4201_0.glb');
  const canopy=furniture.materials.filter((m:{name:string})=>/^CH0175_Umbrella_Alpha\d?$/.test(m.name));
  assert.equal(canopy.length,2);
  assert.ok(canopy.every((m:any)=>m.alphaMode==='BLEND'&&m.extras.BA_depthWrite===false));
});

test('#3 千禧年双人书桌 (f19307) groups solo + 2-person scenes cleanly without 4-person duplicate', () => {
  const emptyEntries: EmptyFurnitureRecord[] = JSON.parse(
    fs.readFileSync(path.join(ROOT, 'furniture', 'catalog.json'), 'utf8'),
  );
  const costumes = ['asuna_uniform', 'karin_uniform'].map((id) => {
    const c = loadChar(id);
    return { directory: id, name: c.name, furniture: c.furniture || [] };
  });
  const catalog = buildFurnitureCatalog(costumes, emptyEntries);
  const f19307 = catalog.find((f) => f.id === 'f19307');
  assert.ok(f19307);
  assert.equal(f19307.variants.some((v) => !v.multi && v.characterId === 'asuna_uniform'), true);
  assert.equal(f19307.variants.some((v) => !v.multi && v.characterId === 'karin_uniform'), true);
  const multi = f19307.variants.find((v) => v.multi);
  assert.ok(multi);
  assert.equal(multi.partySize, 2);
  assert.equal(multi.participants.length, 2);
  assert.equal(new Set(multi.participants.map((p) => p.characterId)).size, 2);
});

test('#19 viewportBounds separates viewport size & model scale only when viewportManual is enabled', () => {
  const auto = viewportBounds({ ...defaults, size: 300, viewportManual: false, viewportSize: 600, modelScale: 60 });
  assert.equal(auto.viewportBase, 300);
  assert.equal(auto.modelSize, 300);

  const manual = viewportBounds({ ...defaults, size: 300, viewportManual: true, viewportSize: 600, modelScale: 60 });
  assert.equal(manual.viewportBase, 600);
  assert.equal(manual.modelSize, 180);
});

test('shared furniture unifies a missing source-group alias and keeps the full idol concert distinct', () => {
  const costumes = ['mari_idol', 'mine_idol', 'sakurako_idol', 'hanako_swimsuit', 'koharu_swimsuit'].map(directory => {
    const actor = loadChar(directory);
    return { directory, name: actor.name, furniture: actor.furniture || [] };
  });
  const catalog = buildFurnitureCatalog(costumes, []);
  const groupSize = (id: string) => catalog.find(f=>f.id===id)!.variants.filter(v=>v.multi).map(v=>v.participants.length);
  assert.deepEqual(groupSize('f210354'), [3,3]);
  assert.deepEqual(groupSize('f210315'), [2]);
  const labels=catalog.find(f=>f.id==='f210354')!.variants.filter(v=>v.multi).map(v=>v.label);
  assert.equal(labels.filter(label=>label.endsWith('（合演）')).length,1);
  assert.equal(labels.filter(label=>label.endsWith('（短互动）')).length,1);
  const stage = loadChar('mari_idol').furniture!;
  assert.ok(stage.some(f=>f.id==='f210354_0'&&f.note?.includes('4.7 秒')&&f.clickAction==='f210354_2'));
  assert.ok(stage.some(f=>f.id==='f210354_2'&&f.note?.includes('1 分 33 秒')&&f.audio?.some(e=>e.category==='bgm')));
});

test('#21 hanae exposes official Formation Pickup clip as pickup action with pickup voice', () => {
  const hanae = loadChar('hanae');
  const pickup = hanae.actions?.find((a) => a.id === 'pickup');
  assert.ok(pickup);
  assert.ok(pickup.clip.includes('Hanae_Original_Formation Pickup'));
  assert.equal(hanae.audio?.pickup?.some((e) => e.clip.includes('hanae_formation_select')), true);
});

test('#20 & #22 hikari and hibiki_cheerleader action FX use sRGB texture decoding, bilinear samplers & official blush transforms', () => {
  const hikari = loadGlbJson('characters/hikari/model.glb');
  const fxMats = hikari.materials.filter((m: any) => m.extras?.BA_smokeFx);
  assert.ok(fxMats.length > 0);
  assert.equal(fxMats.some((m: any) => m.extras.BA_smokeFx.mainTexture?.srgb === true), true);
  assert.equal(hikari.samplers.some((s: any) => s.magFilter === 9729 && s.minFilter === 9987), true);

  const hibiki = loadGlbJson('characters/hibiki_cheerleader/model.glb');
  const blushL = hibiki.nodes.find((n: any) => n.name.endsWith('_L') && n.name.includes('action_fx'));
  assert.ok(blushL);
  assert.ok(Math.abs(blushL.translation[1] - 0.0857) < 0.002, `expected official Unity blush Y ~0.0857 (no +0.011 offset), got ${blushL.translation[1]}`);

  const miyo = loadGlbJson('characters/miyo/model.glb');
  const miyoBlush = miyo.nodes.find((n: any) => n.name.endsWith('_L Back') && n.name.includes('action_fx'));
  assert.ok(miyoBlush);
  assert.ok(miyoBlush.translation[1] < 0.09, `expected Miyo blush L Back flush on cheek (<0.09), got ${miyoBlush.translation[1]}`);
});

test('#1-#16 empty & interactive furniture GLB invariants hold', () => {
  // #1 打西瓜套装 empty has open-icebox cold mist
  const f210376 = loadGlbJson('furniture/models/f210376.glb');
  assert.equal(f210376.materials.some((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('Icebox_smoke_01')), true);

  // #2 落地窗 empty has translucent lamp cones + rainy night window FX
  const f1108 = loadGlbJson('furniture/models/f1108.glb');
  const stretch = f1108.materials.find((m: any) => m.name === 'FX_MAT_Wall_Stretch_Line_01');
  assert.equal(stretch?.alphaMode, 'BLEND');
  assert.ok((stretch?.pbrMetallicRoughness?.baseColorFactor?.[3] ?? 1) < 0.2);
  assert.equal(f1108.materials.some((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('Wall_Glass_Cloud')), true);

  // #4 白色咖啡桌 empty Smoke_02 bound to FX_my_cafe_01_b_table_01_Smoke_02 node
  const f1100 = loadGlbJson('furniture/models/f1100.glb');
  const smokeNode = f1100.nodes.find((n: any) => n.name === 'FX_my_cafe_01_b_table_01_Smoke_02');
  assert.ok((smokeNode?.children?.length ?? 0) > 0);

  // #5 柏木治愈套装浴缸 megu has furniture_24_smoke enabled
  const megu = loadGlbJson('characters/megu/f6301_0.glb');
  const smokeIdx = megu.nodes.findIndex((n: any) => n.name === 'furniture_24_smoke');
  assert.equal(megu.scenes[0].extras.BA_pet_visibility.defaults[String(smokeIdx)], true);

  // #6 & #15 poolparty f4302 & f4301 empty + tsurugi interactive have BA_poolWater & restored ripple meshes
  const f4302e = loadGlbJson('furniture/models/f4302.glb');
  assert.equal(f4302e.materials.some((m: any) => Boolean(m.extras?.BA_poolWater)), true);
  assert.ok(f4302e.nodes.filter((n: any) => n.name.startsWith('bubble') && n.mesh !== undefined).length >= 8);

  const tsurugi = loadGlbJson('characters/tsurugi_swimsuit/f4302_0.glb');
  assert.ok(tsurugi.nodes.filter((n: any) => n.name.startsWith('cafe_fx_2') && n.mesh !== undefined).length >= 9);

  const f4301e = loadGlbJson('furniture/models/f4301.glb');
  assert.equal(f4301e.materials.some((m: any) => Boolean(m.extras?.BA_poolWater)), true);
  assert.ok(f4301e.nodes.filter((n: any) => n.name.startsWith('bubble') && n.mesh !== undefined).length >= 6);

  // #7 传统格子落地窗 empty hides Izuna_Original_Halo
  const f203303 = loadGlbJson('furniture/models/f203303.glb');
  const haloIdx = f203303.nodes.findIndex((n: any) => n.name.includes('Halo'));
  assert.equal(f203303.scenes[0].extras.BA_pet_visibility.defaults[String(haloIdx)], false);

  // #8 风趣的桥与池塘 stencil equal ref=7 & exact Unity m_SortingFudge layering (Build_Shadow on top)
  const f211308e = loadGlbJson('furniture/models/f211308.glb');
  assert.equal(f211308e.materials.some((m: any) => m.extras?.BA_stencil?.mode === 'not-equal' && m.extras?.BA_stencil?.ref === 4), false);
  const pondByKey = (sub: string) => f211308e.materials.find((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes(sub))?.extras?.BA_cafeParticle?.renderer?.m_SortingOrder;
  assert.ok((pondByKey('Build_Shadow') ?? -99) > (pondByKey('indoorpond_1') ?? 99));
  assert.ok((pondByKey('indoorpond_1') ?? -99) > (pondByKey('Hight_Light_G') ?? 99));

  // #9 满的拉面桌 empty & michiru have official Food_Light_1 vertical steam (smoke_line_2) and NO light_2/light_4 glare
  const f210388e = loadGlbJson('furniture/models/f210388.glb');
  assert.equal(f210388e.materials.some((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('light_2')), false);
  assert.equal(f210388e.materials.some((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('smoke_line_2')), true);
  const michiru = loadGlbJson('characters/michiru_dress/f210388_0.glb');
  assert.equal(michiru.materials.some((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('smoke_line_2')), true);

  // #10 水宫子的淋浴间 Ground_Water_Wave lifted above deck top (0.0493)
  const miyako = loadGlbJson('characters/miyako_swimsuit/f210310_0.glb');
  const waveNode = miyako.nodes.find((n: any) => n.name.includes('Ground_Water_Wave'));
  assert.ok((waveNode?.translation?.[1] ?? 0) > 0.05);

  // #11 随地游水泳池 empty animates FX_D1/D2/D3
  const f210372 = loadGlbJson('furniture/models/f210372.glb');
  const fxD1 = f210372.nodes.findIndex((n: any) => n.name === 'FX_D1');
  assert.equal(f210372.animations[0].channels.some((c: any) => c.target.node === fxD1 && c.target.path === 'translation'), true);

  // #12 万魔殿公告板 empty strips erroneous *_Mesh rotation channel
  const f210356 = loadGlbJson('furniture/models/f210356.glb');
  const nbMesh = f210356.nodes.findIndex((n: any) => n.name === 'my_event074_noticeboard_Mesh');
  assert.equal(f210356.animations[0].channels.some((c: any) => c.target.node === nbMesh && c.target.path === 'rotation'), false);

  // #13 夏日色彩水枪架 empty restores full 8450+96 triangles
  const f210371 = loadGlbJson('furniture/models/f210371.glb');
  const rackNode = f210371.nodes.find((n: any) => n.mesh !== undefined && n.skin !== undefined);
  assert.ok(rackNode);
  const rackMesh = f210371.meshes[rackNode.mesh];
  assert.equal(f210371.accessors[rackMesh.primitives[0].indices].count / 3, 8450);

  // #14 阳光花水池 empty matches translucent water alpha 0.19
  const f13302 = loadGlbJson('furniture/models/f13302.glb');
  const sunWater = f13302.materials.find((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('FX_my_sunshineresort_01_pool_01'));
  assert.ok(Math.abs((sunWater?.extras?.BA_smokeFx?.colors?._Main_Color?.[3] ?? 1) - 0.19) < 0.01);

  // #16 运输船窗 empty clips sky to stencil == 7
  const f210394 = loadGlbJson('furniture/models/f210394.glb');
  assert.equal(f210394.materials.some((m: any) => m.extras?.BA_stencil?.mode === 'equal' && m.extras?.BA_stencil?.ref === 7), true);
  assert.equal(f210394.materials.some((m: any) => m.extras?.BA_clipStencil === 7), true);
});

test('v0.2.44 follow-up fixes: mixStartColor blush, bathtub steam, Kisaki/Shun water, ramen vertical steam', () => {
  // #1 Miyo, Aoba, Aris Maid blush colors restored from mixStartColor MonoBehaviour (no black blush!)
  for (const cid of ['miyo', 'aoba', 'aris_maid', 'eri']) {
    const doc = loadGlbJson(`characters/${cid}/model.glb`);
    const blushMats = doc.materials.filter((m: any) => {
      const sn = m.extras?.BA_cafeParticle?.sourceName || '';
      const mn = m.extras?.BA_cafeParticle?.material?.name || '';
      return /shy|l back|r back|l_glow|r_glow/i.test(sn + ' ' + mn);
    });
    assert.ok(blushMats.length > 0, `${cid} should have blush mats`);
    for (const m of blushMats) {
      const sc = m.extras.BA_cafeParticle.particle.InitialModule.startColor.maxColor;
      assert.ok(sc.r > 0.3, `${cid} ${m.extras.BA_cafeParticle.sourceName} blush red should be > 0.3, got ${sc.r}`);
    }
  }

  // #2 Bathtub empty & Megu Bath_Smoke_02 matches Shigure Bath_Smoke_01 speed/opacity/color
  for (const rel of ['furniture/models/f6301.glb', 'characters/megu/f6301_0.glb']) {
    const doc = loadGlbJson(rel);
    const sm = doc.materials.find((m: any) => m.name === 'FX_MAT_Cafe_Bath_Smoke_02');
    assert.ok(sm);
    assert.ok(Math.abs(sm.extras.BA_smokeFx.floats._Multiply - 0.55) < 0.01);
    assert.ok(Math.abs(sm.extras.BA_smokeFx.floats._Dis_Speed_Y - 0.2) < 0.01);
    assert.ok(sm.extras.BA_renderOrder >= 3000000010);
  }

  // #3 & #6 Kisaki fancypond: linear water color, indoorpond_1 & Wave_Loop sRGB textures matching Unity m_ColorSpace=1, Build_Shadow > indoorpond_1 > Hight_Light_G
  const kisaki = loadGlbJson('characters/kisaki_swimsuit/f211308_0.glb');
  const kWater = kisaki.materials.find((m: any) => m.name === 'my_event093_fancypond_water');
  assert.ok(kWater && kWater.pbrMetallicRoughness.baseColorFactor[3] <= 0.065);
  const kPond1 = kisaki.materials.find((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('indoorpond_1'));
  assert.equal(kPond1?.extras?.BA_smokeFx?.mainTexture?.srgb, true);
  assert.equal(kPond1?.extras?.BA_smokeFx?.maskTexture?.srgb, true);
  assert.equal(kPond1?.extras?.BA_smokeFx?.distortTexture?.srgb, true);
  assert.equal(kPond1?.extras?.BA_cafeParticle?.renderer?.m_ApplyActiveColorSpace, true);
  const kWave1 = kisaki.materials.find((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('Wave_Loop_1'));
  const kWave2 = kisaki.materials.find((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('Wave_Loop_2_Pillar'));
  assert.equal(kWave1?.extras?.BA_waterFx?.maskTexture?.srgb, true);
  assert.equal(kWave1?.extras?.BA_waterFx?.distortTexture?.srgb, true);
  assert.equal(kWave2?.extras?.BA_waterFx?.maskTexture?.srgb, true);
  assert.equal(kWave2?.extras?.BA_waterFx?.distortTexture?.srgb, true);
  const kOrd = (sub: string) => kisaki.materials.find((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes(sub))?.extras?.BA_cafeParticle?.renderer?.m_SortingOrder;
  assert.equal(kOrd('Build_Shadow'), 4);
  assert.equal(kOrd('Wave_Loop_1'), 2);
  assert.equal(kOrd('Hight_Light_G'), -2);

  // #6 Shun dioramapool: linear water _DepthColor, sRGB mainTexture, linear startColor, & duplicate d02/pos meshes stripped
  const shun = loadGlbJson('characters/shun_swimsuit/f211307_0.glb');
  const sWater = shun.materials.find((m: any) => m.name === 'my_event093_dioramapool_water');
  assert.ok(sWater && sWater.pbrMetallicRoughness.baseColorFactor[0] < 0.05);
  const inWater1 = shun.materials.find((m: any) => m.extras?.BA_cafeParticle?.sourceName?.includes('In_Water_01'));
  assert.equal(inWater1?.extras?.BA_smokeFx?.mainTexture?.srgb, true);
  assert.equal(inWater1?.extras?.BA_cafeParticle?.renderer?.m_ApplyActiveColorSpace, true);
  const dupUsed = shun.nodes.filter((n: any) => n.mesh !== undefined && shun.meshes[n.mesh].primitives.some((p: any) => {
    const src = shun.materials[p.material]?.extras?.BA_cafeParticle?.sourceName || '';
    return src.startsWith('/FX_my_event093_dioramapool_02/pos/');
  }));
  assert.equal(dupUsed.length, 0);
});

test('npc_plana_sd uses true bind-pose 3D chibi sculpt (~0.95m), uniform bone scales, and full SD + Shittim actions', () => {
  const manifest = loadChar('npc_plana_sd');
  assert.equal(manifest.name, '普拉娜 · SD');
  assert.equal(manifest.modelKind, 'sd');
  assert.equal(manifest.yaw, 0);
  assert.equal(manifest.animations.idle, 'Plana_SD_Cafe_Idle');
  assert.equal(manifest.animations.interact, 'Plana_SD_Cafe_Reaction');
  // The two blinks are part of the idle timeline. A separate timer would
  // interrupt the loop and restart the breathing and hair animation.
  assert.equal(manifest.idleBlink, undefined);

  const actionIds = new Set((manifest.actions || []).map((a) => a.id));
  for (const required of ['idle', 'interact', 'walk', 'pickup', 'cafe_blink', 'shittim_idle', 'shittim_interact', 'smile']) {
    assert.ok(actionIds.has(required), `missing required action ${required}`);
  }

  const doc = loadGlbJson('characters/npc_plana_sd/model.glb');
  assert.equal(doc.animations.length, 13);
  const idle = doc.scenes[0].extras.BA_pet_visibility.clips[manifest.animations.idle];
  const lids = idle.find((track: {node:number}) => doc.nodes[track.node].name === 'Plana_Original_FaceEmo02');
  assert.deepEqual(lids.keys.map(([,visible]:[number,boolean]) => visible), [false,true,false,true,false]);

  // Every skeleton bone must have clean unit rest scale (no lazy non-uniform bone-scale shear hacks!)
  const headNode = doc.nodes.find((n: any) => n.name === 'Bip001 Head');
  assert.ok(headNode);
  assert.deepEqual(headNode.scale || [1, 1, 1], [1, 1, 1]);
  for (const n of doc.nodes) {
    if (n.scale) {
      for (const c of n.scale) {
        assert.ok(Math.abs(c - 1) < 1e-4, `node ${n.name} should have unit bind scale, got ${n.scale}`);
      }
    }
  }

  // Body mesh sculpted into official ~0.95m BA SD metric proportions (not 1.8m-2.4m adult height)
  const bodyNode = doc.nodes.find((n: any) => n.name === 'Plana_Original_Body' && n.mesh !== undefined);
  const bodyPosAcc = doc.accessors[doc.meshes[bodyNode.mesh].primitives[0].attributes.POSITION];
  const heightSpan = Math.max(
    bodyPosAcc.max[1] - bodyPosAcc.min[1],
    bodyPosAcc.max[2] - bodyPosAcc.min[2],
  );
  assert.ok(heightSpan > 0.75 && heightSpan < 1.15, `expected official ~0.95m SD body height span, got ${heightSpan}`);
  assert.ok(fs.existsSync(path.join(ROOT, 'characters/npc_plana_sd/thumbnail.png')));
});
