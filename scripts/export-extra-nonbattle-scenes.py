"""Export ALL missing non-battle 3D scenes from official Blue Archive bundles:
  - IAWorldRaid Carrier (5 stages): Bridge (Day / Sunset / Night), Hangar, Lobby
  - Minigame DreamMaker (2 stages): Band Rehearsal Room (Ensemble & Dessert Tea)
  - Minigame Shooting (1 stage): Old Mansion Courtyard (mb_03_oldmansion_p01_d)
  - Minigame Defense (1 stage): Seaside Beach Defense (db_02_beachstage_08)
  - Minigame Janken (2 stages): Janken Arena (Day & Night)

Also exports unmodified `<stageId>_raw.glb` variants for all processed scenes
(cropped or wall/roof-edited) so users can toggle "恢复原版场景" cleanly.

Outputs:
  - furniture/models/<stageId>.glb (11 GLBs) + <stageId>_raw.glb (6 raw GLBs)
  - src/field-stages-nonbattle.json
  - Updates src/cafe-presets.json & furniture/catalog.json cleanly
"""
import copy
import glob
import io
import json
import math
import os
import pathlib
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
import UnityPy
from UnityPy.export.MeshExporter import MeshHandler

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import save

ROOT = pathlib.Path(__file__).resolve().parents[1]
SEL = ROOT / '.assets' / 'selected'
R98_MINI = ROOT / '.assets' / 'r98' / 'minigames'
OUT_MODELS = ROOT / 'furniture' / 'models'
OUT_JSON = ROOT / 'src' / 'field-stages-nonbattle.json'

# Build cab -> local bundle path lookup
CAB_MAP = {}
for idx_p in [ROOT / '.assets/cab-index.json', ROOT / '.assets/r97/cab-index.json']:
    if idx_p.exists():
        raw = json.loads(idx_p.read_text(encoding='utf8'))
        src = raw.get('cabs', raw)
        for k, v in src.items():
            bn = v[1] if isinstance(v, list) else os.path.basename(str(v))
            fp = SEL / bn
            if fp.exists():
                CAB_MAP[k.lower()] = fp
loc_idx = ROOT / '.assets/local-cab-index.json'
if loc_idx.exists():
    for k, v in json.loads(loc_idx.read_text(encoding='utf8')).get('cabs', {}).items():
        fp = SEL / os.path.basename(str(v))
        if fp.exists():
            CAB_MAP[k.lower()] = fp


def collect_deps(root_bundles, max_depth=3):
    found = []
    seen = set()
    queue = [pathlib.Path(b) for b in root_bundles]
    for _ in range(max_depth + 1):
        nxt = []
        for bp in queue:
            key = str(bp).lower()
            if key in seen or not bp.exists():
                continue
            seen.add(key)
            found.append(bp)
            try:
                env = UnityPy.load(str(bp))
                for sf in env.cabs.values():
                    for ext in getattr(sf, 'externals', []):
                        cab = ext.path.split('/')[-1].lower()
                        dep = CAB_MAP.get(cab)
                        if dep and 'audio' not in dep.name.lower() and 'spine' not in dep.name.lower():
                            if str(dep).lower() not in seen:
                                nxt.append(dep)
            except Exception:
                pass
        queue = nxt
        if not queue:
            break
    return found


def quat_to_mat3(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=np.float64)


def local_mat(t):
    lp = np.array([t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z], dtype=np.float64)
    lr = (t.m_LocalRotation.x, t.m_LocalRotation.y, t.m_LocalRotation.z, t.m_LocalRotation.w)
    ls = np.array([t.m_LocalScale.x, t.m_LocalScale.y, t.m_LocalScale.z], dtype=np.float64)
    lm = np.eye(4, dtype=np.float64)
    lm[:3, :3] = quat_to_mat3(lr) * ls[None, :]
    lm[:3, 3] = lp
    return lm


def decode_mesh(mesh_obj):
    m = mesh_obj.read()
    mh = MeshHandler(m)
    mh.process()
    if not mh.m_Vertices:
        return None, None, None, []
    raw_pos = np.array(mh.m_Vertices, dtype=np.float32)
    pos = raw_pos.reshape(-1, 3) if raw_pos.ndim == 1 else raw_pos[:, :3]
    vcount = len(pos)

    def to_vec(seq, dims):
        if not seq:
            return None
        a = np.array(seq, dtype=np.float32)
        if a.size == 0 or a.size % vcount != 0:
            return None
        c = a.size // vcount
        if c < dims:
            return None
        return a.reshape(vcount, c)[:, :dims]

    nrm = to_vec(mh.m_Normals, 3)
    uv0 = to_vec(mh.m_UV0, 2)
    submeshes = []
    for sm_tris in mh.get_triangles():
        if sm_tris:
            submeshes.append(np.array(sm_tris, dtype=np.uint32).reshape(-1))
        else:
            submeshes.append(np.empty(0, dtype=np.uint32))
    return pos, nrm, uv0, submeshes


def is_outline_name(name: str) -> bool:
    nl = name.lower()
    return nl.endswith('_ol') or '_ol_' in nl or nl.startswith('ol_')


def make_sky_clouds_png(mode: str, w=512, h=256) -> bytes:
    """Create a crisp high-altitude sky + clouds backdrop matching official Carrier Bridge Day/Sunset/Night."""
    img = Image.new('RGB', (w, h))
    px = np.zeros((h, w, 3), dtype=np.float32)
    ys = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]

    if mode == 'day':
        top = np.array([56, 138, 224], dtype=np.float32)
        mid = np.array([122, 194, 246], dtype=np.float32)
        bot = np.array([218, 242, 255], dtype=np.float32)
    elif mode == 'sunset':
        top = np.array([58, 62, 128], dtype=np.float32)
        mid = np.array([212, 118, 108], dtype=np.float32)
        bot = np.array([255, 198, 124], dtype=np.float32)
    else:  # night
        top = np.array([12, 20, 52], dtype=np.float32)
        mid = np.array([24, 40, 88], dtype=np.float32)
        bot = np.array([46, 70, 126], dtype=np.float32)

    t1 = np.clip(ys / 0.55, 0.0, 1.0)
    t2 = np.clip((ys - 0.55) / 0.45, 0.0, 1.0)
    grad = np.where(ys < 0.55, top * (1 - t1) + mid * t1, mid * (1 - t2) + bot * t2)
    px[:] = grad[:, None, :]
    img = Image.fromarray(np.clip(px, 0, 255).astype(np.uint8), 'RGB').convert('RGBA')

    # Stars for night sky
    if mode == 'night':
        rng = np.random.default_rng(42)
        draw = ImageDraw.Draw(img)
        for _ in range(110):
            sx = int(rng.integers(4, w - 4))
            sy = int(rng.integers(4, int(h * 0.65)))
            r = int(rng.choice([1, 1, 1, 2]))
            br = int(rng.integers(170, 255))
            draw.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(br, br, 255, 220))

    # Layered soft cumulus cloud bank
    cloud_layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    cdraw = ImageDraw.Draw(cloud_layer)
    if mode == 'day':
        c_shadow = (176, 208, 236, 175)
        c_lit = (255, 255, 255, 235)
    elif mode == 'sunset':
        c_shadow = (154, 86, 116, 185)
        c_lit = (255, 212, 162, 230)
    else:
        c_shadow = (38, 56, 102, 165)
        c_lit = (98, 128, 178, 195)

    puffs = [
        (45, 195, 75, 42), (120, 185, 92, 48), (210, 202, 86, 44), (305, 182, 98, 52),
        (395, 196, 88, 46), (470, 190, 76, 40),
        (82, 138, 62, 28), (168, 115, 58, 24), (275, 132, 74, 30), (382, 118, 64, 26),
        (455, 140, 56, 24), (25, 148, 52, 22),
    ]
    for cx, cy, rx, ry in puffs:
        cdraw.ellipse((cx - rx, cy - ry + 8, cx + rx, cy + ry + 10), fill=c_shadow)
        cdraw.ellipse((cx - rx * 0.92, cy - ry, cx + rx * 0.92, cy + ry * 0.85), fill=c_lit)

    # Horizon cloud sea band
    cdraw.rectangle((0, int(h * 0.78), w, h), fill=c_lit)
    cloud_layer = cloud_layer.filter(ImageFilter.GaussianBlur(radius=5.0))
    out = Image.alpha_composite(img, cloud_layer).convert('RGB')
    buf = io.BytesIO()
    out.save(buf, format='PNG', optimize=True)
    return buf.getvalue()


def make_uv_sphere(cx, cy, cz, r, lat=10, lon=14):
    verts = []
    tris = []
    for i in range(lat + 1):
        phi = math.pi * i / lat
        sp, cp = math.sin(phi), math.cos(phi)
        for j in range(lon + 1):
            theta = 2.0 * math.pi * j / lon
            verts.append([cx + r * sp * math.cos(theta), cy + r * cp, cz + r * sp * math.sin(theta)])
    stride = lon + 1
    for i in range(lat):
        for j in range(lon):
            a = i * stride + j
            b = a + stride
            tris.append([a, b, a + 1])
            tris.append([a + 1, b, b + 1])
    return np.array(verts, dtype=np.float32), np.array(tris, dtype=np.uint16)


LOBBY_EXTRA_PATTERNS = [
    '*iaworldraid-presets-*4120944989*',
    '*iaworldraid-cafe-*materials*',
    '*iaworldraid-cafe-*meshes*',
    '*iaworldraid-cafe-*textures*',
    '*event088_gamingspace*materials*',
    '*event088_gamingspace*meshes*',
    '*event088_gamingspace*textures*',
    '*event088_simplekitchen*materials*',
    '*event088_simplekitchen*meshes*',
    '*event088_simplekitchen*textures*',
    '*event088_gamemachine*',
    '*event089_multitable*textures*',
    '*carrier-vendingmachine*',
    '*carrier-door_01*materials*',
    '*carrier-door_01*meshes*',
    '*carrier-door_01*textures*',
]


SCENES = [
    # ===== IAWorldRaid Carrier (5 scenes) =====
    {
        'group': 'iaworldraid',
        'bundle': 'iaworldraid-artlevel-_mxload-prefabs-2026-01-04_assets_all_1352053711.bundle',
        'kind': 'prefab',
        'containerMatch': 'ia_artlevel_day.prefab',
        'subtree': 'Carrier_Bridge_Day',
        'presetId': 'official-carrier-bridge-day',
        'stageId': 'carrier_bridge_day_stage',
        'name': '母舰场景：飞空母舰 · 舰桥（白天）',
        'stageName': '飞空母舰 · 舰桥（白天）',
        'defaultActor': 'momoi_coat',
        'visitors': ['momoi_coat', 'himari_battle', 'midori_coat', 'aris_battle', 'kei', 'rio_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad'},
        'floorKeywords': ('floor', 'bridge', 'deck', 'ground'),
        'explicitWalkBounds': {'minX': -2.85, 'maxX': 2.85, 'minZ': -2.95, 'maxZ': 2.55},
        'explicitSpawn': {'x': 1.45, 'z': -0.35, 'yaw': -0.4},
        'explicitObstacles': [
            {'id': 'bridge_center_chair', 'minX': -0.82, 'maxX': 0.82, 'minZ': 0.05, 'maxZ': 1.65},
            {'id': 'bridge_front_console', 'minX': -2.95, 'maxX': 2.95, 'minZ': 2.35, 'maxZ': 4.10},
            {'id': 'bridge_left_console', 'minX': -3.85, 'maxX': -2.65, 'minZ': -3.20, 'maxZ': 2.60},
            {'id': 'bridge_right_console', 'minX': 2.65, 'maxX': 3.85, 'minZ': -3.20, 'maxZ': 2.60},
        ],
        'inspectSpots': [
            {'id': 'bridge_helm', 'label': '主指挥控制台', 'x': 0.0, 'z': 2.8, 'radius': 0.9, 'standX': 0.0, 'standZ': 2.05, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['舰桥主控台一切正常，航向稳定！', '仪表盘上的航线数据清晰可见 ♪']},
            {'id': 'bridge_left_radar', 'label': '左侧雷达终端', 'x': -3.1, 'z': -0.4, 'radius': 0.85, 'standX': -2.25, 'standZ': -0.4, 'faceYaw': -1.57, 'action': 'think', 'lines': ['雷达扫描范围清空，空域一切安全。', '让我确认一下周围的云层高度…']},
            {'id': 'bridge_right_radar', 'label': '右侧通信终端', 'x': 3.1, 'z': -0.4, 'radius': 0.85, 'standX': 2.25, 'standZ': -0.4, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['已收到千禧年本部发来的联络信号！', '通信频道畅通无阻 ♪']},
            {'id': 'bridge_captain_seat', 'label': '舰长席', 'x': 0.0, 'z': 0.85, 'radius': 0.85, 'standX': 1.25, 'standZ': 0.85, 'faceYaw': -1.57, 'action': 'interact', 'lines': ['舰长席的视野能把整个舰桥尽收眼底呢！', '老师，指挥席已经为您准备好啦。']},
        ],
        'idleLines': ['这里是飞空母舰的舰桥！视野真开阔！', '小桃也要帮忙看雷达屏幕哦 ♪', '云海上面飞行的感觉真棒！'],
    },
    {
        'group': 'iaworldraid',
        'bundle': 'iaworldraid-artlevel-_mxload-prefabs-2026-01-04_assets_all_1352053711.bundle',
        'kind': 'prefab',
        'containerMatch': 'ia_artlevel_sunset.prefab',
        'subtree': 'Carrier_Bridge_Sunset',
        'presetId': 'official-carrier-bridge-sunset',
        'stageId': 'carrier_bridge_sunset_stage',
        'name': '母舰场景：飞空母舰 · 舰桥（黄昏）',
        'stageName': '飞空母舰 · 舰桥（黄昏）',
        'defaultActor': 'momoi_coat',
        'lightingPreset': 'dim',
        'visitors': ['momoi_coat', 'himari_battle', 'midori_coat', 'aris_battle', 'kei', 'rio_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad'},
        'floorKeywords': ('floor', 'bridge', 'deck', 'ground'),
        'explicitWalkBounds': {'minX': -2.85, 'maxX': 2.85, 'minZ': -2.95, 'maxZ': 2.55},
        'explicitSpawn': {'x': 1.45, 'z': -0.35, 'yaw': -0.4},
        'explicitObstacles': [
            {'id': 'bridge_center_chair', 'minX': -0.82, 'maxX': 0.82, 'minZ': 0.05, 'maxZ': 1.65},
            {'id': 'bridge_front_console', 'minX': -2.95, 'maxX': 2.95, 'minZ': 2.35, 'maxZ': 4.10},
            {'id': 'bridge_left_console', 'minX': -3.85, 'maxX': -2.65, 'minZ': -3.20, 'maxZ': 2.60},
            {'id': 'bridge_right_console', 'minX': 2.65, 'maxX': 3.85, 'minZ': -3.20, 'maxZ': 2.60},
        ],
        'inspectSpots': [
            {'id': 'bridge_helm', 'label': '主指挥控制台', 'x': 0.0, 'z': 2.8, 'radius': 0.9, 'standX': 0.0, 'standZ': 2.05, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['黄昏巡航模式运行稳定，准备切换夜间照明。', '夕阳映在主控台上好温暖呀 ♪']},
            {'id': 'bridge_left_radar', 'label': '左侧雷达终端', 'x': -3.1, 'z': -0.4, 'radius': 0.85, 'standX': -2.25, 'standZ': -0.4, 'faceYaw': -1.57, 'action': 'think', 'lines': ['傍晚的气流变化有点明显，稍微修正下航向吧。', '雷达回波正常，没有异常目标。']},
            {'id': 'bridge_right_radar', 'label': '右侧通信终端', 'x': 3.1, 'z': -0.4, 'radius': 0.85, 'standX': 2.25, 'standZ': -0.4, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['正在整理今天的航行日志…', '大家今天的作战都很出色！']},
        ],
        'idleLines': ['夕阳把舰桥照得暖洋洋的呢…', '今天的作战也辛苦大家啦！', '再看一会儿晚霞吧 ♪'],
    },
    {
        'group': 'iaworldraid',
        'bundle': 'iaworldraid-artlevel-_mxload-prefabs-2026-01-04_assets_all_1352053711.bundle',
        'kind': 'prefab',
        'containerMatch': 'ia_artlevel_night.prefab',
        'subtree': 'Carrier_Bridge_Night',
        'presetId': 'official-carrier-bridge-night',
        'stageId': 'carrier_bridge_night_stage',
        'name': '母舰场景：飞空母舰 · 舰桥（夜晚）',
        'stageName': '飞空母舰 · 舰桥（夜晚）',
        'defaultActor': 'momoi_coat',
        'lightingPreset': 'night',
        'visitors': ['momoi_coat', 'himari_battle', 'midori_coat', 'aris_battle', 'kei', 'rio_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad'},
        'floorKeywords': ('floor', 'bridge', 'deck', 'ground'),
        'explicitWalkBounds': {'minX': -2.85, 'maxX': 2.85, 'minZ': -2.95, 'maxZ': 2.55},
        'explicitSpawn': {'x': 1.45, 'z': -0.35, 'yaw': -0.4},
        'explicitObstacles': [
            {'id': 'bridge_center_chair', 'minX': -0.82, 'maxX': 0.82, 'minZ': 0.05, 'maxZ': 1.65},
            {'id': 'bridge_front_console', 'minX': -2.95, 'maxX': 2.95, 'minZ': 2.35, 'maxZ': 4.10},
            {'id': 'bridge_left_console', 'minX': -3.85, 'maxX': -2.65, 'minZ': -3.20, 'maxZ': 2.60},
            {'id': 'bridge_right_console', 'minX': 2.65, 'maxX': 3.85, 'minZ': -3.20, 'maxZ': 2.60},
        ],
        'inspectSpots': [
            {'id': 'bridge_helm', 'label': '夜间主控台', 'x': 0.0, 'z': 2.8, 'radius': 0.9, 'standX': 0.0, 'standZ': 2.05, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['夜间自动驾驶模式稳定运行中…', '仪表灯在夜里看起来格外醒目呢。']},
            {'id': 'bridge_left_radar', 'label': '夜航雷达终端', 'x': -3.1, 'z': -0.4, 'radius': 0.85, 'standX': -2.25, 'standZ': -0.4, 'faceYaw': -1.57, 'action': 'think', 'lines': ['夜空很平静，没有任何敌方信号。', '稍微检查一下能耗曲线吧…']},
            {'id': 'bridge_right_radar', 'label': '值班通信台', 'x': 3.1, 'z': -0.4, 'radius': 0.85, 'standX': 2.25, 'standZ': -0.4, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['深夜值班记录已更新，老师晚安。', '随时保持待命状态 ♪']},
        ],
        'idleLines': ['夜航值班中！舰桥的仪表灯亮晶晶的。', '星空下的云海好安静呀…', '老师，晚上也要注意休息哦。'],
    },
    {
        'group': 'iaworldraid',
        'bundle': 'iaworldraid-artlevel-_mxload-prefabs-2026-01-04_assets_all_1352053711.bundle',
        'kind': 'prefab',
        'containerMatch': 'ia_artlevel_day.prefab',
        'subtree': 'Carrier_Hangar',
        'presetId': 'official-carrier-hangar',
        'stageId': 'carrier_hangar_stage',
        'name': '母舰场景：飞空母舰 · 机库',
        'stageName': '飞空母舰 · 机库',
        'defaultActor': 'midori_coat',
        'lightingPreset': 'dim',
        'visitors': ['midori_coat', 'rio_battle', 'himari_battle', 'eimi_battle', 'toki_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV', 'FX', 'on_off'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'sb_hangar_01_background_temp', 'sb_hangar_01_background_switch'},
        'rawKeepNames': {'sb_hangar_01_background_switch'},
        'rawDescription': '恢复原版机库背景围墙结构',
        'floorKeywords': ('avantguard', 'box_01', 'desk_01'),
        'floorUseMinY': True,
        'explicitWalkBounds': {'minX': -4.5, 'maxX': 1.75, 'minZ': -3.9, 'maxZ': 4.2},
        'explicitSpawn': {'x': 0.5, 'z': 1.8, 'yaw': -0.8},
        'autoObstacles': True,
        'obstacleSkipKeywords': ('wall', 'floor', 'ground', 'ceiling', 'light', 'stair', 'background', 'ev_01', 'pillar'),
        'inspectSpots': [
            {'id': 'hangar_avantguard', 'label': '先锋君整备位', 'x': -1.3, 'z': -0.2, 'radius': 1.1, 'standX': 0.65, 'standZ': -0.2, 'faceYaw': -1.57, 'action': 'interact', 'lines': ['先锋君的装甲与驱动单元运转良好！', '再检查一下能量回路吧…']},
            {'id': 'hangar_desk', 'label': '整备终端桌', 'x': -1.0, 'z': -4.6, 'radius': 1.0, 'standX': -0.9, 'standZ': -3.45, 'faceYaw': 3.14, 'action': 'think', 'lines': ['这里记录着母舰全部装备的维护清单。', '下次出击的补给已经核对完毕 ♪']},
            {'id': 'hangar_crates', 'label': '装备补给箱', 'x': 2.35, 'z': 1.2, 'radius': 0.9, 'standX': 1.35, 'standZ': 1.2, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['备用零件整整齐齐地码好了呢。', '随时都可以紧急更换装备！']},
        ],
        'idleLines': ['机库里停着先锋君和强化舱呢…', '装备的整备状态都很良好。', '姐姐又跑到舰桥那边去了吗？'],
    },
    {
        'group': 'iaworldraid',
        'bundle': 'iaworldraid-artlevel-_mxload-prefabs-2026-01-04_assets_all_1352053711.bundle',
        'kind': 'prefab',
        'containerMatch': 'ia_artlevel_day.prefab',
        'subtree': 'Carrier_Lobby',
        'extraPrefabMatch': 'carrier_prop_lobbypackage.prefab',
        'extraSkipSubtrees': {'GuideLine', 'AreaCollider', 'Carrier_Lobby_Open', 'FX', 'FX_Carrier_Lobby_Door', 'FX_my_carrier_01_vendingmachine_01', 'FX_Carrier_TestProp_GameMachine_01', 'Carrier_FX_Sparkle', 'Procedures', 'Flags'},
        'extraSkipNames': {'my_event088_door_cover', 'my_event088_door_hole', 'my_event088_door_open', 'my_event088_door_close', 'my_event088_door_01', 'my_event088_door_out', 'ColliderTemp_gamemachine'},
        'presetId': 'official-carrier-lobby',
        'stageId': 'carrier_lobby_stage',
        'name': '母舰场景：飞空母舰 · 船舱大厅',
        'stageName': '飞空母舰 · 船舱大厅',
        'defaultActor': 'aris_battle',
        # ALL 9 official Carrier Lobby characters:
        # 1F Lounge (5): aris_battle, kei, momoi_coat, midori_coat, yuzu_battle
        # 2F Kitchen/Dining Balcony (4): rio_battle, himari_battle, toki_battle, eimi_battle
        'visitors': ['aris_battle', 'kei', 'momoi_coat', 'midori_coat', 'yuzu_battle', 'rio_battle', 'himari_battle', 'toki_battle', 'eimi_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV', 'FX'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'Carrier_Lobby_backupground'},
        'clipLobbyFrontZ': 6.359,
        'rawDescription': '恢复船舱大厅靠近镜头一侧的原版遮挡墙壁',
        'floorKeywords': ('floor', 'path', 'lobby'),
        'explicitOrigin': (0.0, 0.0, 0.0),
        'lobbyMultiFloor': True,
        'inspectSpots': [
            # 1F Lounge spots
            {'id': 'lobby_1f_gamingspace', 'floorId': '1F', 'label': '游戏角沙发与主机', 'x': 4.45, 'z': -2.8, 'radius': 1.2, 'standX': 2.25, 'standZ': -2.2, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['这台大屏幕游戏机超棒！一起来联机吧 ♪', '爱丽丝准备挑战最高分记录！', '小绿，下一关要靠配合过关哦！']},
            {'id': 'lobby_1f_arcade_left', 'floorId': '1F', 'label': '一楼街机柜', 'x': -0.75, 'z': 3.55, 'radius': 0.9, 'standX': 0.35, 'standZ': 3.15, 'faceYaw': -1.3, 'action': 'interact', 'lines': ['街机摇杆的手感真不错！', '要不要试试刷新排行榜第一名？']},
            {'id': 'lobby_1f_arcade_right', 'floorId': '1F', 'label': '一楼双人街机', 'x': 5.65, 'z': 4.5, 'radius': 1.0, 'standX': 4.55, 'standZ': 3.35, 'faceYaw': 0.7, 'action': 'interact', 'lines': ['这里的街机屏幕亮着呢，来一局放松一下吧 ♪', '摇杆按键响应很灵敏！']},
            {'id': 'lobby_1f_door', 'floorId': '1F', 'label': '船舱通道门', 'x': 1.45, 'z': -5.0, 'radius': 0.9, 'standX': 1.45, 'standZ': -3.95, 'faceYaw': 3.14, 'action': 'think', 'lines': ['门后面通往母舰的舰桥和整备区。', '随时都可以动身前往下一层呢。']},
            # 2F Kitchen & Dining Balcony spots
            {'id': 'lobby_2f_kitchen', 'floorId': '2F', 'label': '二楼简易厨房', 'x': -4.65, 'z': -3.3, 'radius': 1.1, 'standX': -3.05, 'standZ': -3.1, 'faceYaw': -1.57, 'action': 'interact', 'lines': ['厨房里备好了热茶和小点心，休息一会儿吧。', '母舰里的料理台功能意外地齐全呢 ♪']},
            {'id': 'lobby_2f_table', 'floorId': '2F', 'label': '二楼休闲餐桌', 'x': -3.9, 'z': 1.65, 'radius': 1.1, 'standX': -3.6, 'standZ': -0.15, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['桌子上摆着茶点，顺便讨论一下作战计划吧。', '在这里俯瞰一楼游戏角也挺惬意的。']},
            {'id': 'lobby_2f_vending', 'floorId': '2F', 'label': '二楼自动贩卖机', 'x': -6.15, 'z': 1.95, 'radius': 0.9, 'standX': -5.25, 'standZ': 0.15, 'faceYaw': -0.4, 'action': 'think', 'lines': ['看看贩卖机里今天有什么饮料吧…', '冰咖啡和能量饮料都补满货了呢。']},
        ],
        'idleLines': ['欢迎来到飞空母舰船舱大厅！', '二楼有厨房和休息餐桌，一楼可以一起打游戏哦 ♪', '爱丽丝和大家随时准备出发冒险！'],
    },
    # ===== Minigame DreamMaker (2 rooms) =====
    {
        'group': 'dreammaker',
        'bundle': 'minigame-dreammaker-artlevel-_mxload-scenes-2025-07-02_scenes_all_714785542.bundle',
        'kind': 'scene',
        'subtree': 'DreamMaker_836_0101',
        'presetId': 'official-minigame-dreammaker-band',
        'stageId': 'minigame_dreammaker_band_stage',
        'name': '小游戏场景：甜点部乐队排练室 · 合奏',
        'stageName': '甜点部乐队排练室 · 合奏',
        'defaultActor': 'kazusa_band',
        'visitors': ['kazusa_band', 'airi_band', 'yoshimi_band', 'natsu_band'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'DreamMaker_836_bg_01'},
        'rotY_deg': 180,
        'dreammakerCutRightWall': 4.135,
        'rawDescription': '恢复原版排练室右侧完整墙面',
        'floorKeywords': ('mainroom', 'floor', 'room'),
        'explicitWalkBounds': {'minX': -3.45, 'maxX': 3.35, 'minZ': -2.55, 'maxZ': 2.45},
        'explicitSpawn': {'x': 0.2, 'z': 1.35, 'yaw': 0},
        'autoObstacles': True,
        'obstacleSkipKeywords': ('mainroom', 'door', 'clock', 'aircon', 'note', 'sheetmusic'),
        'obstaclePad': 0.08,
        'inspectSpots': [
            {'id': 'dm_drum', 'label': '架子鼓组', 'x': 0.0, 'z': -1.0, 'radius': 1.0, 'standX': 0.0, 'standZ': 0.45, 'faceYaw': 3.14, 'action': 'interact', 'lines': ['试一下鼓点节奏——咚、哒、咚咚哒！', '架子鼓的音色已经调校得很稳了 ♪']},
            {'id': 'dm_piano', 'label': '立式钢琴', 'x': 3.65, 'z': -0.75, 'radius': 0.9, 'standX': 2.85, 'standZ': -0.75, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['轻轻试弹一下副歌的和弦…', '钢琴键的手感好清脆呢 ♪']},
            {'id': 'dm_keyboard', 'label': '电子合成器键盘', 'x': -1.95, 'z': -0.48, 'radius': 0.85, 'standX': -1.95, 'standZ': 0.45, 'faceYaw': 3.14, 'action': 'interact', 'lines': ['调好合成器的音色，准备跟大家合奏！', '薄荷巧克力味的轻快旋律 ♪']},
            {'id': 'dm_whiteboard', 'label': '甜点悬赏白板', 'x': -1.45, 'z': -2.35, 'radius': 0.9, 'standX': -1.45, 'standZ': -1.45, 'faceYaw': 3.14, 'action': 'think', 'lines': ['白板上贴着限定甜点的情报和排练进度表呢！', '今天的曲目练习目标一定要达成 ♡']},
            {'id': 'dm_amp', 'label': '吉他音箱', 'x': 2.2, 'z': -0.84, 'radius': 0.75, 'standX': 1.55, 'standZ': 0.15, 'faceYaw': 0.65, 'action': 'interact', 'lines': ['把音箱的音量和失真度再微调一点吧！', '嗯，这个吉他音色很有现场感！']},
        ],
        'idleLines': ['大家准备好了吗？再来合奏一遍吧！', '贝斯和鼓点的节奏配合得不错呢 ♪', '学园祭的正式演出一定会成功的！'],
    },
    {
        'group': 'dreammaker',
        'bundle': 'minigame-dreammaker-artlevel-_mxload-scenes-2025-07-02_scenes_all_714785542.bundle',
        'kind': 'scene',
        'subtree': 'DreamMaker_836_0401',
        'presetId': 'official-minigame-dreammaker-tea',
        'stageId': 'minigame_dreammaker_tea_stage',
        'name': '小游戏场景：甜点部乐队排练室 · 甜点茶会',
        'stageName': '甜点部乐队排练室 · 甜点茶会',
        'defaultActor': 'airi_band',
        'visitors': ['airi_band', 'kazusa_band', 'yoshimi_band', 'natsu_band'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'DreamMaker_836_bg_01'},
        'rotY_deg': 180,
        'dreammakerCutRightWall': 4.135,
        'rawDescription': '恢复原版排练室右侧完整墙面',
        'fallbackMaterials': {
            'Dreammaker_836_Desserttable': ['DreamMaker_836_studytable', 'DreamMaker_836_studytable_a', 'DreamMaker_836_desserttable'],
        },
        'floorKeywords': ('mainroom', 'floor', 'room'),
        'explicitWalkBounds': {'minX': -3.45, 'maxX': 3.35, 'minZ': -2.55, 'maxZ': 2.45},
        'explicitSpawn': {'x': 0.85, 'z': 1.45, 'yaw': -0.4},
        'autoObstacles': True,
        'obstacleSkipKeywords': ('mainroom', 'door', 'clock', 'aircon', 'note', 'sheetmusic'),
        'obstaclePad': 0.08,
        'inspectSpots': [
            {'id': 'dm_dessert_table', 'label': '甜点茶会餐桌', 'x': 0.0, 'z': 1.18, 'radius': 1.1, 'standX': 0.0, 'standZ': 2.15, 'faceYaw': 3.14, 'action': 'interact', 'lines': ['哇，桌上摆满了蛋糕、马卡龙和红茶呢 ♡', '排练间隙的甜点茶会最幸福了 ♪']},
            {'id': 'dm_dessert_boxes', 'label': '甜点礼盒', 'x': -1.8, 'z': 1.25, 'radius': 0.85, 'standX': -1.05, 'standZ': 2.15, 'faceYaw': -2.4, 'action': 'interact', 'lines': ['还有好多盒新买来的限定甜品！', '等会儿每人再分一块吧 ♪']},
            {'id': 'dm_drum', 'label': '架子鼓组', 'x': 0.0, 'z': -1.0, 'radius': 1.0, 'standX': 0.0, 'standZ': 0.15, 'faceYaw': 3.14, 'action': 'think', 'lines': ['吃完茶点再回来继续练习下一段鼓点！', '乐器都好好摆在原地呢。']},
            {'id': 'dm_piano', 'label': '立式钢琴', 'x': 3.65, 'z': -0.75, 'radius': 0.9, 'standX': 2.85, 'standZ': -0.75, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['喝完红茶来弹一首轻松的小曲吧 ♪']},
            {'id': 'dm_whiteboard', 'label': '甜点悬赏白板', 'x': -1.45, 'z': -2.35, 'radius': 0.9, 'standX': -1.45, 'standZ': -1.45, 'faceYaw': 3.14, 'action': 'think', 'lines': ['白板上画的甜点插图看着就让人饿了…']},
        ],
        'idleLines': ['排练辛苦啦，一起吃薄荷巧克力甜点吧 ♪', '甜品补充完能量继续加油！', '这个味道真让人放松呢 ♡'],
    },
    # ===== Minigame Shooting (1 courtyard) =====
    {
        'group': 'shooting',
        'bundle': 'minigame-shooting-artlevel-mb_03_oldmansion_p01_d-_mxload-prefabs-2025-07-02_assets_all_3637324466.bundle',
        'kind': 'prefab',
        'containerMatch': 'mb_03_oldmansion_p01_d.prefab',
        'subtree': None,
        'presetId': 'official-minigame-shooting-mansion',
        'stageId': 'minigame_shooting_mansion_stage',
        'name': '小游戏场景：旧宅长廊（射击小游戏）',
        'stageName': '旧宅长廊（射击小游戏）',
        'defaultActor': 'aris_maid',
        'visitors': ['aris_maid', 'momoi_maid', 'midori_maid', 'yuzu_maid'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'ScenePPV', 'Timeline_FX_Door_Open', 'FX_Minigame_Shooting_Bg_Local'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'p01_roof_01', 'backwall_01'},
        'rawKeepNames': {'p01_roof_01', 'backwall_01'},
        'skipForegroundX': 1.60,
        'rawDescription': '恢复未裁切的完整旧宅长廊、前侧墙壁、屋顶与后墙',
        'cropBox': (-3.5, 3.5, -9.5, 7.5),
        'strictCropProps': True,
        'floorKeywords': ('maintop', 'carpet', 'floor', 'ground', 'tile'),
        'yOffsets': {
            'p02_maintop_02': 0.004,
            'p02_maintop_01': 0.009,
            'p02_floor_02': 0.014,
            'p02_floor_01': 0.019,
            'p02_carpet_01': 0.024,
            'p01_carpet_01': 0.024,
            'ao_': 0.028,
        },
        'mansionLampGlows': True,
        'explicitWalkBounds': {'minX': -1.65, 'maxX': 1.65, 'minZ': -6.2, 'maxZ': 5.6},
        'explicitSpawn': {'x': 0.0, 'z': 0.6, 'yaw': 0},
        'autoObstacles': True,
        'obstacleSkipKeywords': ('maintop', 'carpet', 'floor', 'wall', 'roof', 'ao_', 'pillar_02_e', 'frame', 'curtain'),
        'obstaclePad': 0.06,
        'inspectSpots': [
            {'id': 'mansion_curtain', 'label': '深红丝绒门帘', 'x': 0.0, 'z': -6.4, 'radius': 1.0, 'standX': 0.0, 'standZ': -5.6, 'faceYaw': 3.14, 'action': 'think', 'lines': ['丝绒门帘后面好像通往洋馆的更深处呢…', '小心一点，先确认里面有没有机关吧！']},
            {'id': 'mansion_carpet', 'label': '长廊中央地毯', 'x': 0.0, 'z': -3.8, 'radius': 0.9, 'standX': -0.85, 'standZ': -3.6, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['女仆清扫检查——地毯上已经打扫得一尘不染啦 ♪', '洋馆的花纹地毯真有复古气息。']},
            {'id': 'mansion_sconce', 'label': '长廊复古壁灯', 'x': -1.9, 'z': -0.3, 'radius': 0.85, 'standX': -1.35, 'standZ': -0.3, 'faceYaw': -1.57, 'action': 'interact', 'lines': ['暖黄色的壁灯把整条长廊都照亮了呢 ♪', '灯罩擦得亮晶晶的！']},
            {'id': 'mansion_oval_rug', 'label': '玄关椭圆地毯', 'x': 0.0, 'z': 4.8, 'radius': 0.95, 'standX': 0.0, 'standZ': 4.4, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['欢迎光临旧宅长廊，女仆队随时为您效劳！', '这里的地砖和地毯都整理好啦 ♪']},
        ],
        'idleLines': ['旧宅长廊里好像藏着不少机关呢！', '女仆队出发，开始清扫作战！', '壁灯亮着真有洋馆的气氛 ♪'],
    },
    # ===== Minigame Defense (1 beach stage) =====
    {
        'group': 'defense',
        'bundle': 'minigame-defense-artlevel-artlevelprefab-_mxload-prefabs-2025-07-02_assets_all_2712799864.bundle',
        'kind': 'prefab',
        'containerMatch': 'scenes_prefab/db_02_beachstage_08.prefab',
        'subtree': None,
        'presetId': 'official-minigame-defense-beach',
        'stageId': 'minigame_defense_beach_stage',
        'name': '小游戏场景：海滨沙滩防线（塔防小游戏）',
        'stageName': '海滨沙滩防线（塔防小游戏）',
        'defaultActor': 'saori_swimsuit',
        'visitors': ['saori_swimsuit', 'atsuko_swimsuit', 'hiyori_swimsuit', 'misaki_swimsuit'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'Effect'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad'},
        'floorKeywords': ('beachstage', 'sand', 'ground', 'floor'),
        'beachWaterPlane': True,
        'explicitWalkBounds': {'minX': -6.2, 'maxX': 6.2, 'minZ': -8.2, 'maxZ': 8.2},
        'explicitSpawn': {'x': 0.0, 'z': 0.5, 'yaw': 0},
        'explicitObstacles': [
            {'id': 'beach_tiki_bar', 'minX': -6.8, 'maxX': -3.6, 'minZ': 2.2, 'maxZ': 5.6},
            {'id': 'beach_center_umbrella', 'minX': -4.6, 'maxX': -2.4, 'minZ': -0.8, 'maxZ': 1.4},
            {'id': 'beach_center_seating', 'minX': 2.2, 'maxX': 4.6, 'minZ': -1.8, 'maxZ': 0.6},
            {'id': 'beach_center_palm', 'minX': -1.2, 'maxX': 1.2, 'minZ': -4.4, 'maxZ': -2.0},
        ],
        'autoObstacles': True,
        'obstacleSkipKeywords': ('beachstage_0', 'tile', 'sand', 'ground', 'floor', 'road', 'water', 'tube', 'starfish', 'shell'),
        'obstaclePad': 0.08,
        'inspectSpots': [
            {'id': 'beach_tiki_bar', 'label': '海滨冰饮吧台', 'x': -5.0, 'z': 3.9, 'radius': 1.1, 'standX': -3.0, 'standZ': 3.9, 'faceYaw': -1.57, 'action': 'interact', 'lines': ['要不要来一杯冰镇热带果汁？', '执勤间隙补充点水分吧 ♪']},
            {'id': 'beach_parasol', 'label': '沙滩遮阳伞', 'x': -3.5, 'z': 0.3, 'radius': 0.95, 'standX': -1.9, 'standZ': 0.3, 'faceYaw': -1.57, 'action': 'think', 'lines': ['遮阳伞下面凉快多了…', '稍微观察一下海面动静吧。']},
            {'id': 'beach_seating', 'label': '沙滩休息区', 'x': 3.4, 'z': -0.6, 'radius': 0.95, 'standX': 1.75, 'standZ': -0.6, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['阳光正好，沙滩椅看着真舒服 ♪', '防线平安无事，难得可以放松一下。']},
            {'id': 'beach_shore', 'label': '海岸防线前沿', 'x': 0.0, 'z': -6.8, 'radius': 1.0, 'standX': 0.0, 'standZ': -6.2, 'faceYaw': 3.14, 'action': 'think', 'lines': ['远处的海浪波光粼粼的呢…', '海岸线一切正常，没有敌人靠近。']},
        ],
        'idleLines': ['海风吹得好舒服，守好这片沙滩吧！', '海面上飘着泳圈呢 ♪', '夏天的海滨防线一切正常！'],
    },
    # ===== Minigame Janken (2 arenas: Day & Night) =====
    {
        'group': 'janken',
        'bundle': 'minigame-janken-background-_mxload-prefabs-2026-07-01_assets_all_3465802377.bundle',
        'kind': 'prefab',
        'containerMatch': 'minigame_858_zone1.prefab',
        'subtree': None,
        'presetId': 'official-minigame-janken-day',
        'stageId': 'minigame_janken_day_stage',
        'name': '小游戏场景：猜拳对决场地 · 白天',
        'stageName': '猜拳对决场地 · 白天',
        'defaultActor': 'iroha_swimsuit',
        'visitors': ['iroha_swimsuit', 'ibuki_swimsuit'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'FX_Janken_MiniGame_858_Zone1_01'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'MiniGame_858_Zone1_sky', 'MiniGame_858_Zone1_cloud_cutout_01', 'MiniGame_858_Zone1_cloud_alpha_01'},
        'rotY_deg': 180,
        'clipMeshX': ('MiniGame_858_Zone1_sea', -6.02, 6.02),
        'rawDescription': '恢复原版超出沙滩两侧边缘的海面网格',
        'floorKeywords': ('ground', 'floor'),
        'explicitWalkBounds': {'minX': -5.1, 'maxX': 5.1, 'minZ': 0.95, 'maxZ': 4.85},
        'explicitSpawn': {'x': -0.5, 'z': 2.5, 'yaw': 0},
        'explicitObstacles': [
            {'id': 'palm_trunk_left', 'minX': -2.75, 'maxX': -1.45, 'minZ': -0.60, 'maxZ': 0.85},
        ],
        'inspectSpots': [
            {'id': 'janken_arena_center', 'label': '猜拳对决中央', 'x': 0.0, 'z': 2.8, 'radius': 0.9, 'standX': 0.0, 'standZ': 2.8, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['准备好了吗？剪刀、石头、布！', '哼哼，伊吹已经猜到老师要出什么啦 ♪']},
            {'id': 'janken_palm', 'label': '海边棕榈树', 'x': -2.1, 'z': 0.3, 'radius': 0.9, 'standX': -2.1, 'standZ': 1.45, 'faceYaw': 3.14, 'action': 'think', 'lines': ['棕榈树影随海风轻轻摇晃，真舒服呀…', '在树荫底下稍微躲会儿太阳吧。']},
            {'id': 'janken_shore', 'label': '沙滩水岸线', 'x': 2.4, 'z': 0.6, 'radius': 0.9, 'standX': 2.4, 'standZ': 1.35, 'faceYaw': 3.14, 'action': 'interact', 'lines': ['海水清凉透亮，浪花一闪一闪的 ♪', '赢了猜拳就一起去踩浪花吧！']},
        ],
        'idleLines': ['剪刀、石头、布！老师要出什么呢？', '晴朗的天气真适合在外面玩猜拳 ♪', '伊吹这次一定会赢的！'],
    },
    {
        'group': 'janken',
        'bundle': 'minigame-janken-background-_mxload-prefabs-2026-07-01_assets_all_3465802377.bundle',
        'kind': 'prefab',
        'containerMatch': 'minigame_858_zone2.prefab',
        'subtree': None,
        'presetId': 'official-minigame-janken-night',
        'stageId': 'minigame_janken_night_stage',
        'name': '小游戏场景：猜拳对决场地 · 夜晚',
        'stageName': '猜拳对决场地 · 夜晚',
        'defaultActor': 'ibuki_swimsuit',
        'lightingPreset': 'night',
        'visitors': ['ibuki_swimsuit', 'iroha_swimsuit'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'FX_Janken_MiniGame_858_Zone2_01'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'MiniGame_858_Zone1_sky', 'MiniGame_858_Zone1_sky_n', 'MiniGame_858_Zone2_cloud_alpha_01', 'MiniGame_858_Zone2_cloud_alpha_02', 'MiniGame_858_Zone1_cloud_cutout_01', 'MiniGame_858_Zone1_cloud_alpha_01'},
        'rotY_deg': 180,
        'clipMeshX': ('MiniGame_858_Zone1_sea', -6.02, 6.02),
        'rawDescription': '恢复原版超出沙滩两侧边缘的海面网格',
        'floorKeywords': ('ground', 'floor'),
        'explicitWalkBounds': {'minX': -5.1, 'maxX': 5.1, 'minZ': 0.95, 'maxZ': 4.85},
        'explicitSpawn': {'x': -0.5, 'z': 2.5, 'yaw': 0},
        'explicitObstacles': [
            {'id': 'palm_trunk_left', 'minX': -2.75, 'maxX': -1.45, 'minZ': -0.60, 'maxZ': 0.85},
        ],
        'inspectSpots': [
            {'id': 'janken_night_center', 'label': '夜晚对决场地', 'x': 0.0, 'z': 2.8, 'radius': 0.9, 'standX': 0.0, 'standZ': 2.8, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['夜晚决胜局！剪刀、石头、布！', '星空下的海边对决也很浪漫呢 ♪']},
            {'id': 'janken_night_shore', 'label': '夜色海岸线', 'x': 2.4, 'z': 0.6, 'radius': 0.9, 'standX': 2.4, 'standZ': 1.35, 'faceYaw': 3.14, 'action': 'think', 'lines': ['晚上的海风凉丝丝的，浪声听着好安心…', '月光映在海面上亮晶晶的呢。']},
        ],
        'idleLines': ['晚上的场地也很有气氛呢！', '再来最后一局猜拳决胜负吧 ♪', '夜风吹过来凉丝丝的…'],
    },
]


def walk_transform_tree(root_tr, skip_subtrees, force_root_active=False):
    """Yield (go, tr, world_matrix) for active nodes in subtree."""
    out = []

    def rec(tr, parent_m, is_root=False):
        go = tr.m_GameObject.read()
        if not is_root and not go.m_IsActive:
            return
        if go.m_Name in skip_subtrees:
            return
        m = parent_m @ local_mat(tr)
        out.append((go, tr, m))
        for ch in tr.m_Children:
            try:
                rec(ch.read(), m, False)
            except Exception:
                pass

    rec(root_tr, np.eye(4, dtype=np.float64), is_root=force_root_active)
    return out


def clip_triangles_axis(p_g, nrm_u, uv_u, tris, v_min, v_max, axis=0):
    """Exact Sutherland-Hodgman polygon clipping against coordinate `axis` in [v_min, v_max]."""
    out_p = []
    out_n = []
    out_u = []
    out_t = []

    def clip_plane(poly, axis_val, keep_ge):
        if not poly:
            return []
        res = []
        n = len(poly)
        for i in range(n):
            a = poly[i]
            b = poly[(i + 1) % n]
            da = (a[0][axis] - axis_val) if keep_ge else (axis_val - a[0][axis])
            db = (b[0][axis] - axis_val) if keep_ge else (axis_val - b[0][axis])
            in_a = da >= -1e-6
            in_b = db >= -1e-6
            if in_a and in_b:
                res.append(b)
            elif in_a and not in_b:
                t = da / (da - db) if abs(da - db) > 1e-9 else 0.0
                p_i = a[0] + t * (b[0] - a[0])
                n_i = (a[1] + t * (b[1] - a[1])) if a[1] is not None else None
                u_i = (a[2] + t * (b[2] - a[2])) if a[2] is not None else None
                res.append((p_i, n_i, u_i))
            elif not in_a and in_b:
                t = da / (da - db) if abs(da - db) > 1e-9 else 0.0
                p_i = a[0] + t * (b[0] - a[0])
                n_i = (a[1] + t * (b[1] - a[1])) if a[1] is not None else None
                u_i = (a[2] + t * (b[2] - a[2])) if a[2] is not None else None
                res.append((p_i, n_i, u_i))
                res.append(b)
        return res

    for tri in tris:
        poly = [
            (
                p_g[idx].astype(np.float64),
                nrm_u[idx].astype(np.float64) if nrm_u is not None else None,
                uv_u[idx].astype(np.float64) if uv_u is not None else None,
            )
            for idx in tri
        ]
        poly = clip_plane(poly, v_min, True)
        poly = clip_plane(poly, v_max, False)
        if len(poly) < 3:
            continue
        base = len(out_p)
        for v in poly:
            out_p.append(v[0])
            if nrm_u is not None:
                out_n.append(v[1])
            if uv_u is not None:
                out_u.append(v[2])
        for k in range(1, len(poly) - 1):
            out_t.append([base, base + k, base + k + 1])

    if not out_t:
        return None, None, None, None
    return (
        np.array(out_p, dtype=np.float32),
        np.array(out_n, dtype=np.float32) if nrm_u is not None else None,
        np.array(out_u, dtype=np.float32) if uv_u is not None else None,
        np.array(out_t, dtype=np.uint32),
    )


def clip_triangles_x(p_g, nrm_u, uv_u, tris, x_min, x_max):
    return clip_triangles_axis(p_g, nrm_u, uv_u, tris, x_min, x_max, axis=0)


def clip_triangles_z(p_g, nrm_u, uv_u, tris, z_min, z_max):
    return clip_triangles_axis(p_g, nrm_u, uv_u, tris, z_min, z_max, axis=2)


def export_single_scene(env, env_mats_by_name, mesh_decode_cache, cfg, raw_mode=False):
    stage_id = cfg['stageId'] + ('_raw' if raw_mode else '')
    skip_subtrees = set(cfg.get('skipSubtrees', set()))
    skip_names = set(cfg.get('skipNames', set()))
    if raw_mode:
        for kn in cfg.get('rawKeepNames', set()):
            skip_names.discard(kn)
        crop_box = None
        strict_crop = False
        clip_front = None
        clip_x = None
        dreammaker_cut_x = None
        clip_lobby_front_z = None
        skip_fg_x = None
    else:
        crop_box = cfg.get('cropBox')
        strict_crop = cfg.get('strictCropProps', False)
        clip_front = cfg.get('clipMeshFrontX')
        clip_x = cfg.get('clipMeshX')
        dreammaker_cut_x = cfg.get('dreammakerCutRightWall')
        clip_lobby_front_z = cfg.get('clipLobbyFrontZ')
        skip_fg_x = cfg.get('skipForegroundX')

    # Locate root Transform
    root_tr = None
    force_root = False
    if cfg['kind'] == 'prefab':
        cm = cfg['containerMatch'].lower()
        for cn, pp in env.container.items():
            if cm in cn.lower():
                pgo = pp.read()
                ptr = next((c.component.read() for c in pgo.m_Component if c.component.deref().type.name == 'Transform'), None)
                if cfg['subtree']:
                    for ch in ptr.m_Children:
                        ct = ch.read()
                        if ct.m_GameObject.read().m_Name == cfg['subtree']:
                            root_tr = ct
                            break
                else:
                    root_tr = ptr
                break
    else:
        force_root = True
        for obj in env.objects:
            if obj.type.name == 'GameObject':
                g = obj.read()
                if g.m_Name == cfg['subtree']:
                    tr = next((c.component.read() for c in g.m_Component if c.component.deref().type.name == 'Transform'), None)
                    if tr and tr.m_Father.path_id == 0:
                        root_tr = tr
                        break

    if root_tr is None:
        print(f'  [WARN] Root not found for {stage_id}')
        return None

    nodes_list = walk_transform_tree(root_tr, skip_subtrees, force_root_active=force_root)
    root_inv = np.linalg.inv(local_mat(root_tr))

    # Optional extra mounted furniture prefab (e.g. Carrier_Prop_LobbyPackage in Carrier_Lobby!)
    extra_nodes = []
    if cfg.get('extraPrefabMatch'):
        epm = cfg['extraPrefabMatch'].lower()
        ep_skip_sub = set(cfg.get('extraSkipSubtrees', set()))
        for cn, pp in env.container.items():
            if epm in cn.lower():
                ego = pp.read()
                etr = next((c.component.read() for c in ego.m_Component if c.component.deref().type.name == 'Transform'), None)
                if etr:
                    extra_nodes = walk_transform_tree(etr, ep_skip_sub, force_root_active=True)
                break

    # Pass 1: collect renderables (both MeshFilter+MeshRenderer AND SkinnedMeshRenderer!)
    renderables = []
    all_pts_min = np.array([1e9, 1e9, 1e9])
    all_pts_max = np.array([-1e9, -1e9, -1e9])
    floor_ys = []
    floor_xs = []
    floor_zs = []
    f_kws = cfg.get('floorKeywords', ('floor', 'ground', 'deck'))
    extra_skip_names = set(cfg.get('extraSkipNames', set()))

    def collect_nodes(nlist, base_inv, is_extra=False):
        nonlocal all_pts_min, all_pts_max
        for go, tr, wm_raw in nlist:
            if go.m_Name in skip_names or (is_extra and go.m_Name in extra_skip_names) or is_outline_name(go.m_Name):
                continue
            if go.m_Layer == 9:
                continue
            comps = {}
            for c in go.m_Component:
                try:
                    tn = c.component.deref().type.name
                    comps[tn] = c.component
                except Exception:
                    pass
            mesh_pptr = None
            mats = None
            is_batched = False
            sb = None
            if 'MeshFilter' in comps and 'MeshRenderer' in comps:
                mf = comps['MeshFilter'].read()
                mr = comps['MeshRenderer'].read()
                if not mr.m_Enabled or not mf.m_Mesh.path_id:
                    continue
                mesh_pptr = mf.m_Mesh
                mats = mr.m_Materials
                sb = getattr(mr, 'm_StaticBatchInfo', None)
                is_batched = bool(sb and sb.subMeshCount > 0)
            elif 'SkinnedMeshRenderer' in comps:
                smr = comps['SkinnedMeshRenderer'].read()
                if not smr.m_Enabled or not smr.m_Mesh.path_id:
                    continue
                mesh_pptr = smr.m_Mesh
                mats = smr.m_Materials
            else:
                continue

            try:
                mesh_obj = mesh_pptr.deref()
            except Exception:
                continue
            mkey = (mesh_obj.assets_file.name, mesh_obj.path_id)
            if mkey not in mesh_decode_cache:
                mesh_decode_cache[mkey] = decode_mesh(mesh_obj)
            pos, nrm, uv0, submeshes = mesh_decode_cache[mkey]
            if pos is None or len(pos) == 0:
                continue
            wm = base_inv @ wm_raw
            if is_batched:
                wm = base_inv
                sub_indices = list(range(sb.firstSubMesh, sb.firstSubMesh + sb.subMeshCount))
            else:
                sub_indices = list(range(len(submeshes)))

            all_idx = np.concatenate([submeshes[i] for i in sub_indices if i < len(submeshes) and len(submeshes[i]) >= 3]) if sub_indices else np.empty(0, dtype=np.uint32)
            if len(all_idx) < 3:
                continue
            u = np.unique(all_idx)
            pw = (np.hstack([pos[u].astype(np.float64), np.ones((len(u), 1))]) @ wm.T)[:, :3]
            bmin = pw.min(axis=0)
            bmax = pw.max(axis=0)
            span = bmax - bmin
            if not raw_mode and (span[0] > 90 or span[2] > 90):
                continue
            all_pts_min = np.minimum(all_pts_min, bmin)
            all_pts_max = np.maximum(all_pts_max, bmax)
            nl = go.m_Name.lower()
            if not is_extra and any(k in nl for k in f_kws):
                if cfg.get('floorUseMinY'):
                    floor_ys.append(float(bmin[1]))
                else:
                    floor_ys.append(float(np.percentile(pw[:, 1], 15)))
                floor_xs.extend([float(bmin[0]), float(bmax[0])])
                floor_zs.extend([float(bmin[2]), float(bmax[2])])
            renderables.append((go, mats, pos, nrm, uv0, submeshes, sub_indices, wm, bmin, bmax, is_extra))

    collect_nodes(nodes_list, root_inv, is_extra=False)
    if extra_nodes:
        collect_nodes(extra_nodes, np.eye(4, dtype=np.float64), is_extra=True)

    if not renderables:
        print(f'  [WARN] No renderable meshes for {stage_id}')
        return None

    if cfg.get('explicitOrigin') is not None:
        OX, OY, OZ = cfg['explicitOrigin']
    else:
        if floor_xs and floor_zs:
            OX = 0.5 * (min(floor_xs) + max(floor_xs))
            OZ = 0.5 * (min(floor_zs) + max(floor_zs))
        else:
            OX = 0.5 * (all_pts_min[0] + all_pts_max[0])
            OZ = 0.5 * (all_pts_min[2] + all_pts_max[2])
        OY = float(np.median(floor_ys)) if floor_ys else float(all_pts_min[1])

    # Build GLB buffers/textures/materials
    bin_buf = bytearray()
    buffer_views = []
    accessors = []
    images = []
    textures = []
    samplers = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}]
    materials = []
    meshes_gltf = []
    nodes_gltf = []
    tex_cache = {}
    mat_cache = {}

    def add_view(data_bytes, target=None):
        while len(bin_buf) % 4 != 0:
            bin_buf.append(0)
        off = len(bin_buf)
        bin_buf.extend(data_bytes)
        bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data_bytes)}
        if target:
            bv['target'] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    def add_accessor(arr, comp_type, acc_type, target=None, with_minmax=False):
        bv = add_view(arr.tobytes(), target=target)
        acc = {
            'bufferView': bv,
            'componentType': comp_type,
            'count': len(arr),
            'type': acc_type,
        }
        if with_minmax and len(arr):
            if arr.ndim == 1:
                acc['min'] = [float(arr.min())]
                acc['max'] = [float(arr.max())]
            else:
                acc['min'] = [float(x) for x in arr.min(axis=0)]
                acc['max'] = [float(x) for x in arr.max(axis=0)]
        idx = len(accessors)
        accessors.append(acc)
        return idx

    def add_png_texture(png_bytes):
        bv = add_view(png_bytes)
        img_i = len(images)
        images.append({'bufferView': bv, 'mimeType': 'image/png'})
        tex_i = len(textures)
        textures.append({'sampler': 0, 'source': img_i})
        return tex_i

    def get_texture(tex_pptr, opaque_rgb=False):
        if not tex_pptr or not tex_pptr.path_id:
            return None, False
        try:
            tobj = tex_pptr.deref()
        except Exception:
            return None, False
        tkey = (tobj.assets_file.name, tobj.path_id, opaque_rgb)
        if tkey in tex_cache:
            return tex_cache[tkey]
        try:
            td = tobj.read()
            pil = td.image.convert('RGB' if opaque_rgb else 'RGBA')
            if pil.width > 1024 or pil.height > 1024:
                pil.thumbnail((1024, 1024), Image.LANCZOS)
            has_alpha = False
            if not opaque_rgb:
                a_ext = pil.getchannel('A').getextrema()
                has_alpha = a_ext[0] < 245
            buf = io.BytesIO()
            pil.save(buf, format='PNG', optimize=True)
            tex_i = add_png_texture(buf.getvalue())
            tex_cache[tkey] = (tex_i, has_alpha)
            return tex_i, has_alpha
        except Exception:
            tex_cache[tkey] = (None, False)
            return None, False

    fallback_mats = cfg.get('fallbackMaterials', {})

    def get_material(mat_pptr, go_name, mat_slot=0):
        mobj = None
        if mat_pptr and mat_pptr.path_id:
            try:
                mobj = mat_pptr.deref()
            except Exception:
                mobj = None
        if mobj is None and go_name in fallback_mats:
            fnames = fallback_mats[go_name]
            if mat_slot < len(fnames):
                mobj = env_mats_by_name.get(fnames[mat_slot].lower())
        if mobj is None:
            return None

        mkey = (mobj.assets_file.name, mobj.path_id, go_name if go_name.endswith('_e') else '')
        if mkey in mat_cache:
            return mat_cache[mkey]
        md = mobj.read()
        mname = md.m_Name or 'mat'
        nl = mname.lower()
        gnl = go_name.lower()
        if nl in ('sb_03_oldmansion_floor', 'shooting_test_01') or is_outline_name(mname):
            mat_cache[mkey] = None
            return None

        # Warm glowing bulb tint for Old Mansion wall sconces (p01_pillar_02_e)
        if cfg.get('mansionLampGlows') and gnl.endswith('_e'):
            mat = {
                'name': mname + '_emissive',
                'pbrMetallicRoughness': {
                    'baseColorFactor': [1.0, 0.94, 0.74, 1.0],
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'OPAQUE',
                'doubleSided': False,
                'extras': {'BA_fieldEmissive': True},
            }
            midx = len(materials)
            materials.append(mat)
            mat_cache[mkey] = midx
            return midx

        # Special animated tropical ocean shader for Janken Day & Night sea meshes
        if nl in ('minigame_858_sea', 'minigame_858_sea_n'):
            is_night_sea = (nl == 'minigame_858_sea_n')
            mat = {
                'name': mname,
                'pbrMetallicRoughness': {
                    'baseColorFactor': [0.06, 0.20, 0.44, 1.0] if is_night_sea else [0.16, 0.62, 0.86, 1.0],
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'OPAQUE',
                'doubleSided': True,
                'extras': {
                    'BA_harborWater': {
                        'deepColor': [0.03, 0.11, 0.28] if is_night_sea else [0.08, 0.44, 0.72],
                        'shallowColor': [0.09, 0.24, 0.50] if is_night_sea else [0.22, 0.72, 0.90],
                        'foamColor': [0.28, 0.48, 0.78] if is_night_sea else [0.76, 0.95, 1.00],
                        'sparkleColor': [0.32, 0.54, 0.84] if is_night_sea else [0.86, 0.98, 1.00],
                        'speed': 0.45 if is_night_sea else 0.55,
                    },
                },
            }
            midx = len(materials)
            materials.append(mat)
            mat_cache[mkey] = midx
            return midx

        sp = md.m_SavedProperties
        tex_map = {k: v.m_Texture for k, v in sp.m_TexEnvs}
        col_map = {k: v for k, v in sp.m_Colors}
        flt_map = {k: v for k, v in sp.m_Floats}

        main_tex_pptr = tex_map.get('_MainTex') or tex_map.get('_BaseMap')
        if not main_tex_pptr or not main_tex_pptr.path_id:
            for k, tp in tex_map.items():
                if tp and tp.path_id and 'noise' not in k.lower() and 'mask' not in k.lower() and 'lightmap' not in k.lower():
                    main_tex_pptr = tp
                    break

        shader_name = ''
        try:
            if md.m_Shader and md.m_Shader.path_id:
                sd = md.m_Shader.read()
                shader_name = (getattr(sd, 'm_Name', '') or getattr(getattr(sd, 'm_ParsedForm', None), 'm_Name', '') or '').lower()
        except Exception:
            pass

        c = col_map.get('_Color') or col_map.get('_BaseColor') or col_map.get('_TintColor')
        if c is not None:
            base_col = [float(c.r), float(c.g), float(c.b), float(c.a)]
        else:
            base_col = [1.0, 1.0, 1.0, 1.0]

        is_fx = ('fx_' in nl or 'fx_' in gnl or ('light' in nl and 'beam' in nl) or 'shining' in nl or 'glow' in nl or 'additive' in shader_name or '_add' in nl)
        src_blend = int(flt_map.get('_SrcBlend', 1))
        dst_blend = int(flt_map.get('_DstBlend', 0))
        is_additive = (dst_blend == 1 and src_blend in (1, 5)) or 'add' in shader_name or '_add' in nl
        is_blend = (dst_blend == 10 and src_blend == 5) or 'transparent' in shader_name or 'glass' in nl or 'water' in nl or base_col[3] < 0.98
        is_cutout = (not is_blend and not is_additive) and (
            'cutout' in shader_name
            or flt_map.get('_AlphaClip', 0) > 0.5
            or nl.endswith('_a')
            or nl.endswith('_a2')
            or '_alpha' in nl
            or '_a_robby' in nl
            or ('minigame_858_zone' in nl and '_obj_' in nl)
        )

        want_opaque_rgb = not (is_additive or is_blend or is_cutout)
        tex_idx, _has_alpha = get_texture(main_tex_pptr, opaque_rgb=want_opaque_rgb)

        if is_fx and tex_idx is None:
            mat_cache[mkey] = None
            return None

        alpha_mode = 'OPAQUE'
        double_sided = False
        extras = {}
        if is_additive:
            alpha_mode = 'BLEND'
            base_col[3] = min(0.55, max(0.15, base_col[3]))
            double_sided = True
            extras['BA_additive'] = True
            extras['BA_depthWrite'] = False
            extras['BA_fieldEmissive'] = True
        elif is_blend:
            alpha_mode = 'BLEND'
            double_sided = True
            extras['BA_depthWrite'] = False
            if 'glass' in nl or 'glass' in gnl:
                base_col[3] = min(0.42, base_col[3])
        elif is_cutout:
            alpha_mode = 'MASK'
            double_sided = True

        if tex_idx is not None and max(base_col[:3]) < 0.05:
            base_col[0] = base_col[1] = base_col[2] = 1.0

        pbr = {
            'baseColorFactor': [round(float(min(1.0, max(0.0, x))), 4) for x in base_col],
            'metallicFactor': 0.0,
            'roughnessFactor': 1.0,
        }
        if tex_idx is not None:
            pbr['baseColorTexture'] = {'index': tex_idx}

        mat = {
            'name': mname,
            'pbrMetallicRoughness': pbr,
            'extensions': {'KHR_materials_unlit': {}},
            'alphaMode': alpha_mode,
            'doubleSided': double_sided,
        }
        if alpha_mode == 'MASK':
            mat['alphaCutoff'] = float(flt_map.get('_Cutoff', 0.5))
        if extras:
            mat['extras'] = extras
        midx = len(materials)
        materials.append(mat)
        mat_cache[mkey] = midx
        return midx

    root_children = []
    overall_min = np.array([1e9, 1e9, 1e9])
    overall_max = np.array([-1e9, -1e9, -1e9])
    total_tris = 0
    exported_mesh_boxes = []  # (name, min_xyz, max_xyz, is_extra)
    mansion_lamp_centers = []

    rot_y_rad = math.radians(cfg.get('rotY_deg', 0.0))
    cos_ry, sin_ry = math.cos(rot_y_rad), math.sin(rot_y_rad)
    y_offsets = cfg.get('yOffsets', {})

    for go, mats, pos, nrm, uv0, submeshes, sub_indices, wm, bmin, bmax, is_extra in renderables:
        if crop_box and strict_crop:
            cx0, cx1, cz0, cz1 = crop_box
            gx0, gx1 = bmin[0] - OX, bmax[0] - OX
            gz0, gz1 = OZ - bmax[2], OZ - bmin[2]
            is_giant = (gx1 - gx0) > 26 or (gz1 - gz0) > 26
            if not is_giant and (gx0 < cx0 - 0.5 or gx1 > cx1 + 0.5 or gz0 < cz0 - 0.5 or gz1 > cz1 + 0.5):
                continue

        # Compute Y-offset for Z-fighting fixes (e.g. Old Mansion carpets/floors)
        dy_fix = 0.0
        gnl = go.m_Name.lower()
        for yk, yv in y_offsets.items():
            if yk in gnl:
                dy_fix = max(dy_fix, yv)

        prims = []
        go_min = np.array([1e9, 1e9, 1e9])
        go_max = np.array([-1e9, -1e9, -1e9])

        for mat_slot, sm_i in enumerate(sub_indices):
            if sm_i >= len(submeshes):
                continue
            mat_pptr = mats[mat_slot] if mats and mat_slot < len(mats) else None
            raw_idx = submeshes[sm_i]
            if len(raw_idx) < 3:
                continue
            midx = get_material(mat_pptr, go.m_Name, mat_slot)
            if midx is None:
                continue
            uniq, inv = np.unique(raw_idx, return_inverse=True)
            p_u = pos[uniq].astype(np.float64)
            p_w = (np.hstack([p_u, np.ones((len(p_u), 1))]) @ wm.T)[:, :3]
            px_raw = p_w[:, 0] - OX
            py_raw = p_w[:, 1] - OY + dy_fix
            pz_raw = OZ - p_w[:, 2]
            if rot_y_rad != 0.0:
                px_rot = px_raw * cos_ry + pz_raw * sin_ry
                pz_rot = -px_raw * sin_ry + pz_raw * cos_ry
                p_g = np.column_stack([px_rot, py_raw, pz_rot]).astype(np.float32)
            else:
                p_g = np.column_stack([px_raw, py_raw, pz_raw]).astype(np.float32)

            tris = inv.reshape(-1, 3)
            det = np.linalg.det(wm[:3, :3])
            if det > 0:
                tris = tris[:, [0, 2, 1]]

            # Compute normals & UVs before optional exact clipping
            n_g = None
            if nrm is not None:
                n_u = nrm[uniq].astype(np.float64)
                try:
                    nm = np.linalg.inv(wm[:3, :3]).T
                except Exception:
                    nm = wm[:3, :3]
                n_w = n_u @ nm.T
                nx_raw, ny_raw, nz_raw = n_w[:, 0], n_w[:, 1], -n_w[:, 2]
                if rot_y_rad != 0.0:
                    n_g = np.column_stack([nx_raw * cos_ry + nz_raw * sin_ry, ny_raw, -nx_raw * sin_ry + nz_raw * cos_ry])
                else:
                    n_g = np.column_stack([nx_raw, ny_raw, nz_raw])
                lens = np.linalg.norm(n_g, axis=1, keepdims=True)
                n_g = np.where(lens > 1e-6, n_g / np.maximum(lens, 1e-6), np.array([0.0, 1.0, 0.0])).astype(np.float32)

            u_g = None
            if uv0 is not None:
                u_g = uv0[uniq].astype(np.float32).copy()
                u_g[:, 1] = 1.0 - u_g[:, 1]

            if skip_fg_x is not None:
                # Hide foreground screen-blocking wall/pillars/sconces on +X side while preserving floor tiles!
                if float(p_g[:, 0].min()) >= skip_fg_x and float(p_g[:, 1].max()) > 0.20:
                    continue

            if dreammaker_cut_x is not None and go.m_Name == 'DreamMaker_836_mainroom_01':
                # CAD-exact right-wall removal:
                # 1) Sample exact front floor skirt UV and left-wall end-cap UV before modifying geometry.
                tri_pts = p_g[tris]
                skirt_uv = np.array([0.05, 0.95], dtype=np.float32)
                wall_cap_uv = np.array([0.5, 0.5], dtype=np.float32)
                if u_g is not None:
                    # Front floor skirt sits at Z ~ 3.29, Y in [-0.18, 0.01], X in [-2, 2]
                    sm = (
                        (tri_pts[:, :, 2].min(axis=1) > 3.24)
                        & (tri_pts[:, :, 1].min(axis=1) < -0.08)
                        & (tri_pts[:, :, 1].max(axis=1) < 0.03)
                        & (np.abs(tri_pts[:, :, 0].mean(axis=1)) < 2.5)
                    )
                    if sm.any():
                        su = u_g[tris[sm]].reshape(-1, 2)
                        skirt_uv = su.mean(axis=0)
                    # Back-wall top/edge trim UV (left wall front end-cap at X < -4.12, Z > 3.24, Y > 0.1)
                    wm_cap = (
                        (tri_pts[:, :, 0].max(axis=1) < -4.12)
                        & (tri_pts[:, :, 2].min(axis=1) > 3.24)
                        & (tri_pts[:, :, 1].max(axis=1) > 1.0)
                    )
                    if wm_cap.any():
                        wu = u_g[tris[wm_cap]].reshape(-1, 2)
                        wall_cap_uv = wu.mean(axis=0)

                # 2) Drop strictly right-wall triangles (all verts X >= 4.125 and max Y > 0.02)
                is_right_wall = (tri_pts[:, :, 0].min(axis=1) >= 4.125) & (tri_pts[:, :, 1].max(axis=1) > 0.02)
                tris = tris[~is_right_wall]
                if len(tris) == 0:
                    continue
                # 3) Exact Sutherland-Hodgman plane clip X <= dreammaker_cut_x (4.135)
                #    Keeps back wall outer face 100% intact (no diagonal rear hole!) and trims top-right sliver flush!
                p_g, n_g, u_g, tris = clip_triangles_x(p_g, n_g, u_g, tris, -100.0, float(dreammaker_cut_x))
                if p_g is None or len(tris) == 0:
                    continue

                # 4) Append two clean sealing quads at X = dreammaker_cut_x (facing +X):
                #    (a) Right floor edge skirt Y in [-0.18, 0.00], Z in [-3.292, 3.292]
                #    (b) Back wall right end-cap Y in [0.00, 4.06], Z in [-3.292, -3.142]
                xc = float(dreammaker_cut_x)
                y_bot = float(p_g[:, 1].min())
                y_top = float(p_g[:, 1].max())
                z_min = float(p_g[:, 2].min())
                z_max = float(p_g[:, 2].max())
                cap_p = np.array([
                    # Right floor skirt (+X normal: CCW from +X is z_max->z_min at bottom, then top)
                    [xc, y_bot, z_max], [xc, y_bot, z_min], [xc, 0.0, z_min], [xc, 0.0, z_max],
                    # Back wall right end-cap (+X normal)
                    [xc, 0.0, -3.142], [xc, 0.0, z_min], [xc, y_top, z_min], [xc, y_top, -3.142],
                ], dtype=np.float32)
                cap_n = np.array([[1.0, 0.0, 0.0]] * 8, dtype=np.float32)
                cap_u = np.array([
                    skirt_uv, skirt_uv, skirt_uv, skirt_uv,
                    wall_cap_uv, wall_cap_uv, wall_cap_uv, wall_cap_uv,
                ], dtype=np.float32)
                base_vi = len(p_g)
                cap_t = np.array([
                    [base_vi + 0, base_vi + 1, base_vi + 2],
                    [base_vi + 0, base_vi + 2, base_vi + 3],
                    [base_vi + 4, base_vi + 5, base_vi + 6],
                    [base_vi + 4, base_vi + 6, base_vi + 7],
                ], dtype=np.uint32)
                p_g = np.vstack([p_g, cap_p])
                if n_g is not None:
                    n_g = np.vstack([n_g, cap_n])
                if u_g is not None:
                    u_g = np.vstack([u_g, cap_u])
                tris = np.vstack([tris, cap_t])

            if clip_lobby_front_z is not None:
                if go.m_Name == 'Carrier_Lobby_wall_01':
                    # Exact Sutherland-Hodgman Z-clip removes the foreground cutaway wall cleanly
                    # and appends a UV-matched end-cap on the cut left 2F wall cross-section!
                    z_cut = float(clip_lobby_front_z)
                    wall_cap_uv = np.array([0.5, 0.5], dtype=np.float32)
                    if u_g is not None:
                        tri_pts = p_g[tris]
                        wm = (tri_pts[:, :, 0].max(axis=1) < -5.85) & (tri_pts[:, :, 1].max(axis=1) > 2.5)
                        if wm.any():
                            wall_cap_uv = u_g[tris[wm]].reshape(-1, 2).mean(axis=0)
                    p_g, n_g, u_g, tris = clip_triangles_z(p_g, n_g, u_g, tris, -100.0, z_cut)
                    if p_g is None or len(tris) == 0:
                        continue
                    # Seal cut left 2F wall cross-section at Z = z_cut (facing +Z, CCW from +Z)
                    cap_p = np.array([
                        [-6.465, 2.096, z_cut], [-5.96, 2.096, z_cut], [-5.96, 5.67, z_cut], [-6.465, 5.67, z_cut],
                    ], dtype=np.float32)
                    cap_n = np.array([[0.0, 0.0, 1.0]] * 4, dtype=np.float32)
                    cap_u = np.array([wall_cap_uv] * 4, dtype=np.float32)
                    bvi = len(p_g)
                    cap_t = np.array([[bvi + 0, bvi + 1, bvi + 2], [bvi + 0, bvi + 2, bvi + 3]], dtype=np.uint32)
                    p_g = np.vstack([p_g, cap_p])
                    if n_g is not None:
                        n_g = np.vstack([n_g, cap_n])
                    if u_g is not None:
                        u_g = np.vstack([u_g, cap_u])
                    tris = np.vstack([tris, cap_t])
                elif go.m_Name == 'Carrier_Lobby_floor_01':
                    # Clip floor flush with wall cut (Z <= z_cut) and cap both 1F and 2F front floor edges!
                    z_cut = float(clip_lobby_front_z)
                    skirt_uv = np.array([0.5, 0.5], dtype=np.float32)
                    if u_g is not None:
                        tri_pts = p_g[tris]
                        sm = (tri_pts[:, :, 0].min(axis=1) > 7.5) & (tri_pts[:, :, 1].min(axis=1) < -0.2)
                        if sm.any():
                            skirt_uv = u_g[tris[sm]].reshape(-1, 2).mean(axis=0)
                    p_g, n_g, u_g, tris = clip_triangles_z(p_g, n_g, u_g, tris, -100.0, z_cut)
                    if p_g is None or len(tris) == 0:
                        continue
                    # Seal the ENTIRE front cutaway facade flush at z_cap = z_cut - 0.001 (0mm gap to stairs & floor!)
                    # down to Y = -0.810 across 2F walkway, diagonal staircase trapezoid, and 1F floor skirt,
                    # plus close the left (-X) plinth face under 2F so rotating left never exposes hollow undersides!
                    z_cap = z_cut - 0.001
                    cap_p = np.array([
                        # 1) Under-2F front wall: X=[-6.465, -1.142], Y=[-0.810, 2.096] (+Z)
                        [-6.465, -0.810, z_cap], [-1.142, -0.810, z_cap], [-1.142, 2.096, z_cap], [-6.465, 2.096, z_cap],
                        # 2) Under-staircase trapezoid: (-1.142,-0.810)->(2.565,-0.810)->(2.565,0.000)->(-1.142,2.028) (+Z)
                        [-1.142, -0.810, z_cap], [2.565, -0.810, z_cap], [2.565, 0.000, z_cap], [-1.142, 2.028, z_cap],
                        # 3) 1F front skirt: X=[2.565, 8.341], Y=[-0.810, 0.000] (+Z)
                        [2.565, -0.810, z_cap], [8.341, -0.810, z_cap], [8.341, 0.000, z_cap], [2.565, 0.000, z_cap],
                        # 4) Left (-X) plinth wall under 2F: X=-6.465, Z=[-5.734, z_cap], Y=[-0.810, 2.096] (-X)
                        [-6.465, -0.810, -5.734], [-6.465, -0.810, z_cap], [-6.465, 2.096, z_cap], [-6.465, 2.096, -5.734],
                    ], dtype=np.float32)
                    cap_n = np.array(
                        [[0.0, 0.0, 1.0]] * 12 + [[-1.0, 0.0, 0.0]] * 4,
                        dtype=np.float32,
                    )
                    cap_u = np.array([skirt_uv] * 16, dtype=np.float32)
                    bvi = len(p_g)
                    cap_t = np.array([
                        [bvi + 0, bvi + 1, bvi + 2], [bvi + 0, bvi + 2, bvi + 3],
                        [bvi + 4, bvi + 5, bvi + 6], [bvi + 4, bvi + 6, bvi + 7],
                        [bvi + 8, bvi + 9, bvi + 10], [bvi + 8, bvi + 10, bvi + 11],
                        [bvi + 12, bvi + 13, bvi + 14], [bvi + 12, bvi + 14, bvi + 15],
                    ], dtype=np.uint32)
                    p_g = np.vstack([p_g, cap_p])
                    if n_g is not None:
                        n_g = np.vstack([n_g, cap_n])
                    if u_g is not None:
                        u_g = np.vstack([u_g, cap_u])
                    tris = np.vstack([tris, cap_t])
                elif go.m_Name == 'Carrier_Lobby_doorstair_01':
                    # Hide only the 2F doorway panel mounted on the removed front wall (Z > 6.45);
                    # preserve the entire interior 1F->2F staircase (Z in [4.82, 6.36])!
                    tc = p_g[tris].mean(axis=1)
                    keep = ~(tc[:, 2] > 6.45)
                    tris = tris[keep]
                    if len(tris) == 0:
                        continue
                    used_v, new_inv = np.unique(tris.reshape(-1), return_inverse=True)
                    p_g = p_g[used_v]
                    if n_g is not None:
                        n_g = n_g[used_v]
                    if u_g is not None:
                        u_g = u_g[used_v]
                    tris = new_inv.reshape(-1, 3)

            if clip_front and go.m_Name == clip_front[0]:
                _, fx_lim, fy_lim = clip_front
                tc = p_g[tris].mean(axis=1)
                keep = ~((tc[:, 0] > fx_lim) & (tc[:, 1] > fy_lim))
                tris = tris[keep]
                if len(tris) == 0:
                    continue
                used_v, new_inv = np.unique(tris.reshape(-1), return_inverse=True)
                p_g = p_g[used_v]
                if n_g is not None:
                    n_g = n_g[used_v]
                if u_g is not None:
                    u_g = u_g[used_v]
                tris = new_inv.reshape(-1, 3)

            if clip_x and go.m_Name == clip_x[0]:
                _, x0_lim, x1_lim = clip_x
                p_g, n_g, u_g, tris = clip_triangles_x(p_g, n_g, u_g, tris, x0_lim, x1_lim)
                if p_g is None or len(tris) == 0:
                    continue

            if crop_box:
                cx0, cx1, cz0, cz1 = crop_box
                tc = p_g[tris].mean(axis=1)
                keep = (tc[:, 0] >= cx0) & (tc[:, 0] <= cx1) & (tc[:, 2] >= cz0) & (tc[:, 2] <= cz1)
                tris = tris[keep]
                if len(tris) == 0:
                    continue
                used_v, new_inv = np.unique(tris.reshape(-1), return_inverse=True)
                p_g = p_g[used_v]
                if n_g is not None:
                    n_g = n_g[used_v]
                if u_g is not None:
                    u_g = u_g[used_v]
                tris = new_inv.reshape(-1, 3)

            pmin, pmax = p_g.min(axis=0), p_g.max(axis=0)
            go_min = np.minimum(go_min, pmin)
            go_max = np.maximum(go_max, pmax)
            overall_min = np.minimum(overall_min, pmin)
            overall_max = np.maximum(overall_max, pmax)
            total_tris += len(tris)

            attrs = {'POSITION': add_accessor(p_g, 5126, 'VEC3', target=34962, with_minmax=True)}
            if n_g is not None:
                attrs['NORMAL'] = add_accessor(n_g, 5126, 'VEC3', target=34962)
            if u_g is not None:
                attrs['TEXCOORD_0'] = add_accessor(u_g, 5126, 'VEC2', target=34962)

            idx_flat = tris.reshape(-1)
            if len(p_g) < 65535:
                idx_acc = add_accessor(idx_flat.astype(np.uint16), 5123, 'SCALAR', target=34963)
            else:
                idx_acc = add_accessor(idx_flat.astype(np.uint32), 5125, 'SCALAR', target=34963)
            prims.append({'attributes': attrs, 'indices': idx_acc, 'material': midx})

        if prims:
            mi = len(meshes_gltf)
            meshes_gltf.append({'name': go.m_Name, 'primitives': prims})
            ni = len(nodes_gltf)
            nodes_gltf.append({'name': go.m_Name, 'mesh': mi})
            root_children.append(ni)
            exported_mesh_boxes.append((go.m_Name, go_min, go_max, is_extra))
            if cfg.get('mansionLampGlows') and go.m_Name == 'p01_pillar_02_e':
                mansion_lamp_centers.append(0.5 * (go_min + go_max))

    # --- Synthetic visual enhancements (skip only if none configured) ---
    def append_simple_mesh(name, verts, tris, mat_dict, uvs=None, nrms=None):
        nonlocal total_tris
        midx = len(materials)
        materials.append(mat_dict)
        attrs = {'POSITION': add_accessor(verts.astype(np.float32), 5126, 'VEC3', target=34962, with_minmax=True)}
        if nrms is not None:
            attrs['NORMAL'] = add_accessor(nrms.astype(np.float32), 5126, 'VEC3', target=34962)
        if uvs is not None:
            attrs['TEXCOORD_0'] = add_accessor(uvs.astype(np.float32), 5126, 'VEC2', target=34962)
        idx_acc = add_accessor(tris.reshape(-1).astype(np.uint16), 5123, 'SCALAR', target=34963)
        mi = len(meshes_gltf)
        meshes_gltf.append({'name': name, 'primitives': [{'attributes': attrs, 'indices': idx_acc, 'material': midx}]})
        ni = len(nodes_gltf)
        nodes_gltf.append({'name': name, 'mesh': mi})
        root_children.append(ni)
        total_tris += len(tris)

    # 1. Shooting OldMansion: soft radial Gaussian billboard glow halos on every wall sconce globe
    if cfg.get('mansionLampGlows') and mansion_lamp_centers:
        res = 64
        yy, xx = np.mgrid[0:res, 0:res].astype(np.float32)
        dx = (xx - res / 2.0 + 0.5) / (res / 2.0)
        dy = (yy - res / 2.0 + 0.5) / (res / 2.0)
        rr = np.sqrt(dx * dx + dy * dy)
        falloff = np.clip(np.exp(-rr * rr * 5.0) * np.clip(1.0 - rr, 0.0, 1.0), 0.0, 1.0)
        rgba = np.zeros((res, res, 4), dtype=np.uint8)
        rgba[:, :, 0] = 255
        rgba[:, :, 1] = 224
        rgba[:, :, 2] = 148
        rgba[:, :, 3] = np.clip(falloff * 0.68 * 255.0, 0, 255).astype(np.uint8)
        bio = io.BytesIO()
        Image.fromarray(rgba, 'RGBA').save(bio, format='PNG', optimize=True)
        gtex = add_png_texture(bio.getvalue())
        gmat_idx = len(materials)
        materials.append({
            'name': 'mansion_lamp_glow',
            'pbrMetallicRoughness': {
                'baseColorFactor': [1.0, 1.0, 1.0, 1.0],
                'baseColorTexture': {'index': gtex},
                'metallicFactor': 0.0,
                'roughnessFactor': 1.0,
            },
            'extensions': {'KHR_materials_unlit': {}},
            'alphaMode': 'BLEND',
            'doubleSided': True,
            'extras': {'BA_additive': True, 'BA_depthWrite': False, 'BA_fieldEmissive': True},
        })
        rad = 0.62
        gv = np.array([[-rad, -rad, 0.0], [rad, -rad, 0.0], [rad, rad, 0.0], [-rad, rad, 0.0]], dtype=np.float32)
        gn = np.array([[0, 0, 1]] * 4, dtype=np.float32)
        gu = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], dtype=np.float32)
        gt = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint16)
        g_attrs = {
            'POSITION': add_accessor(gv, 5126, 'VEC3', target=34962, with_minmax=True),
            'NORMAL': add_accessor(gn, 5126, 'VEC3', target=34962),
            'TEXCOORD_0': add_accessor(gu, 5126, 'VEC2', target=34962),
        }
        g_idx = add_accessor(gt.reshape(-1), 5123, 'SCALAR', target=34963)
        gm_idx = len(meshes_gltf)
        meshes_gltf.append({'name': 'streetlamp_glow_billboard', 'primitives': [{'attributes': g_attrs, 'indices': g_idx, 'material': gmat_idx}]})
        for gi, ctr in enumerate(mansion_lamp_centers):
            ni = len(nodes_gltf)
            nodes_gltf.append({
                'name': f'streetlamp_glow_{gi}',
                'mesh': gm_idx,
                'translation': [float(ctr[0]), float(ctr[1]), float(ctr[2])],
                'extras': {'BA_fxBillboard': True},
            })
            root_children.append(ni)
            total_tris += 2

        # Solid dark-wood under-floor slab sealing hairline tile seams so desktop background never bleeds through!
        if not raw_mode:
            sx0, sx1 = -2.50, 2.50
            sz0, sz1 = -9.60, 7.65
            sy_top, sy_bot = -0.004, -0.14
            bv = np.array([
                # Top backing face (+Y)
                [sx0, sy_top, sz0], [sx0, sy_top, sz1], [sx1, sy_top, sz1], [sx1, sy_top, sz0],
                # Front skirt (+Z)
                [sx0, sy_bot, sz1], [sx1, sy_bot, sz1], [sx1, sy_top, sz1], [sx0, sy_top, sz1],
                # Back skirt (-Z)
                [sx1, sy_bot, sz0], [sx0, sy_bot, sz0], [sx0, sy_top, sz0], [sx1, sy_top, sz0],
                # Right skirt (+X)
                [sx1, sy_bot, sz1], [sx1, sy_bot, sz0], [sx1, sy_top, sz0], [sx1, sy_top, sz1],
                # Left skirt (-X)
                [sx0, sy_bot, sz0], [sx0, sy_bot, sz1], [sx0, sy_top, sz1], [sx0, sy_top, sz0],
            ], dtype=np.float32)
            bn = np.array(
                [[0, 1, 0]] * 4 + [[0, 0, 1]] * 4 + [[0, 0, -1]] * 4 + [[1, 0, 0]] * 4 + [[-1, 0, 0]] * 4,
                dtype=np.float32,
            )
            bt = np.array([
                [0, 1, 2], [0, 2, 3],
                [4, 5, 6], [4, 6, 7],
                [8, 9, 10], [8, 10, 11],
                [12, 13, 14], [12, 14, 15],
                [16, 17, 18], [16, 18, 19],
            ], dtype=np.uint16)
            append_simple_mesh(
                'mansion_floor_backing',
                bv,
                bt,
                {
                    'name': 'mansion_floor_backing_mat',
                    'pbrMetallicRoughness': {
                        'baseColorFactor': [0.16, 0.11, 0.14, 1.0],
                        'metallicFactor': 0.0,
                        'roughnessFactor': 1.0,
                    },
                    'extensions': {'KHR_materials_unlit': {}},
                    'alphaMode': 'OPAQUE',
                    'doubleSided': True,
                },
                nrms=bn,
            )

    # 2. Defense Beach: animated tropical ocean water plane under the floating swim ring
    if cfg.get('beachWaterPlane'):
        wx0, wx1 = float(overall_min[0]) - 0.1, float(overall_max[0]) + 0.1
        wz0, wz1 = float(overall_min[2]) - 0.1, float(overall_max[2]) + 0.1
        wy = -0.15
        wv = np.array([[wx0, wy, wz0], [wx1, wy, wz0], [wx1, wy, wz1], [wx0, wy, wz1]], dtype=np.float32)
        wn = np.array([[0, 1, 0]] * 4, dtype=np.float32)
        wu = np.array([[0, 0], [4, 0], [4, 5], [0, 5]], dtype=np.float32)
        wt = np.array([[0, 2, 1], [0, 3, 2]], dtype=np.uint16)
        append_simple_mesh(
            'harbor_water_surface',
            wv,
            wt,
            {
                'name': 'defense_beach_sea',
                'pbrMetallicRoughness': {
                    'baseColorFactor': [0.14, 0.64, 0.88, 1.0],
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'OPAQUE',
                'doubleSided': True,
                'extras': {
                    'BA_harborWater': {
                        'deepColor': [0.07, 0.44, 0.72],
                        'shallowColor': [0.22, 0.76, 0.92],
                        'foamColor': [0.80, 0.96, 1.00],
                        'sparkleColor': [0.90, 0.99, 1.00],
                        'speed': 0.52,
                    },
                },
            },
            uvs=wu,
            nrms=wn,
        )

    # 3. Carrier Bridge Day/Sunset/Night: single-sided sky+clouds backdrop inside rear panoramic glass + subtle glass sheen
    if cfg.get('bridgeSkyBackdrop'):
        bmode = cfg['bridgeSkyBackdrop']
        sky_tex_i = add_png_texture(make_sky_clouds_png(bmode))
        # Rear panoramic observation window opening (6-vertex chamfered hexagon matching exact inner roof bevel!)
        bv = np.array([
            [-3.32, 0.30, -4.28],
            [3.32, 0.30, -4.28],
            [3.32, 2.28, -4.28],
            [2.12, 3.22, -4.28],
            [-2.12, 3.22, -4.28],
            [-3.32, 2.28, -4.28],
        ], dtype=np.float32)
        bn = np.array([[0, 0, 1]] * 6, dtype=np.float32)
        bu = np.array([
            [0.0, 1.0],
            [1.0, 1.0],
            [1.0, 0.32],
            [0.82, 0.0],
            [0.18, 0.0],
            [0.0, 0.32],
        ], dtype=np.float32)
        bt = np.array([[0, 1, 2], [0, 2, 3], [0, 3, 4], [0, 4, 5]], dtype=np.uint16)
        append_simple_mesh(
            'window_sky_backdrop',
            bv,
            bt,
            {
                'name': f'carrier_bridge_sky_{bmode}',
                'pbrMetallicRoughness': {
                    'baseColorFactor': [1.0, 1.0, 1.0, 1.0],
                    'baseColorTexture': {'index': sky_tex_i},
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'OPAQUE',
                'doubleSided': False,
                'extras': {'BA_fieldBackdrop': True, 'BA_fieldEmissive': True},
            },
            uvs=bu,
            nrms=bn,
        )
        # Subtle translucent glass canopy tint strictly tucked inside front panoramic nose struts
        glass_col = {
            'day': [0.58, 0.84, 1.0, 0.14],
            'sunset': [1.0, 0.72, 0.50, 0.16],
            'night': [0.24, 0.42, 0.78, 0.18],
        }[bmode]
        gv = np.array([
            # Front lower panoramic glass (strictly inside frame struts)
            [-2.05, 0.42, 4.02], [2.05, 0.42, 4.02], [2.28, 2.02, 3.38], [-2.28, 2.02, 3.38],
            # Left angled nose glass
            [-3.32, 0.42, 2.58], [-2.05, 0.42, 4.02], [-2.28, 2.02, 3.38], [-3.28, 2.18, 2.28],
            # Right angled nose glass
            [2.05, 0.42, 4.02], [3.32, 0.42, 2.58], [3.28, 2.18, 2.28], [2.28, 2.02, 3.38],
        ], dtype=np.float32)
        gt = np.array([
            [0, 2, 1], [0, 3, 2],
            [4, 6, 5], [4, 7, 6],
            [8, 10, 9], [8, 11, 10],
        ], dtype=np.uint16)
        append_simple_mesh(
            'bridge_canopy_glass',
            gv,
            gt,
            {
                'name': f'carrier_bridge_glass_{bmode}',
                'pbrMetallicRoughness': {
                    'baseColorFactor': glass_col,
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'BLEND',
                'doubleSided': True,
                'extras': {'BA_depthWrite': False, 'BA_fieldBackdrop': True},
            },
        )

    if not root_children:
        print(f'  [WARN] Zero primitives exported for {stage_id}')
        return None

    root_idx = len(nodes_gltf)
    nodes_gltf.append({'name': stage_id, 'children': root_children, 'translation': [0.0, 0.0, 0.0]})

    idle_in = add_accessor(np.array([0.0, 1.0], dtype=np.float32), 5126, 'SCALAR', with_minmax=True)
    idle_out = add_accessor(np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), 5126, 'VEC3')
    animations = [{
        'name': 'idle',
        'samplers': [{'input': idle_in, 'interpolation': 'LINEAR', 'output': idle_out}],
        'channels': [{'sampler': 0, 'target': {'node': root_idx, 'path': 'translation'}}],
    }]

    doc = {
        'asset': {'version': '2.0', 'generator': 'BA-Desktop-Pet nonbattle-scene-exporter'},
        'extensionsUsed': ['KHR_materials_unlit'],
        'scene': 0,
        'scenes': [{'name': stage_id, 'nodes': [root_idx]}],
        'nodes': nodes_gltf,
        'meshes': meshes_gltf,
        'materials': materials,
        'textures': textures,
        'images': images,
        'samplers': samplers,
        'animations': animations,
        'accessors': accessors,
        'bufferViews': buffer_views,
        'buffers': [{'byteLength': len(bin_buf)}],
    }
    out_glb = OUT_MODELS / f'{stage_id}.glb'
    save(out_glb, doc, bytes(bin_buf))

    w_min_x = round(float(overall_min[0]), 2)
    w_max_x = round(float(overall_max[0]), 2)
    w_min_y = round(float(overall_min[1]), 2)
    w_max_y = round(float(overall_max[1]), 2)
    w_min_z = round(float(overall_min[2]), 2)
    w_max_z = round(float(overall_max[2]), 2)
    framing = {
        'min': [w_min_x, max(-2.0, w_min_y), w_min_z],
        'max': [w_max_x, min(14.0, max(3.5, w_max_y)), w_max_z],
    }
    print(f'  OK {stage_id:38s}: meshes={len(meshes_gltf):3d} tris={total_tris:6d} tex={len(textures):2d} size={out_glb.stat().st_size/1024:6.1f}KB bounds=X[{w_min_x},{w_max_x}] Y[{w_min_y},{w_max_y}] Z[{w_min_z},{w_max_z}]')
    if raw_mode:
        return {'rawModel': f'{stage_id}.glb', 'rawFramingBounds': framing, 'rawId': stage_id}

    span_x = w_max_x - w_min_x
    span_z = w_max_z - w_min_z
    cx = 0.5 * (w_min_x + w_max_x)
    cz = 0.5 * (w_min_z + w_max_z)
    walk_rx = min(max(1.5, span_x * 0.28), 6.0)
    walk_rz = min(max(1.5, span_z * 0.28), 6.0)

    walk_bounds = cfg.get('explicitWalkBounds') or {
        'minX': round(cx - walk_rx, 2),
        'maxX': round(cx + walk_rx, 2),
        'minZ': round(cz - walk_rz, 2),
        'maxZ': round(cz + walk_rz, 2),
    }
    spawn = cfg.get('explicitSpawn') or {'x': round(cx, 2), 'z': round(cz, 2), 'yaw': 0}

    # Compute obstacles
    obstacles = list(cfg.get('explicitObstacles', []))
    if cfg.get('autoObstacles'):
        skip_kws = cfg.get('obstacleSkipKeywords', ())
        pad = cfg.get('obstaclePad', 0.06)
        for idx_o, (mname, gmin, gmax, _) in enumerate(exported_mesh_boxes):
            ml = mname.lower()
            if any(sk in ml for sk in skip_kws):
                continue
            # Ignore things hanging high above characters (clocks, aircon, ceiling lights) or flat carpets
            if gmax[1] < 0.10 or gmin[1] > 1.35:
                continue
            sx, sz = gmax[0] - gmin[0], gmax[2] - gmin[2]
            if sx > 6.5 or sz > 6.5 or sx < 0.08 or sz < 0.08:
                continue
            # Skip obstacles completely outside walkBounds
            if gmax[0] < walk_bounds['minX'] - 0.3 or gmin[0] > walk_bounds['maxX'] + 0.3 or gmax[2] < walk_bounds['minZ'] - 0.3 or gmin[2] > walk_bounds['maxZ'] + 0.3:
                continue
            obstacles.append({
                'id': f'{mname}_{idx_o}',
                'minX': round(float(gmin[0]) - pad, 2),
                'maxX': round(float(gmax[0]) + pad, 2),
                'minZ': round(float(gmin[2]) - pad, 2),
                'maxZ': round(float(gmax[2]) + pad, 2),
            })

    stage_spec = {
        'id': stage_id,
        'name': cfg['stageName'],
        'model': f'{stage_id}.glb',
        'defaultActor': cfg['defaultActor'],
        'spawn': spawn,
        'walkBounds': walk_bounds,
        'framingBounds': framing,
        'obstacles': obstacles,
        'propInteractions': [],
        'inspectSpots': cfg.get('inspectSpots', []),
        'idleLines': cfg.get('idleLines', []),
    }
    if cfg.get('lightingPreset'):
        stage_spec['lightingPreset'] = cfg['lightingPreset']

    # Special 2-floor zones for Carrier Lobby (1F Y=0.00 lounge + 2F Y=2.10 balcony)
    if cfg.get('lobbyMultiFloor'):
        # Inspect exported extra furniture boxes to build exact 1F & 2F obstacles!
        obs_1f = []
        obs_2f = []
        for idx_o, (mname, gmin, gmax, is_ex) in enumerate(exported_mesh_boxes):
            if not is_ex:
                continue
            if 'door' in mname.lower():
                continue
            sx, sz = gmax[0] - gmin[0], gmax[2] - gmin[2]
            if sx < 0.12 or sz < 0.12:
                continue
            box = {
                'id': f'{mname}_{idx_o}',
                'minX': round(float(gmin[0]) - 0.10, 2),
                'maxX': round(float(gmax[0]) + 0.10, 2),
                'minZ': round(float(gmin[2]) - 0.10, 2),
                'maxZ': round(float(gmax[2]) + 0.10, 2),
            }
            if gmin[1] >= 1.5:
                obs_2f.append(box)
            else:
                obs_1f.append(box)
        # Note: Carrier_Lobby_wall_01 back wall inner face sits at Z = -5.01, right wall at X = +7.33,
        # left wall (2F) at X = -5.92, divider stair at X = -1.8. Keep >= 0.65m clearance from all walls!
        obs_1f.append({'id': 'lobby_planter', 'minX': -2.05, 'maxX': 0.55, 'minZ': -5.45, 'maxZ': -3.60})
        obs_1f.append({'id': 'lobby_gamingspace_back', 'minX': 2.70, 'maxX': 6.40, 'minZ': -5.40, 'maxZ': -1.05})
        stage_spec['spawn'] = {'x': 1.8, 'z': 0.4, 'yaw': 0}
        stage_spec['walkBounds'] = {'minX': -1.10, 'maxX': 6.05, 'minZ': -4.25, 'maxZ': 3.55}
        stage_spec['obstacles'] = obs_1f
        stage_spec['floorZones'] = [
            {
                'id': '1F',
                'y': 0.0,
                'spawn': {'x': 1.8, 'z': 0.4, 'yaw': 0},
                'walkBounds': {'minX': -1.10, 'maxX': 6.05, 'minZ': -4.25, 'maxZ': 3.55},
                'obstacles': obs_1f,
                'actors': ['aris_battle', 'kei', 'momoi_coat', 'midori_coat', 'yuzu_battle'],
            },
            {
                'id': '2F',
                'y': 2.10,
                'spawn': {'x': -3.1, 'z': -0.8, 'yaw': 1.2},
                'walkBounds': {'minX': -5.45, 'maxX': -2.20, 'minZ': -4.25, 'maxZ': 3.25},
                'obstacles': obs_2f,
                'actors': ['rio_battle', 'himari_battle', 'toki_battle', 'eimi_battle'],
            },
        ]

    preset_entry = {
        'id': cfg['presetId'],
        'name': cfg['name'],
        'official': True,
        'width': max(8, min(18, int(round(span_x)))),
        'depth': max(8, min(18, int(round(span_z)))),
        'floor': '',
        'wall': '',
        'background': '',
        'fieldStage': stage_id,
        'fieldControl': 'auto',
        'defaultMode': 'visit',
        'defaultVisitors': cfg.get('visitors', [cfg['defaultActor']]),
        'items': [],
    }
    return stage_spec, preset_entry


def export_group(group_name, configs):
    if group_name == 'iaworldraid':
        # Targeted exact Carrier + Lobby furniture bundles (avoids 90+ unrelated prolog/FX bundles!)
        ia_pats = [
            'iaworldraid-artlevel-_mxload-prefabs-*',
            '*iaworldraid-scenes-*materials*',
            '*iaworldraid-scenes-*meshes*',
            '*iaworldraid-scenes-*textures*',
            '*iaworldraid-scenes-*prefabs*',
        ] + LOBBY_EXTRA_PATTERNS
        dep_bundles = []
        for pat in ia_pats:
            dep_bundles.extend(sorted(SEL.glob(pat)))
        dep_bundles = sorted(set(dep_bundles))
    else:
        g_pats = {
            'dreammaker': ['*dreammaker*'],
            'shooting': ['*shooting*', '*oldmansion*'],
            'defense': ['*defense*', '*beach*'],
            'janken': ['*janken*'],
        }[group_name]
        dep_bundles = []
        for gp in g_pats:
            dep_bundles.extend(sorted(R98_MINI.glob(gp + '.bundle')))
        dep_bundles = sorted(set(dep_bundles))

    print(f'\n[{group_name}] Loading {len(dep_bundles)} bundles for {len(configs)} scenes...')
    env = UnityPy.load(*map(str, dep_bundles))
    env_mats_by_name = {}
    for o in env.objects:
        if o.type.name == 'Material':
            try:
                mn = o.read().m_Name
                if mn:
                    env_mats_by_name[mn.lower()] = o
            except Exception:
                pass

    mesh_decode_cache = {}
    results = []
    for cfg in configs:
        res = export_single_scene(env, env_mats_by_name, mesh_decode_cache, cfg, raw_mode=False)
        if not res:
            continue
        stage_spec, preset_entry = res
        raw_entry = None
        if cfg.get('rawDescription'):
            raw_info = export_single_scene(env, env_mats_by_name, mesh_decode_cache, cfg, raw_mode=True)
            if raw_info:
                stage_spec['rawModel'] = raw_info['rawModel']
                stage_spec['rawFramingBounds'] = raw_info['rawFramingBounds']
                stage_spec['rawDescription'] = cfg['rawDescription']
                raw_entry = {
                    'id': raw_info['rawId'],
                    'name': stage_spec['name'] + '（原版未处理）',
                    'model': raw_info['rawModel'],
                }
        results.append((stage_spec, preset_entry, raw_entry))
    return results


def main():
    by_group = {}
    for c in SCENES:
        by_group.setdefault(c['group'], []).append(c)

    all_stages = {}
    all_presets = []
    all_raw_catalog = []
    for gname, cfgs in by_group.items():
        for st, pr, raw_cat in export_group(gname, cfgs):
            all_stages[st['id']] = st
            all_presets.append(pr)
            if raw_cat:
                all_raw_catalog.append(raw_cat)

    OUT_JSON.write_text(json.dumps({'stages': all_stages, 'presets': all_presets}, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f'\nWrote {OUT_JSON} with {len(all_stages)} stages, {len(all_presets)} presets & {len(all_raw_catalog)} raw variants.')

    # Merge into src/cafe-presets.json (idempotent)
    presets_path = ROOT / 'src' / 'cafe-presets.json'
    presets_doc = json.loads(presets_path.read_text(encoding='utf8'))
    new_ids = {p['id'] for p in all_presets}
    presets_doc = [p for p in presets_doc if p.get('id') not in new_ids]
    presets_doc.extend(all_presets)
    presets_path.write_text(json.dumps(presets_doc, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f'Updated {presets_path}: total presets = {len(presets_doc)}')

    # Merge FieldStage entries (including _raw) into furniture/catalog.json (idempotent list)
    cat_path = ROOT / 'furniture' / 'catalog.json'
    cat_list = json.loads(cat_path.read_text(encoding='utf8'))
    new_sids = set(all_stages.keys()) | {r['id'] for r in all_raw_catalog}
    cat_list = [it for it in cat_list if it.get('id') not in new_sids]
    for sid, st in all_stages.items():
        cat_list.append({
            'id': sid,
            'name': st['name'],
            'category': 'Special',
            'subCategory': 'FieldStage',
            'subCategoryLabel': '探索场景',
            'model': st['model'],
            'clip': 'idle',
            'duration': 1.0,
            'yaw': 0,
            'sourceTimeline': sid,
        })
    for rc in all_raw_catalog:
        cat_list.append({
            'id': rc['id'],
            'name': rc['name'],
            'category': 'Special',
            'subCategory': 'FieldStage',
            'subCategoryLabel': '探索场景',
            'model': rc['model'],
            'clip': 'idle',
            'duration': 1.0,
            'yaw': 0,
            'sourceTimeline': rc['id'],
        })
    cat_path.write_text(json.dumps(cat_list, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f'Updated {cat_path}: total catalog items = {len(cat_list)}')


if __name__ == '__main__':
    main()
