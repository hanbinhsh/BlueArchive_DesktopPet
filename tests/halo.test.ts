import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {HaloFollower} from '../src/halo';
import {normalizeSettings} from '../src/shared';
test('halo follows animated head in translated/scaled parent and keeps lag bounded',()=>{
 const root=new THREE.Group();root.position.set(3,4,5);root.scale.setScalar(2);
 const head=new THREE.Object3D(),halo=new THREE.Object3D();root.add(head,halo);
 const follow=new HaloFollower(halo,head,{offset:[0,.4,0],rotation:[0,0,0,1],minOffset:[-.2,.2,-.2],maxOffset:[.2,.6,.2],positionPower:.1,rotationPower:.07,fixYRotation:false});
 follow.update(1/30,true);assert.ok(halo.position.distanceTo(new THREE.Vector3(0,.4,0))<1e-6);
 head.position.set(.5,.2,0);head.rotation.z=.3;follow.update(1/30);
 const relative=head.worldToLocal(halo.getWorldPosition(new THREE.Vector3()));
 assert.ok(relative.x>=-.200001&&relative.x<=.200001&&relative.y>=.199999&&relative.y<=.600001);
 for(let i=0;i<150;i++)follow.update(1/30);
 assert.ok(head.worldToLocal(halo.getWorldPosition(new THREE.Vector3())).distanceTo(new THREE.Vector3(0,.4,0))<1e-6);
 assert.ok(halo.quaternion.angleTo(head.quaternion)<1e-6);
});
test('old settings default to level pitch; full turns persist and invalid pitch resets',()=>{
 assert.equal(normalizeSettings({}).pitch,0);
 assert.equal(normalizeSettings({pitch:NaN}).pitch,0);
 assert.equal(normalizeSettings({pitch:100}).pitch,100);
 assert.equal(normalizeSettings({pitch:-100}).pitch,-100);
});

test('a fixed clip locks the halo to the pet while following head movement',()=>{
 const pet=new THREE.Group(),animatedParent=new THREE.Group(),head=new THREE.Object3D(),halo=new THREE.Object3D();
 pet.add(animatedParent,head);animatedParent.add(halo);
 const follow=new HaloFollower(halo,head,{
  offset:[0,.4,0],rotation:[0,0,0,1],minOffset:[-.2,.2,-.2],maxOffset:[.2,.6,.2],
  positionPower:.1,rotationPower:.07,fixYRotation:false,fixedRotationClips:['interact']
 },pet);
 head.rotation.x=.3;
 follow.update(1/60,true);
 const initial=halo.getWorldQuaternion(new THREE.Quaternion());
 const position=halo.getWorldPosition(new THREE.Vector3());
 follow.setClip('interact');
 animatedParent.rotation.y=1.7;
 head.rotation.y=2;
 head.position.y=.2;
 halo.rotation.z=.5;
 follow.update(1/60,true);
 assert.ok(initial.angleTo(halo.getWorldQuaternion(new THREE.Quaternion()))<1e-6);
 assert.ok(position.distanceTo(halo.getWorldPosition(new THREE.Vector3()))>.15);
 pet.rotation.z=.7;
 follow.update(1/60,true);
 const rotated=pet.quaternion.clone().multiply(initial);
 assert.ok(rotated.angleTo(halo.getWorldQuaternion(new THREE.Quaternion()))<1e-6);
 follow.setClip('idle');
 follow.update(1/60,true);
 assert.ok(halo.getWorldQuaternion(new THREE.Quaternion()).angleTo(head.getWorldQuaternion(new THREE.Quaternion()))<1e-6);
});

test('overrideTrack animates halo offset and rotation while respecting static clamp bounds',()=>{
 const root=new THREE.Group(),head=new THREE.Object3D(),halo=new THREE.Object3D();
 root.add(head,halo);
 const q0=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),0);
 const q1=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),Math.PI/2);
 const follow=new HaloFollower(halo,head,{
  offset:[0.36,-0.21,0],rotation:[0,0,0,1],
  minOffset:[0.26,-0.34,-0.27],maxOffset:[0.48,-0.07,0.27],
  positionPower:.1,rotationPower:.07,fixYRotation:false,
  overrideTrack:{
   times:[0,2],
   offsets:[[0.46,-0.11,0.025],[0.30,3.70,-0.20]],
   rotations:[q0.toArray(),q1.toArray()],
  },
 });
 follow.update(1/60,true,0);
 assert.ok(halo.position.distanceTo(new THREE.Vector3(0.46,-0.11,0.025))<1e-6);
 assert.ok(halo.quaternion.angleTo(q0)<1e-6);
 follow.update(1/60,true,1);
 assert.ok(halo.position.distanceTo(new THREE.Vector3(0.38,-0.07,-0.0875))<1e-6);
 const mid=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),Math.PI/4);
 assert.ok(halo.quaternion.angleTo(mid)<1e-6);
 follow.update(1/60,true,2);
 assert.ok(halo.position.distanceTo(new THREE.Vector3(0.30,-0.07,-0.20))<1e-6);
 assert.ok(halo.quaternion.angleTo(q1)<1e-6);
});
