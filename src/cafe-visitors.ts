import * as T from 'three';
import { SceneView } from './scene-view';
import { cell, type CafeApi, type CafeItem, type CafeLayout } from './cafe-layout';
import type { FurnitureCatalogItem, Settings } from './shared';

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

type VisitorState = 'idle' | 'walk' | 'interact' | 'pat';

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
  z: number;
  yaw: number;
  path: Array<[number, number]>;
  targetItemId?: string;
  targetInteraction?: string;
  bubble?: T.Sprite;
  bubbleTex?: T.CanvasTexture;
  bubbleTimer: number;
  bubbleCooldown: number;
  hearts: Array<{ sprite: T.Sprite; age: number; vx: number; vy: number }>;
  loading: boolean;
}

export interface VisitorHost {
  api: CafeApi;
  camera: T.OrthographicCamera;
  settings: Settings;
  catalog: Map<string, FurnitureCatalogItem>;
  editor: boolean;
  audio?: (actor: string, clip: string) => Promise<ArrayBuffer | null>;
  blockedCells(): Set<string>;
  itemWorldCenter(id: string): { x: number; z: number } | undefined;
  overrideFurniture(itemId: string, actor: string, interaction: string): void;
  clearFurnitureOverride(itemId: string): void;
  onPat?: (actor: string) => Promise<number>;
}

const cellKey = (gx: number, gz: number) => `${gx},${gz}`;

function drawBubbleTexture(text: string, accent: boolean): T.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 144;
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  ctx.font = '600 34px "Microsoft YaHei", "Segoe UI", sans-serif';
  const metrics = ctx.measureText(text);
  const padX = 34;
  const w = Math.min(488, Math.max(180, Math.ceil(metrics.width + padX * 2)));
  const h = 84;
  const x = (canvas.width - w) / 2;
  const y = 14;
  const r = 24;

  // Rounded speech bubble + pointer tail
  ctx.save();
  ctx.shadowColor = 'rgba(16, 36, 58, 0.22)';
  ctx.shadowBlur = 12;
  ctx.shadowOffsetY = 4;
  ctx.fillStyle = accent ? '#fff4f8' : '#ffffff';
  ctx.strokeStyle = accent ? '#f06292' : '#4fa8db';
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(canvas.width / 2 + 14, y + h);
  ctx.lineTo(canvas.width / 2, y + h + 22);
  ctx.lineTo(canvas.width / 2 - 14, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
  ctx.stroke();

  ctx.fillStyle = accent ? '#b8255f' : '#1f364d';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, canvas.width / 2, y + h / 2 + 1, w - 28);

  const tex = new T.CanvasTexture(canvas);
  tex.colorSpace = T.SRGBColorSpace;
  tex.needsUpdate = true;
  return tex;
}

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
  private reservedItems = new Map<string, string>(); // itemId -> actor
  private heartTex?: T.CanvasTexture;
  private disposed = false;

  constructor(private host: VisitorHost) {}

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
    const chosen: string[] = [];
    const push = (id: string) => {
      if (id && !chosen.includes(id) && chosen.length < 8) chosen.push(id);
    };
    for (const id of layout.visitors || []) push(id);
    if (!chosen.length) {
      // Auto-invite students who match interactive furniture in the room first
      for (const item of layout.items) {
        const entry = this.host.catalog.get(item.base);
        for (const v of entry?.variants || []) {
          const p = v.participants[0];
          if (p) push(p.characterId);
          if (chosen.length >= 5) break;
        }
        if (chosen.length >= 5) break;
      }
      // Fallback: pick any characters from catalog
      if (chosen.length < 3) {
        for (const entry of this.host.catalog.values()) {
          for (const v of entry.variants) {
            const p = v.participants[0];
            if (p) push(p.characterId);
            if (chosen.length >= 4) break;
          }
          if (chosen.length >= 4) break;
        }
      }
    }
    return chosen;
  }

  sync(layout: CafeLayout) {
    this.layout = layout;
    const wanted = new Set(this.desiredActors(layout));
    for (const [actor, v] of this.visitors) {
      if (!wanted.has(actor)) this.removeVisitor(actor, v);
    }
    // Release any reserved item that was deleted from layout
    const itemIds = new Set(layout.items.map(i => i.id));
    for (const [itemId, actor] of [...this.reservedItems]) {
      if (!itemIds.has(itemId)) {
        this.reservedItems.delete(itemId);
        const v = this.visitors.get(actor);
        if (v && v.targetItemId === itemId) this.leaveInteraction(v);
      }
    }
    const blocked = this.host.blockedCells();
    const spawnCells = this.freeCells(blocked);
    for (const actor of wanted) {
      if (this.visitors.has(actor)) continue;
      const spot = spawnCells.length
        ? spawnCells[Math.floor(Math.random() * spawnCells.length)]
        : [Math.floor(layout.width / 2), Math.floor(layout.depth / 2)] as [number, number];
      const [wx, wz] = this.gridToWorld(spot[0], spot[1]);
      const obj = new T.Group();
      obj.position.set(wx, 0, wz);
      this.group.add(obj);
      const visitor: Visitor = {
        actor,
        name: actor,
        object: obj,
        state: 'idle',
        timer: 1.5 + Math.random() * 3,
        gx: spot[0],
        gz: spot[1],
        x: wx,
        z: wz,
        yaw: (Math.random() - 0.5) * 1.4,
        path: [],
        bubbleTimer: 0,
        bubbleCooldown: 5 + Math.random() * 10,
        hearts: [],
        loading: true,
      };
      this.visitors.set(actor, visitor);
      void this.loadVisitor(visitor);
    }
  }

  private visitorSettings(actor: string): Settings {
    return {
      ...this.host.settings,
      character: actor,
      eyeFollow: false,
      soundEnabled: !this.host.editor && this.host.settings.soundEnabled,
    };
  }

  private async loadVisitor(v: Visitor) {
    try {
      const payload = await this.host.api.cafeAsset({ character: v.actor });
      if (this.disposed || this.visitors.get(v.actor) !== v) return;
      const settings = this.visitorSettings(v.actor);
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
      v.object.add(view.root);
      v.object.rotation.y = v.yaw;
      view.play('idle', settings, true);
    } catch {
      v.loading = false;
    }
  }

  private freeCells(blocked: Set<string>): Array<[number, number]> {
    if (!this.layout) return [];
    const free: Array<[number, number]> = [];
    for (let x = 0; x < this.layout.width; x++) {
      for (let z = 0; z < this.layout.depth; z++) {
        if (!blocked.has(cellKey(x, z))) free.push([x, z]);
      }
    }
    return free;
  }

  private findPath(start: [number, number], goal: [number, number], blocked: Set<string>): Array<[number, number]> {
    if (!this.layout) return [];
    const W = this.layout.width, D = this.layout.depth;
    if (start[0] === goal[0] && start[1] === goal[1]) return [];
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
    while (open.length && iter++ < 600) {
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
        if (blocked.has(nk) && !(nx === goal[0] && nz === goal[1])) continue;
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

  private chooseTargetFurniture(v: Visitor, blocked: Set<string>): { item: CafeItem; interaction: string; approach: [number, number] } | undefined {
    if (!this.layout) return undefined;
    const candidates: Array<{ item: CafeItem; interaction: string }> = [];
    for (const item of this.layout.items) {
      if (item.mount !== 'floor' || this.reservedItems.has(item.id)) continue;
      const entry = this.host.catalog.get(item.base);
      if (!entry) continue;
      for (const variant of entry.variants) {
        const p = variant.participants.find(pt => pt.characterId === v.actor);
        if (p) {
          candidates.push({ item, interaction: p.furnitureId });
          break;
        }
      }
    }
    if (!candidates.length) return undefined;
    // Shuffle candidates
    for (let i = candidates.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [candidates[i], candidates[j]] = [candidates[j], candidates[i]];
    }
    const free = this.freeCells(blocked);
    if (!free.length) return undefined;
    for (const cand of candidates) {
      const center = this.host.itemWorldCenter(cand.item.id);
      if (!center) continue;
      const [fx, fz] = this.worldToGrid(center.x, center.z);
      // Find nearest free cell around the furniture
      let bestCell: [number, number] | undefined;
      let bestDist = Infinity;
      for (const [cx, cz] of free) {
        const dist = Math.hypot(cx - fx, cz - fz);
        if (dist < bestDist) {
          bestDist = dist;
          bestCell = [cx, cz];
        }
      }
      if (bestCell) return { ...cand, approach: bestCell };
    }
    return undefined;
  }

  private leaveInteraction(v: Visitor) {
    if (v.targetItemId) {
      if (this.reservedItems.get(v.targetItemId) === v.actor) {
        this.reservedItems.delete(v.targetItemId);
        this.host.clearFurnitureOverride(v.targetItemId);
      }
      v.targetItemId = undefined;
      v.targetInteraction = undefined;
    }
    v.object.visible = true;
    v.state = 'idle';
    v.timer = 2.5 + Math.random() * 3.5;
    if (v.view) {
      const s = this.visitorSettings(v.actor);
      v.view.play('idle', s, true);
    }
  }

  private showBubble(v: Visitor, text: string, duration = 3.6, accent = false) {
    if (v.bubble) {
      v.bubble.removeFromParent();
      (v.bubble.material as T.SpriteMaterial).dispose();
      v.bubbleTex?.dispose();
    }
    const tex = drawBubbleTexture(text, accent);
    const mat = new T.SpriteMaterial({ map: tex, transparent: true, depthTest: false, depthWrite: false });
    const sprite = new T.Sprite(mat);
    sprite.scale.set(1.9, 0.54, 1);
    sprite.position.set(v.x, 1.55, v.z);
    sprite.renderOrder = 9500;
    sprite.userData.BA_auxiliary = true;
    this.overlayGroup.add(sprite);
    v.bubble = sprite;
    v.bubbleTex = tex;
    v.bubbleTimer = duration;
  }

  private spawnHearts(v: Visitor) {
    this.heartTex ??= makeHeartTexture();
    for (let i = 0; i < 4; i++) {
      const mat = new T.SpriteMaterial({ map: this.heartTex, transparent: true, depthTest: false, depthWrite: false });
      const sprite = new T.Sprite(mat);
      sprite.scale.setScalar(0.24 + Math.random() * 0.1);
      sprite.position.set(v.x + (Math.random() - 0.5) * 0.45, 1.05 + Math.random() * 0.2, v.z + (Math.random() - 0.5) * 0.35);
      sprite.renderOrder = 9600;
      sprite.userData.BA_auxiliary = true;
      this.overlayGroup.add(sprite);
      v.hearts.push({ sprite, age: 0, vx: (Math.random() - 0.5) * 0.25, vy: 0.55 + Math.random() * 0.35 });
    }
  }

  async pat(actor: string) {
    const v = this.visitors.get(actor);
    if (!v) return;
    if (v.state === 'interact') this.leaveInteraction(v);
    v.path = [];
    v.state = 'pat';
    v.timer = 2.6;
    // Turn toward camera
    const dir = new T.Vector3();
    this.host.camera.getWorldDirection(dir);
    v.yaw = Math.atan2(-dir.x, -dir.z);
    v.object.rotation.y = v.yaw;
    if (v.view) {
      const s = this.visitorSettings(v.actor);
      const clip = v.view.actions.has('interact') ? 'interact' : 'idle';
      v.view.play(clip, s, false, 1);
    }
    this.spawnHearts(v);
    const line = PAT_LINES[Math.floor(Math.random() * PAT_LINES.length)];
    let bond = 0;
    try { if (this.host.onPat) bond = await this.host.onPat(actor); } catch { /* ignore */ }
    const label = bond > 0 ? `♥${bond} ${line}` : `♥ ${line}`;
    this.showBubble(v, label, 3.8, true);
  }

  pick(ray: T.Raycaster): { actor: string; distance: number } | undefined {
    let best: { actor: string; distance: number } | undefined;
    const hit = new T.Vector3();
    const box = new T.Box3();
    for (const [actor, v] of this.visitors) {
      if (!v.view || !v.object.visible) continue;
      box.min.set(v.x - 0.36, 0, v.z - 0.36);
      box.max.set(v.x + 0.36, 1.22, v.z + 0.36);
      let d = ray.ray.intersectBox(box, hit) ? hit.distanceTo(ray.ray.origin) : Infinity;
      if (!Number.isFinite(d)) d = v.view.roomHit(ray);
      if (Number.isFinite(d) && (!best || d < best.distance)) best = { actor, distance: d };
    }
    return best;
  }

  update(dt: number, zero: { x: number; y: number }) {
    if (!this.layout || this.layout.mode !== 'visit') return;
    const blocked = this.host.blockedCells();
    for (const v of this.visitors.values()) {
      // Update bubbles
      if (v.bubble && v.bubbleTimer > 0) {
        v.bubble.position.set(v.x, 1.55, v.z);
        v.bubbleTimer -= dt;
        if (v.bubbleTimer <= 0) {
          v.bubble.removeFromParent();
          (v.bubble.material as T.SpriteMaterial).dispose();
          v.bubbleTex?.dispose();
          v.bubble = undefined;
          v.bubbleTex = undefined;
        }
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

      if (!v.view) continue;
      const s = this.visitorSettings(v.actor);
      if (v.object.visible) {
        v.view.update(dt, s, zero, 0, v.state === 'idle');
      }

      // Periodic idle/walk speech bubbles
      if (v.state === 'idle' || v.state === 'walk') {
        v.bubbleCooldown -= dt;
        if (v.bubbleCooldown <= 0 && !v.bubble) {
          v.bubbleCooldown = 11 + Math.random() * 14;
          if (Math.random() < 0.55) {
            this.showBubble(v, IDLE_LINES[Math.floor(Math.random() * IDLE_LINES.length)], 3.4, false);
          }
        }
      }

      if (v.state === 'pat') {
        v.timer -= dt;
        if (v.timer <= 0 || v.view.finished) {
          v.state = 'idle';
          v.timer = 2.5 + Math.random() * 3;
          v.view.play('idle', s, true);
        }
      } else if (v.state === 'interact') {
        v.timer -= dt;
        if (v.timer <= 0) {
          this.leaveInteraction(v);
        }
      } else if (v.state === 'walk') {
        if (!v.path.length) {
          if (v.targetItemId && v.targetInteraction) {
            v.state = 'interact';
            v.timer = 14 + Math.random() * 12;
            v.object.visible = false;
            this.host.overrideFurniture(v.targetItemId, v.actor, v.targetInteraction);
          } else {
            v.state = 'idle';
            v.timer = 3 + Math.random() * 4.5;
            v.view.play('idle', s, true);
          }
        } else {
          const [txCell, tzCell] = v.path[0];
          const [tx, tz] = this.gridToWorld(txCell, tzCell);
          const dx = tx - v.x, dz = tz - v.z;
          const dist = Math.hypot(dx, dz);
          const speed = 1.15;
          if (dist <= speed * dt + 0.02) {
            v.x = tx; v.z = tz; v.gx = txCell; v.gz = tzCell;
            v.path.shift();
          } else {
            v.x += (dx / dist) * speed * dt;
            v.z += (dz / dist) * speed * dt;
            const targetYaw = Math.atan2(dx, dz);
            const delta = Math.atan2(Math.sin(targetYaw - v.yaw), Math.cos(targetYaw - v.yaw));
            v.yaw += Math.sign(delta) * Math.min(Math.abs(delta), dt * 7);
          }
          v.object.position.set(v.x, 0, v.z);
          v.object.rotation.y = v.yaw;
        }
      } else {
        // idle state
        v.timer -= dt;
        if (v.timer <= 0) {
          // 55% chance try walking to an available matching interactive furniture
          let planned = false;
          if (Math.random() < 0.58) {
            const target = this.chooseTargetFurniture(v, blocked);
            if (target) {
              const path = this.findPath([v.gx, v.gz], target.approach, blocked);
              if (path.length || (v.gx === target.approach[0] && v.gz === target.approach[1])) {
                this.reservedItems.set(target.item.id, v.actor);
                v.targetItemId = target.item.id;
                v.targetInteraction = target.interaction;
                v.path = path;
                v.state = 'walk';
                if (path.length && v.view.actions.has('walk')) v.view.play('walk', s, true);
                planned = true;
              }
            }
          }
          if (!planned) {
            const free = this.freeCells(blocked);
            if (free.length > 1) {
              const dest = free[Math.floor(Math.random() * free.length)];
              const path = this.findPath([v.gx, v.gz], dest, blocked);
              if (path.length) {
                v.path = path;
                v.state = 'walk';
                if (v.view.actions.has('walk')) v.view.play('walk', s, true);
                planned = true;
              }
            }
          }
          if (!planned) v.timer = 2.5 + Math.random() * 3;
        }
      }
    }
  }

  pause() {
    for (const v of this.visitors.values()) v.view?.audio.stop();
  }

  diagnostics() {
    return [...this.visitors.values()].map(v => ({
      actor: v.actor,
      state: v.state,
      pos: [+v.x.toFixed(2), +v.z.toFixed(2)],
      targetItemId: v.targetItemId || '',
      hasBubble: !!v.bubble,
    }));
  }

  private removeVisitor(actor: string, v: Visitor) {
    this.leaveInteraction(v);
    if (v.bubble) {
      v.bubble.removeFromParent();
      (v.bubble.material as T.SpriteMaterial).dispose();
      v.bubbleTex?.dispose();
    }
    for (const h of v.hearts) {
      h.sprite.removeFromParent();
      (h.sprite.material as T.SpriteMaterial).dispose();
    }
    v.object.removeFromParent();
    v.view?.dispose();
    this.visitors.delete(actor);
  }

  dispose() {
    this.disposed = true;
    for (const [actor, v] of [...this.visitors]) this.removeVisitor(actor, v);
    this.heartTex?.dispose();
    this.heartTex = undefined;
    this.group.clear();
    this.overlayGroup.clear();
  }
}
