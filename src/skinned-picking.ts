import { BackSide, Box3, FrontSide, Matrix4, Ray, Raycaster, SkinnedMesh, Vector3 } from 'three';

// Use the final animated matrices, including prop corrections made after
// the mixer ran. Three's per-vertex path multiplies the same bone matrices
// repeatedly during CPU picking and during the furniture framing pass.
const palette: Matrix4[] = [];
const base = new Vector3(), joint = new Vector3(), vertex = new Vector3();
export function sampleSkin(mesh: SkinnedMesh, box: Box3, positions?: Float64Array) {
  const {geometry, skeleton} = mesh;
  const {position, skinIndex, skinWeight} = geometry.attributes;
  box.makeEmpty();
  for (let i = 0; i < skeleton.bones.length; ++i) {
    (palette[i] ??= new Matrix4()).multiplyMatrices(skeleton.bones[i].matrixWorld, skeleton.boneInverses[i]);
  }
  const morph = geometry.morphAttributes.position;
  for (let i = 0; i < position.count; ++i) {
    if (morph) {
      mesh.getVertexPosition(i, vertex);
    } else {
      base.fromBufferAttribute(position, i).applyMatrix4(mesh.bindMatrix);
      vertex.set(0, 0, 0);
      for (let k = 0; k < 4; ++k) {
        const w = skinWeight.getComponent(i, k);
        if (w !== 0) {
          const transform = palette[skinIndex.getComponent(i, k)];
          vertex.addScaledVector(joint.copy(base).applyMatrix4(transform), w);
        }
      }
      vertex.applyMatrix4(mesh.bindMatrixInverse);
    }
    box.expandByPoint(vertex);
    if (positions) vertex.toArray(positions, i * 3);
  }
  return box;
}

const inverse = new Matrix4(), ray = new Ray();
const a = new Vector3(), b = new Vector3(), c = new Vector3(), point = new Vector3();
const blockSize = 128 * 3;

// A CPU-only snapshot for one posed mesh. Nearby faces tend to be adjacent
// in the index buffer. Small boxes let a ray skip whole runs of triangles.
// Boxes only reject misses; transparent gaps still require a triangle hit.
export class SkinnedPicker {
  private revision = -1;
  private readonly bounds = new Box3();
  private readonly blocks: Box3[] = [];
  private readonly positions: Float64Array;
  private start = -1;
  private end = -1;
  constructor(private readonly mesh: SkinnedMesh) {
    this.positions = new Float64Array(mesh.geometry.attributes.position.count * 3);
  }

  distance(caster: Raycaster, revision: number, anyHit = false) {
    const {mesh, positions, blocks} = this;
    const {geometry, matrixWorld, material} = mesh;
    const {index, drawRange} = geometry;
    const start = drawRange.start;
    const end = Math.min(index?.count ?? geometry.attributes.position.count, start + drawRange.count);
    if (start >= end || Array.isArray(material)) return Infinity;
    if (revision !== this.revision || start !== this.start || end !== this.end) {
      sampleSkin(mesh, this.bounds, positions);
      this.revision = revision;
      this.start = start;
      this.end = end;
      for (const box of blocks) box.makeEmpty();
    }
    ray.copy(caster.ray).applyMatrix4(inverse.copy(matrixWorld).invert());
    if (!ray.intersectsBox(this.bounds)) return Infinity;
    let best = Infinity;
    const reverse = material.side === BackSide;
    for (let first = start, block = 0; first < end; first += blockSize, ++block) {
      const last = Math.min(first + blockSize, end);
      const box = blocks[block] ??= new Box3();
      if (box.isEmpty()) {
        for (let i = first; i < last; ++i) {
          box.expandByPoint(point.fromArray(positions, 3 * (index ? index.getX(i) : i)));
        }
      }
      if (!ray.intersectsBox(box)) continue;
      for (let i = first; i + 2 < last; i += 3) {
        a.fromArray(positions, 3 * (index ? index.getX(i) : i));
        b.fromArray(positions, 3 * (index ? index.getX(i+1) : i+1));
        c.fromArray(positions, 3 * (index ? index.getX(i+2) : i+2));
        const hit = reverse ? ray.intersectTriangle(c,b,a,true,point)
          : ray.intersectTriangle(a,b,c,material.side === FrontSide,point);
        if (!hit) continue;
        const distance = caster.ray.origin.distanceTo(point.applyMatrix4(matrixWorld));
        if (distance < caster.near || distance > caster.far) continue;
        if (anyHit) return distance;
        best = Math.min(best, distance);
      }
    }
    return best;
  }
}
