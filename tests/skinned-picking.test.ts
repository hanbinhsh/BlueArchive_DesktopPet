import test from 'node:test';
import assert from 'node:assert/strict';
import * as T from 'three';
import { SkinnedPicker, sampleSkin } from '../src/skinned-picking';

function animatedMesh(indexed: boolean, morph: boolean) {
  const sphere = new T.SphereGeometry(1, 18, 14);
  const geometry = indexed ? sphere : sphere.toNonIndexed();
  const position = geometry.attributes.position;
  const indices: number[] = [], weights: number[] = [];
  for (let i = 0; i < position.count; ++i) {
    const w = (position.getY(i) + 1) / 2;
    indices.push(0, 1, 0, 0);
    weights.push(1 - w, w, 0, 0);
  }
  geometry.setAttribute('skinIndex', new T.Uint16BufferAttribute(indices, 4));
  geometry.setAttribute('skinWeight', new T.Float32BufferAttribute(weights, 4));
  if (morph) geometry.morphAttributes.position = [position.clone().applyMatrix4(new T.Matrix4().makeScale(1.3, .9, 1))];
  const mesh = new T.SkinnedMesh(geometry, new T.MeshBasicMaterial());
  const root = new T.Group(), a = new T.Bone(), b = new T.Bone();
  root.add(mesh, a);
  a.add(b);
  mesh.position.x = .18;
  b.position.y = .32;
  root.updateMatrixWorld(true);
  mesh.bind(new T.Skeleton([a, b]));
  root.position.set(.12, -.3, -.21);
  root.rotation.y = .31;
  root.scale.set(1.3, .82, 1.1);
  if (morph) mesh.morphTargetInfluences![0] = .55;
  const pose = (angle: number) => {
    b.rotation.z = angle;
    a.rotation.x = -.5 * angle;
    root.updateMatrixWorld(true);
    mesh.computeBoundingSphere();
  };
  return {mesh, pose};
}

test('sampled vertices and framing bounds agree with Three.js, including morph targets', () => {
  for (const morph of [false, true]) {
    const {mesh, pose} = animatedMesh(true, morph);
    pose(.6);
    const positions = new Float64Array(mesh.geometry.attributes.position.count * 3);
    const bounds = sampleSkin(mesh, new T.Box3(), positions);
    const actual = new T.Vector3(), expected = new T.Vector3();
    for (let i = 0; i < positions.length / 3; ++i) {
      mesh.getVertexPosition(i, expected);
      assert.ok(actual.fromArray(positions, i * 3).distanceTo(expected) < 1e-10);
    }
    mesh.computeBoundingBox();
    assert.ok(bounds.equals(mesh.boundingBox!));
  }
});

test('picking matches native raycast through pose, side and draw range changes', () => {
  for (const indexed of [true, false]) {
    const {mesh, pose} = animatedMesh(indexed, !indexed);
    const picker = new SkinnedPicker(mesh);
    const caster = new T.Raycaster(new T.Vector3(), new T.Vector3(0, 0, -1));
    let hits = 0, misses = 0;
    for (let revision = 1; revision <= 3; ++revision) {
      pose(.5 * revision - .8);
      for (const side of [T.FrontSide, T.BackSide, T.DoubleSide] as const) {
        mesh.material.side = side;
        mesh.geometry.setDrawRange(side === T.DoubleSide ? 150 : 0, side === T.DoubleSide ? 531 : Infinity);
        for (let x = -4; x <= 4; ++x) for (let y = -3; y <= 3; ++y) {
          caster.ray.origin.set(x * .45 + .04, y * .38 - .1, 5);
          caster.near = x === 1 ? 5 : 0;
          caster.far = y === 1 ? 4.5 : Infinity;
          const intersections: T.Intersection[] = [];
          mesh.raycast(caster, intersections);
          const expected = Math.min(...intersections.map(i => i.distance));
          const actual = picker.distance(caster, revision);
          assert.ok(actual === expected || Math.abs(actual - expected) < 1e-9);
          assert.equal(Number.isFinite(picker.distance(caster, revision, true)), Number.isFinite(expected));
          if (Number.isFinite(expected)) hits++;
          else misses++;
        }
      }
    }
    assert.ok(hits > 0 && misses > 0);
  }
});
