import * as THREE from 'three';
import { isHaloObject } from './ba-lighting';

export function blendScaleAxis(from: number, to: number, w: number): number {
  const af = Math.abs(from);
  const at = Math.abs(to);
  if (from * to > 0 && af > 1e-6 && at > 1e-6) {
    const ratio = af > at ? af / at : at / af;
    if (ratio > 2.0) {
      return Math.sign(from) * Math.exp(Math.log(af) * (1 - w) + Math.log(at) * w);
    }
  }
  if ((af <= 1e-6 || at <= 1e-6) && Math.max(af, at) > 2.0) {
    return w < 0.5 ? from : to;
  }
  return from + (to - from) * w;
}

export function blendPositionAxis(
  from: number,
  to: number,
  pFrom: number,
  pTo: number,
  pCur: number,
  w: number,
): number {
  const apf = Math.abs(pFrom);
  const apt = Math.abs(pTo);
  if (pFrom * pTo > 0 && apf > 1e-6 && apt > 1e-6 && Math.abs(pCur) > 1e-6) {
    const ratio = apf > apt ? apf / apt : apt / apf;
    if (ratio > 2.0) {
      const v0 = pFrom * from;
      const v1 = pTo * to;
      return (v0 + (v1 - v0) * w) / pCur;
    }
  }
  return from + (to - from) * w;
}

interface TrackedNode {
  node: THREE.Object3D;
  sanitizedName: string;
  parentIndex: number;
  bindPos: THREE.Vector3;
  bindQuat: THREE.Quaternion;
  bindScale: THREE.Vector3;
  fromPos: THREE.Vector3;
  fromQuat: THREE.Quaternion;
  fromScale: THREE.Vector3;
  lastTargetPos: THREE.Vector3;
  lastTargetQuat: THREE.Quaternion;
  lastTargetScale: THREE.Vector3;
  toScale: THREE.Vector3;
  curScale: THREE.Vector3;
  cumFromScale: THREE.Vector3;
  cumToScale: THREE.Vector3;
  cumCurScale: THREE.Vector3;
  hasPosTrack: boolean;
  hasQuatTrack: boolean;
  hasScaleTrack: boolean;
  hasReciprocalChild: boolean;
}

function isExcludedSubtree(o: THREE.Object3D): boolean {
  if (o.userData?.BA_auxiliary || o.userData?.BA_cafeParticle || o.userData?.BA_cafeTrail) return true;
  if (isHaloObject(o)) return true;
  return false;
}

/**
 * Continuous skeletal pose transition that blends smoothly from the live pose
 * at the moment of an action change into the incoming AnimationClip.
 *
 * Uses geometric (log-linear) scale interpolation and parent-scaled visual-meter
 * position interpolation whenever a node undergoes an extreme scale jump (>2x),
 * so reciprocal Unity rigs (e.g. 0.001 parent × 1000 child) maintain an exact
 * 1.0 world scale and linear world position throughout the entire transition.
 */
export class PoseTransition {
  private readonly nodes: TrackedNode[] = [];
  private readonly toQuatTmp = new THREE.Quaternion();
  private readonly toPosTmp = new THREE.Vector3();
  private readonly toScaleTmp = new THREE.Vector3();
  private elapsed = 0;
  private duration = 0;
  private _active = false;
  private hasLastTarget = false;

  constructor(root: THREE.Object3D) {
    const visit = (obj: THREE.Object3D, parentIndex: number) => {
      if (isExcludedSubtree(obj)) return;
      const idx = this.nodes.length;
      this.nodes.push({
        node: obj,
        sanitizedName: THREE.PropertyBinding.sanitizeNodeName(obj.name),
        parentIndex,
        bindPos: obj.position.clone(),
        bindQuat: obj.quaternion.clone(),
        bindScale: obj.scale.clone(),
        fromPos: obj.position.clone(),
        fromQuat: obj.quaternion.clone(),
        fromScale: obj.scale.clone(),
        lastTargetPos: obj.position.clone(),
        lastTargetQuat: obj.quaternion.clone(),
        lastTargetScale: obj.scale.clone(),
        toScale: obj.scale.clone(),
        curScale: obj.scale.clone(),
        cumFromScale: new THREE.Vector3(1, 1, 1),
        cumToScale: new THREE.Vector3(1, 1, 1),
        cumCurScale: new THREE.Vector3(1, 1, 1),
        hasPosTrack: false,
        hasQuatTrack: false,
        hasScaleTrack: false,
        hasReciprocalChild: false,
      });
      for (const child of obj.children) visit(child, idx);
    };
    for (const child of root.children) visit(child, -1);
  }

  get active(): boolean {
    return this._active;
  }

  get remaining(): number {
    return this._active ? Math.max(0, this.duration - this.elapsed) : 0;
  }

  cancel() {
    if (this._active && this.hasLastTarget) {
      for (const item of this.nodes) {
        item.node.position.copy(item.lastTargetPos);
        item.node.quaternion.copy(item.lastTargetQuat);
        item.node.scale.copy(item.lastTargetScale);
      }
    }
    this._active = false;
    this.hasLastTarget = false;
    this.elapsed = 0;
    this.duration = 0;
  }

  /**
   * Call immediately BEFORE AnimationMixer.update(dt) so Three.js PropertyMixer's
   * constant-track cache (which skips writing when accu0 === accu1) never leaves
   * stale blended values from the previous frame in node transforms.
   */
  beforeMixerUpdate() {
    if (!this._active || !this.hasLastTarget) return;
    for (const item of this.nodes) {
      item.node.position.copy(item.lastTargetPos);
      item.node.quaternion.copy(item.lastTargetQuat);
      item.node.scale.copy(item.lastTargetScale);
    }
  }

  begin(nextClip: THREE.AnimationClip, duration: number) {
    if (!(duration > 1e-4) || !this.nodes.length) {
      this.cancel();
      return;
    }
    const posTargets = new Set<string>();
    const quatTargets = new Set<string>();
    const scaleTargets = new Set<string>();
    for (const tr of nextClip.tracks) {
      const parsed = THREE.PropertyBinding.parseTrackName(tr.name);
      const name = parsed.nodeName;
      if (!name) continue;
      if (parsed.propertyName === 'position') posTargets.add(name);
      else if (parsed.propertyName === 'quaternion') quatTargets.add(name);
      else if (parsed.propertyName === 'scale') scaleTargets.add(name);
    }

    const interrupting = this._active && this.hasLastTarget;
    for (const item of this.nodes) {
      item.fromPos.copy(item.node.position);
      item.fromQuat.copy(item.node.quaternion);
      item.fromScale.copy(item.node.scale);
      if (interrupting) {
        // Restore PropertyMixer's last cached target value so unchanged constant tracks stay exact on frame 1
        item.node.position.copy(item.lastTargetPos);
        item.node.quaternion.copy(item.lastTargetQuat);
        item.node.scale.copy(item.lastTargetScale);
      }
      const matchName = item.sanitizedName;
      const matchUuid = item.node.uuid;
      item.hasPosTrack = posTargets.has(matchName) || posTargets.has(matchUuid);
      item.hasQuatTrack = quatTargets.has(matchName) || quatTargets.has(matchUuid);
      item.hasScaleTrack = scaleTargets.has(matchName) || scaleTargets.has(matchUuid);
      item.hasReciprocalChild = false;
    }
    this.elapsed = 0;
    this.duration = duration;
    this.hasLastTarget = false;
    this._active = true;
  }

  /**
   * Call immediately after AnimationMixer.update(dt) while nodes hold the
   * incoming clip's live pose for tracks present in nextClip.
   */
  apply(dt: number) {
    if (!this._active) return;
    this.elapsed += dt;
    if (this.elapsed >= this.duration - 1e-6) {
      // Final frame: ensure unanimated nodes land cleanly on bind pose.
      for (const item of this.nodes) {
        if (!item.hasPosTrack) item.node.position.copy(item.bindPos);
        if (!item.hasQuatTrack) item.node.quaternion.copy(item.bindQuat);
        if (!item.hasScaleTrack) item.node.scale.copy(item.bindScale);
      }
      this._active = false;
      this.hasLastTarget = false;
      this.elapsed = 0;
      this.duration = 0;
      return;
    }

    const t = Math.max(0, Math.min(1, this.elapsed / this.duration));
    const w = t * t * (3 - 2 * t);

    // Pre-pass: record live target TRS (for beforeMixerUpdate next frame) & detect reciprocal ancestor chains.
    for (const item of this.nodes) {
      item.lastTargetPos.copy(item.hasPosTrack ? item.node.position : item.bindPos);
      item.lastTargetQuat.copy(item.hasQuatTrack ? item.node.quaternion : item.bindQuat);
      item.toScale.copy(item.hasScaleTrack ? item.node.scale : item.bindScale);
      item.lastTargetScale.copy(item.toScale);
      item.hasReciprocalChild = false;
    }
    this.hasLastTarget = true;
    for (const item of this.nodes) {
      if (item.parentIndex < 0) continue;
      const maxS = Math.max(
        Math.abs(item.fromScale.x), Math.abs(item.fromScale.y), Math.abs(item.fromScale.z),
        Math.abs(item.toScale.x), Math.abs(item.toScale.y), Math.abs(item.toScale.z),
      );
      if (maxS >= 5.0) {
        for (let p = item.parentIndex; p >= 0; p = this.nodes[p].parentIndex) {
          this.nodes[p].hasReciprocalChild = true;
        }
      }
    }

    // Top-down pass: parents are always blended before children.
    for (const item of this.nodes) {
      const targetPos = this.toPosTmp.copy(item.lastTargetPos);
      const targetQuat = this.toQuatTmp.copy(item.lastTargetQuat);
      const targetScale = this.toScaleTmp.copy(item.toScale);

      // 1. Scale: geometric interpolation prevents reciprocal parent*child blowup
      const sx = blendScaleAxis(item.fromScale.x, targetScale.x, w);
      const sy = blendScaleAxis(item.fromScale.y, targetScale.y, w);
      const sz = blendScaleAxis(item.fromScale.z, targetScale.z, w);
      item.curScale.set(sx, sy, sz);
      item.node.scale.set(sx, sy, sz);
      if (item.parentIndex >= 0) {
        const p = this.nodes[item.parentIndex];
        item.cumFromScale.copy(p.cumFromScale).multiply(item.fromScale);
        item.cumToScale.copy(p.cumToScale).multiply(targetScale);
        item.cumCurScale.copy(p.cumCurScale).multiply(item.curScale);
      } else {
        item.cumFromScale.copy(item.fromScale);
        item.cumToScale.copy(targetScale);
        item.cumCurScale.copy(item.curScale);
      }

      // Detect non-reciprocal hidden prop pop-in/pop-out (e.g. weapon scaling 0.001 <-> 1.0)
      const fromMaxS = Math.max(Math.abs(item.fromScale.x), Math.abs(item.fromScale.y), Math.abs(item.fromScale.z));
      const toMaxS = Math.max(Math.abs(targetScale.x), Math.abs(targetScale.y), Math.abs(targetScale.z));
      if (!item.hasReciprocalChild && fromMaxS <= 0.025 && toMaxS > 0.05) {
        // Hidden -> visible: appear cleanly at target pose instead of flying from parking spot
        item.node.position.copy(targetPos);
        item.node.quaternion.copy(targetQuat);
        continue;
      }
      if (!item.hasReciprocalChild && fromMaxS > 0.05 && toMaxS <= 0.025) {
        // Visible -> hidden: shrink cleanly in place at departure pose
        item.node.position.copy(item.fromPos);
        item.node.quaternion.copy(item.fromQuat);
        continue;
      }

      // 2. Quaternion: shortest-arc SLERP
      item.node.quaternion.slerpQuaternions(item.fromQuat, targetQuat, w);

      // 3. Position: interpolate in cumulative parent-scaled visual meters ONLY when parent belongs to a reciprocal scale chain
      if (item.parentIndex >= 0 && this.nodes[item.parentIndex].hasReciprocalChild) {
        const p = this.nodes[item.parentIndex];
        item.node.position.set(
          blendPositionAxis(item.fromPos.x, targetPos.x, p.cumFromScale.x, p.cumToScale.x, p.cumCurScale.x, w),
          blendPositionAxis(item.fromPos.y, targetPos.y, p.cumFromScale.y, p.cumToScale.y, p.cumCurScale.y, w),
          blendPositionAxis(item.fromPos.z, targetPos.z, p.cumFromScale.z, p.cumToScale.z, p.cumCurScale.z, w),
        );
      } else {
        item.node.position.lerpVectors(item.fromPos, targetPos, w);
      }
    }
  }
}
