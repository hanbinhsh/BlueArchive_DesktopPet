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
