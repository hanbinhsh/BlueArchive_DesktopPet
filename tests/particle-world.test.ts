import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {CafeParticle} from '../src/cafe-particles';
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
