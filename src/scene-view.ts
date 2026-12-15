import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { SkinnedPicker } from './skinned-picking';
import { mouthTransform,type Character,type Furniture,type Settings } from './shared';
import { effectiveSpeed } from './activities';
import { EyeFollower } from './eyes';
import { HaloFollower } from './halo';
import { propBones } from './prop-transitions';
import { PoseTransition } from './pose-transition';
import { attachWaterFx } from './furniture-fx';
import { attachCafeSmoke,type CafeDepth } from './cafe-smoke';
import { ModelOutline } from './model-outline';
import { attachColourMaterial } from './colour-material';
import { CafeParticle,particleLoopWaves } from './cafe-particles';
import { ParticleTransforms } from './particle-transforms';
import { CafeTrail } from './cafe-trails';
import { attachLiquidReceiver } from './liquid-receiver';
import { defaultCameraFrame,sampleCamera,visiblePoseBounds,type CameraFrame,type ClipFraming } from './framing';
import npcFraming from './npc-framing.json';
import { updateFxBillboard } from './fx-billboard';
import { attachHarborWater,attachPoolWater } from './pool-water';
import { PlanarMirror } from './mirror-surface';
import { AudioPlayer } from './audio-player';
import { attachBaToonLighting,createBaLightUniforms,isHaloObject,lightDirectionFromAngles,resolveCafeDaylight,type BaLightOverride,type BaLightUniforms } from './ba-lighting';
type VisibilityTrack = {node:number;keys:[number,boolean][]};
type BoundTracks = {object:THREE.Object3D;keys:VisibilityTrack['keys']}[];
// A furniture interaction can return many times in a playlist. Retain only
// the measured box, keyed by the actual GLB and animation set, never a scene.
const furnitureBounds = new Map<string, THREE.Box3>();
async function framingKey(model:ArrayBuffer, initial:string, clips:string[]) {
 if(!globalThis.crypto?.subtle)return;
 const digest=await crypto.subtle.digest('SHA-256',model);
 return JSON.stringify([Array.from(new Uint32Array(digest)),initial,clips]);
}
const npcFrames=npcFraming as unknown as Record<string,Record<string,ClipFraming>>;
const isCameraPath=(frame:ClipFraming):frame is CameraFrame[]=>Array.isArray(frame[0]);
export function shouldCarryParticles(prevClipName:string,nextClipName:string):boolean{
 if(!prevClipName||!nextClipName||prevClipName===nextClipName)return false;
 if(/pickup|reaction/i.test(prevClipName))return false;
 return /(?:victory|start|interaction)/i.test(prevClipName)&&/end/i.test(nextClipName);
}
export function findMouthMaterial(materials:Iterable<THREE.Material>,name:string):THREE.MeshBasicMaterial|undefined{
 let fallback:THREE.MeshBasicMaterial|undefined;
 for(const mat of materials){
  if(mat.name!==name)continue;
  const basic=mat as THREE.MeshBasicMaterial;
  if(basic.map)return basic;
  fallback??=basic;
 }
 return fallback;
}
async function decodeEmbeddedTexture(model:ArrayBuffer,json:any,textureIndex:number):Promise<THREE.Texture|null>{
 const texDef=json?.textures?.[textureIndex];
 const imgDef=texDef!==undefined?json?.images?.[texDef.source]:undefined;
 const bv=imgDef&&Number.isInteger(imgDef.bufferView)?json?.bufferViews?.[imgDef.bufferView]:undefined;
 if(!bv)return null;
 const view=new DataView(model);
 const jsonLen=view.getUint32(12,true);
 const binStart=20+jsonLen+8;
 const start=binStart+(bv.byteOffset||0);
 const end=start+(bv.byteLength||0);
 if(end>model.byteLength)return null;
 const blob=new Blob([new Uint8Array(model,start,bv.byteLength)],{type:imgDef.mimeType||'image/png'});
 const url=URL.createObjectURL(blob);
 try{
  const img=await new Promise<HTMLImageElement>((resolve,reject)=>{
   const el=new Image();
   el.onload=()=>resolve(el);
   el.onerror=()=>reject(new Error('Image decode failed'));
   el.src=url;
  });
  const texture=new THREE.Texture(img);
  texture.flipY=false;
  texture.colorSpace=THREE.SRGBColorSpace;
  texture.wrapS=THREE.RepeatWrapping;
  texture.wrapT=THREE.RepeatWrapping;
  texture.needsUpdate=true;
  return texture;
 }catch{
  return null;
 }finally{
  URL.revokeObjectURL(url);
 }
}
export class SceneView {
 readonly scene=new THREE.Scene();readonly camera=new THREE.OrthographicCamera(-1,1,1,-1,.01,120);readonly root=new THREE.Group();
 readonly actions=new Map<string,THREE.AnimationClip>();
 readonly audio:AudioPlayer;
 mixer!:THREE.AnimationMixer;active!:THREE.AnimationAction;idle!:THREE.AnimationAction;eye!:EyeFollower;poseTransition!:PoseTransition;
 private propMeshes:string[]=[];
 character!:Character;furniture?:Furniture;finished=false;actionId='idle';mouthTile:number|null=null;mouthFlipped=false;
 private mouths:{spec:NonNullable<Character['mouth']>;map:THREE.Texture}[]=[];
 private halos:HaloFollower[]=[];
 private vis=new Map<number,THREE.Object3D>();
 private defaults:{object:THREE.Object3D;visible:boolean}[]=[];
 private tracks=new Map<string,BoundTracks>();
 private idleTracks?:BoundTracks;
 private fxUpdates:((time:number,clipTime?:number)=>void)[]=[];private mouthLooped=false;private ambientLoopOffset=0;
 private particles:CafeParticle[]=[];private outline?:ModelOutline;
 private baLight:BaLightUniforms=createBaLightUniforms(true);
 private trails:CafeTrail[]=[];
 private mirrors:PlanarMirror[]=[];
 private billboards:THREE.Object3D[]=[];
 private reactionBubble?:{group:THREE.Group;anchor:THREE.Object3D;clip:string;start:number;end:number};
 private fxMeshes:THREE.Mesh[]=[];private softParticles:THREE.Mesh[]=[];
 private hitMeshes:THREE.Mesh[]=[];
 private hitResults:THREE.Intersection[]=[];
 private lastHit?:THREE.Mesh;
 private pickers=new WeakMap<THREE.SkinnedMesh,SkinnedPicker>();
 private boundsRevision=new WeakMap<THREE.Mesh,number>();
 private poseRevision=0;
 private compiled=false;
 private depth:CafeDepth={texture:{value:null},size:{value:new THREE.Vector2()},range:{value:new THREE.Vector2(.01,100)},scale:{value:1},required:false};
 private depthTarget?:THREE.WebGLRenderTarget;
 private fading?:THREE.AnimationAction;private fadeLeft=0;private blinkElapsed=0;private turnTarget:number|null=null;
 private carryClip?:{name:string;time:number;remaining:number};
 private cameraBlend?:{target:CameraFrame;from:CameraFrame;elapsed:number;duration:number};
 private cameraPath?:CameraFrame[];
 private walkStrideWorld=0.87;
 private geometries=new Set<THREE.BufferGeometry>();private materials=new Set<THREE.Material>();private textures=new Set<THREE.Texture>();private skeletons=new Set<THREE.Skeleton>();
 readonly durations:Record<string,number>={};
 private actionDurations:Record<string,number>={};
 private animationNames:string[]=[];
 meshes=0;bones=0;disposed=false;
 constructor(audioLoader?:(clip:string)=>Promise<ArrayBuffer|null>){this.audio=new AudioPlayer(audioLoader);}
 private roomCamera?:THREE.OrthographicCamera;
 static async create(payload:{character:Character;furniture?:Furniture;model:ArrayBuffer},settings:Settings,audioLoader?:(clip:string)=>Promise<ArrayBuffer|null>,roomCamera?:THREE.OrthographicCamera,activeClips?:Set<string>):Promise<SceneView>{
  let lastError:unknown;
  for(let attempt=0;attempt<2;attempt++){
   const v=new SceneView(audioLoader);v.roomCamera=roomCamera;
   try{await v.load(payload,settings,activeClips);return v;}
   catch(e){
    v.dispose();
    lastError=e;
    if(attempt===0&&typeof setTimeout==='function'){
     await new Promise(r=>setTimeout(r,120));
     continue;
    }
    throw e;
   }
  }
  throw lastError;
 }
 private async load({character,furniture,model}:{character:Character;furniture?:Furniture;model:ArrayBuffer},settings:Settings,activeClips?:Set<string>){
  this.character=character;this.furniture=furniture;
  // Plugin registration runs after JSON decoding, before the parser starts
  // resolving external resources. Validate the same document we will use.
  const loader=new GLTFLoader().register(({json})=>{
   if([...(json.images||[]),...(json.buffers||[])].some(i=>i.uri))throw Error('角色资源必须内嵌贴图');
   return {name:'BA_embedded_only'};
  });
  const gltf=await loader.parseAsync(model,''),json=gltf.parser.json;
  this.root.add(gltf.scene);this.scene.add(this.root);
  this.scene.matrixWorldAutoUpdate=false;this.camera.position.set(0,1,24);this.camera.lookAt(0,1,0);
  let particleTransforms:ParticleTransforms|undefined;
  const pendingParticles:{mesh:THREE.Mesh;material:THREE.MeshBasicMaterial}[]=[];
  const inactiveParticleMats=new Set<THREE.Material>();
  gltf.scene.traverse(o=>{
   if(o.userData.BA_fxBillboard)this.billboards.push(o);
   if((o as THREE.Bone).isBone)this.bones++;
   const mesh=o as THREE.Mesh;if(!mesh.isMesh)return;this.meshes++;mesh.frustumCulled=false;this.geometries.add(mesh.geometry);
   if((o as THREE.SkinnedMesh).isSkinnedMesh)this.skeletons.add((o as THREE.SkinnedMesh).skeleton);
   const mats=Array.isArray(mesh.material)?mesh.material:[mesh.material];
   if(activeClips&&mats.length>0&&mats.every(m=>{const cp=m.userData.BA_cafeParticle||m.userData.BA_cafeTrail;return !!cp&&cp.clip&&!activeClips.has(cp.clip)&&!(Array.isArray(cp.extraClips)&&cp.extraClips.some((c:string)=>activeClips.has(c)));})){
    mesh.visible=false;mesh.userData.BA_auxiliary=true;
    for(const m of mats){inactiveParticleMats.add(m);this.materials.add(m);}
    return;
   }
   for(const m of mats){this.materials.add(m);for(const value of Object.values(m))if(value instanceof THREE.Texture)this.textures.add(value);
    if(m.userData.BA_depthWrite===false)m.depthWrite=false;
    if(m.userData.BA_cullFront===true)m.side=THREE.BackSide;
    if(m.userData.BA_additive){m.blending=THREE.AdditiveBlending;m.transparent=true;m.depthWrite=false;}
    if(Number.isFinite(m.userData.BA_renderOrder))mesh.renderOrder=m.userData.BA_renderOrder;
    if(m.userData.BA_smokeFx?.kind==='channel')mesh.geometry.setAttribute('fxSecondUV',mesh.geometry.getAttribute('uv1')||mesh.geometry.getAttribute('uv')||new THREE.BufferAttribute(new Float32Array(mesh.geometry.getAttribute('position').count*2),2));
    if(['cloud','doubleSoft','distortSoft'].includes(m.userData.BA_smokeFx?.kind))this.softParticles.push(mesh);
    if(m.userData.BA_cafeParticle||m.userData.BA_cafeTrail)particleTransforms??=new ParticleTransforms(gltf.scene,gltf.animations);
    if(m.userData.BA_cafeParticle){pendingParticles.push({mesh,material:m as THREE.MeshBasicMaterial});}
    if(m.userData.BA_cafeTrail){this.trails.push(new CafeTrail(mesh,m as THREE.MeshBasicMaterial,mesh.parent!,gltf.scene,particleTransforms!));this.fxMeshes.push(mesh);}
    if(furniture&&m.userData.BA_mirrorSurface){this.mirrors.push(new PlanarMirror(mesh,typeof m.userData.BA_mirrorSurface==='object'?m.userData.BA_mirrorSurface:{}));break;}
    if(m.userData.BA_mirrorOnly||mesh.userData.BA_mirrorOnly){mesh.userData.BA_mirrorOnly=true;mesh.userData.BA_auxiliary=true;mesh.visible=false;}
    if(furniture&&m.userData.BA_clipStencil){m.stencilWrite=true;m.stencilRef=m.userData.BA_clipStencil;m.stencilFunc=THREE.EqualStencilFunc;m.stencilZPass=THREE.KeepStencilOp;}
    const s=m.userData.BA_stencil;if(!furniture||!s)continue;
    m.stencilWrite=true;m.stencilRef=s.ref;m.stencilFunc=s.mode==='mask'?THREE.GreaterEqualStencilFunc:s.mode==='equal'?THREE.EqualStencilFunc:THREE.NotEqualStencilFunc;m.stencilZPass=s.mode==='mask'?THREE.ReplaceStencilOp:THREE.KeepStencilOp;
    if(s.mode==='mask'){m.colorWrite=false;m.depthWrite=false;m.depthTest=false;m.transparent=false;}mesh.renderOrder=s.order;
   }
   mesh.userData.BA_auxiliary||=(!!furniture&&mats.every(m=>(furniture.standalone?m.userData.BA_stencil?.mode==='mask':!!m.userData.BA_stencil)||!!m.userData.BA_maskedFx))||mats.every(m=>!!m.userData.BA_cafeParticle||!!m.userData.BA_cafeTrail);
   if(!mesh.userData.BA_auxiliary)this.hitMeshes.push(mesh);
  });
  const siblingCounts=new Map<string,number>();
  for(const {material} of pendingParticles){
   const sp=material.userData.BA_cafeParticle;
   const key=`${sp.clip}|${sp.sourceName||''}`;
   siblingCounts.set(key,(siblingCounts.get(key)||0)+1);
  }
  for(const {mesh,material} of pendingParticles){
   const sp=material.userData.BA_cafeParticle;
   const key=`${sp.clip}|${sp.sourceName||''}`;
   const plan=particleLoopWaves(sp,siblingCounts.get(key)||1);
   if(plan.period>sp.period)sp.period=plan.period;
   this.particles.push(new CafeParticle(mesh,material,this.textures,gltf.scene,particleTransforms));
   this.fxMeshes.push(mesh);
   for(let k=1;k<plan.waves;k++){
    const cloneMat=material.clone();
    const cloneSpec={
     ...sp,
     burst:(sp.burst||0)+plan.offsets[k],
     period:plan.period,
     seed:sp.seed!==undefined?((sp.seed+Math.imul(k,2654435761))>>>0):undefined,
     material:sp.propertyTracks?.length?structuredClone(sp.material):sp.material,
    };
    cloneMat.userData={
     ...material.userData,
     BA_cafeParticle:cloneSpec,
     ...(material.userData.BA_smokeFx?{BA_smokeFx:sp.propertyTracks?.length?structuredClone(material.userData.BA_smokeFx):{...material.userData.BA_smokeFx}}:{}),
     ...(material.userData.BA_waterFx?{BA_waterFx:sp.propertyTracks?.length?structuredClone(material.userData.BA_waterFx):{...material.userData.BA_waterFx}}:{}),
    };
    this.materials.add(cloneMat);
    const cloneMesh=new THREE.Mesh(mesh.geometry,cloneMat);
    cloneMesh.name=`${mesh.name}__wave${k}`;
    cloneMesh.renderOrder=mesh.renderOrder;
    cloneMesh.frustumCulled=false;
    cloneMesh.userData={...mesh.userData,BA_auxiliary:true};
    mesh.parent?.add(cloneMesh);
    if(this.softParticles.includes(mesh))this.softParticles.push(cloneMesh);
    this.particles.push(new CafeParticle(cloneMesh,cloneMat,this.textures,gltf.scene,particleTransforms));
    this.fxMeshes.push(cloneMesh);
   }
  }
  const particleByName=new Map(this.particles.map(p=>[p.name,p]));
  gltf.scene.traverse(o=>{
   const spawn=o.userData.BA_subEmitter;if(!spawn)return;
   const parent=particleByName.get(spawn.parent);if(!parent){if(activeClips)return;throw Error('缺少子发射器父粒子：'+spawn.parent);}
   if(spawn.event===0){
    const baseEvent=parent.emissionState(0);
    o.updateMatrix();
    const invO=o.matrix.clone().invert();
    o.traverse(child=>{
     const particle=particleByName.get(child.name);
     if(!particle)return;
     const parentAge=Math.max(0,particle.birthOffset*(parent.simSpeed/particle.simSpeed));
     const state=parent.emissionState(0,parentAge);
     particle.setSubEmitterOffset(state.position.clone().applyMatrix4(invO));
     particle.startAt(baseEvent.time);
     particle.inheritFrom(state,spawn.properties||0);
    });
    return;
   }
   const event=parent.emissionState(spawn.event);o.position.copy(event.position);particleTransforms!.refresh(o);
   o.traverse(child=>{const particle=particleByName.get(child.name);if(particle){particle.startAt(event.time);particle.inheritFrom(event,spawn.properties||0);}});
  });
  this.poseTransition=new PoseTransition(gltf.scene);
  const activeMats=[...this.materials].filter(m=>!inactiveParticleMats.has(m));
  const fxPromises:Promise<((time:number,clipTime?:number)=>void)|undefined>[]=[];
  for(const material of activeMats){
   const m=material as THREE.MeshBasicMaterial,ud=m.userData;
   if(ud.BA_poolWater)fxPromises.push(attachPoolWater(m,gltf.parser,this.textures));
   if(ud.BA_harborWater){const u=attachHarborWater(m);if(u)this.fxUpdates.push(u);}
   if(ud.BA_waterFx)fxPromises.push(attachWaterFx(m,gltf.parser,this.textures));
   if(ud.BA_smokeFx)fxPromises.push(attachCafeSmoke(m,gltf.parser,this.textures,this.depth));
   if(ud.BA_liquidReceiver){const u=attachLiquidReceiver(material,gltf.scene);if(u)this.fxUpdates.push(u);}
   if(ud.BA_colourMaterial||ud.BA_terrorMaterial)fxPromises.push(attachColourMaterial(m,gltf.parser,this.textures));
  }
  for(const u of await Promise.all(fxPromises))if(u)this.fxUpdates.push(u);
  const lmPromises:Promise<void>[]=[];
  for(const material of activeMats){
   const lm=material.userData?.BA_fieldLightmap as {texture:number;intensity?:number}|undefined;
   if(!lm||!(material instanceof THREE.MeshBasicMaterial))continue;
   lmPromises.push((async()=>{
    const tex=(await gltf.parser.getDependency('texture',lm.texture)) as THREE.Texture;
    tex.colorSpace=THREE.SRGBColorSpace;tex.channel=1;tex.needsUpdate=true;
    this.textures.add(tex);
    material.lightMap=tex;
    material.lightMapIntensity=(lm.intensity??1)*Math.PI;
    material.needsUpdate=true;
   })());
  }
  if(lmPromises.length)await Promise.all(lmPromises);
  if(this.roomCamera){
   const dl=resolveCafeDaylight(settings);
   this.baLight.uBaLightEnabled.value=settings.lighting?1:0;
   lightDirectionFromAngles(dl.azimuth,dl.elevation,this.baLight.uBaLightDir.value);
   this.baLight.uBaLitTint.value.set(...dl.litTint);
   this.baLight.uBaShadowTint.value.set(...dl.shadowTint);
   const furnRoots=new Set(gltf.scene.children.filter(o=>o.name.startsWith('furniture_')));
   const isFurnNode=(o:THREE.Object3D)=>{
    if(furniture?.standalone)return true;
    if(!furniture)return false;
    for(let n:THREE.Object3D|null=o;n&&n!==gltf.scene;n=n.parent)if(furnRoots.has(n))return true;
    return false;
   };
   const charMats=new Set<THREE.Material>();
   const skipToonMats=new Set<THREE.Material>(inactiveParticleMats);
   gltf.scene.traverse(o=>{
    const mesh=o as THREE.Mesh;if(!mesh.isMesh)return;
    const mats=Array.isArray(mesh.material)?mesh.material:[mesh.material];
    const hasNormal=!!mesh.geometry?.getAttribute('normal');
    if(!hasNormal||isHaloObject(mesh)){for(const m of mats)skipToonMats.add(m);return;}
    if(!isFurnNode(mesh))for(const m of mats)charMats.add(m);
   });
   for(const material of activeMats){
    if(skipToonMats.has(material))continue;
    attachBaToonLighting(material,{isCharacter:charMats.has(material)},this.baLight);
   }
  }
  const extras=json.scenes?.[0]?.extras||{},visibility=extras.BA_pet_visibility;
  if(visibility){
   const defaults=Object.entries<boolean>(visibility.defaults);
   const clips=Object.entries<VisibilityTrack[]>(visibility.clips);
   const indices=new Set(defaults.map(([i])=>Number(i)));
   for(const [,tracks] of clips)for(const tr of tracks)indices.add(tr.node);
   for(const i of indices)this.vis.set(i,await gltf.parser.getDependency('node',i));
   this.defaults=defaults.map(([i,visible])=>({object:this.vis.get(Number(i))!,visible}));
   for(const [name,tracks] of clips){
    this.tracks.set(name,tracks.map(tr=>({object:this.vis.get(tr.node)!,keys:tr.keys})));
   }
  }
  for(const h of [extras.BA_halo_follow,...(extras.BA_halo_follow_extra||[])].filter(Boolean))this.halos.push(new HaloFollower(await gltf.parser.getDependency('node',h.node),await gltf.parser.getDependency('node',h.target),h,this.root));
  const specs:NonNullable<Character['mouth']>[]=[...(extras.BA_furniture_mouths||[]),...(extras.BA_mouths||[])];
  if(character.mouth&&!furniture?.standalone){const spec=structuredClone(character.mouth);if(furniture)spec.events=Object.fromEntries((character.furniture||[]).filter(f=>f.model===furniture.model).map(f=>[f.clip,f.mouthEvents]));specs.push(spec);}
  for(const spec of specs){
   const m=findMouthMaterial(this.materials,spec.material);
   if(!m){console.warn('缺少口型材质，已跳过口型动画：'+spec.material);continue;}
   let sourceMap=m.map;
   let freshlyDecoded=false;
   if(!sourceMap){
    const matDef=(json.materials||[]).find((entry:any)=>entry?.name===spec.material);
    const texIdx=matDef?.pbrMetallicRoughness?.baseColorTexture?.index??matDef?.extensions?.KHR_materials_pbrSpecularGlossiness?.diffuseTexture?.index;
    if(Number.isInteger(texIdx)){
     try{sourceMap=(await gltf.parser.getDependency('texture',texIdx)) as THREE.Texture|null;}catch{sourceMap=null;}
     if(!sourceMap){sourceMap=await decodeEmbeddedTexture(model,json,texIdx);freshlyDecoded=!!sourceMap;}
    }
   }
   if(!sourceMap){console.warn('缺少口型贴图，已跳过口型动画：'+spec.material);continue;}
   // GLTFLoader shares textures with identical embedded images/samplers, even
   // across different texture indices. Each mouth needs independent UV state.
   const map=freshlyDecoded?sourceMap:sourceMap.clone();map.needsUpdate=true;m.map=map;m.needsUpdate=true;this.textures.add(map);this.mouths.push({spec,map});
  }
  this.mixer=new THREE.AnimationMixer(gltf.scene);
  if(!furniture&&extras.BA_reactionBubble){
   const spec=extras.BA_reactionBubble;
   const group=new THREE.Group();group.visible=false;
   for(const layer of spec.layers){
    const map=(await gltf.parser.getDependency('texture',layer.index)).clone();map.colorSpace=THREE.SRGBColorSpace;
    map.repeat.y=-1;map.offset.y=1;map.needsUpdate=true;this.textures.add(map);
    const material=new THREE.SpriteMaterial({map,color:new THREE.Color(layer.color),depthTest:false,depthWrite:false});
    if(layer.mask){
     material.onBeforeCompile=shader=>{shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>','diffuseColor.a*=texture2D(map,vMapUv).r;');};
     material.customProgramCacheKey=()=>'BA:reaction-mask';
    }
    this.materials.add(material);
    const sprite=new THREE.Sprite(material);sprite.scale.set(layer.size,layer.size,1);sprite.position.y=layer.y;sprite.renderOrder=layer.order;sprite.userData.BA_auxiliary=true;group.add(sprite);
   }
   const anchor=await gltf.parser.getDependency('node',spec.anchor);
   this.scene.add(group);this.reactionBubble={group,anchor,clip:spec.clip,start:spec.start,end:spec.end};
  }
  const entries=furniture?(furniture.standalone?[{id:furniture.id,clip:furniture.clip}]:(character.furniture||[]).filter(f=>f.model===furniture.model).map(f=>({id:f.id,clip:f.clip}))):(character.actions||[]);
  // Keep every clip available, but only bind tracks for actions we play.
  const clips=new Map(gltf.animations.map(clip=>[clip.name,clip]));
  for(const e of entries){
   const clip=clips.get(e.clip);if(!clip)throw Error('缺少动画：'+e.id);
   this.actions.set(e.id,clip);
   this.durations[`${furniture?'furniture':'action'}:${e.id}`]=clip.duration;
   this.actionDurations[e.id]=clip.duration;this.animationNames.push(clip.name);
  }
  if(!furniture&&!this.actions.has('interact')){
   const interaction=clips.get(character.animations.interact);
   if(interaction)this.actions.set('interact',interaction);
  }
  const initialName=furniture?.clip||character.animations.idle,initial=clips.get(initialName);if(!initial)throw Error('缺少待机动画');
  this.idle=this.mixer.clipAction(initial);this.active=this.idle;this.active.play();this.idleTracks=this.tracks.get(initialName);this.mixer.update(0);this.visibility();gltf.scene.updateMatrixWorld(true);
  if(!this.roomCamera){
  const key=furniture&&!activeClips?await framingKey(model,initialName,this.animationNames):undefined;
  const cached=key?furnitureBounds.get(key):undefined;
  const box=cached??visiblePoseBounds(gltf.scene,furniture?.003:(character.framing?.minExtent||0),false);
  if(furniture&&!cached){
   for(const clip of new Set(this.actions.values())){
    this.mixer.stopAllAction();this.active=this.mixer.clipAction(clip).reset().play();
    for(let i=0;i<=120;i++){
     this.mixer.setTime(clip.duration*i/120);this.visibility();
     box.union(visiblePoseBounds(gltf.scene,.003));
    }
   }
  }
  this.mixer.stopAllAction();this.active=this.idle.reset().play();this.mixer.update(0);this.visibility();
  const size=box.getSize(new THREE.Vector3());
  const fit=furniture?Math.min(2/size.y,2.45/Math.hypot(size.x,size.z)):2/size.y;
  if(!Number.isFinite(fit)||fit<=0)throw Error('模型没有可显示的几何体');
  if(key&&!cached){
   if(furnitureBounds.size>=64)furnitureBounds.delete(furnitureBounds.keys().next().value!);
   furnitureBounds.set(key,box);
  }
  const scale=fit*(furniture?.standalone?1:character.scale),center=box.getCenter(new THREE.Vector3());
  if(!furniture)this.walkStrideWorld=0.48*scale;
  gltf.scene.scale.multiplyScalar(scale);gltf.scene.position.set(-center.x*scale,furniture?-center.y*scale:-box.min.y*scale-1,-center.z*scale);this.root.position.y=1;
  this.depth.scale.value=scale;
  }
  if(furniture){this.camera.position.set(0,4.2,8);this.camera.lookAt(0,1,0);}
  this.scene.add(new THREE.HemisphereLight(0xffffff,0xcbd5e1,2.3));const light=new THREE.DirectionalLight(0xffffff,2);light.position.set(-3,6,6);this.scene.add(light);
  const furnitureRoots=new Set(gltf.scene.children.filter(o=>o.name.startsWith('furniture_')));
  // PoseTransition already blends the props. Only their names are needed
  // for diagnostics; avoid a second scene tree and a zero-duration mixer.
  this.eye=new EyeFollower(gltf.scene);this.propMeshes=propBones(gltf.scene).meshes;
  this.outline=new ModelOutline(gltf.scene,mesh=>{
   if(furniture?.standalone)return true;
   if(!furniture)return false;
   for(let node:THREE.Object3D|null=mesh;node&&node!==gltf.scene;node=node.parent){
    if(node.userData.BA_outlineRole)return node.userData.BA_outlineRole==='furniture';
    if(furnitureRoots.has(node))return true;
   }
   return false;
  });
  this.mixer.addEventListener('finished',e=>{if(e.action===this.active)this.finished=true;});
  this.mixer.addEventListener('loop',e=>{if(e.action===this.active){this.mouthLooped=true;this.ambientLoopOffset+=e.loopDelta*e.action.getClip().duration;this.audio.onLoop();}});
  this.orientation(settings,0,false);this.play(furniture?.id||'idle',settings,true);this.frameCamera(settings,true);this.resize(settings.viewportManual?settings.viewportSize:settings.size,settings.viewportManual?Math.max(40,Math.round(settings.size*settings.modelScale/100)):settings.size);this.scene.updateMatrixWorld(true);for(const h of this.halos)h.update(0,true,this.active.time);
 }
 resize(viewportBase:number,modelSize=viewportBase){const width=Math.round(viewportBase*1.5),height=Math.round(viewportBase*1.45),scale=Math.max(40,modelSize);this.camera.left=-width/scale;this.camera.right=width/scale;this.camera.top=height/scale;this.camera.bottom=-height/scale;this.camera.updateProjectionMatrix();}
 private placeCamera([zoom,x,y]:CameraFrame){
  this.camera.zoom=zoom;this.camera.position.set(x,y,this.camera.position.z);this.camera.lookAt(x,y,0);this.camera.updateProjectionMatrix();
 }
 frameCamera(s:Settings,instant=false){
  if(this.furniture)return;
  const authored=this.character.framing?.actions?.[this.actionId];
  const automatic=authored||s.viewportManual?undefined:npcFrames[this.character.id]?.[this.active.getClip().name];
  this.cameraPath=automatic&&isCameraPath(automatic)?automatic:undefined;
  const target:CameraFrame=authored?[authored.zoom,0,authored.centerY]:automatic?
   isCameraPath(automatic)?sampleCamera(automatic,this.active.time/this.active.getClip().duration):automatic:defaultCameraFrame;
  const from:CameraFrame=[this.camera.zoom,this.camera.position.x,this.camera.position.y];
  // Fit wide/offset incoming poses before they appear, then ease back when
  // leaving them. Authored cut-in camera moves still use their normal blend.
  if(instant||!s.smoothTransition||this.cameraPath||automatic&&(target[0]<from[0]||target[1]!==from[1]||target[2]!==from[2])){
   this.cameraBlend=undefined;this.placeCamera(target);return;
  }
  this.cameraBlend=from.every((value,i)=>value===target[i])?undefined:{from,target,elapsed:0,duration:.28/effectiveSpeed(s).transition};
 }
 warmCompile(renderer:THREE.WebGLRenderer){
  if(this.compiled)return;this.compiled=true;
  for(const t of this.textures)renderer.initTexture(t);
  if(this.depth.required&&!this.depthTarget){
   const size=renderer.getDrawingBufferSize(this.depth.size.value);
   this.depthTarget=new THREE.WebGLRenderTarget(Math.max(1,size.x),Math.max(1,size.y),{stencilBuffer:true});
   this.depthTarget.depthTexture=new THREE.DepthTexture(Math.max(1,size.x),Math.max(1,size.y),THREE.UnsignedInt248Type);
   this.depthTarget.depthTexture.format=THREE.DepthStencilFormat;
   this.depth.texture.value=this.depthTarget.depthTexture;
  }
  const saved:Array<[THREE.Object3D,boolean]>=[];
  this.scene.traverse(o=>{if(!o.visible){saved.push([o,false]);o.visible=true;}});
  try{renderer.compile(this.scene,this.camera);}finally{for(const [o,v] of saved)o.visible=v;}
 }
 private meshHitDistance(mesh:THREE.Mesh,raycaster:THREE.Raycaster,anyHit=false){
  for(let parent:THREE.Object3D|null=mesh;parent;parent=parent.parent)if(!parent.visible)return Infinity;
  const skinned=mesh as THREE.SkinnedMesh;
  if(skinned.isSkinnedMesh&&!Array.isArray(mesh.material)&&mesh.raycast===THREE.SkinnedMesh.prototype.raycast){
   let picker=this.pickers.get(skinned);
   if(!picker){picker=new SkinnedPicker(skinned);this.pickers.set(skinned,picker);}
   return picker.distance(raycaster,this.poseRevision,anyHit);
  }
  if(skinned.isSkinnedMesh&&this.boundsRevision.get(mesh)!==this.poseRevision){
   skinned.computeBoundingSphere();
   // The box used for initial framing belongs to an earlier animation pose.
   (skinned as {boundingBox:THREE.Box3|null}).boundingBox=null;
   this.boundsRevision.set(mesh,this.poseRevision);
  }
  mesh.raycast(raycaster,this.hitResults);
  let hit=Infinity;for(const result of this.hitResults)hit=Math.min(hit,result.distance);
  this.hitResults.length=0;
  return hit;
 }
 intersects(raycaster:THREE.Raycaster){
  if(this.lastHit&&Number.isFinite(this.meshHitDistance(this.lastHit,raycaster,true)))return true;
  for(const mesh of this.hitMeshes){
   if(mesh!==this.lastHit&&Number.isFinite(this.meshHitDistance(mesh,raycaster,true))){this.lastHit=mesh;return true;}
  }
  this.lastHit=undefined;
  return false;
 }
 roomHit(ray:THREE.Raycaster){
  let nearest=Infinity;
  for(const mesh of this.hitMeshes)nearest=Math.min(nearest,this.meshHitDistance(mesh,ray));
  return nearest;
 }
 get needsRoomDepth(){return this.depth.required;}
 roomDepth(texture:THREE.DepthTexture,size:THREE.Vector2,camera:THREE.OrthographicCamera){
  this.depth.texture.value=texture;this.depth.size.value.copy(size);this.depth.range.value.set(camera.near,camera.far);
 }
 roomMirrors(renderer:THREE.WebGLRenderer,room:THREE.Scene,camera:THREE.OrthographicCamera){
  for(const mirror of this.mirrors)mirror.render(renderer,room,camera);
 }
 render(renderer:THREE.WebGLRenderer){
  this.warmCompile(renderer);
  if(this.depth.required&&this.softParticles.some(m=>m.visible)){
   const size=renderer.getDrawingBufferSize(this.depth.size.value),oldTarget=renderer.getRenderTarget();
   if(!this.depthTarget){this.depthTarget=new THREE.WebGLRenderTarget(size.x,size.y,{stencilBuffer:true});this.depthTarget.depthTexture=new THREE.DepthTexture(size.x,size.y,THREE.UnsignedInt248Type);this.depthTarget.depthTexture.format=THREE.DepthStencilFormat;}
   this.depthTarget.setSize(size.x,size.y);this.depth.range.value.set(this.camera.near,this.camera.far);
   // Preserve alpha tests and invisible depth masks without letting smoke
   // contribute to its own intersection depth or sample the active target.
   const hidden:THREE.Object3D[]=[];
   this.scene.traverse(o=>{const m=o as THREE.Mesh;if(!m.isMesh||!m.visible)return;const mats=Array.isArray(m.material)?m.material:[m.material];if(mats.every(mat=>mat.transparent&&!mat.depthWrite)){m.visible=false;hidden.push(m);}});
   try{renderer.setRenderTarget(this.depthTarget);renderer.clear();renderer.render(this.scene,this.camera);}
   finally{for(const o of hidden)o.visible=true;renderer.setRenderTarget(oldTarget);}
   this.depth.texture.value=this.depthTarget.depthTexture;
  }
  for(const mirror of this.mirrors)mirror.render(renderer,this.scene,this.camera);
  renderer.render(this.scene,this.camera);
 }
 orientation(s:Settings,roaming:number,smooth:boolean){const yaw=(roaming?roaming*Math.PI/2:s.yaw)+(this.furniture?.standalone?0:this.character.yaw)+(this.furniture?(this.furniture.yaw??Math.PI*.75):0);if(smooth)this.turnTarget=yaw;else{this.root.rotation.set(roaming?0:s.pitch,yaw,roaming?0:s.roll,'YXZ');this.turnTarget=null;}}
 action(id:string){
  const clip=this.actions.get(id);
  return clip?this.mixer.clipAction(clip):id==='idle'?this.idle:undefined;
 }
 play(id:string,s:Settings,loop=false,count=1,instant=false){
  const next=this.action(id);if(!next)return;
  if(this.furniture&&!this.furniture.standalone&&this.furniture.id!==id){
   const selected=this.character.furniture?.find(f=>f.id===id&&f.model===this.furniture!.model);
   if(selected){this.furniture=selected;if(!this.roomCamera)this.orientation(s,0,false);}
  }
  this.finished=false;this.blinkElapsed=0;this.mouthLooped=false;this.ambientLoopOffset=0;this.actionId=id;
  const duration=.28/effectiveSpeed(s).transition;
  if(this.fading){this.fading.stop();this.fading=undefined;this.fadeLeft=0;}
  for(const halo of this.halos)halo.setClip(next.getClip().name);
  const previous=this.active;
  this.carryClip=undefined;
  if(previous&&previous!==next){
   const prevName=previous.getClip().name,nextName=next.getClip().name,prevTime=previous.time;
   if(shouldCarryParticles(prevName,nextName)){
    let maxEnd=0;
    for(const p of this.particles){if(p.clip===prevName&&p.endTime>maxEnd)maxEnd=p.endTime;}
    if(maxEnd>prevTime+0.02)this.carryClip={name:prevName,time:prevTime,remaining:Math.min(2.0,maxEnd-prevTime)};
   }
  }
  if(previous&&previous!==next){
   if(!instant&&s.smoothTransition){
    this.poseTransition.begin(next.getClip(),duration);
   }else{
    this.poseTransition.cancel();
   }
   previous.stop();
  }else{
   this.poseTransition.cancel();
  }
  next.reset().setEffectiveWeight(1).setEffectiveTimeScale(effectiveSpeed(s).playback);next.setLoop(loop||count>1?THREE.LoopRepeat:THREE.LoopOnce,loop?Infinity:count);next.clampWhenFinished=true;next.play();
  this.active=next;this.frameCamera(s,instant);this.mouth();
  const audioEvents=this.furniture?this.furniture.audio:this.character.audio?.[id];
  this.audio.begin(audioEvents,s,this.furniture?'furniture':id);
 }
 hold(){this.active.paused=true;this.audio.stop(false);}
 syncBaLight(s:Settings,lightOverride?:BaLightOverride){
  if(!this.roomCamera)return;
  if(lightOverride){
   this.baLight.uBaLightEnabled.value=1;
   lightDirectionFromAngles(lightOverride.azimuth,lightOverride.elevation,this.baLight.uBaLightDir.value);
   this.baLight.uBaLitTint.value.set(...lightOverride.litTint);
   this.baLight.uBaShadowTint.value.set(...lightOverride.shadowTint);
   return;
  }
  const dl=resolveCafeDaylight(s);
  this.baLight.uBaLightEnabled.value=s.lighting?1:0;
  lightDirectionFromAngles(dl.azimuth,dl.elevation,this.baLight.uBaLightDir.value);
  this.baLight.uBaLitTint.value.set(...dl.litTint);
  this.baLight.uBaShadowTint.value.set(...dl.shadowTint);
 }
 update(dt:number,s:Settings,cursor:{x:number;y:number},roaming:number,allowBlink:boolean,lightOverride?:BaLightOverride){
  this.outline?.apply(s.outline,s.outlineWidth,s.furnitureOutline,s.furnitureOutlineWidth,s.outlineStyle);
  this.syncBaLight(s,lightOverride);
  const modelSize=s.viewportManual?Math.max(40,Math.round(s.size*s.modelScale/100)):s.size;
  const footPxPerSec=Math.max(20,this.walkStrideWorld*(modelSize/2)*this.camera.zoom);
  const roamRate=Math.max(0.22,Math.min(2.5,s.roamSpeed/footPxPerSec));
  const rate=roaming?(this.turnTarget!==null?Math.max(0.35,roamRate*0.5):roamRate):effectiveSpeed(s).playback;
  // Action clocks scale; mixer time and cross-fade clocks remain real time.
  if(!this.active.paused)this.active.setEffectiveTimeScale(rate);if(this.fading)this.fading.setEffectiveTimeScale(rate);
  if(this.cameraBlend){const b=this.cameraBlend;b.elapsed=Math.min(b.duration,b.elapsed+dt);const t=b.elapsed/b.duration,w=t*t*(3-2*t);this.placeCamera([THREE.MathUtils.lerp(b.from[0],b.target[0],w),THREE.MathUtils.lerp(b.from[1],b.target[1],w),THREE.MathUtils.lerp(b.from[2],b.target[2],w)]);if(t===1)this.cameraBlend=undefined;}
  if(this.turnTarget!==null){const targets={x:roaming?0:s.pitch,y:this.turnTarget,z:roaming?0:s.roll};let complete=true;for(const axis of ['x','y','z'] as const){const delta=Math.atan2(Math.sin(targets[axis]-this.root.rotation[axis]),Math.cos(targets[axis]-this.root.rotation[axis]));if(Math.abs(delta)>.001)complete=false;this.root.rotation[axis]+=Math.sign(delta)*Math.min(Math.abs(delta),dt*Math.PI*2);}if(complete){this.root.rotation.set(targets.x,targets.y,targets.z,'YXZ');this.turnTarget=null;}}
  if(allowBlink&&!this.furniture&&this.character.idleBlink&&this.active===this.idle){this.blinkElapsed+=dt;if(this.blinkElapsed>=this.character.idleBlink.interval)this.play(this.character.idleBlink.action,s);}
  this.eye.reset();this.poseTransition.beforeMixerUpdate();this.mixer.update(dt);this.poseTransition.apply(dt);if(this.fading){this.fadeLeft-=dt;if(this.fadeLeft<=0){this.fading.stop();this.fading=undefined;}}
  if(this.cameraPath)this.placeCamera(sampleCamera(this.cameraPath,this.active.time/this.active.getClip().duration));
  if(this.carryClip){this.carryClip.time+=dt*rate;this.carryClip.remaining-=dt*rate;if(this.carryClip.remaining<=0)this.carryClip=undefined;}
  const activeClipName=this.active.getClip().name,activeClipDuration=this.active.getClip().duration;
  this.mouth();this.visibility();this.audio.update(this.active.time,rate,this.active.paused,s);for(const o of this.billboards)updateFxBillboard(o,this.roomCamera??this.camera,o.userData.BA_fxBillboard.fixedY);for(const particle of this.particles){if(this.carryClip&&particle.clip===this.carryClip.name&&particle.clip!==activeClipName)particle.update(this.carryClip.time,this.carryClip.name,this.roomCamera??this.camera,undefined,this.carryClip.time);else particle.update(this.active.time,activeClipName,this.roomCamera??this.camera,undefined,this.active.time+this.ambientLoopOffset,activeClipDuration);}
  for(const trail of this.trails)trail.update(this.active.time,this.active.getClip().name,this.roomCamera??this.camera);
  // Shader UV scrolling uses a continuous clock in the source engine. Resetting
  // it at each animation loop teleports the pool's colour/foam pattern.
  // Use updateMatrixWorld(true) so SkinnedMesh updates bindMatrixInverse with root rotation!
  for(const update of this.fxUpdates)update(this.active.time+this.ambientLoopOffset,this.active.time);this.root.updateMatrixWorld(true);for(const h of this.halos)h.update(dt,false,this.active.time);
  if(this.reactionBubble){
   const {group,anchor,clip,start,end}=this.reactionBubble,time=this.active.time;
   group.visible=this.active.getClip().name===clip&&time>=start&&time<end;
   if(group.visible){
    anchor.getWorldPosition(group.position);group.position.y+=.90;
    group.scale.setScalar(THREE.MathUtils.smoothstep(Math.min(time-start,end-time),0,.13));
    group.updateMatrixWorld(true);
   }
  }
  this.eye.update(!this.furniture&&s.eyeFollow&&!roaming&&allowBlink&&this.active===this.idle&&Math.cos(this.root.rotation.y)>.3&&Math.cos(s.pitch)>Math.cos(.7)&&Math.cos(s.roll)>Math.cos(.7),cursor,innerWidth,innerHeight,this.camera,dt);
  for(const b of this.eye.bones)b.updateMatrixWorld(true);
  this.poseRevision++;
 }
 private applyVisibility(tracks:BoundTracks){
  const time=this.active.time+1e-6;
  for(const {object,keys} of tracks){
   if(!keys.length)continue;
   let i=0;
   while(i+1<keys.length&&keys[i+1][0]<=time)++i;
   object.visible=keys[i][1];
  }
 }
 private visibility(){
  if(!this.vis.size)return;
  for(const {object,visible} of this.defaults)object.visible=visible;
  const active=this.tracks.get(this.active.getClip().name);
  if(!this.furniture&&this.idleTracks&&this.idleTracks!==active)this.applyVisibility(this.idleTracks);
  if(active)this.applyVisibility(active);
 }
 private mouth(){for(const {spec,map}of this.mouths){const events=spec.events[this.active.getClip().name]||[];const state=mouthTransform(spec,events,this.active.time,this.mouthLooped);map.repeat.x=state.flipped?-1:1;map.offset.set(state.x,state.y);this.mouthTile=state.tile;this.mouthFlipped=state.flipped;}}
 diagnostics(measureFace=false,measurePose=false){
  const face:Record<string,number[]>={};if(measureFace){this.root.traverse(o=>{if((o as THREE.Bone).isBone&&/eye|brow|blow|mouth|bone_prop/i.test(o.name))face[o.name]=[...o.position.toArray(),...o.quaternion.toArray(),...o.scale.toArray()];});for(const [i,o]of this.vis)face[`visible-${i}`]=[Number(o.visible)];}
  const size=measurePose?visiblePoseBounds(this.root,.003,false).getSize(new THREE.Vector3()).toArray():undefined;
  const halo=this.halos[0],bubble=this.reactionBubble;
  const screen=(object:THREE.Object3D)=>object.getWorldPosition(new THREE.Vector3()).project(this.camera).toArray();
  return {action:this.furniture?'idle':this.actionId,actionTime:this.active.time,shaderTime:this.active.time+this.ambientLoopOffset,mouthTile:this.mouthTile,mouthFlipped:this.mouthFlipped,audio:this.audio.diagnostics(),particleStates:measurePose?this.particles.map(p=>p.diagnostics(this.camera)):undefined,mirrors:this.mirrors.map(m=>({name:m.mesh.name,visible:m.mesh.visible,side:m.material.side,hasMap:!!m.material.uniforms.uReflectionMap.value,diag:m.lastDiag})),outlineMeshes:this.outline?.meshes.length||0,mouthMaps:this.mouths.map(({spec,map})=>({material:spec.material,texture:map.uuid,offset:map.offset.toArray()})),orientation:[this.root.rotation.x,this.root.rotation.y,this.root.rotation.z],meshes:this.meshes,bones:this.bones,durations:this.actionDurations,animations:this.animationNames,gaze:this.eye.diagnostics(),face,transition:{remaining:Math.max(0,this.fadeLeft,this.poseTransition.remaining),smooth:this.poseTransition.active,incoming:this.active.getEffectiveWeight(),outgoing:this.fading?.getEffectiveWeight()||0,props:this.propMeshes},...(size?{pose:{
   size,halo:halo?.node.getWorldPosition(new THREE.Vector3()).toArray()||[],
   haloRotation:halo?.node.getWorldQuaternion(new THREE.Quaternion()).toArray(),
   haloTargetRotation:halo?.target.getWorldQuaternion(new THREE.Quaternion()).toArray(),
   bubble:bubble?.group.visible?{center:screen(bubble.group),anchor:screen(bubble.anchor)}:undefined,
   billboards:this.billboards.map(node=>({name:node.name,rotation:node.getWorldQuaternion(new THREE.Quaternion()).toArray()})),
   canvas:[],client:[innerWidth,innerHeight]
  }}:{})};
 }
 dispose(){if(this.disposed)return;this.disposed=true;this.audio.dispose();this.depthTarget?.dispose();for(const m of this.mirrors)m.dispose();this.mirrors.length=0;this.outline?.dispose();this.mixer?.stopAllAction();if(this.mixer)this.mixer.uncacheRoot(this.root.children[0]);for(const s of this.skeletons)s.dispose();for(const g of this.geometries)g.dispose();for(const m of this.materials)m.dispose();for(const t of this.textures){const image=t.source.data;if(image?.close)image.close();t.dispose();}this.scene.clear();}
}
