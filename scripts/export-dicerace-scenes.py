"""Export all 3 official 3D Dice Race minigame board stages from r98 bundles:
  - minigame_dicerace_summer_stage.glb   (Event 827: RABBIT Squad Swimsuit Fishing Boat Dice Race)
  - minigame_dicerace_sports_stage.glb   (Event 818: Halo Festival / Sports Track Dice Race)
  - minigame_dicerace_wildhunt_stage.glb (Event 849: Wildhunt Academy Dice Race)

Outputs:
  - furniture/models/minigame_dicerace_{summer,sports,wildhunt}_stage.glb
  - Idempotently merges into src/field-stages-nonbattle.json, src/cafe-presets.json, and furniture/catalog.json
"""
import io
import json
import math
import pathlib
import sys
import numpy as np
from PIL import Image
import UnityPy
from UnityPy.export.MeshExporter import MeshHandler

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from glb import save

R98_MINI = ROOT / '.assets' / 'r98' / 'minigames'
SEL = ROOT / '.assets' / 'selected'
OUT_MODELS = ROOT / 'furniture' / 'models'
OUT_JSON = ROOT / 'src' / 'field-stages-nonbattle.json'
PRESETS_JSON = ROOT / 'src' / 'cafe-presets.json'
CATALOG_JSON = ROOT / 'furniture' / 'catalog.json'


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


def rot_x_mat4(deg: float):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    m = np.eye(4, dtype=np.float64)
    m[1, 1], m[1, 2] = c, -s
    m[2, 1], m[2, 2] = s, c
    return m


def decode_mesh(mesh_obj):
    try:
        m = mesh_obj.read()
    except Exception:
        return None, None, None, []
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


def clip_triangles_halfspace(pos, uv, tris, axis, bound, keep_ge=True):
    """Exact half-space triangle clipper preserving UVs and winding."""
    vals = pos[:, axis]
    if keep_ge and vals.min() >= bound - 1e-6:
        return pos, uv, tris
    if (not keep_ge) and vals.max() <= bound + 1e-6:
        return pos, uv, tris
    out_p = []
    out_uv = [] if uv is not None else None
    out_t = []

    def inside(v):
        return v[axis] >= bound - 1e-6 if keep_ge else v[axis] <= bound + 1e-6

    def intersect(p0, p1, u0, u1):
        denom = float(p1[axis] - p0[axis])
        t = 0.0 if abs(denom) < 1e-9 else float((bound - p0[axis]) / denom)
        t = max(0.0, min(1.0, t))
        pi = p0 + t * (p1 - p0)
        ui = (u0 + t * (u1 - u0)) if (u0 is not None and u1 is not None) else None
        return pi, ui

    for tri in tris:
        pts = [pos[i] for i in tri]
        uvs = [uv[i] for i in tri] if uv is not None else [None, None, None]
        ins = [inside(p) for p in pts]
        if all(ins):
            base = len(out_p)
            out_p.extend(pts)
            if out_uv is not None:
                out_uv.extend(uvs)
            out_t.append((base, base + 1, base + 2))
            continue
        if not any(ins):
            continue
        poly_p = []
        poly_u = []
        for k in range(3):
            p0, p1 = pts[k], pts[(k + 1) % 3]
            u0, u1 = uvs[k], uvs[(k + 1) % 3]
            in0, in1 = ins[k], ins[(k + 1) % 3]
            if in0:
                poly_p.append(p0)
                poly_u.append(u0)
            if in0 != in1:
                pi, ui = intersect(p0, p1, u0, u1)
                poly_p.append(pi)
                poly_u.append(ui)
        if len(poly_p) >= 3:
            base = len(out_p)
            out_p.extend(poly_p)
            if out_uv is not None:
                out_uv.extend(poly_u)
            for k in range(1, len(poly_p) - 1):
                out_t.append((base, base + k, base + k + 1))

    if not out_t:
        return (
            np.empty((0, 3), dtype=np.float32),
            (np.empty((0, 2), dtype=np.float32) if uv is not None else None),
            np.empty((0, 3), dtype=np.uint32),
        )
    return (
        np.asarray(out_p, dtype=np.float32),
        (np.asarray(out_uv, dtype=np.float32) if out_uv is not None else None),
        np.asarray(out_t, dtype=np.uint32),
    )


STAGES = [
    {
        'prefabMatch': 'dicerace_back_827.prefab',
        'stageId': 'minigame_dicerace_summer_stage',
        'presetId': 'official-minigame-dicerace-summer',
        'name': '小游戏场景：夏日渔船骰子赛（RABBIT小队）',
        'stageName': '夏日渔船骰子赛',
        'defaultActor': 'miyako_swimsuit',
        'visitors': ['miyako_swimsuit', 'miyu_swimsuit', 'saki_swimsuit', 'moe_swimsuit'],
        'skipSubtrees': {'DR_NPC_0001', 'DR_NPC_0002', 'FX_DiceRaceBackGround_827', 'DiceRace_Back_828'},
        'skipNames': {'Background3D', 'Background3D_Line', 'DiceRace_Back_828'},
        'clipRules': [
            # Trim underwater hull skirt below waterline (Y=-1.05) so the boat forms a crisp diorama with no hanging dark-navy slab
            {'match': 'dicerace_back_827', 'axis': 1, 'bound': -1.05, 'keep_ge': True},
        ],
        'rotX_deg': 0.0,
        'rotY_deg': 180.0,
        'scale_mult': 1.0,
        'floorY_override': 0.26,
        'walkBounds': {'minX': -2.85, 'maxX': 2.85, 'minZ': -1.45, 'maxZ': 1.45},
        'obstacles': [
            {'id': 'dr827_center_hatch', 'minX': -1.60, 'maxX': 1.60, 'minZ': -0.58, 'maxZ': 0.58},
        ],
        'spawn': {'x': 0.0, 'z': 1.18, 'yaw': 0.0},
        'inspectSpots': [
            {'id': 'dr827_start', 'label': '骰子赛起点格', 'x': 1.12, 'z': 1.20, 'radius': 0.8, 'standX': 1.12, 'standZ': 1.15, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['投出骰子，向下一格进发！', 'RABBIT 小队的夏日海滨巡逻开始啦 ♪']},
            {'id': 'dr827_deck', 'label': '甲板中央区域', 'x': 0.0, 'z': 0.0, 'radius': 0.9, 'standX': 0.0, 'standZ': 1.15, 'faceYaw': 0.0, 'action': 'think', 'lines': ['海风带着淡淡的咸味，船身稳稳地漂在海面上呢。', '旁边停着好多海鸥，好像在等美游分小鱼干 ♪']},
            {'id': 'dr827_bow', 'label': '右侧赛道弯道', 'x': -2.55, 'z': 0.0, 'radius': 0.8, 'standX': -2.35, 'standZ': 0.0, 'faceYaw': 1.57, 'action': 'interact', 'lines': ['小心脚下别踩滑了，继续沿着格子往前走吧！', '这一圈跑完就能领到夏日补给奖励啦 ♪']},
        ],
        'idleLines': ['今天的海风真舒服，来掷一局骰子吧！', '海鸥们也来围观 RABBIT 小队的海上巡逻了 ♪', '下一格会抽到什么夏日补给呢？'],
    },
    {
        'prefabMatch': 'dicerace_back_818.prefab',
        'stageId': 'minigame_dicerace_sports_stage',
        'presetId': 'official-minigame-dicerace-sports',
        'name': '小游戏场景：晄轮大祭运动会骰子赛',
        'stageName': '晄轮大祭运动会骰子赛',
        'defaultActor': 'hasumi_track',
        'visitors': ['hasumi_track', 'yuuka_track', 'mari_track', 'haruna_track'],
        'skipSubtrees': {'FX_UISportsDiceRace_Arrow', 'FX_UISportsDiceRace_BG_Par', 'FX_Lobby_FXLayer'},
        'skipNames': {'Background3D', 'Background3D_Line'},
        'rotX_deg': -31.70,
        'rotY_deg': 180.0,
        'scale_mult': 1.0,
        'floorY_override': None,
        'walkBounds': {'minX': -2.75, 'maxX': 2.75, 'minZ': -1.35, 'maxZ': 1.35},
        'obstacles': [
            {'id': 'dr818_infield_props', 'minX': -1.55, 'maxX': 1.55, 'minZ': -0.55, 'maxZ': 0.55},
        ],
        'spawn': {'x': 0.0, 'z': 1.12, 'yaw': 0.0},
        'inspectSpots': [
            {'id': 'dr818_track', 'label': '运动场中央跑道', 'x': 0.0, 'z': 0.0, 'radius': 0.9, 'standX': 0.0, 'standZ': 1.05, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['JUST KEEP RUNNING！晄轮大祭的热血气氛最棒了！', '沿着跑道格子全力冲刺吧 ♪']},
            {'id': 'dr818_ball', 'label': '大球滚滚赛道', 'x': -2.4, 'z': 0.0, 'radius': 0.85, 'standX': -2.2, 'standZ': 0.0, 'faceYaw': 1.57, 'action': 'think', 'lines': ['大球比赛的道具都已经摆在场地边上啦。', '接下来该轮到哪一所学院出场了呢？']},
        ],
        'idleLines': ['晄轮大祭的操场真热闹，来掷骰子前进吧！', '热身运动做完了吗，老师？♪', 'JUST KEEP RUNNING！一口气跑完这一圈！'],
    },
    {
        'prefabMatch': 'dicerace_back_849.prefab',
        'stageId': 'minigame_dicerace_wildhunt_stage',
        'presetId': 'official-minigame-dicerace-wildhunt',
        'name': '小游戏场景：狂猎艺术学院骰子赛',
        'stageName': '狂猎艺术学院骰子赛',
        'defaultActor': 'eri',
        'visitors': ['eri', 'kanoe', 'tsumugi', 'fuyu'],
        'skipSubtrees': {'FX_DiceRaceBackGround_849'},
        'skipNames': {'Background3D', 'Background3D_Line'},
        'clipRules': [
            # Trim the 5.6m empty green grass backdrop extending behind the back castle wall (Z=-4.46)
            {'match': 'dicerace_back_849_a', 'axis': 2, 'bound': -4.46, 'keep_ge': True},
        ],
        'rotX_deg': 0.0,
        'rotY_deg': 180.0,
        'scale_mult': 1.0,
        'floorY_override': 0.25,
        'walkBounds': {'minX': -2.75, 'maxX': 2.75, 'minZ': -1.35, 'maxZ': 1.35},
        'obstacles': [
            {'id': 'dr849_center_fountain', 'minX': -1.45, 'maxX': 1.45, 'minZ': -0.55, 'maxZ': 0.55},
        ],
        'spawn': {'x': 0.0, 'z': 1.15, 'yaw': 0.0},
        'inspectSpots': [
            {'id': 'dr849_emblem', 'label': '狂猎校徽广场', 'x': 0.0, 'z': 0.0, 'radius': 0.9, 'standX': 0.0, 'standZ': 1.05, 'faceYaw': 0.0, 'action': 'interact', 'lines': ['Passion and Tempest——狂猎艺术学院的校徽气势十足呢！', '石砖广场上的每一格都藏着灵感与惊喜 ♪']},
            {'id': 'dr849_corner', 'label': '学院步道拐角', 'x': 2.35, 'z': 0.0, 'radius': 0.85, 'standX': 2.2, 'standZ': 0.0, 'faceYaw': -1.57, 'action': 'think', 'lines': ['从这个角度可以望见整座狂猎学院广场的布局呢。', '稍微驻足构思一下接下来的作品吧…']},
        ],
        'idleLines': ['欢迎来到狂猎艺术学院的骰子赛广场 ♪', '热情与风暴，下一格会遇见什么样的灵感呢？', '沿着学院石板路慢慢散步也不错呢。'],
    },
]


def export_stage(env, env_mats_by_name, cfg):
    target_match = cfg['prefabMatch'].lower()
    root_tr = None
    for cn, pp in env.container.items():
        if cn.lower().endswith(target_match):
            root_tr = pp.read().m_Transform.read()
            break
    if root_tr is None:
        raise RuntimeError(f'Prefab not found: {cfg["prefabMatch"]}')

    skip_sub = cfg['skipSubtrees']
    skip_names = cfg['skipNames']
    base_m = rot_x_mat4(cfg['rotX_deg'])

    # Walk children with root scale normalized to 1.0 (ignore Unity UI Canvas 2100x scale)
    renderables = []

    def rec(tr, parent_m, is_root=False):
        go = tr.m_GameObject.read()
        if not is_root and not go.m_IsActive:
            return
        if go.m_Name in skip_sub:
            return
        m = parent_m if is_root else (parent_m @ local_mat(tr))
        if not is_root and go.m_Name not in skip_names:
            mf = None
            mr = None
            smr = None
            for c in go.m_Components:
                if c.type.name == 'MeshFilter':
                    mf = c.read()
                elif c.type.name == 'MeshRenderer':
                    mr = c.read()
                elif c.type.name == 'SkinnedMeshRenderer':
                    smr = c.read()
            mesh_pptr = None
            mats = None
            if mf and mr and getattr(mr, 'm_Enabled', 1):
                mesh_pptr = mf.m_Mesh
                mats = mr.m_Materials
            elif smr and getattr(smr, 'm_Enabled', 1):
                mesh_pptr = smr.m_Mesh
                mats = smr.m_Materials
            if mesh_pptr and mesh_pptr.path_id:
                pos, nrm, uv0, submeshes = decode_mesh(mesh_pptr)
                if pos is not None and len(pos) > 0:
                    renderables.append((go.m_Name, mats, pos, nrm, uv0, submeshes, m))
        for ch in tr.m_Children:
            try:
                rec(ch.read(), m, False)
            except Exception:
                pass

    rec(root_tr, base_m, is_root=True)
    if not renderables:
        raise RuntimeError(f'No renderables in {cfg["stageId"]}')

    # Compute node tile surface Y & center X/Z
    tile_tops = []
    for name, _mats, pos, _nrm, _uv0, _subs, wm in renderables:
        if 'dicerace_node' in name.lower():
            pw = (np.hstack([pos.astype(np.float64), np.ones((len(pos), 1))]) @ wm.T)[:, :3]
            tile_tops.append(float(pw[:, 1].max()))

    OY = cfg['floorY_override'] if cfg['floorY_override'] is not None else (float(np.median(tile_tops)) if tile_tops else 0.0)
    OX, OZ = 0.0, 0.0
    if cfg['stageId'] == 'minigame_dicerace_sports_stage':
        # Center around the 18 tiles after un-tilting!
        tile_xs, tile_zs = [], []
        for name, _mats, pos, _nrm, _uv0, _subs, wm in renderables:
            if 'dicerace_node' in name.lower():
                pw = (np.hstack([pos.astype(np.float64), np.ones((len(pos), 1))]) @ wm.T)[:, :3]
                tile_xs.append(float(pw[:, 0].mean()))
                tile_zs.append(float(pw[:, 2].mean()))
        if tile_xs:
            OX = 0.5 * (min(tile_xs) + max(tile_xs))
            OZ = 0.5 * (min(tile_zs) + max(tile_zs))

    rot_y_rad = math.radians(cfg['rotY_deg'])
    cos_ry, sin_ry = math.cos(rot_y_rad), math.sin(rot_y_rad)
    sc = cfg['scale_mult']

    bin_buf = bytearray()
    buffer_views = []
    accessors = []
    images = []
    textures = []
    materials = []
    meshes = []
    nodes = []
    tex_cache = {}
    mat_cache = {}

    def add_view(data_bytes, target=None):
        while len(bin_buf) % 4:
            bin_buf.append(0)
        off = len(bin_buf)
        bin_buf.extend(data_bytes)
        bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data_bytes)}
        if target is not None:
            bv['target'] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    def get_texture(tex_pptr, opaque_rgb=True):
        if not tex_pptr or not tex_pptr.path_id:
            return None
        key = (tex_pptr.file_id, tex_pptr.path_id, opaque_rgb)
        if key in tex_cache:
            return tex_cache[key]
        try:
            td = tex_pptr.read()
            img = td.image
        except Exception:
            tex_cache[key] = None
            return None
        if img is None:
            tex_cache[key] = None
            return None
        img = img.convert('RGB' if opaque_rgb else 'RGBA')
        bio = io.BytesIO()
        img.save(bio, format='PNG', optimize=True)
        bv = add_view(bio.getvalue())
        img_idx = len(images)
        images.append({'bufferView': bv, 'mimeType': 'image/png', 'name': td.m_Name})
        tex_idx = len(textures)
        textures.append({'source': img_idx, 'sampler': 0})
        tex_cache[key] = tex_idx
        return tex_idx

    def get_material(mat_pptr, go_name):
        if not mat_pptr or not mat_pptr.path_id:
            return None
        mkey = (mat_pptr.file_id, mat_pptr.path_id)
        if mkey in mat_cache:
            return mat_cache[mkey]
        try:
            md = mat_pptr.read()
        except Exception:
            mat_cache[mkey] = None
            return None
        mname = md.m_Name or go_name
        nl = mname.lower()
        sp = md.m_SavedProperties
        tex_map = {k: v.m_Texture for k, v in sp.m_TexEnvs}
        col_map = {k: v for k, v in sp.m_Colors}
        flt_map = {k: v for k, v in sp.m_Floats}

        main_tex = tex_map.get('_MainTex') or tex_map.get('_BaseMap')
        if not main_tex or not main_tex.path_id:
            for k, tp in tex_map.items():
                if tp and tp.path_id and not any(w in k.lower() for w in ('noise', 'mask', 'lightmap', 'matcap')):
                    main_tex = tp
                    break
        c = col_map.get('_Color') or col_map.get('_BaseColor') or col_map.get('_TintColor')
        base_col = [float(c.r), float(c.g), float(c.b), float(c.a)] if c is not None else [1.0, 1.0, 1.0, 1.0]
        src_b = int(flt_map.get('_SrcBlend', 1))
        dst_b = int(flt_map.get('_DstBlend', 0))
        is_blend = (dst_b == 10 and src_b == 5) or 'water' in nl or 'sea' in nl or base_col[3] < 0.98
        is_cutout = (not is_blend) and (flt_map.get('_AlphaClip', 0) > 0.5 or nl.endswith('_a') or '_alpha' in nl)

        tex_idx = get_texture(main_tex, opaque_rgb=not (is_blend or is_cutout))
        if tex_idx is not None and max(base_col[:3]) < 0.05:
            base_col[0] = base_col[1] = base_col[2] = 1.0

        pbr = {
            'baseColorFactor': [round(min(1.0, max(0.0, x)), 4) for x in base_col],
            'metallicFactor': 0.0,
            'roughnessFactor': 1.0,
        }
        if tex_idx is not None:
            pbr['baseColorTexture'] = {'index': tex_idx}

        mat = {
            'name': mname,
            'pbrMetallicRoughness': pbr,
            'extensions': {'KHR_materials_unlit': {}},
            'alphaMode': 'BLEND' if is_blend else ('MASK' if is_cutout else 'OPAQUE'),
            'doubleSided': is_blend or is_cutout or 'seagull' in go_name.lower(),
        }
        if mat['alphaMode'] == 'MASK':
            mat['alphaCutoff'] = float(flt_map.get('_Cutoff', 0.5))
        if is_blend:
            mat['extras'] = {'BA_depthWrite': False}
        midx = len(materials)
        materials.append(mat)
        mat_cache[mkey] = midx
        return midx

    root_children = []
    overall_min = np.array([1e9, 1e9, 1e9])
    overall_max = np.array([-1e9, -1e9, -1e9])
    board_min = np.array([1e9, 1e9, 1e9])
    board_max = np.array([-1e9, -1e9, -1e9])
    total_tris = 0

    for go_name, mats, pos, nrm, uv0, submeshes, wm in renderables:
        prims = []
        for sm_i, raw_idx in enumerate(submeshes):
            if len(raw_idx) < 3:
                continue
            mat_pptr = mats[sm_i] if mats and sm_i < len(mats) else (mats[0] if mats else None)
            midx = get_material(mat_pptr, go_name)
            if midx is None:
                continue
            uniq, inv = np.unique(raw_idx, return_inverse=True)
            p_u = pos[uniq].astype(np.float64)
            p_w = (np.hstack([p_u, np.ones((len(p_u), 1))]) @ wm.T)[:, :3]
            px_r = (p_w[:, 0] - OX) * sc
            py_r = (p_w[:, 1] - OY) * sc
            pz_r = (OZ - p_w[:, 2]) * sc
            if rot_y_rad != 0.0:
                px = px_r * cos_ry + pz_r * sin_ry
                pz = -px_r * sin_ry + pz_r * cos_ry
                p_g = np.column_stack([px, py_r, pz]).astype(np.float32)
            else:
                p_g = np.column_stack([px_r, py_r, pz_r]).astype(np.float32)

            tris = inv.reshape(-1, 3)
            # Unity left-handed -> glTF right-handed (Z flip) flips winding; check det(wm)
            if np.linalg.det(wm[:3, :3]) > 0:
                tris = tris[:, [0, 2, 1]]

            uv_u = None
            if uv0 is not None and len(uv0) == len(pos):
                uv_u = uv0[uniq].astype(np.float32).copy()
                uv_u[:, 1] = 1.0 - uv_u[:, 1]

            # Apply per-stage geometry clip rules (in final glTF coordinates)
            gn_low = go_name.lower()
            for rule in cfg.get('clipRules', []):
                if rule['match'] in gn_low:
                    p_g, uv_u, tris = clip_triangles_halfspace(
                        p_g, uv_u, tris, rule['axis'], rule['bound'], rule.get('keep_ge', True)
                    )
            if len(tris) == 0:
                continue

            idx_arr = tris.reshape(-1).astype(np.uint32)
            total_tris += len(tris)

            pmin = p_g.min(axis=0)
            pmax = p_g.max(axis=0)
            overall_min = np.minimum(overall_min, pmin)
            overall_max = np.maximum(overall_max, pmax)
            board_min = np.minimum(board_min, pmin)
            board_max = np.maximum(board_max, pmax)

            bv_p = add_view(p_g.tobytes(), 34962)
            acc_p = len(accessors)
            accessors.append({
                'bufferView': bv_p, 'componentType': 5126, 'count': len(p_g), 'type': 'VEC3',
                'min': [float(x) for x in pmin], 'max': [float(x) for x in pmax],
            })
            attrs = {'POSITION': acc_p}
            if uv_u is not None:
                bv_u = add_view(uv_u.tobytes(), 34962)
                acc_u = len(accessors)
                accessors.append({'bufferView': bv_u, 'componentType': 5126, 'count': len(uv_u), 'type': 'VEC2'})
                attrs['TEXCOORD_0'] = acc_u
            bv_i = add_view(idx_arr.tobytes(), 34963)
            acc_i = len(accessors)
            accessors.append({'bufferView': bv_i, 'componentType': 5125, 'count': len(idx_arr), 'type': 'SCALAR'})
            prims.append({'attributes': attrs, 'indices': acc_i, 'material': midx})
        if prims:
            mi = len(meshes)
            meshes.append({'name': go_name, 'primitives': prims})
            ni = len(nodes)
            nodes.append({'name': go_name, 'mesh': mi})
            root_children.append(ni)

    root_idx = len(nodes)
    nodes.append({'name': cfg['stageId'], 'children': root_children, 'translation': [0.0, 0.0, 0.0]})
    # Add required 1s idle animation clip on root_idx so StageViewer / v0242.test.ts play 'idle' cleanly
    bv_t = add_view(np.array([0.0, 1.0], dtype=np.float32).tobytes())
    acc_t = len(accessors)
    accessors.append({'bufferView': bv_t, 'componentType': 5126, 'count': 2, 'type': 'SCALAR', 'min': [0.0], 'max': [1.0]})
    bv_v = add_view(np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32).tobytes())
    acc_v = len(accessors)
    accessors.append({'bufferView': bv_v, 'componentType': 5126, 'count': 2, 'type': 'VEC3'})
    while len(bin_buf) % 4:
        bin_buf.append(0)

    doc = {
        'asset': {'version': '2.0', 'generator': 'BA-DiceRace-Exporter'},
        'extensionsUsed': ['KHR_materials_unlit'],
        'scene': 0,
        'scenes': [{'nodes': [root_idx]}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
        'textures': textures,
        'images': images,
        'samplers': [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}],
        'animations': [{
            'name': 'idle',
            'channels': [{'sampler': 0, 'target': {'node': root_idx, 'path': 'translation'}}],
            'samplers': [{'input': acc_t, 'output': acc_v, 'interpolation': 'LINEAR'}],
        }],
        'accessors': accessors,
        'bufferViews': buffer_views,
        'buffers': [{'byteLength': len(bin_buf)}],
    }

    out_glb = OUT_MODELS / f'{cfg["stageId"]}.glb'
    save(out_glb, doc, bytes(bin_buf))
    # True unclipped framing bounds so the entire ship / stadium / castle fits inside the viewport with zero cropping
    fmin = [round(float(overall_min[0]), 2), round(float(overall_min[1]), 2), round(float(overall_min[2]), 2)]
    fmax = [round(float(overall_max[0]), 2), round(float(max(1.6, overall_max[1])), 2), round(float(overall_max[2]), 2)]
    print(f'Exported {out_glb.name}: {len(root_children)} meshes, {total_tris} tris, {out_glb.stat().st_size // 1024} KB')
    print(f'  overall: {np.round(overall_min, 2)} .. {np.round(overall_max, 2)} | framing: {fmin} .. {fmax} | OY={OY:.3f}')

    stage_spec = {
        'id': cfg['stageId'],
        'name': cfg['stageName'],
        'model': f'{cfg["stageId"]}.glb',
        'defaultActor': cfg['defaultActor'],
        'spawn': cfg['spawn'],
        'walkBounds': cfg['walkBounds'],
        'framingBounds': {'min': fmin, 'max': fmax},
        'obstacles': cfg.get('obstacles', []),
        'propInteractions': [],
        'inspectSpots': cfg['inspectSpots'],
        'idleLines': cfg['idleLines'],
    }
    preset_entry = {
        'id': cfg['presetId'],
        'name': cfg['name'],
        'official': True,
        'width': 10,
        'depth': 8,
        'floor': '',
        'wall': '',
        'background': '',
        'fieldStage': cfg['stageId'],
        'fieldControl': 'auto',
        'defaultMode': 'visit',
        'defaultVisitors': cfg['visitors'],
        'items': [],
    }
    return stage_spec, preset_entry


def main():
    bundles = sorted(R98_MINI.glob('*dicerace*.bundle'))
    # Also include seagull/prop textures if referenced in selected
    env = UnityPy.load(*map(str, bundles))
    env_mats = {}
    for o in env.objects:
        if o.type.name == 'Material':
            try:
                mn = o.read().m_Name
                if mn:
                    env_mats[mn.lower()] = o
            except Exception:
                pass

    new_stages = {}
    new_presets = []
    for cfg in STAGES:
        st, pr = export_stage(env, env_mats, cfg)
        new_stages[st['id']] = st
        new_presets.append(pr)

    # 1. Merge into src/field-stages-nonbattle.json (idempotent)
    nb_doc = json.loads(OUT_JSON.read_text('utf8'))
    nb_doc['stages'].update(new_stages)
    new_pids = {p['id'] for p in new_presets}
    nb_doc['presets'] = [p for p in nb_doc['presets'] if p.get('id') not in new_pids] + new_presets
    OUT_JSON.write_text(json.dumps(nb_doc, ensure_ascii=False, indent=2) + '\n', 'utf8')
    print(f'Updated {OUT_JSON}: {len(nb_doc["stages"])} nonbattle stages')

    # 2. Merge into src/cafe-presets.json (idempotent)
    pr_doc = json.loads(PRESETS_JSON.read_text('utf8'))
    pr_doc = [p for p in pr_doc if p.get('id') not in new_pids] + new_presets
    PRESETS_JSON.write_text(json.dumps(pr_doc, ensure_ascii=False, indent=2) + '\n', 'utf8')
    print(f'Updated {PRESETS_JSON}: {len(pr_doc)} presets')

    # 3. Merge into furniture/catalog.json (idempotent)
    cat_list = json.loads(CATALOG_JSON.read_text('utf8'))
    new_sids = set(new_stages.keys())
    cat_list = [it for it in cat_list if it.get('id') not in new_sids]
    for sid, st in new_stages.items():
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
    CATALOG_JSON.write_text(json.dumps(cat_list, ensure_ascii=False, indent=2) + '\n', 'utf8')
    print(f'Updated {CATALOG_JSON}: {len(cat_list)} catalog items')


if __name__ == '__main__':
    main()
