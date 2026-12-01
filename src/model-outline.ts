import * as THREE from 'three';
import { isHaloObject } from './ba-lighting';
import type { OutlineStyle } from './shared';

// Two outline modes:
// 1. 'official' (Blue Archive MX/C-* shaders): extrudes BackSide along pre-baked
//    OL_* smooth normals in TANGENT.xyz, shades with baseMap * _OutlineTint, uses
//    depthWrite=true on Hair_Alpha (MX/C-Hair-Transparent _ZWrite=1) without
//    stencil blocking, and omits Halo/Eyebrow/EyeMouth/Mouth.
// 2. 'wiki' (zh.bluearchive.wiki ModelViewer): pure black ink, width = .002 * %/100.
export function smoothOutlineNormals(geometry:THREE.BufferGeometry){
 if(geometry.hasAttribute('smoothNormal'))return;
 const p=geometry.getAttribute('position');if(!p)return;
 const keys:string[]=[],sums=new Map<string,THREE.Vector3>();
 for(let i=0;i<p.count;i++){
  const key=[p.getX(i),p.getY(i),p.getZ(i)].map(v=>Math.round(v*1e4)).join(',');
  keys.push(key);if(!sums.has(key))sums.set(key,new THREE.Vector3());
 }
 const index=geometry.index,count=index?.count??p.count,a=new THREE.Vector3(),b=new THREE.Vector3(),c=new THREE.Vector3();
 for(let i=0;i+2<count;i+=3){
  const ids=[0,1,2].map(k=>index?index.getX(i+k):i+k);
  a.fromBufferAttribute(p,ids[0]);b.fromBufferAttribute(p,ids[1]).sub(a);c.fromBufferAttribute(p,ids[2]).sub(a);b.cross(c);
  for(const id of ids)sums.get(keys[id])!.add(b);
 }
 for(const normal of sums.values())normal.normalize();
 const data=new Float32Array(p.count*3);for(let i=0;i<p.count;i++)sums.get(keys[i])!.toArray(data,i*3);
 geometry.setAttribute('smoothNormal',new THREE.BufferAttribute(data,3));
}

// Blue Archive OL_* character meshes store pre-baked artist-smoothed outline
// normals inside TANGENT.xyz (mean dot(T, N) ~ 0.3..1.0), whereas ordinary UV
// tangents are perpendicular to NORMAL (mean dot ~ 0).
export function hasBakedOutlineNormal(geometry:THREE.BufferGeometry){
 const t=geometry.getAttribute('tangent'),n=geometry.getAttribute('normal');
 if(!t||!n||t.itemSize<3||t.count!==n.count||t.count===0)return false;
 let dotSum=0,valid=0;
 for(let i=0;i<t.count;i++){
  const tx=t.getX(i),ty=t.getY(i),tz=t.getZ(i);
  const lenSq=tx*tx+ty*ty+tz*tz;
  if(lenSq<.25||lenSq>4)continue;
  dotSum+=tx*n.getX(i)+ty*n.getY(i)+tz*n.getZ(i);
  valid++;
 }
 return valid>0&&dotSum/valid>.15;
}

const vertexShader=`
#include <common>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <clipping_planes_pars_vertex>
#ifdef USE_BAKED_OUTLINE_NORMAL
attribute vec4 tangent;
#else
attribute vec3 smoothNormal;
#endif
uniform float outlineWidth;
varying vec3 outlineWorld;
#if defined(USE_BASE_MAP) || defined(USE_ALPHA_CUTOUT)
varying vec2 vOutlineUv;
#endif
void main(){
 #ifdef USE_BAKED_OUTLINE_NORMAL
 vec3 objectNormal=length(tangent.xyz)>1e-6?normalize(tangent.xyz):vec3(0.);
 #else
 vec3 objectNormal=smoothNormal;
 #endif
 #include <skinbase_vertex>
 #include <skinnormal_vertex>
 float skinScale=length(objectNormal);
 vec3 transformed=position;
 #include <morphtarget_vertex>
 #include <skinning_vertex>
 #if defined(USE_BASE_MAP) || defined(USE_ALPHA_CUTOUT)
 vOutlineUv=uv;
 #endif
 outlineWorld=(modelMatrix*vec4(transformed,1.)).xyz;
 vec4 mvPosition=modelViewMatrix*vec4(transformed,1.);
 vec3 viewNormal=skinScale>1e-6?normalize(normalMatrix*objectNormal):vec3(0.);
 // Our orthographic camera uses the wiki's default 35-degree perspective
 // projection scale, giving the same screen-space width at equal viewport height.
 float depth=isOrthographic?3.171594802/projectionMatrix[1][1]:max(-mvPosition.z,.05);
 // Extrude in view XY (and never pull BackSide vertices forward toward +Z)
 // so interior crease vertices cannot poke through the front hair surface.
 mvPosition.xy+=viewNormal.xy*outlineWidth*depth*smoothstep(.02,.1,skinScale);
 mvPosition.z+=min(viewNormal.z,0.)*outlineWidth*depth*smoothstep(.02,.1,skinScale);
 gl_Position=projectionMatrix*mvPosition;
 #include <clipping_planes_vertex>
}`;

function isHairAlphaOutline(mesh:THREE.Mesh,materials:THREE.Material[],furniture:boolean){
 if(furniture||!materials.length)return false;
 if(materials.some(m=>!m.transparent||!m.colorWrite||m.userData.BA_stencil||m.userData.BA_mirrorSurface||m.userData.BA_cafeParticle||m.userData.BA_waterFx||m.userData.BA_maskedFx||m.userData.BA_smokeFx||m.userData.BA_sourceShader))return false;
 if(materials.every(m=>/(?:^|_)hair_alpha$/i.test(m.name)))return true;
 if(!materials.every(m=>/^CH\d+_Alpha$/i.test(m.name)))return false;
 const skin=mesh as THREE.SkinnedMesh;
 if(!skin.isSkinnedMesh||!skin.skeleton)return false;
 const jAttr=mesh.geometry.getAttribute('skinIndex'),wAttr=mesh.geometry.getAttribute('skinWeight');
 if(!jAttr||!wAttr)return false;
 let hairW=0,totalW=0;
 for(let i=0;i<jAttr.count;i++){
  for(let k=0;k<4;k++){
   const w=wAttr.getComponent(i,k);
   if(w<=.05)continue;
   totalW+=w;
   const bone=skin.skeleton.bones[jAttr.getComponent(i,k)];
   if(bone&&/hair|head/i.test(bone.name))hairW+=w;
  }
 }
 return totalW>0&&hairW/totalW>.5;
}

function isOfficialExcluded(mesh:THREE.Mesh,materials:THREE.Material[],furniture:boolean){
 if(furniture)return false;
 if(isHaloObject(mesh))return true;
 return materials.some(m=>/(?:^|_)(?:halo|eyebrow|eyemouth|mouth)(?:_|$)/i.test(m.name));
}

function officialOutlineTint(materials:THREE.Material[]):THREE.Color{
 const explicit=materials.find(m=>Array.isArray(m.userData.BA_outlineTint))?.userData.BA_outlineTint as number[]|undefined;
 if(explicit&&explicit.length>=3)return new THREE.Color().setRGB(explicit[0],explicit[1],explicit[2],THREE.SRGBColorSpace);
 const names=materials.map(m=>m.name).join(' ');
 // Official Blue Archive _OutlineTint values sampled from MX/C-Hair, MX/C-Face, MX/C-General/Layer4
 if(/(?:^|_)hair(?:_|$)/i.test(names)||/^CH\d+_Alpha$/i.test(names))return new THREE.Color().setRGB(.557,.518,.512,THREE.SRGBColorSpace);
 if(/(?:^|_)face(?:_|$)/i.test(names))return new THREE.Color().setRGB(.538,.424,.424,THREE.SRGBColorSpace);
 return new THREE.Color().setRGB(.491,.447,.447,THREE.SRGBColorSpace);
}

export class ModelOutline{
 readonly meshes:THREE.Mesh[]=[];
 private outlines:{ mesh:THREE.Mesh; material:THREE.ShaderMaterial; furniture:boolean; officialExcluded:boolean }[]=[];
 constructor(root:THREE.Object3D,isFurniture:(mesh:THREE.Mesh)=>boolean = ()=>false){
  const silhouetteMaterials=new Set<THREE.Material>();
  const originals:THREE.Mesh[]=[];root.traverse(o=>{if((o as THREE.Mesh).isMesh&&!o.userData.BA_auxiliary)originals.push(o as THREE.Mesh);});
  for(const mesh of originals){
   const materials=Array.isArray(mesh.material)?mesh.material:[mesh.material];
   const furniture=isFurniture(mesh);
   const hairAlpha=isHairAlphaOutline(mesh,materials,furniture);
   if(!hairAlpha&&materials.some(m=>m.transparent||!m.colorWrite||m.userData.BA_stencil||m.userData.BA_mirrorSurface||m.userData.BA_cafeParticle||m.userData.BA_waterFx||m.userData.BA_fieldOutline||m.userData.BA_fieldBackdrop||m.userData.BA_fieldEmissive||m.userData.BA_additive))continue;
   const bakedNormal=hasBakedOutlineNormal(mesh.geometry);
   if(!bakedNormal){smoothOutlineNormals(mesh.geometry);if(!mesh.geometry.hasAttribute('smoothNormal'))continue;}
   const clip=materials.find(m=>m.userData._BA_clipPlane)?.userData._BA_clipPlane;
   const clipStencil=materials.find(m=>m.userData.BA_clipStencil)?.userData.BA_clipStencil;
   const firstBasic=materials.find(m=>(m as THREE.MeshBasicMaterial).map) as THREE.MeshBasicMaterial|undefined;
   const baseMap=mesh.geometry.hasAttribute('uv')?firstBasic?.map:undefined;
   const baseColor=(materials[0] as THREE.MeshBasicMaterial|undefined)?.color?.clone()??new THREE.Color(1,1,1);
   const tint=officialOutlineTint(materials);
   const uniforms:Record<string,THREE.IUniform>={
    outlineWidth:{value:0},
    uOfficial:{value:0},
    uOutlineTint:{value:tint},
    uBaseColor:{value:baseColor},
   };
   if(clip)uniforms.clipPlane=clip;
   if(baseMap)uniforms.baseMap={value:baseMap};
   const defines:Record<string,string>={};
   if(bakedNormal)defines.USE_BAKED_OUTLINE_NORMAL='';
   if(baseMap)defines.USE_BASE_MAP='';
   if(hairAlpha&&baseMap)defines.USE_ALPHA_CUTOUT='';
   const material=new THREE.ShaderMaterial({
    side:THREE.BackSide,clipping:true,transparent:hairAlpha,uniforms,
    defines:Object.keys(defines).length?defines:undefined,
    vertexShader,
    fragmentShader:`#include <clipping_planes_pars_fragment>
uniform float uOfficial;
uniform vec3 uOutlineTint;
uniform vec3 uBaseColor;
${clip?'uniform vec4 clipPlane;varying vec3 outlineWorld;':''}
${baseMap?'uniform sampler2D baseMap;varying vec2 vOutlineUv;':''}
void main(){
 #include <clipping_planes_fragment>
 ${clip?'if(dot(clipPlane.xyz,outlineWorld)+clipPlane.w<0.)discard;':''}
 ${baseMap?'vec4 tex=texture2D(baseMap,vOutlineUv);':'vec4 tex=vec4(1.);'}
 ${hairAlpha&&baseMap?'if(tex.a<.05)discard;':''}
 vec3 officialColor=tex.rgb*uBaseColor*uOutlineTint;
 gl_FragColor=vec4(mix(vec3(0.),officialColor,uOfficial),1.);
 #include <colorspace_fragment>
}`
   });
   if(clipStencil){material.userData.BA_clipStencil=clipStencil;material.stencilWrite=true;material.stencilRef=clipStencil;material.stencilFunc=THREE.EqualStencilFunc;material.stencilZPass=THREE.KeepStencilOp;material.stencilFail=THREE.KeepStencilOp;material.stencilZFail=THREE.KeepStencilOp;}
   if(hairAlpha){
    // Match Unity MX/C-Hair-Transparent (_ZWrite=1): writing depth on the front
    // bangs prevents the BackSide hull from darkening semi-transparent hair from
    // behind, while allowing overlapping bangs locks to outline cleanly over
    // deeper hair strands without stencil suppression.
    for(const original of materials){
     original.depthWrite=true;
     if(original.alphaTest<.05){original.alphaTest=.05;original.needsUpdate=true;}
    }
    material.depthWrite=false;
   }
   const silhouette=!hairAlpha&&materials.every(m=>m.userData.BA_outlineSilhouette&&(!m.stencilWrite||silhouetteMaterials.has(m)));
   if(silhouette){
    // Sweeper bodies contain very thin, overlapping plates. Protect their
    // visible surfaces before drawing the hull, retaining only its silhouette.
    for(const original of materials){
     original.stencilWrite=true;original.stencilRef=128;original.stencilWriteMask=128;
     original.stencilZPass=THREE.ReplaceStencilOp;
     silhouetteMaterials.add(original);
    }
    material.stencilWrite=true;material.stencilRef=128;material.stencilFuncMask=128;
    material.stencilFunc=THREE.NotEqualStencilFunc;material.stencilWriteMask=0;material.depthWrite=false;
   }
   let hull:THREE.Mesh;
   if((mesh as THREE.SkinnedMesh).isSkinnedMesh){const source=mesh as THREE.SkinnedMesh,skin=new THREE.SkinnedMesh(mesh.geometry,material);skin.bindMode=source.bindMode;skin.bind(source.skeleton,source.bindMatrix);hull=skin;}else hull=new THREE.Mesh(mesh.geometry,material);
   hull.name=mesh.name+'__outline';hull.userData.BA_auxiliary=true;hull.userData.isOutline=true;hull.frustumCulled=false;
   hull.renderOrder=silhouette?1000:hairAlpha?Math.max(mesh.renderOrder,0)+1:-1;
   hull.morphTargetInfluences=mesh.morphTargetInfluences;hull.morphTargetDictionary=mesh.morphTargetDictionary;hull.visible=false;
   // Hulls are visual only; they must not enlarge picking or framing bounds.
   hull.raycast=()=>{};mesh.add(hull);this.meshes.push(hull);
   this.outlines.push({mesh:hull,material,furniture,officialExcluded:isOfficialExcluded(mesh,materials,furniture)});
  }
 }
 apply(enabled:boolean,width:number,furnitureEnabled=enabled,furnitureWidth=width,style:OutlineStyle='wiki'){
  const official=style==='official';
  for(const {mesh,material,furniture,officialExcluded} of this.outlines){
   const percent=furniture?furnitureWidth:width;
   mesh.visible=(furniture?furnitureEnabled:enabled)&&percent>0&&!(official&&officialExcluded);
   material.uniforms.outlineWidth.value=.002*percent/100;
   material.uniforms.uOfficial.value=official?1:0;
  }
 }
 dispose(){for(const {mesh,material} of this.outlines){mesh.removeFromParent();material.dispose();}this.meshes.length=this.outlines.length=0;}
}
