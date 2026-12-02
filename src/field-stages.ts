import generatedData from './field-stages-generated.json';
import extraData from './field-stages-extra.json';
import nonbattleData from './field-stages-nonbattle.json';

export interface FieldObstacle {
  id: string;
  minX: number;
  maxX: number;
  minZ: number;
  maxZ: number;
}

export interface FieldPropPose {
  id: string;
  label: string;
  /** Official Unity PlayableDirector wrapMode: true = Loop, false = Hold (play once and clamp). */
  loop: boolean;
  /** Optional pose-specific stand point & facing yaw (e.g. left side for sitting vs right side for jumping onto Bed). */
  stand?: { x: number; z: number; yaw: number };
}

export interface FieldPropInteraction {
  base: string;
  label: string;
  actor: string;
  stand: { x: number; z: number; yaw: number };
  /** Official EndPoint facing yaw when exiting the interaction. */
  exitYaw?: number;
  /** 3-stage official timeline (start -> looping ing -> end on exit). */
  sequence?: { start: string; ing: string; end: string };
  /** Multiple selectable/cyclable poses (e.g. Bed Day00..Day03) with official wrapMode flags. */
  poses?: FieldPropPose[];
}

export interface FieldInspectSpot {
  id: string;
  label: string;
  /** Optional floor zone ID (e.g. '1F' / '2F') on multi-floor stages so actors only inspect spots on their own floor. */
  floorId?: string;
  /** Visual center of the object for clicking/proximity detection. */
  x: number;
  z: number;
  radius: number;
  /** Walkable point where the character stands to inspect. */
  standX: number;
  standZ: number;
  faceYaw: number;
  action: 'interact' | 'think' | 'get_item';
  lines: string[];
}

export interface FieldFloorZone {
  id: string;
  y: number;
  spawn: { x: number; z: number; yaw: number };
  walkBounds: { minX: number; maxX: number; minZ: number; maxZ: number };
  obstacles: FieldObstacle[];
  actors?: string[];
}

export interface FieldStageSpec {
  id: string;
  name: string;
  model: string;
  defaultActor: string;
  spawn: { x: number; z: number; yaw: number };
  walkBounds: { minX: number; maxX: number; minZ: number; maxZ: number };
  framingBounds: { min: [number, number, number]; max: [number, number, number] };
  /** Optional unclipped framing bounds for tall/large outdoor landmarks (e.g. Millennium Tower) when auto-expand is enabled. */
  fullFramingBounds?: { min: [number, number, number]; max: [number, number, number] };
  /** Optional unmodified raw Unity stage GLB (uncropped / full original walls) when user enables "恢复原版场景". */
  rawModel?: string;
  rawFramingBounds?: { min: [number, number, number]; max: [number, number, number] };
  rawDescription?: string;
  /** Optional multi-floor zones (e.g. Carrier Lobby 1F lounge + 2F kitchen balcony). */
  floorZones?: FieldFloorZone[];
  /** Baked scene time-of-day / ambient lighting preset so characters and interactive props match night/dim exploration stages. */
  lightingPreset?: 'night' | 'dim' | 'evening' | 'day';
  /** Exploration-stage-specific idle bubble lines (replaces generic cafe chatter on Field maps). */
  idleLines?: string[];
  obstacles: FieldObstacle[];
  propInteractions: FieldPropInteraction[];
  inspectSpots: FieldInspectSpot[];
}

export const FIELD_STAGES: Record<string, FieldStageSpec> = {
  field_833_zone01_stage: {
    id: 'field_833_zone01_stage',
    name: '日奈的卧室（睡衣探索）',
    model: 'field_833_zone01_stage.glb',
    defaultActor: 'hina_pajamas',
    // Official Field_DesignLevel_83300500 PlayerStart (rotated +180°Y so -X & -Z solid walls open cleanly to camera)
    spawn: { x: 0.72, z: -1.85, yaw: -Math.PI * 0.2 },
    walkBounds: { minX: -1.32, maxX: 1.32, minZ: -2.70, maxZ: 2.72 },
    framingBounds: { min: [-2.15, -0.25, -3.52], max: [1.65, 3.35, 3.05] },
    lightingPreset: 'night',
    idleLines: [
      '呼……终于可以稍微喘口气了。',
      '明天的演出筹备，还差一点呢…',
      '窗外的夜空好安静。',
      '再稍微休息一会儿吧…',
      '睡衣果然比制服轻松多了。',
    ],
    // Exact official Unity BoxColliders from Field_833_Zone01.unity (centered + rotated +180°Y).
    // Note: official back wall Cube_12 ends at z=-2.923; StartPoint/EndPoint for Windowsofa (-0.73, -2.67) is open walkable floor.
    obstacles: [
      { id: 'dressingtable', minX: -1.62, maxX: -1.08, minZ: 1.85, maxZ: 2.35 },
      { id: 'bed', minX: -1.78, maxX: -0.22, minZ: 0.40, maxZ: 1.75 },
      { id: 'wastebasket', minX: -1.82, maxX: -1.42, minZ: -0.40, maxZ: -0.07 },
      { id: 'desk', minX: -1.70, maxX: -1.16, minZ: -1.80, maxZ: -0.30 },
      { id: 'desk_chair', minX: -0.96, maxX: -0.24, minZ: -1.38, maxZ: -0.60 },
      { id: 'bookcase', minX: -1.78, maxX: -1.24, minZ: -3.12, maxZ: -1.62 },
      { id: 'hanger', minX: 0.52, maxX: 1.68, minZ: -3.02, maxZ: -2.36 },
    ],
    propInteractions: [
      {
        base: 'bedroom_bed',
        label: '卧室床',
        actor: 'hina_pajamas',
        stand: { x: -0.82, z: 2.02, yaw: Math.PI },
        exitYaw: 0,
        poses: [
          { id: 'bedroom_bed_day00_ing', label: '坐卧入睡', loop: false, stand: { x: -0.82, z: 2.02, yaw: Math.PI } },
          { id: 'bedroom_bed_day01_ing', label: '安睡', loop: true, stand: { x: -0.82, z: 2.02, yaw: Math.PI } },
          { id: 'bedroom_bed_day02_ing', label: '跳上床躺下', loop: false, stand: { x: -0.82, z: 0.14, yaw: 0 } },
          { id: 'bedroom_bed_day03_ing', label: '坐姿休息', loop: true, stand: { x: -0.82, z: 2.02, yaw: Math.PI } },
        ],
      },
      {
        base: 'bedroom_windowsofa',
        label: '窗边沙发',
        actor: 'hina_pajamas',
        // Official Field_833_Zone01 StartPoint=(-0.731, -2.672) facing -Z, EndPoint=(-0.731, -2.672) facing +Z
        stand: { x: -0.73, z: -2.67, yaw: Math.PI },
        exitYaw: 0,
        sequence: {
          start: 'bedroom_windowsofa_start',
          ing: 'bedroom_windowsofa_ing',
          end: 'bedroom_windowsofa_end',
        },
      },
    ],
    inspectSpots: [
      {
        id: 'desk',
        label: '书桌',
        x: -1.30,
        z: -1.05,
        radius: 0.72,
        standX: 0.12,
        standZ: -1.00,
        faceYaw: -Math.PI / 2,
        action: 'think',
        lines: [
          '风纪委员会的文件…都处理完了吗？',
          '桌上的乐谱，明天还要再练一遍呢…',
          '稍微整理一下桌面再休息吧。',
        ],
      },
      {
        id: 'bookcase',
        label: '书架',
        x: -1.45,
        z: -2.15,
        radius: 0.65,
        standX: -0.92,
        standZ: -1.80,
        faceYaw: -Math.PI * 0.65,
        action: 'interact',
        lines: [
          '校规汇编和乐谱都好好收在这里。',
          '睡前随便翻一页吧…唔，有点困了。',
        ],
      },
      {
        id: 'dressingtable',
        label: '梳妆台',
        x: -1.35,
        z: 2.08,
        radius: 0.68,
        standX: -0.65,
        standZ: 2.10,
        faceYaw: -Math.PI / 2,
        action: 'interact',
        lines: [
          '镜子里的睡衣…还好没有被别人看到。',
          '头发有点乱了，待会儿梳顺一点吧。',
        ],
      },
      {
        id: 'hanger',
        label: '衣架',
        x: 1.08,
        z: -2.68,
        radius: 0.65,
        standX: 0.96,
        standZ: -1.98,
        faceYaw: Math.PI,
        action: 'interact',
        lines: [
          '明天的服装已经提前挂好了。',
          '派对演出可不能出任何差错呢…',
        ],
      },
      {
        id: 'door',
        label: '卧室门',
        x: 1.55,
        z: -1.85,
        radius: 0.65,
        standX: 1.15,
        standZ: -1.75,
        faceYaw: Math.PI / 2,
        action: 'think',
        lines: [
          '走廊外面已经安静下来了…',
          '今晚就先在房间里好好放松一下吧。',
        ],
      },
    ],
  },
  ...((generatedData as unknown as { stages: Record<string, FieldStageSpec> }).stages),
  ...((extraData as unknown as { stages: Record<string, FieldStageSpec> }).stages),
  ...((nonbattleData as unknown as { stages: Record<string, FieldStageSpec> }).stages),
};

export function getFieldStage(id?: string): FieldStageSpec | undefined {
  return id ? FIELD_STAGES[id] : undefined;
}

/** True only for scenes that actually contain a tall landmark clipped by default framing (e.g. Millennium Tower). */
export function hasTallBuildingView(stage?: FieldStageSpec): boolean {
  if (!stage?.fullFramingBounds) return false;
  return (stage.fullFramingBounds.max[1] - stage.framingBounds.max[1]) > 1.5;
}

/** Resolve the floor-scoped navigation stage & elevation Y for a given actor on single- or multi-floor stages. */
export function resolveFieldZoneForActor(
  stage: FieldStageSpec,
  actor?: string,
): { stage: FieldStageSpec; y: number; zone?: FieldFloorZone } {
  const zones = stage.floorZones;
  if (!zones?.length) return { stage, y: 0 };
  const zone = (actor ? zones.find(z => z.actors?.includes(actor)) : undefined) || zones[0];
  return {
    stage: {
      ...stage,
      spawn: zone.spawn,
      walkBounds: zone.walkBounds,
      obstacles: zone.obstacles,
    },
    y: zone.y,
    zone,
  };
}

export function isWalkableOnFieldStage(stage: FieldStageSpec, x: number, z: number, radius = 0.22): boolean {
  const b = stage.walkBounds;
  if (x < b.minX || x > b.maxX || z < b.minZ || z > b.maxZ) return false;
  for (const o of stage.obstacles) {
    if (x >= o.minX - radius && x <= o.maxX + radius && z >= o.minZ - radius && z <= o.maxZ + radius) {
      return false;
    }
  }
  return true;
}

export function nearestWalkablePoint(stage: FieldStageSpec, x: number, z: number, radius = 0.22): { x: number; z: number } {
  const b = stage.walkBounds;
  const cx = Math.max(b.minX, Math.min(b.maxX, x));
  const cz = Math.max(b.minZ, Math.min(b.maxZ, z));
  if (isWalkableOnFieldStage(stage, cx, cz, radius)) return { x: cx, z: cz };
  // Spiral search at 0.14m steps for closest walkable coordinate
  for (let r = 0.14; r <= 2.4; r += 0.14) {
    let best: { x: number; z: number; d: number } | undefined;
    const steps = Math.max(12, Math.round(r * 24));
    for (let i = 0; i < steps; i++) {
      const a = (i / steps) * Math.PI * 2;
      const px = Math.max(b.minX, Math.min(b.maxX, cx + Math.cos(a) * r));
      const pz = Math.max(b.minZ, Math.min(b.maxZ, cz + Math.sin(a) * r));
      if (!isWalkableOnFieldStage(stage, px, pz, radius)) continue;
      const d = Math.hypot(px - x, pz - z);
      if (!best || d < best.d) best = { x: px, z: pz, d };
    }
    if (best) return { x: best.x, z: best.z };
  }
  return { x: stage.spawn.x, z: stage.spawn.z };
}

/** Smooth wall/obstacle sliding for real-time WASD / arrow movement. */
export function resolveFieldCollision(
  stage: FieldStageSpec,
  fromX: number,
  fromZ: number,
  toX: number,
  toZ: number,
  radius = 0.22,
): { x: number; z: number } {
  const b = stage.walkBounds;
  const nx = Math.max(b.minX, Math.min(b.maxX, toX));
  const nz = Math.max(b.minZ, Math.min(b.maxZ, toZ));
  if (isWalkableOnFieldStage(stage, nx, nz, radius)) return { x: nx, z: nz };
  if (isWalkableOnFieldStage(stage, nx, fromZ, radius)) return { x: nx, z: fromZ };
  if (isWalkableOnFieldStage(stage, fromX, nz, radius)) return { x: fromX, z: nz };
  return { x: fromX, z: fromZ };
}

function lineClear(stage: FieldStageSpec, ax: number, az: number, bx: number, bz: number, radius: number): boolean {
  const dist = Math.hypot(bx - ax, bz - az);
  const steps = Math.max(2, Math.ceil(dist / 0.10));
  for (let i = 1; i < steps; i++) {
    const t = i / steps;
    if (!isWalkableOnFieldStage(stage, ax + (bx - ax) * t, az + (bz - az) * t, radius)) return false;
  }
  return true;
}

/** Fine-grid (0.20m) 8-way A* with line-of-sight string-pulling for smooth NavMesh-like movement. */
export function findFieldPath(
  stage: FieldStageSpec,
  startX: number,
  startZ: number,
  goalX: number,
  goalZ: number,
  radius = 0.22,
): Array<[number, number]> {
  const goal = nearestWalkablePoint(stage, goalX, goalZ, radius);
  if (Math.hypot(goal.x - startX, goal.z - startZ) < 0.06) return [];
  if (lineClear(stage, startX, startZ, goal.x, goal.z, radius)) return [[goal.x, goal.z]];

  const step = 0.20;
  const b = stage.walkBounds;
  const cols = Math.max(2, Math.ceil((b.maxX - b.minX) / step) + 1);
  const rows = Math.max(2, Math.ceil((b.maxZ - b.minZ) / step) + 1);
  const toGrid = (x: number, z: number): [number, number] => [
    Math.max(0, Math.min(cols - 1, Math.round((x - b.minX) / step))),
    Math.max(0, Math.min(rows - 1, Math.round((z - b.minZ) / step))),
  ];
  const toWorld = (gx: number, gz: number): [number, number] => [
    Math.min(b.maxX, b.minX + gx * step),
    Math.min(b.maxZ, b.minZ + gz * step),
  ];

  const startPt = nearestWalkablePoint(stage, startX, startZ, radius);
  const [sx, sz] = toGrid(startPt.x, startPt.z);
  const [tx, tz] = toGrid(goal.x, goal.z);
  const idx = (gx: number, gz: number) => gz * cols + gx;
  const sIdx = idx(sx, sz), tIdx = idx(tx, tz);

  const gScore = new Float32Array(cols * rows).fill(Infinity);
  const came = new Int32Array(cols * rows).fill(-1);
  const closed = new Uint8Array(cols * rows);
  const open: Array<{ i: number; gx: number; gz: number; f: number }> = [];
  gScore[sIdx] = 0;
  open.push({ i: sIdx, gx: sx, gz: sz, f: Math.hypot(tx - sx, tz - sz) });

  const dirs: Array<[number, number, number]> = [
    [1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1],
    [1, 1, Math.SQRT2], [1, -1, Math.SQRT2], [-1, 1, Math.SQRT2], [-1, -1, Math.SQRT2],
  ];

  let found = false;
  while (open.length) {
    let bestK = 0;
    for (let k = 1; k < open.length; k++) if (open[k].f < open[bestK].f) bestK = k;
    const cur = open.splice(bestK, 1)[0];
    if (cur.i === tIdx) { found = true; break; }
    if (closed[cur.i]) continue;
    closed[cur.i] = 1;
    const cg = gScore[cur.i];

    for (const [dx, dz, cost] of dirs) {
      const nx = cur.gx + dx, nz = cur.gz + dz;
      if (nx < 0 || nx >= cols || nz < 0 || nz >= rows) continue;
      const ni = idx(nx, nz);
      if (closed[ni]) continue;
      const [wx, wz] = toWorld(nx, nz);
      if (ni !== tIdx && !isWalkableOnFieldStage(stage, wx, wz, radius)) continue;
      if (dx !== 0 && dz !== 0) {
        const [wx1, wz1] = toWorld(cur.gx + dx, cur.gz);
        const [wx2, wz2] = toWorld(cur.gx, cur.gz + dz);
        if (!isWalkableOnFieldStage(stage, wx1, wz1, radius) || !isWalkableOnFieldStage(stage, wx2, wz2, radius)) continue;
      }
      const ng = cg + cost;
      if (ng < gScore[ni]) {
        gScore[ni] = ng;
        came[ni] = cur.i;
        open.push({ i: ni, gx: nx, gz: nz, f: ng + Math.hypot(tx - nx, tz - nz) });
      }
    }
  }

  if (!found) return [[goal.x, goal.z]];
  const raw: Array<[number, number]> = [];
  for (let c = tIdx; c !== -1 && c !== sIdx; c = came[c]) {
    raw.push(toWorld(c % cols, Math.floor(c / cols)));
  }
  raw.reverse();
  if (raw.length) raw[raw.length - 1] = [goal.x, goal.z];
  else raw.push([goal.x, goal.z]);

  // String-pull smoothing so path is natural straight segments
  const smooth: Array<[number, number]> = [];
  let ax = startX, az = startZ, i = 0;
  while (i < raw.length) {
    let farthest = i;
    for (let j = raw.length - 1; j > i; j--) {
      if (lineClear(stage, ax, az, raw[j][0], raw[j][1], radius)) {
        farthest = j;
        break;
      }
    }
    smooth.push(raw[farthest]);
    ax = raw[farthest][0];
    az = raw[farthest][1];
    i = farthest + 1;
  }
  return smooth;
}
