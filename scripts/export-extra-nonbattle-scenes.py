"""Export ALL missing non-battle 3D scenes from official Blue Archive bundles:
  - IAWorldRaid Carrier (5 stages): Bridge (Day / Sunset / Night), Hangar, Lobby
  - Minigame DreamMaker (2 stages): Band Rehearsal Room (Ensemble & Dessert Tea)
  - Minigame Shooting (1 stage): Old Mansion Courtyard (mb_03_oldmansion_p01_d)
  - Minigame Defense (1 stage): Seaside Beach Defense (db_02_beachstage_08)
  - Minigame Janken (2 stages): Janken Arena (Day & Night)

Outputs:
  - furniture/models/<stageId>.glb (11 GLBs)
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
from PIL import Image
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
        'visitors': ['momoi_coat', 'midori_coat', 'aris_battle', 'kei', 'rio_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad'},
        'floorKeywords': ('floor', 'bridge', 'deck', 'ground'),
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
        'visitors': ['momoi_coat', 'midori_coat', 'aris_battle', 'kei', 'rio_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad'},
        'floorKeywords': ('floor', 'bridge', 'deck', 'ground'),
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
        'visitors': ['momoi_coat', 'midori_coat', 'aris_battle', 'kei', 'rio_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad'},
        'floorKeywords': ('floor', 'bridge', 'deck', 'ground'),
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
        'floorKeywords': ('avantguard', 'box_01', 'desk_01'),
        'floorUseMinY': True,
        'idleLines': ['机库里停着先锋君和强化舱呢…', '装备的整备状态都很良好。', '姐姐又跑到舰桥那边去了吗？'],
    },
    {
        'group': 'iaworldraid',
        'bundle': 'iaworldraid-artlevel-_mxload-prefabs-2026-01-04_assets_all_1352053711.bundle',
        'kind': 'prefab',
        'containerMatch': 'ia_artlevel_day.prefab',
        'subtree': 'Carrier_Lobby',
        'presetId': 'official-carrier-lobby',
        'stageId': 'carrier_lobby_stage',
        'name': '母舰场景：飞空母舰 · 船舱大厅',
        'stageName': '飞空母舰 · 船舱大厅',
        'defaultActor': 'aris_battle',
        'visitors': ['aris_battle', 'kei', 'momoi_coat', 'midori_coat', 'toki_battle'],
        'skipSubtrees': {'Collision', 'Bake_Lights', 'Lights', 'EnemyMovePath', 'ScenePPV'},
        'skipNames': {'Plane', 'Fade', 'Fade_1', 'Quad', 'Carrier_Lobby_backupground'},
        'floorKeywords': ('floor', 'path', 'lobby'),
        'idleLines': ['欢迎来到飞空母舰船舱大厅！', '厨房和休息区都在这里哦 ♪', '爱丽丝随时准备出发冒险！'],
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
        'clipMeshFrontX': ('DreamMaker_836_mainroom_01', 3.85, 0.12),
        'floorKeywords': ('mainroom', 'floor', 'room'),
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
        'clipMeshFrontX': ('DreamMaker_836_mainroom_01', 3.85, 0.12),
        'floorKeywords': ('mainroom', 'floor', 'room'),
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
        'cropBox': (-3.5, 3.5, -9.5, 7.5),
        'strictCropProps': True,
        'floorKeywords': ('maintop', 'carpet', 'floor', 'ground', 'tile'),
        'idleLines': ['旧宅长廊里好像藏着不少机关呢！', '女仆队出发，开始清扫作战！', '小心周围的障碍物哦 ♪'],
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
        'floorKeywords': ('ground', 'floor'),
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
        'floorKeywords': ('ground', 'floor'),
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


def export_group(group_name, configs):
    if group_name == 'iaworldraid':
        root_bundles = sorted({str(SEL / c['bundle']) for c in configs})
        dep_bundles = collect_deps(root_bundles, max_depth=3)
    else:
        # Load all fresh r98 minigame bundles for this group + common textures
        g_pats = {
            'dreammaker': ['*dreammaker*'],
            'shooting': ['*shooting*', '*oldmansion*'],
            'defense': ['*defense*', '*beach*'],
            'janken': ['*janken*'],
        }[group_name]
        dep_bundles = []
        for gp in g_pats:
            dep_bundles.extend(sorted(R98_MINI.glob(gp + '.bundle')))
        # Also include any matching selected bundles as fallback for shared shaders/textures
        dep_bundles = sorted(set(dep_bundles))
    print(f'\n[{group_name}] Loading {len(dep_bundles)} bundles for {len(configs)} scenes...')
    env = UnityPy.load(*map(str, dep_bundles))
    mesh_decode_cache = {}
    results = []

    for cfg in configs:
        stage_id = cfg['stageId']
        skip_subtrees = set(cfg.get('skipSubtrees', set()))
        skip_names = set(cfg.get('skipNames', set()))
        crop_box = cfg.get('cropBox')
        strict_crop = cfg.get('strictCropProps', False)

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
            # Unity scene: find root GameObject matching cfg['subtree']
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
            continue

        # Reset root's own translation so room is near origin before auto-centering
        nodes_list = walk_transform_tree(root_tr, skip_subtrees, force_root_active=force_root)
        root_inv = np.linalg.inv(local_mat(root_tr))

        # Pass 1: collect renderables & compute bounds to auto-center XZ and floor Y=0
        renderables = []
        all_pts_min = np.array([1e9, 1e9, 1e9])
        all_pts_max = np.array([-1e9, -1e9, -1e9])
        floor_ys = []
        floor_xs = []
        floor_zs = []
        f_kws = cfg.get('floorKeywords', ('floor', 'ground', 'deck'))

        for go, tr, wm_raw in nodes_list:
            if go.m_Name in skip_names or is_outline_name(go.m_Name):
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
            if 'MeshFilter' not in comps or 'MeshRenderer' not in comps:
                continue
            mf = comps['MeshFilter'].read()
            mr = comps['MeshRenderer'].read()
            if not mr.m_Enabled or not mf.m_Mesh.path_id:
                continue
            try:
                mesh_obj = mf.m_Mesh.deref()
            except Exception:
                continue
            mkey = (mesh_obj.assets_file.name, mesh_obj.path_id)
            if mkey not in mesh_decode_cache:
                mesh_decode_cache[mkey] = decode_mesh(mesh_obj)
            pos, nrm, uv0, submeshes = mesh_decode_cache[mkey]
            if pos is None or len(pos) == 0:
                continue
            wm = root_inv @ wm_raw
            sb = getattr(mr, 'm_StaticBatchInfo', None)
            is_batched = bool(sb and sb.subMeshCount > 0)
            if is_batched:
                wm = root_inv
                sub_indices = list(range(sb.firstSubMesh, sb.firstSubMesh + sb.subMeshCount))
            else:
                sub_indices = list(range(len(submeshes)))

            # Sample bounds
            all_idx = np.concatenate([submeshes[i] for i in sub_indices if i < len(submeshes) and len(submeshes[i]) >= 3]) if sub_indices else np.empty(0, dtype=np.uint32)
            if len(all_idx) < 3:
                continue
            u = np.unique(all_idx)
            pw = (np.hstack([pos[u].astype(np.float64), np.ones((len(u), 1))]) @ wm.T)[:, :3]
            bmin = pw.min(axis=0)
            bmax = pw.max(axis=0)
            # Ignore absurd distant skyboxes (> 80m span)
            span = bmax - bmin
            if span[0] > 90 or span[2] > 90:
                continue
            all_pts_min = np.minimum(all_pts_min, bmin)
            all_pts_max = np.maximum(all_pts_max, bmax)
            nl = go.m_Name.lower()
            if any(k in nl for k in f_kws):
                if cfg.get('floorUseMinY'):
                    floor_ys.append(float(bmin[1]))
                else:
                    floor_ys.append(float(np.percentile(pw[:, 1], 15)))
                floor_xs.extend([float(bmin[0]), float(bmax[0])])
                floor_zs.extend([float(bmin[2]), float(bmax[2])])
            renderables.append((go, mr, pos, nrm, uv0, submeshes, sub_indices, wm, bmin, bmax))

        if not renderables:
            print(f'  [WARN] No renderable meshes for {stage_id}')
            continue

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
                bv = add_view(buf.getvalue())
                img_i = len(images)
                images.append({'bufferView': bv, 'mimeType': 'image/png'})
                tex_i = len(textures)
                textures.append({'sampler': 0, 'source': img_i})
                tex_cache[tkey] = (tex_i, has_alpha)
                return tex_i, has_alpha
            except Exception:
                tex_cache[tkey] = (None, False)
                return None, False

        def get_material(mat_pptr, go_name):
            if not mat_pptr or not mat_pptr.path_id:
                return None
            try:
                mobj = mat_pptr.deref()
            except Exception:
                return None
            mkey = (mobj.assets_file.name, mobj.path_id)
            if mkey in mat_cache:
                return mat_cache[mkey]
            md = mobj.read()
            mname = md.m_Name or 'mat'
            nl = mname.lower()
            gnl = go_name.lower()
            if nl in ('sb_03_oldmansion_floor', 'shooting_test_01'):
                mat_cache[mkey] = None
                return None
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

            # Determine shader/alpha behavior cleanly BEFORE encoding texture!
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

            # Guard against untextured opaque FX blocker planes/cones
            is_fx = ('fx_' in nl or 'fx_' in gnl or ('light' in nl and 'beam' in nl) or 'shining' in nl or 'glow' in nl or 'additive' in shader_name or '_add' in nl)
            src_blend = int(flt_map.get('_SrcBlend', 1))
            dst_blend = int(flt_map.get('_DstBlend', 0))
            is_additive = (dst_blend == 1 and src_blend in (1, 5)) or 'add' in shader_name or '_add' in nl
            is_blend = (dst_blend == 10 and src_blend == 5) or 'transparent' in shader_name or 'glass' in nl or 'water' in nl or base_col[3] < 0.98
            # IMPORTANT: BA E-Standard opaque textures pack specular/emissive in Alpha!
            # Only treat as cutout MASK when shader/material explicitly declares AlphaClip/Cutout/_a suffix.
            is_cutout = (not is_blend and not is_additive) and (
                'cutout' in shader_name
                or flt_map.get('_AlphaClip', 0) > 0.5
                or nl.endswith('_a')
                or nl.endswith('_a2')
                or '_alpha' in nl
                or 'minigame_858_zone' in nl and '_obj_' in nl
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

            # Lift dark untextured fallback slightly if needed, keep textured colors crisp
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

        rot_y_rad = math.radians(cfg.get('rotY_deg', 0.0))
        cos_ry, sin_ry = math.cos(rot_y_rad), math.sin(rot_y_rad)

        for go, mr, pos, nrm, uv0, submeshes, sub_indices, wm, bmin, bmax in renderables:
            if crop_box and strict_crop:
                cx0, cx1, cz0, cz1 = crop_box
                # Convert Unity bounds to GLB coords (x - OX, y - OY, OZ - z)
                gx0, gx1 = bmin[0] - OX, bmax[0] - OX
                gz0, gz1 = OZ - bmax[2], OZ - bmin[2]
                is_giant = (gx1 - gx0) > 26 or (gz1 - gz0) > 26
                if not is_giant and (gx0 < cx0 - 0.5 or gx1 > cx1 + 0.5 or gz0 < cz0 - 0.5 or gz1 > cz1 + 0.5):
                    continue

            prims = []
            for mat_slot, sm_i in enumerate(sub_indices):
                if sm_i >= len(submeshes) or mat_slot >= len(mr.m_Materials):
                    continue
                raw_idx = submeshes[sm_i]
                if len(raw_idx) < 3:
                    continue
                midx = get_material(mr.m_Materials[mat_slot], go.m_Name)
                if midx is None:
                    continue
                uniq, inv = np.unique(raw_idx, return_inverse=True)
                p_u = pos[uniq].astype(np.float64)
                p_w = (np.hstack([p_u, np.ones((len(p_u), 1))]) @ wm.T)[:, :3]
                px_raw = p_w[:, 0] - OX
                py_raw = p_w[:, 1] - OY
                pz_raw = OZ - p_w[:, 2]
                if rot_y_rad != 0.0:
                    px_rot = px_raw * cos_ry + pz_raw * sin_ry
                    pz_rot = -px_raw * sin_ry + pz_raw * cos_ry
                    p_g = np.column_stack([px_rot, py_raw, pz_rot]).astype(np.float32)
                else:
                    p_g = np.column_stack([px_raw, py_raw, pz_raw]).astype(np.float32)

                tris = inv.reshape(-1, 3)
                # Flip winding if reflection (Unity LH -> glTF RH flips Z, so det(wm[:3,:3]) > 0 needs flip)
                det = np.linalg.det(wm[:3, :3])
                if det > 0:
                    tris = tris[:, [0, 2, 1]]

                clip_front = cfg.get('clipMeshFrontX')
                if clip_front and go.m_Name == clip_front[0]:
                    _, fx_lim, fy_lim = clip_front
                    tc = p_g[tris].mean(axis=1)
                    keep = ~((tc[:, 0] > fx_lim) & (tc[:, 1] > fy_lim))
                    tris = tris[keep]
                    if len(tris) == 0:
                        continue
                    used_v, new_inv = np.unique(tris.reshape(-1), return_inverse=True)
                    p_g = p_g[used_v]
                    uniq = uniq[used_v]
                    tris = new_inv.reshape(-1, 3)

                if crop_box:
                    cx0, cx1, cz0, cz1 = crop_box
                    tc = p_g[tris].mean(axis=1)
                    keep = (tc[:, 0] >= cx0) & (tc[:, 0] <= cx1) & (tc[:, 2] >= cz0) & (tc[:, 2] <= cz1)
                    tris = tris[keep]
                    if len(tris) == 0:
                        continue
                    # Re-compact vertices
                    used_v, new_inv = np.unique(tris.reshape(-1), return_inverse=True)
                    p_g = p_g[used_v]
                    uniq = uniq[used_v]
                    tris = new_inv.reshape(-1, 3)

                overall_min = np.minimum(overall_min, p_g.min(axis=0))
                overall_max = np.maximum(overall_max, p_g.max(axis=0))
                total_tris += len(tris)

                attrs = {'POSITION': add_accessor(p_g, 5126, 'VEC3', target=34962, with_minmax=True)}
                if nrm is not None:
                    n_u = nrm[uniq].astype(np.float64)
                    # Inverse transpose normal transform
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
                    attrs['NORMAL'] = add_accessor(n_g, 5126, 'VEC3', target=34962)
                if uv0 is not None:
                    u_g = uv0[uniq].astype(np.float32).copy()
                    u_g[:, 1] = 1.0 - u_g[:, 1]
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

        if not root_children:
            print(f'  [WARN] Zero primitives exported for {stage_id}')
            continue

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

        # Compute clean walkBounds (inner 55% of floor extent, clamped safely) and framingBounds
        w_min_x = round(float(overall_min[0]), 2)
        w_max_x = round(float(overall_max[0]), 2)
        w_min_y = round(float(overall_min[1]), 2)
        w_max_y = round(float(overall_max[1]), 2)
        w_min_z = round(float(overall_min[2]), 2)
        w_max_z = round(float(overall_max[2]), 2)

        span_x = w_max_x - w_min_x
        span_z = w_max_z - w_min_z
        cx = 0.5 * (w_min_x + w_max_x)
        cz = 0.5 * (w_min_z + w_max_z)
        walk_rx = min(max(1.5, span_x * 0.28), 6.0)
        walk_rz = min(max(1.5, span_z * 0.28), 6.0)

        stage_spec = {
            'id': stage_id,
            'name': cfg['stageName'],
            'model': f'{stage_id}.glb',
            'defaultActor': cfg['defaultActor'],
            'spawn': {'x': round(cx, 2), 'z': round(cz, 2), 'yaw': 0},
            'walkBounds': {
                'minX': round(cx - walk_rx, 2),
                'maxX': round(cx + walk_rx, 2),
                'minZ': round(cz - walk_rz, 2),
                'maxZ': round(cz + walk_rz, 2),
            },
            'framingBounds': {
                'min': [w_min_x, max(-2.0, w_min_y), w_min_z],
                'max': [w_max_x, min(12.0, max(3.5, w_max_y)), w_max_z],
            },
            'obstacles': [],
            'propInteractions': [],
            'inspectSpots': [],
            'idleLines': cfg.get('idleLines', []),
        }
        if cfg.get('lightingPreset'):
            stage_spec['lightingPreset'] = cfg['lightingPreset']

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
        results.append((stage_spec, preset_entry, {
            'stageId': stage_id,
            'meshes': len(meshes_gltf),
            'tris': total_tris,
            'textures': len(textures),
            'kb': round(out_glb.stat().st_size / 1024, 1),
            'bounds': [w_min_x, w_max_x, w_min_y, w_max_y, w_min_z, w_max_z],
        }))
        print(f'  OK {stage_id:34s}: meshes={len(meshes_gltf):3d} tris={total_tris:6d} tex={len(textures):2d} size={out_glb.stat().st_size/1024:6.1f}KB bounds=X[{w_min_x},{w_max_x}] Y[{w_min_y},{w_max_y}] Z[{w_min_z},{w_max_z}]')
    return results


def main():
    by_group = {}
    for c in SCENES:
        by_group.setdefault(c['group'], []).append(c)

    all_stages = {}
    all_presets = []
    for gname, cfgs in by_group.items():
        for st, pr, info in export_group(gname, cfgs):
            all_stages[st['id']] = st
            all_presets.append(pr)

    OUT_JSON.write_text(json.dumps({'stages': all_stages, 'presets': all_presets}, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f'\nWrote {OUT_JSON} with {len(all_stages)} stages & {len(all_presets)} presets.')

    # Merge into src/cafe-presets.json (idempotent)
    presets_path = ROOT / 'src' / 'cafe-presets.json'
    presets_doc = json.loads(presets_path.read_text(encoding='utf8'))
    new_ids = {p['id'] for p in all_presets}
    presets_doc = [p for p in presets_doc if p.get('id') not in new_ids]
    presets_doc.extend(all_presets)
    presets_path.write_text(json.dumps(presets_doc, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f'Updated {presets_path}: total presets = {len(presets_doc)}')

    # Merge FieldStage entries into furniture/catalog.json (idempotent list)
    cat_path = ROOT / 'furniture' / 'catalog.json'
    cat_list = json.loads(cat_path.read_text(encoding='utf8'))
    new_sids = set(all_stages.keys())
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
    cat_path.write_text(json.dumps(cat_list, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f'Updated {cat_path}: total catalog items = {len(cat_list)}')


if __name__ == '__main__':
    main()
