"""Export and append ALL missing official character animation clips (22+ characters'
Victory_Start_Interaction / Victory_End_Interaction + Hoshino/Hoshino Battle missing
Victory & Formation clips) directly via AssetRipperExporter.dll + official visibility
& mouth event attachment.
"""
import copy
import glob
import json
import os
import pathlib
import re
import subprocess
import sys
import UnityPy

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save, append_view, compact
from visibility import attach_visibility
from mouth_events import mouth_events
from renderer_event_layout import renderer_event_layout

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORK = ROOT / '.assets'
SEL = WORK / 'selected'
OUT_EXPORT = WORK / 'exported' / 'missing-actions-export'

# (code_lower, prefab_root, [target_character_ids], [clip_names])
TARGETS = [
    ('aris_original', 'Aris_Original', ['aris'], ['Aris_Original_Victory_Start_Interaction', 'Aris_Original_Victory_End_Interaction']),
    ('ch0070', 'CH0070', ['seia'], ['CH0070_Victory_Start_Interaction', 'CH0070_Victory_End_Interaction']),
    ('ch0201', 'CH0201', ['momoi_maid'], ['CH0201_Victory_Start_Interaction', 'CH0201_Victory_End_Interaction']),
    ('ch0202', 'CH0202', ['midori_maid'], ['CH0202_Victory_Start_Interaction', 'CH0202_Victory_End_Interaction']),
    ('ch0221', 'CH0221', ['natsu_band', 'natsu_band_relax'], ['CH0221_Victory_Start_Interaction', 'CH0221_Victory_End_Interaction']),
    ('ch0230', 'CH0230', ['hina_dress'], ['CH0230_Victory_Start_Interaction', 'CH0230_Victory_End_Interaction']),
    ('ch0242', 'CH0242', ['hikari'], ['CH0242_Victory_Start_Interaction', 'CH0242_Victory_End_Interaction']),
    ('ch0243', 'CH0243', ['nozomi'], ['CH0243_Victory_Start_Interaction', 'CH0243_Victory_End_Interaction']),
    ('ch0258_01', 'CH0258_01', ['hoshino_battle'], [
        'CH0258_01_Victory_End',
        'CH0258_01_Victory_Start_Random',
        'CH0258_01_Victory_End_Random',
        'CH0258_01_Formation_Idle',
        'CH0258_01_Formation_FormChange_Attacker',
    ]),
    ('ch0263', 'CH0263', ['shiroko_terror', 'shiroko_terror_story'], ['CH0263_Victory_Start_Interaction_01', 'CH0263_Victory_End_Interaction_01']),
    ('ch0273', 'CH0273', ['mari_idol'], ['CH0273_Victory_Start_Interaction', 'CH0273_Victory_End_Interaction']),
    ('ch0293', 'CH0293', ['nagisa_swimsuit'], ['CH0293_Victory_Start_Interaction']),
    ('ch0294', 'CH0294', ['mika_swimsuit'], ['CH0294_Victory_Start_Interaction', 'CH0294_Victory_End_Interaction']),
    ('ch0295', 'CH0295', ['seia_swimsuit'], ['CH0295_Victory_Start_Interaction', 'CH0295_Victory_End_Interaction']),
    ('ch0325', 'CH0325', ['suzumi_magical'], ['CH0325_Victory_Start_Interaction', 'CH0325_Victory_End_Interaction']),
    ('ch0326', 'CH0326', ['reisa_magical'], ['CH0326_Victory_Start_Interaction', 'CH0326_Victory_End_Interaction']),
    ('ch0333', 'CH0333', ['toki_battle', 'toki_battle_story'], ['CH0333_Victory_Start_Interaction', 'CH0333_Victory_End_Interaction']),
    ('ch0334', 'CH0334', ['aris_battle', 'aris_battle_carrier', 'aris_battle_light'], ['CH0334_Victory_Start_interaction', 'CH0334_Victory_End_interaction']),
    ('ch0335', 'CH0335', ['kei', 'kei_carrier', 'kei_combat_story', 'kei_story'], [
        'CH0335_Victory_Start_interaction_01',
        'CH0335_Victory_End_interaction_01',
        'CH0335_Victory_Start_Interaction_02',
        'CH0335_Victory_End_Interaction_02',
    ]),
    ('ch0379', 'CH0379', ['hifumi_racing'], ['CH0379_Victory_Start_Interaction', 'CH0379_Victory_End_Interaction']),
    ('ch0380', 'CH0380', ['azusa_racing'], ['CH0380_Victory_Start_Interaction', 'CH0380_Victory_End_Interaction']),
    ('hoshino_original', 'Hoshino_Original', ['hoshino'], ['Hoshino_Original_Victory_End']),
    ('kirara_original', 'Kirara_Original', ['kirara'], ['Kirara_Original_Victory_Start_Interaction', 'Kirara_Original_Victory_End_Interaction']),
    ('shiroko_original', 'Shiroko_Original', ['shiroko'], ['Shiroko_Original_Victory_Start_Interaction_01', 'Shiroko_Original_Victory_End_Interaction_01']),
]


def build_and_run_exporter():
    inputs = {}
    bindings = {}
    for code, root_name, cids, clips in TARGETS:
        bindings[root_name] = clips
        base_code = code.split('_')[0] if code.startswith('ch0258') else code
        # Add prefab bundle as target=True
        for p in sorted(SEL.glob(f'character-{code}-_mxload-prefabs-*.bundle')):
            inputs[p.name] = {'path': str(p), 'node_id': p.name, 'target': True}
        # Add animationclips & asset dependency bundles as target=False
        for pat in [
            f'character-{code}-_mxload-animationclips-*.bundle',
            f'character-{base_code}-_mxload-animationclips-*.bundle',
            f'assets-_mx-characters-{code}-*.bundle',
            f'assets-_mx-characters-{base_code}-*.bundle',
        ]:
            for p in sorted(SEL.glob(pat)):
                if 'audio' in p.name.lower():
                    continue
                if p.name not in inputs:
                    inputs[p.name] = {'path': str(p), 'node_id': p.name, 'target': False}
    # Add common shaders/builtin assets if present
    for pat in ['MX_unitybuiltin*.bundle', 'assets-_mx-characters-_mxcommon-*.bundle']:
        for p in sorted(SEL.glob(pat)):
            if p.name not in inputs:
                inputs[p.name] = {'path': str(p), 'node_id': p.name, 'target': False}

    OUT_EXPORT.mkdir(parents=True, exist_ok=True)
    req_path = WORK / 'missing-actions-request.json'
    res_path = WORK / 'missing-actions-result.json'
    bind_path = WORK / 'missing-actions-bindings.json'
    log_path = WORK / 'missing-actions-export.log'

    req = {
        'schema_version': 0,
        'operation': 'export_primary_content',
        'inputs': list(inputs.values()),
        'output_directory': str(OUT_EXPORT),
        'concurrency': 4,
    }
    req_path.write_text(json.dumps(req, indent=2), encoding='utf8')
    bind_path.write_text(json.dumps(bindings, indent=2), encoding='utf8')

    print(f'Running AssetRipperExporter on {len(inputs)} bundles ({len(bindings)} characters)...')
    env = {**os.environ, 'BA_FURNITURE_BINDINGS': str(bind_path)}
    with log_path.open('w', encoding='utf8') as log:
        r = subprocess.run(
            [str(ROOT / '.cache/dotnet/dotnet.exe'), str(WORK / 'euler-exporter/AssetRipperExporter.dll'), str(req_path), str(res_path)],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    print('AssetRipperExporter exit code:', r.returncode)
    if r.returncode != 0:
        print(log_path.read_text(encoding='utf8')[-2000:])
        sys.exit(r.returncode)


def renderer_names(go):
    result = []
    for c in go.m_Component:
        val = c.component.read()
        kind = val.object_reader.type.name
        if kind in ('SkinnedMeshRenderer', 'MeshRenderer'):
            result.append(go.m_Name)
        if kind == 'Transform':
            for ch in val.m_Children:
                result.extend(renderer_names(ch.read().m_GameObject.read()))
    return result


def get_prefab_renderer_layout(code, root_name):
    pbs = sorted(SEL.glob(f'character-{code}-_mxload-prefabs-*.bundle'))
    if not pbs:
        return []
    env = UnityPy.load(*map(str, pbs))
    for obj in env.objects:
        if obj.type.name == 'GameObject':
            go = obj.read()
            if go.m_Name == root_name:
                tr = next((c.component.read() for c in go.m_Component if c.component.deref().type.name == 'Transform'), None)
                if tr and not tr.m_Father.m_PathID:
                    return renderer_names(go)
    return []


def describe_clip(name, root_name):
    suffix = name
    for pref in [root_name + '_', root_name.split('_')[0] + '_']:
        if suffix.startswith(pref):
            suffix = suffix[len(pref):]
            break
    for marker in ['Cafe_', 'Formation_', 'Victory_', 'Normal_', 'Kneel_', 'Stand_', 'Move_', 'Vital_', 'Exs', 'Public', 'Rearrange_', 'TSS_']:
        if marker in suffix:
            suffix = suffix[suffix.index(marker):]
            break
    lower = suffix.lower()
    category = '技能' if re.search('exs|public|skill', lower) else '编队与胜利' if re.search('formation|victory|rearrange', lower) else '移动' if re.search('move|walk|run', lower) else '剧情' if re.search('cafe|interaction|field|scenario', lower) else '战斗'
    words = {
        'Cafe': '咖啡厅', 'Formation': '编队', 'Victory': '胜利', 'Normal': '常规',
        'Kneel': '蹲姿', 'Stand': '掩体站姿', 'Move': '移动', 'Vital': '状态',
        'Exs': 'EX 技能', 'Public': '普通技能', 'Rearrange': '重新编队', 'Idle': '待机',
        'Pickup': '提起', 'Reaction': '互动', 'Interaction': '互动', 'interaction': '互动',
        'FormChange': '切换形态', 'Attacker': '攻击形态', 'Random': '随机',
        'Start': '开始', 'End': '结束', 'Ing': '持续', 'ing': '持续', '01': '01', '02': '02',
    }
    label = ' · '.join(words.get(w, w) for w in suffix.split('_'))
    return suffix, category, label


def append_clips():
    # Index exported GLBs by stem
    exported = {}
    for p in OUT_EXPORT.rglob('*.glb'):
        if '/cafe/' in str(p).lower().replace('\\', '/') or '/echelon/' in str(p).lower().replace('\\', '/') or '/strategy/' in str(p).lower().replace('\\', '/'):
            continue
        exported[p.stem] = p

    total_added = 0
    skipped = []
    for code, root_name, cids, wanted_clips in TARGETS:
        src_glb = exported.get(root_name)
        if not src_glb:
            print(f'[WARN] Exported GLB not found for {root_name}')
            continue
        raw, data = load(src_glb)
        meta_by_track = {c['track']: c for c in raw['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])}
        wanted_lower = {w.lower() for w in wanted_clips}
        raw_layout = get_prefab_renderer_layout(code, root_name)

        for cid in cids:
            char_dir = ROOT / 'characters' / cid
            manifest_path = char_dir / 'character.json'
            glb_path = char_dir / 'model.glb'
            if not manifest_path.exists() or not glb_path.exists():
                continue
            manifest = json.loads(manifest_path.read_text(encoding='utf8'))
            doc, binary = load(glb_path)
            extras = doc['scenes'][0].setdefault('extras', {})
            existing_bases = {a['clip'].split('--')[0].lower() for a in manifest['actions']}
            existing_bases |= {(a.get('sourceName') or '').lower() for a in manifest['actions']}

            same_layout = len(raw['nodes']) == len(doc['nodes']) and all(
                a.get('name') == b.get('name') and a.get('children') == b.get('children')
                for a, b in zip(raw['nodes'], doc['nodes'])
            )
            names = {}
            for i, n in enumerate(doc['nodes']):
                names.setdefault(n.get('name', ''), []).append(i)
            layout = renderer_event_layout(cid, list(raw_layout))

            acc_map = {}
            view_map = {}

            def copy_accessor(old):
                if old in acc_map:
                    return acc_map[old]
                acc = copy.deepcopy(raw['accessors'][old])
                v = acc['bufferView']
                if v not in view_map:
                    view = raw['bufferViews'][v]
                    start = view.get('byteOffset', 0)
                    view_map[v] = append_view(doc, binary, data[start:start + view['byteLength']], view.get('target'))
                    if 'byteStride' in view:
                        doc['bufferViews'][view_map[v]]['byteStride'] = view['byteStride']
                acc['bufferView'] = view_map[v]
                acc_map[old] = len(doc['accessors'])
                doc['accessors'].append(acc)
                return acc_map[old]

            added_here = []
            for anim in raw.get('animations', []):
                clip = meta_by_track.get(anim['name'])
                clip_name = clip['name'] if clip else anim['name'].split('--')[0]
                if clip_name.lower() not in wanted_lower:
                    continue
                if clip_name.lower() in existing_bases:
                    continue
                if not clip:
                    skipped.append((cid, clip_name, 'no metadata'))
                    continue

                # Map channels (allow skipping non-critical prop/weapon nodes absent on light/story variants if body rig matches!)
                channels = []
                dropped_nodes = []
                for ch in anim['channels']:
                    c = copy.deepcopy(ch)
                    node = c['target'].get('node')
                    if node is None:
                        continue
                    nname = raw['nodes'][node].get('name', '')
                    matches = [node] if same_layout else names.get(nname, [])
                    if len(matches) > 1:
                        matches = [
                            i for i in matches
                            if ('mesh' in raw['nodes'][node]) == ('mesh' in doc['nodes'][i])
                            and ('skin' in raw['nodes'][node]) == ('skin' in doc['nodes'][i])
                        ]
                    if len(matches) != 1:
                        dropped_nodes.append(nname)
                        continue
                    c['target']['node'] = matches[0]
                    channels.append(c)

                if len(channels) < 10:
                    skipped.append((cid, clip_name, f'too few channels ({len(channels)}), dropped={dropped_nodes[:5]}'))
                    continue

                # Visibility events: filter out renderer events pointing to missing indices on variant rigs
                safe_clip = copy.deepcopy(clip)
                ignored = []
                for ev in safe_clip.get('events', []):
                    if ev.get('function') in ('AniEvt_EnableChildRenderer', 'AniEvt_DisableChildRenderer'):
                        idx = ev.get('int', -1)
                        if idx < 0 or idx >= len(layout) or not layout[idx] or layout[idx] not in names:
                            ignored.append({'clip': clip_name, 'index': idx, 'function': ev['function'], 'time': ev['time']})
                trial = {'nodes': doc['nodes'], 'scenes': [{'extras': {'BAAD_unity_animation': {'clips': [safe_clip]}}}]}
                try:
                    attach_visibility(trial, layout, ignored_events=ignored)
                except Exception as err:
                    # Fallback: ignore all renderer events for this clip if variant rig lacks them
                    ignored = [
                        {'clip': clip_name, 'index': ev.get('int', -1), 'function': ev['function'], 'time': ev['time']}
                        for ev in safe_clip.get('events', [])
                        if ev.get('function') in ('AniEvt_EnableChildRenderer', 'AniEvt_DisableChildRenderer')
                    ]
                    trial = {'nodes': doc['nodes'], 'scenes': [{'extras': {'BAAD_unity_animation': {'clips': [safe_clip]}}}]}
                    attach_visibility(trial, layout, ignored_events=ignored)

                res_anim = copy.deepcopy(anim)
                res_anim['channels'] = channels
                for sp in res_anim['samplers']:
                    sp['input'] = copy_accessor(sp['input'])
                    sp['output'] = copy_accessor(sp['output'])
                # Drop unused samplers if any channels were skipped
                used_samplers = sorted({c['sampler'] for c in res_anim['channels']})
                remap_s = {old: new for new, old in enumerate(used_samplers)}
                res_anim['samplers'] = [res_anim['samplers'][i] for i in used_samplers]
                for c in res_anim['channels']:
                    c['sampler'] = remap_s[c['sampler']]

                doc['animations'].append(res_anim)
                extras.setdefault('BAAD_unity_animation', {'clips': []})['clips'].append(copy.deepcopy(safe_clip))
                extras.setdefault('BA_pet_visibility', {'defaults': {}, 'clips': {}})['clips'][safe_clip['track']] = (
                    trial['scenes'][0]['extras']['BA_pet_visibility']['clips'][safe_clip['track']]
                )

                suffix, category, label = describe_clip(clip_name, root_name)
                action_id = 'original_' + re.sub('[^a-z0-9]+', '_', suffix.lower()).strip('_')
                if any(a['id'] == action_id for a in manifest['actions']):
                    action_id += '_' + str(len(manifest['actions']))
                manifest['actions'].append({
                    'id': action_id,
                    'label': label,
                    'clip': safe_clip['track'],
                    'sourceName': clip_name,
                    'category': category,
                })
                if manifest.get('mouth'):
                    manifest['mouth']['events'][safe_clip['track']] = mouth_events(safe_clip, manifest['mouth']['defaultTile'])
                existing_bases.add(clip_name.lower())
                added_here.append((action_id, clip_name, len(channels), len(dropped_nodes)))

            if added_here:
                save(glb_path, doc, compact(doc, binary))
                manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
                total_added += len(added_here)
                print(f'  + {cid:24s}: added {len(added_here)} clips -> {[x[1] for x in added_here]}')

    print(f'\nDONE! Total clips added across characters: {total_added}')
    if skipped:
        print(f'Skipped ({len(skipped)}):')
        for s in skipped:
            print(' ', s)


if __name__ == '__main__':
    if '--skip-export' not in sys.argv:
        build_and_run_exporter()
    append_clips()
