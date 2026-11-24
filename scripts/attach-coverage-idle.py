"""Attach original Object_Idle clips and timeline effects to staged furniture."""
import argparse
import copy
import json
import pathlib
import re
from collections import defaultdict

import UnityPy
from UnityPy.classes import PPtr

from coverage_source import SOURCE, CachedBundles
from coverage_timeline import effects_of, get_director, tracks_of
from fx_attacher import attach_effect
from glb import append_accessor, compact, load, read_accessor, save
from timeline_visibility import boolean_curves
from unity_effect_source import EffectSource


def copy_idle(doc, data, source, raw, tracks):
    names = defaultdict(list)
    for index, node in enumerate(doc['nodes']):
        names[node['name']].append(index)
    animation = {'name': 'idle', 'channels': [], 'samplers': []}
    keys = set()
    omitted = []
    parents = {child: index for index, node in enumerate(doc['nodes']) for child in node.get('children', [])}
    source_parents = {child: index for index, node in enumerate(source['nodes']) for child in node.get('children', [])}
    for track in tracks:
        if len(track['clips']) != 1:
            raise ValueError(f'Unexpected segmented idle track {track["name"]}')
        segment = track['clips'][0]
        if segment['start'] or segment['clipIn'] or segment['speed'] != 1:
            raise ValueError(f'Unexpected timing for {segment["name"]}')
        clip = next((a for a in source.get('animations', []) if a['name'].split('--')[0] == segment['name']), None)
        if clip is None:
            omitted.append(segment['name'])
            continue
        copied = {}
        for channel in clip['channels']:
            target = channel['target']
            node_name = source['nodes'][target['node']]['name']
            candidates = names[node_name]
            if not candidates:
                original_name = re.sub(r'_\d+$', '', node_name)
                source_parent = source_parents.get(target['node'])
                if source_parent is not None:
                    parent_name = source['nodes'][source_parent]['name']
                    candidates = [i for i in names[original_name] if i in parents and doc['nodes'][parents[i]]['name'] == parent_name]
            if len(candidates) != 1:
                if not candidates:
                    omitted.append(f'{segment["name"]}:{node_name}')
                    continue
                raise ValueError(f'Ambiguous idle node {node_name}')
            node = candidates[0]
            key = (node, target['path'])
            if key in keys:
                raise ValueError(f'Duplicate idle channel {node_name}:{target["path"]}')
            keys.add(key)
            sampler = copy.deepcopy(clip['samplers'][channel['sampler']])
            for field in ('input', 'output'):
                old = sampler[field]
                if old not in copied:
                    accessor = source['accessors'][old]
                    index = append_accessor(doc, data, read_accessor(source, raw, old), accessor['type'], accessor['componentType'])
                    for bound in ('min', 'max'):
                        if bound in accessor:
                            doc['accessors'][index][bound] = accessor[bound]
                    copied[old] = index
                sampler[field] = copied[old]
            animation['channels'].append({'sampler': len(animation['samplers']), 'target': {**target, 'node': node}})
            animation['samplers'].append(sampler)
    if animation['channels']:
        doc['animations'] = [animation]
    metadata = source['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])
    events = []
    for track in tracks:
        for curve in boolean_curves(metadata, track) if track['clips'][0]['name'] not in omitted else []:
            nodes = names[curve['path'].split('/')[-1]]
            if len(nodes) == 1:
                events.append({'node': nodes[0], 'keys': [[time, value >= .5] for time, value, *_ in curve['keys']]})
    doc['scenes'][0]['extras']['BA_pet_visibility'] = {'defaults': {}, 'clips': {'idle': events}}
    return len(animation['channels']), omitted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', nargs='?', type=pathlib.Path, default=SOURCE / 'coverage-furniture')
    root = parser.parse_args().stage
    catalog_path = root / 'catalog.json'
    catalog = json.loads(catalog_path.read_text('utf8'))
    request = json.loads((SOURCE / 'coverage-export-request.json').read_text('utf8'))
    exported = pathlib.Path(request['output_directory'])
    env = UnityPy.load(*[x['path'] for x in request['inputs']])
    bundles = CachedBundles()

    def read(ref):
        return bundles.resolve(env, ref)

    def pointer(owner, ref):
        return read(PPtr(**ref, assetsfile=owner.assets_file)).object_reader

    report = []
    for item in catalog:
        icon = item['sourceTimeline']
        paths = [p for p in exported.rglob(icon + '*.glb')
                 if re.fullmatch(re.escape(icon) + r'(?:_\d+)?', p.stem) and p.stat().st_size >= 20]
        if not paths:
            continue
        raw_doc, raw = max((load(p) for p in paths), key=lambda pair: len(pair[0].get('animations', [])))
        director = get_director(env, icon)
        tracks = [t for t in tracks_of(director, env, bundles) if t['parents'] and t['parents'][0] == 'Object_Idle']
        if not tracks:
            continue
        model = root / 'models' / item['model']
        doc, data = load(model)
        idle_channels, omitted = copy_idle(doc, data, raw_doc, raw, tracks)
        duration = max(c['duration'] for t in tracks for c in t['clips'])
        if idle_channels:
            item['duration'] = round(duration, 4)
            doc['scenes'][0]['extras']['BA_furniture']['duration'] = item['duration']
        fx = {'particles': 0, 'omitted': [], 'controls': []}
        fx_dir = root / 'fx-textures'
        source = EffectSource(fx_dir, read, pointer, fx['omitted'])
        tex_cache, mesh_cache = {}, {}
        for _, anchor, go, control in effects_of(director, 'Object_Idle', env, bundles):
            candidates = [i for i, n in enumerate(doc['nodes']) if n['name'] == anchor.m_Name]
            if len(candidates) != 1:
                fx['omitted'].append({'effect': go.m_Name, 'reason': 'Missing or ambiguous source anchor'})
                continue
            attach_effect(doc, data, fx_dir, source.visit(go), candidates[0], 'idle', {**control, 'persistent': True},
                          texture_cache=tex_cache, mesh_cache=mesh_cache, entry=fx,
                          max_particles_per_emitter=48, namespace='timeline_idle_fx')
            fx['controls'].append(go.m_Name)
        save(model, doc, compact(doc, data))
        report.append({'id': item['id'], 'duration': item['duration'], 'channels': idle_channels, 'omitted': omitted, 'effects': fx})
        print(item['id'], idle_channels, omitted, fx['particles'], flush=True)
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', 'utf8')
    (root / 'idle-report.json').write_text(json.dumps(report, indent=2) + '\n', 'utf8')


if __name__ == '__main__':
    main()
