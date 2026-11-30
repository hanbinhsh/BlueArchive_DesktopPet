"""Stage and adapt all verified r98 (v1.75) additions:
- Characters: manami (CH0339), urara (CH0340), asuka (CH0338_Enemy)
- Standalone furniture: f211322 (多功能游戏机), f211323 (评议会长专用椅),
  f211324 (实木花台), fevent098_blanketset (活动毛毯套装)
- Interactive furniture: manami/f211323_0.glb, urara/f211324_0.glb
- Official JP voices & SFX audio schedules
"""
import copy
import json
import math
import os
import pathlib
import re
import runpy
import shutil
import sys
import zipfile

import subprocess
import numpy as np
import UnityPy
from UnityPy.classes import PPtr

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from coverage_timeline import effects_of, get_director, tracks_of
from fx_attacher import attach_effect
from glb import append_accessor, compact, load, read_accessor, sanitize_cubicspline_quat_tangents, save
from halo_override import extract_halo_override_track
from unity_effect_source import EffectSource
from importlib.machinery import SourceFileLoader

ASSETS = ROOT / '.assets'
R98 = ASSETS / 'r98'
SEL = R98 / 'selected'
EXPORTED = ASSETS / 'exported/r98'
STAGE = R98 / 'staged'
CDN_ROOT = (R98 / 'root.txt').read_text('utf8').strip().rstrip('/') + '/'
SOURCE_URL = CDN_ROOT + 'Windows_PatchPack/BundlePackingInfo.json'


def write_json(path: pathlib.Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', 'utf8')
    return str(path)


class R98Bundles:
    """Resolve external CAB pointers directly against our loaded r98 selected bundles + builtin resources."""
    def __init__(self, env):
        self.env = env
        self.builtin = sorted(ASSETS.glob('jp/windows/.state/runtime/*/Package/Extracted/assets/bin/Data/unity default resources'))[-1]
        self.loaded_builtin = False

    def resolve(self, env, pointer):
        if pointer.m_FileID:
            external = pointer.assetsfile.externals[pointer.m_FileID - 1]
            cab = pathlib.PurePosixPath(external.path.replace('\\', '/')).name.lower()
            if cab == 'unity default resources' and cab not in env.cabs:
                env.load_file(str(self.builtin))
        return pointer.read()


def load_r98_envs():
    all_files = [str(p) for p in sorted(SEL.glob('*.bundle')) if 'audio' not in p.name.lower()]
    role_files = [
        str(p) for p in sorted(SEL.glob('*.bundle'))
        if 'audio' not in p.name.lower()
        and any(k in p.name.lower() for k in ('ch0338', 'ch0339', 'ch0340', 'shader', 'characters-_mxcommon', 'packages-com.unity', 'mx_unitybuiltin'))
    ]
    builtins = sorted(ASSETS.glob('jp/windows/.state/runtime/*/Package/Extracted/assets/bin/Data/unity default resources'))
    if builtins:
        all_files.append(str(builtins[-1]))
    env = UnityPy.load(*all_files)
    role_env = UnityPy.load(*role_files)
    return env, role_env, R98Bundles(env)


def eye_motion_delta(doc, data, anim):
    eye_ids = {
        i for i, n in enumerate(doc['nodes'])
        if 'eye_' in n.get('name', '').lower() and 'xtra' not in n.get('name', '').lower()
    }
    best = 0.0
    for ch in anim['channels']:
        if ch['target'].get('node') not in eye_ids:
            continue
        s = anim['samplers'][ch['sampler']]
        ts = np.array(read_accessor(doc, data, s['input']))[:, 0]
        vs = np.array(read_accessor(doc, data, s['output']))
        if s.get('interpolation') == 'CUBICSPLINE':
            vs = vs.reshape(len(ts), 3, -1)[:, 1, :]
        if len(vs) > 1:
            d = float(np.max(vs.max(axis=0) - vs.min(axis=0)))
            if d > best:
                best = d
    return best


def ensure_official_blink(char_dir: pathlib.Path, donor_candidates):
    blink_mod = SourceFileLoader('add_official_blinks', str(ROOT / 'scripts/add-official-blinks.py')).load_module()
    manifest_path = char_dir / 'character.json'
    manifest = json.loads(manifest_path.read_text('utf8'))
    glb_path = char_dir / manifest['model']
    doc, data = load(glb_path)
    idle_name = manifest['animations']['idle']
    idle_anim = next(a for a in doc['animations'] if a['name'] == idle_name)
    cur_delta = eye_motion_delta(doc, data, idle_anim)
    print(f'  [{char_dir.name}] idle eye delta = {cur_delta:.5f}')
    if cur_delta > 0.005:
        return
    # Find an official donor clip inside the same character GLB that blinks
    for donor_prefix in donor_candidates:
        donor_anim = next((a for a in doc['animations'] if a['name'].split('--')[0] == donor_prefix), None)
        if not donor_anim:
            continue
        d_delta = eye_motion_delta(doc, data, donor_anim)
        if d_delta <= 0.005:
            continue
        idle_dur = max(float(doc['accessors'][s['input']].get('max', [0])[0]) for s in idle_anim['samplers'])
        donor_dur = max(float(doc['accessors'][s['input']].get('max', [0])[0]) for s in donor_anim['samplers'])
        repeats = max(2, int(math.ceil(donor_dur / max(idle_dur, 0.5))))
        print(f'  [{char_dir.name}] applying official blink from {donor_prefix} (delta={d_delta:.4f}, repeats={repeats})')
        # Temporarily run blink splice directly using helper math
        target_dur = round(idle_dur * repeats, 6)
        name_to_node = {
            n.get('name', ''): i for i, n in enumerate(doc['nodes'])
            if 'eye_' in n.get('name', '').lower() and 'xtra' not in n.get('name', '').lower()
        }
        donor_eye_tracks = {}
        for ch in donor_anim['channels']:
            ni = ch['target'].get('node')
            if ni is None:
                continue
            nname = doc['nodes'][ni].get('name', '')
            if nname not in name_to_node:
                continue
            s = donor_anim['samplers'][ch['sampler']]
            ts = np.array(read_accessor(doc, data, s['input']))[:, 0]
            vs = np.array(read_accessor(doc, data, s['output']))
            donor_eye_tracks[(name_to_node[nname], ch['target']['path'])] = (ts, vs, s.get('interpolation', 'LINEAR'))
        new_channels = []
        new_samplers = []
        for ch in idle_anim['channels']:
            key = (ch['target'].get('node'), ch['target']['path'])
            if key in donor_eye_tracks:
                continue
            s = idle_anim['samplers'][ch['sampler']]
            ts = np.array(read_accessor(doc, data, s['input']))[:, 0]
            vs = np.array(read_accessor(doc, data, s['output']))
            interp = s.get('interpolation', 'LINEAR')
            is_cubic = interp == 'CUBICSPLINE'
            if is_cubic:
                vs = vs.reshape(len(ts), 3, -1)
            rep_ts, rep_vs = [], []
            for r in range(repeats):
                offset = r * idle_dur
                sl = slice(0, None) if r == 0 else slice(1, None)
                rep_ts.append(ts[sl] + offset)
                rep_vs.append(vs[sl])
            all_ts = np.concatenate(rep_ts)
            all_vs = np.concatenate(rep_vs, axis=0)
            if is_cubic:
                all_vs = all_vs.reshape(-1, all_vs.shape[-1])
            acc_in = append_accessor(doc, data, [(float(t),) for t in all_ts], 'SCALAR')
            doc['accessors'][acc_in].update(min=[float(all_ts[0])], max=[float(all_ts[-1])])
            acc_type = doc['accessors'][s['output']]['type']
            acc_out = append_accessor(doc, data, [tuple(float(x) for x in row) for row in all_vs], acc_type)
            new_samplers.append({'input': acc_in, 'output': acc_out, 'interpolation': interp})
            new_channels.append({'sampler': len(new_samplers) - 1, 'target': copy.deepcopy(ch['target'])})
        dt = 1.0 / 30.0
        n_steps = int(round(target_dur / dt))
        sample_ts = np.linspace(0.0, target_dur, n_steps + 1)
        for (node_idx, path), (dts, dvs, dinterp) in donor_eye_tracks.items():
            is_rot = path == 'rotation'
            donor_end = float(dts[-1])
            q = np.clip(sample_ts, 0.0, donor_end)
            sampled = blink_mod.sample_curve(dts, dvs, q, dinterp, is_rot)
            # Loop seamlessly back to frame 0
            sampled[-1] = sampled[0]
            acc_in = append_accessor(doc, data, [(float(t),) for t in sample_ts], 'SCALAR')
            doc['accessors'][acc_in].update(min=[0.0], max=[float(sample_ts[-1])])
            acc_type = 'VEC4' if is_rot else 'VEC3'
            acc_out = append_accessor(doc, data, [tuple(float(x) for x in row) for row in sampled], acc_type)
            new_samplers.append({'input': acc_in, 'output': acc_out, 'interpolation': 'LINEAR'})
            new_channels.append({'sampler': len(new_samplers) - 1, 'target': {'node': node_idx, 'path': path}})
        idle_anim['channels'] = new_channels
        idle_anim['samplers'] = new_samplers
        save(glb_path, doc, compact(doc, data))
        print(f'  [{char_dir.name}] saved blinked idle (dur={target_dur:.2f}s)')
        return


def stage_characters(env):
    char_out = STAGE / 'characters'
    char_out.mkdir(parents=True, exist_ok=True)

    manami_actions = [
        ('idle', '待机', 'CH0339_Cafe_Idle', '常用'),
        ('interact', '咖啡厅互动', 'CH0339_Cafe_Reaction', '常用'),
        ('walk', '原地走路', 'CH0339_Cafe_Walk', '常用'),
        ('victory', '胜利动作', 'CH0339_Victory_Start', '常用'),
        ('reload', '换弹', 'CH0339_Normal_Reload', '常用'),
        ('pickup', '编队提起', 'CH0339_Formation_Pickup', '常用'),
        ('original_formation_idle', '编队 · 待机', 'CH0339_Formation_Idle', '编队与胜利'),
        ('original_formation_idle_random', '编队 · 随机待机', 'CH0339_Formation_Idle_Random', '编队与胜利'),
        ('original_victory_end', '胜利 · 结束', 'CH0339_Victory_End', '编队与胜利'),
        ('original_move_ing', '移动 · 持续', 'CH0339_Move_Ing', '移动'),
        ('original_move_jump', '移动 · 跳跃', 'CH0339_Move_Jump', '移动'),
        ('original_move_end_normal', '移动 · 结束 · 常规', 'CH0339_Move_End_Normal', '移动'),
        ('original_move_end_kneel', '移动 · 结束 · 蹲姿', 'CH0339_Move_End_Kneel', '移动'),
        ('original_normal_idle', '常规 · 待机', 'CH0339_Normal_Idle', '战斗'),
        ('original_normal_callsign', '常规 · 呼叫信号', 'CH0339_Normal_Callsign', '战斗'),
        ('original_normal_attack_start', '常规 · 攻击 · 开始', 'CH0339_Normal_Attack_Start', '战斗'),
        ('original_normal_attack_ing', '常规 · 攻击 · 持续', 'CH0339_Normal_Attack_Ing', '战斗'),
        ('original_normal_attack_delay', '常规 · 攻击 · 间隔', 'CH0339_Normal_Attack_Delay', '战斗'),
        ('original_normal_attack_end', '常规 · 攻击 · 结束', 'CH0339_Normal_Attack_End', '战斗'),
        ('original_kneel_idle', '蹲姿 · 待机', 'CH0339_Kneel_Idle', '战斗'),
        ('original_kneel_reload', '蹲姿 · 换弹', 'CH0339_Kneel_Reload', '战斗'),
        ('original_kneel_attack_start', '蹲姿 · 攻击 · 开始', 'CH0339_Kneel_Attack_Start', '战斗'),
        ('original_kneel_attack_ing', '蹲姿 · 攻击 · 持续', 'CH0339_Kneel_Attack_Ing', '战斗'),
        ('original_kneel_attack_delay', '蹲姿 · 攻击 · 间隔', 'CH0339_Kneel_Attack_Delay', '战斗'),
        ('original_kneel_attack_end', '蹲姿 · 攻击 · 结束', 'CH0339_Kneel_Attack_End', '战斗'),
        ('original_vital_panic', '状态 · 恐慌', 'CH0339_Vital_Panic', '战斗'),
        ('original_vital_dying_ing', '状态 · 濒死 · 持续', 'CH0339_Vital_Dying_Ing', '战斗'),
        ('original_vital_death', '状态 · 倒下', 'CH0339_Vital_Death', '战斗'),
        ('original_vital_retreat', '状态 · 撤退', 'CH0339_Vital_Retreat', '战斗'),
        ('original_public01', '普通技能', 'CH0339_Public01', '技能'),
        ('original_exs', 'EX 技能', 'CH0339_Exs', '技能'),
        ('cutin_1', '技能演出 · 1', 'CH0339_Exs_Cutin_01', '技能'),
        ('cutin_2', '技能演出 · 2', 'CH0339_Exs_Cutin_02', '技能'),
    ]
    urara_actions = [
        ('idle', '待机', 'CH0340_Cafe_Idle', '常用'),
        ('interact', '咖啡厅互动', 'CH0340_Cafe_Reaction', '常用'),
        ('walk', '原地走路', 'CH0340_Cafe_Walk', '常用'),
        ('pickup', '编队提起', 'CH0340_Formation_Pickup', '常用'),
        ('formation_idle', '编队待机', 'CH0340_Formation_Idle', '编队与胜利'),
        ('tactical_start', '战斗开始', 'CH0340_Tactical_Start', '编队与胜利'),
        ('tactical_start_random', '战斗开始 · 随机', 'CH0340_Tactical_Start_Random', '编队与胜利'),
        ('original_ex01', 'EX 技能', 'CH0340_Ex01', '技能'),
        ('cutin_1', '技能演出 · 1', 'CH0340_Exs_Cutin_01', '技能'),
        ('cutin_2', '技能演出 · 2', 'CH0340_Exs_Cutin_02', '技能'),
    ]
    asuka_actions = [
        ('idle', '待机', 'CH0338_Enemy_Normal_Idle', '常用'),
        ('interact', '登场动作', 'CH0338_Enemy_Appear_01', '常用'),
        ('walk', '移动', 'CH0338_Enemy_Move_Ing', '常用'),
        ('reload', '换弹', 'CH0338_Enemy_Normal_Reload', '常用'),
        ('original_battle_ready', '备战姿态', 'CH0338_Enemy_BattleReady', '编队与胜利'),
        ('original_move_end_normal', '移动 · 结束 · 常规', 'CH0338_Enemy_Move_End_Normal', '移动'),
        ('original_normal_attack_start', '常规 · 攻击 · 开始', 'CH0338_Enemy_Normal_Attack_Start', '战斗'),
        ('original_normal_attack_ing', '常规 · 攻击 · 持续', 'CH0338_Enemy_Normal_Attack_Ing', '战斗'),
        ('original_normal_attack_delay', '常规 · 攻击 · 间隔', 'CH0338_Enemy_Normal_Attack_Delay', '战斗'),
        ('original_normal_attack_end', '常规 · 攻击 · 结束', 'CH0338_Enemy_Normal_Attack_End', '战斗'),
        ('original_vital_panic', '状态 · 恐慌', 'CH0338_Enemy_Vital_Panic', '战斗'),
        ('original_vital_death', '状态 · 倒下', 'CH0338_Enemy_Vital_Death', '战斗'),
        ('original_ex01', 'EX 技能 · 1', 'CH0338_Enemy_Ex01', '技能'),
        ('original_ex02', 'EX 技能 · 2', 'CH0338_Enemy_Ex02', '技能'),
    ]

    specs = {
        'manami': ['CH0339', '玛娜美 · 原版'],
        'urara': ['CH0340', '乌拉拉 · 原版'],
        'asuka': ['CH0338_Enemy', '明日香 · 原版'],
    }
    action_maps = {'manami': manami_actions, 'urara': urara_actions, 'asuka': asuka_actions}
    profiles = {
        cid: {
            'exportDirectory': 'r98',
            'actions': [[aid, label, clip] for aid, label, clip, _ in acts],
        }
        for cid, acts in action_maps.items()
    }
    specs_path = write_json(R98 / 'r98-roster.json', specs)
    profiles_path = write_json(R98 / 'r98-roster-profiles.json', profiles)

    os.environ.update(
        BA_ROSTER_SPECS=specs_path,
        BA_ROSTER_PROFILES=profiles_path,
        BA_CHARACTER_OUTPUT=str(char_out),
        BA_HALO_REPORT=str(R98 / 'r98-halo.json'),
        BA_SOURCE_DIRS=json.dumps([str(SEL)]),
    )

    for cid in ('manami', 'urara', 'asuka'):
        print(f'=== Preparing character: {cid} ===', flush=True)
        sys.argv = ['prepare-roster.py', cid]
        runpy.run_path(str(ROOT / 'scripts/prepare-roster.py'), init_globals={'source_environment': env})

    print('=== Preserving halo follow parameters ===', flush=True)
    sys.argv = ['prepare-halo-follow.py']
    runpy.run_path(str(ROOT / 'scripts/prepare-halo-follow.py'), init_globals={'source_environment': env})

    cat_lookup = {cid: {aid: (cat, clip) for aid, _, clip, cat in acts} for cid, acts in action_maps.items()}
    donors = {
        'manami': ['CH0339_Formation_Idle', 'CH0339_Normal_Reload', 'CH0339_Cafe_Reaction'],
        'urara': ['CH0340_Formation_Idle', 'CH0340_Cafe_Reaction', 'CH0340_Tactical_Start'],
        'asuka': ['CH0338_Enemy_Normal_Reload', 'CH0338_Enemy_BattleReady', 'CH0338_Enemy_Appear_01'],
    }
    for cid, (prefix, _) in specs.items():
        cdir = char_out / cid
        mpath = cdir / 'character.json'
        manifest = json.loads(mpath.read_text('utf8'))
        manifest['source'] = {
            'url': SOURCE_URL,
            'description': f'Official JP r98 {prefix} prefab, original near-field rig, textures and animation events.',
        }
        for act in manifest['actions']:
            cat, src_clip = cat_lookup[cid][act['id']]
            act['category'] = cat
            if act['id'].startswith('original_'):
                act['sourceName'] = src_clip
        write_json(mpath, manifest)
        # Compact model.glb and check blink
        mglb = cdir / 'model.glb'
        doc, data = load(mglb)
        save(mglb, doc, compact(doc, data))
        ensure_official_blink(cdir, donors[cid])

    return char_out


def stage_standalone_furniture(env, bundles):
    import_mod = SourceFileLoader('import_cafe_catalog', str(ROOT / 'scripts/import-cafe-catalog.py')).load_module()
    idle_mod = SourceFileLoader('attach_coverage_idle', str(ROOT / 'scripts/attach-coverage-idle.py')).load_module()

    furn_out = STAGE / 'furniture'
    models_out = furn_out / 'models'
    models_out.mkdir(parents=True, exist_ok=True)

    # Read SchaleDB names for official items
    fcn = json.loads((ASSETS / 'latest/furniture-cn.json').read_text('utf8'))
    items_spec = [
        {
            'id': 'f211322', 'numId': '211322', 'icon': 'my_event098_allinonearcade',
            'name': '多功能游戏机', 'jpName': fcn.get('211322', {}).get('Name', 'マルチゲーム機'),
            'category': 'Decorations', 'subCategory': 'HomeAppliance', 'subCategoryLabel': '家电',
            'hasIdle': False,
        },
        {
            'id': 'f211323', 'numId': '211323', 'icon': 'my_event098_fancychair',
            'name': '评议会长专用椅', 'jpName': fcn.get('211323', {}).get('Name', '評議会長専用椅子'),
            'category': 'Furnitures', 'subCategory': 'Chair', 'subCategoryLabel': '椅子',
            'hasIdle': True,
        },
        {
            'id': 'f211324', 'numId': '211324', 'icon': 'my_event098_flowertable',
            'name': '实木花台', 'jpName': fcn.get('211324', {}).get('Name', '無垢材の花台'),
            'category': 'Furnitures', 'subCategory': 'Table', 'subCategoryLabel': '桌子',
            'hasIdle': True,
        },
        {
            'id': 'fevent098_blanketset', 'numId': 'event098_blanketset', 'icon': 'my_event098_blanketset',
            'name': '晒被架与拍被套装', 'jpName': 'my_event098_blanketset',
            'category': 'Furnitures', 'subCategory': 'Prop', 'subCategoryLabel': '摆件',
            'hasIdle': True,
        },
    ]

    catalog_entries = []
    for spec in items_spec:
        icon = spec['icon']
        print(f'=== Exporting standalone furniture: {spec["id"]} ({icon}) ===', flush=True)
        # Find concrete prefab root inside cafe-_mxload-prefabs-2026-10-29_*
        go = None
        for obj in env.objects:
            if obj.type.name == 'GameObject':
                v = obj.read()
                if v.m_Name == icon:
                    bn = pathlib.Path(obj.assets_file.parent.name).name.lower()
                    if bn.startswith('cafe-_mxload-prefabs-'):
                        tr = next((c.component.read() for c in v.m_Component if c.component.deref().type.name == 'Transform'), None)
                        if tr is not None and not tr.m_Father.m_PathID:
                            go = v
                            break
        if go is None:
            raise RuntimeError(f'Prefab not found for {icon}')

        # Find animated renderers from Object_Idle if present
        animated = set()
        if spec['hasIdle']:
            director = get_director(env, icon)
            idle_tracks = [t for t in tracks_of(director, env, bundles) if t['parents'] and t['parents'][0] == 'Object_Idle']
            for tr in idle_tracks:
                if tr.get('binding'):
                    animated.add(tr['binding'])
        else:
            idle_tracks = []

        exporter = import_mod.PrefabExport(env, bundles, animated_renderers=animated)
        out_glb = models_out / f'{spec["id"]}.glb'
        row = {'id': spec['numId'], 'icon': icon, 'prefab': icon}
        exporter.export(go, row, out_glb)
        # Fix BA_furniture id cleanly (in case numId is 'event098_blanketset')
        doc, data = load(out_glb)
        doc['scenes'][0]['extras']['BA_furniture']['id'] = spec['id']

        duration = 1.0
        if spec['hasIdle'] and idle_tracks:
            raw_glbs = [p for p in EXPORTED.rglob(icon + '*.glb') if re.fullmatch(re.escape(icon) + r'(?:_\d+)?', p.stem) and p.stat().st_size >= 20]
            if raw_glbs:
                raw_doc, raw_bin = max((load(p) for p in raw_glbs), key=lambda pair: len(pair[0].get('animations', [])))
                idle_ch, omitted = idle_mod.copy_idle(doc, data, raw_doc, raw_bin, idle_tracks)
                print(f'  Attached Object_Idle: {idle_ch} channels, omitted={omitted}')
                if idle_ch:
                    duration = round(max(c['duration'] for t in idle_tracks for c in t['clips']), 4)
                    doc['scenes'][0]['extras']['BA_furniture']['duration'] = duration
        save(out_glb, doc, compact(doc, data))
        catalog_entries.append({
            'id': spec['id'],
            'name': spec['name'],
            'category': spec['category'],
            'subCategory': spec['subCategory'],
            'subCategoryLabel': spec['subCategoryLabel'],
            'model': f'{spec["id"]}.glb',
            'clip': 'idle',
            'duration': duration,
            'yaw': 2.356194490192345,
            'sourceTimeline': icon,
        })
    write_json(furn_out / 'catalog.json', catalog_entries)
    return furn_out, catalog_entries


def attach_interaction_effects(path: pathlib.Path, plan, env, bundles):
    doc, data = load(path)
    clip = doc['animations'][0]['name']
    director = get_director(env, plan['icon'])
    errors = []

    def read(ref):
        return bundles.resolve(env, ref)

    def pointer(owner, ref):
        return read(PPtr(**ref, assetsfile=owner.assets_file)).object_reader

    fx_dir = STAGE / 'fx-textures'
    fx_dir.mkdir(parents=True, exist_ok=True)
    source = EffectSource(fx_dir, read, pointer, errors)
    parents = {child: i for i, node in enumerate(doc['nodes']) for child in node.get('children', [])}

    def node_path(index, strip_suffix=False):
        name = re.sub(r'^furniture_\d+_', '', doc['nodes'][index]['name'])
        if strip_suffix:
            name = re.sub(r'_\d+$', '', name)
        return (*node_path(parents[index], strip_suffix), name) if index in parents else (name,)

    def go_path(go):
        transform = next(c.component.read() for c in go.m_Component if c.component.deref().type.name == 'Transform')
        return (*go_path(read(read(transform.m_Father).m_GameObject)), go.m_Name) if transform.m_Father.m_PathID else (go.m_Name,)

    report = {'particles': 0, 'omitted': [], 'controls': []}
    textures, meshes = {}, {}
    for track, anchor, go, control in effects_of(director, plan['group'], env, bundles):
        expected = go_path(anchor)
        matches = [i for i in range(len(doc['nodes'])) if node_path(i) == expected]
        if not matches:
            matches = [i for i in range(len(doc['nodes'])) if node_path(i, True) == expected]
        if len(matches) > 1:
            matches = [matches[0]]
        if len(matches) != 1:
            errors.append({'effect': go.m_Name, 'reason': f'Unresolved source anchor {expected}'})
            continue
        attach_effect(doc, data, fx_dir, source.visit(go), matches[0], clip, control,
                      texture_cache=textures, mesh_cache=meshes, entry=report)
        report['controls'].append({'name': go.m_Name, 'anchor': '/'.join(expected), **control})
    report['omitted'].extend(errors)
    save(path, doc, compact(doc, data))
    return report


def stage_interactive_furniture(env, bundles, char_out: pathlib.Path):
    print('=== Preparing interactive furniture timelines ===', flush=True)
    chair_tracks = tracks_of(get_director(env, 'my_event098_fancychair'), env, bundles)
    table_tracks = tracks_of(get_director(env, 'my_event098_flowertable'), env, bundles)

    manami_st = next(t for t in chair_tracks if t['name'] == '10154')
    urara_st = next(t for t in table_tracks if t['name'] == '20064')

    plans = [
        {
            'character': 'manami',
            'icon': 'my_event098_fancychair',
            'furnitureId': 211323,
            'name': '评议会长专用椅',
            'root': 'CH0339',
            'participants': ['10154'],
            'group': manami_st['parents'][0],
            'studentTrack': manami_st,
            'furnitureTracks': [t for t in chair_tracks if t['parents'] == manami_st['parents'] and t['binding']],
        },
        {
            'character': 'urara',
            'icon': 'my_event098_flowertable',
            'furnitureId': 211324,
            'name': '实木花台',
            'root': 'CH0340',
            'participants': ['20064'],
            'group': urara_st['parents'][0],
            'studentTrack': urara_st,
            'furnitureTracks': [t for t in table_tracks if t['parents'] == urara_st['parents'] and t['binding']],
        },
    ]

    report_path = R98 / 'r98-interaction-report.json'
    os.environ.update(
        BA_FURNITURE_PROFILES=write_json(R98 / 'r98-interaction-profiles.json', plans),
        BA_FURNITURE_APPEND='1',
        BA_FURNITURE_EXPORT=str(EXPORTED),
        BA_FURNITURE_REPORT=str(report_path),
        BA_CHARACTER_OUTPUT=str(char_out),
    )
    sys.argv = ['prepare-furniture.py']
    runpy.run_path(str(ROOT / 'scripts/prepare-furniture.py'), init_globals={'source_environment': env})
    report = json.loads(report_path.read_text('utf8'))
    print('Interaction report:', json.dumps(report, ensure_ascii=False, indent=2))
    if len(report) != 2 or any(r['status'] != 'ready' for r in report):
        raise RuntimeError(f'Unresolved furniture timelines: {report}')
    for record, plan in zip(report, plans):
        glb_out = char_out / record['character'] / record['model']
        fx_rep = attach_interaction_effects(glb_out, plan, env, bundles)
        record['effects'] = fx_rep
        print(f'  FX attached for {record["character"]}/{record["model"]}: particles={fx_rep["particles"]}, controls={len(fx_rep["controls"])}, omitted={fx_rep["omitted"]}')
        tl_bundles = sorted(SEL.glob(f'*{plan["icon"]}*timeline*.bundle'))
        if tl_bundles:
            doc, data = load(glb_out)
            hf = doc['scenes'][0].get('extras', {}).get('BA_halo_follow')
            if hf:
                track = extract_halo_override_track(tl_bundles[0], hf)
                if track:
                    hf['overrideTrack'] = track
                    save(glb_out, doc, data)
                    print(f'  Halo overrideTrack attached for {record["character"]}/{record["model"]}: {len(track["times"])} keys')
    write_json(report_path, report)


def extract_voices_and_audio(char_out: pathlib.Path):
    print('=== Extracting official JP voices & SFX ===', flush=True)
    voc_mod = SourceFileLoader('fetch_voc_jp', str(ROOT / 'scripts/fetch-voc-jp.py')).load_module()
    voice_out = ROOT / 'audio/voice'
    voice_out.mkdir(parents=True, exist_ok=True)
    audio_out = ROOT / 'audio'

    # 1. Extract VOC_JP zips for CH0339 (manami) and CH0340 (urara)
    char_buckets = {}
    for cid, zip_name in [('manami', 'JP_CH0339.zip'), ('urara', 'JP_CH0340.zip')]:
        zpath = R98 / 'voc_jp' / zip_name
        pwd = voc_mod.media_zip_pwd(zip_name)
        buckets = {}
        with zipfile.ZipFile(zpath) as zf:
            for member in sorted(zf.namelist()):
                base = os.path.basename(member)
                if not voc_mod.ACTION_VOICE_RE.search(base):
                    continue
                cat_key = voc_mod.classify_voice_clip(base)
                if not cat_key:
                    continue
                safe_name = base.lower()
                out_path = voice_out / safe_name
                if not out_path.exists() or out_path.stat().st_size == 0:
                    try:
                        raw = zf.read(member, pwd=pwd)
                    except RuntimeError:
                        raw = zf.read(member)
                    if raw[:4] != b'OggS':
                        continue
                    out_path.write_bytes(raw)
                buckets.setdefault(cat_key, []).append('voice/' + safe_name)
        for k in buckets:
            buckets[k] = sorted(set(buckets[k]))
        char_buckets[cid] = buckets
        print(f'  {cid} voice buckets: { {k: len(v) for k, v in buckets.items()} }')

    # 2. Extract any AudioClips from CH0339 / CH0340 audio bundles into audio/
    extracted_sfx = {}
    for cid, code in [('manami', 'ch0339'), ('urara', 'ch0340')]:
        audio_bundles = sorted(SEL.glob(f'*{code}*audio*.bundle'))
        sfx_names = []
        if audio_bundles:
            aenv = UnityPy.load(*map(str, audio_bundles))
            for obj in aenv.objects:
                if obj.type.name == 'AudioClip':
                    ac = obj.read()
                    for sample_name, wav_bytes in ac.samples.items():
                        stem = pathlib.Path(sample_name).stem
                        ogg_name = f'{stem}.ogg'
                        dst = audio_out / ogg_name
                        if not dst.exists() or dst.stat().st_size == 0:
                            proc = subprocess.run(
                                ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'wav', '-i', 'pipe:0',
                                 '-c:a', 'libvorbis', '-q:a', '5', str(dst)],
                                input=wav_bytes,
                                check=True,
                            )
                        sfx_names.append(ogg_name)
        extracted_sfx[cid] = sorted(set(sfx_names))
        print(f'  {cid} extracted SFX ({len(extracted_sfx[cid])}): {extracted_sfx[cid][:10]}')

    # 3. Wire clean audio schedules into character.json (matching existing build-audio-manifests.py conventions)
    def voice_entry(clips, t=0.1, vol=0.95):
        if not clips:
            return None
        e = {'time': t, 'clip': clips[0], 'volume': vol, 'category': 'voice'}
        if len(clips) > 1:
            e['variants'] = clips
        return e

    def sfx_exists(name):
        return (audio_out / name).exists()

    for cid in ('manami', 'urara', 'asuka'):
        mpath = char_out / cid / 'character.json'
        manifest = json.loads(mpath.read_text('utf8'))
        buckets = char_buckets.get(cid, {})
        sfx_list = extracted_sfx.get(cid, [])
        audio_map = {}

        def find_sfx(pattern):
            for s in sfx_list:
                if re.search(pattern, s, re.I):
                    return s
            return None

        for act in manifest['actions']:
            aid = act['id']
            entries = []
            if aid == 'interact':
                v = voice_entry(buckets.get('cafe_act') or buckets.get('cafe_monolog'), 0.1)
                if v:
                    entries.append(v)
            elif aid == 'pickup':
                v = voice_entry(buckets.get('formation_select') or buckets.get('formation_in'), 0.08)
                if v:
                    entries.append(v)
            elif aid in ('formation_idle', 'original_formation_idle', 'original_formation_idle_random'):
                v = voice_entry(buckets.get('formation_in'), 0.1)
                if v:
                    entries.append(v)
            elif aid in ('victory', 'original_victory_end'):
                v = voice_entry(buckets.get('battle_victory'), 0.1)
                if v:
                    entries.append(v)
            elif aid in ('tactical_start', 'tactical_start_random'):
                v = voice_entry(buckets.get('battle_tactical') or buckets.get('formation_in'), 0.1)
                if v:
                    entries.append(v)
            elif aid in ('reload', 'original_kneel_reload'):
                s = find_sfx(r'reload') or ('SFX_Common_SMG_Reload_01.ogg' if cid == 'manami' else 'SFX_Common_SG_Reload_Cart_01.ogg' if cid == 'asuka' else 'SFX_Common_AR_Reload_01.ogg')
                if s and sfx_exists(s):
                    entries.append({'time': 0.25, 'clip': s, 'volume': 0.7})
            elif aid in ('original_normal_attack_ing', 'original_kneel_attack_ing'):
                s = find_sfx(r'shot|attack|fire') or ('SFX_Common_SMG_01.ogg' if cid == 'manami' else 'SFX_Common_SG_01.ogg' if cid == 'asuka' else 'SFX_Common_AR_01.ogg')
                if s and sfx_exists(s):
                    entries.append({'time': 0.1, 'clip': s, 'volume': 0.7})
            elif aid in ('original_public01',):
                v = voice_entry(buckets.get('commonskill'), 0.1)
                if v:
                    entries.append(v)
                s = find_sfx(r'public')
                if s and sfx_exists(s):
                    entries.append({'time': 0.2, 'clip': s, 'volume': 0.7})
            elif aid in ('original_exs', 'original_ex01', 'original_ex02'):
                s = find_sfx(r'_ex(?:$|_|s|01)')
                if s and sfx_exists(s):
                    entries.append({'time': 0.08, 'clip': s, 'volume': 0.7})
                v = voice_entry(buckets.get('exskill'), 0.15)
                if v:
                    entries.append(v)
            elif aid in ('cutin_1', 'cutin_2'):
                v = voice_entry(buckets.get('exskill_level') or buckets.get('exskill'), 0.15)
                if v:
                    entries.append(v)
            elif aid in ('original_vital_death', 'original_vital_retreat'):
                v = voice_entry(buckets.get('battle_retire'), 0.1)
                if v:
                    entries.append(v)
            elif aid in ('original_move_ing', 'walk') and cid != 'asuka':
                pass
            if entries:
                audio_map[aid] = entries

        # Also wire Cafe voice on interactive furniture
        for furn in manifest.get('furniture', []):
            v = voice_entry(buckets.get('cafe_act') or buckets.get('cafe_monolog'), 0.5, 0.9)
            if v:
                furn['audio'] = [v]
            if furn['id'] == 'f211324_0':
                furn['yaw'] = -math.pi * 0.25

        if cid == 'asuka':
            manifest['yaw'] = -1.15
        if audio_map:
            manifest['audio'] = audio_map
            write_json(mpath, manifest)
            print(f'  {cid} audio entries: {len(audio_map)}')


def sanitize_exported_glbs():
    total = 0
    for glb_path in sorted(EXPORTED.rglob('*.glb')):
        if glb_path.stat().st_size < 28:
            continue
        doc, data = load(glb_path)
        n = sanitize_cubicspline_quat_tangents(doc, data)
        if n:
            save(glb_path, doc, data)
            total += n
            print(f'  Sanitized {n} bogus identity quat tangents in {glb_path.relative_to(EXPORTED)}')
    print(f'=== Sanitized {total} total bogus CUBICSPLINE quat tangents in exported r98 GLBs ===', flush=True)


def main():
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True, exist_ok=True)
    sanitize_exported_glbs()
    env, role_env, bundles = load_r98_envs()
    char_out = stage_characters(role_env)
    stage_standalone_furniture(env, bundles)
    stage_interactive_furniture(env, bundles, char_out)
    extract_voices_and_audio(char_out)
    print('\nALL R98 ASSETS STAGED SUCCESSFULLY!', flush=True)


if __name__ == '__main__':
    main()
