"""Export ALL remaining Field833 official exploration maps (Zone02..Zone10) + empty interactive prop GLBs
(bookshelf, piano, cat, party table) + exact stage navigation/framing/obstacle metadata JSON.

Outputs:
  - furniture/models/field_833_zone02_stage.glb .. field_833_zone10_stage.glb
  - furniture/models/field_833_bookshelf.glb
  - furniture/models/field_833_piano.glb
  - furniture/models/field_833_cat.glb
  - furniture/models/field_833_table.glb
  - src/field-stages-generated.json  (imported by src/field-stages.ts)
"""
import copy
import glob
import io
import json
import math
import pathlib
import sys
import numpy as np
from PIL import Image
import texture2ddecoder
import UnityPy
from UnityPy.classes import PPtr
from UnityPy.export.MeshExporter import MeshHandler

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save, compact

# Exact official Field833 Zone02..Zone10 definitions
ZONES = [
    {
        'zone': 'zone02',
        'cab': 'CAB-45df048ee524e2a3bd315b9a47e5e6df',
        'presetId': 'official-field833-zone02',
        'stageId': 'field_833_zone02_stage',
        'name': '探索地图：格黑娜正门大厅',
        'stageName': '格黑娜正门大厅（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Quad', 'Quad_1', 'Quad_2', 'hole', 'hole_1', 'field_833_zone02_BG', 'field_833_zone02_temp'},
        'inspectHints': [
            ('gate', '正门大厅', '今晚的派对就要开始了，再去确认一下正门警备吧。'),
            ('flag', '格黑娜校旗', '风纪委员会的旗帜…必须保持整洁端正。'),
            ('vase', '装饰花瓶', '大厅里的花瓶都摆放得很整齐。'),
        ],
    },
    {
        'zone': 'zone03',
        'cab': 'CAB-a116637362fb0179a61061eca95830e6',
        'presetId': 'official-field833-zone03',
        'stageId': 'field_833_zone03_stage',
        'name': '探索地图：风纪委员会资料室',
        'stageName': '风纪委员会资料室（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'Quad', 'field_833_zone02_BG'},
        # Replace interactive bookshelf_01 (interplay 83399005 at u=(2.057, 0, 5.631)) with live interactive GLB
        'skipSubtrees': {'field_833_common_bookshelf_01'},
        'props': [
            {
                'base': 'field_bookshelf',
                'label': '资料书架',
                'actor': 'hina',
                'u_pos': (2.057, 5.631),
                'yaw_deg': 90,
                'stand_offset': (0.0, 0.72),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {
                    'start': 'field_bookshelf_start',
                    'ing': 'field_bookshelf_ing',
                    'end': 'field_bookshelf_end',
                },
            },
        ],
        'inspectHints': [
            ('sofa', '会客沙发', '处理完文件后稍微在这里坐一会儿吧。'),
            ('bookshelf_02', '档案书架', '历年的校规和会议记录都归档在这里。'),
        ],
    },
    {
        'zone': 'zone04',
        'cab': 'CAB-4f92ef22b6ca22d73302bc08527025f2',
        'presetId': 'official-field833-zone04',
        'stageId': 'field_833_zone04_stage',
        'name': '探索地图：格黑娜拘留室',
        'stageName': '格黑娜拘留室（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_833_zone04_BG', 'Prop_Field_833_Zone04_Hole'},
        'forceActiveNames': {'Prop_Field_833_Zone04_Floor'},
        'extraObstacles': [
            # Solid iron jail bars & cell wing on the left (x <= -0.35) so Hina never walks through bars
            {'id': 'jail_bars_left', 'minX': -5.80, 'maxX': -0.35, 'minZ': -6.30, 'maxZ': 6.35},
            {'id': 'jail_table_01', 'minX': 1.45, 'maxX': 3.15, 'minZ': -5.55, 'maxZ': -3.28},
        ],
        'inspectHints': [
            ('jail', '拘留铁栏', '希望今晚不会再有捣蛋鬼被关进来…'),
            ('table', '审讯桌', '桌上还留着之前的记录本。'),
        ],
    },
    {
        'zone': 'zone05',
        'cab': 'CAB-69d953469f9feb6f56aead016b0ec25f',
        'presetId': 'official-field833-zone05',
        'stageId': 'field_833_zone05_stage',
        'name': '探索地图：旧校舍音乐教室（钢琴）',
        'stageName': '旧校舍音乐教室（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_833_zone04_BG'},
        # Replace interactive piano_01 (interplay 83399006 at u=(0.663, 0, -0.344)) with live interactive GLB
        'skipSubtrees': {'Field_05_piano_01'},
        'props': [
            {
                'base': 'field_piano',
                'label': '旧校舍钢琴',
                'actor': 'hina',
                'u_pos': (0.663, -0.344),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.95),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'poses': [
                    {'id': 'field_piano_ing', 'label': '弹奏钢琴', 'loop': True},
                ],
            },
        ],
        'inspectHints': [
            ('window', '阳光窗台', '旧校舍的窗户透进来的光线很柔和…'),
            ('prop', '乐谱架', '再练习一遍小夜曲的旋律吧。'),
        ],
    },
    {
        'zone': 'zone06',
        'cab': 'CAB-b16429632b8ccabd5aecd5166c03bd6b',
        'presetId': 'official-field833-zone06',
        'stageId': 'field_833_zone06_stage',
        'name': '探索地图：格黑娜给食部厨房',
        'stageName': '格黑娜给食部厨房（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_833_zone06_BG'},
        'props': [
            {
                'base': 'field_cat',
                'label': '厨房小猫',
                'actor': 'hina',
                'u_pos': (9.03, 11.07),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.72),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {
                    'start': 'field_cat_start',
                    'ing': 'field_cat_ing',
                    'end': 'field_cat_end',
                },
            },
        ],
        'inspectHints': [
            ('oven', '烘焙烤箱', '给食部今天也在热火朝天地准备点心呢。'),
            ('sink', '料理台', '风香整理过的厨房总是干干净净的。'),
        ],
    },
    {
        'zone': 'zone07',
        'cab': 'CAB-f06da8a023edd402c3832d0ce7dd8971',
        'presetId': 'official-field833-zone07',
        'stageId': 'field_833_zone07_stage',
        'name': '探索地图：格黑娜医务室',
        'stageName': '格黑娜医务室（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_833_zone02_BG'},
        'meshObstacleKeywords': ('bed_', 'partition_', 'desk_', 'cart_', 'cabinet_'),
        'inspectHints': [
            ('bed', '医务病床', '如果累了，也可以在这里稍微躺一会儿。'),
            ('cabinet', '药品柜', '急救药品都按标签整齐分类好了。'),
        ],
    },
    {
        'zone': 'zone08',
        'cab': 'CAB-2136a6ca2f68a5d4df3a4a997f0dfb57',
        'presetId': 'official-field833-zone08',
        'stageId': 'field_833_zone08_stage',
        'name': '探索地图：格黑娜中庭花园',
        'stageName': '格黑娜中庭花园（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane'},
        # Crop Zone08 outdoor plaza cleanly to include both purple Gehenna tents, intact trees (full trunk+canopy),
        # and crater pit (z=[4.5,12.3]), wrapping perimeter with a plinth skirt so pit is only visible from above
        'cropBox': (-10.2, 11.2, -13.8, 12.6),
        'strictCropProps': True,
        'plinthSkirt': (-10.2, 11.2, -13.8, 12.6, -2.85, 0.0),
        'inspectHints': [
            ('tree', '中庭树木', '外面的微风吹过来很舒服。'),
            ('flower', '花坛', '中庭的花开得正好。'),
        ],
    },
    {
        'zone': 'zone09',
        'cab': 'CAB-b0cd57cf8af023a1fe53d6ce0a49f462',
        'presetId': 'official-field833-zone09',
        'stageId': 'field_833_zone09_stage',
        'name': '探索地图：格黑娜教室',
        'stageName': '格黑娜教室（探索场景）',
        'defaultActor': 'hina',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_833_zone02_BG'},
        'inspectHints': [
            ('blackboard', '教室黑板', '黑板上写着派对筹备的时间表。'),
            ('desk', '课桌', '课桌排列得整整齐齐。'),
        ],
    },
    {
        'zone': 'zone10',
        'cab': 'CAB-d0aa337fa91faabe622b5e04862dce88',
        'presetId': 'official-field833-zone10',
        'stageId': 'field_833_zone10_stage',
        'name': '探索地图：格黑娜派对大礼堂（礼服）',
        'stageName': '格黑娜派对大礼堂（探索场景）',
        'defaultActor': 'hina_dress',
        'lightingPreset': 'dim',
        'skipNames': {'Fade', 'Fade_1', 'Plane', 'field_833_zone01_BG_01', 'field_833_zone01_BG_02', 'field_833_zone01_BG_03', 'field_833_zone01_BG_04'},
        'windowBackdrops': [
            {
                'textureName': 'field_833_zone01_bg',
                'axis': 'x',
                'x': -8.46,
                'y0': 0.05,
                'y1': 4.35,
                'z0': -7.96,
                'z1': 0.16,
            },
            {
                'textureName': 'field_833_zone01_bg',
                'axis': 'z',
                'z': -8.00,
                'x0': -8.44,
                'x1': -5.85,
                'y0': 0.05,
                'y1': 4.35,
            },
        ],
        # Replace first interactive banquet table (interplay 83399010 at u=(4.426, 0, -1.438)) with live interactive GLB
        'skipSubtrees': {'field_833_common_table_04'},
        'props': [
            {
                'base': 'field_table',
                'label': '宴会餐桌',
                'actor': 'hina_dress',
                'u_pos': (4.426, -1.438),
                'yaw_deg': 180,
                'stand_offset': (0.0, 0.92),
                'stand_yaw': math.pi,
                'exit_yaw': 0.0,
                'sequence': {
                    'start': 'field_table_start',
                    'ing': 'field_table_ing',
                    'end': 'field_table_end',
                },
            },
        ],
        'inspectHints': [
            ('piano', '大礼堂钢琴', '一会儿就要在这里为大家演奏小夜曲了…'),
            ('fountain', '大厅喷泉', '华丽的礼堂装饰，今天真是特别的夜晚。'),
        ],
    },
]


def quat_to_mat3(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=np.float64)


def world_matrix(tr):
    chain = []
    cur = tr
    while True:
        chain.append(cur)
        if cur.m_Father.path_id == 0:
            break
        cur = cur.m_Father.read()
    m = np.eye(4, dtype=np.float64)
    for t in reversed(chain):
        lp = np.array([t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z], dtype=np.float64)
        lr = (t.m_LocalRotation.x, t.m_LocalRotation.y, t.m_LocalRotation.z, t.m_LocalRotation.w)
        ls = np.array([t.m_LocalScale.x, t.m_LocalScale.y, t.m_LocalScale.z], dtype=np.float64)
        lm = np.eye(4, dtype=np.float64)
        lm[:3, :3] = quat_to_mat3(lr) * ls[None, :]
        lm[:3, 3] = lp
        m = m @ lm
    return m


def is_active_in_hierarchy(tr):
    cur = tr
    while True:
        if not cur.m_GameObject.read().m_IsActive:
            return False
        if cur.m_Father.path_id == 0:
            return True
        cur = cur.m_Father.read()


def ancestor_names(tr):
    names = []
    cur = tr
    while True:
        names.append(cur.m_GameObject.read().m_Name)
        if cur.m_Father.path_id == 0:
            break
        cur = cur.m_Father.read()
    return names


def decode_mesh(mesh_obj):
    m = mesh_obj.read()
    mh = MeshHandler(m)
    mh.process()
    if not mh.m_Vertices:
        return None, None, None, None, []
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
    uv1 = to_vec(mh.m_UV1, 2)
    submeshes = []
    for sm_tris in mh.get_triangles():
        if sm_tris:
            submeshes.append(np.array(sm_tris, dtype=np.uint32).reshape(-1))
        else:
            submeshes.append(np.empty(0, dtype=np.uint32))
    return pos, nrm, uv0, uv1, submeshes


def decode_bc6_lightmap(lm_tex, target_size=512):
    raw = lm_tex.get_image_data()
    if int(lm_tex.m_TextureFormat) == 24 and raw:
        dec = texture2ddecoder.decode_bc6(raw, lm_tex.m_Width, lm_tex.m_Height)
        bgra = np.frombuffer(dec, dtype=np.uint8).reshape(lm_tex.m_Height, lm_tex.m_Width, 4)
        lin = bgra[::-1, :, [2, 1, 0]].astype(np.float32) / 255.0
        lin_lifted = np.clip(0.32 + 0.85 * lin, 0.32, 1.0)
        srgb = np.clip(np.power(lin_lifted, 1.0 / 2.2) * 255.0, 0, 255).astype(np.uint8)
        pil = Image.fromarray(srgb, 'RGB')
    else:
        pil = lm_tex.image.convert('RGB')
    if target_size and (pil.width > target_size or pil.height > target_size):
        pil = pil.resize((target_size, target_size), Image.LANCZOS)
    return pil


def is_walkable_py(walk_bounds, obstacles, x, z, radius=0.22):
    if x < walk_bounds['minX'] or x > walk_bounds['maxX'] or z < walk_bounds['minZ'] or z > walk_bounds['maxZ']:
        return False
    for o in obstacles:
        if x >= o['minX'] - radius and x <= o['maxX'] + radius and z >= o['minZ'] - radius and z <= o['maxZ'] + radius:
            return False
    return True


def nearest_walkable_py(walk_bounds, obstacles, x, z, radius=0.22):
    cx = max(walk_bounds['minX'], min(walk_bounds['maxX'], x))
    cz = max(walk_bounds['minZ'], min(walk_bounds['maxZ'], z))
    if is_walkable_py(walk_bounds, obstacles, cx, cz, radius):
        return (round(cx, 3), round(cz, 3))
    for r in np.linspace(0.2, 4.0, 24):
        steps = max(16, int(r * 24))
        best = None
        for i in range(steps):
            a = (i / steps) * math.tau
            px = max(walk_bounds['minX'], min(walk_bounds['maxX'], cx + math.cos(a) * r))
            pz = max(walk_bounds['minZ'], min(walk_bounds['maxZ'], cz + math.sin(a) * r))
            if is_walkable_py(walk_bounds, obstacles, px, pz, radius):
                d = math.hypot(px - x, pz - z)
                if best is None or d < best[2]:
                    best = (px, pz, d)
        if best is not None:
            return (round(best[0], 3), round(best[1], 3))
    return (round(cx, 3), round(cz, 3))


def build_empty_prop_from_scene(src_glb: pathlib.Path, out_glb: pathlib.Path, label: str, preserve_anim: bool = False):
    doc, buf = load(src_glb)
    bin_buf = bytearray(buf)
    scene_roots = doc['scenes'][0]['nodes']
    furn_roots = [i for i in scene_roots if doc['nodes'][i].get('name', '').startswith('furniture_')]
    assert furn_roots, f'No furniture_* roots in {src_glb}'

    keep_nodes = []
    seen = set()
    def collect(ni):
        if ni in seen:
            return
        nd = doc['nodes'][ni]
        if nd.get('extras', {}).get('BA_cafeParticle') or nd.get('name', '').startswith('bedroom_fx'):
            return
        seen.add(ni)
        keep_nodes.append(ni)
        for ci in nd.get('children', []):
            collect(ci)
    for ri in furn_roots:
        collect(ri)

    node_map = {old: new for new, old in enumerate(keep_nodes)}
    new_nodes = []
    used_skins = {}
    used_meshes = {}
    for old_i in keep_nodes:
        n = copy.deepcopy(doc['nodes'][old_i])
        if 'children' in n:
            n['children'] = [node_map[c] for c in n['children'] if c in node_map]
        if 'skin' in n:
            os = n['skin']
            if os not in used_skins:
                used_skins[os] = len(used_skins)
            n['skin'] = used_skins[os]
        if 'mesh' in n:
            om = n['mesh']
            if om not in used_meshes:
                used_meshes[om] = len(used_meshes)
            n['mesh'] = used_meshes[om]
        new_nodes.append(n)

    new_skins = []
    for old_s in sorted(used_skins, key=lambda k: used_skins[k]):
        sk = copy.deepcopy(doc['skins'][old_s])
        sk['joints'] = [node_map[j] for j in sk['joints']]
        if 'skeleton' in sk and sk['skeleton'] in node_map:
            sk['skeleton'] = node_map[sk['skeleton']]
        else:
            sk.pop('skeleton', None)
        new_skins.append(sk)

    new_meshes = [copy.deepcopy(doc['meshes'][old_m]) for old_m in sorted(used_meshes, key=lambda k: used_meshes[k])]
    old_anims = copy.deepcopy(doc.get('animations', []))
    doc['nodes'] = new_nodes
    doc['skins'] = new_skins
    doc['meshes'] = new_meshes
    new_roots = [node_map[ri] for ri in furn_roots]
    doc['scenes'][0] = {'name': label, 'nodes': new_roots}

    kept_channels = []
    kept_samplers = []
    if preserve_anim and old_anims:
        src_anim = old_anims[0]
        sampler_map = {}
        for ch in src_anim.get('channels', []):
            old_ni = ch.get('target', {}).get('node')
            if old_ni in node_map:
                old_si = ch['sampler']
                if old_si not in sampler_map:
                    sampler_map[old_si] = len(kept_samplers)
                    kept_samplers.append(copy.deepcopy(src_anim['samplers'][old_si]))
                kept_channels.append({
                    'sampler': sampler_map[old_si],
                    'target': {'node': node_map[old_ni], 'path': ch['target']['path']},
                })

    if kept_channels:
        doc['animations'] = [{
            'name': 'idle',
            'samplers': kept_samplers,
            'channels': kept_channels,
        }]
    else:
        while len(bin_buf) % 4:
            bin_buf.append(0)
        t_bytes = np.array([0.0, 1.0], dtype=np.float32).tobytes()
        t_off = len(bin_buf)
        bin_buf.extend(t_bytes)
        t_bv = len(doc['bufferViews'])
        doc['bufferViews'].append({'buffer': 0, 'byteOffset': t_off, 'byteLength': len(t_bytes)})
        t_acc = len(doc['accessors'])
        doc['accessors'].append({'bufferView': t_bv, 'componentType': 5126, 'count': 2, 'type': 'SCALAR', 'min': [0.0], 'max': [1.0]})

        r0 = doc['nodes'][new_roots[0]]
        tr0 = r0.get('translation', [0.0, 0.0, 0.0])
        v_bytes = np.array([tr0, tr0], dtype=np.float32).tobytes()
        v_off = len(bin_buf)
        bin_buf.extend(v_bytes)
        v_bv = len(doc['bufferViews'])
        doc['bufferViews'].append({'buffer': 0, 'byteOffset': v_off, 'byteLength': len(v_bytes)})
        v_acc = len(doc['accessors'])
        doc['accessors'].append({'bufferView': v_bv, 'componentType': 5126, 'count': 2, 'type': 'VEC3'})

        doc['buffers'][0]['byteLength'] = len(bin_buf)
        doc['animations'] = [{
            'name': 'idle',
            'samplers': [{'input': t_acc, 'interpolation': 'LINEAR', 'output': v_acc}],
            'channels': [{'sampler': 0, 'target': {'node': new_roots[0], 'path': 'translation'}}],
        }]
    save(out_glb, doc, compact(doc, bin_buf))
    print(f'Saved empty prop {out_glb.name} ({label}, anim_ch={len(kept_channels)}): {out_glb.stat().st_size/1024:.1f} KB')


def main():
    raw_only = '--raw-only' in sys.argv
    only_arg = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--only=')), '')
    only_zones = {z.strip() for z in only_arg.split(',') if z.strip()} if only_arg else set()
    sel = pathlib.Path('.assets/selected')
    bundles = sorted(set([
        *glob.glob(str(sel / 'field-scenes-artlevel-field833-_mxload-scenes-*.bundle')),
        *glob.glob(str(sel / 'assets-_mx-field-scenes-_mxdependency-*.bundle')),
        *glob.glob(str(sel / 'assets-_mx-field-cafe-_mxdependency-*.bundle')),
        *glob.glob(str(sel / 'assets-_mx-cafe-gehennaparty-my_gehennaparty_01_piano_01-_mxdependency-*.bundle')),
        *glob.glob(str(sel / 'assets-_mx-effectsfreezed-myroom-my_cafe_01_b_wall_04-_mxdependency-*.bundle')),
    ]))
    print(f'Loading {len(bundles)} Unity bundles... (raw_only={raw_only})')
    env = UnityPy.load(*bundles)
    bf = next(bf for k, bf in env.files.items() if 'artlevel-field833-_mxload-scenes' in k)

    def deref_pptr(owner_assets_file, raw_pptr):
        fid = raw_pptr.get('m_FileID', 0)
        pid = raw_pptr.get('m_PathID', 0)
        if not pid:
            return None
        return PPtr(m_FileID=fid, m_PathID=pid, assetsfile=owner_assets_file).deref()

    generated_stages = {}
    generated_presets = []
    raw_meta_updates = {}
    raw_catalog_entries = []

    target_zones = [z for z in ZONES if z.get('cropBox')] if raw_only else ZONES
    if only_zones:
        target_zones = [z for z in target_zones if z['zone'] in only_zones or z['stageId'] in only_zones]
    for orig_zcfg in target_zones:
        zcfg = dict(orig_zcfg)
        orig_stage_id = zcfg['stageId']
        if raw_only:
            zcfg['stageId'] = orig_stage_id + '_raw'
            zcfg.pop('cropBox', None)
            zcfg.pop('strictCropProps', None)
            zcfg.pop('plinthSkirt', None)
        cab = zcfg['cab']
        sf = bf.files[cab]
        mesh_decode_cache = {}
        skip_names = zcfg.get('skipNames', set())
        skip_subtrees = zcfg.get('skipSubtrees', set())
        force_active = zcfg.get('forceActiveNames', set())
        strict_crop_props = bool(zcfg.get('strictCropProps', False))
        mesh_obs_kws = zcfg.get('meshObstacleKeywords', ())
        crop_box = zcfg.get('cropBox')
        mesh_obstacles = []

        # 1. Measure BoxColliders to find exact floor center (OX, OZ) and obstacles
        raw_bcs = []
        for o in sf.objects.values():
            if o.type.name == 'BoxCollider':
                bc = o.read()
                go = bc.m_GameObject.read()
                tr = next(c.component.read() for c in go.m_Component if c.component.deref().type.name == 'Transform')
                if not is_active_in_hierarchy(tr):
                    continue
                wm = world_matrix(tr)
                cx, cy, cz = bc.m_Center.x, bc.m_Center.y, bc.m_Center.z
                sx, sy, sz = bc.m_Size.x / 2, bc.m_Size.y / 2, bc.m_Size.z / 2
                corners = np.array([
                    [cx + dx * sx, cy + dy * sy, cz + dz * sz, 1.0]
                    for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)
                ])
                wpts = (corners @ wm.T)[:, :3]
                raw_bcs.append((go.m_Name, wpts.min(0), wpts.max(0)))

        floors = [(n, mn, mx) for n, mn, mx in raw_bcs if (mx[1] - mn[1]) < 1.5 and (mx[0] - mn[0]) > 2.5 and (mx[2] - mn[2]) > 2.5 and abs(mx[1]) < 1.0]
        if floors:
            fmin = np.min([x[1] for x in floors], axis=0)
            fmax = np.max([x[2] for x in floors], axis=0)
        else:
            fmin = np.min([x[1] for x in raw_bcs], axis=0)
            fmax = np.max([x[2] for x in raw_bcs], axis=0)
        OX = float((fmin[0] + fmax[0]) / 2.0)
        OY = 0.0
        OZ = float((fmin[2] + fmax[2]) / 2.0)

        # Build glTF doc + bin
        bin_buf = bytearray()
        buffer_views = []
        accessors = []
        images = []
        textures = []
        samplers = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}]
        materials = []
        meshes = []
        nodes = []

        def add_bytes(data: bytes, target=None):
            while len(bin_buf) % 4:
                bin_buf.append(0)
            off = len(bin_buf)
            bin_buf.extend(data)
            bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
            if target is not None:
                bv['target'] = target
            idx = len(buffer_views)
            buffer_views.append(bv)
            return idx

        def add_accessor(arr: np.ndarray, comp_type: int, acc_type: str, target=None, include_minmax=False):
            bv = add_bytes(arr.tobytes(), target)
            acc = {'bufferView': bv, 'componentType': comp_type, 'count': len(arr), 'type': acc_type}
            if include_minmax and len(arr):
                acc['min'] = arr.min(axis=0).astype(float).tolist()
                acc['max'] = arr.max(axis=0).astype(float).tolist()
            idx = len(accessors)
            accessors.append(acc)
            return idx

        # Decode ALL scene lightmaps (0, 1, ...) via exact PPtr resolution (zero cross-scene path_id collisions!)
        lm_tex_indices = {}
        for o in sf.objects.values():
            if o.type.name == 'LightmapSettings':
                tt = o.read_typetree()
                for li, lm in enumerate(tt.get('m_Lightmaps', [])):
                    try:
                        lm_obj = deref_pptr(o.assets_file, lm['m_Lightmap'])
                        if lm_obj is None:
                            continue
                        lm_tex = lm_obj.read()
                        pil = decode_bc6_lightmap(lm_tex, target_size=512)
                        bio = io.BytesIO()
                        pil.save(bio, format='PNG', optimize=True)
                        bv = add_bytes(bio.getvalue())
                        img_idx = len(images)
                        images.append({'bufferView': bv, 'mimeType': 'image/png', 'name': f'lm_{li}_{lm_tex.m_Name}'})
                        tex_idx = len(textures)
                        textures.append({'sampler': 0, 'source': img_idx, 'name': f'lm_{li}_{lm_tex.m_Name}'})
                        lm_tex_indices[li] = tex_idx
                    except Exception as e:
                        print(f'  [{zcfg["zone"]}] skip lm {li}: {e}')

        tex_cache = {}
        def add_texture_from_unity(tex_obj):
            tkey = (tex_obj.object_reader.assets_file.name, tex_obj.object_reader.path_id)
            if tkey in tex_cache:
                return tex_cache[tkey]
            img = tex_obj.image.convert('RGBA')
            # Keep giant 2048x2048 textures at max 1024 for multi-zone stages so loading stays snappy.
            # CRITICAL: Resize RGB and Alpha independently so PIL does NOT premultiply RGB by alpha
            # (BA textures pack specular/cutout masks in alpha=0 on opaque surfaces!).
            if img.width > 1024 or img.height > 1024:
                nw, nh = min(1024, img.width), min(1024, img.height)
                rgb = img.convert('RGB').resize((nw, nh), Image.LANCZOS)
                alpha = img.getchannel('A').resize((nw, nh), Image.LANCZOS)
                img = Image.merge('RGBA', (*rgb.split(), alpha))
            bio = io.BytesIO()
            img.save(bio, format='PNG', optimize=True)
            bv = add_bytes(bio.getvalue())
            img_idx = len(images)
            images.append({'bufferView': bv, 'mimeType': 'image/png', 'name': tex_obj.m_Name})
            tex_idx = len(textures)
            textures.append({'sampler': 0, 'source': img_idx, 'name': tex_obj.m_Name})
            tex_cache[tkey] = tex_idx
            return tex_idx

        def is_outline_name(name: str) -> bool:
            nl = name.lower()
            return nl.endswith('_ol') or '_ol_' in nl or nl.startswith('ol_')

        mat_cache = {}
        def get_material(mat_pptr, obj_name, lm_index=-1):
            if not mat_pptr.path_id:
                return None
            mo = mat_pptr.deref()
            lm_tid = lm_tex_indices.get(lm_index)
            obj_is_ol = is_outline_name(obj_name)
            key = (mo.assets_file.name, mo.path_id, lm_tid, obj_is_ol)
            if key in mat_cache:
                return mat_cache[key]
            tt = mo.read_typetree()
            mname = tt.get('m_Name', 'mat')
            nl = mname.lower()
            mat_is_ol = obj_is_ol or is_outline_name(mname)
            sp = tt.get('m_SavedProperties', {})
            tex_map = {k: v['m_Texture'] for k, v in sp.get('m_TexEnvs', []) if v['m_Texture']['m_PathID']}
            col_map = {k: [v['r'], v['g'], v['b'], v['a']] for k, v in sp.get('m_Colors', [])}
            flt_map = {k: v for k, v in sp.get('m_Floats', [])}
            kw = set(tt.get('m_ValidKeywords', []))

            tex_idx = None
            if not mat_is_ol:
                for tk in ('_MainTex', '_BaseMap', '_Texture'):
                    raw_tp = tex_map.get(tk)
                    if raw_tp:
                        try:
                            tobj = deref_pptr(mo.assets_file, raw_tp)
                            if tobj is not None:
                                tex_idx = add_texture_from_unity(tobj.read())
                        except Exception:
                            tex_idx = None
                        break

            c = col_map.get('_Color', col_map.get('_BaseColor', [1.0, 1.0, 1.0, 1.0]))
            is_hdr = max(c[0], c[1], c[2]) > 1.8
            base_col = [min(1.0, max(0.0, c[0])), min(1.0, max(0.0, c[1])), min(1.0, max(0.0, c[2])), min(1.0, max(0.0, c[3]))]
            extras = {}
            alpha_mode = 'OPAQUE'
            cull_val = flt_map.get('_Cull', 2.0)
            double_sided = (cull_val == 0.0)

            src_b = flt_map.get('_SrcBlend', 1.0)
            dst_b = flt_map.get('_DstBlend', 0.0)
            zwrite_off = (flt_map.get('_ZWrite_Mode', 1.0) == 0.0) or (flt_map.get('_ZWrite', 1.0) == 0.0)
            is_fx_mat = nl.startswith('fx_mat_') or nl.startswith('fx_')
            is_cutout = bool(flt_map.get('_AlphaClip', 0.0) or flt_map.get('_AlphaClipEnable', 0.0) or '_ENV_CUTOUT_MODE' in kw or '_ALPHATEST_ON' in kw)
            is_blend = bool(
                (src_b == 5.0 and dst_b in (1.0, 10.0))
                or zwrite_off
                or is_fx_mat
                or base_col[3] < 0.92
                or '_ENV_ALPHA_MODE' in kw
                or 'alpha' in nl
                or '_ao' in nl
                or 'shining' in nl
                or 'window_01_light' in obj_name.lower()
            )
            is_add = bool(
                (src_b in (1.0, 5.0) and dst_b == 1.0)
                or (is_fx_mat and (zwrite_off or base_col[3] < 0.5))
                or ('alpha' in nl and is_hdr)
                or 'shining' in nl
                or 'window_01_light' in obj_name.lower()
                or ('light' in nl and is_blend)
            )

            if mat_is_ol:
                oc = col_map.get('_OutlineTint', col_map.get('_Color', [0.22, 0.20, 0.22, 1.0]))
                base_col = [min(1.0, oc[0]), min(1.0, oc[1]), min(1.0, oc[2]), 1.0]
                tex_idx = None
                extras['BA_fieldOutline'] = True
            elif is_add:
                alpha_mode = 'BLEND'
                if max(c[0], c[1], c[2]) > 1.0:
                    m_c = max(c[0], c[1], c[2])
                    base_col = [min(1.0, c[0] / m_c), min(1.0, c[1] / m_c), min(1.0, c[2] / m_c), base_col[3]]
                # Keep volumetric light cones single-sided when Unity _Cull==2 so cones don't double-stack opaquely
                if is_fx_mat and tex_idx is None:
                    # Synthesize a soft vertical fade gradient texture for untextured VFX light cones (e.g. Zone06 light1)
                    grad_key = ('__synth_light_beam__',)
                    if grad_key in tex_cache:
                        tex_idx = tex_cache[grad_key]
                    else:
                        gh, gw = 64, 64
                        yy = np.linspace(0.0, 1.0, gh, dtype=np.float32)[:, None]
                        xx = np.linspace(-1.0, 1.0, gw, dtype=np.float32)[None, :]
                        edge = np.clip(1.0 - xx * xx, 0.0, 1.0) ** 1.3
                        fade = np.clip(1.0 - yy, 0.0, 1.0) ** 1.8 * np.clip(yy * 5.0, 0.0, 1.0)
                        rgba = np.full((gh, gw, 4), 255, dtype=np.uint8)
                        rgba[:, :, 3] = np.clip(fade * edge * 255.0, 0, 255).astype(np.uint8)
                        bio = io.BytesIO()
                        Image.fromarray(rgba, 'RGBA').save(bio, format='PNG', optimize=True)
                        gbv = add_bytes(bio.getvalue())
                        gimg = len(images)
                        images.append({'bufferView': gbv, 'mimeType': 'image/png', 'name': 'synth_light_beam'})
                        tex_idx = len(textures)
                        textures.append({'sampler': 0, 'source': gimg, 'name': 'synth_light_beam'})
                        tex_cache[grad_key] = tex_idx
                    double_sided = False
                    base_col[3] = 0.22
                elif 'alpha' in nl and is_hdr:
                    double_sided = False
                    base_col[3] = min(0.20, max(0.08, base_col[3]))
                else:
                    double_sided = True
                    if base_col[3] < 0.05:
                        base_col[3] = 0.22
                    else:
                        base_col[3] = min(0.45, base_col[3])
                extras['BA_additive'] = True
                extras['BA_depthWrite'] = False
                extras['BA_fieldEmissive'] = True
            elif is_hdr or 'light' in nl or 'glow' in nl or 'emiss' in nl:
                # Glowing lamp / chandelier / light fixture
                if max(c[0], c[1], c[2]) > 1.0:
                    m_c = max(c[0], c[1], c[2])
                    base_col = [min(1.0, c[0] / m_c), min(1.0, c[1] / m_c), min(1.0, c[2] / m_c), base_col[3]]
                if is_blend:
                    alpha_mode = 'BLEND'
                    base_col[3] = min(0.38, max(0.10, base_col[3]))
                    extras['BA_depthWrite'] = False
                double_sided = True
                extras['BA_fieldEmissive'] = True
            elif is_cutout:
                alpha_mode = 'MASK'
                double_sided = True
                if lm_tid is not None:
                    extras['BA_fieldLightmap'] = {'texture': lm_tid, 'intensity': 1.0}
            elif is_blend:
                alpha_mode = 'BLEND'
                extras['BA_depthWrite'] = False
                if '_ao' in nl:
                    extras['BA_fieldOutline'] = True  # Keep AO shadows un-tinted by toon
                elif lm_tid is not None:
                    extras['BA_fieldLightmap'] = {'texture': lm_tid, 'intensity': 1.0}
            else:
                if lm_tid is not None:
                    extras['BA_fieldLightmap'] = {'texture': lm_tid, 'intensity': 1.0}

            pbr = {
                'baseColorFactor': [round(float(x), 4) for x in base_col],
                'metallicFactor': 0.0,
                'roughnessFactor': 1.0,
            }
            if tex_idx is not None:
                pbr['baseColorTexture'] = {'index': tex_idx}

            mat = {
                'name': f'{mname}__lm{lm_index}' if ('BA_fieldLightmap' in extras) else mname,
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
            mat_cache[key] = midx
            return midx

        root_children = []
        exported_count = 0
        total_tris = 0
        overall_min = np.array([1e9, 1e9, 1e9])
        overall_max = np.array([-1e9, -1e9, -1e9])
        floor_min = np.array([1e9, 1e9, 1e9])
        floor_max = np.array([-1e9, -1e9, -1e9])
        floor_mesh_hits = 0
        inspect_candidates = []

        for o in sf.objects.values():
            if o.type.name != 'GameObject':
                continue
            go = o.read()
            if go.m_Name in skip_names:
                continue
            is_forced = go.m_Name in force_active
            if not go.m_IsActive and not is_forced:
                continue
            comps = {c.component.deref().type.name: c.component for c in go.m_Component}
            if 'MeshFilter' not in comps or 'MeshRenderer' not in comps:
                continue
            tr = comps['Transform'].read()
            if not is_forced and not is_active_in_hierarchy(tr):
                continue
            anc = ancestor_names(tr)
            if any(a in skip_subtrees for a in anc):
                continue
            if go.m_Layer == 9:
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
            pos, nrm, uv0, uv1, submeshes = mesh_decode_cache[mkey]
            if pos is None:
                continue

            sb = getattr(mr, 'm_StaticBatchInfo', None)
            is_batched = bool(sb and sb.subMeshCount > 0)
            wm = np.eye(4, dtype=np.float64) if is_batched else world_matrix(tr)
            sub_indices = list(range(sb.firstSubMesh, sb.firstSubMesh + sb.subMeshCount)) if is_batched else list(range(len(submeshes)))

            lm_idx = getattr(mr, 'm_LightmapIndex', 65535)
            lm_st = getattr(mr, 'm_LightmapTilingOffset', None)
            use_lm = (lm_idx in lm_tex_indices and uv1 is not None and lm_st is not None and not is_outline_name(go.m_Name))

            # Pre-compute whole-GameObject XZ bounds across ALL submeshes so strictCropProps never splits
            # a multi-material prop (e.g. tree trunk + canopy) into half-dropped fragments!
            if crop_box and strict_crop_props:
                cx0, cx1, cz0, cz1 = crop_box
                whole_min = np.array([1e9, 1e9, 1e9])
                whole_max = np.array([-1e9, -1e9, -1e9])
                for mat_slot, sm_i in enumerate(sub_indices):
                    if sm_i >= len(submeshes) or mat_slot >= len(mr.m_Materials):
                        continue
                    raw_idx = submeshes[sm_i]
                    if len(raw_idx) < 3:
                        continue
                    u = np.unique(raw_idx)
                    pw = (np.hstack([pos[u].astype(np.float64), np.ones((len(u), 1))]) @ wm.T)[:, :3]
                    pg = np.column_stack([pw[:, 0] - OX, pw[:, 1] - OY, OZ - pw[:, 2]])
                    whole_min = np.minimum(whole_min, pg.min(axis=0))
                    whole_max = np.maximum(whole_max, pg.max(axis=0))
                if whole_min[0] < 1e8:
                    is_giant_obj = (whole_max[0] - whole_min[0]) > 18 or (whole_max[2] - whole_min[2]) > 18
                    if not is_giant_obj:
                        if (whole_min[0] < cx0 - 0.25 or whole_max[0] > cx1 + 0.25 or
                            whole_min[2] < cz0 - 0.25 or whole_max[2] > cz1 + 0.25):
                            continue

            prims = []
            obj_min = np.array([1e9, 1e9, 1e9])
            obj_max = np.array([-1e9, -1e9, -1e9])
            for mat_slot, sm_i in enumerate(sub_indices):
                if sm_i >= len(submeshes) or mat_slot >= len(mr.m_Materials):
                    continue
                raw_idx = submeshes[sm_i]
                if len(raw_idx) < 3:
                    continue
                try:
                    midx = get_material(mr.m_Materials[mat_slot], go.m_Name, lm_index=lm_idx if use_lm else -1)
                except Exception:
                    continue
                if midx is None:
                    continue

                uniq, inv = np.unique(raw_idx, return_inverse=True)
                p_u = pos[uniq].astype(np.float64)
                p_h = np.hstack([p_u, np.ones((len(p_u), 1))])
                p_w = (p_h @ wm.T)[:, :3]
                p_g = np.empty_like(p_w, dtype=np.float32)
                p_g[:, 0] = p_w[:, 0] - OX
                p_g[:, 1] = p_w[:, 1] - OY
                p_g[:, 2] = OZ - p_w[:, 2]

                # Prevent Z-fighting on coplanar floor patch (e.g. Prop_Field_833_Zone04_Floor on field_04_ground_01)
                if go.m_Name == 'Prop_Field_833_Zone04_Floor':
                    p_g[:, 1] += 0.009

                if crop_box:
                    cx0, cx1, cz0, cz1 = crop_box
                    # Skip distant objects completely outside the crop box
                    if p_g[:, 0].max() < cx0 or p_g[:, 0].min() > cx1 or p_g[:, 2].max() < cz0 or p_g[:, 2].min() > cz1:
                        continue
                    is_giant_slab = (p_g[:, 0].max() - p_g[:, 0].min()) > 18 or (p_g[:, 2].max() - p_g[:, 2].min()) > 18
                    if is_giant_slab:
                        p_g[:, 0] = np.clip(p_g[:, 0], cx0, cx1)
                        p_g[:, 2] = np.clip(p_g[:, 2], cz0, cz1)
                    elif strict_crop_props:
                        # Strictly exclude props/trees/bushes/tents overhanging past the cropped ground edge
                        if (p_g[:, 0].min() < cx0 - 0.25 or p_g[:, 0].max() > cx1 + 0.25 or
                            p_g[:, 2].min() < cz0 - 0.25 or p_g[:, 2].max() > cz1 + 0.25):
                            continue

                obj_min = np.minimum(obj_min, p_g.min(axis=0))
                obj_max = np.maximum(obj_max, p_g.max(axis=0))
                if not is_outline_name(go.m_Name) and 'bg' not in go.m_Name.lower():
                    overall_min = np.minimum(overall_min, p_g.min(axis=0))
                    overall_max = np.maximum(overall_max, p_g.max(axis=0))

                if nrm is not None:
                    n_u = nrm[uniq].astype(np.float64)
                    nm3 = np.linalg.inv(wm[:3, :3]).T if not is_batched else np.eye(3)
                    n_w = n_u @ nm3.T
                    n_len = np.linalg.norm(n_w, axis=1, keepdims=True)
                    n_w = np.divide(n_w, np.maximum(n_len, 1e-6))
                    n_g = np.empty_like(n_w, dtype=np.float32)
                    n_g[:, 0] = n_w[:, 0]
                    n_g[:, 1] = n_w[:, 1]
                    n_g[:, 2] = -n_w[:, 2]
                else:
                    n_g = None

                det = np.linalg.det(wm[:3, :3])
                tris = inv.astype(np.uint32).reshape(-1, 3)
                if det > 0:
                    tris = tris[:, [0, 2, 1]]
                idx_flat = tris.reshape(-1)
                total_tris += len(tris)

                attrs = {'POSITION': add_accessor(p_g, 5126, 'VEC3', 34962, include_minmax=True)}
                if n_g is not None:
                    attrs['NORMAL'] = add_accessor(n_g, 5126, 'VEC3', 34962)
                if uv0 is not None:
                    t0 = uv0[uniq].astype(np.float32).copy()
                    t0[:, 1] = 1.0 - t0[:, 1]
                    attrs['TEXCOORD_0'] = add_accessor(t0, 5126, 'VEC2', 34962)
                if use_lm:
                    t1 = uv1[uniq].astype(np.float32).copy()
                    if not is_batched:
                        t1[:, 0] = t1[:, 0] * lm_st.x + lm_st.z
                        t1[:, 1] = t1[:, 1] * lm_st.y + lm_st.w
                    t1[:, 1] = 1.0 - t1[:, 1]
                    attrs['TEXCOORD_1'] = add_accessor(t1, 5126, 'VEC2', 34962)

                if len(uniq) < 65535:
                    idx_acc = add_accessor(idx_flat.astype(np.uint16), 5123, 'SCALAR', 34963)
                else:
                    idx_acc = add_accessor(idx_flat.astype(np.uint32), 5125, 'SCALAR', 34963)
                prims.append({'attributes': attrs, 'indices': idx_acc, 'material': midx})

            if prims:
                mesh_idx = len(meshes)
                meshes.append({'name': go.m_Name, 'primitives': prims})
                node_idx = len(nodes)
                nodes.append({'name': go.m_Name, 'mesh': mesh_idx})
                root_children.append(node_idx)
                exported_count += 1
                if not is_outline_name(go.m_Name):
                    inspect_candidates.append((go.m_Name, (obj_min + obj_max) / 2.0))
                    nl_f = go.m_Name.lower()
                    if (obj_min[1] < 0.35 and obj_max[1] > -0.25 and obj_max[1] < 1.8
                        and (obj_max[0] - obj_min[0]) > 1.2 and (obj_max[2] - obj_min[2]) > 1.2
                        and not any(k in nl_f for k in ('glow', 'sky', 'backdrop', 'water', 'plinth', 'cloud'))
                        and any(k in nl_f for k in ('floor', 'ground', 'tile', 'road', 'base', 'stage', 'room', 'corridor'))):
                        floor_min = np.minimum(floor_min, obj_min)
                        floor_max = np.maximum(floor_max, obj_max)
                        floor_mesh_hits += 1
                    if mesh_obs_kws and any(kw in go.m_Name.lower() for kw in mesh_obs_kws):
                        mesh_obstacles.append({
                            'id': f'mesh_{go.m_Name}_{len(mesh_obstacles)}',
                            'minX': round(float(obj_min[0]) - 0.06, 2),
                            'maxX': round(float(obj_max[0]) + 0.06, 2),
                            'minZ': round(float(obj_min[2]) - 0.06, 2),
                            'maxZ': round(float(obj_max[2]) + 0.06, 2),
                        })

        # Optional diorama plinth skirt (e.g. Zone08 crater pit side occlusion so pit is only visible from above)
        skirt = zcfg.get('plinthSkirt')
        if skirt:
            sx0, sx1, sz0, sz1, sy0, sy1 = skirt
            # 4 outward-facing side quads + bottom cap
            verts = np.array([
                # +Z front
                [sx0, sy0, sz1], [sx1, sy0, sz1], [sx1, sy1, sz1], [sx0, sy1, sz1],
                # -Z back
                [sx1, sy0, sz0], [sx0, sy0, sz0], [sx0, sy1, sz0], [sx1, sy1, sz0],
                # +X right
                [sx1, sy0, sz1], [sx1, sy0, sz0], [sx1, sy1, sz0], [sx1, sy1, sz1],
                # -X left
                [sx0, sy0, sz0], [sx0, sy0, sz1], [sx0, sy1, sz1], [sx0, sy1, sz0],
            ], dtype=np.float32)
            norms = np.array([
                *([[0, 0, 1]] * 4),
                *([[0, 0, -1]] * 4),
                *([[1, 0, 0]] * 4),
                *([[-1, 0, 0]] * 4),
            ], dtype=np.float32)
            idxs = np.array([
                0, 1, 2, 0, 2, 3,
                4, 5, 6, 4, 6, 7,
                8, 9, 10, 8, 10, 11,
                12, 13, 14, 12, 14, 15,
            ], dtype=np.uint16)
            skirt_mat_idx = len(materials)
            materials.append({
                'name': f'{zcfg["zone"]}_plinth_skirt',
                'pbrMetallicRoughness': {
                    'baseColorFactor': [0.22, 0.23, 0.27, 1.0],
                    'metallicFactor': 0.0,
                    'roughnessFactor': 1.0,
                },
                'extensions': {'KHR_materials_unlit': {}},
                'alphaMode': 'OPAQUE',
                'doubleSided': False,
                'extras': {'BA_fieldOutline': True},
            })
            skirt_mesh_idx = len(meshes)
            meshes.append({
                'name': 'plinth_skirt',
                'primitives': [{
                    'attributes': {
                        'POSITION': add_accessor(verts, 5126, 'VEC3', 34962, include_minmax=True),
                        'NORMAL': add_accessor(norms, 5126, 'VEC3', 34962),
                    },
                    'indices': add_accessor(idxs, 5123, 'SCALAR', 34963),
                    'material': skirt_mat_idx,
                }],
            })
            skirt_node_idx = len(nodes)
            nodes.append({'name': 'plinth_skirt', 'mesh': skirt_mesh_idx})
            root_children.append(skirt_node_idx)

        # Optional exterior window backdrops clipped strictly to window frames (e.g. Zone10 starry night sky)
        for wi, wbg in enumerate(zcfg.get('windowBackdrops', [])):
            w_tex_idx = None
            target_mat_name = wbg['textureName']
            for o in sf.objects.values():
                if o.type.name == 'MeshRenderer':
                    mr = o.read()
                    for mp in mr.m_Materials:
                        if mp.path_id:
                            try:
                                mo = mp.deref()
                                tt = mo.read_typetree()
                                if tt.get('m_Name', '') == target_mat_name:
                                    sp = tt.get('m_SavedProperties', {})
                                    for k, v in sp.get('m_TexEnvs', []):
                                        if k == '_MainTex' and v['m_Texture']['m_PathID']:
                                            tobj = deref_pptr(mo.assets_file, v['m_Texture'])
                                            if tobj is not None:
                                                w_tex_idx = add_texture_from_unity(tobj.read())
                            except Exception:
                                pass
                    if w_tex_idx is not None:
                        break
            if w_tex_idx is not None:
                axis = wbg.get('axis', 'x')
                wy0, wy1 = float(wbg['y0']), float(wbg['y1'])
                if axis == 'z':
                    wz = float(wbg['z'])
                    wx0, wx1 = float(wbg['x0']), float(wbg['x1'])
                    verts = np.array([
                        [wx0, wy0, wz], [wx1, wy0, wz], [wx1, wy1, wz], [wx0, wy1, wz],
                    ], dtype=np.float32)
                    nvec = np.array([0.0, 0.0, 1.0], dtype=np.float32)
                else:
                    wx = float(wbg['x'])
                    wz0, wz1 = float(wbg['z0']), float(wbg['z1'])
                    verts = np.array([
                        [wx, wy0, wz0], [wx, wy0, wz1], [wx, wy1, wz1], [wx, wy1, wz0],
                    ], dtype=np.float32)
                    nvec = np.array([1.0, 0.0, 0.0], dtype=np.float32)
                norms = np.array([nvec] * 4, dtype=np.float32)
                uvs = np.array([[0.05, 0.85], [0.95, 0.85], [0.95, 0.12], [0.05, 0.12]], dtype=np.float32)
                # Ensure front-face winding matches inward normal so backface culling hides exterior view cleanly
                face_n = np.cross(verts[1] - verts[0], verts[2] - verts[0])
                idxs = np.array([0, 1, 2, 0, 2, 3] if np.dot(face_n, nvec) >= 0 else [0, 2, 1, 0, 3, 2], dtype=np.uint16)
                wmat_idx = len(materials)
                materials.append({
                    'name': f'{zcfg["zone"]}_window_sky_{wi}',
                    'pbrMetallicRoughness': {
                        'baseColorFactor': [1.0, 1.0, 1.0, 1.0],
                        'baseColorTexture': {'index': w_tex_idx},
                        'metallicFactor': 0.0,
                        'roughnessFactor': 1.0,
                    },
                    'extensions': {'KHR_materials_unlit': {}},
                    'alphaMode': 'OPAQUE',
                    'doubleSided': False,
                    'extras': {'BA_fieldBackdrop': True, 'BA_fieldEmissive': True},
                })
                wm_idx = len(meshes)
                meshes.append({
                    'name': 'window_sky_backdrop',
                    'primitives': [{
                        'attributes': {
                            'POSITION': add_accessor(verts, 5126, 'VEC3', 34962, include_minmax=True),
                            'NORMAL': add_accessor(norms, 5126, 'VEC3', 34962),
                            'TEXCOORD_0': add_accessor(uvs, 5126, 'VEC2', 34962),
                        },
                        'indices': add_accessor(idxs, 5123, 'SCALAR', 34963),
                        'material': wmat_idx,
                    }],
                })
                wn_idx = len(nodes)
                nodes.append({'name': f'window_sky_backdrop_{wi}', 'mesh': wm_idx})
                root_children.append(wn_idx)

        root_idx = len(nodes)
        nodes.append({'name': zcfg['stageId'], 'translation': [0.0, 0.0, 0.0], 'children': root_children})

        t_acc = add_accessor(np.array([0.0, 1.0], dtype=np.float32), 5126, 'SCALAR')
        tr_acc = add_accessor(np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), 5126, 'VEC3')
        animations = [{
            'name': 'idle',
            'samplers': [{'input': t_acc, 'interpolation': 'LINEAR', 'output': tr_acc}],
            'channels': [{'sampler': 0, 'target': {'node': root_idx, 'path': 'translation'}}],
        }]

        doc = {
            'asset': {'version': '2.0', 'generator': f'BA Desktop Pet Field833 {zcfg["zone"]} Exporter'},
            'extensionsUsed': ['KHR_materials_unlit'],
            'scene': 0,
            'scenes': [{'name': zcfg['stageId'], 'nodes': [root_idx]}],
            'nodes': nodes,
            'meshes': meshes,
            'materials': materials,
            'textures': textures,
            'images': images,
            'samplers': samplers,
            'accessors': accessors,
            'bufferViews': buffer_views,
            'animations': animations,
            'buffers': [{'byteLength': len(bin_buf)}],
        }
        out_stage = pathlib.Path(f'furniture/models/{zcfg["stageId"]}.glb')
        save(out_stage, doc, bytes(bin_buf))

        # Build walkBounds & obstacles from centered BoxColliders (clamped strictly inside actual exported floor!)
        if crop_box:
            walk_bounds = {
                'minX': round(crop_box[0] + 0.6, 2),
                'maxX': round(crop_box[1] - 0.6, 2),
                'minZ': round(crop_box[2] + 0.6, 2),
                'maxZ': round(crop_box[3] - 0.6, 2),
            }
        else:
            walk_bounds = {
                'minX': round(float(fmin[0] - OX) + 0.45, 2),
                'maxX': round(float(fmax[0] - OX) - 0.45, 2),
                'minZ': round(float(OZ - fmax[2]) + 0.45, 2),
                'maxZ': round(float(OZ - fmin[2]) - 0.45, 2),
            }
        clamp_min = floor_min if floor_mesh_hits > 0 else overall_min
        clamp_max = floor_max if floor_mesh_hits > 0 else overall_max
        if clamp_min[0] < 1e8 and clamp_max[0] > -1e8:
            inset = 0.35
            walk_bounds['minX'] = round(max(walk_bounds['minX'], float(clamp_min[0]) + inset), 2)
            walk_bounds['maxX'] = round(min(walk_bounds['maxX'], float(clamp_max[0]) - inset), 2)
            walk_bounds['minZ'] = round(max(walk_bounds['minZ'], float(clamp_min[2]) + inset), 2)
            walk_bounds['maxZ'] = round(min(walk_bounds['maxZ'], float(clamp_max[2]) - inset), 2)

        obstacles = []
        for idx_bc, (bname, bmin, bmax) in enumerate(raw_bcs):
            # Skip floor colliders & giant perimeter wall slabs outside walkBounds
            if (bmax[1] - bmin[1]) < 1.5 and abs(bmax[1]) < 1.0:
                continue
            gx0 = float(bmin[0] - OX)
            gx1 = float(bmax[0] - OX)
            gz0 = float(OZ - bmax[2])
            gz1 = float(OZ - bmin[2])
            # Shrink walkBounds if this is an outer wall slab spanning most of the room edge
            w_span = walk_bounds['maxX'] - walk_bounds['minX']
            d_span = walk_bounds['maxZ'] - walk_bounds['minZ']
            if (gx1 - gx0) > w_span * 0.72 and (gz1 - gz0) < 1.2:
                if gz1 < 0:
                    walk_bounds['minZ'] = max(walk_bounds['minZ'], round(gz1 + 0.12, 2))
                elif gz0 > 0:
                    walk_bounds['maxZ'] = min(walk_bounds['maxZ'], round(gz0 - 0.12, 2))
                continue
            if (gz1 - gz0) > d_span * 0.72 and (gx1 - gx0) < 1.2:
                if gx1 < 0:
                    walk_bounds['minX'] = max(walk_bounds['minX'], round(gx1 + 0.12, 2))
                elif gx0 > 0:
                    walk_bounds['maxX'] = min(walk_bounds['maxX'], round(gx0 - 0.12, 2))
                continue
            # Keep interior obstacle boxes that intersect walkBounds
            if gx1 < walk_bounds['minX'] or gx0 > walk_bounds['maxX'] or gz1 < walk_bounds['minZ'] or gz0 > walk_bounds['maxZ']:
                continue
            obstacles.append({
                'id': f'{bname}_{idx_bc}',
                'minX': round(gx0, 2),
                'maxX': round(gx1, 2),
                'minZ': round(gz0, 2),
                'maxZ': round(gz1, 2),
            })

        obstacles.extend(mesh_obstacles)
        obstacles.extend(zcfg.get('extraObstacles', []))

        # Ensure walkBounds remain valid
        if walk_bounds['maxX'] - walk_bounds['minX'] < 1.2:
            cx = (walk_bounds['minX'] + walk_bounds['maxX']) / 2
            walk_bounds['minX'] = round(cx - 1.5, 2)
            walk_bounds['maxX'] = round(cx + 1.5, 2)
        if walk_bounds['maxZ'] - walk_bounds['minZ'] < 1.2:
            cz = (walk_bounds['minZ'] + walk_bounds['maxZ']) / 2
            walk_bounds['minZ'] = round(cz - 1.5, 2)
            walk_bounds['maxZ'] = round(cz + 1.5, 2)

        # Build interactive prop placements & preset items
        prop_interactions = []
        preset_items = []
        for pdef in zcfg.get('props', []):
            ux, uz = pdef['u_pos']
            gx, gz = ux - OX, OZ - uz
            sx_raw = gx + pdef['stand_offset'][0]
            sz_raw = gz + pdef['stand_offset'][1]
            sx, sz = nearest_walkable_py(walk_bounds, obstacles, sx_raw, sz_raw)
            pi_entry = {
                'base': pdef['base'],
                'label': pdef['label'],
                'actor': pdef['actor'],
                'stand': {'x': sx, 'z': sz, 'yaw': round(pdef['stand_yaw'], 4)},
                'exitYaw': round(pdef['exit_yaw'], 4),
            }
            if 'sequence' in pdef:
                pi_entry['sequence'] = pdef['sequence']
            if 'poses' in pdef:
                pi_entry['poses'] = pdef['poses']
            prop_interactions.append(pi_entry)
            preset_items.append({
                'base': pdef['base'],
                'empty': pdef['base'],
                'mount': 'floor',
                'x': round(gx / 0.6, 4),
                'z': round(gz / 0.6, 4),
                'height': 0.0,
                'yaw': pdef['yaw_deg'],
            })

        # Build inspect spots matched from actual exported objects
        inspect_spots = []
        for hint_kw, label, line in zcfg.get('inspectHints', []):
            match = next((c for nm, c in inspect_candidates if hint_kw in nm.lower()), None)
            if match is None:
                continue
            tx, tz = float(match[0]), float(match[2])
            sx, sz = nearest_walkable_py(walk_bounds, obstacles, tx, tz)
            fy = math.atan2(tx - sx, tz - sz) if math.hypot(tx - sx, tz - sz) > 0.05 else 0.0
            inspect_spots.append({
                'id': f'{zcfg["zone"]}_{hint_kw}',
                'label': label,
                'x': round(tx, 2),
                'z': round(tz, 2),
                'radius': 0.85,
                'standX': sx,
                'standZ': sz,
                'faceYaw': round(fy, 3),
                'action': 'interact',
                'lines': [line],
            })

        # Safe walkable spawn near room center
        sp_x, sp_z = nearest_walkable_py(walk_bounds, obstacles, 0.0, 0.0)
        fb_min = [round(float(overall_min[0]) - 0.1, 2), round(max(-0.4, float(overall_min[1]) - 0.05), 2), round(float(overall_min[2]) - 0.1, 2)]
        fb_max = [round(float(overall_max[0]) + 0.1, 2), round(min(6.5, float(overall_max[1]) + 0.15), 2), round(float(overall_max[2]) + 0.1, 2)]

        if raw_only:
            raw_fb_min = [round(float(overall_min[0]) - 0.15, 2), round(max(-4.0, float(overall_min[1]) - 0.1), 2), round(float(overall_min[2]) - 0.15, 2)]
            raw_fb_max = [round(float(overall_max[0]) + 0.15, 2), round(min(18.0, float(overall_max[1]) + 0.25), 2), round(float(overall_max[2]) + 0.15, 2)]
            raw_meta_updates[orig_stage_id] = {
                'rawModel': f'{zcfg["stageId"]}.glb',
                'rawFramingBounds': {'min': raw_fb_min, 'max': raw_fb_max},
                'rawDescription': '恢复未裁切的完整原版中庭（保留全部 23 棵树与 4 顶帐篷）',
            }
            raw_catalog_entries.append({
                'id': zcfg['stageId'],
                'name': zcfg['stageName'] + '（原版未处理）',
                'category': 'Special',
                'subCategory': 'FieldStage',
                'subCategoryLabel': '探索场景',
                'model': f'{zcfg["stageId"]}.glb',
                'clip': 'idle',
                'duration': 1.0,
                'yaw': 0,
                'sourceTimeline': zcfg['stageId'],
            })
            print(f'Saved RAW {out_stage.name}: objs={exported_count} tris={total_tris} bounds=X[{raw_fb_min[0]},{raw_fb_max[0]}] Z[{raw_fb_min[2]},{raw_fb_max[2]}] size={out_stage.stat().st_size/1024:.1f} KB')
            continue

        stage_entry = {
            'id': zcfg['stageId'],
            'name': zcfg['stageName'],
            'model': f'{zcfg["stageId"]}.glb',
            'defaultActor': zcfg['defaultActor'],
            'spawn': {'x': sp_x, 'z': sp_z, 'yaw': 0.0},
            'walkBounds': walk_bounds,
            'framingBounds': {'min': fb_min, 'max': fb_max},
            'obstacles': obstacles,
            'propInteractions': prop_interactions,
            'inspectSpots': inspect_spots,
        }
        if 'lightingPreset' in zcfg:
            stage_entry['lightingPreset'] = zcfg['lightingPreset']
        generated_stages[zcfg['stageId']] = stage_entry

        w_cells = max(6, min(28, int(round((fb_max[0] - fb_min[0]) / 0.6))))
        d_cells = max(6, min(28, int(round((fb_max[2] - fb_min[2]) / 0.6))))
        generated_presets.append({
            'id': zcfg['presetId'],
            'name': zcfg['name'],
            'official': True,
            'width': w_cells,
            'depth': d_cells,
            'floor': '',
            'wall': '',
            'background': '',
            'fieldStage': zcfg['stageId'],
            'fieldControl': 'auto',
            'defaultMode': 'visit',
            'defaultVisitors': [zcfg['defaultActor']],
            'items': preset_items,
        })
        print(f'Saved {out_stage.name}: objs={exported_count} tris={total_tris} lms={len(lm_tex_indices)} '
              f'obs={len(obstacles)} props={len(prop_interactions)} size={out_stage.stat().st_size/1024:.1f} KB')

    if raw_only:
        out_meta = pathlib.Path('src/field-stages-generated.json')
        meta = json.loads(out_meta.read_text(encoding='utf8'))
        for sid, upd in raw_meta_updates.items():
            if sid in meta['stages']:
                meta['stages'][sid].update(upd)
        out_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf8')
        cat_path = pathlib.Path('furniture/catalog.json')
        cat_list = json.loads(cat_path.read_text(encoding='utf8'))
        new_ids = {e['id'] for e in raw_catalog_entries}
        cat_list = [it for it in cat_list if it.get('id') not in new_ids]
        cat_list.extend(raw_catalog_entries)
        cat_path.write_text(json.dumps(cat_list, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
        print(f'Updated {out_meta} & {cat_path} with {len(raw_catalog_entries)} raw Field833 stage(s).')
        return

    if not only_zones:
        # Export empty interactive prop GLBs for Zone03, Zone05, Zone06, Zone10
        build_empty_prop_from_scene(pathlib.Path('characters/hina/field_bookshelf_start.glb'), pathlib.Path('furniture/models/field_833_bookshelf.glb'), 'Field833 Bookshelf (empty)')
        build_empty_prop_from_scene(pathlib.Path('characters/hina/field_piano_ing.glb'), pathlib.Path('furniture/models/field_833_piano.glb'), 'Field833 Piano (empty)')
        build_empty_prop_from_scene(pathlib.Path('characters/hina/field_cat_ing.glb'), pathlib.Path('furniture/models/field_833_cat.glb'), 'Field833 Cat (idle loop)', preserve_anim=True)
        build_empty_prop_from_scene(pathlib.Path('characters/hina_dress/field_table_start.glb'), pathlib.Path('furniture/models/field_833_table.glb'), 'Field833 Party Table (empty)')

    # Write generated stage metadata JSON (preserving untouched stages & rawModel fields)
    out_meta = pathlib.Path('src/field-stages-generated.json')
    prev_meta = json.loads(out_meta.read_text(encoding='utf8')) if out_meta.exists() else {'stages': {}, 'presets': []}
    merged_stages = dict(prev_meta.get('stages', {})) if only_zones else {}
    for sid, entry in generated_stages.items():
        old = prev_meta.get('stages', {}).get(sid, {})
        for rk in ('rawModel', 'rawFramingBounds', 'rawDescription'):
            if rk in old and rk not in entry:
                entry[rk] = old[rk]
        merged_stages[sid] = entry
    if only_zones:
        new_p_map = {p['id']: p for p in generated_presets}
        merged_presets = [new_p_map.get(p['id'], p) for p in prev_meta.get('presets', [])]
        existing_pids = {p['id'] for p in merged_presets}
        merged_presets.extend(p for p in generated_presets if p['id'] not in existing_pids)
    else:
        merged_presets = generated_presets
    out_meta.write_text(json.dumps({'stages': merged_stages, 'presets': merged_presets}, ensure_ascii=False, indent=2), encoding='utf8')
    print(f'Wrote {out_meta} ({len(merged_stages)} stages, {len(merged_presets)} presets)')


if __name__ == '__main__':
    main()
