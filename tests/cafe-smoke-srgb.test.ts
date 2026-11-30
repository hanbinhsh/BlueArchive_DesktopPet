import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {attachCafeSmoke} from '../src/cafe-smoke';
import {attachWaterFx} from '../src/furniture-fx';

test('attachCafeSmoke decodes sRGB step masks on a cloned texture without mutating shared NoColorSpace textures', async () => {
 const shared = new THREE.DataTexture(new Uint8Array([115, 115, 115, 255]), 1, 1);
 shared.colorSpace = THREE.NoColorSpace;
 const parser = {async getDependency(_type: string, _index: number) { return shared; }};
 const depth = {texture: {value: null}, size: {value: new THREE.Vector2(1, 1)}, range: {value: new THREE.Vector2(0.1, 10)}, scale: {value: 1}, required: false};

 const srgbMat = new THREE.MeshBasicMaterial();
 srgbMat.userData.BA_smokeFx = {
  kind: 'step',
  floats: {_Step_Scroll_Use: 1, _Step_Power: 0, _Step_Custom_DataVertex_color_Use: 0, _RGBRGBA: 0, _Multiply: 1, _Vertex_Alpha_Use: 0, _Custom_Data_Mask_Offset_Use: 0, _Custom_Data_Main_Offset_Use: 0, _Mask_Speed_X: 0, _Mask_Speed_Y: 0, _Main_Speed_X: 0, _Main_Speed_Y: 0},
  colors: {_Color: [2, 2, 2, 1]},
  maskTexture: {index: 0, st: [1, 1, 0, 0], srgb: true},
 };
 const srgbTextures = new Set<THREE.Texture>();
 await attachCafeSmoke(srgbMat, parser, srgbTextures, depth);
 const compiled: any = {uniforms: {}, vertexShader: '#include <uv_vertex>\n#include <project_vertex>', fragmentShader: '#include <map_fragment>\n#include <color_fragment>\n#include <premultiplied_alpha_fragment>\n#include <colorspace_fragment>'};
 srgbMat.onBeforeCompile(compiled, {} as any);
 assert.notEqual(compiled.uniforms.maskTex.value, shared);
 assert.equal(compiled.uniforms.maskTex.value.colorSpace, THREE.SRGBColorSpace);
 assert.equal(shared.colorSpace, THREE.NoColorSpace);

 const linearMat = new THREE.MeshBasicMaterial();
 linearMat.userData.BA_smokeFx = {
  kind: 'step',
  floats: {_Step_Scroll_Use: 1, _Step_Power: 0, _Step_Custom_DataVertex_color_Use: 0, _RGBRGBA: 0, _Multiply: 1, _Vertex_Alpha_Use: 0, _Custom_Data_Mask_Offset_Use: 0, _Custom_Data_Main_Offset_Use: 0, _Mask_Speed_X: 0, _Mask_Speed_Y: 0, _Main_Speed_X: 0, _Main_Speed_Y: 0},
  colors: {_Color: [2, 2, 2, 1]},
  maskTexture: {index: 0, st: [1, 1, 0, 0]},
 };
 await attachCafeSmoke(linearMat, parser, new Set<THREE.Texture>(), depth);
 const compiledLinear: any = {uniforms: {}, vertexShader: '#include <uv_vertex>\n#include <project_vertex>', fragmentShader: '#include <map_fragment>\n#include <color_fragment>\n#include <premultiplied_alpha_fragment>\n#include <colorspace_fragment>'};
 linearMat.onBeforeCompile(compiledLinear, {} as any);
 assert.equal(compiledLinear.uniforms.maskTex.value, shared);
 assert.equal(compiledLinear.uniforms.maskTex.value.colorSpace, THREE.NoColorSpace);
});

test('attachWaterFx decodes sRGB step mask and distort textures on clones without mutating shared textures', async () => {
 const shared = new THREE.DataTexture(new Uint8Array([120, 120, 120, 255]), 1, 1);
 shared.colorSpace = THREE.NoColorSpace;
 const parser = {async getDependency(_type: string, _index: number) { return shared; }};
 const mat = new THREE.MeshBasicMaterial();
 mat.userData.BA_waterFx = {
  kind: 'step',
  color: [1, 1, 1, 1],
  floats: {_Step_Scroll_Use: 1, _Step_Power: 0, _Step_Custom_DataVertex_color_Use: 0, _RGBRGBA: 0, _Multiply: 1},
  mainTexture: {index: 0, st: [1, 1, 0, 0]},
  maskTexture: {index: 0, st: [1, 1, 0, 0], srgb: true},
  distortTexture: {index: 0, st: [1, 1, 0, 0], srgb: true},
 };
 await attachWaterFx(mat, parser, new Set<THREE.Texture>());
 const compiled: any = {uniforms: {}, vertexShader: '#include <uv_vertex>', fragmentShader: '#include <map_fragment>\n#include <premultiplied_alpha_fragment>'};
 mat.onBeforeCompile(compiled, {} as any);
 assert.equal(compiled.uniforms.mainTex.value, shared);
 assert.equal(shared.colorSpace, THREE.NoColorSpace);
 assert.notEqual(compiled.uniforms.maskTex.value, shared);
 assert.equal(compiled.uniforms.maskTex.value.colorSpace, THREE.SRGBColorSpace);
 assert.notEqual(compiled.uniforms.distortTex.value, shared);
 assert.equal(compiled.uniforms.distortTex.value.colorSpace, THREE.SRGBColorSpace);
});

test('attachCafeSmoke renders pure-additive AlphaBlend_Add_Distort (startColor.a == 0) with OneFactor/OneFactor and luminance alpha', async () => {
 const shared = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1);
 const parser = {async getDependency() { return shared; }};
 const depth = {texture: {value: null}, size: {value: new THREE.Vector2(1, 1)}, range: {value: new THREE.Vector2(0.1, 10)}, scale: {value: 1}, required: false};
 const mat = new THREE.MeshBasicMaterial();
 mat.userData.BA_smokeFx = {
  kind: 'distort',
  floats: {_Custom_Data_Distort_Power_Use: 1, _Custom_Data_MainMask_Offset_Use: 1, _Dis_Speed_X: -0.5, _Dis_Speed_Y: 0, _Distortion_Power_X: 0.22, _Distortion_Power_Y: 0, _Main_Distortion_Use: 1, _Main_Speed_X: 0, _Main_Speed_Y: 0, _Mask_Distortion_Use: 1, _Mask_Speed_X: 0, _Mask_Speed_Y: 0, _Multiply: 1, _RGBRGBA: 1},
  colors: {_Color: [8, 8, 8, 1]},
  maskTexture: {index: 0, st: [1, 1, 0, 0]},
  distortTexture: {index: 0, st: [1, 1, 0, 0]},
 };
 mat.userData.BA_cafeParticle = {particle: {InitialModule: {startColor: {minMaxState: 0, maxColor: {r: 0.34, g: 0.05, b: 0.75, a: 0}}}}};
 await attachCafeSmoke(mat, parser, new Set<THREE.Texture>(), depth);
 assert.equal(mat.blendSrc, THREE.OneFactor);
 assert.equal(mat.blendDst, THREE.OneFactor);
 const compiled: any = {uniforms: {}, vertexShader: '#include <uv_vertex>\n#include <project_vertex>', fragmentShader: '#include <map_fragment>\n#include <color_fragment>\n#include <premultiplied_alpha_fragment>\n#include <colorspace_fragment>'};
 mat.onBeforeCompile(compiled, {} as any);
 assert.ok(!compiled.fragmentShader.includes('diffuseColor.rgb*=particleColor.a*particleColor.a;'), 'pure-additive AlphaBlend_Add must not zero RGB by startColor.a');
 assert.ok(compiled.fragmentShader.includes('baAddA'), 'pure-additive AlphaBlend_Add must emit luminance alpha for transparent desktop canvas');
});

test('attachCafeSmoke renders pure-additive step, channel, and distort1 (startColor.a == 0) with luminance alpha', async () => {
 const shared = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1);
 const parser = {async getDependency() { return shared; }};
 const depth = {texture: {value: null}, size: {value: new THREE.Vector2(1, 1)}, range: {value: new THREE.Vector2(0.1, 10)}, scale: {value: 1}, required: false};
 for (const cfg of [
  {kind: 'step', floats: {_Step_Scroll_Use: 1, _Step_Custom_DataVertex_color_Use: 0, _Vertex_Alpha_Use: 0, _Multiply: 1, _RGBRGBA: 0}},
  {kind: 'channel', floats: {_SrcBlend: 1, _DstBlend: 1, _RGBRGBA: 0, _Main_Multiply: 1}},
  {kind: 'distort1', floats: {_SrcBlend: 1, _DstBlend: 1, _Alphaclip_Value: 0, _Multiply: 1, _RGBRGBA: 0}},
 ]) {
  const mat = new THREE.MeshBasicMaterial();
  mat.userData.BA_smokeFx = {kind: cfg.kind, floats: cfg.floats, colors: {_Color: [1, 1, 1, 1], _Main_Color: [1, 1, 1, 1], _Add_Color: [0, 0, 0, 0]}};
  mat.userData.BA_cafeParticle = {particle: {InitialModule: {startColor: {minMaxState: 0, maxColor: {r: 0.4, g: 0.8, b: 1, a: 0}}}}};
  await attachCafeSmoke(mat, parser, new Set<THREE.Texture>(), depth);
  assert.equal(mat.blendSrc, THREE.OneFactor, `${cfg.kind} blendSrc`);
  assert.equal(mat.blendDst, THREE.OneFactor, `${cfg.kind} blendDst`);
  const compiled: any = {uniforms: {}, vertexShader: '#include <uv_vertex>\n#include <project_vertex>', fragmentShader: '#include <map_fragment>\n#include <color_fragment>\n#include <premultiplied_alpha_fragment>\n#include <colorspace_fragment>'};
  mat.onBeforeCompile(compiled, {} as any);
  assert.ok(!compiled.fragmentShader.includes('diffuseColor.rgb*=particleColor.a;'), `${cfg.kind} must not zero RGB`);
  assert.ok(!compiled.fragmentShader.includes('diffuseColor.rgb*=(_Vertex_Alpha_Use!=0.?1.:particleColor.a);'), `${cfg.kind} must not zero step RGB`);
  assert.ok(compiled.fragmentShader.includes('baAddA'), `${cfg.kind} must emit luminance alpha`);
 }
});

test('attachCafeSmoke and attachWaterFx fall back zero-scale [NoScaleOffset] ST to identity while keeping 1D strip scales', async () => {
 const shared = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1);
 const parser = {async getDependency() { return shared; }};
 const depth = {texture: {value: null}, size: {value: new THREE.Vector2(1, 1)}, range: {value: new THREE.Vector2(0.1, 10)}, scale: {value: 1}, required: false};
 const smoke = new THREE.MeshBasicMaterial();
 smoke.userData.BA_smokeFx = {
  kind: 'add',
  floats: {_Custom_Data_Offset_Use: 0},
  colors: {_Color: [1, 1, 1, 1]},
  mainTexture: {index: 0, st: [0, 0, 0, 0]},
  maskTexture: {index: 0, st: [0, 3, 0, -1.71]},
 };
 await attachCafeSmoke(smoke, parser, new Set<THREE.Texture>(), depth);
 const compiled: any = {uniforms: {}, vertexShader: '#include <uv_vertex>\n#include <project_vertex>', fragmentShader: '#include <map_fragment>\n#include <color_fragment>\n#include <premultiplied_alpha_fragment>\n#include <colorspace_fragment>'};
 smoke.onBeforeCompile(compiled, {} as any);
 assert.deepEqual(compiled.uniforms.mainST.value.toArray(), [1, 1, 0, 0]);
 assert.deepEqual(compiled.uniforms.maskST.value.toArray(), [0, 3, 0, -1.71]);

 const water = new THREE.MeshBasicMaterial();
 water.userData.BA_waterFx = {
  kind: 'step',
  color: [1, 1, 1, 1],
  floats: {_Mask_Distortion_Use: 0, _Main_Distortion_Use: 1, _Step_Power: 0.311, _Multiply: 1},
  mainTexture: {index: 0, st: [0, 0, 0, 0]},
  maskTexture: {index: 0, st: [1.78, 1, -1, 0]},
 };
 await attachWaterFx(water, parser, new Set<THREE.Texture>());
 const waterCompiled: any = {uniforms: {}, vertexShader: '#include <uv_vertex>', fragmentShader: '#include <map_fragment>\n#include <premultiplied_alpha_fragment>\n#include <colorspace_fragment>'};
 water.onBeforeCompile(waterCompiled, {} as any);
 assert.deepEqual(waterCompiled.uniforms.mainST.value.toArray(), [1, 1, 0, 0]);
 assert.ok(waterCompiled.fragmentShader.includes('+fxTime*fxSpeeds.xy+distortion*uvAdd+'), 'Step_Distort_0 always applies distortion to maskUV per official ps_4_0');
 assert.ok(waterCompiled.fragmentShader.includes('+fxTime*fxMainSpeed+distortion*uvAdd+'), 'Step_Distort_0 always applies distortion to mainUV per official ps_4_0');
});

test('attachCafeSmoke preserves AlphaBlend_Add RGB for partial vertex alpha (0 < a < 1) without pre-dimming', async () => {
 const shared = new THREE.DataTexture(new Uint8Array([255, 255, 255, 255]), 1, 1);
 const parser = {async getDependency() { return shared; }};
 const depth = {texture: {value: null}, size: {value: new THREE.Vector2(1, 1)}, range: {value: new THREE.Vector2(0.1, 10)}, scale: {value: 1}, required: false};
 for (const kind of ['blend', 'mask', 'distort', 'channel'] as const) {
  const mat = new THREE.MeshBasicMaterial();
  mat.userData.BA_smokeFx = {kind, floats: {_Multiply: 1, _RGBRGBA: 1, _SrcBlend: 5, _DstBlend: 10}, colors: {_Color: [1.5, 1.5, 1.5, 1], _Main_Color: [1, 1, 1, 1], _Add_Color: [1, 1, 1, 1]}};
  mat.userData.BA_cafeParticle = {particle: {InitialModule: {startColor: {minMaxState: 0, maxColor: {r: 0.491, g: 0.05, b: 0.069, a: 0.396}}}}};
  await attachCafeSmoke(mat, parser, new Set<THREE.Texture>(), depth);
  const compiled: any = {uniforms: {}, vertexShader: '#include <uv_vertex>\n#include <project_vertex>', fragmentShader: '#include <map_fragment>\n#include <color_fragment>\n#include <premultiplied_alpha_fragment>\n#include <colorspace_fragment>'};
  mat.onBeforeCompile(compiled, {} as any);
  assert.ok(!compiled.fragmentShader.includes('diffuseColor.rgb*=particleColor.a'), `${kind} must not dim RGB by partial vertex alpha`);
  if (kind !== 'channel') {
   assert.ok(compiled.fragmentShader.includes('float baScale='), `${kind} must use baScale for hybrid premultiplied sRGB encoding`);
   assert.ok(!compiled.fragmentShader.includes('gl_FragColor.a=max(gl_FragColor.a,'), `${kind} must not inflate OneMinusSrcAlpha alpha with RGB max (darkens blush)`);
  }
 }
});
