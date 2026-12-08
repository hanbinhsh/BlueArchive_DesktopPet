import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import {applyUnityZTest,CafeParticle,isZeroStartAlpha,particleAge,particleColor,particleLoopWaves,particleRandom,particleShape,unityCurve,uvSheetTile} from '../src/cafe-particles';
import {isEligibleForBaToon} from '../src/ba-lighting';
test('ring buffers preserve a water surface past its six second particle lifetime',()=>{
 assert.equal(particleAge(26,6,2),2);
 assert.ok(particleAge(26,6,1)<6);
 assert.equal(particleAge(26,6,0),26);
 assert.equal(particleAge(-1,6,2),-1);
 assert.equal(particleAge(5,8,2,{x:.25,y:.5}),3);
});
test('two-constant and two-curve samples preserve a particle-specific random factor',()=>{
 assert.equal(unityCurve({minMaxState:3,minScalar:2,scalar:6},0,.25),3);
 const keys=(value:number)=>({m_Curve:[{time:0,value,outSlope:0},{time:1,value,inSlope:0}]});
 // In Unity MinMaxCurve TwoCurves mode (minMaxState=2), scalar is the sole curveMultiplier
 // for both minCurve and maxCurve; minScalar is a stale leftover from TwoConstants mode.
 assert.equal(unityCurve({minMaxState:2,minScalar:-5,scalar:0.1,minCurve:keys(-1),maxCurve:keys(1)},.7,.25),-0.05);
 assert.equal(unityCurve({minMaxState:2,minScalar:1,scalar:1,minCurve:keys(2),maxCurve:keys(6)},.7,.25),3);
 assert.equal(particleRandom(51,'size'),particleRandom(51,'size'));assert.notEqual(particleRandom(51,'size'),particleRandom(51,'lifetime'));
});
test('circle burst spreads three knock rays and box shape respects source rotation',()=>{
 const shape={enabled:true,type:10,radiusThickness:0,radius:{value:2},arc:{value:90,mode:3},m_Position:{x:0,y:0,z:0},m_Rotation:{x:0,y:0,z:0},m_Scale:{x:1,y:1,z:1}};
 const a=particleShape(shape,51,0,3),b=particleShape(shape,51,2,3);assert.ok(Math.abs(a.position.length()-2)<1e-9);assert.ok(Math.abs(a.direction.angleTo(b.direction)-Math.PI/3)<1e-9);
 const box=particleShape({...shape,type:5,m_Rotation:{x:0,y:90,z:0},m_Scale:{x:.2,y:1.5,z:1}},10);assert.ok(Math.abs(box.position.x)<=.5&&Math.abs(box.position.y)<=.75&&Math.abs(box.position.z)<=.1);
});
test('absolute particle evaluation survives seeking and does not accumulate motion',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});const material=new THREE.MeshBasicMaterial();material.userData.BA_cafeParticle={clip:'test',control:{start:0,duration:10,speed:1,clipIn:0},seed:51,burst:0,delay:c(0),material:{queue:3000,shader:'test',floats:{},colors:{}},particle:{InitialModule:{startLifetime:c(2),startSpeed:c(1),startSize:c(.2),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}};
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),material),root=new THREE.Group();root.add(mesh);const particle=new CafeParticle(mesh,material,new Set());
 particle.update(.7,'test');const before=mesh.position.toArray();particle.update(1.8,'test');particle.update(.7,'test');assert.deepEqual(mesh.position.toArray(),before);assert.ok(Math.abs(mesh.position.z-.7)<1e-6);
 particle.update(2.1,'test');assert.equal(mesh.visible,false);particle.update(.1,'test');assert.equal(mesh.visible,true);mesh.geometry.dispose();material.dispose();
});
test('particle gravity stays in the source world and simulation speed scales its clock',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar}),root=new THREE.Group(),emitter=new THREE.Group();emitter.rotation.z=Math.PI/2;emitter.scale.setScalar(.5);root.add(emitter);
 const material=new THREE.MeshBasicMaterial();material.userData.BA_cafeParticle={clip:'test',simulationSpeed:.5,control:{start:0,duration:10,speed:1,clipIn:0},seed:3,burst:0,delay:c(0),material:{queue:3000,shader:'test',floats:{},colors:{}},particle:{InitialModule:{startLifetime:c(3),startSpeed:c(0),gravityModifier:c(1),startSize:c(.2),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}};
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),material);emitter.add(mesh);root.updateMatrixWorld(true);const particle=new CafeParticle(mesh,material,new Set(),root);particle.update(2,'test');root.updateMatrixWorld(true);const position=mesh.getWorldPosition(new THREE.Vector3());assert.ok(Math.abs(position.x)<1e-6);assert.ok(Math.abs(position.y+9.8100004196167/2)<1e-5);mesh.geometry.dispose();material.dispose();
});
test('source curves preserve constants and authored tangents',()=>{
 assert.equal(unityCurve({scalar:6,minMaxState:0},.5),6);
 const curve={scalar:2,minMaxState:1,maxCurve:{m_Curve:[{time:0,value:0,outSlope:0},{time:1,value:1,inSlope:0}]}};
 assert.equal(unityCurve(curve,.5),1);assert.equal(unityCurve(curve,2),2);
});

test('animated emission arc follows birth time, and orbit/radial motion survives seeking',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 const shape={enabled:true,type:10,radiusThickness:0,radius:{value:1},arc:{value:360,mode:1,speed:c(1)},m_Position:{x:0,y:0,z:0},m_Rotation:{x:0,y:0,z:0},m_Scale:{x:1,y:1,z:1}};
 const quarter=particleShape(shape,1,0,1,.25);assert.ok(Math.abs(quarter.position.x)<1e-8);assert.ok(Math.abs(quarter.position.y-1)<1e-8);
 const material=new THREE.MeshBasicMaterial();material.userData.BA_cafeParticle={clip:'test',control:{start:0,duration:10,speed:1,clipIn:0},seed:1,burst:0,period:1,delay:c(0),material:{queue:3000,shader:'test',floats:{},colors:{}},particle:{ShapeModule:shape,InitialModule:{startLifetime:c(3),startSpeed:c(0),startSize:c(.2),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}},VelocityModule:{enabled:true,speedModifier:c(1),orbitalZ:c(Math.PI/2),radial:c(1)}}};
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),material),root=new THREE.Group();root.add(mesh);const particle=new CafeParticle(mesh,material,new Set());
 particle.update(1,'test');assert.ok(Math.abs(mesh.position.x)<1e-6);assert.ok(Math.abs(mesh.position.y-2)<1e-6);
 const expected=mesh.position.toArray();particle.update(2.5,'test');particle.update(1,'test');assert.deepEqual(mesh.position.toArray(),expected);mesh.geometry.dispose();material.dispose();
});

test('spinning a horizontal particle keeps the ripple on the water plane',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar}),root=new THREE.Group();root.rotation.y=1.2;
 const material=new THREE.MeshBasicMaterial();material.userData.BA_cafeParticle={clip:'test',control:{start:0,duration:10,speed:1,clipIn:0},seed:2,burst:0,delay:c(0),renderer:{m_RenderMode:4,m_RenderAlignment:2},material:{queue:3000,shader:'test',floats:{},colors:{}},particle:{InitialModule:{startLifetime:c(3),startSpeed:c(0),startSize:c(1),rotation3D:true,startRotationX:c(Math.PI/2),startRotationY:c(0),startRotation:c(.7),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}},RotationModule:{enabled:true,separateAxes:false,curve:c(2)}}};
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),material);root.add(mesh);const particle=new CafeParticle(mesh,material,new Set());
 for(const time of [0,.2,.9,2.4]){particle.update(time,'test');root.updateMatrixWorld(true);const normal=new THREE.Vector3(0,0,1).transformDirection(mesh.matrixWorld);assert.ok(Math.abs(normal.y)>.999999);}
 mesh.geometry.dispose();material.dispose();
});

test('source active color-space flag converts particle RGB before material tint',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar}),material=new THREE.MeshBasicMaterial();material.userData.BA_cafeParticle={clip:'test',control:{start:0,duration:10,speed:1,clipIn:0},burst:0,delay:c(0),renderer:{m_ApplyActiveColorSpace:true},material:{queue:3000,shader:'test',floats:{},colors:{_Color:[2,2,2,1]}},particle:{InitialModule:{startLifetime:c(3),startSpeed:c(0),startSize:c(1),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:.5,g:.5,b:.5,a:.4}}}}};
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),material),root=new THREE.Group();root.add(mesh);const particle=new CafeParticle(mesh,material,new Set());particle.update(1,'test');
 assert.ok(Math.abs(material.color.r-.42808228)<1e-6);assert.equal(material.opacity,.4);
 material.userData.BA_cafeParticle.renderer.m_ApplyActiveColorSpace=false;particle.update(1,'test');assert.equal(material.color.r,1);mesh.geometry.dispose();material.dispose();
});

test('speed-dependent light gradients and particle rotation use the authored speed range',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 const material=new THREE.MeshBasicMaterial();
 const gradient={minMaxState:1,maxGradient:{m_NumColorKeys:2,m_NumAlphaKeys:0,ctime0:0,ctime1:65535,
  key0:{r:1,g:0,b:0},key1:{r:0,g:0,b:1}}};
 const curve={minMaxState:1,scalar:4,maxCurve:{m_Curve:[
  {time:0,value:0,outSlope:1},{time:1,value:1,inSlope:1}
 ]}};
 material.userData.BA_cafeParticle={
  clip:'test',control:{start:0,duration:2,speed:1,clipIn:0},burst:0,delay:c(0),
  material:{queue:3000,shader:'test',floats:{},colors:{}},
  particle:{
   InitialModule:{startLifetime:c(2),startSpeed:c(2),startSize:c(1),startRotation:c(0),
    startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}},
   ColorBySpeedModule:{enabled:true,range:{x:0,y:4},gradient},
   RotationBySpeedModule:{enabled:true,range:{x:0,y:4},curve}
  }
 };
 const geometry=new THREE.PlaneGeometry(1,1),mesh=new THREE.Mesh(geometry,material);
 const particle=new CafeParticle(mesh,material,new Set());
 particle.update(.5,'test');
 assert.deepEqual(material.color.toArray(),[.5,0,.5]);
 assert.ok(Math.abs(mesh.rotation.z+1)<1e-6);
 geometry.dispose();material.dispose();
});

test('looping emitters whose lifetime exceeds period expand into overlapping continuous waves without mid-life truncation',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 const steamSpec={
  clip:'idle',loop:true,persistent:true,period:1,emissionPeriod:1,burst:0,delay:c(0),seed:1439114380,
  control:{start:0,duration:30,clipIn:0,speed:1},
  material:{queue:3000,shader:'test',floats:{},colors:{}},
  particle:{
   InitialModule:{maxNumParticles:1000,startLifetime:c(2.5),startSpeed:c(0),startSize:c(.25),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}},
   ColorModule:{enabled:true,gradient:{minMaxState:1,maxGradient:{m_NumColorKeys:2,m_NumAlphaKeys:4,ctime0:0,ctime1:65535,atime0:0,atime1:13107,atime2:26214,atime3:65535,key0:{r:1,g:1,b:1,a:0},key1:{r:1,g:1,b:1,a:1},key2:{r:1,g:1,b:1,a:1},key3:{r:1,g:1,b:1,a:0}}}},
   VelocityModule:{enabled:true,x:c(0),y:c(.4),z:c(0),speedModifier:c(1)},
  },
 };
 const plan=particleLoopWaves(steamSpec,1);
 assert.deepEqual(plan,{waves:3,period:3,offsets:[0,-1,-2]});

 // Verify maxNumParticles=1 (e.g. f203301 turntable) extends cycle without spawning overlapping clones
 const singleCap=particleLoopWaves({...steamSpec,particle:{InitialModule:{maxNumParticles:1,startLifetime:c(5)}}},1);
 assert.deepEqual(singleCap,{waves:1,period:5,offsets:[0]});

 // Verify non-persistent clip uses positive wave offsets so clones never appear before t=0
 const nonPers=particleLoopWaves({...steamSpec,persistent:false,particle:{InitialModule:{maxNumParticles:9,startLifetime:c(2)}}},2);
 assert.deepEqual(nonPers,{waves:2,period:2,offsets:[0,1]});

 // Simulate wave 0 across t=0..3s and confirm smooth fade-out past t=1s (no abrupt drop at t=1.0)
 const mat=new THREE.MeshBasicMaterial();
 mat.userData.BA_cafeParticle={...steamSpec,period:plan.period};
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),mat);
 const p=new CafeParticle(mesh,mat,new Set());
 p.update(.95,'idle',undefined,undefined,.95);
 const opBefore=mat.opacity,yBefore=mesh.position.y;
 p.update(1.05,'idle',undefined,undefined,1.05);
 const opAfter=mat.opacity,yAfter=mesh.position.y;
 assert.ok(opBefore>.95&&opAfter>.95,`steam opacity must not jump at t=1s (${opBefore} -> ${opAfter})`);
 assert.ok(yAfter>yBefore,`steam must keep rising past t=1s (${yBefore} -> ${yAfter})`);
 p.update(2.45,'idle',undefined,undefined,2.45);
 assert.ok(mat.opacity<.05,`steam must fade out smoothly before death (${mat.opacity})`);
 p.update(2.6,'idle',undefined,undefined,2.6);
 assert.equal(mesh.visible,false);
 mesh.geometry.dispose();mat.dispose();
});

test('fixed-mode gradients (m_Mode=1) select the first key >= t and reach the final band',()=>{
 // Exact Reisa log balcony table Sleep_L 3-color RandomColor fixed gradient (blue / red / yellow)
 const reisaZ={
  minMaxState:4,
  maxGradient:{
   m_Mode:1,m_NumColorKeys:3,m_NumAlphaKeys:2,
   ctime0:19929,ctime1:41199,ctime2:65535,
   atime0:0,atime1:65535,
   key0:{r:.19,g:.36,b:.82,a:1},
   key1:{r:.87,g:.26,b:.28,a:1},
   key2:{r:.56,g:.55,b:.20,a:0},
  },
 };
 assert.deepEqual(particleColor(reisaZ,0,.15),[.19,.36,.82,1]);
 assert.deepEqual(particleColor(reisaZ,0,.50),[.87,.26,.28,1]);
 assert.deepEqual(particleColor(reisaZ,0,.82),[.56,.55,.20,1]);

 // 5-key discrete blinking alpha gradient (1 -> 0 -> 1 -> 0 -> 1)
 const blink={
  minMaxState:1,
  maxGradient:{
   m_Mode:1,m_NumColorKeys:2,m_NumAlphaKeys:5,
   ctime0:0,ctime1:65535,
   atime0:9761,atime1:16732,atime2:28062,atime3:38171,atime4:65535,
   key0:{r:1,g:1,b:1,a:1},key1:{r:1,g:1,b:1,a:0},key2:{r:1,g:1,b:1,a:1},key3:{r:1,g:1,b:1,a:0},key4:{r:1,g:1,b:1,a:1},
  },
 };
 assert.equal(particleColor(blink,.10)[3],1);
 assert.equal(particleColor(blink,.20)[3],0);
 assert.equal(particleColor(blink,.35)[3],1);
 assert.equal(particleColor(blink,.50)[3],0);
 assert.equal(particleColor(blink,.80)[3],1);
});

test('uvSheetTile holds the last frame at value=1.0 instead of wrapping back to frame 0',()=>{
 const revUv={tilesX:3,tilesY:3,animationType:0,cycles:1,startFrame:{minMaxState:0,scalar:0},frameOverTime:{minMaxState:1,scalar:1,maxCurve:{m_Curve:[{time:0,value:1,outSlope:-1},{time:1,value:0,inSlope:-1}]}}};
 const tile0=uvSheetTile(revUv,0,1,(c,t)=>unityCurve(c,t));
 assert.deepEqual({col:tile0.col,row:tile0.row},{col:2,row:2});

 const holdUv={tilesX:3,tilesY:2,animationType:0,cycles:1,startFrame:{minMaxState:0,scalar:0},frameOverTime:{minMaxState:0,scalar:1}};
 const held=uvSheetTile(holdUv,.9,1,(c,t)=>unityCurve(c,t));
 assert.deepEqual({col:held.col,row:held.row},{col:2,row:1});

 // Multi-cycle wraps mid-cycle boundary cleanly while landing on final tile at cycle end
 const multiUv={tilesX:4,tilesY:1,animationType:0,cycles:2,startFrame:{minMaxState:0,scalar:0},frameOverTime:{minMaxState:1,scalar:1,maxCurve:{m_Curve:[{time:0,value:0,outSlope:1},{time:1,value:1,inSlope:1}]}}};
 assert.equal(uvSheetTile(multiUv,.5,1,(c,t)=>unityCurve(c,t)).col,0);
 assert.equal(uvSheetTile(multiUv,1,1,(c,t)=>unityCurve(c,t)).col,3);
});

test('isZeroStartAlpha detects zero-alpha gradient and random-color startColor modes',()=>{
 assert.equal(isZeroStartAlpha({minMaxState:4,maxGradient:{m_NumAlphaKeys:2,key0:{a:0},key1:{a:0}}}),true);
 assert.equal(isZeroStartAlpha({minMaxState:4,maxGradient:{m_NumAlphaKeys:2,key0:{a:0},key1:{a:1}}}),false);
 assert.equal(isZeroStartAlpha({minMaxState:3,minGradient:{m_NumAlphaKeys:2,key0:{a:0},key1:{a:0}},maxGradient:{m_NumAlphaKeys:2,key0:{a:0},key1:{a:0}}}),true);
 assert.equal(isZeroStartAlpha({minMaxState:0,maxColor:{a:0}}),true);
 assert.equal(isZeroStartAlpha({minMaxState:0,maxColor:{a:1}}),false);
});

test('applyUnityZTest honors DSFX _ZTest_Mode and _ZTest while ignoring unused floats',()=>{
 const mAlways=new THREE.MeshBasicMaterial();
 applyUnityZTest(mAlways,'DSFX/FX_SHADER_Additive_0',{_ZTest_Mode:8,_ZTest:0});
 assert.equal(mAlways.depthTest,false);

 const mNotEq=new THREE.MeshBasicMaterial();
 applyUnityZTest(mNotEq,'DSFX/FX_SHADER_Step_0',{_ZTest_Mode:6});
 assert.equal(mNotEq.depthTest,true);
 assert.equal(mNotEq.depthFunc,THREE.NotEqualDepth);

 const m1a=new THREE.MeshBasicMaterial();
 applyUnityZTest(m1a,'DSFX/FX_SHADER_Explosion_Smoke_Blur_1a',{_ZTest:8,_ZTest_Mode:4});
 assert.equal(m1a.depthTest,false);

 const mIgnore=new THREE.MeshBasicMaterial();
 applyUnityZTest(mIgnore,'DSFX/FX_SHADER_AlphaBlend_0',{_ZTest:8,_ZTest_Mode:4});
 assert.equal(mIgnore.depthTest,true);
 assert.equal(mIgnore.depthFunc,THREE.LessEqualDepth);
});

test('randomizeRotationDirection flips particle rotation and ba-lighting skips colour/terror materials',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 const make=(randomizeRotationDirection:number)=>{
  const mat=new THREE.MeshBasicMaterial();
  mat.userData.BA_cafeParticle={clip:'test',control:{start:0,duration:10,speed:1,clipIn:0},seed:7,burst:0,delay:c(0),renderer:{m_RenderMode:0,m_RenderAlignment:2},material:{queue:3000,shader:'test',floats:{},colors:{}},particle:{InitialModule:{startLifetime:c(2),startSpeed:c(0),startSize:c(1),startRotation:c(.5),randomizeRotationDirection,startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}}};
  const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),mat);
  const p=new CafeParticle(mesh,mat,new Set());
  p.update(.5,'test');
  const rz=mesh.rotation.z;
  mesh.geometry.dispose();mat.dispose();
  return rz;
 };
 assert.ok(Math.abs(make(0)+make(1))<1e-6);

 const terrorMat=new THREE.MeshBasicMaterial();
 terrorMat.userData.BA_terrorMaterial={glow:[1,0,0,1]};
 assert.equal(isEligibleForBaToon(terrorMat),false);
 const colourMat=new THREE.MeshBasicMaterial();
 colourMat.userData.BA_colourMaterial={lite:false};
 assert.equal(isEligibleForBaToon(colourMat),false);
 terrorMat.dispose();colourMat.dispose();
});

test('full-clip unrolled emitters continue smoothly across animation loop seams without premature loop-0 visibility',()=>{
 const c=(scalar:number)=>({minMaxState:0,scalar});
 const mat=new THREE.MeshBasicMaterial();
 mat.userData.BA_cafeParticle={
  clip:'loopclip',loop:false,persistent:false,period:4,burst:8,delay:c(0),seed:9,
  control:{start:0,duration:10,speed:1,clipIn:0},
  material:{queue:3000,shader:'test',floats:{},colors:{}},
  particle:{InitialModule:{startLifetime:c(3),startSpeed:c(1),startSize:c(1),startRotation:c(0),startColor:{minMaxState:0,maxColor:{r:1,g:1,b:1,a:1}}}},
 };
 const mesh=new THREE.Mesh(new THREE.PlaneGeometry(1,1),mat);
 const p=new CafeParticle(mesh,mat,new Set());
 // Loop 0 at t=0.5s: particle born at burst=8s must NOT be visible yet
 p.update(.5,'loopclip',undefined,undefined,.5,10);
 assert.equal(mesh.visible,false);
 // Loop 0 at t=9.5s: particle age=1.5s -> visible at z=1.5
 p.update(9.5,'loopclip',undefined,undefined,9.5,10);
 assert.equal(mesh.visible,true);
 assert.ok(Math.abs(mesh.position.z-1.5)<1e-6);
 // Loop 1 at t=0.5s (ambientTime=10.5s): particle continues smoothly at age=2.5s (z=2.5)
 p.update(.5,'loopclip',undefined,undefined,10.5,10);
 assert.equal(mesh.visible,true);
 assert.ok(Math.abs(mesh.position.z-2.5)<1e-6);
 // Loop 1 at t=1.2s (ambientTime=11.2s): age=3.2s >= life=3.0s -> expired cleanly
 p.update(1.2,'loopclip',undefined,undefined,11.2,10);
 assert.equal(mesh.visible,false);
 mesh.geometry.dispose();mat.dispose();
});
