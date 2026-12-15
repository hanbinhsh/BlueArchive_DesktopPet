import * as T from 'three';
import {SceneView} from './scene-view';
import {FrameClock} from './frame-clock';
import {CafeVisitors} from './cafe-visitors';
import {cell,type CafeItem,type CafeLayout,type CafeApi,type CafePayload,type CafeRef,type MultiCastMember} from './cafe-layout';
import {isShadowCasterMesh,lightDirectionFromAngles,resolveCafeDaylight,resolveFieldLightingOverride} from './ba-lighting';
import {getFieldStage,type FieldInspectSpot} from './field-stages';
import {cafeViewportScale,type Settings,type FurnitureCatalogItem} from './shared';

type Portal={holes:{mesh:T.Mesh;bias:number}[]; holeAncestors:Set<T.Object3D>; covers:T.Mesh[]; interiors:T.Mesh[]; interiorAncestors:Set<T.Object3D>};
type Part={key:string; loadGen:number; object:T.Group; view?:SceneView; box:T.Box3; baseBox:T.Box3; warning:string; name:string; portal?:Portal};
type Spec={id:string; name:string; ref:CafeRef; fallback?:string; item?:CafeItem; surface?:'floor'|'left'|'right'|'corner'|'background'|'fieldStage'};
const zero={x:0,y:0};
const shellId=(type:string)=>'@'+type;

const BG_VERTEX=`varying vec2 vUv;
void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0);}`;
const BG_FRAGMENT=`uniform sampler2D uMap;
uniform float uViewAspect;
uniform float uTexAspect;
uniform float uFeather;
uniform float uBlur;
uniform vec2 uTexel;
uniform vec3 uTint;
varying vec2 vUv;
vec2 coverUv(vec2 uv){
 vec2 c=uv-0.5;
 if(uViewAspect>uTexAspect)c.y*=uTexAspect/uViewAspect;
 else c.x*=uViewAspect/uTexAspect;
 vec2 t=c+0.5;
 return vec2(clamp(t.x,0.001,0.999),clamp(1.0-t.y,0.001,0.999));
}
void main(){
 vec2 d=min(vUv,1.0-vUv);
 float featherW=uFeather*0.44;
 float ax=featherW>0.001?smoothstep(0.0,featherW,d.x):1.0;
 float ay=featherW>0.001?smoothstep(0.0,featherW,d.y):1.0;
 float alpha=ax*ay;
 if(alpha<=0.001)discard;
 vec2 baseUv=coverUv(vUv);
 float blurZone=max(0.14,uFeather*0.48+uBlur*0.30);
 float bx=smoothstep(0.0,blurZone,d.x);
 float by=smoothstep(0.0,blurZone,d.y);
 float edgeBlur=uBlur>0.001?(1.0-bx*by)*uBlur:0.0;
 vec4 col=texture2D(uMap,baseUv);
 if(edgeBlur>0.002){
  float rad=edgeBlur*26.0;
  vec2 s1=uTexel*rad*0.5;
  vec2 s2=uTexel*rad;
  vec4 sum=col*0.20;
  sum+=texture2D(uMap,clamp(baseUv+vec2( s1.x, 0.0),0.001,0.999))*0.08;
  sum+=texture2D(uMap,clamp(baseUv+vec2(-s1.x, 0.0),0.001,0.999))*0.08;
  sum+=texture2D(uMap,clamp(baseUv+vec2( 0.0, s1.y),0.001,0.999))*0.08;
  sum+=texture2D(uMap,clamp(baseUv+vec2( 0.0,-s1.y),0.001,0.999))*0.08;
  sum+=texture2D(uMap,clamp(baseUv+vec2( s1.x, s1.y)*0.707,0.001,0.999))*0.07;
  sum+=texture2D(uMap,clamp(baseUv+vec2(-s1.x, s1.y)*0.707,0.001,0.999))*0.07;
  sum+=texture2D(uMap,clamp(baseUv+vec2( s1.x,-s1.y)*0.707,0.001,0.999))*0.07;
  sum+=texture2D(uMap,clamp(baseUv+vec2(-s1.x,-s1.y)*0.707,0.001,0.999))*0.07;
  sum+=texture2D(uMap,clamp(baseUv+vec2( s2.x, s2.y)*0.707,0.001,0.999))*0.05;
  sum+=texture2D(uMap,clamp(baseUv+vec2(-s2.x, s2.y)*0.707,0.001,0.999))*0.05;
  sum+=texture2D(uMap,clamp(baseUv+vec2( s2.x,-s2.y)*0.707,0.001,0.999))*0.05;
  sum+=texture2D(uMap,clamp(baseUv+vec2(-s2.x,-s2.y)*0.707,0.001,0.999))*0.05;
  col=sum;
 }
 gl_FragColor=vec4(col.rgb*uTint,col.a*alpha);
 #include <colorspace_fragment>
}`;

export class CafeScene {
 readonly scene=new T.Scene();
 readonly camera=new T.OrthographicCamera(-4,4,4,-4,.05,180);
 readonly renderer:T.WebGLRenderer;
 private parts=new Map<string,Part>();
 private clock=new FrameClock();
 private target?:T.WebGLRenderTarget;
 private size=new T.Vector2();
 private grid?:T.LineSegments<T.BufferGeometry,T.LineBasicMaterial>;
 private gridKey='';
 private selection=new T.Box3Helper(new T.Box3(),new T.Color(0x288fc9));
 private oobHelpers:T.Box3Helper[]=[];
 private ray=new T.Raycaster();
 private frame=0;
 private last=0;
 private running=true;
 private disposed=false;
 private busy=0;
 private queue:(()=>void)[]=[];
 private selected='';
 private layout!:CafeLayout;
 private catalog=new Map<string,FurnitureCatalogItem>();
 private resizeObserver:ResizeObserver;
 private onWindowResize=()=>this.resize();
 private rendering=false;
 private viewAngles={yaw:0,pitch:0,roll:0};
 private visitors:CafeVisitors;
 private overrides=new Map<string,{actor:string;interaction:string;loop?:boolean}>();
 private fieldMarker?:T.Mesh;
 private fieldMarkerAge=0;
 private holeMaskMat:T.ShaderMaterial;
 private holeSealMat:T.ShaderMaterial;
 private depthClearMat:T.ShaderMaterial;
 private depthClearScene=new T.Scene();
 private depthClearMesh:T.Mesh;
 private sunLight:T.DirectionalLight;
 private shadowGroup=new T.Group();
 private shadowMat:T.ShadowMaterial;
 private shadowKey='';
 private multiGroup=new T.Group();
 private multiCast:Array<{member:MultiCastMember;object:T.Group;view?:SceneView;bip?:T.Object3D;phase:'start'|'end'}>=[];
 private multiRosterKey='';
 private multiUsesGlobalSpeed=false;
 private multiGen=0;
 private multiBounds?:{minX:number;maxX:number;minY:number;maxY:number;minZ:number;maxZ:number};
 private charAssetCache=new Map<string,Promise<CafePayload>>();
 lastAutoExpand?:boolean;
 lastShowRawStage?:boolean;
 frames=0;
 constructor(readonly canvas:HTMLCanvasElement,private api:CafeApi,public settings:Settings,catalog:FurnitureCatalogItem[],
   private editor:boolean,private change:()=>void,private audio?:(actor:string,clip:string)=>Promise<ArrayBuffer|null>){
  this.renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:true,stencil:true,preserveDrawingBuffer:true,powerPreference:'low-power'});
  this.renderer.setClearColor(0,0); this.renderer.setPixelRatio(Math.min(devicePixelRatio,1.5));
  this.renderer.shadowMap.enabled=!!settings.shadows;
  this.renderer.shadowMap.type=T.PCFSoftShadowMap;
  this.catalog=new Map(catalog.map(i=>[i.id,i]));
  this.scene.add(new T.HemisphereLight(0xffffff,0xcbd5e1,2.3));
  this.sunLight=new T.DirectionalLight(0xffffff,2);
  this.sunLight.position.set(5,20,11);
  this.sunLight.castShadow=!!settings.shadows;
  this.sunLight.shadow.mapSize.set(1024,1024);
  this.sunLight.shadow.bias=-.0005;
  this.sunLight.shadow.normalBias=.03;
  this.sunLight.shadow.camera.near=2;
  this.sunLight.shadow.camera.far=55;
  this.scene.add(this.sunLight);
  this.shadowMat=new T.ShadowMaterial({color:0x3b5888,opacity:.24,transparent:true,depthWrite:false,polygonOffset:true,polygonOffsetFactor:-1,polygonOffsetUnits:-1});
  this.shadowGroup.visible=!!settings.shadows;
  this.scene.add(this.shadowGroup);
  this.selection.visible=false;this.scene.add(this.selection);
  this.holeMaskMat=new T.ShaderMaterial({
   uniforms:{uBiasNdc:{value:0}},
   vertexShader:'uniform float uBiasNdc;\n#include <common>\n#include <skinning_pars_vertex>\nvoid main(){\n#include <begin_vertex>\n#include <skinning_vertex>\n#include <project_vertex>\ngl_Position.z-=uBiasNdc*gl_Position.w;\n}',
   fragmentShader:'void main(){gl_FragColor=vec4(0.0);}',
   colorWrite:false,depthWrite:false,depthTest:true,depthFunc:T.LessEqualDepth,side:T.FrontSide,
   stencilWrite:true,stencilRef:7,stencilFunc:T.AlwaysStencilFunc,
   stencilZPass:T.ReplaceStencilOp,stencilZFail:T.KeepStencilOp,stencilFail:T.KeepStencilOp,
  });
  this.holeSealMat=new T.ShaderMaterial({
   vertexShader:'#include <common>\n#include <skinning_pars_vertex>\nvoid main(){\n#include <begin_vertex>\n#include <skinning_vertex>\n#include <project_vertex>\n}',
   fragmentShader:'void main(){gl_FragColor=vec4(0.0);}',
   colorWrite:false,depthWrite:true,depthTest:true,depthFunc:T.AlwaysDepth,side:T.FrontSide,
   stencilWrite:true,stencilRef:7,stencilFunc:T.EqualStencilFunc,
   stencilZPass:T.KeepStencilOp,stencilZFail:T.KeepStencilOp,stencilFail:T.KeepStencilOp,
  });
  this.depthClearMat=new T.ShaderMaterial({
   vertexShader:'void main(){gl_Position=vec4(position.xy,1.0,1.0);}',
   fragmentShader:'void main(){gl_FragColor=vec4(0.0);}',
   colorWrite:false,depthWrite:true,depthTest:true,depthFunc:T.AlwaysDepth,side:T.DoubleSide,
   stencilWrite:true,stencilRef:7,stencilFunc:T.EqualStencilFunc,
   stencilZPass:T.KeepStencilOp,stencilZFail:T.KeepStencilOp,stencilFail:T.KeepStencilOp,
  });
  this.depthClearMesh=new T.Mesh(new T.PlaneGeometry(2,2),this.depthClearMat);
  this.depthClearMesh.frustumCulled=false;
  this.depthClearScene.add(this.depthClearMesh);
  const self=this;
  this.visitors=new CafeVisitors({
   api:this.api,camera:this.camera,get settings(){return self.settings;},catalog:this.catalog,editor:this.editor,audio:this.audio,
   blockedCells:()=>this.blockedCells(),
   isRoomReady:()=>this.isRoomReady(),
   itemWorldCenter:id=>{
    const p=this.parts.get(id);if(!p||p.box.isEmpty())return undefined;
    const item=this.layout?.items.find(i=>i.id===id);
    if(item&&item.mount!=='floor'&&this.layout){
     const halfW=this.layout.width*cell/2,halfD=this.layout.depth*cell/2;
     const pad=cell*.5;
     const clamp=(v:number,lo:number,hi:number)=>Math.max(lo,Math.min(hi,v));
     if(item.mount==='left'){
      return {x:clamp(p.object.position.x+pad,-halfW+pad,halfW-pad),z:clamp(p.object.position.z,-halfD+pad,halfD-pad)};
     }
     return {x:clamp(p.object.position.x,-halfW+pad,halfW-pad),z:clamp(p.object.position.z+pad,-halfD+pad,halfD-pad)};
    }
    const b=p.box.clone().applyMatrix4(p.object.matrixWorld);const c=b.getCenter(new T.Vector3());return {x:c.x,z:c.z};
   },
   overrideFurniture:(itemId,actor,interaction,loop=true)=>{
    const prev=this.overrides.get(itemId);
    this.overrides.set(itemId,{actor,interaction,loop});
    // Zero-flash in-place clip switch when the same actor's multi-clip furniture GLB is already loaded!
    const part=this.parts.get(itemId);
    if(prev&&prev.actor===actor&&part?.view&&part.view.character.id===actor){
     const targetFurn=part.view.character.furniture?.find(f=>f.id===interaction);
     if(targetFurn&&targetFurn.model===part.view.furniture?.model){
      part.view.furniture=targetFurn;
      part.view.play(interaction,this.unitSettings(actor),loop,1);
      part.key=JSON.stringify([{actor,interaction},this.catalog.get(this.layout?.items.find(i=>i.id===itemId)?.base||'')?.emptyVariants?.[0]?.id,undefined]);
      return;
     }
    }
    if(this.layout)this.applyLayout(this.layout,false);
   },
   clearFurnitureOverride:itemId=>{if(this.overrides.delete(itemId)&&this.layout)this.applyLayout(this.layout,false);},
   partClipFinished:itemId=>!!this.parts.get(itemId)?.view?.finished,
   onPat:actor=>this.api.cafePat(actor),
  });
  this.scene.add(this.visitors.group);
  this.scene.add(this.visitors.overlayGroup);
  this.scene.add(this.multiGroup);
  this.resizeObserver=new ResizeObserver(()=>this.resize());this.resizeObserver.observe(canvas);
  window.addEventListener('resize',this.onWindowResize);
  this.frame=requestAnimationFrame(this.draw);
 }
 private isRoomReady(){
  if(!this.layout)return false;
  for(const i of this.layout.items){
   if(this.layout.open&&i.mount!=='floor')continue;
   const p=this.parts.get(i.id);
   if(p&&p.box.isEmpty()&&!p.warning)return false;
  }
  return true;
 }
 private blockedCells(){
  const blocked=new Set<string>();
  if(!this.layout)return blocked;
  const W=this.layout.width,D=this.layout.depth;
  const roomMinX=-W*cell/2,roomMaxX=W*cell/2,roomMinZ=-D*cell/2,roomMaxZ=D*cell/2;
  for(const i of this.layout.items){
   if(this.layout.open&&i.mount!=='floor')continue;
   const p=this.parts.get(i.id);
   if(!p||p.box.isEmpty()){
    if(i.mount==='floor'){
     // Reserve the floor furniture's anchor cell while its GLB is still loading.
     const gx=Math.max(0,Math.min(W-1,Math.floor(i.x+W/2)));
     const gz=Math.max(0,Math.min(D-1,Math.floor(i.z+D/2)));
     blocked.add(`${gx},${gz}`);
    }
    continue;
   }
   const b=p.box.clone().applyMatrix4(p.object.matrixWorld);
   if(i.mount==='floor'){
    if(b.max.y<=.14)continue; // Rugs and flat floor mats remain walkable
    const minX=Math.max(0,Math.floor((b.min.x+.04)/cell+W/2)),maxX=Math.min(W-1,Math.floor((b.max.x-.04)/cell+W/2));
    const minZ=Math.max(0,Math.floor((b.min.z+.04)/cell+D/2)),maxZ=Math.min(D-1,Math.floor((b.max.z-.04)/cell+D/2));
    if(minX<=maxX&&minZ<=maxZ){
     for(let x=minX;x<=maxX;x++)for(let z=minZ;z<=maxZ;z++)blocked.add(`${x},${z}`);
    }
   }else{
    // Wall-mounted items extending below character height (pillars, arches, doorframes, shelves)
    // block the floor cells they protrude into inside the room.
    if(b.min.y>=1.15)continue;
    const ixMin=Math.max(roomMinX,b.min.x),ixMax=Math.min(roomMaxX,b.max.x);
    const izMin=Math.max(roomMinZ,b.min.z),izMax=Math.min(roomMaxZ,b.max.z);
    if(ixMax-ixMin<=.06||izMax-izMin<=.06)continue;
    const minX=Math.max(0,Math.floor((ixMin+.04)/cell+W/2)),maxX=Math.min(W-1,Math.floor((ixMax-.04)/cell+W/2));
    const minZ=Math.max(0,Math.floor((izMin+.04)/cell+D/2)),maxZ=Math.min(D-1,Math.floor((izMax-.04)/cell+D/2));
    if(minX<=maxX&&minZ<=maxZ){
     for(let x=minX;x<=maxX;x++)for(let z=minZ;z<=maxZ;z++)blocked.add(`${x},${z}`);
    }
   }
  }
  return blocked;
 }
 private specs(layout:CafeLayout){
  if(layout.multiCast?.length)return [];
  const specs:Spec[]=[];
  if(layout.fieldStage){
   const stageSpec=getFieldStage(layout.fieldStage);
   const useRaw=!!this.settings.cafeShowRawStage&&!!stageSpec?.rawModel;
   const emptyId=useRaw?`${layout.fieldStage}_raw`:layout.fieldStage;
   specs.push({id:shellId('fieldStage'),name:stageSpec?.name||layout.fieldStage,ref:{empty:emptyId},surface:'fieldStage'});
  }else{
   const surface=(kind:NonNullable<Spec['surface']>,base:string,variant?:string)=>{
    if(!base)return;
    const item=this.catalog.get(base);
    const empty=item?.emptyVariants?.find(v=>variant&&v.label===variant)?.id||base;
    specs.push({id:shellId(kind),name:item?.name||base,ref:{empty},surface:kind});
   };
   if(!layout.open||layout.openFloor)surface('floor',layout.floor);
   if(!layout.open){
    surface('left',layout.wall,'左墙');surface('right',layout.wall,'右墙');
    const wallItem=this.catalog.get(layout.wall);
    if(wallItem?.emptyVariants?.some(v=>v.label==='侧墙'))surface('corner',layout.wall,'侧墙');
    surface('background',layout.background);
   }
  }
  for(const i of layout.items){
   if(layout.open&&i.mount!=='floor')continue;
   const base=this.catalog.get(i.base);
   const empty=base?.emptyVariants?.find(v=>v.id===i.empty)?.id||base?.emptyVariants?.[0]?.id;
   const ov=layout.mode==='visit'?this.overrides.get(i.id):undefined;
   const ref:CafeRef=ov?{actor:ov.actor,interaction:ov.interaction}:layout.mode==='visit'&&empty?{empty}:i.actor?{actor:i.actor,interaction:i.interaction}:{empty:i.empty||empty||i.base};
   specs.push({id:i.id,item:i,name:base?.name||i.base,ref,fallback:empty});
  }
  return specs;
 }
 setLayout(layout:CafeLayout){
  if(layout.mode!=='visit')this.overrides.clear();
  this.applyLayout(layout,true);
 }
 private applyLayout(layout:CafeLayout,syncVisitors:boolean){
  this.layout=layout;
  const specs=this.specs(layout);const ids=new Set(specs.map(s=>s.id));
  for(const [id,p] of this.parts)if(!ids.has(id))this.remove(id,p);
  for(const s of specs){
   const key=JSON.stringify([s.ref,s.fallback,s.surface&&[layout.width,layout.depth]]);
   let p=this.parts.get(s.id);
   let needsLoad=false,priority=false;
    if(!p){
     p={key,loadGen:1,object:new T.Group(),box:new T.Box3(),baseBox:new T.Box3(),warning:'',name:s.name};
     this.parts.set(s.id,p);this.scene.add(p.object);
    needsLoad=true;
   }else if(p.key!==key){
    // Keep the currently visible model intact while the replacement loads so swaps never flash blank.
    p.key=key;p.name=s.name;p.loadGen++;
    needsLoad=true;priority=true;
   }
   if(needsLoad){
    const part=p,gen=p.loadGen;
    const job=()=>{if(this.parts.get(s.id)!==part||part.loadGen!==gen)return;this.busy++;
     void this.load(s,part,gen).finally(()=>{this.busy--;this.visitors.onRoomUpdated();this.pump();this.change();});};
    if(priority)this.queue.unshift(job);else this.queue.push(job);
   }
   if(s.item)this.place(p,s.item);
  }
  if(layout.multiCast?.length){
   this.gridKey='';this.clearGrid();
   this.visitors.sync({...layout,mode:'fixed',visitors:[]});
   void this.syncMultiCast(layout.multiCast);
   this.resize();
  }else{
   this.clearMultiCast();
   const gridKey=[layout.width,layout.depth,layout.open,layout.snap].join(':');
   if(this.gridKey!==gridKey){
    this.gridKey=gridKey;this.clearGrid();
    if(this.editor&&layout.snap){
     const x=layout.width/2,z=layout.depth/2,points:number[]=[];
     for(let i=Math.ceil(-x);i<=x;i++)points.push(i,0,-z,i,0,z);
     for(let i=Math.ceil(-z);i<=z;i++)points.push(-x,0,i,x,0,i);
     const geometry=new T.BufferGeometry();geometry.setAttribute('position',new T.Float32BufferAttribute(points,3));
     this.grid=new T.LineSegments(geometry,new T.LineBasicMaterial({color:0x76a2b8,transparent:true,opacity:.65}));
     this.grid.scale.setScalar(cell);this.grid.position.y=.012;this.scene.add(this.grid);
    }
    this.resize();
   }
   if(syncVisitors)this.visitors.sync(layout);
   this.visitors.onRoomUpdated();
  }
  this.updateShadowReceivers(layout);
  this.updateBackgroundPose();
  this.pump();this.highlight(this.selected);
 }
 private clearMultiCast(){
  if(!this.multiCast.length&&!this.multiRosterKey)return;
  this.multiGen++;
  this.multiRosterKey='';
  this.multiBounds=undefined;
  for(const mc of this.multiCast){
   mc.view?.audio.stop();
   mc.view?.dispose();
   mc.object.removeFromParent();
  }
  this.multiCast=[];
 }
 private computeMultiBounds(cast:MultiCastMember[]){
  const xs=cast.map(m=>m.x),zs=cast.map(m=>m.z??0);
  let minX=Math.min(...xs)-.62,maxX=Math.max(...xs)+.62;
  const minY=-.08,maxY=1.46;
  let minZ=Math.min(...zs)-.55,maxZ=Math.max(...zs)+.55;
  const wp=new T.Vector3();
  let hasCar=false;
  this.multiGroup.updateWorldMatrix(true,true);
  for(const mc of this.multiCast){
   if(!mc.view)continue;
   const carBone=mc.view.root.getObjectByName('bone_car')||undefined;
   if(carBone)hasCar=true;
   const startAct=mc.view.action(mc.member.action)||mc.view.idle;
   const endAct=mc.member.endAction?mc.view.action(mc.member.endAction):undefined;
   const acts=endAct&&endAct!==startAct?[startAct,endAct]:[startAct];
   const savedAction=mc.view.active;
   const savedTime=savedAction?.time??0;
   const savedPaused=savedAction?.paused??false;
   for(const act of acts){
    const dur=Math.max(0,act.getClip().duration);
    const steps=dur>0.05?12:1;
    mc.view.mixer.stopAllAction();
    act.reset().setEffectiveWeight(1).play();
    for(let k=0;k<=steps;k++){
     mc.view.mixer.setTime(dur*k/steps);
     mc.object.updateWorldMatrix(true,true);
     if(mc.bip){
      mc.bip.getWorldPosition(wp);
      if(Number.isFinite(wp.x)&&Number.isFinite(wp.z)&&Math.abs(wp.x)<6&&Math.abs(wp.z)<6){
       minX=Math.min(minX,wp.x-.68);maxX=Math.max(maxX,wp.x+.68);
       minZ=Math.min(minZ,wp.z-.55);maxZ=Math.max(maxZ,wp.z+.55);
      }
     }
     if(carBone){
      carBone.getWorldPosition(wp);
      if(Number.isFinite(wp.x)&&Number.isFinite(wp.z)&&Math.abs(wp.x)<6&&Math.abs(wp.z)<6){
       minX=Math.min(minX,wp.x-1.05);maxX=Math.max(maxX,wp.x+1.05);
       minZ=Math.min(minZ,wp.z-.85);maxZ=Math.max(maxZ,wp.z+.85);
      }
     }
    }
   }
   mc.view.mixer.stopAllAction();
   if(savedAction){
    savedAction.reset().setEffectiveWeight(1).play();
    mc.view.mixer.setTime(savedTime);
    savedAction.paused=savedPaused;
    mc.object.updateWorldMatrix(true,true);
   }
  }
  if(hasCar&&maxX>2.5)maxX+=0.55;
  this.multiBounds={minX,maxX,minY,maxY,minZ,maxZ};
 }
 private loadCharPayload(actor:string):Promise<CafePayload>{
  const hit=this.charAssetCache.get(actor);
  if(hit){
   this.charAssetCache.delete(actor);
   this.charAssetCache.set(actor,hit);
   return hit;
  }
  const p=this.api.cafeAsset({character:actor}).catch(err=>{this.charAssetCache.delete(actor);throw err;});
  this.charAssetCache.set(actor,p);
  if(this.charAssetCache.size>10){
   const oldest=this.charAssetCache.keys().next().value;
   if(oldest!==undefined)this.charAssetCache.delete(oldest);
  }
  return p;
 }
 private async syncMultiCast(cast:MultiCastMember[]){
  const rosterKey=JSON.stringify(cast.map(m=>[m.actor,m.action,m.endAction||'']));
  // Fast path: when only spacing/position/yaw changes, move existing rigs in-place at 60 FPS with ZERO GLB reload!
  // When clicking the same preset again unchanged, cleanly replay the synchronized start animation.
  if(rosterKey===this.multiRosterKey&&this.multiCast.length===cast.length){
   let moved=false;
   for(let i=0;i<cast.length;i++){
    const m=cast[i],mc=this.multiCast[i];
    if(mc.member.x!==m.x||(mc.member.z??0)!==(m.z??0)||(mc.member.yaw??0)!==(m.yaw??0))moved=true;
    mc.member=m;
    mc.object.position.set(m.x,0,m.z??0);
    mc.object.rotation.y=(m.yaw??0)*Math.PI/180;
   }
   if(moved){
    this.computeMultiBounds(cast);
    this.multiGroup.updateWorldMatrix(true,true);
    this.resize();
   }else{
    this.replayMultiCast();
    this.multiGroup.updateWorldMatrix(true,true);
   }
   return;
  }
  this.clearMultiCast();
  this.multiRosterKey=rosterKey;
  // These three clips implement one vehicle trajectory. Costume speed
  // overrides would make the riders drift out of their seats.
  this.multiUsesGlobalSpeed=cast.length===3&&['seia_swimsuit','nagisa_swimsuit','mika_swimsuit'].every(actor =>
   cast.some(member => member.actor===actor&&member.action==='original_victory_start_interaction'&&
    member.endAction==='original_victory_end_interaction'));
  const gen=++this.multiGen;
  const entries=cast.map(member=>{
   const object=new T.Group();
   object.position.set(member.x,0,member.z??0);
   object.rotation.y=(member.yaw??0)*Math.PI/180;
   this.multiGroup.add(object);
   return {member,object,bip:undefined as T.Object3D|undefined,phase:'start' as 'start'|'end',view:undefined as SceneView|undefined};
  });
  this.multiCast=entries;
  this.busy++;
  try{
   const loaded=await Promise.all(entries.map(async entry=>{
    const payload=await this.loadCharPayload(entry.member.actor);
    const activeClips=new Set<string>();
    const actClip=payload.character.actions?.find(a=>a.id===entry.member.action)?.clip;
    if(actClip)activeClips.add(actClip);
    const endClip=entry.member.endAction?payload.character.actions?.find(a=>a.id===entry.member.endAction)?.clip:undefined;
    if(endClip)activeClips.add(endClip);
    if(!activeClips.size)activeClips.add(payload.character.animations.idle);
    const view=await SceneView.create(
     payload,
     this.unitSettings(entry.member.actor),
     this.audio?(clip=>this.audio!(entry.member.actor,clip)):undefined,
     this.camera,
     activeClips,
    );
    return {entry,payload,view};
   }));
   if(this.disposed||this.multiGen!==gen){
    for(const item of loaded)item.view.dispose();
    return;
   }
   const isSweetsBand = ['kazusa_band','airi_band','yoshimi_band'].every(actor =>
    cast.some(member => member.actor === actor && member.action === 'original_victory_start_interaction'));
   for(const {entry,payload,view} of loaded){
    if(isSweetsBand && entry.member.actor === 'yoshimi_band'){
     // Yoshimi's standalone clip carries a drum FX. The trio stage has no
     // drums, and Natsu brings her own animated instrument to the quartet.
     view.root.traverse(node => {
      if(/^action_fx_\d+_FX_CH0220_Motion_Victory_Interaction_Drum$/.test(node.name))node.visible=false;
     });
    }
    view.root.removeFromParent();
    view.root.position.set(0,0,0);
    view.root.rotation.set(0,payload.character.yaw||0,0);
    view.root.scale.setScalar(1);
    entry.object.add(view.root);
    entry.view=view;
    entry.bip=view.root.getObjectByName('Bip001')||undefined;
   }
   this.computeMultiBounds(cast);
   this.replayMultiCast();
   this.multiGroup.updateWorldMatrix(true,true);
   this.resize();
   this.change();
  }catch{
   // Leave partial/empty state gracefully if an actor asset failed
  }finally{
   this.busy--;
  }
 }
 replayMultiCast(){
  for(const mc of this.multiCast){
   if(!mc.view)continue;
   mc.phase='start';
   const action=mc.view.actions.has(mc.member.action)?mc.member.action:'idle';
   const hasEnd=Boolean(mc.member.endAction&&mc.view.actions.has(mc.member.endAction));
   const us=this.multiUnitSettings(mc.member.actor);
   mc.view.play(action,us,!hasEnd,1,true);
   mc.view.update(0,us,zero,0,false);
  }
 }
 private clearShadowReceivers(){
  for(const child of [...this.shadowGroup.children]){
   child.removeFromParent();
   if((child as T.Mesh).isMesh)(child as T.Mesh).geometry.dispose();
  }
 }
 private updateShadowReceivers(layout:CafeLayout){
  if(layout.multiCast?.length){
   if(this.shadowKey!=='multi:none'){
    this.shadowKey='multi:none';
    this.clearShadowReceivers();
   }
   return;
  }
  const stage=getFieldStage(layout.fieldStage);
  if(stage){
   const key=`field:${stage.id}`;
   if(this.shadowKey===key)return;
   this.shadowKey=key;
   this.clearShadowReceivers();
   const b=stage.walkBounds;
   const zones=stage.floorZones?.length
    ? stage.floorZones.map(z=>({y:z.y,b:z.walkBounds}))
    : [{y:0,b}];
   let maxSpan=0;
   for(const z of zones){
    const W=(z.b.maxX-z.b.minX)+0.7,D=(z.b.maxZ-z.b.minZ)+0.7;
    maxSpan=Math.max(maxSpan,W,D);
    const floor=new T.Mesh(new T.PlaneGeometry(W,D),this.shadowMat);
    floor.rotation.x=-Math.PI/2;
    floor.position.set((z.b.minX+z.b.maxX)/2,z.y+.004,(z.b.minZ+z.b.maxZ)/2);
    floor.receiveShadow=true;
    floor.renderOrder=2;
    floor.userData.BA_auxiliary=true;
    this.shadowGroup.add(floor);
   }
   const W=(b.maxX-b.minX)+0.7,D=(b.maxZ-b.minZ)+0.7;
   const half=Math.max(maxSpan,W,D)*.85+3.5;
   Object.assign(this.sunLight.shadow.camera,{left:-half,right:half,top:half,bottom:-half});
   this.sunLight.shadow.camera.updateProjectionMatrix();
   if(stage.id==='field_833_zone01_stage'){
    const wallH=3.0;
    const fb=stage.framingBounds;
    const leftWall=new T.Mesh(new T.PlaneGeometry(D,wallH),this.shadowMat);
    leftWall.rotation.y=Math.PI/2;
    leftWall.position.set(fb.min[0]+0.16,wallH/2,(b.minZ+b.maxZ)/2);
    leftWall.receiveShadow=true;
    leftWall.renderOrder=2;
    leftWall.userData.BA_auxiliary=true;
    this.shadowGroup.add(leftWall);
    const rightWall=new T.Mesh(new T.PlaneGeometry(W,wallH),this.shadowMat);
    rightWall.position.set((b.minX+b.maxX)/2,wallH/2,fb.min[2]+0.18);
    rightWall.receiveShadow=true;
    rightWall.renderOrder=2;
    rightWall.userData.BA_auxiliary=true;
    this.shadowGroup.add(rightWall);
   }
   return;
  }
  const wallH=layout.open?0:Math.max(3.6,this.parts.get('@left')?.box.max.y||0,this.parts.get('@right')?.box.max.y||0);
  const key=[layout.width,layout.depth,layout.open,layout.openFloor,Math.round(wallH*20)].join(':');
  if(this.shadowKey===key)return;
  this.shadowKey=key;
  this.clearShadowReceivers();
  const W=layout.width*cell,D=layout.depth*cell;
  const half=Math.max(W,D)*.78+2.5;
  Object.assign(this.sunLight.shadow.camera,{left:-half,right:half,top:half,bottom:-half});
  this.sunLight.shadow.camera.updateProjectionMatrix();
  if(!layout.open||layout.openFloor){
   const floor=new T.Mesh(new T.PlaneGeometry(W,D),this.shadowMat);
   floor.rotation.x=-Math.PI/2;
   floor.position.y=.003;
   floor.receiveShadow=true;
   floor.renderOrder=2;
   floor.userData.BA_auxiliary=true;
   this.shadowGroup.add(floor);
  }
  if(!layout.open){
   const left=new T.Mesh(new T.PlaneGeometry(D,wallH),this.shadowMat);
   left.rotation.y=Math.PI/2;
   left.position.set(-W/2+.008,wallH/2,0);
   left.receiveShadow=true;
   left.renderOrder=2;
   left.userData.BA_auxiliary=true;
   this.shadowGroup.add(left);
   const right=new T.Mesh(new T.PlaneGeometry(W,wallH),this.shadowMat);
   right.position.set(0,wallH/2,-D/2+.008);
   right.receiveShadow=true;
   right.renderOrder=2;
   right.userData.BA_auxiliary=true;
   this.shadowGroup.add(right);
  }
 }
 private clearGrid(){if(this.grid){this.grid.removeFromParent();this.grid.geometry.dispose();this.grid.material.dispose();this.grid=undefined;}}
 private pump(){while(!this.disposed&&this.busy<4&&this.queue.length)this.queue.shift()!();}
 private clearPartContent(p:Part){
  const oldView=p.view;
  p.view=undefined;p.portal=undefined;
  p.object.traverse(o=>{
   if(o instanceof T.InstancedMesh)o.dispose();
   else if(o instanceof T.Mesh&&o.userData.bgMat){o.geometry.dispose();(o.userData.bgMat as T.ShaderMaterial).dispose();}
  });
  p.object.clear();
  oldView?.dispose();
 }
 private async load(s:Spec,p:Part,gen:number){
  let view:SceneView|undefined;
  let fallbackWarning='';
  try{
   const make=async(ref:CafeRef)=>{
    const payload=await this.api.cafeAsset(ref);
    if(this.parts.get(s.id)!==p||p.loadGen!==gen)return;
    return SceneView.create(payload,this.unitSettings(payload.character.id),this.audio?(clip=>this.audio!(payload.character.id,clip)):undefined,this.camera);
   };
   try{
    if(s.item&&'actor' in s.ref){const ref=s.ref,entry=this.catalog.get(s.item.base);if(!entry?.variants.some(v=>v.participants.some(p=>p.characterId===ref.actor&&p.furnitureId===ref.interaction)))throw Error('目录中缺少已选互动 '+ref.interaction);}
    view=await make(s.ref);}
   catch(err){if(!s.fallback||('empty' in s.ref&&s.ref.empty===s.fallback))throw err;fallbackWarning='互动资源不可用，已显示无人版本：'+String(err);view=await make({empty:s.fallback});}
   if(!view||this.parts.get(s.id)!==p||p.loadGen!==gen){view?.dispose();return;}
   view.root.removeFromParent();
   view.root.position.set(0,0,0);view.root.rotation.set(0,0,0);view.root.scale.set(1,1,1);
   view.root.updateMatrixWorld(true);
   let measured:T.Box3|undefined;
   let measuredBase:T.Box3|undefined;
   if(!s.surface){
    // Measure full visual bounds (p.box) and floor-contact footprint (p.baseBox, y<=0.45m)
    // while view.root is detached at world origin so SkinnedMesh.computeBoundingBox() never
    // bakes p.object's transform into local bounds, and overhanging foliage doesn't trip OOB.
    const measure=(skipStencil:boolean)=>{
     const box=new T.Box3(),base=new T.Box3(),v=new T.Vector3(),meshBox=new T.Box3();
     view!.root.traverseVisible(o=>{const mesh=o as T.Mesh;if(!mesh.isMesh||mesh.userData.BA_auxiliary)return;
      if(skipStencil){const mats=Array.isArray(mesh.material)?mesh.material:[mesh.material];if(mats.every(m=>!!m.userData.BA_stencil))return;}
      if(!view!.furniture?.standalone){
       let own=false;for(let n:T.Object3D|null=mesh;n&&n!==view!.root;n=n.parent)if(n.name.startsWith('furniture_')){own=true;break;}
       if(!own)return;
      }
      const skinned=mesh as T.SkinnedMesh;
      if(skinned.isSkinnedMesh&&skinned.skeleton)skinned.skeleton.update();
      const shape=skinned.isSkinnedMesh?skinned:mesh.geometry;
      shape.computeBoundingBox();
      if(shape.boundingBox){
       meshBox.copy(shape.boundingBox).applyMatrix4(mesh.matrixWorld);
       box.union(meshBox);
       if(meshBox.max.y<=.45){
        base.union(meshBox);
       }else if(meshBox.min.y<=.45){
        const pos=mesh.geometry.getAttribute('position');
        if(pos){
         for(let i=0;i<pos.count;i++){
          v.fromBufferAttribute(pos,i);
          if(skinned.isSkinnedMesh)skinned.applyBoneTransform(i,v);
          v.applyMatrix4(mesh.matrixWorld);
          if(v.y<=.45)base.expandByPoint(v);
         }
        }
       }
      }
     });
     return {box,base};
    };
    const res=measure(true);
    if(res.box.isEmpty()){const fallback=measure(false);res.box.copy(fallback.box);res.base.copy(fallback.base);}
    measured=res.box;measuredBase=res.base;
   }
   // Atomic in-place swap: replace old view & attach new view in one synchronous tick (zero blank flash).
   this.clearPartContent(p);
   p.view=view;p.warning=fallbackWarning;
   if(s.surface){
    this.buildSurface(s.surface,p);
   }else{
    if(measured&&!measured.isEmpty())p.box.copy(measured);
    if(p.box.isEmpty())p.box.set(new T.Vector3(-.3,0,-.3),new T.Vector3(.3,.6,.3));
    if(measuredBase&&!measuredBase.isEmpty())p.baseBox.copy(measuredBase);
    else p.baseBox.copy(p.box);
    p.object.add(view.root);p.object.updateWorldMatrix(true,true);
    const ov=s.item?this.overrides.get(s.item.id):undefined;
    if(ov&&ov.loop===false&&view.furniture){
     view.play(view.furniture.id,this.unitSettings(view.character.id),false,1);
    }
    this.setupPortal(p,s.item);
    const isFlatCarpet=s.item?.mount==='floor'&&p.box.max.y<=.14;
    if(!isFlatCarpet){
     const skipPortal=new Set<T.Object3D>([
      ...(p.portal?.holes.map(h=>h.mesh)||[]),
      ...(p.portal?.covers||[]),
      ...(p.portal?.interiors||[]),
     ]);
     view.root.traverse(o=>{
      const mesh=o as T.Mesh;
      if(mesh.isMesh&&!skipPortal.has(mesh)&&isShadowCasterMesh(mesh))mesh.castShadow=true;
     });
    }
   }
   this.visitors.onPartSwapped(s.id);
   this.highlight(this.selected);
  }catch(err){
   if(this.parts.get(s.id)===p&&p.loadGen===gen){
    p.warning=String(err);
    this.visitors.onPartSwapped(s.id);
   }
   if(p.view!==view)view?.dispose();
  }
 }
 private unitSettings(actor:string){return {...this.settings,character:actor,soundEnabled:!this.editor&&this.settings.soundEnabled};}
 private multiUnitSettings(actor:string){
  const settings=this.unitSettings(actor);
  if(this.multiUsesGlobalSpeed)settings.speedOverrides={};
  return settings;
 }
 private setupPortal(p:Part,item?:CafeItem){
  const holes:{mesh:T.Mesh;bias:number}[]=[];
  const holeAncestors=new Set<T.Object3D>();
  const covers:T.Mesh[]=[];
  const interiors:T.Mesh[]=[];
  const interiorAncestors=new Set<T.Object3D>();
  p.object.traverse(o=>{
   const mesh=o as T.Mesh;if(!mesh.isMesh)return;
   const mats=Array.isArray(mesh.material)?mesh.material:[mesh.material];
   if(mats.every(m=>m.userData.BA_stencil?.mode==='mask')){
    if(mats.some(m=>m.userData.BA_stencil?.ref===7)){
     mesh.geometry.computeBoundingBox();
     const maxX=mesh.geometry.boundingBox?.max.x??0;
     const bias=item?.mount!=='floor'&&maxX>-0.005?maxX+0.012:0.002;
     holes.push({mesh,bias});
     for(let n:T.Object3D|null=mesh.parent;n&&n!==p.object;n=n.parent)holeAncestors.add(n);
    }else covers.push(mesh);
   }else if(mats.some(m=>(m.userData.BA_stencil?.mode==='equal'&&m.userData.BA_stencil.ref===7)||m.userData.BA_clipStencil===7)){
    for(const m of mats){
     if((m.userData.BA_stencil?.mode==='equal'&&m.userData.BA_stencil.ref===7)||m.userData.BA_clipStencil===7){
      m.stencilWrite=true;m.stencilRef=7;m.stencilFunc=T.EqualStencilFunc;
      m.stencilZPass=T.KeepStencilOp;m.stencilZFail=T.KeepStencilOp;m.stencilFail=T.KeepStencilOp;
     }
    }
    interiors.push(mesh);
    for(let n:T.Object3D|null=mesh.parent;n&&n!==p.object;n=n.parent)interiorAncestors.add(n);
   }
  });
  if(holes.length||covers.length){
   p.portal={holes,holeAncestors,covers,interiors,interiorAncestors};
  }
 }
 private buildSurface(kind:NonNullable<Spec['surface']>,p:Part){
  const source=p.view!.root;source.updateMatrixWorld(true);
  if(kind==='fieldStage'){
   source.traverse(o=>{
    const mesh=o as T.Mesh;
    if(!mesh.isMesh)return;
    mesh.userData.shell=true;
    mesh.userData.fieldStage=true;
    const mats=Array.isArray(mesh.material)?mesh.material:[mesh.material];
    const isMirrorOnly=!!mesh.userData.BA_mirrorOnly||mats.some(m=>!!m.userData.BA_mirrorOnly);
    if(isMirrorOnly){mesh.userData.BA_mirrorOnly=true;mesh.userData.BA_auxiliary=true;mesh.visible=false;return;}
    const skipCast=/room_01|floor|ground|carpet|_ao|BG|shining|Mirror_RT|^light\d*$|^bedside_lamp_glow$|^streetlamp_glow_|^plinth_skirt$|^harbor_water_surface$|^window_sky_backdrop$|_OL$/i.test(mesh.name)||mats.some(m=>!!m.userData.BA_fieldOutline||!!m.userData.BA_fieldBackdrop||!!m.userData.BA_mirrorSurface||!!m.userData.BA_fieldEmissive||!!m.userData.BA_additive||!!m.userData.BA_stencil||!!m.userData.BA_clipStencil);
    if(!skipCast&&isShadowCasterMesh(mesh))mesh.castShadow=true;
   });
   p.object.add(source);
   p.object.updateWorldMatrix(true,true);
   this.setupPortal(p);
   p.box.setFromObject(p.object);
   this.resize();
   return;
  }
  if(kind==='background'){
   let map:T.Texture|null=null;
   source.traverse(o=>{
    const mesh=o as T.Mesh;if(!mesh.isMesh||map)return;
    const mats=Array.isArray(mesh.material)?mesh.material:[mesh.material];
    for(const m of mats){
     const basic=m as T.MeshBasicMaterial;
     if(basic.map){map=basic.map;break;}
    }
   });
   if(map){
    const img=(map as T.Texture).image as {width?:number;height?:number}|undefined;
    const imgW=img?.width||1024,imgH=img?.height||576;
    const bgMat=new T.ShaderMaterial({
     uniforms:{
      uMap:{value:map},
      uViewAspect:{value:1},
      uTexAspect:{value:imgW/imgH},
      uFeather:{value:(this.layout?.bgFeather??30)/100},
      uBlur:{value:(this.layout?.bgBlur??25)/100},
      uTexel:{value:new T.Vector2(1/imgW,1/imgH)},
      uTint:{value:new T.Vector3(1,1,1)},
     },
     vertexShader:BG_VERTEX,
     fragmentShader:BG_FRAGMENT,
     transparent:true,depthWrite:false,depthTest:true,side:T.DoubleSide,
    });
    const bgMesh=new T.Mesh(new T.PlaneGeometry(1,1),bgMat);
    bgMesh.renderOrder=-1000;bgMesh.frustumCulled=false;bgMesh.userData.bgMat=bgMat;bgMesh.userData.shell=true;
    p.object.add(bgMesh);
   }
   source.removeFromParent();
   this.resize();
   return;
  }
  const bounds=new T.Box3().setFromObject(source),size=bounds.getSize(new T.Vector3()),center=bounds.getCenter(new T.Vector3());
  const baseBounds=new T.Box3(),vertex=new T.Vector3();
  if(kind==='left'||kind==='right'||kind==='corner'){
   source.traverseVisible(o=>{const mesh=o as T.Mesh;if(!mesh.isMesh||mesh.userData.BA_auxiliary)return;
    const pos=mesh.geometry.getAttribute('position');if(!pos)return;
    for(let i=0;i<pos.count;i++){vertex.fromBufferAttribute(pos,i).applyMatrix4(mesh.matrixWorld);if(vertex.y<.5)baseBounds.expandByPoint(vertex);}
   });
  }
  if(baseBounds.isEmpty())baseBounds.copy(bounds);
  const baseSize=baseBounds.getSize(new T.Vector3()),baseCenter=baseBounds.getCenter(new T.Vector3());
  const w=this.layout.width*cell,d=this.layout.depth*cell;
  const proto=new T.Group();const positions:T.Vector3[]=[];
  if(kind==='floor'){
   proto.scale.set(cell/Math.max(.01,size.x),1,cell/Math.max(.01,size.z));
   // The native tile has skirts on its -X and +Z edges. Face both exposed edges towards the room camera.
   proto.rotation.y=Math.PI/2;
   const origin=center.clone().multiply(proto.scale).applyEuler(proto.rotation);
   proto.position.set(-origin.x,-bounds.max.y,-origin.z);
   for(let x=0;x<this.layout.width;x++)for(let z=0;z<this.layout.depth;z++)positions.push(new T.Vector3((x+.5)*cell-w/2,0,(z+.5)*cell-d/2));
  }else if(kind==='corner'){
   // Official wall_side fills the exterior 0.3m x 0.3m corner behind where the left and right walls meet.
   proto.rotation.y=Math.PI/2;
   const origin=baseCenter.clone().applyEuler(proto.rotation);
   const halfX=baseSize.z/2,halfZ=baseSize.x/2;
   proto.position.set(-w/2-halfX-origin.x,0,-d/2-halfZ-origin.z);
   positions.push(new T.Vector3());
  }else{
   // Native wall inner faces sit at Z=0 (left) and X=0 (right) with 0.3m thickness extending outward.
   // Only center along the wall length so both walls stay flush with the floor edge and never swallow each other's corner trim.
   const left=kind==='left',along=left?d:w,long=Math.max(.01,baseSize.x,baseSize.z),count=Math.max(1,Math.round(along/long));
   const rotate=(baseSize.x>baseSize.z)===left;
   proto.rotation.y=rotate?Math.PI/2:0;
   proto.scale.set(baseSize.x>=baseSize.z?along/count/long:1,1,baseSize.z>baseSize.x?along/count/long:1);
   const offset=baseCenter.clone().multiply(proto.scale).applyEuler(proto.rotation);
   proto.position.set(left?0:-offset.x,0,left?-offset.z:0);
   for(let j=0;j<count;j++)positions.push(left?new T.Vector3(-w/2,0,(j+.5)*along/count-d/2):new T.Vector3((j+.5)*along/count-w/2,0,-d/2));
  }
  proto.updateMatrix();const translation=new T.Matrix4();
  source.traverseVisible(o=>{const mesh=o as T.Mesh;if(!mesh.isMesh||mesh.userData.BA_auxiliary)return;
   // Walls and floors render as solid 3D geometry; portals cut depth-tested windows in Pass 2.
   const mats=Array.isArray(mesh.material)?mesh.material:[mesh.material];
   for(const m of mats)m.stencilWrite=false;
   const instances=new T.InstancedMesh(mesh.geometry,mesh.material,positions.length);
   for(const [j,pos] of positions.entries())instances.setMatrixAt(j,translation.makeTranslation(pos.x,pos.y,pos.z).multiply(proto.matrix).multiply(mesh.matrixWorld));
   instances.computeBoundingSphere();instances.userData.shell=true;p.object.add(instances);
  });source.removeFromParent();
  p.object.updateWorldMatrix(true,true);p.box.setFromObject(p.object);this.resize();
 }
 private place(p:Part,i:CafeItem){
  const w=this.layout.width*cell,d=this.layout.depth*cell;
  p.object.position.set(i.mount==='left'?-w/2+i.x*cell:i.x*cell,i.height,i.mount==='right'?-d/2+i.z*cell:i.z*cell);
  // Native wall decorations are authored on wall_right (-X faces into room, +X recesses behind wall).
  // On left wall (-X wall, room is +X) rotate 180 deg; on right wall (-Z wall, room is +Z) rotate +90 deg.
  p.object.rotation.y=i.yaw*Math.PI/180+(i.mount==='left'?Math.PI:i.mount==='right'?Math.PI/2:0);
  p.object.updateWorldMatrix(true,true);
 }
 getView(){return {...this.viewAngles};}
 setView(yaw:number,pitch:number,roll:number){
  this.viewAngles={yaw:Number.isFinite(yaw)?yaw:0,pitch:Number.isFinite(pitch)?pitch:0,roll:Number.isFinite(roll)?roll:0};
  this.resize();
 }
 private updateBackgroundPose(){
  const bg=this.parts.get('@background');if(!bg||!this.layout)return;
  const viewW=Math.max(.01,this.camera.right-this.camera.left),viewH=Math.max(.01,this.camera.top-this.camera.bottom);
  const span=Math.hypot(this.layout.width*cell,this.layout.depth*cell);
  const dir=this.camera.getWorldDirection(new T.Vector3());
  bg.object.quaternion.copy(this.camera.quaternion);
  bg.object.position.copy(this.camera.position).addScaledVector(dir,Math.min(this.camera.far-5,span+36));
  bg.object.scale.set(viewW,viewH,1);
  bg.object.updateWorldMatrix(true,true);
  const bgMat=(bg.object.children[0] as T.Mesh|undefined)?.userData.bgMat as T.ShaderMaterial|undefined;
  if(bgMat){
   bgMat.uniforms.uViewAspect.value=viewW/viewH;
   bgMat.uniforms.uFeather.value=(this.layout.bgFeather??30)/100;
   bgMat.uniforms.uBlur.value=(this.layout.bgBlur??25)/100;
  }
 }
 resize(){
  if(!this.layout||this.disposed)return;const {clientWidth:w,clientHeight:h}=this.canvas;if(!w||!h)return;
  const sizeChanged=this.size.x!==w||this.size.y!==h;
  if(sizeChanged){this.size.set(w,h);this.renderer.setSize(w,h,false);}
  const autoExpand=this.settings.cafeAutoExpandView!==false;
  const showRaw=!!this.settings.cafeShowRawStage;
  this.lastAutoExpand=autoExpand;
  this.lastShowRawStage=showRaw;
  const multi=this.layout.multiCast;
  if(multi?.length){
   const xs=multi.map(m=>m.x),zs=multi.map(m=>m.z??0);
   const bounds=this.multiBounds||{
    minX:Math.min(...xs)-.62,maxX:Math.max(...xs)+.62,
    minY:-.08,maxY:1.46,
    minZ:Math.min(...zs)-.55,maxZ:Math.max(...zs)+.55,
   };
   const {minX,maxX,minY,maxY,minZ,maxZ}=bounds;
   const focus=new T.Vector3((minX+maxX)/2,.66,(minZ+maxZ)/2);
   const spanDiag=Math.hypot(maxX-minX,maxY-minY,maxZ-minZ);
   const az=-this.viewAngles.yaw,el=0.22-this.viewAngles.pitch,r=Math.max(12,spanDiag*1.6);
   const rot=new T.Quaternion().setFromEuler(new T.Euler(-el,az,0,'YXZ'));
   this.camera.up.set(0,1,0).applyQuaternion(rot);
   this.camera.position.copy(focus).add(new T.Vector3(0,0,r).applyQuaternion(rot));this.camera.lookAt(focus);
   if(this.viewAngles.roll)this.camera.rotateZ(-this.viewAngles.roll);
   this.camera.updateMatrixWorld();
   const extent=new T.Box3();
   for(const x of [minX,maxX])for(const y of [minY,maxY])for(const z of [minZ,maxZ])extent.expandByPoint(new T.Vector3(x,y,z).applyMatrix4(this.camera.matrixWorldInverse));
   const v=1.08*Math.max(Math.abs(extent.min.y),extent.max.y,-extent.min.x*h/w,extent.max.x*h/w)*cafeViewportScale(this.settings);
   Object.assign(this.camera,{left:-v*w/h,right:v*w/h,top:v,bottom:-v,far:Math.max(180,r*3)});this.camera.updateProjectionMatrix();
   this.updateShadowReceivers(this.layout);
   if(sizeChanged&&this.running){this.renderFrame(0);this.clock.reset();}
   return;
  }
  const stage=getFieldStage(this.layout.fieldStage);
  const fb=stage
   ?(showRaw&&stage.rawFramingBounds
     ?stage.rawFramingBounds
     :(autoExpand&&stage.fullFramingBounds?stage.fullFramingBounds:stage.framingBounds))
   :undefined;
  const halfW=this.layout.width*cell/2,halfD=this.layout.depth*cell/2,pad=this.layout.open?0:.45;
  const top=fb?fb.max[1]:this.layout.open?1.5:Math.max(2,this.parts.get('@left')?.box.max.y||0,this.parts.get('@right')?.box.max.y||0);
  const focus=fb
   ?new T.Vector3((fb.min[0]+fb.max[0])/2,(fb.min[1]+fb.max[1])*.38,(fb.min[2]+fb.max[2])/2)
   :new T.Vector3(0,top*.38,0);
  const spanDiag=fb?Math.hypot(fb.max[0]-fb.min[0],fb.max[1]-fb.min[1],fb.max[2]-fb.min[2]):20;
  const az=Math.atan2(12,15)-this.viewAngles.yaw,el=Math.atan2(10,Math.hypot(12,15))-this.viewAngles.pitch,r=Math.max(Math.hypot(12,10,15),spanDiag*.95);
  const rot=new T.Quaternion().setFromEuler(new T.Euler(-el,az,0,'YXZ'));
  this.camera.up.set(0,1,0).applyQuaternion(rot);
  this.camera.position.copy(focus).add(new T.Vector3(0,0,r).applyQuaternion(rot));this.camera.lookAt(focus);
  if(this.viewAngles.roll)this.camera.rotateZ(-this.viewAngles.roll);
  this.camera.updateMatrixWorld();
  const extent=new T.Box3();
  const xs=fb?[fb.min[0],fb.max[0]]:[-halfW-pad,halfW];
  const ys=fb?[fb.min[1],fb.max[1]]:[-.3,top];
  const zs=fb?[fb.min[2],fb.max[2]]:[-halfD-pad,halfD];
  for(const x of xs)for(const y of ys)for(const z of zs)extent.expandByPoint(new T.Vector3(x,y,z).applyMatrix4(this.camera.matrixWorldInverse));
  const v=1.08*Math.max(Math.abs(extent.min.y),extent.max.y,-extent.min.x*h/w,extent.max.x*h/w)*cafeViewportScale(this.settings);
  Object.assign(this.camera,{left:-v*w/h,right:v*w/h,top:v,bottom:-v,far:Math.max(180,r*3)});this.camera.updateProjectionMatrix();
  this.updateShadowReceivers(this.layout);
  this.updateBackgroundPose();
  // renderer.setSize() clears the WebGL drawing buffer; repaint synchronously in the same frame
  // so Chromium/Windows DWM never composites a blank transparent flash during wheel resize.
  if(sizeChanged&&this.running){this.renderFrame(0);this.clock.reset();}
 }
 private isChainVisible(obj:T.Object3D){
  for(let n:T.Object3D|null=obj;n;n=n.parent)if(!n.visible)return false;
  return true;
 }
 private draw=(now:number)=>{
  if(this.disposed)return;this.frame=requestAnimationFrame(this.draw);
  if(!this.running||!this.layout||!this.clock.shouldRender(now,this.settings.fpsLimit))return;
  const dt=this.last?Math.min((now-this.last)/1000,.1):0;this.last=now;
  this.renderFrame(dt);
 };
 private renderFrame(dt:number){
  if(this.disposed||!this.layout||this.rendering)return;
  if((this.settings.cafeAutoExpandView!==false)!==this.lastAutoExpand){this.resize();}
  if(!!this.settings.cafeShowRawStage!==this.lastShowRawStage){
   this.lastShowRawStage=!!this.settings.cafeShowRawStage;
   this.applyLayout(this.layout,false);
   this.resize();
  }
  this.rendering=true;
  try{
  const shadowsOn=!!this.settings.shadows&&!this.layout.multiCast?.length;
  const stage=getFieldStage(this.layout.fieldStage);
  const fieldLightOverride=resolveFieldLightingOverride(stage?.lightingPreset);
  const dl=resolveCafeDaylight(this.settings);
  this.renderer.shadowMap.enabled=shadowsOn;
  this.renderer.shadowMap.autoUpdate=false;
  this.sunLight.castShadow=shadowsOn;
  lightDirectionFromAngles(fieldLightOverride?.azimuth??dl.azimuth,fieldLightOverride?.elevation??dl.elevation,this.sunLight.position).multiplyScalar(24);
  this.shadowMat.opacity=dl.shadowOpacity;
  this.shadowMat.color.setHex(fieldLightOverride?.shadowColor??dl.shadowColor);
  this.shadowGroup.visible=shadowsOn;
  const bgMat=(this.parts.get('@background')?.object.children[0] as T.Mesh|undefined)?.userData.bgMat as T.ShaderMaterial|undefined;
  if(bgMat?.uniforms.uTint){
   if(this.settings.lighting&&this.settings.cafeLightColor!==false)bgMat.uniforms.uTint.value.set(...dl.bgTint);
   else bgMat.uniforms.uTint.value.set(1,1,1);
  }
  // Sync daylight & color tint for ALL parts; apply stage lightingPreset to interactive props so night/dim stages match!
  const views:SceneView[]=[];
  for(const [id,p] of this.parts.entries()){
   if(!p.view)continue;
   const lo=id==='@fieldStage'?undefined:fieldLightOverride;
   if(p.view.root.parent){
    p.view.update(dt,this.unitSettings(p.view.character.id),zero,0,false,lo);
    views.push(p.view);
   }else p.view.syncBaLight(this.settings,lo);
  }
  for(const mc of this.multiCast){
   if(!mc.view)continue;
   const us=this.multiUnitSettings(mc.member.actor);
   mc.view.update(dt,us,zero,0,false);
   if(mc.phase==='start'&&mc.member.endAction&&mc.view.finished&&mc.view.actions.has(mc.member.endAction)){
    mc.phase='end';
    mc.view.play(mc.member.endAction,us,true,1,true);
    mc.view.update(0,us,zero,0,false);
   }
   views.push(mc.view);
  }
  if(dt>0)this.visitors.update(dt,zero);
  if(this.fieldMarker&&this.fieldMarker.visible){
   this.fieldMarkerAge+=dt;
   const t=this.fieldMarkerAge/0.85;
   if(t>=1){this.fieldMarker.visible=false;}
   else{
    this.fieldMarker.scale.setScalar(0.55+t*0.75);
    (this.fieldMarker.material as T.MeshBasicMaterial).opacity=(1-t)*0.85;
   }
  }
  this.scene.updateMatrixWorld(true);

  // Snapshot and hide all portal masks and portal interiors before Pass 1 so foreground walls/objects write exact depth.
  const portals:Part[]=[];
  const savedHoleVis=new Map<T.Mesh,boolean>();
  const savedCoverVis=new Map<T.Mesh,boolean>();
  const savedIntVis=new Map<T.Mesh,boolean>();
  for(const p of this.parts.values()){
   if(!p.portal)continue;
   portals.push(p);
   for(const {mesh} of p.portal.holes){savedHoleVis.set(mesh,this.isChainVisible(mesh));mesh.visible=false;}
   for(const mesh of p.portal.covers){savedCoverVis.set(mesh,mesh.visible);mesh.visible=false;}
   for(const mesh of p.portal.interiors){savedIntVis.set(mesh,mesh.visible);mesh.visible=false;}
  }

  try{
   if(views.some(v=>v.needsRoomDepth)){
    const sz=this.renderer.getDrawingBufferSize(new T.Vector2());
    if(!this.target){this.target=new T.WebGLRenderTarget(sz.x,sz.y,{stencilBuffer:true});this.target.depthTexture=new T.DepthTexture(sz.x,sz.y,T.UnsignedInt248Type);this.target.depthTexture.format=T.DepthStencilFormat;}
    this.target.setSize(sz.x,sz.y);
    const hidden:T.Mesh[]=[];this.scene.traverse(o=>{const m=o as T.Mesh;if(!m.isMesh||!m.visible)return;const mats=Array.isArray(m.material)?m.material:[m.material];if(mats.every(a=>a.transparent&&!a.depthWrite)){hidden.push(m);m.visible=false;}});
    this.renderer.setRenderTarget(this.target);try{this.renderer.render(this.scene,this.camera);}finally{for(const m of hidden)m.visible=true;this.renderer.setRenderTarget(null);}
    for(const v of views)v.roomDepth(this.target.depthTexture!,sz,this.camera);
   }
   const hasPortals=portals.length>0;
   const overlayVis=this.visitors.overlayGroup.visible;
   const selVis=this.selection.visible;
   const anyOverlay=(overlayVis&&this.visitors.overlayGroup.children.length>0)||selVis||this.oobHelpers.length>0;
   if(hasPortals||anyOverlay){
    this.visitors.overlayGroup.visible=false;
    this.selection.visible=false;
    for(const h of this.oobHelpers)h.visible=false;
   }
   try{
    for(const v of views)v.roomMirrors(this.renderer,this.scene,this.camera);

    // Pass 1: Normal room (background, solid walls, floor, normal furniture, portal frames, visitors).
    this.renderer.shadowMap.needsUpdate=shadowsOn;
    this.renderer.autoClear=true;
    this.renderer.render(this.scene,this.camera);

    // Pass 2 & Pass 3: Depth-tested portal windows, then overlays (bubbles, hearts, selection, OOB) always on top.
    if(hasPortals||anyOverlay){
     const rootVis=new Map<T.Object3D,boolean>();
     for(const child of this.scene.children){
      if((child as T.Light).isLight)continue;
      rootVis.set(child,child.visible);
      child.visible=false;
     }
     this.renderer.autoClear=false;
     try{
      if(hasPortals){
       const camDir=this.camera.getWorldDirection(new T.Vector3());
       const rel=new T.Vector3();
       portals.sort((a,b)=>{
        const da=rel.copy(a.object.position).sub(this.camera.position).dot(camDir);
        const db=rel.copy(b.object.position).sub(this.camera.position).dot(camDir);
        return da-db;
       });
       const depthSpan=Math.max(1,this.camera.far-this.camera.near);
       for(const p of portals){
        const portal=p.portal!;
        if(!portal.holes.length||!portal.interiors.length)continue;
        const activeHoles=portal.holes.filter(h=>savedHoleVis.get(h.mesh));
        if(!activeHoles.length)continue;

        // Helper to render only activeHoles directly in scene (preserving SkinnedMesh bone matrices!).
        const renderHoles=(mat:T.ShaderMaterial,applyBias:boolean)=>{
         p.object.visible=true;
         const holeSet=new Set<T.Object3D>(activeHoles.map(h=>h.mesh));
         const hidden=new Map<T.Mesh,boolean>();
         p.object.traverse(o=>{
          const mesh=o as T.Mesh;
          if(!mesh.isMesh||holeSet.has(mesh)||portal.holeAncestors.has(mesh))return;
          if(mesh.visible){hidden.set(mesh,true);mesh.visible=false;}
         });
         const origMats=new Map<T.Mesh,T.Material|T.Material[]>();
         try{
          for(const {mesh,bias} of activeHoles){
           if(applyBias)this.holeMaskMat.uniforms.uBiasNdc.value=(bias*2)/depthSpan;
           origMats.set(mesh,mesh.material);
           mesh.material=mat;
           mesh.visible=true;
           this.renderer.render(this.scene,this.camera);
           mesh.visible=false;
           mesh.material=origMats.get(mesh)!;
           origMats.delete(mesh);
          }
         }finally{
          for(const [mesh,m] of origMats){mesh.material=m;mesh.visible=false;}
          for(const [mesh] of hidden)mesh.visible=true;
          p.object.visible=false;
         }
        };

        // 2a: Stamp unobstructed, front-facing portal opening into stencil=7 using Pass 1 depth buffer.
        this.renderer.state.buffers.stencil.setMask(0xff);
        this.renderer.clearStencil();
        renderHoles(this.holeMaskMat,true);

        // 2b: Clear depth buffer to far plane strictly inside stencil==7.
        this.renderer.render(this.depthClearScene,this.camera);

        // 2c: Render recessed portal interiors (characters, outlines, room box, particles) clipped to stencil==7.
        p.object.visible=true;
        const intSet=new Set<T.Object3D>(portal.interiors);
        const hiddenFrame=new Map<T.Mesh,boolean>();
        p.object.traverse(o=>{
         const mesh=o as T.Mesh;
         if(!mesh.isMesh||intSet.has(mesh)||portal.interiorAncestors.has(mesh))return;
         if(mesh.visible){hiddenFrame.set(mesh,true);mesh.visible=false;}
        });
        for(const mesh of portal.interiors)mesh.visible=savedIntVis.get(mesh)??true;
        try{
         this.renderer.render(this.scene,this.camera);
        }finally{
         for(const mesh of portal.interiors)mesh.visible=false;
         for(const [mesh] of hiddenFrame)mesh.visible=true;
         p.object.visible=false;
        }

        // 2d: Re-seal portal window depth at hole plane so farther portals cannot bleed through.
        renderHoles(this.holeSealMat,false);
       }
      }

      // Pass 3: Overlays (visitor speech bubbles, hearts, selection & OOB helpers) always cleanly on top of water/FX/portals.
      if(anyOverlay){
       this.visitors.overlayGroup.visible=overlayVis;
       this.selection.visible=selVis;
       for(const h of this.oobHelpers)h.visible=true;
       this.renderer.render(this.scene,this.camera);
      }
     }finally{
      for(const [child,v] of rootVis)child.visible=v;
      this.renderer.autoClear=true;
     }
    }
   }finally{
    this.visitors.overlayGroup.visible=overlayVis;
    this.selection.visible=selVis;
    for(const h of this.oobHelpers)h.visible=true;
   }
  }finally{
   for(const [mesh,v] of savedHoleVis)mesh.visible=v;
   for(const [mesh,v] of savedCoverVis)mesh.visible=v;
   for(const [mesh,v] of savedIntVis)mesh.visible=v;
   this.renderer.autoClear=true;
  }
  this.frames++;
  }finally{
   this.rendering=false;
  }
 }
 pause(paused:boolean){
  if(this.disposed||this.running===!paused)return;
  this.running=!paused;this.last=0;this.clock.reset();
  if(paused){
   cancelAnimationFrame(this.frame);
   for(const p of this.parts.values())p.view?.audio.stop();
   for(const mc of this.multiCast)mc.view?.audio.stop();
   this.visitors.pause();
  }else this.frame=requestAnimationFrame(this.draw);
 }
 private point(x:number,y:number){const r=this.canvas.getBoundingClientRect();this.ray.setFromCamera(new T.Vector2((x-r.left)/r.width*2-1,1-(y-r.top)/r.height*2),this.camera);}
 plane(x:number,y:number,i:CafeItem){this.point(x,y);const normal=i.mount==='left'?new T.Vector3(1,0,0):i.mount==='right'?new T.Vector3(0,0,1):new T.Vector3(0,1,0);
  const offset=i.mount==='left'?this.layout.width*cell/2-i.x*cell:i.mount==='right'?this.layout.depth*cell/2-i.z*cell:-i.height;
  return this.ray.ray.intersectPlane(new T.Plane(normal,offset),new T.Vector3());}
 pick(x:number,y:number){
  if(!this.layout)return '';const r=this.canvas.getBoundingClientRect();if(x<r.left||x>=r.right||y<r.top||y>=r.bottom)return '';this.point(x,y);let nearest=Infinity,id='';
  for(const [key,p] of this.parts){
   if(key==='@background')continue;
   let distance=Infinity;
   if(key.startsWith('@'))distance=this.ray.intersectObjects(p.object.children,key==='@fieldStage')[0]?.distance??Infinity;
   else if(p.view)distance=p.view.roomHit(this.ray);
   if(distance<nearest){id=key;nearest=distance;}
  }
  const vis=this.visitors.pick(this.ray);
  if(vis&&vis.distance<nearest){id='@visitor:'+vis.actor;nearest=vis.distance;}
  if(this.multiCast.length){
   for(let idx=0;idx<this.multiCast.length;idx++){
    const mc=this.multiCast[idx];
    if(!mc.view)continue;
    const d=mc.view.roomHit(this.ray);
    if(d<nearest){id='@multi:'+idx;nearest=d;}
   }
  }
  return id;
 }
 isFieldStage(){return !!getFieldStage(this.layout?.fieldStage);}
 isFieldManual(){return !!getFieldStage(this.layout?.fieldStage)&&this.layout?.mode==='visit'&&this.layout?.fieldControl==='manual';}
 setFieldKeys(keys:{up:boolean;down:boolean;left:boolean;right:boolean}){this.visitors.setFieldKeys(keys);}
 triggerFieldInteract(){return this.isFieldManual()?this.visitors.fieldInteractNearest():false;}
 private showFieldMarker(x:number,z:number){
  if(!this.fieldMarker){
   const geo=new T.RingGeometry(0.16,0.23,32);
   geo.rotateX(-Math.PI/2);
   const mat=new T.MeshBasicMaterial({color:0x38bdf8,transparent:true,opacity:0.85,depthWrite:false,side:T.DoubleSide});
   this.fieldMarker=new T.Mesh(geo,mat);
   this.fieldMarker.renderOrder=9400;
   this.fieldMarker.userData.BA_auxiliary=true;
   this.visitors.overlayGroup.add(this.fieldMarker);
  }
  this.fieldMarker.position.set(x,0.02,z);
  this.fieldMarker.scale.setScalar(0.55);
  (this.fieldMarker.material as T.MeshBasicMaterial).opacity=0.85;
  this.fieldMarker.visible=true;
  this.fieldMarkerAge=0;
 }
 private nearestSpotAt(x:number,z:number):FieldInspectSpot|undefined{
  const stage=getFieldStage(this.layout?.fieldStage);
  if(!stage)return undefined;
  let best:FieldInspectSpot|undefined,bestD=Infinity;
  for(const spot of stage.inspectSpots){
   const d=Math.hypot(spot.x-x,spot.z-z);
   if(d<=spot.radius&&d<bestD){best=spot;bestD=d;}
  }
  return best;
 }
 fieldHoverHint(x:number,y:number){
  if(!this.isFieldManual())return '';
  const id=this.pick(x,y);
  if(!id)return '';
  const stage=getFieldStage(this.layout?.fieldStage);
  if(id.startsWith('@visitor:'))return '点击摸头互动';
  if(!id.startsWith('@')){
   const item=this.layout?.items.find(i=>i.id===id);
   const prop=item&&stage?.propInteractions.find(p=>p.base===item.base);
   if(prop)return `点击互动：${prop.label}`;
  }
  this.point(x,y);
  const pt=this.ray.ray.intersectPlane(new T.Plane(new T.Vector3(0,1,0),0),new T.Vector3());
  if(pt){
   const spot=this.nearestSpotAt(pt.x,pt.z);
   if(spot)return `点击查看：${spot.label}`;
   return '点击地面移动 · WASD / 方向键操控 · E 互动';
  }
  return '';
 }
 fieldClick(x:number,y:number){
  if(!this.isFieldManual())return false;
  const stage=getFieldStage(this.layout?.fieldStage);
  if(!stage)return false;
  const id=this.pick(x,y);
  if(id&&!id.startsWith('@')){
   if(this.visitors.fieldInteractItem(id,true))return true;
  }
  if(id.startsWith('@visitor:')){
   void this.visitors.pat(id.slice('@visitor:'.length));
   return true;
  }
  this.point(x,y);
  const pt=this.ray.ray.intersectPlane(new T.Plane(new T.Vector3(0,1,0),0),new T.Vector3());
  if(!pt)return false;
  const spot=this.nearestSpotAt(pt.x,pt.z);
  if(spot){
   this.showFieldMarker(spot.standX,spot.standZ);
   return this.visitors.fieldInteractSpot(spot);
  }
  const dest=this.visitors.fieldMoveTo(pt.x,pt.z);
  if(dest){this.showFieldMarker(dest.x,dest.z);return true;}
  return false;
 }
 replay(id:string){
  if(id.startsWith('@multi:')){this.replayMultiCast();return;}
  if(id.startsWith('@visitor:')){void this.visitors.pat(id.slice('@visitor:'.length));return;}
  if(id.startsWith('@'))return;
  if(this.overrides.has(id)){void this.visitors.patFurniture(id);return;}
  const v=this.parts.get(id)?.view;if(v?.furniture)v.play(v.furniture.id,this.unitSettings(v.character.id),true);
 }
 welcomeVisitor(actor:string){this.visitors.welcomeVisitor(actor);}
 private isOutOfBounds(i:CafeItem,p:Part){
  const stage=getFieldStage(this.layout?.fieldStage);
  if(stage){
   const foot=(i.mount==='floor'&&!p.baseBox.isEmpty()?p.baseBox:p.box).clone().applyMatrix4(p.object.matrixWorld);
   return !foot.isEmpty()&&(foot.min.x<stage.framingBounds.min[0]-.35||foot.max.x>stage.framingBounds.max[0]+.35||foot.min.z<stage.framingBounds.min[2]-.35||foot.max.z>stage.framingBounds.max[2]+.35);
  }
  const foot=(i.mount==='floor'&&!p.baseBox.isEmpty()?p.baseBox:p.box).clone().applyMatrix4(p.object.matrixWorld);
  return Math.abs(i.x)>this.layout.width/2||Math.abs(i.z)>this.layout.depth/2||
   (!foot.isEmpty()&&i.mount==='floor'&&(foot.min.x< -this.layout.width*cell/2-.08||foot.max.x>this.layout.width*cell/2+.08||foot.min.z< -this.layout.depth*cell/2-.08||foot.max.z>this.layout.depth*cell/2+.08));
 }
 private clearOob(){for(const h of this.oobHelpers){h.removeFromParent();h.dispose();}this.oobHelpers=[];}
 highlight(id:string){
  this.selected=id;const p=this.parts.get(id);this.selection.visible=!!(this.editor&&p&&!p.box.isEmpty());
  if(p)this.selection.box.copy(p.box).applyMatrix4(p.object.matrixWorld);
  this.clearOob();
  if(this.editor&&this.layout){
   for(const i of this.layout.items){
    const part=this.parts.get(i.id);if(!part||part.box.isEmpty())continue;
    if(this.isOutOfBounds(i,part)){const b=part.box.clone().applyMatrix4(part.object.matrixWorld);const helper=new T.Box3Helper(b,new T.Color(0xdc2626));this.scene.add(helper);this.oobHelpers.push(helper);}
   }
  }
 }
 warnings(){
  const list:string[]=[];const boxes:{id:string;box:T.Box3}[]=[];
  for(const p of this.parts.values())if(p.warning)list.push(p.name+' · '+p.warning);
  for(const i of this.layout?.items||[]){const p=this.parts.get(i.id);if(!p)continue;
   if(this.isOutOfBounds(i,p))list.push(p.name+' · 超出房间范围');
   if(i.mount==='floor'){
    const isCarpet=this.catalog.get(i.base)?.subCategory==='FloorDecoration';
    const foot=(!p.baseBox.isEmpty()?p.baseBox:p.box).clone().applyMatrix4(p.object.matrixWorld);
    const isFlat=!foot.isEmpty()&&(foot.max.y-foot.min.y)<.08;
    if(!isCarpet&&!isFlat&&!foot.isEmpty()){
     const ix=Math.min(.08,(foot.max.x-foot.min.x)*.25);
     const iy=Math.min(.015,(foot.max.y-foot.min.y)*.25);
     const iz=Math.min(.08,(foot.max.z-foot.min.z)*.25);
     foot.min.x+=ix;foot.max.x-=ix;foot.min.y+=iy;foot.max.y-=iy;foot.min.z+=iz;foot.max.z-=iz;
     if(!foot.isEmpty()&&boxes.some(other=>foot.intersectsBox(other.box)))list.push(p.name+' · 与其他家具重叠');
     boxes.push({id:i.id,box:foot});
    }
   }
  }return list;
 }
 diagnostics(){return {frames:this.frames,pending:this.busy+this.queue.length,memory:{...this.renderer.info.memory},oobMarkers:this.oobHelpers.length,view:this.getView(),cameraHalfExtent:this.camera.top,selectionBox:this.selection.visible?[this.selection.box.min.toArray(),this.selection.box.max.toArray()]:null,blockedCount:this.blockedCells().size,activeGroups:this.visitors.groupDiagnostics(),visitors:this.visitors.diagnostics(),multiCastCount:this.multiCast.length,multiCastLoaded:this.multiCast.filter(m=>!!m.view).length,multiPhases:this.multiCast.map(m=>m.phase),units:[...this.parts].map(([id,p])=>({id,warning:p.warning,children:p.object.children.length,time:p.view?.active.time,bounds:p.box.isEmpty()?null:[p.box.min.toArray(),p.box.max.toArray()]}))};}
 private remove(id:string,p:Part){
  this.parts.delete(id);p.object.removeFromParent();
  this.clearPartContent(p);
 }
 dispose(){
  this.disposed=true;cancelAnimationFrame(this.frame);this.resizeObserver.disconnect();window.removeEventListener('resize',this.onWindowResize);this.queue=[];this.visitors.dispose();this.clearMultiCast();this.charAssetCache.clear();
  if(this.fieldMarker){this.fieldMarker.removeFromParent();this.fieldMarker.geometry.dispose();(this.fieldMarker.material as T.Material).dispose();this.fieldMarker=undefined;}
  for(const [id,p] of this.parts)this.remove(id,p);
  this.clearGrid();this.clearOob();this.clearShadowReceivers();this.selection.dispose();this.target?.dispose();
  this.shadowMat.dispose();
  this.holeMaskMat.dispose();this.holeSealMat.dispose();this.depthClearMat.dispose();
  this.depthClearMesh.geometry.dispose();
  this.renderer.dispose();this.renderer.forceContextLoss();
 }
}
