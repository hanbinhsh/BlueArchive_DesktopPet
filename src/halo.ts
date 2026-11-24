import * as THREE from 'three';

export interface HaloParameters {
  offset: number[]; rotation: number[]; minOffset: number[]; maxOffset: number[];
  positionPower: number; rotationPower: number; fixYRotation: boolean;
  fixedRotationClips?: string[];
}
// Unity's follow component is procedural, not an AnimationClip. Use its
// serialized local offsets/limits and frame-rate-independent interpolation.
export class HaloFollower {
  private offset = new THREE.Vector3();
  private rotation = new THREE.Quaternion();
  private min = new THREE.Vector3();
  private max = new THREE.Vector3();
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
  update(dt: number, snap = false) {
    const parent = this.node.parent!;
    this.target.updateWorldMatrix(true, false); parent.updateWorldMatrix(true, false);
    this.desired.copy(this.offset); this.target.localToWorld(this.desired); parent.worldToLocal(this.desired);
    this.node.position.lerp(this.desired, snap ? 1 : 1 - Math.pow(1 - this.parameters.positionPower, dt * 60));
    // Clamp lag in the target's local coordinate frame, including X reflection.
    this.current.copy(this.node.position); parent.localToWorld(this.current); this.target.worldToLocal(this.current);
    this.current.clamp(this.min, this.max); this.target.localToWorld(this.current); parent.worldToLocal(this.current);
    this.node.position.copy(this.current);
    parent.getWorldQuaternion(this.parentRotation).invert();
    if (this.fixedRotation) {
      this.orientationRoot.getWorldQuaternion(this.targetRotation).multiply(this.fixedRotation);
      this.node.quaternion.copy(this.targetRotation.premultiply(this.parentRotation));
    } else {
      this.target.getWorldQuaternion(this.targetRotation).multiply(this.rotation);
      this.targetRotation.premultiply(this.parentRotation);
      this.node.quaternion.slerp(this.targetRotation, snap ? 1 : 1 - Math.pow(1 - this.parameters.rotationPower, dt * 60));
      if (this.parameters.fixYRotation) this.node.rotation.y = this.initialYaw;
    }
    this.node.updateMatrixWorld(true);
  }
}
