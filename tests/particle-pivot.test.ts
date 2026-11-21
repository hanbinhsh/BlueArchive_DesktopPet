import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from 'three';
import {CafeParticle} from '../src/cafe-particles';

function at(flip:number,mode=0,pivot=.25,rotation=Math.PI,point?:T.Vector3){
 const c=(scalar:number)=>({minMaxState:0,scalar}),material=new T.MeshBasicMaterial(),geometry=new T.PlaneGeometry(1,1);geometry.translate(0,pivot,0);
 const root=new T.Group(),emitter=new T.Group(),mesh=new T.Mesh(geometry,material);root.add(emitter);emitter.add(mesh);emitter.rotation.y=Math.PI/2;
 material.userData.BA_cafeParticle={clip:'test',burst:0,delay:c(0),control:{start:0,duration:3,speed:1,clipIn:0},renderer:{m_RenderMode:mode,m_RenderAlignment:0,m_LengthScale:2,m_Flip:{x:flip,y:flip,z:0}},material:{shader:'test',colors:{},floats:{}},particle:{InitialModule:{startLifetime:c(2),startSpeed:c(1),startSize:c(1),startRotation:c(rotation),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}};
 const camera=new T.Camera();camera.updateMatrixWorld(true);root.updateMatrixWorld(true);const p=new CafeParticle(mesh,material,new Set());p.update(.5,'test',camera);root.updateMatrixWorld(true);
 const center=mesh.localToWorld(point||new T.Vector3(0,pivot,0));geometry.dispose();material.dispose();return center;
}
test('double-flipped credit sprites retain their authored pivot centre',()=>{assert.ok(at(0).distanceTo(at(1))<1e-6);});
test('positive source billboard roll rotates the reflected texture clockwise',()=>{
 const marker=at(0,0,0,Math.PI/2,new T.Vector3(-.5,0,0)),center=at(0,0,0,Math.PI/2);const delta=marker.sub(center);assert.ok(Math.abs(delta.x)<1e-6);assert.ok(delta.y<-.4999);
});
test('stretched Y pivot offsets the jet along motion rather than across it',()=>{
 const delta=at(0,1,1).sub(at(0,1,0));assert.ok(Math.abs(delta.x-2)<1e-6);assert.ok(Math.abs(delta.y)<1e-6);assert.ok(at(0,1,1).distanceTo(at(1,1,1))<1e-6);
});
test('stretched Y pivot uses 2*pivot.y*sizeY independent of lengthScale (Unity BakeMesh)',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 const run=(pivotY:number,lengthScale:number,flipX:number,sizeY:number)=>{
  const material=new T.MeshBasicMaterial(),geometry=new T.PlaneGeometry(1,1);geometry.translate(0,pivotY,0);
  const root=new T.Group(),emitter=new T.Group(),mesh=new T.Mesh(geometry,material);root.add(emitter);emitter.add(mesh);emitter.rotation.y=Math.PI/2;
  material.userData.BA_cafeParticle={clip:'test',burst:0,delay:c(0),control:{start:0,duration:3,speed:1,clipIn:0},renderer:{m_RenderMode:1,m_RenderAlignment:0,m_LengthScale:lengthScale,m_VelocityScale:0,m_Flip:{x:flipX,y:0,z:0}},material:{shader:'test',colors:{},floats:{}},particle:{InitialModule:{startLifetime:c(2),startSpeed:c(1),size3D:true,startSize:c(.1),startSizeY:c(sizeY),startSizeZ:c(1),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}};
  const camera=new T.Camera();camera.updateMatrixWorld(true);root.updateMatrixWorld(true);
  const p=new CafeParticle(mesh,material,new Set());p.update(.5,'test',camera);root.updateMatrixWorld(true);
  const box=new T.Box3().setFromObject(mesh);
  geometry.dispose();material.dispose();return {minX:box.min.x-.5,maxX:box.max.x-.5};
 };
 // Akane ticket gate HUD_01/Light: pivotY=0.48, lengthScale=1, flipX=1, sizeY=0.6 -> Unity BakeMesh [-0.024, +0.576]
 const akane=run(.48,1,1,.6);
 assert.ok(Math.abs(akane.minX-(-.024))<1e-4,`expected minX=-0.024, got ${akane.minX}`);
 assert.ok(Math.abs(akane.maxX-.576)<1e-4,`expected maxX=+0.576, got ${akane.maxX}`);
 // Negative lengthScale (e.g. Shigure bathtub splash): pivotY=-0.51, lengthScale=-1.2, flipX=1, sizeY=0.6 -> Unity BakeMesh [-0.612, +0.108]
 const shigure=run(-.51,-1.2,1,.6);
 assert.ok(Math.abs(shigure.minX-(-.612))<1e-4,`expected minX=-0.612, got ${shigure.minX}`);
 assert.ok(Math.abs(shigure.maxX-.108)<1e-4,`expected maxX=+0.108, got ${shigure.maxX}`);
});
test('local-aligned billboard uses +Z rotation so ghost sprite aligns with local Y velocity',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar}),material=new T.MeshBasicMaterial(),geometry=new T.PlaneGeometry(1,1);geometry.translate(-.5,0,0);
 const root=new T.Group(),emitter=new T.Group(),mesh=new T.Mesh(geometry,material);root.add(emitter);emitter.add(mesh);
 material.userData.BA_cafeParticle={clip:'ghost',burst:0,delay:c(0),control:{start:0,duration:3,speed:1,clipIn:0},renderer:{m_RenderMode:0,m_RenderAlignment:2,m_Flip:{x:0,y:1,z:0}},material:{shader:'test',colors:{},floats:{}},particle:{InitialModule:{startLifetime:c(3),startSpeed:c(0),startSize:c(1),rotation3D:true,startRotationX:c(0),startRotationY:c(Math.PI),startRotation:c(-Math.PI/2),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}};
 root.updateMatrixWorld(true);const p=new CafeParticle(mesh,material,new Set());p.update(.5,'ghost');root.updateMatrixWorld(true);
 // Local (-1, 0, 0) head tip should rotate to +Y (matching local +Y velocity), not -Y.
 const tip=mesh.localToWorld(new T.Vector3(-1,0,0));
 assert.ok(tip.y>.99,`expected ghost tip along +Y, got ${tip.toArray()}`);
 geometry.dispose();material.dispose();
});
