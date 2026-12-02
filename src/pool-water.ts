import * as THREE from 'three';
// MX/Water's authored foam mask and dual wave samples. Equations/transforms
// match its shipped vertex/fragment programs; it has no depth-fade term.
export async function attachPoolWater(material:THREE.MeshBasicMaterial,parser:any,textures:Set<THREE.Texture>){
 const s=material.userData.BA_poolWater;if(!s)return;
 const u:Record<string,THREE.IUniform>={poolTime:{value:0}};
 for(const key of ['_FoamMaskTex','_FoamTex','_WaveTex']){const original=await parser.getDependency('texture',s[key].index);const t=original.clone();t.colorSpace=s[key].srgb?THREE.SRGBColorSpace:THREE.NoColorSpace;t.needsUpdate=true;textures.add(t);u[key]={value:t};u[key+'_ST']={value:new THREE.Vector4(...s[key].st as [number,number,number,number])};}
 for(const key of ['_BaseColor','_FoamColor','_WaveColor','_DeepWaveColor','_MasterColor'])u[key]={value:new THREE.Vector4(...s.colors[key] as [number,number,number,number])};
 for(const key of ['_FoamValue','_WaveInt','_FoamSpeed','_WaveSpeed_A','_WaveSpeed_B'])u[key]={value:s.floats[key]};
 material.transparent=true;material.depthWrite=true;material.blending=THREE.CustomBlending;material.blendSrc=THREE.SrcAlphaFactor;material.blendDst=THREE.OneMinusSrcAlphaFactor;material.blendSrcAlpha=THREE.OneFactor;material.blendDstAlpha=THREE.OneMinusSrcAlphaFactor;
 material.onBeforeCompile=shader=>{
  Object.assign(shader.uniforms,u);
  shader.vertexShader='varying vec2 poolUV;\n'+shader.vertexShader.replace('#include <uv_vertex>','#include <uv_vertex>\npoolUV=vec2(uv.x,1.-uv.y);');
  shader.fragmentShader=`varying vec2 poolUV;
uniform float poolTime,_FoamValue,_WaveInt,_FoamSpeed,_WaveSpeed_A,_WaveSpeed_B;
uniform sampler2D _FoamMaskTex,_FoamTex,_WaveTex;
uniform vec4 _FoamMaskTex_ST,_FoamTex_ST,_WaveTex_ST,_BaseColor,_FoamColor,_WaveColor,_DeepWaveColor,_MasterColor;
vec4 poolSample(sampler2D t,vec2 p){return texture2D(t,vec2(p.x,1.-p.y));}
vec2 poolST(vec2 p,vec4 st){return p*st.xy+st.zw;}
`+shader.fragmentShader.replace('#include <map_fragment>',`
float t=poolTime*.1;
vec2 foamA=poolST(poolUV+vec2(t*_FoamSpeed,-t*_FoamSpeed),_FoamTex_ST);
vec2 foamB=poolST(poolUV+vec2(-t*_FoamSpeed,t*_FoamSpeed),_FoamTex_ST);
vec2 waveA=poolST(poolUV+vec2(t*_WaveSpeed_A,t*_WaveSpeed_B),_WaveTex_ST);
vec2 waveB=poolST(poolUV+vec2(-t*_WaveSpeed_A,-t*_WaveSpeed_B),_WaveTex_ST);
float distortion=poolSample(_WaveTex,waveA).b*_WaveInt*.1;
vec4 wa=poolSample(_WaveTex,waveA+distortion),wb=poolSample(_WaveTex,waveB+distortion);
float wave=wa.r*wb.g;wave*=step(.2,wave);
vec3 deep=wb.g*_DeepWaveColor.rgb;deep*=step(vec3(.1),deep);
float mask=poolSample(_FoamMaskTex,poolST(poolUV,_FoamMaskTex_ST)).r;
float foam=poolSample(_FoamTex,foamA).r*poolSample(_FoamTex,foamB).g*pow(mask,_FoamValue*.6)+pow(mask,_FoamValue);foam*=step(.2,foam);
diffuseColor=(clamp(_BaseColor+foam*_FoamColor,0.,1.)+wave*_WaveColor+vec4(deep,0.))*_MasterColor;
`);
 };
 material.customProgramCacheKey=()=> 'BA-MX-Water-035';material.needsUpdate=true;return(time:number)=>{u.poolTime.value=time;};
}

export interface HarborWaterSpec {
  deepColor: [number, number, number];
  shallowColor: [number, number, number];
  foamColor: [number, number, number];
  sparkleColor: [number, number, number];
  speed?: number;
}

/** Smooth animated world-space ocean shader for Field_Ex2 harbor maps (zero UV tiling repetition). */
export function attachHarborWater(material: THREE.MeshBasicMaterial) {
  const s = material.userData.BA_harborWater as HarborWaterSpec | undefined;
  if (!s) return;
  const u: Record<string, THREE.IUniform> = {
    uHarborTime: { value: 0 },
    uDeepCol: { value: new THREE.Vector3(...s.deepColor) },
    uShallowCol: { value: new THREE.Vector3(...s.shallowColor) },
    uFoamCol: { value: new THREE.Vector3(...s.foamColor) },
    uSparkleCol: { value: new THREE.Vector3(...s.sparkleColor) },
    uWaterSpeed: { value: s.speed ?? 0.55 },
  };
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, u);
    shader.vertexShader =
      'varying vec3 vHarborWorld;\n' +
      shader.vertexShader.replace(
        '#include <begin_vertex>',
        '#include <begin_vertex>\nvHarborWorld = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;',
      );
    shader.fragmentShader =
      `varying vec3 vHarborWorld;
uniform float uHarborTime, uWaterSpeed;
uniform vec3 uDeepCol, uShallowCol, uFoamCol, uSparkleCol;
float baHash21(vec2 p){
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}
float baNoise2(vec2 p){
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float a = baHash21(i), b = baHash21(i + vec2(1.0, 0.0));
  float c = baHash21(i + vec2(0.0, 1.0)), d = baHash21(i + vec2(1.0, 1.0));
  return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}
float baFbmWave(vec2 p){
  float v = 0.0, amp = 0.5;
  mat2 rot = mat2(0.80, -0.60, 0.60, 0.80);
  for(int i = 0; i < 3; i++){
    v += amp * baNoise2(p);
    p = rot * p * 2.03 + vec2(17.1, 31.7);
    amp *= 0.5;
  }
  return v;
}
` +
      shader.fragmentShader.replace(
        '#include <map_fragment>',
        `vec2 wp = vHarborWorld.xz;
float t = uHarborTime * uWaterSpeed;
// Multi-directional domain-warped organic ocean swells (non-periodic across entire harbor)
vec2 drift1 = vec2(t * 0.42, t * 0.28);
vec2 drift2 = vec2(-t * 0.31, t * 0.37);
float warp = baFbmWave(wp * 0.24 + drift1 * 0.65);
float w1 = baFbmWave(wp * 0.42 + drift1 + vec2(warp * 0.9, -warp * 0.7));
float w2 = baFbmWave(wp * 0.68 + drift2 + vec2(-warp * 0.6, warp * 0.8));
float swell = w1 * 0.58 + w2 * 0.42;
// Soft depth gradient: slightly brighter turquoise near pier/seawall, deeper blue toward open sea
float shore = clamp(1.0 - length(max(wp - vec2(2.5, 4.0), vec2(0.0))) / 18.0, 0.0, 1.0);
vec3 col = mix(uDeepCol, uShallowCol, clamp(shore * 0.65 + swell * 0.45, 0.0, 1.0));
// Gentle stylized anime water caustic ribbons & crests
float crest = smoothstep(0.62, 0.82, swell);
float ripple = smoothstep(0.69, 0.86, abs(w1 - w2) * 1.45 + w2 * 0.55);
col = mix(col, uFoamCol, crest * 0.34);
col += uSparkleCol * (ripple * 0.28 + pow(crest, 2.2) * 0.16);
diffuseColor = vec4(col, 1.0);`,
      );
  };
  material.customProgramCacheKey = () => 'BA-Harbor-Water-v1';
  material.needsUpdate = true;
  return (time: number) => {
    u.uHarborTime.value = time;
  };
}
