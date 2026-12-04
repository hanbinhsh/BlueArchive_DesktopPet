import test from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from 'three';
import { PropTransitions } from '../src/prop-transitions';
import { PoseTransition, blendPositionAxis, blendScaleAxis } from '../src/pose-transition';
import { normalizeSettings } from '../src/shared';

test('prop transitions do not multiply reciprocal parent and child scales during a body crossfade', () => {
  const parent = new THREE.Group(), root = new THREE.Group(); parent.add(root);
  const acc = new THREE.Bone(), chair = new THREE.Bone(), head = new THREE.Bone();
  acc.name = 'bone_accroot'; chair.name = 'bone_chair'; head.name = 'Bip001 Head';
  root.add(acc, head); acc.add(chair);
  const mesh = new THREE.SkinnedMesh(); mesh.name = 'chair'; mesh.bind(new THREE.Skeleton([chair])); root.add(mesh);
  const body = new THREE.SkinnedMesh(); body.name = 'body'; body.bind(new THREE.Skeleton([head])); root.add(body);
  const clip = (name: string, a: number, b: number) => new THREE.AnimationClip(name, 1, [
    new THREE.VectorKeyframeTrack('bone_accroot.scale', [0, 1], [a,a,a,a,a,a]),
    new THREE.VectorKeyframeTrack('bone_chair.scale', [0, 1], [b,b,b,b,b,b]),
  ]);
  const idle = clip('idle', 1, 1), pickup = clip('pickup', .001, 1000);
  const props = new PropTransitions(root), mixer = new THREE.AnimationMixer(root);
  assert.deepEqual(props.meshes, ['chair']); assert.deepEqual(props.bones, [chair]);
  const a = mixer.clipAction(idle).play(); mixer.update(0); parent.updateMatrixWorld(true);
  props.begin(pickup, .18);
  const b = mixer.clipAction(pickup).play(); a.crossFadeTo(b, .18, false);
  mixer.update(.09); parent.updateMatrixWorld(true);
  assert.ok(chair.matrixWorld.elements[0] > 200, 'reproduce the original huge intermediate prop');
  const bodyBefore = head.matrixWorld.clone();
  props.update(b.time, .09);
  assert.ok(Math.abs(chair.matrixWorld.elements[0] - 1) < 1e-5);
  assert.deepEqual(head.matrixWorld.elements, bodyBefore.elements);
  mixer.update(.09); parent.updateMatrixWorld(true); props.update(b.time, .09);
  assert.ok(Math.abs(chair.matrixWorld.elements[0] - 1) < 1e-5);
  // Returning from pickup must be protected too.
  props.begin(idle, .18); b.crossFadeTo(a.reset().play(), .18, false);
  mixer.update(.09); parent.updateMatrixWorld(true); props.update(a.time, .09);
  assert.ok(Math.abs(chair.matrixWorld.elements[0] - 1) < 1e-5);
});

test('headgear hats are excluded from prop matrix blending so they follow head rotations rigidly', () => {
  const parent = new THREE.Group(), root = new THREE.Group(); parent.add(root);
  const head = new THREE.Bone(), hat = new THREE.Bone();
  head.name = 'Bip001 Head'; hat.name = 'bone_hat';
  root.add(head); head.add(hat);
  const hatMesh = new THREE.SkinnedMesh(); hatMesh.name = 'CH0304_Hat'; hatMesh.bind(new THREE.Skeleton([hat])); root.add(hatMesh);
  const body = new THREE.SkinnedMesh(); body.name = 'CH0304_Body'; body.bind(new THREE.Skeleton([head])); root.add(body);
  const props = new PropTransitions(root);
  assert.deepEqual(props.meshes, []);
  assert.deepEqual(props.bones, []);
});

test('PoseTransition smoothly blends body joints, prevents reciprocal-scale blowup, handles hidden props in place, and restores unanimated bones', () => {
  // 1. Settings normalization defaults smoothTransition to true and respects explicit false
  assert.equal(normalizeSettings({}).smoothTransition, true);
  assert.equal(normalizeSettings({ smoothTransition: false }).smoothTransition, false);
  assert.equal(normalizeSettings({ smoothTransition: true }).smoothTransition, true);

  // 2. Geometric scale + parent-scaled position math preserves exact world scale=1.0 and linear world position
  for (const w of [0.0, 0.25, 0.5, 0.75, 1.0]) {
    const pScale = blendScaleAxis(0.001, 1.0, w);
    const cScale = blendScaleAxis(1000, 1.0, w);
    assert.ok(Math.abs(pScale * cScale - 1.0) < 1e-5, `world scale must remain 1.0 at w=${w}, got ${pScale * cScale}`);
    const cPos = blendPositionAxis(500, 1.5, 0.001, 1.0, pScale, w);
    const worldPos = pScale * cPos;
    const expected = 0.5 + (1.5 - 0.5) * w;
    assert.ok(Math.abs(worldPos - expected) < 1e-5, `world pos must stay linear (${expected}) at w=${w}, got ${worldPos}`);
  }

  // 3. Full rig PoseTransition test: reciprocal parent/child (like Himari/Akari NewYear) + body joint + hidden weapon + unanimated bone
  const sceneRoot = new THREE.Group();
  const bodyParent = new THREE.Bone(); bodyParent.name = 'bone_body';
  const charRoot = new THREE.Bone(); charRoot.name = 'character_root';
  const arm = new THREE.Bone(); arm.name = 'Bip001_R_UpperArm';
  const weapon = new THREE.Bone(); weapon.name = 'Bip001_Weapon';
  const buttstock = new THREE.Bone(); buttstock.name = 'bone_buttstock';
  const accessory = new THREE.Bone(); accessory.name = 'bone_extra';
  sceneRoot.add(bodyParent);
  bodyParent.add(charRoot);
  charRoot.add(arm, weapon, accessory);
  weapon.add(buttstock);

  // Construct PoseTransition at pristine bind pose (all scales=1, pos=0)
  const pt = new PoseTransition(sceneRoot);
  const mixer = new THREE.AnimationMixer(sceneRoot);

  const q0 = new THREE.Quaternion();
  const q1 = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), Math.PI / 2);
  const idleClip = new THREE.AnimationClip('idle', 1, [
    new THREE.VectorKeyframeTrack('bone_body.scale', [0, 1], [0.001, 0.001, 0.001, 0.001, 0.001, 0.001]),
    new THREE.VectorKeyframeTrack('character_root.scale', [0, 1], [1000, 1000, 1000, 1000, 1000, 1000]),
    new THREE.VectorKeyframeTrack('character_root.position', [0, 1], [0, 200, 0, 0, 200, 0]),
    new THREE.QuaternionKeyframeTrack('Bip001_R_UpperArm.quaternion', [0, 1], [q0.x, q0.y, q0.z, q0.w, q0.x, q0.y, q0.z, q0.w]),
    new THREE.VectorKeyframeTrack('Bip001_Weapon.scale', [0, 1], [0.001, 0.001, 0.001, 0.001, 0.001, 0.001]),
    new THREE.VectorKeyframeTrack('Bip001_Weapon.position', [0, 1], [0, -10, 0, 0, -10, 0]),
    new THREE.VectorKeyframeTrack('bone_extra.position', [0, 1], [1, 0, 0, 1, 0, 0]),
  ]);
  const pickupClip = new THREE.AnimationClip('pickup', 1, [
    new THREE.VectorKeyframeTrack('bone_body.scale', [0, 1], [1, 1, 1, 1, 1, 1]),
    new THREE.VectorKeyframeTrack('character_root.scale', [0, 1], [1, 1, 1, 1, 1, 1]),
    new THREE.VectorKeyframeTrack('character_root.position', [0, 1], [0, 0.6, 0, 0, 0.6, 0]),
    new THREE.QuaternionKeyframeTrack('Bip001_R_UpperArm.quaternion', [0, 1], [q1.x, q1.y, q1.z, q1.w, q1.x, q1.y, q1.z, q1.w]),
    new THREE.VectorKeyframeTrack('Bip001_Weapon.scale', [0, 1], [1, 1, 1, 1, 1, 1]),
    new THREE.VectorKeyframeTrack('Bip001_Weapon.position', [0, 1], [0.3, 0.5, 0, 0.3, 0.5, 0]),
    new THREE.VectorKeyframeTrack('bone_buttstock.position', [0, 1], [0.2, 0.1, 0, 0.2, 0.1, 0]),
    // Note: bone_extra has NO track in pickupClip -> must smoothly return to bindPos (0,0,0)
  ]);

  const a = mixer.clipAction(idleClip).play();
  mixer.update(0);
  sceneRoot.updateMatrixWorld(true);

  // Begin continuous transition from idle -> pickup over 0.28s, stepped across 14 frames (testing Three.js PropertyMixer constant-track caching!)
  pt.begin(pickupClip, 0.28);
  assert.equal(pt.active, true);
  a.stop();
  mixer.clipAction(pickupClip).reset().play();

  const worldScale = new THREE.Vector3();
  const worldPos = new THREE.Vector3();
  const worldQuat = new THREE.Quaternion();
  const dt = 0.02;
  for (let f = 1; f <= 13; f++) {
    pt.beforeMixerUpdate();
    mixer.update(dt);
    pt.apply(dt);
    sceneRoot.updateMatrixWorld(true);
    charRoot.matrixWorld.decompose(worldPos, worldQuat, worldScale);
    assert.ok(Math.abs(worldScale.x - 1.0) < 1e-4, `frame ${f}: character_root world scale must stay 1.0, got ${worldScale.x}`);
    const bsWorld = new THREE.Vector3();
    buttstock.getWorldPosition(bsWorld);
    assert.ok(bsWorld.length() < 3.0, `frame ${f}: hidden weapon child must not fly offscreen, got ${bsWorld.toArray()}`);
    if (f === 7) {
      // Exact midpoint (0.14s -> w=0.5)
      assert.ok(Math.abs(worldPos.y - 0.4) < 1e-4, `character_root world Y must be 0.4m, got ${worldPos.y}`);
      const expectedMidQ = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), Math.PI / 4);
      assert.ok(arm.quaternion.angleTo(expectedMidQ) < 1e-3, 'arm must smoothly SLERP to 45 deg at midpoint');
      assert.ok(Math.abs(weapon.position.x - 0.3) < 1e-4 && Math.abs(weapon.position.y - 0.5) < 1e-4, 'hidden weapon must snap to hand pose while scaling in');
      assert.ok(Math.abs(accessory.position.x - 0.5) < 1e-4, `unanimated bone must blend to 0.5 at midpoint, got ${accessory.position.x}`);
    }
  }

  // Final frame (0.28s)
  pt.beforeMixerUpdate();
  mixer.update(dt);
  pt.apply(dt);
  assert.equal(pt.active, false);
  assert.ok(Math.abs(accessory.position.x) < 1e-6, 'unanimated bone must land cleanly on bind pose at end');
});
