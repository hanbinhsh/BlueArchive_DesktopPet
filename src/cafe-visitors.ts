import * as T from 'three';
import { canTriggerVoice } from './audio-player';
import { SceneView } from './scene-view';
import { cell, type CafeApi, type CafeItem, type CafeLayout } from './cafe-layout';
import { bondRankFromPats } from './cafe-comfort';
import { createContactShadowMesh, isShadowCasterMesh, resolveCafeDaylight, resolveFieldLightingOverride } from './ba-lighting';
import { drawSpeechBubbleTexture, getCafeEmoteTexture, type CafeEmoteKind } from './cafe-emotes';
import {
  findFieldPath,
  getFieldStage,
  isWalkableOnFieldStage,
  nearestWalkablePoint,
  resolveFieldCollision,
  resolveFieldZoneForActor,
  type FieldInspectSpot,
  type FieldPropInteraction,
  type FieldStageSpec,
} from './field-stages';
import type { FurnitureCatalogItem, FurnitureParticipantVariant, Settings } from './shared';

const IDLE_LINES = [
  '老师，欢迎来到咖啡厅！',
  '这里真舒服呢 ♪',
  '要一起喝杯茶吗？',
  '今天的布置好喜欢 ✨',
  '稍微休息一下吧~',
  '咖啡的香气真好闻 ♡',
  '嗯哼~ 心情不错♪',
  '老师辛苦啦！',
];

const PAT_LINES = [
  '嘿嘿，谢谢老师！',
  '老师的手好温暖…',
  '呀！突然摸头什么的…♡',
  '最喜欢老师了 ♪',
  '再多摸一会儿也可以哦~',
  '感觉充满干劲了 ✨',
];

type VisitorState = 'idle' | 'walk' | 'wait-group' | 'interact' | 'pat' | 'greet' | 'inspect';

const STATIONARY_PROP_ACTORS = new Set(['npc_dr_npc_0002']);

export function resolveVisitorWalkAction(actionIds: Iterable<string>, actor = ''): string | null {
  if (STATIONARY_PROP_ACTORS.has(actor)) return null;
  let fallback: string | null = null;
  for (const id of actionIds) {
    if (id === 'walk') return 'walk';
    if (!fallback && /(?:^|_)(?:cafe_walk|move_ing|walk|run)(?:_|$)/i.test(id) && !/_end(?:_|$)/i.test(id)) {
      fallback = id;
    }
  }
  return fallback;
}

interface Visitor {
  actor: string;
  name: string;
  object: T.Group;
  view?: SceneView;
  state: VisitorState;
  timer: number;
  gx: number;
  gz: number;
  x: number;
  y: number;
  z: number;
  yaw: number;
  walkBlend: number;
  stuckTime: number;
  stuckX: number;
  stuckZ: number;
  path: Array<[number, number]>;
  worldPath: Array<[number, number]>;
  targetItemId?: string;
  pendingSpot?: FieldInspectSpot;
  bubble?: T.Sprite;
  bubbleTex?: T.CanvasTexture;
  bubbleOwnedTex?: boolean;
  bubbleBaseScale?: [number, number];
  bubbleAge: number;
  bubbleDuration: number;
  bubbleTimer: number;
  bubbleCooldown: number;
  bubbleKind?: string;
  bubbleFadingOut?: boolean;
  greetCooldown: number;
  hearts: Array<{ sprite: T.Sprite; age: number; vx: number; vy: number }>;
  loading: boolean;
  placed: boolean;
  shadow?: T.Mesh;
}

interface ActiveGroup {
  itemId: string;
  primaryActor: string;
  interaction: string;
  members: string[];
  phase: 'approaching' | 'swapping-in' | 'interacting' | 'swapping-out';
  timer: number;
  pendingPatActor?: string;
  fieldProp?: FieldPropInteraction;
  targetStand?: { x: number; z: number; yaw: number };
  seqStage?: 'start' | 'ing' | 'end';
  poseIndex?: number;
  poseLoop?: boolean;
  poseHeld?: boolean;
  manualHold?: boolean;
  pendingResume?: () => void;
}

export interface VisitorHost {
  api: CafeApi;
  camera: T.OrthographicCamera;
  settings: Settings;
  catalog: Map<string, FurnitureCatalogItem>;
  editor: boolean;
  audio?: (actor: string, clip: string) => Promise<ArrayBuffer | null>;
  blockedCells(): Set<string>;
  isRoomReady?(): boolean;
  itemWorldCenter(id: string): { x: number; z: number } | undefined;
  overrideFurniture(itemId: string, actor: string, interaction: string, loop?: boolean): void;
  clearFurnitureOverride(itemId: string): void;
  partClipFinished?(itemId: string): boolean;
  onPat?: (actor: string) => Promise<number>;
}

const cellKey = (gx: number, gz: number) => `${gx},${gz}`;

function makeHeartTexture(): T.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 64;
  canvas.height = 64;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = '#ff5c93';
  ctx.beginPath();
  ctx.moveTo(32, 54);
  ctx.bezierCurveTo(6, 36, 4, 16, 18, 12);
  ctx.bezierCurveTo(26, 10, 32, 18, 32, 22);
  ctx.bezierCurveTo(32, 18, 38, 10, 46, 12);
  ctx.bezierCurveTo(60, 16, 58, 36, 32, 54);
  ctx.fill();
  const tex = new T.CanvasTexture(canvas);
  tex.colorSpace = T.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

export class CafeVisitors {
  readonly group = new T.Group();
  readonly overlayGroup = new T.Group();
  private visitors = new Map<string, Visitor>();
  private layout?: CafeLayout;
  private groups = new Map<string, ActiveGroup>(); // itemId -> ActiveGroup
  private heartTex?: T.CanvasTexture;
  private disposed = false;
  private fieldKeys = { up: false, down: false, left: false, right: false };
  private fieldPoseCursor = new Map<string, number>();
  private globalTextBubbleCooldown = 0;
  private globalVoiceCooldown = 0;
  private lastFieldStageId = '';

  constructor(private host: VisitorHost) {}

  private activeFieldStage(): FieldStageSpec | undefined {
    return getFieldStage(this.layout?.fieldStage);
  }

  private isFieldManual(): boolean {
    return !!this.activeFieldStage() && this.layout?.mode === 'visit' && this.layout?.fieldControl === 'manual';
  }

  private controlledVisitor(): Visitor | undefined {
    const stage = this.activeFieldStage();
    if (!stage) return undefined;
    return this.visitors.get(stage.defaultActor) || [...this.visitors.values()][0];
  }

  setFieldKeys(keys: { up: boolean; down: boolean; left: boolean; right: boolean }) {
    this.fieldKeys = { ...keys };
  }

  private gridToWorld(gx: number, gz: number): [number, number] {
    const w = this.layout!.width, d = this.layout!.depth;
    return [(gx + 0.5 - w / 2) * cell, (gz + 0.5 - d / 2) * cell];
  }

  private worldToGrid(x: number, z: number): [number, number] {
    const w = this.layout!.width, d = this.layout!.depth;
    return [
      Math.max(0, Math.min(w - 1, Math.floor(x / cell + w / 2))),
      Math.max(0, Math.min(d - 1, Math.floor(z / cell + d / 2))),
    ];
  }

  private desiredActors(layout: CafeLayout): string[] {
    if (layout.mode !== 'visit') return [];
    const stage = getFieldStage(layout.fieldStage);
    const defaultCap = stage?.floorZones?.length ? 12 : 8;
    const maxCap = this.host.settings.cafeUnlimitedVisitors ? 200 : defaultCap;
    const chosen: string[] = [];
    for (const id of layout.visitors || []) {
      if (id && !chosen.includes(id) && chosen.length < maxCap) chosen.push(id);
    }
    return chosen;
  }

  sync(layout: CafeLayout) {
    this.layout = layout;
    const nextStageId = layout.fieldStage || '';
    const stageChanged = nextStageId !== this.lastFieldStageId;
    this.lastFieldStageId = nextStageId;
    if (stageChanged) {
      this.globalTextBubbleCooldown = 3.0;
      this.globalVoiceCooldown = 2.0;
      for (const [itemId] of [...this.groups]) this.forceReleaseGroup(itemId);
      for (const v of this.visitors.values()) {
        v.placed = false;
        v.state = 'idle';
        v.path = [];
        v.worldPath = [];
        v.targetItemId = undefined;
        v.pendingSpot = undefined;
        v.walkBlend = 0;
        v.timer = 1.5 + Math.random() * 2.5;
        this.clearBubble(v);
        v.view?.audio.stop();
        if (v.view) v.view.play('idle', this.visitorSettings(v.actor, undefined, false), true);
      }
    }
    const wanted = new Set(this.desiredActors(layout));
    for (const [actor, v] of [...this.visitors]) {
      if (!wanted.has(actor)) this.removeVisitor(actor, v);
    }
    // Release any active group whose furniture item was deleted from layout
    const itemIds = new Set(layout.items.map(i => i.id));
    for (const [itemId] of [...this.groups]) {
      if (!itemIds.has(itemId)) this.forceReleaseGroup(itemId);
    }
    const ready = this.host.isRoomReady ? this.host.isRoomReady() : true;
    const stage = this.activeFieldStage();
    const blocked = this.host.blockedCells();
    const spawnPool = !stage && ready ? this.mainWalkableCells(blocked) : [];
    const taken = new Set<string>();
    for (const v of this.visitors.values()) if (v.placed) taken.add(cellKey(v.gx, v.gz));
    // When switching from manual -> auto while holding an interaction, let normal timers resume.
    if (!this.isFieldManual()) {
      for (const grp of this.groups.values()) {
        if (grp.manualHold) {
          grp.manualHold = false;
          if (grp.phase === 'interacting' && grp.seqStage !== 'start' && grp.seqStage !== 'end') {
            grp.timer = Math.min(grp.timer, 8 + Math.random() * 6);
          }
        }
      }
    }
    let extraFieldIdx = 0;
    for (const actor of wanted) {
      if (this.visitors.has(actor)) continue;
      let spot: [number, number] = [Math.floor(layout.width / 2), Math.floor(layout.depth / 2)];
      let wx = 0, wy = 0, wz = 0, initYaw = (Math.random() - 0.5) * 1.4;
      if (stage) {
        const zInfo = resolveFieldZoneForActor(stage, actor);
        const zStage = zInfo.stage;
        wy = zInfo.y;
        if (actor === stage.defaultActor || (this.visitors.size === 0 && extraFieldIdx === 0 && wy === 0)) {
          const pt = nearestWalkablePoint(zStage, zStage.spawn.x, zStage.spawn.z);
          wx = pt.x; wz = pt.z; initYaw = zStage.spawn.yaw;
        } else {
          const angle = extraFieldIdx * 2.1 + 0.5;
          extraFieldIdx++;
          const pt = nearestWalkablePoint(zStage, zStage.spawn.x + Math.cos(angle) * 1.15, zStage.spawn.z + Math.sin(angle) * 0.95);
          wx = pt.x; wz = pt.z; initYaw = zStage.spawn.yaw + (Math.random() - 0.5) * 1.2;
        }
        spot = this.worldToGrid(wx, wz);
      } else {
        if (ready && spawnPool.length) {
          const distinct = spawnPool.filter(([x, z]) => !taken.has(cellKey(x, z)));
          const choices = distinct.length ? distinct : spawnPool;
          spot = choices[Math.floor(Math.random() * choices.length)];
          taken.add(cellKey(spot[0], spot[1]));
        }
        [wx, wz] = this.gridToWorld(spot[0], spot[1]);
      }
      const obj = new T.Group();
      obj.position.set(wx, wy, wz);
      obj.visible = ready;
      const shadow = createContactShadowMesh(0.28, 0.85);
      if (shadow) {
        shadow.visible = !!this.host.settings.shadows;
        obj.add(shadow);
      }
      this.group.add(obj);
      const visitor: Visitor = {
        actor,
        name: actor,
        object: obj,
        shadow,
        state: 'idle',
        timer: 1.5 + Math.random() * 3,
        gx: spot[0],
        gz: spot[1],
        x: wx,
        y: wy,
        z: wz,
        yaw: initYaw,
        walkBlend: 0,
        stuckTime: 0,
        stuckX: wx,
        stuckZ: wz,
        path: [],
        worldPath: [],
        bubbleAge: 0,
        bubbleDuration: 0,
        bubbleTimer: 0,
        bubbleCooldown: 5.5 + Math.random() * 10,
        greetCooldown: 5 + Math.random() * 7,
        hearts: [],
        loading: true,
        placed: ready,
      };
      this.visitors.set(actor, visitor);
      void this.loadVisitor(visitor);
    }
  }

  onRoomUpdated() {
    if (!this.layout || this.layout.mode !== 'visit') return;
    if (this.host.isRoomReady && !this.host.isRoomReady()) return;
    const stage = this.activeFieldStage();
    if (stage) {
      let extraIdx = 0;
      for (const v of this.visitors.values()) {
        const zInfo = resolveFieldZoneForActor(stage, v.actor);
        const zStage = zInfo.stage;
        v.y = zInfo.y;
        if (!v.placed) {
          let pt: { x: number; z: number };
          if (v.actor === stage.defaultActor) {
            pt = nearestWalkablePoint(zStage, zStage.spawn.x, zStage.spawn.z);
            v.yaw = zStage.spawn.yaw;
          } else {
            const angle = extraIdx * 2.1 + 0.5;
            extraIdx++;
            pt = nearestWalkablePoint(zStage, zStage.spawn.x + Math.cos(angle) * 1.15, zStage.spawn.z + Math.sin(angle) * 0.95);
            v.yaw = zStage.spawn.yaw + (Math.random() - 0.5) * 1.2;
          }
          v.x = pt.x; v.z = pt.z;
          [v.gx, v.gz] = this.worldToGrid(v.x, v.z);
          v.object.position.set(v.x, v.y, v.z);
          v.object.rotation.y = v.yaw;
          v.placed = true;
          if (v.state !== 'interact') v.object.visible = true;
        } else if (v.state !== 'interact' && !isWalkableOnFieldStage(zStage, v.x, v.z, 0.16)) {
          const pt = nearestWalkablePoint(zStage, v.x, v.z);
          v.x = pt.x; v.z = pt.z;
          [v.gx, v.gz] = this.worldToGrid(v.x, v.z);
          v.object.position.set(v.x, v.y, v.z);
        } else {
          v.object.position.y = v.y;
        }
      }
      return;
    }
    const blocked = this.host.blockedCells();
    const walkable = this.mainWalkableCells(blocked);
    const walkableSet = new Set(walkable.map(([x, z]) => cellKey(x, z)));
    const taken = new Set<string>();
    for (const v of this.visitors.values()) {
      if (v.placed && !blocked.has(cellKey(v.gx, v.gz)) && (!walkableSet.size || walkableSet.has(cellKey(v.gx, v.gz)))) {
        taken.add(cellKey(v.gx, v.gz));
      }
    }
    for (const v of this.visitors.values()) {
      if (!v.placed) {
        const distinct = walkable.filter(([x, z]) => !taken.has(cellKey(x, z)));
        const choices = distinct.length ? distinct : walkable;
        if (choices.length) {
          const spot = choices[Math.floor(Math.random() * choices.length)];
          this.teleportVisitor(v, spot[0], spot[1]);
          taken.add(cellKey(spot[0], spot[1]));
        }
        v.placed = true;
        if (v.state !== 'interact') v.object.visible = true;
      } else if (v.state !== 'interact') {
        this.ensureSafeCell(v, blocked, walkable, walkableSet, taken);
      }
    }
  }

  /** Called synchronously by CafeScene on the exact frame a furniture finishes its atomic swap. */
  onPartSwapped(itemId: string) {
    const grp = this.groups.get(itemId);
    if (!grp) return;
    if (grp.phase === 'swapping-in') {
      grp.phase = 'interacting';
      if (grp.fieldProp?.sequence && grp.seqStage === 'start') {
        grp.timer = 24; // Safety ceiling; advances immediately when Start clip finishes
      } else if (grp.poseLoop === false) {
        grp.poseHeld = false;
        grp.timer = grp.manualHold ? 1e9 : 24; // Play full Hold clip once, then hold final pose
      } else {
        grp.timer = grp.manualHold ? 1e9 : (12 + Math.random() * 10);
      }
      for (const actor of grp.members) {
        const mv = this.visitors.get(actor);
        if (!mv) continue;
        mv.state = 'interact';
        mv.path = [];
        mv.worldPath = [];
        mv.object.visible = false;
        this.fadeOutBubble(mv, 0.22);
      }
    } else if (grp.phase === 'swapping-out') {
      this.finishSwapOut(grp);
    }
  }

  private finishSwapOut(grp: ActiveGroup) {
    if (this.groups.get(grp.itemId) !== grp) return;
    this.groups.delete(grp.itemId);
    const stage = this.activeFieldStage();
    const blocked = this.host.blockedCells();
    for (const actor of grp.members) {
      const mv = this.visitors.get(actor);
      if (!mv) continue;
      mv.targetItemId = undefined;
      mv.path = [];
      mv.worldPath = [];
      mv.state = 'idle';
      mv.timer = 2.5 + Math.random() * 3.5;
      mv.object.visible = mv.placed;
      if (stage && grp.fieldProp) {
        const pt = nearestWalkablePoint(stage, grp.fieldProp.stand.x, grp.fieldProp.stand.z);
        mv.x = pt.x; mv.z = pt.z;
        mv.yaw = grp.fieldProp.exitYaw ?? grp.fieldProp.stand.yaw;
        [mv.gx, mv.gz] = this.worldToGrid(mv.x, mv.z);
        mv.object.position.set(mv.x, mv.y, mv.z);
        mv.object.rotation.y = mv.yaw;
      } else if (mv.placed && !stage) {
        this.ensureSafeCell(mv, blocked);
      }
      if (mv.view) mv.view.play('idle', this.visitorSettings(mv.actor), true);
    }
    if (grp.pendingPatActor) {
      void this.runPat(grp.pendingPatActor);
    } else if (grp.pendingResume) {
      const fn = grp.pendingResume;
      grp.pendingResume = undefined;
      fn();
    }
  }

  private cancelApproachingGroup(itemId: string) {
    const grp = this.groups.get(itemId);
    if (!grp || grp.phase !== 'approaching') return;
    this.groups.delete(itemId);
    for (const actor of grp.members) {
      const mv = this.visitors.get(actor);
      if (!mv) continue;
      mv.targetItemId = undefined;
      mv.path = [];
      mv.worldPath = [];
      if (mv.state === 'walk' || mv.state === 'wait-group') {
        mv.state = 'idle';
        mv.timer = 1.0 + Math.random() * 2.0;
        if (mv.view) mv.view.play('idle', this.visitorSettings(mv.actor), true);
      }
    }
  }

  private beginSwapOut(itemId: string, pendingPatActor?: string, pendingResume?: () => void) {
    const grp = this.groups.get(itemId);
    if (!grp) return;
    if (grp.phase === 'approaching') {
      this.cancelApproachingGroup(itemId);
      if (pendingPatActor) void this.runPat(pendingPatActor);
      else if (pendingResume) pendingResume();
      return;
    }
    if (pendingPatActor) grp.pendingPatActor = pendingPatActor;
    if (pendingResume) grp.pendingResume = pendingResume;
    // For official 3-stage Field props (e.g. Windowsofa start -> ing -> end), play the End clip before standing up!
    if (grp.phase === 'interacting' && grp.fieldProp?.sequence && grp.seqStage !== 'end') {
      grp.seqStage = 'end';
      grp.interaction = grp.fieldProp.sequence.end;
      grp.manualHold = false;
      grp.timer = 20; // Safety ceiling; finishes immediately when End clip finishes
      this.host.overrideFurniture(itemId, grp.primaryActor, grp.fieldProp.sequence.end, false);
      return;
    }
    if (grp.phase === 'swapping-out') return;
    grp.phase = 'swapping-out';
    grp.timer = pendingPatActor ? 0.35 : 3.0;
    this.host.clearFurnitureOverride(itemId);
  }

  private forceReleaseGroup(itemId: string) {
    const grp = this.groups.get(itemId);
    if (!grp) return;
    const hadOverride = grp.phase !== 'approaching';
    this.groups.delete(itemId);
    if (hadOverride) this.host.clearFurnitureOverride(itemId);
    const blocked = this.host.blockedCells();
    for (const actor of grp.members) {
      const mv = this.visitors.get(actor);
      if (!mv) continue;
      mv.targetItemId = undefined;
      mv.path = [];
      mv.state = 'idle';
      mv.timer = 2.0 + Math.random() * 2.5;
      mv.object.visible = mv.placed;
      if (mv.placed) this.ensureSafeCell(mv, blocked);
      if (mv.view) mv.view.play('idle', this.visitorSettings(mv.actor), true);
    }
  }

  private teleportVisitor(v: Visitor, gx: number, gz: number) {
    const [wx, wz] = this.gridToWorld(gx, gz);
    v.gx = gx;
    v.gz = gz;
    v.x = wx;
    v.z = wz;
    v.object.position.set(wx, 0, wz);
    v.path = [];
  }

  private ensureSafeCell(
    v: Visitor,
    blocked: Set<string>,
    walkable?: Array<[number, number]>,
    walkableSet?: Set<string>,
    taken?: Set<string>,
  ) {
    const key = cellKey(v.gx, v.gz);
    const inBlocked = blocked.has(key);
    const isolated = !!walkableSet && walkableSet.size > 0 && !walkableSet.has(key);
    if (!inBlocked && !isolated) return;
    const pool = walkable ?? this.mainWalkableCells(blocked);
    if (!pool.length) return;
    let best: [number, number] | undefined;
    let bestScore = Infinity;
    for (const [cx, cz] of pool) {
      const penalty = taken?.has(cellKey(cx, cz)) ? 2.5 : 0;
      const score = Math.hypot(cx - v.gx, cz - v.gz) + penalty;
      if (score < bestScore) {
        bestScore = score;
        best = [cx, cz];
      }
    }
    if (!best) return;
    this.teleportVisitor(v, best[0], best[1]);
    taken?.add(cellKey(best[0], best[1]));
    if (v.targetItemId) {
      const grp = this.groups.get(v.targetItemId);
      if (grp?.phase === 'approaching') this.cancelApproachingGroup(grp.itemId);
    }
    if (v.state === 'walk' || v.state === 'wait-group') {
      v.state = 'idle';
      v.timer = 0.8 + Math.random() * 1.5;
      if (v.view) v.view.play('idle', this.visitorSettings(v.actor), true);
    }
  }

  private visitorSettings(actor: string, walkPlayback?: number, allowVoice = true): Settings {
    return {
      ...this.host.settings,
      character: actor,
      eyeFollow: false,
      soundEnabled: !this.host.editor && this.host.settings.soundEnabled,
      ...(allowVoice ? {} : { voiceVolume: 0 }),
      ...(walkPlayback !== undefined ? { playbackSpeed: walkPlayback, speedOverrides: {} } : {}),
    };
  }

  private walkActionFor(v: Visitor): string | null {
    if (!v.view) return null;
    return resolveVisitorWalkAction(v.view.actions.keys(), v.actor);
  }

  private playWalkAnim(v: Visitor, settings: Settings) {
    const act = this.walkActionFor(v);
    if (act && v.view) v.view.play(act, settings, true);
  }

  private resetStuckTracker(v: Visitor) {
    v.stuckTime = 0;
    v.stuckX = v.x;
    v.stuckZ = v.z;
  }

  private abortBlockedWalk(v: Visitor, viewSettings: Settings) {
    if (v.targetItemId) {
      const grp = this.groups.get(v.targetItemId);
      if (grp?.phase === 'approaching') this.cancelApproachingGroup(grp.itemId);
    }
    v.targetItemId = undefined;
    v.pendingSpot = undefined;
    v.path = [];
    v.worldPath = [];
    v.walkBlend = 0;
    this.resetStuckTracker(v);
    v.state = 'idle';
    v.timer = 0.7 + Math.random() * 1.4;
    v.view?.play('idle', viewSettings, true);
  }

  private hasActiveVoice(): boolean {
    for (const v of this.visitors.values()) {
      if (v.view?.audio.diagnostics().voicePlaying) return true;
    }
    return false;
  }

  private stopOtherVoices(except?: Visitor) {
    for (const v of this.visitors.values()) {
      if (v !== except) v.view?.audio.stop();
    }
  }

  private activeEmoteCount(): number {
    let count = 0;
    for (const v of this.visitors.values()) {
      if (v.bubble && v.bubbleKind?.startsWith('emote:') && !v.bubbleFadingOut) count++;
    }
    return count;
  }

  private async loadVisitor(v: Visitor) {
    try {
      const payload = await this.host.api.cafeAsset({ character: v.actor });
      if (this.disposed || this.visitors.get(v.actor) !== v) return;
      const settings = this.visitorSettings(v.actor, undefined, false);
      const view = await SceneView.create(
        payload,
        settings,
        this.host.audio ? (clip => this.host.audio!(v.actor, clip)) : undefined,
        this.host.camera,
      );
      if (this.disposed || this.visitors.get(v.actor) !== v) {
        view.dispose();
        return;
      }
      v.view = view;
      v.name = payload.character.name;
      v.loading = false;
      view.root.removeFromParent();
      view.root.position.set(0, 0, 0);
      view.root.rotation.set(0, payload.character.yaw || 0, 0);
      view.root.scale.setScalar(1);
      view.root.traverse(o => {
        const mesh = o as T.Mesh;
        if (mesh.isMesh && isShadowCasterMesh(mesh)) mesh.castShadow = true;
      });
      v.object.add(view.root);
      v.object.rotation.y = v.yaw;
      view.play('idle', settings, true);
    } catch {
      v.loading = false;
    }
  }

  private mainWalkableCells(blocked: Set<string>): Array<[number, number]> {
    if (!this.layout) return [];
    const W = this.layout.width, D = this.layout.depth;
    const seen = new Set<string>();
    let largest: Array<[number, number]> = [];
    const dirs: Array<[number, number]> = [[1, 0], [-1, 0], [0, 1], [0, -1]];
    for (let x = 0; x < W; x++) {
      for (let z = 0; z < D; z++) {
        const k = cellKey(x, z);
        if (blocked.has(k) || seen.has(k)) continue;
        const comp: Array<[number, number]> = [];
        const q: Array<[number, number]> = [[x, z]];
        seen.add(k);
        while (q.length) {
          const [cx, cz] = q.shift()!;
          comp.push([cx, cz]);
          for (const [dx, dz] of dirs) {
            const nx = cx + dx, nz = cz + dz;
            if (nx < 0 || nz < 0 || nx >= W || nz >= D) continue;
            const nk = cellKey(nx, nz);
            if (blocked.has(nk) || seen.has(nk)) continue;
            seen.add(nk);
            q.push([nx, nz]);
          }
        }
        if (comp.length > largest.length) largest = comp;
      }
    }
    return largest;
  }

  private reachableFrom(start: [number, number], blocked: Set<string>): Array<[number, number]> {
    if (!this.layout) return [];
    const W = this.layout.width, D = this.layout.depth;
    const sk = cellKey(start[0], start[1]);
    if (blocked.has(sk)) return [];
    const seen = new Set<string>([sk]);
    const out: Array<[number, number]> = [];
    const q: Array<[number, number]> = [start];
    const dirs: Array<[number, number]> = [[1, 0], [-1, 0], [0, 1], [0, -1]];
    while (q.length) {
      const [cx, cz] = q.shift()!;
      out.push([cx, cz]);
      for (const [dx, dz] of dirs) {
        const nx = cx + dx, nz = cz + dz;
        if (nx < 0 || nz < 0 || nx >= W || nz >= D) continue;
        const nk = cellKey(nx, nz);
        if (blocked.has(nk) || seen.has(nk)) continue;
        seen.add(nk);
        q.push([nx, nz]);
      }
    }
    return out;
  }

  private findPath(start: [number, number], goal: [number, number], blocked: Set<string>): Array<[number, number]> {
    if (!this.layout) return [];
    const W = this.layout.width, D = this.layout.depth;
    if (start[0] === goal[0] && start[1] === goal[1]) return [];
    if (blocked.has(cellKey(goal[0], goal[1]))) return [];
    const gScore = new Map<string, number>();
    const cameFrom = new Map<string, string>();
    const open: Array<{ x: number; z: number; f: number }> = [{ x: start[0], z: start[1], f: 0 }];
    const sk = cellKey(start[0], start[1]);
    gScore.set(sk, 0);
    const dirs: Array<[number, number, number]> = [
      [1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1],
      [1, 1, 1.414], [1, -1, 1.414], [-1, 1, 1.414], [-1, -1, 1.414],
    ];
    let iter = 0;
    while (open.length && iter++ < 1600) {
      let bestIdx = 0;
      for (let i = 1; i < open.length; i++) if (open[i].f < open[bestIdx].f) bestIdx = i;
      const cur = open.splice(bestIdx, 1)[0];
      const ck = cellKey(cur.x, cur.z);
      if (cur.x === goal[0] && cur.z === goal[1]) {
        const path: Array<[number, number]> = [];
        let k: string | undefined = ck;
        while (k && k !== sk) {
          const [px, pz] = k.split(',').map(Number);
          path.push([px, pz]);
          k = cameFrom.get(k);
        }
        return path.reverse();
      }
      const cg = gScore.get(ck) ?? Infinity;
      for (const [dx, dz, cost] of dirs) {
        const nx = cur.x + dx, nz = cur.z + dz;
        if (nx < 0 || nz < 0 || nx >= W || nz >= D) continue;
        const nk = cellKey(nx, nz);
        if (blocked.has(nk)) continue;
        if (dx !== 0 && dz !== 0 && (blocked.has(cellKey(cur.x + dx, cur.z)) || blocked.has(cellKey(cur.x, cur.z + dz)))) continue;
        const ng = cg + cost;
        if (ng < (gScore.get(nk) ?? Infinity)) {
          gScore.set(nk, ng);
          cameFrom.set(nk, ck);
          open.push({ x: nx, z: nz, f: ng + Math.hypot(goal[0] - nx, goal[1] - nz) });
        }
      }
    }
    return [];
  }

  private eligibleVariantsFor(
    entry: FurnitureCatalogItem,
    initiator: string,
  ): Array<{ variant: FurnitureParticipantVariant; members: string[]; primary: { characterId: string; furnitureId: string }; partySize: number }> {
    const out: Array<{ variant: FurnitureParticipantVariant; members: string[]; primary: { characterId: string; furnitureId: string }; partySize: number }> = [];
    for (const variant of entry.variants) {
      const selfPart = variant.participants.find(pt => pt.characterId === initiator);
      if (!selfPart) continue;
      const partySize = Math.max(1, variant.partySize || variant.participants.length || 1);
      if (!variant.multi && partySize <= 1) {
        out.push({ variant, members: [initiator], primary: selfPart, partySize: 1 });
        continue;
      }
      // Official BA rule: N-person interactions ONLY trigger when all N distinct participants are
      // currently visiting the room and free to join — never summon absent clones.
      const members = [...new Set(variant.participants.map(pt => pt.characterId))];
      if (members.length < partySize) continue;
      const allAvailable = members.every(actor => {
        const mv = this.visitors.get(actor);
        return !!mv && mv.placed && !!mv.view && (mv.state === 'idle' || mv.state === 'walk') && !mv.targetItemId;
      });
      if (!allAvailable) continue;
      out.push({ variant, members, primary: selfPart, partySize });
    }
    return out;
  }

  private tryStartFurnitureGroup(v: Visitor, blocked: Set<string>): boolean {
    if (!this.layout) return false;
    const candidates: Array<{ item: CafeItem; entry: FurnitureCatalogItem }> = [];
    for (const item of this.layout.items) {
      if ((this.layout.open && item.mount !== 'floor') || this.groups.has(item.id)) continue;
      const entry = this.host.catalog.get(item.base);
      if (!entry?.variants.length) continue;
      if (entry.variants.some(vr => vr.participants.some(pt => pt.characterId === v.actor))) {
        candidates.push({ item, entry });
      }
    }
    if (!candidates.length) return false;
    for (let i = candidates.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [candidates[i], candidates[j]] = [candidates[j], candidates[i]];
    }

    for (const { item, entry } of candidates) {
      const center = this.host.itemWorldCenter(item.id);
      if (!center) continue;
      const eligible = this.eligibleVariantsFor(entry, v.actor);
      if (!eligible.length) continue;

      // Pick uniformly among distinct eligible party sizes (e.g. 50% solo / 50% duo when both are eligible)
      const bySize = new Map<number, typeof eligible>();
      for (const e of eligible) {
        const bucket = bySize.get(e.partySize) || [];
        bucket.push(e);
        bySize.set(e.partySize, bucket);
      }
      const sizes = [...bySize.keys()];
      // Shuffle sizes so if one group fails pathfinding we can still fall back cleanly
      for (let i = sizes.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [sizes[i], sizes[j]] = [sizes[j], sizes[i]];
      }

      const [fx, fz] = this.worldToGrid(center.x, center.z);
      for (const size of sizes) {
        const bucket = bySize.get(size)!;
        const pick = bucket[Math.floor(Math.random() * bucket.length)];
        const usedApproaches = new Set<string>();
        const memberPlans: Array<{ visitor: Visitor; path: Array<[number, number]> }> = [];
        let ok = true;
        for (const actor of pick.members) {
          const mv = this.visitors.get(actor);
          if (!mv) { ok = false; break; }
          const reachable = this.reachableFrom([mv.gx, mv.gz], blocked);
          if (!reachable.length) { ok = false; break; }
          const ranked = reachable
            .map(([cx, cz]) => ({ cell: [cx, cz] as [number, number], dist: Math.hypot(cx - fx, cz - fz) + (usedApproaches.has(cellKey(cx, cz)) ? 1.5 : 0) }))
            .sort((a, b) => a.dist - b.dist);
          let planned: Array<[number, number]> | undefined;
          for (const opt of ranked.slice(0, 8)) {
            const [ax, az] = opt.cell;
            if (mv.gx === ax && mv.gz === az) {
              usedApproaches.add(cellKey(ax, az));
              planned = [];
              break;
            }
            const path = this.findPath([mv.gx, mv.gz], opt.cell, blocked);
            if (path.length) {
              if (!this.walkActionFor(mv)) { ok = false; break; }
              usedApproaches.add(cellKey(ax, az));
              planned = path;
              break;
            }
          }
          if (!planned) { ok = false; break; }
          memberPlans.push({ visitor: mv, path: planned });
        }
        if (!ok) continue;

        const walkMult = Math.max(0.4, Math.min(2.5, this.host.settings.cafeWalkSpeed || 1));
        const grp: ActiveGroup = {
          itemId: item.id,
          primaryActor: pick.primary.characterId,
          interaction: pick.primary.furnitureId,
          members: pick.members,
          phase: 'approaching',
          timer: Math.max(18, Math.round(28 / walkMult)),
        };
        this.groups.set(item.id, grp);
        const allImmediate = memberPlans.every(p => p.path.length === 0);
        for (const { visitor: mv, path } of memberPlans) {
          mv.targetItemId = item.id;
          mv.path = path;
          mv.walkBlend = 0;
          this.resetStuckTracker(mv);
          const ms = this.visitorSettings(mv.actor);
          if (path.length) {
            mv.state = 'walk';
            this.playWalkAnim(mv, ms);
          } else {
            mv.state = 'wait-group';
            mv.view?.play('idle', ms, true);
          }
          // Official BA Cafe detail: pop '!' emote when spotting an interactive furniture
          // Skip when all members are already at the furniture and swapping in immediately.
          if (!allImmediate) this.showEmote(mv, 'exclamation', 2.2);
        }
        this.checkGroupArrival(grp);
        return true;
      }
    }
    return false;
  }

  private checkGroupArrival(grp: ActiveGroup) {
    if (grp.phase !== 'approaching') return;
    const allArrived = grp.members.every(actor => {
      const mv = this.visitors.get(actor);
      return !!mv && mv.state === 'wait-group' && mv.targetItemId === grp.itemId;
    });
    if (!allArrived) return;
    // Start atomic swap-in: keep visitors visible until CafeScene calls onPartSwapped(itemId).
    if (grp.fieldProp) {
      const standYaw = grp.targetStand?.yaw ?? grp.fieldProp.stand.yaw;
      for (const actor of grp.members) {
        const mv = this.visitors.get(actor);
        if (mv) {
          mv.yaw = standYaw;
          mv.object.rotation.y = mv.yaw;
        }
      }
    }
    grp.phase = 'swapping-in';
    grp.timer = 4.0;
    const loop = grp.fieldProp?.sequence ? grp.seqStage === 'ing' : (grp.poseLoop ?? true);
    this.host.overrideFurniture(grp.itemId, grp.primaryActor, grp.interaction, loop);
  }

  private clearBubble(v: Visitor) {
    if (!v.bubble) return;
    v.bubble.removeFromParent();
    (v.bubble.material as T.SpriteMaterial).dispose();
    if (v.bubbleOwnedTex) v.bubbleTex?.dispose();
    v.bubble = undefined;
    v.bubbleTex = undefined;
    v.bubbleOwnedTex = false;
    v.bubbleBaseScale = undefined;
    v.bubbleKind = undefined;
    v.bubbleFadingOut = false;
    v.bubbleTimer = 0;
    v.bubbleAge = 0;
    v.bubbleDuration = 0;
  }

  private fadeOutBubble(v: Visitor, fadeSec = 0.22) {
    if (!v.bubble) return;
    v.bubbleFadingOut = true;
    v.bubbleTimer = Math.min(Math.max(0.01, v.bubbleTimer), fadeSec);
    v.bubbleDuration = Math.max(v.bubbleDuration, fadeSec);
  }

  private hasActiveTextBubble(): boolean {
    for (const v of this.visitors.values()) {
      if (v.bubble && v.bubbleKind === 'text' && !v.bubbleFadingOut) return true;
    }
    return false;
  }

  private showEmote(v: Visitor, kind: CafeEmoteKind, duration = 2.8) {
    if (!v.object.visible || v.state === 'interact') return;
    this.clearBubble(v);
    const tex = getCafeEmoteTexture(kind);
    const mat = new T.SpriteMaterial({ map: tex, transparent: true, depthTest: false, depthWrite: false });
    const sprite = new T.Sprite(mat);
    const baseW = 0.78, baseH = 0.72;
    sprite.scale.set(baseW * 0.25, baseH * 0.25, 1);
    sprite.position.set(v.x, v.y + 1.48, v.z);
    sprite.renderOrder = 9500;
    sprite.userData.BA_auxiliary = true;
    this.overlayGroup.add(sprite);
    v.bubble = sprite;
    v.bubbleTex = tex;
    v.bubbleOwnedTex = false;
    v.bubbleBaseScale = [baseW, baseH];
    v.bubbleFadingOut = false;
    v.bubbleAge = 0;
    v.bubbleDuration = duration;
    v.bubbleTimer = duration;
    v.bubbleKind = 'emote:' + kind;
  }

  private showBubble(v: Visitor, text: string, duration = 3.6, accent: 'blue' | 'pink' | 'gold' = 'blue') {
    for (const other of this.visitors.values()) {
      if (other !== v && other.bubble && other.bubbleKind === 'text' && !other.bubbleFadingOut) {
        this.fadeOutBubble(other, 0.15);
      }
    }
    this.clearBubble(v);
    const tex = drawSpeechBubbleTexture(text, accent);
    const mat = new T.SpriteMaterial({ map: tex, transparent: true, depthTest: false, depthWrite: false });
    const sprite = new T.Sprite(mat);
    const img = tex.image as { width?: number; height?: number } | undefined;
    const cw = img?.width || 512;
    const ch = img?.height || 134;
    const baseH = ch > 155 ? 0.66 : 0.50;
    const baseW = baseH * (cw / ch);
    sprite.scale.set(baseW * 0.25, baseH * 0.25, 1);
    sprite.position.set(v.x, v.y + 1.55, v.z);
    sprite.renderOrder = 9500;
    sprite.userData.BA_auxiliary = true;
    this.overlayGroup.add(sprite);
    v.bubble = sprite;
    v.bubbleTex = tex;
    v.bubbleOwnedTex = true;
    v.bubbleBaseScale = [baseW, baseH];
    v.bubbleFadingOut = false;
    v.bubbleAge = 0;
    v.bubbleDuration = duration;
    v.bubbleTimer = duration;
    v.bubbleKind = 'text';
    this.globalTextBubbleCooldown = Math.max(this.globalTextBubbleCooldown, 8.5 + Math.random() * 5.5);
  }

  welcomeVisitor(actor: string) {
    const v = this.visitors.get(actor);
    if (v && v.object.visible) {
      this.showEmote(v, 'happy', 3.4);
      this.spawnHearts(v);
    }
  }

  private spawnHearts(v: Visitor) {
    this.heartTex ??= makeHeartTexture();
    for (let i = 0; i < 4; i++) {
      const mat = new T.SpriteMaterial({ map: this.heartTex, transparent: true, depthTest: false, depthWrite: false });
      const sprite = new T.Sprite(mat);
      sprite.scale.setScalar(0.24 + Math.random() * 0.1);
      sprite.position.set(v.x + (Math.random() - 0.5) * 0.45, v.y + 1.05 + Math.random() * 0.2, v.z + (Math.random() - 0.5) * 0.35);
      sprite.renderOrder = 9600;
      sprite.userData.BA_auxiliary = true;
      this.overlayGroup.add(sprite);
      v.hearts.push({ sprite, age: 0, vx: (Math.random() - 0.5) * 0.25, vy: 0.55 + Math.random() * 0.35 });
    }
  }

  private async runPat(actor: string) {
    const v = this.visitors.get(actor);
    if (!v) return;
    v.path = [];
    v.state = 'pat';
    v.timer = 2.6;
    const dir = new T.Vector3();
    this.host.camera.getWorldDirection(dir);
    v.yaw = Math.atan2(-dir.x, -dir.z);
    v.object.rotation.y = v.yaw;
    if (v.view) {
      const allowVoice = canTriggerVoice(this.host.settings.voiceMinInterval);
      if (allowVoice) {
        this.stopOtherVoices(v);
        this.globalVoiceCooldown = Math.max(this.globalVoiceCooldown, 5.0, this.host.settings.voiceMinInterval || 0);
      }
      const s = this.visitorSettings(v.actor, undefined, allowVoice);
      const clip = v.view.actions.has('interact') ? 'interact' : 'idle';
      v.view.play(clip, s, false, 1);
    }
    this.spawnHearts(v);
    const line = PAT_LINES[Math.floor(Math.random() * PAT_LINES.length)];
    let bond = 0;
    try { if (this.host.onPat) bond = await this.host.onPat(actor); } catch { /* ignore */ }
    if (this.visitors.get(actor) !== v || (v.state as VisitorState) === 'interact' || !v.object.visible) return;
    const prevRank = bondRankFromPats(Math.max(0, bond - 1));
    const nextRank = bondRankFromPats(bond);
    if (bond > 0 && nextRank.level > prevRank.level) {
      this.showBubble(v, `★ 羁绊 Lv.${nextRank.level}！${line}`, 4.2, 'gold');
    } else if (bond > 0) {
      this.showBubble(v, `♥Lv.${nextRank.level} ${line}`, 3.8, 'pink');
    } else {
      this.showEmote(v, 'heart', 3.0);
    }
  }

  async pat(actor: string) {
    const v = this.visitors.get(actor);
    if (!v) return;
    if (this.host.settings.clickSfx && v.view) {
      v.view.audio.playOneShot('UI_Bubble.ogg', this.host.settings);
    }
    if (v.targetItemId && this.groups.has(v.targetItemId)) {
      this.beginSwapOut(v.targetItemId, actor);
      return;
    }
    await this.runPat(actor);
  }

  async patFurniture(itemId: string) {
    const grp = this.groups.get(itemId);
    if (!grp || !grp.members.length) return;
    const actor = grp.members[Math.floor(Math.random() * grp.members.length)];
    const v = this.visitors.get(actor);
    if (this.host.settings.clickSfx && v?.view) {
      v.view.audio.playOneShot('UI_Bubble.ogg', this.host.settings);
    }
    this.beginSwapOut(itemId, actor);
  }

  /** Field Exploration Manual Control: walk controlled character to (x, z) on the NavMesh. */
  fieldMoveTo(x: number, z: number): { x: number; z: number } | undefined {
    const stage = this.activeFieldStage();
    const v = this.controlledVisitor();
    if (!stage || !v || !v.placed || !v.view) return undefined;
    const zStage = resolveFieldZoneForActor(stage, v.actor).stage;
    const dest = nearestWalkablePoint(zStage, x, z);
    if (v.targetItemId && this.groups.has(v.targetItemId)) {
      const grp = this.groups.get(v.targetItemId)!;
      if (grp.phase === 'interacting' || grp.phase === 'swapping-in') {
        this.beginSwapOut(grp.itemId, undefined, () => { this.fieldMoveTo(dest.x, dest.z); });
        return dest;
      }
      this.cancelApproachingGroup(grp.itemId);
    }
    v.pendingSpot = undefined;
    v.targetItemId = undefined;
    v.path = [];
    const path = findFieldPath(zStage, v.x, v.z, dest.x, dest.z);
    if (!path.length) return dest;
    v.worldPath = path;
    v.walkBlend = 0;
    this.resetStuckTracker(v);
    v.state = 'walk';
    const walkMult = Math.max(0.4, Math.min(2.5, this.host.settings.cafeWalkSpeed || 1));
    this.playWalkAnim(v, this.visitorSettings(v.actor, walkMult * 1.15));
    return dest;
  }

  /** Field Exploration: walk to & interact with a Field prop (Bed / Windowsofa / VendingMachine / Bench / Cat) with official 3-stage / multi-pose behavior. */
  fieldInteractItem(itemId: string, manual = true, actorOverride?: Visitor): boolean {
    const stage = this.activeFieldStage();
    const v = actorOverride || this.controlledVisitor();
    if (!stage || !v || !v.placed || !v.view || !this.layout) return false;
    const item = this.layout.items.find(i => i.id === itemId);
    if (!item) return false;
    const prop = stage.propInteractions.find(p => p.base === item.base && p.actor === v.actor);
    if (!prop) return false;

    // Clicking the prop while already interacting with it:
    const existing = this.groups.get(itemId);
    if (existing && existing.members.includes(v.actor)) {
      if (existing.phase === 'interacting' && prop.poses && prop.poses.length > 1) {
        // Cycle official Bed pose in-place respecting each pose's official PlayableDirector wrapMode (Loop vs Hold)!
        const nextIdx = ((existing.poseIndex ?? 0) + 1) % prop.poses.length;
        const pose = prop.poses[nextIdx];
        existing.poseIndex = nextIdx;
        existing.poseLoop = pose.loop;
        existing.poseHeld = false;
        existing.interaction = pose.id;
        existing.timer = existing.manualHold ? 1e9 : (pose.loop ? 12 + Math.random() * 10 : 24);
        this.fieldPoseCursor.set(item.base, nextIdx);
        this.host.overrideFurniture(itemId, v.actor, pose.id, pose.loop);
        this.showBubble(v, `切换姿势 · ${pose.label}`, 2.2, 'blue');
        return true;
      }
      // For Windowsofa (or exit click): play End clip & stand up
      this.beginSwapOut(itemId);
      return true;
    }

    // If interacting with a DIFFERENT prop, cleanly exit it first then walk to this prop
    if (v.targetItemId && v.targetItemId !== itemId && this.groups.has(v.targetItemId)) {
      const old = this.groups.get(v.targetItemId)!;
      if (old.phase === 'interacting' || old.phase === 'swapping-in') {
        this.beginSwapOut(old.itemId, undefined, () => { this.fieldInteractItem(itemId, manual, v); });
        return true;
      }
      this.cancelApproachingGroup(old.itemId);
    }

    v.pendingSpot = undefined;
    v.path = [];

    let interaction = '';
    let seqStage: ActiveGroup['seqStage'];
    let poseIndex: number | undefined;
    let poseLoop: boolean | undefined;
    let targetStand = prop.stand;
    if (prop.sequence) {
      interaction = prop.sequence.start;
      seqStage = 'start';
    } else if (prop.poses?.length) {
      poseIndex = manual
        ? ((this.fieldPoseCursor.get(item.base) ?? -1) + 1) % prop.poses.length
        : Math.floor(Math.random() * prop.poses.length);
      this.fieldPoseCursor.set(item.base, poseIndex);
      interaction = prop.poses[poseIndex].id;
      poseLoop = prop.poses[poseIndex].loop;
      if (prop.poses[poseIndex].stand) targetStand = prop.poses[poseIndex].stand!;
    } else {
      return false;
    }

    const zStage = resolveFieldZoneForActor(stage, v.actor).stage;
    const stand = nearestWalkablePoint(zStage, targetStand.x, targetStand.z);
    const wpath = Math.hypot(stand.x - v.x, stand.z - v.z) > 0.14
      ? findFieldPath(zStage, v.x, v.z, stand.x, stand.z)
      : [];

    const walkMult = Math.max(0.4, Math.min(2.5, this.host.settings.cafeWalkSpeed || 1));
    const grp: ActiveGroup = {
      itemId,
      primaryActor: v.actor,
      interaction,
      members: [v.actor],
      phase: 'approaching',
      timer: Math.max(18, Math.round(28 / walkMult)),
      fieldProp: prop,
      targetStand,
      seqStage,
      poseIndex,
      poseLoop,
      manualHold: manual,
    };
    this.groups.set(itemId, grp);
    v.targetItemId = itemId;
    v.worldPath = wpath;
    v.walkBlend = 0;
    this.resetStuckTracker(v);
    if (wpath.length) {
      v.state = 'walk';
      this.playWalkAnim(v, this.visitorSettings(v.actor, walkMult * (manual ? 1.15 : 1)));
    } else {
      v.state = 'wait-group';
      v.view.play('idle', this.visitorSettings(v.actor), true);
    }
    // Official Field exploration walks straight to the prop without cafe '!' alert pop
    this.checkGroupArrival(grp);
    return true;
  }

  /** Field Exploration: walk to an inspection spot (furniture / console / instrument / prop) and react. */
  fieldInteractSpot(spot: FieldInspectSpot, visitor?: Visitor): boolean {
    const stage = this.activeFieldStage();
    const v = visitor || this.controlledVisitor();
    if (!stage || !v || !v.placed || !v.view) return false;
    if (v.targetItemId && this.groups.has(v.targetItemId)) {
      const old = this.groups.get(v.targetItemId)!;
      if (old.phase === 'interacting' || old.phase === 'swapping-in') {
        this.beginSwapOut(old.itemId, undefined, () => { this.fieldInteractSpot(spot, v); });
        return true;
      }
      this.cancelApproachingGroup(old.itemId);
    }
    v.targetItemId = undefined;
    v.pendingSpot = spot;
    v.path = [];
    const zStage = resolveFieldZoneForActor(stage, v.actor).stage;
    const stand = nearestWalkablePoint(zStage, spot.standX, spot.standZ);
    const wpath = Math.hypot(stand.x - v.x, stand.z - v.z) > 0.16
      ? findFieldPath(zStage, v.x, v.z, stand.x, stand.z)
      : [];
    if (wpath.length) {
      if (!this.walkActionFor(v)) {
        v.pendingSpot = undefined;
        return false;
      }
      v.worldPath = wpath;
      v.walkBlend = 0;
      this.resetStuckTracker(v);
      v.state = 'walk';
      const walkMult = Math.max(0.4, Math.min(2.5, this.host.settings.cafeWalkSpeed || 1));
      this.playWalkAnim(v, this.visitorSettings(v.actor, walkMult * (this.isFieldManual() ? 1.15 : 1)));
    } else {
      this.enterInspectSpot(v, spot);
    }
    return true;
  }

  private enterInspectSpot(v: Visitor, spot: FieldInspectSpot) {
    v.pendingSpot = undefined;
    v.worldPath = [];
    v.path = [];
    v.walkBlend = 0;
    v.state = 'inspect';
    v.timer = 3.2;
    v.yaw = spot.faceYaw;
    v.object.rotation.y = v.yaw;
    const isPlayerManual = this.isFieldManual() && v === this.controlledVisitor();
    const canSpeak = canTriggerVoice(this.host.settings.voiceMinInterval) && (isPlayerManual || (!this.hasActiveVoice() && this.globalVoiceCooldown <= 0));
    if (v.view) {
      if (isPlayerManual && canSpeak) this.stopOtherVoices(v);
      if (canSpeak) this.globalVoiceCooldown = Math.max(this.globalVoiceCooldown, this.host.settings.voiceMinInterval || 0, isPlayerManual ? 5.5 : (7.5 + Math.random() * 5.0));
      const clip = v.view.actions.has(spot.action) ? spot.action : (v.view.actions.has('interact') ? 'interact' : 'idle');
      v.view.play(clip, this.visitorSettings(v.actor, undefined, canSpeak), false, 1);
    }
    if (spot.lines.length && (isPlayerManual || (!this.hasActiveTextBubble() && this.globalTextBubbleCooldown <= 0 && Math.random() < 0.45))) {
      const line = spot.lines[Math.floor(Math.random() * spot.lines.length)];
      this.showBubble(v, line, 3.6, 'blue');
    } else if (!this.hasActiveTextBubble() && this.activeEmoteCount() < 2) {
      const emotes: CafeEmoteKind[] = ['sparkle', 'dots', 'note', 'question'];
      this.showEmote(v, emotes[Math.floor(Math.random() * emotes.length)], 2.5);
    }
  }

  /** Field Exploration Manual Control (E / Space): interact with nearest prop or inspect spot, or exit current prop. */
  fieldInteractNearest(): boolean {
    const stage = this.activeFieldStage();
    const v = this.controlledVisitor();
    if (!stage || !v || !v.placed || !v.view || !this.layout) return false;
    // If already interacting with Bed or Windowsofa, E exits cleanly (plays End on sofa)
    if (v.targetItemId && this.groups.has(v.targetItemId)) {
      this.beginSwapOut(v.targetItemId);
      return true;
    }
    const zoneInfo = resolveFieldZoneForActor(stage, v.actor);
    let bestProp: { itemId: string; dist: number } | undefined;
    for (const item of this.layout.items) {
      const prop = stage.propInteractions.find(p => p.base === item.base && p.actor === v.actor);
      if (!prop) continue;
      const d = Math.hypot(prop.stand.x - v.x, prop.stand.z - v.z);
      if (d <= 1.25 && (!bestProp || d < bestProp.dist)) bestProp = { itemId: item.id, dist: d };
    }
    let bestSpot: { spot: FieldInspectSpot; dist: number } | undefined;
    for (const spot of stage.inspectSpots) {
      if (spot.floorId && zoneInfo.zone && spot.floorId !== zoneInfo.zone.id) continue;
      const d = Math.hypot(spot.standX - v.x, spot.standZ - v.z);
      if (d <= 1.25 && (!bestSpot || d < bestSpot.dist)) bestSpot = { spot, dist: d };
    }
    if (bestProp && (!bestSpot || bestProp.dist <= bestSpot.dist)) {
      return this.fieldInteractItem(bestProp.itemId, true, v);
    }
    if (bestSpot) return this.fieldInteractSpot(bestSpot.spot, v);
    // Otherwise play a quick standing think/interact animation
    if (v.state === 'idle' || v.state === 'walk') {
      v.worldPath = [];
      v.state = 'inspect';
      v.timer = 2.4;
      const clip = v.view.actions.has('think') ? 'think' : (v.view.actions.has('interact') ? 'interact' : 'idle');
      v.view.play(clip, this.visitorSettings(v.actor), false, 1);
      this.showEmote(v, 'dots', 2.4);
      return true;
    }
    return false;
  }

  private tryStartFieldPlacedFurniture(v: Visitor, zStage: FieldStageSpec): boolean {
    if (!this.layout?.items.length) return false;
    const candidates: Array<{ item: CafeItem; variant: FurnitureParticipantVariant }> = [];
    for (const item of this.layout.items) {
      if (this.groups.has(item.id)) continue;
      const entry = this.host.catalog.get(item.base);
      if (!entry?.variants?.length) continue;
      for (const variant of entry.variants) {
        if (variant.participants.length !== 1) continue;
        if (variant.participants[0].characterId === v.actor) {
          candidates.push({ item, variant });
        }
      }
    }
    if (!candidates.length) return false;
    const pick = candidates[Math.floor(Math.random() * candidates.length)];
    const [ix, iz] = this.gridToWorld(pick.item.x, pick.item.z);
    const stand = nearestWalkablePoint(zStage, ix, iz);
    const wpath = Math.hypot(stand.x - v.x, stand.z - v.z) > 0.18
      ? findFieldPath(zStage, v.x, v.z, stand.x, stand.z)
      : [];
    const walkMult = Math.max(0.4, Math.min(2.5, this.host.settings.cafeWalkSpeed || 1));
    const grp: ActiveGroup = {
      itemId: pick.item.id,
      primaryActor: v.actor,
      interaction: pick.variant.participants[0].furnitureId,
      members: [v.actor],
      phase: 'approaching',
      timer: Math.max(18, Math.round(28 / walkMult)),
    };
    this.groups.set(pick.item.id, grp);
    v.targetItemId = pick.item.id;
    v.pendingSpot = undefined;
    v.worldPath = wpath;
    v.path = [];
    v.walkBlend = 0;
    this.resetStuckTracker(v);
    if (wpath.length) {
      v.state = 'walk';
      this.playWalkAnim(v, this.visitorSettings(v.actor, walkMult));
    } else {
      v.state = 'wait-group';
      v.view?.play('idle', this.visitorSettings(v.actor), true);
    }
    this.checkGroupArrival(grp);
    return true;
  }

  private tryStartFieldAutoAction(v: Visitor, stage: FieldStageSpec): boolean {
    if (!this.layout) return false;
    const canWalk = !!this.walkActionFor(v);
    const zoneInfo = resolveFieldZoneForActor(stage, v.actor);
    const zStage = zoneInfo.stage;
    const roll = Math.random();
    // 1) Try official stage prop interactions (Bed / Windowsofa / VendingMachine / Bench / Cat)
    if (canWalk && roll < 0.48) {
      const props = this.layout.items.filter(item =>
        !this.groups.has(item.id) && stage.propInteractions.some(p => p.base === item.base && p.actor === v.actor)
      );
      if (props.length) {
        const chosen = props[Math.floor(Math.random() * props.length)];
        return this.fieldInteractItem(chosen.id, false, v);
      }
      // Also allow interacting with any regular interactive CafeItem furniture placed by the user on this stage!
      if (this.tryStartFieldPlacedFurniture(v, zStage)) return true;
    }
    // 2) Inspect a floor-appropriate baked furniture/prop spot (gaming console, kitchen, drums, piano, radar, etc.)
    const floorSpots = stage.inspectSpots.filter(s => !s.floorId || !zoneInfo.zone || s.floorId === zoneInfo.zone.id);
    if (canWalk && roll < 0.78 && floorSpots.length) {
      const busyIds = new Set<string>();
      for (const other of this.visitors.values()) {
        if (other !== v && other.pendingSpot) busyIds.add(other.pendingSpot.id);
      }
      const freeSpots = floorSpots.filter(s => !busyIds.has(s.id));
      const pool = freeSpots.length ? freeSpots : floorSpots;
      const spot = pool[Math.floor(Math.random() * pool.length)];
      return this.fieldInteractSpot(spot, v);
    }
    if (!canWalk) return false;
    // 3) Stroll to a random walkable point on the actor's floor zone (avoiding spots occupied by other students)
    const b = zStage.walkBounds;
    for (let attempt = 0; attempt < 16; attempt++) {
      const rx = b.minX + Math.random() * (b.maxX - b.minX);
      const rz = b.minZ + Math.random() * (b.maxZ - b.minZ);
      if (!isWalkableOnFieldStage(zStage, rx, rz)) continue;
      if (Math.hypot(rx - v.x, rz - v.z) < 0.55) continue;
      if (attempt < 12 && this.isSpotOccupiedByOther(v, rx, rz, 0.56)) continue;
      const wpath = findFieldPath(zStage, v.x, v.z, rx, rz);
      if (wpath.length) {
        v.worldPath = wpath;
        v.walkBlend = 0;
        this.resetStuckTracker(v);
        v.state = 'walk';
        const walkMult = Math.max(0.4, Math.min(2.5, this.host.settings.cafeWalkSpeed || 1));
        this.playWalkAnim(v, this.visitorSettings(v.actor, walkMult));
        return true;
      }
    }
    return false;
  }

  private isSpotOccupiedByOther(v: Visitor, wx: number, wz: number, minGap = 0.52): boolean {
    for (const other of this.visitors.values()) {
      if (other === v || !other.placed || !other.object.visible || other.state === 'interact') continue;
      if (Math.abs(other.y - v.y) > 0.5) continue;
      if (Math.hypot(other.x - wx, other.z - wz) < minGap) return true;
      if (other.worldPath.length) {
        const last = other.worldPath[other.worldPath.length - 1];
        if (Math.hypot(last[0] - wx, last[1] - wz) < minGap) return true;
      } else if (other.path.length) {
        const last = other.path[other.path.length - 1];
        const [lx, lz] = this.gridToWorld(last[0], last[1]);
        if (Math.hypot(lx - wx, lz - wz) < minGap) return true;
      }
    }
    return false;
  }

  private clampVisitorPos(v: Visitor, nx: number, nz: number, stage: FieldStageSpec | undefined, blocked: Set<string>): [number, number] {
    if (stage) {
      const zStage = resolveFieldZoneForActor(stage, v.actor).stage;
      const resolved = resolveFieldCollision(zStage, v.x, v.z, nx, nz);
      return [resolved.x, resolved.z];
    }
    if (!this.layout) return [v.x, v.z];
    const halfW = (this.layout.width * cell) / 2 - 0.22;
    const halfD = (this.layout.depth * cell) / 2 - 0.22;
    const cx = Math.max(-halfW, Math.min(halfW, nx));
    const cz = Math.max(-halfD, Math.min(halfD, nz));
    const [gx, gz] = this.worldToGrid(cx, cz);
    if (!blocked.has(cellKey(gx, gz))) return [cx, cz];
    // Try sliding along X or Z independently so students glide around furniture cleanly
    const [gxOnly, gzCur] = this.worldToGrid(cx, v.z);
    if (!blocked.has(cellKey(gxOnly, gzCur))) return [cx, v.z];
    const [gxCur, gzOnly] = this.worldToGrid(v.x, cz);
    if (!blocked.has(cellKey(gxCur, gzOnly))) return [v.x, cz];
    return [v.x, v.z];
  }

  private resolveVisitorSeparation(
    visitorList: Visitor[],
    stage: FieldStageSpec | undefined,
    blocked: Set<string>,
    controlled: Visitor | undefined,
    dt: number,
  ) {
    const n = visitorList.length;
    if (n < 2) return;
    const maxStep = Math.max(0.06, 2.2 * dt);
    for (let i = 0; i < n; i++) {
      const a = visitorList[i];
      if (!a.placed || !a.object.visible || a.state === 'interact') continue;
      for (let j = i + 1; j < n; j++) {
        const b = visitorList[j];
        if (!b.placed || !b.object.visible || b.state === 'interact') continue;
        if (Math.abs(a.y - b.y) > 0.5) continue;
        const sameGroup = !!a.targetItemId && a.targetItemId === b.targetItemId;
        const minDist = sameGroup ? 0.36 : 0.48;
        const dodgeDist = minDist + 0.16;
        let dx = b.x - a.x;
        let dz = b.z - a.z;
        let dist = Math.hypot(dx, dz);
        if (dist >= dodgeDist) continue;
        if (dist < 1e-4) {
          const angle = i * 2.39996 + j * 1.13;
          dx = Math.cos(angle);
          dz = Math.sin(angle);
          dist = 1;
        }
        const nx = dx / dist;
        const nz = dz / dist;
        const aWalking = a.state === 'walk' && (a.worldPath.length > 0 || a.path.length > 0 || a === controlled);
        const bWalking = b.state === 'walk' && (b.worldPath.length > 0 || b.path.length > 0 || b === controlled);
        const aClosing = aWalking && (Math.sin(a.yaw) * nx + Math.cos(a.yaw) * nz > 0.25);
        const bClosing = bWalking && (Math.sin(b.yaw) * (-nx) + Math.cos(b.yaw) * (-nz) > 0.25);
        const overlapping = dist < minDist;
        if (!overlapping && !(aClosing || bClosing)) continue;

        const overlap = Math.max(0, minDist - dist);
        const totalPush = overlapping ? Math.min(overlap * 0.85, maxStep) : 0;
        const aFixed = a === controlled || a.state === 'pat' || a.state === 'inspect';
        const bFixed = b === controlled || b.state === 'pat' || b.state === 'inspect';
        let wa = 0.5, wb = 0.5;
        if (aFixed && !bFixed) { wa = 0.15; wb = 0.85; }
        else if (bFixed && !aFixed) { wa = 0.85; wb = 0.15; }
        else if (aWalking && !bWalking) { wa = 0.72; wb = 0.28; }
        else if (bWalking && !aWalking) { wa = 0.28; wb = 0.72; }

        // Right-hand-rule perpendicular sidestep so head-on walking pairs pass shoulder-to-shoulder instead of deadlocking
        const tx = -nz;
        const tz = nx;
        const sideNeed = overlapping
          ? Math.max(overlap * 0.85, 0.08)
          : (dodgeDist - dist) * 0.45;
        const sidePush = (aWalking || bWalking) ? Math.min(sideNeed, maxStep * 0.85) : 0;

        const applyStep = (v: Visitor, pushX: number, pushZ: number, sideX: number, sideZ: number): [number, number] => {
          const [x1, z1] = this.clampVisitorPos(v, v.x + pushX + sideX, v.z + pushZ + sideZ, stage, blocked);
          const sideMag2 = sideX * sideX + sideZ * sideZ;
          if (sideMag2 > 1e-6) {
            const movedSide = (x1 - v.x) * sideX + (z1 - v.z) * sideZ;
            if (movedSide < sideMag2 * 0.2) {
              const [x2, z2] = this.clampVisitorPos(v, v.x + pushX - sideX, v.z + pushZ - sideZ, stage, blocked);
              if (Math.hypot(x2 - v.x, z2 - v.z) > Math.hypot(x1 - v.x, z1 - v.z)) return [x2, z2];
            }
          }
          return [x1, z1];
        };

        const [ax, az] = applyStep(
          a,
          -nx * totalPush * wa,
          -nz * totalPush * wa,
          aWalking ? tx * sidePush * wa : 0,
          aWalking ? tz * sidePush * wa : 0,
        );
        const [bx, bz] = applyStep(
          b,
          nx * totalPush * wb,
          nz * totalPush * wb,
          bWalking ? -tx * sidePush * wb : 0,
          bWalking ? -tz * sidePush * wb : 0,
        );
        a.x = ax; a.z = az;
        [a.gx, a.gz] = this.worldToGrid(a.x, a.z);
        a.object.position.set(a.x, a.y, a.z);
        b.x = bx; b.z = bz;
        [b.gx, b.gz] = this.worldToGrid(b.x, b.z);
        b.object.position.set(b.x, b.y, b.z);
      }
    }
  }

  pick(ray: T.Raycaster): { actor: string; distance: number } | undefined {
    let best: { actor: string; distance: number } | undefined;
    const hit = new T.Vector3();
    const box = new T.Box3();
    for (const [actor, v] of this.visitors) {
      if (!v.view || !v.object.visible) continue;
      box.min.set(v.x - 0.36, v.y, v.z - 0.36);
      box.max.set(v.x + 0.36, v.y + 1.22, v.z + 0.36);
      let d = ray.ray.intersectBox(box, hit) ? hit.distanceTo(ray.ray.origin) : Infinity;
      if (!Number.isFinite(d)) d = v.view.roomHit(ray);
      if (Number.isFinite(d) && (!best || d < best.distance)) best = { actor, distance: d };
    }
    return best;
  }

  update(dt: number, zero: { x: number; y: number }) {
    if (!this.layout || this.layout.mode !== 'visit') return;
    const roomReady = !this.host.isRoomReady || this.host.isRoomReady();
    if (roomReady && [...this.visitors.values()].some(v => !v.placed)) {
      this.onRoomUpdated();
    }
    const stage = this.activeFieldStage();
    const fieldManual = this.isFieldManual();
    const controlled = fieldManual ? this.controlledVisitor() : undefined;
    const blocked = stage ? new Set<string>() : this.host.blockedCells();

    // Tick active furniture groups (including official 3-stage Field prop start -> ing -> end)
    for (const grp of [...this.groups.values()]) {
      grp.timer -= dt;
      if (grp.phase === 'approaching') {
        if (grp.timer <= 0) this.cancelApproachingGroup(grp.itemId);
        else this.checkGroupArrival(grp);
      } else if (grp.phase === 'swapping-in') {
        if (grp.timer <= 0) this.beginSwapOut(grp.itemId);
      } else if (grp.phase === 'interacting') {
        if (grp.fieldProp?.sequence && grp.seqStage === 'start') {
          if (this.host.partClipFinished?.(grp.itemId) || grp.timer <= 0) {
            grp.seqStage = 'ing';
            grp.interaction = grp.fieldProp.sequence.ing;
            grp.timer = grp.manualHold ? 1e9 : (10 + Math.random() * 6);
            this.host.overrideFurniture(grp.itemId, grp.primaryActor, grp.fieldProp.sequence.ing, true);
          }
        } else if (grp.fieldProp?.sequence && grp.seqStage === 'end') {
          if (this.host.partClipFinished?.(grp.itemId) || grp.timer <= 0) {
            grp.phase = 'swapping-out';
            grp.timer = 1.5;
            this.host.clearFurnitureOverride(grp.itemId);
          }
        } else if (grp.poseLoop === false && !grp.poseHeld && this.host.partClipFinished?.(grp.itemId)) {
          // Official Unity wrapMode=0 (Hold): clamp on the final resting pose for a few seconds before standing up
          grp.poseHeld = true;
          if (!grp.manualHold) grp.timer = 4.5 + Math.random() * 2.5;
        } else if (!grp.manualHold && grp.timer <= 0) {
          this.beginSwapOut(grp.itemId);
        }
      } else if (grp.phase === 'swapping-out') {
        if (grp.timer <= 0) this.finishSwapOut(grp);
      }
    }

    const daylight = resolveCafeDaylight(this.host.settings);
    const visitorList = [...this.visitors.values()];
    if (this.globalTextBubbleCooldown > 0) {
      this.globalTextBubbleCooldown = Math.max(0, this.globalTextBubbleCooldown - dt);
    }
    if (this.globalVoiceCooldown > 0) {
      this.globalVoiceCooldown = Math.max(0, this.globalVoiceCooldown - dt);
    }

    for (const v of visitorList) {
      // Update bubbles with elastic pop-in, subtle float, and clean fade-out (never snapping away in 1 frame)
      if (v.bubble && (!v.object.visible || v.state === 'interact') && v.bubbleKind?.startsWith('emote:') && !v.bubbleFadingOut) {
        this.fadeOutBubble(v, 0.22);
      }
      if (v.bubble && v.bubbleTimer > 0) {
        v.bubbleAge += dt;
        v.bubbleTimer -= dt;
        const baseY = v.y + (v.bubbleKind === 'text' ? 1.55 : 1.48);
        if (v.bubbleFadingOut) {
          const alpha = Math.max(0, Math.min(1, v.bubbleTimer / 0.22));
          v.bubble.position.set(v.x, baseY + (1 - alpha) * 0.08, v.z);
          if (v.bubbleBaseScale) {
            const shrink = 0.84 + 0.16 * alpha;
            v.bubble.scale.set(v.bubbleBaseScale[0] * shrink, v.bubbleBaseScale[1] * shrink, 1);
          }
          (v.bubble.material as T.SpriteMaterial).opacity = alpha;
        } else {
          const bob = Math.sin(v.bubbleAge * 4.2) * 0.025;
          v.bubble.position.set(v.x, baseY + bob, v.z);
          if (v.bubbleBaseScale) {
            const tIn = Math.min(1, v.bubbleAge / 0.22);
            // Slight overshoot bounce (0.25 -> 1.12 -> 1.0)
            const pop = tIn < 0.7 ? 0.25 + (tIn / 0.7) * 0.87 : 1.12 - ((tIn - 0.7) / 0.3) * 0.12;
            v.bubble.scale.set(v.bubbleBaseScale[0] * pop, v.bubbleBaseScale[1] * pop, 1);
          }
          const fadeOut = v.bubbleTimer < 0.25 ? Math.max(0, v.bubbleTimer / 0.25) : 1;
          (v.bubble.material as T.SpriteMaterial).opacity = fadeOut;
        }
        if (v.bubbleTimer <= 0) this.clearBubble(v);
      }
      // Update heart particles
      for (let i = v.hearts.length - 1; i >= 0; i--) {
        const h = v.hearts[i];
        h.age += dt;
        h.sprite.position.x += h.vx * dt;
        h.sprite.position.y += h.vy * dt;
        (h.sprite.material as T.SpriteMaterial).opacity = Math.max(0, 1 - h.age / 1.3);
        if (h.age >= 1.3) {
          h.sprite.removeFromParent();
          (h.sprite.material as T.SpriteMaterial).dispose();
          v.hearts.splice(i, 1);
        }
      }

      if (!v.view || !v.placed) continue;
      if (!stage && v.state !== 'interact' && blocked.has(cellKey(v.gx, v.gz))) {
        this.ensureSafeCell(v, blocked);
      }
      const walkMult = Math.max(0.4, Math.min(2.5, this.host.settings.cafeWalkSpeed || 1));
      let viewSettings = this.visitorSettings(v.actor);
      const isPlayer = !!stage && v === controlled;

      // Real-time WASD / Arrow keyboard steering in Field Manual mode
      if (isPlayer && stage) {
        const moveX = (this.fieldKeys.right ? 1 : 0) - (this.fieldKeys.left ? 1 : 0);
        const moveY = (this.fieldKeys.up ? 1 : 0) - (this.fieldKeys.down ? 1 : 0);
        if (moveX !== 0 || moveY !== 0) {
          if (v.targetItemId && this.groups.has(v.targetItemId)) {
            const grp = this.groups.get(v.targetItemId)!;
            if (grp.phase === 'approaching') this.cancelApproachingGroup(grp.itemId);
            else if (grp.phase === 'interacting' && grp.seqStage !== 'end') this.beginSwapOut(grp.itemId);
          } else {
            v.pendingSpot = undefined;
            v.worldPath = [];
            v.path = [];
            // Camera-relative horizontal forward & right vectors
            const fwd = new T.Vector3();
            this.host.camera.getWorldDirection(fwd);
            fwd.y = 0;
            if (fwd.lengthSq() < 1e-4) fwd.set(-1, 0, -1);
            fwd.normalize();
            const right = new T.Vector3().crossVectors(fwd, new T.Vector3(0, 1, 0)).normalize();
            const dirX = right.x * moveX + fwd.x * moveY;
            const dirZ = right.z * moveX + fwd.z * moveY;
            const dLen = Math.hypot(dirX, dirZ) || 1;
            const speed = 1.15 * walkMult;
            const zStage = resolveFieldZoneForActor(stage, v.actor).stage;
            const next = resolveFieldCollision(zStage, v.x, v.z, v.x + (dirX / dLen) * speed * dt, v.z + (dirZ / dLen) * speed * dt);
            v.x = next.x; v.z = next.z;
            [v.gx, v.gz] = this.worldToGrid(v.x, v.z);
            const targetYaw = Math.atan2(dirX, dirZ);
            const delta = Math.atan2(Math.sin(targetYaw - v.yaw), Math.cos(targetYaw - v.yaw));
            v.yaw += Math.sign(delta) * Math.min(Math.abs(delta), dt * 14);
            v.object.position.set(v.x, v.y, v.z);
            v.object.rotation.y = v.yaw;
            if (v.state !== 'walk') {
              v.state = 'walk';
              this.resetStuckTracker(v);
              this.playWalkAnim(v, this.visitorSettings(v.actor, walkMult * 1.15));
            }
            viewSettings = this.visitorSettings(v.actor, walkMult * 1.15);
            if (v.shadow) {
              v.shadow.visible = !!this.host.settings.shadows;
              (v.shadow.material as T.MeshBasicMaterial).opacity = Math.min(1, 0.85 * ((this.host.settings.shadowOpacity ?? 24) / 24));
            }
            if (v.object.visible) v.view.update(dt, viewSettings, zero, 0, false);
            continue;
          }
        }
      }

      if (v.greetCooldown > 0) v.greetCooldown = Math.max(0, v.greetCooldown - dt);

      // Student-to-student greeting: two nearby idle/walking visitors pause, face each other, and exchange emotes!
      if (!isPlayer && (v.state === 'idle' || v.state === 'walk') && !v.targetItemId && !v.pendingSpot && v.greetCooldown <= 0 && !v.bubble && !this.hasActiveTextBubble() && this.activeEmoteCount() < 1) {
        for (const other of visitorList) {
          if (other === v || other === controlled || !other.view || !other.placed || other.targetItemId || other.pendingSpot || other.greetCooldown > 0 || other.bubble) continue;
          if (other.state !== 'idle' && other.state !== 'walk') continue;
          if (Math.abs(other.y - v.y) > 0.5) continue;
          const dist = Math.hypot(other.x - v.x, other.z - v.z);
          if (dist > 0.35 && dist < 1.15 && Math.random() < 0.04) {
            const emotes: CafeEmoteKind[] = ['chat', 'note', 'happy'];
            const pick = emotes[Math.floor(Math.random() * emotes.length)];
            v.state = 'greet';
            v.path = [];
            v.worldPath = [];
            v.walkBlend = 0;
            v.timer = 2.3;
            v.greetCooldown = 22 + Math.random() * 14;
            v.yaw = Math.atan2(other.x - v.x, other.z - v.z);
            v.object.rotation.y = v.yaw;
            v.view.play('idle', viewSettings, true);
            this.showEmote(v, pick, 2.3);

            other.state = 'greet';
            other.path = [];
            other.worldPath = [];
            other.walkBlend = 0;
            other.timer = 2.3;
            other.greetCooldown = 22 + Math.random() * 14;
            other.yaw = Math.atan2(v.x - other.x, v.z - other.z);
            other.object.rotation.y = other.yaw;
            other.view.play('idle', this.visitorSettings(other.actor), true);
            this.showEmote(other, pick === 'chat' ? 'happy' : pick, 2.3);
            break;
          }
        }
      }

      // Periodic overhead emoticon bubbles (suppressed for manually-controlled character; crowd-scaled & globally throttled so multi-student scenes stay calm like official BA)
      if (!isPlayer && (v.state === 'idle' || v.state === 'walk')) {
        v.bubbleCooldown -= dt;
        if (v.bubbleCooldown <= 0 && !v.bubble) {
          const crowdScale = Math.max(1, Math.sqrt(Math.max(1, visitorList.length) / 1.5));
          v.bubbleCooldown = (11 + Math.random() * 13) * crowdScale;
          if (Math.random() < 0.58) {
            const canText = !this.hasActiveTextBubble() && this.globalTextBubbleCooldown <= 0;
            if (stage) {
              // Exploration maps use stage-specific lines & calm exploration emotes — never cafe lines!
              const fieldLines = stage.idleLines?.length
                ? stage.idleLines
                : stage.inspectSpots.flatMap(s => s.lines);
              if (fieldLines.length && canText && Math.random() < 0.24) {
                this.showBubble(v, fieldLines[Math.floor(Math.random() * fieldLines.length)], 3.6, 'blue');
              } else if (!this.hasActiveTextBubble() && this.activeEmoteCount() < 2) {
                const fPool: CafeEmoteKind[] = stage.id === 'field_833_zone01_stage'
                  ? ['sleep', 'dots', 'note', 'sparkle']
                  : ['dots', 'note', 'sparkle', 'question'];
                this.showEmote(v, fPool[Math.floor(Math.random() * fPool.length)], 2.6);
              }
            } else if (!canText || Math.random() < 0.80) {
              if (!this.hasActiveTextBubble() && this.activeEmoteCount() < 2) {
                const pool: CafeEmoteKind[] = daylight.period === 'night'
                  ? ['sleep', 'sleep', 'note', 'dots', 'sparkle', 'happy']
                  : daylight.period === 'evening'
                    ? ['note', 'sparkle', 'happy', 'dots', 'question']
                    : ['note', 'sparkle', 'happy', 'dots', 'question', 'note'];
                this.showEmote(v, pool[Math.floor(Math.random() * pool.length)], 2.6);
              }
            } else {
              this.showBubble(v, IDLE_LINES[Math.floor(Math.random() * IDLE_LINES.length)], 3.4, 'blue');
            }
          }
        }
      }

      if (v.state === 'pat' || v.state === 'inspect') {
        v.timer -= dt;
        if (v.timer <= 0 || v.view.finished) {
          v.state = 'idle';
          v.timer = 2.5 + Math.random() * 3;
          v.view.play('idle', viewSettings, true);
        }
      } else if (v.state === 'greet') {
        v.timer -= dt;
        if (v.timer <= 0) {
          v.state = 'idle';
          v.timer = 1.5 + Math.random() * 2.5;
        }
      } else if (v.state === 'interact' || v.state === 'wait-group') {
        // Driven by ActiveGroup lifecycle above
      } else if (v.state === 'walk') {
        if (stage) {
          if (!v.worldPath.length) {
            const grp = v.targetItemId ? this.groups.get(v.targetItemId) : undefined;
            if (grp && grp.phase === 'approaching') {
              v.state = 'wait-group';
              v.walkBlend = 0;
              v.view.play('idle', viewSettings, true);
              if (grp.fieldProp) {
                v.yaw = grp.targetStand?.yaw ?? grp.fieldProp.stand.yaw;
                v.object.rotation.y = v.yaw;
              }
              this.checkGroupArrival(grp);
            } else if (v.pendingSpot) {
              this.enterInspectSpot(v, v.pendingSpot);
            } else {
              v.targetItemId = undefined;
              v.state = 'idle';
              v.walkBlend = 0;
              v.timer = 2.6 + Math.random() * 3.8;
              v.view.play('idle', viewSettings, true);
            }
          } else {
            const [tx, tz] = v.worldPath[0];
            const dx = tx - v.x, dz = tz - v.z;
            const dist = Math.hypot(dx, dz);
            const targetYaw = dist > 1e-4 ? Math.atan2(dx, dz) : v.yaw;
            const delta = Math.atan2(Math.sin(targetYaw - v.yaw), Math.cos(targetYaw - v.yaw));
            v.yaw += Math.sign(delta) * Math.min(Math.abs(delta), dt * 12);
            const align = Math.abs(delta) > 0.85 ? 0.15 : Math.max(0.2, Math.cos(delta));
            v.walkBlend = Math.min(1, v.walkBlend + dt / 0.12);
            const baseSpeed = isPlayer ? 1.15 : 0.62;
            const speed = baseSpeed * walkMult * align * v.walkBlend;
            viewSettings = this.visitorSettings(v.actor, walkMult * (isPlayer ? 1.15 : 1) * Math.max(0.5, align * v.walkBlend));
            if (dist <= speed * dt + 0.025) {
              v.x = tx; v.z = tz;
              v.worldPath.shift();
            } else if (speed > 1e-4 && dist > 1e-4) {
              v.x += (dx / dist) * speed * dt;
              v.z += (dz / dist) * speed * dt;
            }
            [v.gx, v.gz] = this.worldToGrid(v.x, v.z);
            v.object.position.set(v.x, v.y, v.z);
            v.object.rotation.y = v.yaw;
            if (!isPlayer) {
              if (Math.hypot(v.x - v.stuckX, v.z - v.stuckZ) >= 0.08) {
                this.resetStuckTracker(v);
              } else {
                v.stuckTime += dt;
                if (v.stuckTime >= 1.5) this.abortBlockedWalk(v, viewSettings);
              }
            }
          }
        } else if (!v.path.length) {
          const grp = v.targetItemId ? this.groups.get(v.targetItemId) : undefined;
          if (grp && grp.phase === 'approaching') {
            v.state = 'wait-group';
            v.walkBlend = 0;
            v.view.play('idle', viewSettings, true);
            const center = this.host.itemWorldCenter(grp.itemId);
            if (center) {
              v.yaw = Math.atan2(center.x - v.x, center.z - v.z);
              v.object.rotation.y = v.yaw;
            }
            this.checkGroupArrival(grp);
          } else {
            v.targetItemId = undefined;
            v.state = 'idle';
            v.walkBlend = 0;
            v.timer = 3 + Math.random() * 4.5;
            v.view.play('idle', viewSettings, true);
          }
        } else {
          const [txCell, tzCell] = v.path[0];
          const diagBlocked = txCell !== v.gx && tzCell !== v.gz
            && (blocked.has(cellKey(txCell, v.gz)) || blocked.has(cellKey(v.gx, tzCell)));
          if (blocked.has(cellKey(txCell, tzCell)) || diagBlocked) {
            if (v.targetItemId) {
              const grp = this.groups.get(v.targetItemId);
              if (grp?.phase === 'approaching') this.cancelApproachingGroup(grp.itemId);
            }
            v.targetItemId = undefined;
            v.path = [];
            v.walkBlend = 0;
            v.state = 'idle';
            v.timer = 0.4 + Math.random() * 0.6;
            v.view.play('idle', viewSettings, true);
            if (!v.bubble && Math.random() < 0.5) this.showEmote(v, 'sweat', 2.0);
          } else {
            const [tx, tz] = this.gridToWorld(txCell, tzCell);
            const dx = tx - v.x, dz = tz - v.z;
            const dist = Math.hypot(dx, dz);
            const targetYaw = dist > 1e-4 ? Math.atan2(dx, dz) : v.yaw;
            const delta = Math.atan2(Math.sin(targetYaw - v.yaw), Math.cos(targetYaw - v.yaw));
            v.yaw += Math.sign(delta) * Math.min(Math.abs(delta), dt * 9);
            // Pivot in place before moving forward so students never glide sideways, and lock stride to 0.48 m/s.
            const align = Math.abs(delta) > 0.75 ? 0 : Math.max(0, Math.cos(delta));
            if (align > 0) v.walkBlend = Math.min(1, v.walkBlend + dt / 0.16);
            const moveFactor = align * v.walkBlend;
            const speed = 0.48 * walkMult * moveFactor;
            viewSettings = this.visitorSettings(v.actor, walkMult * (align > 0 ? Math.max(0.4, moveFactor) : 0.45));
            if (align > 0 && dist <= speed * dt + 0.015) {
              v.x = tx; v.z = tz; v.gx = txCell; v.gz = tzCell;
              v.path.shift();
            } else if (speed > 1e-4 && dist > 1e-4) {
              v.x += (dx / dist) * speed * dt;
              v.z += (dz / dist) * speed * dt;
            }
            v.object.position.set(v.x, 0, v.z);
            v.object.rotation.y = v.yaw;
            if (Math.hypot(v.x - v.stuckX, v.z - v.stuckZ) >= 0.08) {
              this.resetStuckTracker(v);
            } else {
              v.stuckTime += dt;
              if (v.stuckTime >= 1.5) this.abortBlockedWalk(v, viewSettings);
            }
          }
        }
      } else {
        // idle state
        if (isPlayer) {
          // Manual exploration mode: controlled character waits for player input
        } else {
          v.timer -= dt;
          if (v.timer <= 0) {
            let planned = false;
            if (stage) {
              planned = this.tryStartFieldAutoAction(v, stage);
            } else {
              if (Math.random() < 0.58) {
                planned = this.tryStartFurnitureGroup(v, blocked);
              }
              if (!planned && this.walkActionFor(v)) {
                const reachable = this.reachableFrom([v.gx, v.gz], blocked).filter(([cx, cz]) => cx !== v.gx || cz !== v.gz);
                if (reachable.length) {
                  const freeCells = reachable.filter(([cx, cz]) => {
                    const [wx, wz] = this.gridToWorld(cx, cz);
                    return !this.isSpotOccupiedByOther(v, wx, wz, 0.52);
                  });
                  const pool = freeCells.length ? freeCells : reachable;
                  const dest = pool[Math.floor(Math.random() * pool.length)];
                  const path = this.findPath([v.gx, v.gz], dest, blocked);
                  if (path.length) {
                    v.path = path;
                    v.walkBlend = 0;
                    this.resetStuckTracker(v);
                    v.state = 'walk';
                    this.playWalkAnim(v, this.visitorSettings(v.actor, walkMult));
                    planned = true;
                  }
                }
              }
            }
            if (!planned) v.timer = 2.5 + Math.random() * 3;
          }
        }
      }

      if (stage && v.placed && v.state !== 'interact') {
        const zInfo = resolveFieldZoneForActor(stage, v.actor);
        const zStage = zInfo.stage;
        v.y = zInfo.y;
        if (!isWalkableOnFieldStage(zStage, v.x, v.z, 0.06)) {
          const pt = nearestWalkablePoint(zStage, v.x, v.z, 0.16);
          v.x = pt.x;
          v.z = pt.z;
          [v.gx, v.gz] = this.worldToGrid(v.x, v.z);
          v.object.position.set(v.x, v.y, v.z);
          v.worldPath = [];
        } else {
          v.object.position.y = v.y;
        }
      }
      if (v.shadow) {
        v.shadow.visible = !!this.host.settings.shadows;
        const sm = v.shadow.material as T.MeshBasicMaterial;
        sm.opacity = Math.min(1, 0.85 * ((this.host.settings.shadowOpacity ?? 24) / 24));
      }
      if (v.object.visible) {
        const fieldLightOverride = resolveFieldLightingOverride(stage?.lightingPreset);
        v.view.update(dt, viewSettings, zero, 0, v.state === 'idle' || v.state === 'wait-group' || v.state === 'greet', fieldLightOverride);
      }
    }
    this.resolveVisitorSeparation(visitorList, stage, blocked, controlled, dt);
  }

  pause() {
    for (const v of this.visitors.values()) v.view?.audio.stop();
  }

  diagnostics() {
    const blocked = this.host.blockedCells();
    return [...this.visitors.values()].map(v => ({
      actor: v.actor,
      state: v.state,
      placed: v.placed,
      visible: v.object.visible,
      cell: [v.gx, v.gz],
      inBlocked: v.placed && v.state !== 'interact' && blocked.has(cellKey(v.gx, v.gz)),
      pos: [+v.x.toFixed(2), +v.z.toFixed(2)],
      y: +v.y.toFixed(2),
      targetItemId: v.targetItemId || '',
      hasBubble: !!v.bubble,
      bubbleKind: v.bubbleKind || '',
      audio: v.view?.audio.diagnostics(),
    }));
  }

  groupDiagnostics() {
    return [...this.groups.values()].map(g => ({
      itemId: g.itemId,
      phase: g.phase,
      interaction: g.interaction,
      members: [...g.members],
    }));
  }

  private removeVisitor(actor: string, v: Visitor) {
    if (v.targetItemId && this.groups.has(v.targetItemId)) {
      this.forceReleaseGroup(v.targetItemId);
    }
    this.clearBubble(v);
    for (const h of v.hearts) {
      h.sprite.removeFromParent();
      (h.sprite.material as T.SpriteMaterial).dispose();
    }
    if (v.shadow) {
      v.shadow.removeFromParent();
      v.shadow.geometry.dispose();
      (v.shadow.material as T.Material).dispose();
    }
    v.object.removeFromParent();
    v.view?.dispose();
    this.visitors.delete(actor);
  }

  dispose() {
    this.disposed = true;
    for (const [actor, v] of [...this.visitors]) this.removeVisitor(actor, v);
    this.groups.clear();
    this.heartTex?.dispose();
    this.heartTex = undefined;
    this.group.clear();
    this.overlayGroup.clear();
  }
}
