import test from 'node:test';
import assert from 'node:assert/strict';
import { Group, Mesh, BoxGeometry, MeshBasicMaterial, Bone, SkinnedMesh, Skeleton, BufferGeometry, Float32BufferAttribute, Uint16BufferAttribute, Box3, Vector3 } from 'three';
import { fitViewport, visiblePoseBounds } from '../src/framing';

test('automatic framing fits wide and offset poses without changing centered models', () => {
  const box = (min: [number, number, number], max: [number, number, number]) => new Box3(new Vector3(...min), new Vector3(...max));
  assert.deepEqual(fitViewport(box([-1, 0, -1], [1, 2, 1])), [1, 0, 1]);
  for (const bounds of [box([-5, 0, -1], [4, 2, 1]), box([-.5, 3, 0], [.5, 5, 1])]) {
    const [zoom, x, y] = fitViewport(bounds);
    for (const { x: px, y: py } of [bounds.min, bounds.max]) {
      assert.ok(Math.abs(px - x) * zoom < 1.5);
      assert.ok(Math.abs(py - y) * zoom < 1.45);
    }
  }
});

test('furniture framing excludes collapsed offstage weapons and hidden descendants of a visible mesh', () => {
  const root = new Group();
  const furniture = new Mesh(new BoxGeometry(2, 2, 2), new MeshBasicMaterial());
  root.add(furniture);
  const hidden = new Mesh(new BoxGeometry(10, 10, 10));
  hidden.visible = false; hidden.position.z = 30; furniture.add(hidden);
  const weapon = new Mesh(new BoxGeometry(1, 1, 1));
  weapon.scale.setScalar(.0008); weapon.position.z = -17; root.add(weapon);
  assert.deepEqual(visiblePoseBounds(root, .003).min.toArray(), [-1, -1, -1]);
  assert.deepEqual(visiblePoseBounds(root, .003).max.toArray(), [1, 1, 1]);
  weapon.scale.setScalar(1); weapon.position.z = -2;
  assert.equal(visiblePoseBounds(root, .003).min.z, -2.5);
});

test('collapsed rigid parts inside the same skinned renderer do not expand furniture framing', () => {
  const root = new Group(), a = new Bone(), b = new Bone(); root.add(a, b);
  const geometry = new BufferGeometry();
  geometry.setAttribute('position', new Float32BufferAttribute([-1,-1,0, 1,-1,0, 0,1,0, -1,-1,0, 1,-1,0, 0,1,0], 3));
  geometry.setAttribute('skinIndex', new Uint16BufferAttribute([0,0,0,0, 0,0,0,0, 0,0,0,0, 1,0,0,0, 1,0,0,0, 1,0,0,0], 4));
  geometry.setAttribute('skinWeight', new Float32BufferAttribute(Array(6).fill([1,0,0,0]).flat(), 4));
  const mesh = new SkinnedMesh(geometry); root.add(mesh); mesh.bind(new Skeleton([a,b]));
  b.position.x = 100; b.scale.setScalar(.0001);
  assert.deepEqual(visiblePoseBounds(root, .003).max.toArray(), [1, 1, 0]);
  b.position.x = 2; b.scale.setScalar(1);
  assert.equal(visiblePoseBounds(root, .003).max.x, 3);
});

test('runtime framing can measure final prop matrices without replacing them with local TRS', () => {
  const root = new Group(), mesh = new Mesh(new BoxGeometry(2,2,2)); root.add(mesh);root.updateMatrixWorld(true);
  mesh.matrixWorld.makeTranslation(3,0,0);
  const before=mesh.matrixWorld.toArray();
  assert.equal(visiblePoseBounds(root,.003,false).max.x,4);
  assert.deepEqual(mesh.matrixWorld.toArray(),before);
  assert.equal(visiblePoseBounds(root,.003).max.x,1);
});
