import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {CafeParticle,uvSheetTile} from '../src/cafe-particles';
import {ParticleTransforms} from '../src/particle-transforms';

function setup(space:number,birth=0){
 const c=(scalar:number)=>({minMaxState:0,scalar}),root=new THREE.Group(),emitter=new THREE.Group();emitter.name='hose';root.add(emitter);
 const clip=new THREE.AnimationClip('pour',3,[new THREE.QuaternionKeyframeTrack('hose.quaternion',[0,3],[0,0,1,0,0,0,1,0]),new THREE.VectorKeyframeTrack('hose.position',[0,1,3],[2,3,0,5,10,0,5,10,0])]);
 const material=new THREE.MeshBasicMaterial();material.userData.BA_cafeParticle={clip:'pour',simulationSpace:space,control:{start:0,duration:3,speed:1,clipIn:0},burst:birth,delay:c(0),material:{queue:3000,shader:'test',floats:{},colors:{}},particle:{InitialModule:{startLifetime:c(2),startSpeed:c(0),gravityModifier:c(1),startSize:c(.1),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}};
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(),material);emitter.add(mesh);
 const transforms=new ParticleTransforms(root,[clip]),particle=new CafeParticle(mesh,material,new Set(),root,transforms),mixer=new THREE.AnimationMixer(root);mixer.clipAction(clip).play();
 const at=(time:number)=>{mixer.setTime(time);root.updateMatrixWorld(true);particle.update(time,'pour');root.updateMatrixWorld(true);return mesh.getWorldPosition(new THREE.Vector3());};
 return {root,emitter,mesh,material,at,transforms,particle};
}

test('world droplets keep their launch point and fall down after the hose moves',()=>{
 const s=setup(1);const position=s.at(1);
 assert.ok(Math.abs(position.x-2)<1e-6);assert.ok(Math.abs(position.y-(3-9.8100004196167/2))<1e-5);
 s.at(1.8);assert.ok(s.at(1).distanceTo(position)<1e-6);
 // Changing desktop framing does not change source-world simulation.
 s.root.scale.setScalar(.4);s.root.rotation.z=.6;s.root.position.set(8,-4,2);
 const framed=s.at(1);assert.ok(framed.distanceTo(s.root.localToWorld(position.clone()))<1e-6);
 s.mesh.geometry.dispose();s.material.dispose();
});

test('later droplets sample the hose at their own birth time, not the bind pose',()=>{
 const s=setup(1,1),position=s.at(1.5);
 assert.ok(Math.abs(position.x-5)<1e-6);assert.ok(Math.abs(position.y-(10-9.8100004196167*.5*.5/2))<1e-5);
 s.mesh.geometry.dispose();s.material.dispose();
});

test('fixed-Y emitters preserve their animated origin without inheriting its rotation at birth',()=>{
 const root=new THREE.Group(),head=new THREE.Group(),billboard=new THREE.Group(),emitter=new THREE.Group();
 head.name='head';root.add(head);head.add(billboard);billboard.add(emitter);
 billboard.position.set(1,0,0);emitter.position.set(0,1,2);head.scale.setScalar(2);
 billboard.userData.BA_fxBillboard={fixedY:true};
 const faceAway=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),Math.PI/2);
 const clip=new THREE.AnimationClip('turn',1,[new THREE.QuaternionKeyframeTrack(
  'head.quaternion',[0,1],[0,0,0,1,...faceAway.toArray()]
 )]);
 const sampler=new ParticleTransforms(root,[clip]);
 const first=sampler.matrix(emitter,'turn',0);
 const last=sampler.matrix(emitter,'turn',1);
 const pos=new THREE.Vector3().setFromMatrixPosition(last);
 assert.ok(pos.distanceTo(new THREE.Vector3(0,2,2))<1e-6);
 assert.ok(first.elements.slice(0,12).every((value,index)=>Math.abs(value-last.elements[index])<1e-6));
});

test('local particles use animated gravity orientation and still follow their emitter',()=>{
 const s=setup(0),position=s.at(1);
 assert.ok(Math.abs(position.x-5)<1e-6);assert.ok(Math.abs(position.y-(10-9.8100004196167/2))<1e-5);
 s.mesh.geometry.dispose();s.material.dispose();
});

test('world-aligned horizontal ripples ignore emitter tilt and stay parallel to sourceRoot water plane',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar}),root=new THREE.Group(),duck=new THREE.Group();
 duck.name='duck';duck.rotation.set(0.45,0.3,-0.5);root.add(duck);
 root.rotation.set(0.25,1.1,-0.15);
 const material=new THREE.MeshBasicMaterial();
 material.userData.BA_cafeParticle={
  clip:'bath',simulationSpace:1,control:{start:0,duration:10,speed:1,clipIn:0},burst:0,delay:c(0),
  renderer:{m_RenderMode:0,m_RenderAlignment:1},
  material:{queue:3000,shader:'test',floats:{},colors:{}},
  particle:{InitialModule:{startLifetime:c(2),startSpeed:c(0),gravityModifier:c(0),startSize:c(0.25),rotation3D:true,startRotationX:c(Math.PI/2),startRotationY:c(0),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}
 };
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(),material);duck.add(mesh);
 const particle=new CafeParticle(mesh,material,new Set(),root);
 root.updateMatrixWorld(true);
 particle.update(0.5,'bath');
 root.updateMatrixWorld(true);
 const worldQuat=mesh.getWorldQuaternion(new THREE.Quaternion());
 const planeNormal=new THREE.Vector3(0,0,1).applyQuaternion(worldQuat);
 const rootUp=new THREE.Vector3(0,1,0).applyQuaternion(root.getWorldQuaternion(new THREE.Quaternion()));
 assert.ok(Math.abs(Math.abs(planeNormal.dot(rootUp))-1)<1e-5,`expected horizontal ripple parallel to root up, dot=${planeNormal.dot(rootUp)}`);
 mesh.geometry.dispose();material.dispose();
});

test('world-space View and Facing billboards on a rotating bone stay upright without inheriting bone spin',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 for(const align of [0,3]){
  const root=new THREE.Group(),pelvis=new THREE.Group();pelvis.name='Bip001_Pelvis';root.add(pelvis);
  const q0=new THREE.Quaternion().setFromEuler(new THREE.Euler(0.2,0.1,0.0,'YXZ'));
  const q1=new THREE.Quaternion().setFromEuler(new THREE.Euler(-0.5,1.4,0.8,'YXZ'));
  const clip=new THREE.AnimationClip('run',1,[new THREE.QuaternionKeyframeTrack('Bip001_Pelvis.quaternion',[0,1],[...q0.toArray(),...q1.toArray()])]);
  const material=new THREE.MeshBasicMaterial();
  material.userData.BA_cafeParticle={
   clip:'run',simulationSpace:1,control:{start:0,duration:2,speed:1,clipIn:0},burst:0,delay:c(0),
   renderer:{m_RenderMode:0,m_RenderAlignment:align},
   material:{queue:3000,shader:'test',floats:{},colors:{}},
   particle:{InitialModule:{startLifetime:c(1),startSpeed:c(0),gravityModifier:c(0),startSize:c(0.5),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}
  };
  const mesh=new THREE.Mesh(new THREE.PlaneGeometry(),material);pelvis.add(mesh);
  const transforms=new ParticleTransforms(root,[clip]);
  const particle=new CafeParticle(mesh,material,new Set(),root,transforms);
  const mixer=new THREE.AnimationMixer(root);mixer.clipAction(clip).play();
  const camera=new THREE.PerspectiveCamera(45,1,0.1,100);camera.position.set(0,1,5);camera.lookAt(0,1,0);camera.updateMatrixWorld(true);
  mixer.setTime(0.8);root.updateMatrixWorld(true);
  particle.update(0.8,'run',camera);
  root.updateMatrixWorld(true);
  const worldQuat=mesh.getWorldQuaternion(new THREE.Quaternion());
  const up=new THREE.Vector3(0,1,0).applyQuaternion(worldQuat);
  const camUp=new THREE.Vector3(0,1,0).applyQuaternion(camera.getWorldQuaternion(new THREE.Quaternion()));
  const normal=new THREE.Vector3(0,0,1).applyQuaternion(worldQuat);
  const camForward=new THREE.Vector3(0,0,-1).applyQuaternion(camera.getWorldQuaternion(new THREE.Quaternion()));
  assert.ok(up.dot(camUp)>0.9999,`align=${align} billboard up tilted by rotating bone: dot=${up.dot(camUp)}`);
  assert.ok(Math.abs(normal.dot(camForward))>0.9999,`align=${align} billboard normal tilted off camera plane: dot=${normal.dot(camForward)}`);
  mesh.geometry.dispose();material.dispose();
 }
});

test('uvSheetTile respects SingleRow animationType and rowIndex instead of scanning whole sheet',()=>{
 const sample=(c:any,u:number)=>c?.minMaxState===1?u:(c?.scalar??0);
 const uv={tilesX:4,tilesY:4,animationType:1,rowMode:0,rowIndex:2,cycles:1,startFrame:{minMaxState:0,scalar:0},frameOverTime:{minMaxState:1,scalar:1}};
 const seenRows=new Set<number>();
 const seenCols=new Set<number>();
 for(const u of [0,0.26,0.51,0.76]){
  const tile=uvSheetTile(uv,u,42,sample);
  seenRows.add(tile.row);seenCols.add(tile.col);
 }
 assert.deepEqual([...seenRows],[2]);
 assert.deepEqual([...seenCols].sort(),[0,1,2,3]);
});

test('Velocity-aligned mesh particles track curved gravity velocity over lifetime',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 const root=new THREE.Group(),emitter=new THREE.Group();root.add(emitter);
 const material=new THREE.MeshBasicMaterial();
 material.userData.BA_cafeParticle={
  clip:'spark',simulationSpace:0,control:{start:0,duration:3,speed:1,clipIn:0},burst:0,delay:c(0),
  renderer:{m_RenderMode:4,m_RenderAlignment:4},
  material:{queue:3000,shader:'test',floats:{},colors:{}},
  particle:{
   InitialModule:{startLifetime:c(2),startSpeed:c(4),gravityModifier:c(1),startSize:c(1),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}},
   ShapeModule:{enabled:true,type:4,angle:0,length:1,radius:{value:0},radiusThickness:0,arc:{value:360,mode:0,speed:c(0)},m_Position:{x:0,y:0,z:0},m_Rotation:{x:-60,y:0,z:0},m_Scale:{x:1,y:1,z:1}},
  }
 };
 const mesh=new THREE.Mesh(new THREE.BoxGeometry(),material);emitter.add(mesh);
 const particle=new CafeParticle(mesh,material,new Set(),root);
 particle.update(0.05,'spark');
 const earlyFwd=new THREE.Vector3(0,0,1).applyQuaternion(mesh.quaternion);
 particle.update(1.2,'spark');
 const lateFwd=new THREE.Vector3(0,0,1).applyQuaternion(mesh.quaternion);
 assert.ok(earlyFwd.y>0.5,`expected early spark pointing upward, got y=${earlyFwd.y}`);
 assert.ok(lateFwd.y<-0.5,`expected late gravity-falling spark pointing downward, got y=${lateFwd.y}`);
 mesh.geometry.dispose();material.dispose();
});
