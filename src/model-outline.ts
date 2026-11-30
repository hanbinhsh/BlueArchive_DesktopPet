import * as THREE from 'three';

// Match the wiki ModelViewer: area-weighted normals welded at 1e-4,
// back-facing hulls, black ink, and width = .002 * percentage / 100.
// Reference: https://zh.bluearchive.wiki/wiki/MediaWiki:Gadget-impl.js?action=raw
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

const vertexShader=`
#include <common>
#include <morphtarget_pars_vertex>
#include <skinning_pars_vertex>
#include <clipping_planes_pars_vertex>
attribute vec3 smoothNormal;
uniform float outlineWidth;
varying vec3 outlineWorld;
#ifdef USE_ALPHA_CUTOUT
varying vec2 vOutlineUv;
#endif
void main(){
 vec3 objectNormal=smoothNormal;
 #include <skinbase_vertex>
 #include <skinnormal_vertex>
 float skinScale=length(objectNormal);
 vec3 transformed=position;
 #include <morphtarget_vertex>
 #include <skinning_vertex>
 #ifdef USE_ALPHA_CUTOUT
 vOutlineUv=uv;
 #endif
 outlineWorld=(modelMatrix*vec4(transformed,1.)).xyz;
 vec4 mvPosition=modelViewMatrix*vec4(transformed,1.);
 vec3 viewNormal=skinScale>1e-6?normalize(normalMatrix*objectNormal):vec3(0.);
 // Our orthographic camera uses the wiki's default 35-degree perspective
 // projection scale, giving the same screen-space width at equal viewport height.
 float depth=isOrthographic?3.171594802/projectionMatrix[1][1]:max(-mvPosition.z,.05);
 mvPosition.xyz+=viewNormal*outlineWidth*depth*smoothstep(.02,.1,skinScale);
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

export class ModelOutline{
 readonly meshes:THREE.Mesh[]=[];
 private outlines:{ mesh:THREE.Mesh; material:THREE.ShaderMaterial; furniture:boolean }[]=[];
 constructor(root:THREE.Object3D,isFurniture:(mesh:THREE.Mesh)=>boolean = ()=>false){
  const silhouetteMaterials=new Set<THREE.Material>();
  const originals:THREE.Mesh[]=[];root.traverse(o=>{if((o as THREE.Mesh).isMesh&&!o.userData.BA_auxiliary)originals.push(o as THREE.Mesh);});
  let hasHairAlpha=false;
  for(const mesh of originals){
   const materials=Array.isArray(mesh.material)?mesh.material:[mesh.material];
   const furniture=isFurniture(mesh);
   const hairAlpha=isHairAlphaOutline(mesh,materials,furniture);
   if(hairAlpha)hasHairAlpha=true;
   if(!hairAlpha&&materials.some(m=>m.transparent||!m.colorWrite||m.userData.BA_stencil||m.userData.BA_mirrorSurface||m.userData.BA_cafeParticle||m.userData.BA_waterFx))continue;
   smoothOutlineNormals(mesh.geometry);if(!mesh.geometry.hasAttribute('smoothNormal'))continue;
   const clip=materials.find(m=>m.userData._BA_clipPlane)?.userData._BA_clipPlane;
   const clipStencil=materials.find(m=>m.userData.BA_clipStencil)?.userData.BA_clipStencil;
   const alphaTex=hairAlpha&&mesh.geometry.hasAttribute('uv')?(materials.find(m=>(m as THREE.MeshBasicMaterial).map) as THREE.MeshBasicMaterial|undefined)?.map:undefined;
   const uniforms:Record<string,THREE.IUniform>={outlineWidth:{value:0}};
   if(clip)uniforms.clipPlane=clip;
   if(alphaTex)uniforms.alphaTex={value:alphaTex};
   const material=new THREE.ShaderMaterial({
    // Translucent Hair_Alpha bangs contain thin open front-facing ribbons; with
    // stencil silhouette protection (NotEqualStencilFunc), DoubleSide outlines
    // both open front curves and closed tips without darkening the hair interior.
    side:hairAlpha?THREE.DoubleSide:THREE.BackSide,clipping:true,transparent:hairAlpha,uniforms,
    defines:alphaTex?{USE_ALPHA_CUTOUT:''}:undefined,
    vertexShader,
    fragmentShader:`#include <clipping_planes_pars_fragment>
${clip?'uniform vec4 clipPlane;varying vec3 outlineWorld;':''}
${alphaTex?'uniform sampler2D alphaTex;varying vec2 vOutlineUv;':''}
void main(){
 #include <clipping_planes_fragment>
 ${clip?'if(dot(clipPlane.xyz,outlineWorld)+clipPlane.w<0.)discard;':''}
 ${alphaTex?'if(texture2D(alphaTex,vOutlineUv).a<.05)discard;':''}
 gl_FragColor=vec4(0.,0.,0.,1.);
 #include <colorspace_fragment>
}`
   });
   if(clipStencil){material.userData.BA_clipStencil=clipStencil;material.stencilWrite=true;material.stencilRef=clipStencil;material.stencilFunc=THREE.EqualStencilFunc;material.stencilZPass=THREE.KeepStencilOp;material.stencilFail=THREE.KeepStencilOp;material.stencilZFail=THREE.KeepStencilOp;}
   const silhouette=(hairAlpha||materials.every(m=>m.userData.BA_outlineSilhouette))&&materials.every(m=>!m.stencilWrite||silhouetteMaterials.has(m));
   if(silhouette){
    // Protect visible surfaces (thin sweeper plates or translucent Hair_Alpha
    // bangs) before drawing the hull so the outline stays strictly on the outer
    // silhouette and never bleeds darkly behind semi-transparent hair.
    for(const original of materials){
     original.stencilWrite=true;original.stencilRef=128;original.stencilWriteMask=128;
     original.stencilZPass=THREE.ReplaceStencilOp;
     if(hairAlpha&&original.alphaTest<.05){original.alphaTest=.05;original.needsUpdate=true;}
     silhouetteMaterials.add(original);
    }
    material.stencilWrite=true;material.stencilRef=128;material.stencilFuncMask=128;
    material.stencilFunc=THREE.NotEqualStencilFunc;material.stencilWriteMask=0;material.depthWrite=false;
   }
   let hull:THREE.Mesh;
   if((mesh as THREE.SkinnedMesh).isSkinnedMesh){const source=mesh as THREE.SkinnedMesh,skin=new THREE.SkinnedMesh(mesh.geometry,material);skin.bindMode=source.bindMode;skin.bind(source.skeleton,source.bindMatrix);hull=skin;}else hull=new THREE.Mesh(mesh.geometry,material);
   hull.name=mesh.name+'__outline';hull.userData.BA_auxiliary=true;hull.userData.isOutline=true;hull.frustumCulled=false;hull.renderOrder=silhouette?Math.max(mesh.renderOrder,0)+1000:-1;
   hull.morphTargetInfluences=mesh.morphTargetInfluences;hull.morphTargetDictionary=mesh.morphTargetDictionary;hull.visible=false;
   // Hulls are visual only; they must not enlarge picking or framing bounds.
   hull.raycast=()=>{};mesh.add(hull);this.meshes.push(hull);
   this.outlines.push({mesh:hull,material,furniture});
  }
  if(hasHairAlpha){
   // Stamp opaque character Hair into stencil bit 128 so DoubleSide Hair_Alpha
   // silhouettes blend cleanly into the forehead hair without a dark seam line.
   for(const mesh of originals){
    if(isFurniture(mesh))continue;
    const materials=Array.isArray(mesh.material)?mesh.material:[mesh.material];
    for(const m of materials){
     if(m.transparent||!/(?:^|_)hair$/i.test(m.name)||(m.stencilWrite&&!silhouetteMaterials.has(m)))continue;
     m.stencilWrite=true;m.stencilRef=128;m.stencilWriteMask=128;m.stencilZPass=THREE.ReplaceStencilOp;
     silhouetteMaterials.add(m);
    }
   }
  }
 }
 apply(enabled:boolean,width:number,furnitureEnabled=enabled,furnitureWidth=width){
  for(const {mesh,material,furniture} of this.outlines){
   const percent=furniture?furnitureWidth:width;
   mesh.visible=(furniture?furnitureEnabled:enabled)&&percent>0;
   material.uniforms.outlineWidth.value=.002*percent/100;
  }
 }
 dispose(){for(const {mesh,material} of this.outlines){mesh.removeFromParent();material.dispose();}this.meshes.length=this.outlines.length=0;}
}
