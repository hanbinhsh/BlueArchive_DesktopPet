import * as THREE from 'three';

export interface HaloOverrideTrack {
  times: number[];
  offsets?: number[][];
  rotations?: number[][];
}
export interface HaloParameters {
  offset: number[]; rotation: number[]; minOffset: number[]; maxOffset: number[];
  positionPower: number; rotationPower: number; fixYRotation: boolean;
  fixedRotationClips?: string[];
  overrideTrack?: HaloOverrideTrack;
}
// Unity's follow component is procedural, not an AnimationClip. Use its
// serialized local offsets/limits and frame-rate-independent interpolation.
export class HaloFollower {
  private offset = new THREE.Vector3();
  private rotation = new THREE.Quaternion();
  private min = new THREE.Vector3();
  private max = new THREE.Vector3();
  private activeOffset = new THREE.Vector3();
  private activeRotation = new THREE.Quaternion();
  private sampleVecA = new THREE.Vector3();
  private sampleVecB = new THREE.Vector3();
  private sampleQuatA = new THREE.Quaternion();
  private sampleQuatB = new THREE.Quaternion();
  private desired = new THREE.Vector3();
  private current = new THREE.Vector3();
  private targetRotation = new THREE.Quaternion();
  private parentRotation = new THREE.Quaternion();
  private fixedRotation?: THREE.Quaternion;
  private initialYaw: number;
  constructor(readonly node: THREE.Object3D, readonly target: THREE.Object3D, readonly parameters: HaloParameters,
              private readonly orientationRoot = node.parent!) {
    this.offset.fromArray(parameters.offset); this.rotation.fromArray(parameters.rotation).normalize();
    this.min.fromArray(parameters.minOffset); this.max.fromArray(parameters.maxOffset);
    this.initialYaw = node.rotation.y;
  }
  setClip(clip: string) {
    if (!this.parameters.fixedRotationClips?.includes(clip)) {
      this.fixedRotation = undefined;
      return;
    }
    // Hold the visible orientation in pet coordinates so the desktop's XYZ
    // controls still rotate the whole figure, including its halo.
    this.orientationRoot.getWorldQuaternion(this.parentRotation).invert();
    this.fixedRotation = this.node.getWorldQuaternion(new THREE.Quaternion()).premultiply(this.parentRotation);
  }
  private sampleOverride(clipTime?: number) {
    this.activeOffset.copy(this.offset);
    this.activeRotation.copy(this.rotation);
    const track = this.parameters.overrideTrack;
    if (!track || !track.times.length || clipTime === undefined || !Number.isFinite(clipTime)) return;
    const times = track.times;
    const last = times.length - 1;
    let i0 = 0, i1 = 0, u = 0;
    if (clipTime <= times[0]) {
      i0 = i1 = 0;
    } else if (clipTime >= times[last]) {
      i0 = i1 = last;
    } else {
      let lo = 0, hi = last;
      while (lo + 1 < hi) {
        const mid = (lo + hi) >> 1;
        if (times[mid] <= clipTime) lo = mid; else hi = mid;
      }
      i0 = lo; i1 = hi;
      const span = times[i1] - times[i0];
      u = span > 1e-9 ? (clipTime - times[i0]) / span : 0;
    }
    if (track.offsets && track.offsets.length === times.length) {
      if (i0 === i1) this.activeOffset.fromArray(track.offsets[i0]);
      else {
        this.sampleVecA.fromArray(track.offsets[i0]);
        this.sampleVecB.fromArray(track.offsets[i1]);
        this.activeOffset.lerpVectors(this.sampleVecA, this.sampleVecB, u);
      }
    }
    if (track.rotations && track.rotations.length === times.length) {
      if (i0 === i1) this.activeRotation.fromArray(track.rotations[i0]).normalize();
      else {
        this.sampleQuatA.fromArray(track.rotations[i0]).normalize();
        this.sampleQuatB.fromArray(track.rotations[i1]).normalize();
        this.activeRotation.slerpQuaternions(this.sampleQuatA, this.sampleQuatB, u);
      }
    }
  }
  update(dt: number, snap = false, clipTime?: number) {
    this.sampleOverride(clipTime);
    const parent = this.node.parent!;
    this.target.updateWorldMatrix(true, false); parent.updateWorldMatrix(true, false);
    this.desired.copy(this.activeOffset); this.target.localToWorld(this.desired); parent.worldToLocal(this.desired);
    this.node.position.lerp(this.desired, snap ? 1 : 1 - Math.pow(1 - this.parameters.positionPower, dt * 60));
    // Clamp lag in the target's local coordinate frame, including X reflection.
    // Unity's FollowTarget always clamps against its static ClampMinOffset/ClampMaxOffset
    // even when a Timeline Override clip drives TargetRelativePosition past those bounds.
    this.current.copy(this.node.position); parent.localToWorld(this.current); this.target.worldToLocal(this.current);
    this.current.clamp(this.min, this.max); this.target.localToWorld(this.current); parent.worldToLocal(this.current);
    this.node.position.copy(this.current);
    parent.getWorldQuaternion(this.parentRotation).invert();
    if (this.fixedRotation) {
      this.orientationRoot.getWorldQuaternion(this.targetRotation).multiply(this.fixedRotation);
      this.node.quaternion.copy(this.targetRotation.premultiply(this.parentRotation));
    } else {
      this.target.getWorldQuaternion(this.targetRotation).multiply(this.activeRotation);
      this.targetRotation.premultiply(this.parentRotation);
      this.node.quaternion.slerp(this.targetRotation, snap ? 1 : 1 - Math.pow(1 - this.parameters.rotationPower, dt * 60));
      if (this.parameters.fixYRotation) this.node.rotation.y = this.initialYaw;
    }
    this.node.updateMatrixWorld(true);
  }
}
