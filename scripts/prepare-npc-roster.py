"""Adapt concrete NPC prefabs and preserve their playable original actions."""
import argparse
import copy
import json
import pathlib
import re
from collections import defaultdict
from importlib.machinery import SourceFileLoader

import UnityPy

from coverage_source import BASE, ROOT, SOURCE, CachedBundles
from glb import append_accessor, append_view, compact, load, save


STAGE = SOURCE / 'npc-import'
SD_MODELS = frozenset(json.loads((ROOT / 'scripts/npc-sd-models.json').read_text('utf8')))
IDENTITIES = json.loads((ROOT / 'src/npc-identities.json').read_text('utf8'))
PrefabExport = SourceFileLoader('cafe_catalog_export', str(ROOT / 'scripts/import-cafe-catalog.py')).load_module().PrefabExport
NAMES = {
    'arona': '阿洛娜', 'beatrice_gematria': '贝阿朵莉切', 'binah_original': '比纳',
    'binah_colour': '比纳 · 色彩', 'chesed_original': '切赛德', 'chesed_colour': '切赛德 · 色彩',
    'hieronymus_original': '希罗尼穆斯', 'hieronymus_colour': '希罗尼穆斯 · 色彩',
    'hod_original': '霍德', 'hod_colour': '霍德 · 色彩', 'goz_original': '戈兹',
    'shiro_original': '白', 'kuro_original': '黑', 'perorozilla_original': '佩洛洛斯拉',
    'npc_erika_original_nonweapon': '惠里香 · 剧情', 'cherinoroyalguard': '切里诺的卫兵',
    'police_valkyrie_ar': '瓦尔基里警员 · 步枪', 'police_valkyrie_sr': '瓦尔基里警员 · 狙击枪',
    'ch0172_enemy': '妮可 · 敌方', 'ch0173_enemy': '胡桃（FOX） · 敌方', 'ch0174_enemy': '音葵 · 敌方',
}
EXTRA_LABELS = {
    'Appear': '登场', 'Attack': '攻击', 'BattleReady': '战斗准备', 'Blink': '眨眼', 'Death': '倒下',
    'End': '结束', 'Exs': '技能', 'Groggy': '虚弱', 'Idle': '待机', 'Ing': '持续', 'Intro': '登场',
    'Jump': '跳跃', 'Kneel': '蹲姿', 'Move': '移动', 'Normal': '常规', 'Panic': '惊慌', 'Pickup': '提起',
    'Reaction': '回应', 'Reload': '换弹', 'Retreat': '撤退', 'Sleep': '睡眠', 'Smile': '微笑',
    'Start': '开始', 'Talking': '说话', 'Vital': '状态', 'Walk': '步行',
}


def read_root(env, target):
    for obj in env.objects:
        if obj.type.name != 'AssetBundle':
            continue
        for path, entry in obj.read().m_Container:
            if path == target['prefab']:
                return entry.asset.read()
    raise ValueError(f'Missing NPC prefab {target["prefab"]}')


def exported_model(target):
    root = pathlib.Path(target['export'])
    pattern = re.compile(re.escape(target.get('animationRoot', target['name'])) + r'(?:_\d+)?', re.I)
    candidates = [load(p) for p in root.rglob('*.glb') if pattern.fullmatch(p.stem) and p.stat().st_size >= 20]
    if not candidates:
        return {'nodes': [], 'animations': [], 'scenes': [{}]}, bytearray()
    return max(candidates, key=lambda item: (len(item[0].get('animations', [])), len(item[0].get('meshes', []))))


def node_paths(doc):
    parents = {child: i for i, n in enumerate(doc['nodes']) for child in n.get('children', [])}
    paths = []
    for index in range(len(doc['nodes'])):
        names = []
        while True:
            names.append(doc['nodes'][index]['name'])
            if index not in parents:
                break
            index = parents[index]
        paths.append(tuple(reversed(names)))
    return paths


def matched_nodes(target, source):
    paths = node_paths(target)
    indexed = defaultdict(list)
    for i, path in enumerate(paths):
        indexed[path[-1]].append(i)
    mapped = {}
    for i, path in enumerate(node_paths(source)):
        choices = indexed[path[-1]]
        if len(choices) != 1:
            exact = [j for j in choices if paths[j] == path]
            if not exact and re.search(r'_\d+$', path[-1]):
                name = re.sub(r'_\d+$', '', path[-1])
                exact = [j for j in indexed[name] if paths[j][:-1] == path[:-1]]
            choices = exact
        if len(choices) == 1:
            mapped[i] = choices[0]
    return mapped


def bind_animations(exporter, source, raw, metadata):
    doc, buffer = exporter.doc, exporter.data
    mapping = matched_nodes(doc, source)
    views, accessors = {}, {}

    def accessor(old):
        if old not in accessors:
            acc = copy.deepcopy(source['accessors'][old])
            original = acc['bufferView']
            if original not in views:
                view = source['bufferViews'][original]
                start = view.get('byteOffset', 0)
                index = append_view(doc, buffer, raw[start:start + view['byteLength']], view.get('target'))
                if view.get('byteStride'):
                    doc['bufferViews'][index]['byteStride'] = view['byteStride']
                views[original] = index
            acc['bufferView'] = views[original]
            accs = doc.setdefault('accessors', [])
            accessors[old] = len(accs)
            accs.append(acc)
        return accessors[old]

    bound = {}
    for animation in source.get('animations', []):
        clip = metadata.get(animation['name'])
        if not clip:
            continue
        channels = []
        ignored = []
        for channel in animation['channels']:
            src = channel['target']
            node = mapping.get(src['node'])
            if node is None or src['path'] == 'weights':
                ignored.append(source['nodes'][src['node']]['name'] + ':' + src['path'])
            else:
                channels.append((channel['sampler'], {**src, 'node': node}))
        if not channels:
            continue
        name = clip['name']
        if name in bound and len(bound[name][0]['channels']) >= len(channels):
            continue
        result = {'name': animation['name'], 'channels': [], 'samplers': []}
        for index, target in channels:
            sampler = animation['samplers'][index]
            result['channels'].append({'sampler': len(result['samplers']), 'target': target})
            result['samplers'].append({**sampler, 'input': accessor(sampler['input']), 'output': accessor(sampler['output'])})
        bound[name] = (result, clip, ignored)
    return bound


def visible_tracks(exporter, bound):
    doc = exporter.doc
    paths = node_paths(doc)
    matched = defaultdict(list)
    for i, path in enumerate(paths):
        matched[path[-1]].append((i, path))
    result = {}
    for animation, clip, _ in bound.values():
        tracks = {}
        for curve in clip.get('unity_curves', []):
            if curve['attribute'] not in ('m_IsActive', 'm_Enabled'):
                continue
            path = tuple(curve['path'].split('/'))
            targets = [i for i, p in matched[path[-1]] if p[-len(path):] == path]
            if len(targets) == 1:
                tracks[targets[0]] = [[t, v >= .5] for t, v, *_ in curve['keys']]
        result[animation['name']] = [{'node': node, 'keys': keys} for node, keys in tracks.items() if keys]
    return {'defaults': {str(i): value for i, value in exporter.visibility.items()}, 'clips': result}


def authored_actions(bound, source_name):
    idle = next((name for text in (r'_normal_idle$', r'_cacha_02_idle$', r'_idle(?:_01)?$', r'idle', r'stand|wait')
                 for name in bound if re.search(text, name, re.I) and not re.search(r'sack|(?:^|_)weapon(?:_|$)|kneel|^fx_', name, re.I)), None)
    reaction = next((name for text in (r'reaction|talking|callsign|smile', r'_appear$|_intro', r'_normal_attack_(?:ing|start)$|_exs0?1$', r'_move_ing$')
                     for name in bound if name != idle and re.search(text, name, re.I)), None)
    roles = {}
    if idle:
        roles[idle] = ('idle', '待机')
    if reaction:
        roles[reaction] = ('interact', '互动')
    remaining = []
    seen = set()
    for name, (asset, _, _) in sorted(bound.items()):
        suffix = re.sub(re.escape(source_name.removesuffix('_Mesh')) + r'_', '', name, flags=re.I)
        key = 'native_' + re.sub(r'[^a-z0-9]+', '_', suffix.lower()).strip('_')
        label = ' · '.join(EXTRA_LABELS.get(v, v) for v in suffix.split('_'))
        if name in roles:
            key, label = roles[name]
        if key in seen:
            key = f'{key}_{len(remaining)}'
        seen.add(key)
        category = '常用' if name in roles else '移动' if re.search('move|walk|run', suffix, re.I) else '战斗'
        remaining.append({'id': key, 'label': label, 'clip': asset['name'], 'sourceName': name,
                          'category': category})
    return sorted(remaining, key=lambda a: (a['id'] not in ('idle', 'interact'), a['id']))


def hold_pose(exporter):
    doc, data = exporter.doc, exporter.data
    times = append_accessor(doc, data, [(0,), (1,)], 'SCALAR')
    doc['accessors'][times].update(min=[0], max=[1])
    position = append_accessor(doc, data, [doc['nodes'][0].get('translation', [0, 0, 0])] * 2, 'VEC3')
    doc.setdefault('animations', []).append({'name': 'source-pose', 'channels': [{'sampler': 0, 'target': {'node': 0, 'path': 'translation'}}],
                                             'samplers': [{'input': times, 'output': position, 'interpolation': 'LINEAR'}]})
    return [{'id': 'idle', 'label': '原版姿势', 'clip': 'source-pose'}]


def adapt(target, resolver):
    env = UnityPy.load(target['path'])
    raw_doc, raw_data = exported_model(target)
    clips = raw_doc['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])
    metadata = {c['track']: c for c in clips}
    animated = {curve['path'].split('/')[-1] for clip in clips for curve in clip.get('unity_curves', [])
                if curve['attribute'] in ('m_IsActive', 'm_Enabled') and any(k[1] >= .5 for k in curve['keys'])}
    exporter = PrefabExport(env, resolver, animated)
    exporter.visit(read_root(env, target))
    try:
        for args in exporter.renderers:
            exporter.add_mesh(*args)
        if not exporter.doc['meshes'] or not exporter.doc.get('images'):
            raise ValueError('No textured source geometry')
    except (FileNotFoundError, KeyError, ValueError):
        if not raw_doc.get('meshes') or not raw_doc.get('images'):
            raise
        # Use the exporter's verified embedded mesh when a prefab's shared
        # source material or skin cannot be represented by the direct path.
        mapping = matched_nodes(raw_doc, exporter.doc)
        exporter.visibility = {mapping[i]: value for i, value in exporter.visibility.items() if i in mapping}
        exporter.doc, exporter.data = copy.deepcopy(raw_doc), bytearray(raw_data)
        extensions = exporter.doc.setdefault('extensionsUsed', [])
        if 'KHR_materials_unlit' not in extensions:
            extensions.append('KHR_materials_unlit')
        for material in exporter.doc['materials']:
            material.setdefault('extensions', {})['KHR_materials_unlit'] = {}
    bound = bind_animations(exporter, raw_doc, raw_data, metadata)
    actions = authored_actions(bound, target['name'])
    doc = exporter.doc
    doc['animations'] = [row[0] for row in bound.values()]
    if not any(action['id'] == 'idle' for action in actions):
        actions = hold_pose(exporter) + actions
    group = target['group']
    key = 'npc_' + (target['name'].lower() if group == 'bgnpc_sportsfesta' else group.removeprefix('npc_'))
    identity = IDENTITIES.get(key, {})
    name = identity.get('name') or NAMES.get(group, target['name'].replace('_', ' '))
    aliases = list(dict.fromkeys(v for v in (target['name'], group, identity.get('previous')) if v))
    idle = next(a['clip'] for a in actions if a['id'] == 'idle')
    interaction = next((a['clip'] for a in actions if a['id'] == 'interact'), None)
    if not interaction:
        available = next((a for a in actions if a['clip'] != idle), None)
        if available:
            interaction = available['clip']
        else:
            interaction = 'source-pose-preview'
            original = next(a for a in doc['animations'] if a['name'] == idle)
            doc['animations'].append({**copy.deepcopy(original), 'name': interaction})
    note = '日服 r97 原版模型，当前预制件无可绑定的独立待机片段。' if idle == 'source-pose' else '日服 r97 原版 NPC 模型与绑定动作。'
    manifest = {'id': key, 'name': name, 'model': 'model.glb', 'scale': 1, 'yaw': 0,
                'modelKind': 'sd' if key.removeprefix('npc_') in SD_MODELS else 'other',
                'aliases': aliases, 'source': {'url': BASE + 'BundlePackingInfo.json', 'description': target['prefab']},
                'animations': {'idle': idle, 'interact': interaction}, 'actions': actions, 'note': note}
    extras = doc['scenes'][0].setdefault('extras', {})
    extras['BA_pet_visibility'] = visible_tracks(exporter, bound)
    extras['BAAD_unity_animation'] = {'schema_version': 0, 'clips': [row[1] for row in bound.values()]}
    directory = STAGE / 'ready' / key
    directory.mkdir(parents=True, exist_ok=True)
    save(directory / 'model.glb', doc, compact(doc, exporter.data))
    (directory / 'character.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', 'utf8')
    return {'group': group, 'id': key, 'name': name, 'prefab': target['prefab'], 'actions': len(actions),
            'poseOnly': idle == 'source-pose', 'unmappedChannels': sum(len(row[2]) for row in bound.values())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample', action='store_true')
    parser.add_argument('--inventory', type=pathlib.Path)
    parser.add_argument('--report', type=pathlib.Path)
    parser.add_argument('--only', nargs='+')
    args = parser.parse_args()
    source = args.inventory or STAGE / ('sample.json' if args.sample else 'inventory.json')
    plan = json.loads(source.read_text('utf8'))
    resolver = CachedBundles()
    report = []
    for target in plan:
        if args.only and target['group'] not in args.only:
            continue
        if 'export' not in target:
            report.append(target)
            continue
        try:
            row = adapt(target, resolver)
        except Exception as error:
            row = {**target, 'reason': f'{type(error).__name__}: {error}'}
        report.append(row)
        if 'id' in row:
            print(row['id'], row['actions'], row['unmappedChannels'], flush=True)
        else:
            print('Pending', target['group'], row['reason'], flush=True)
    output = args.report or STAGE / ('sample-report.json' if args.sample else 'report.json')
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False), 'utf8')


if __name__ == '__main__':
    main()
