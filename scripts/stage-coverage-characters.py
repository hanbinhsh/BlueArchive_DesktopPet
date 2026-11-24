"""Prepare Rana and the two missing student/furniture timeline bindings."""
import json
import math
import os
import pathlib
import re
import runpy
import shutil
import sys

import UnityPy
from UnityPy.classes import PPtr

from coverage_source import ASSETS, BASE, ROOT, SOURCE, CachedBundles
from coverage_timeline import effects_of, get_director, tracks_of
from fx_attacher import attach_effect
from glb import compact, load, save
from unity_effect_source import EffectSource


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', 'utf8')
    return str(path)


def attach_interaction_effects(path, plan, env, bundles):
    doc, data = load(path)
    clip = doc['animations'][0]['name']
    director = get_director(env, plan['icon'])
    errors = []

    def read(ref):
        return bundles.resolve(env, ref)

    def pointer(owner, ref):
        return read(PPtr(**ref, assetsfile=owner.assets_file)).object_reader

    fx_dir = SOURCE / 'coverage-characters/fx-textures'
    source = EffectSource(fx_dir, read, pointer, errors)
    parents = {child: i for i, node in enumerate(doc['nodes']) for child in node.get('children', [])}

    def node_path(index):
        name = re.sub(r'^furniture_\d+_', '', doc['nodes'][index]['name'])
        return (*node_path(parents[index]), name) if index in parents else (name,)

    def go_path(go):
        transform = next(c.component.read() for c in go.m_Component if c.component.deref().type.name == 'Transform')
        return (*go_path(read(read(transform.m_Father).m_GameObject)), go.m_Name) if transform.m_Father.m_PathID else (go.m_Name,)

    report = {'particles': 0, 'omitted': [], 'controls': []}
    textures, meshes = {}, {}
    for track, anchor, go, control in effects_of(director, plan['group'], env, bundles):
        if plan['character'] == 'shun_swimsuit_small' and track != 'effectcontrol_1':
            continue
        expected = go_path(anchor)
        matches = [i for i in range(len(doc['nodes'])) if node_path(i) == expected]
        if len(matches) != 1:
            errors.append({'effect': go.m_Name, 'reason': f'Unresolved source anchor {expected}'})
            continue
        attach_effect(doc, data, fx_dir, source.visit(go), matches[0], clip, control,
                      texture_cache=textures, mesh_cache=meshes, entry=report)
        report['controls'].append({'name': go.m_Name, 'anchor': '/'.join(expected), **control})
    if plan['character'] == 'shun_swimsuit_small':
        # Preserve the water color correction already validated for adult Shun.
        for material in doc['materials']:
            if material['name'] == 'my_event093_dioramapool_water':
                material['pbrMetallicRoughness']['baseColorFactor'] = [0.0358, 0.2612, 0.72, 0.43921569]
            extras = material.get('extras', {})
            if extras.get('BA_cafeParticle') and (shader := extras.get('BA_smokeFx')) and 'mainTexture' in shader:
                shader['mainTexture']['srgb'] = True
    report['omitted'].extend(errors)
    save(path, doc, compact(doc, data))
    return report


def main():
    req = json.loads((SOURCE / 'coverage-export-request.json').read_text('utf8'))
    exported = pathlib.Path(req['output_directory'])
    inputs = req['inputs']
    env = UnityPy.load(*[x['path'] for x in inputs])
    role_env = UnityPy.load(*[x['path'] for x in inputs if any(k in x['node_id'] for k in ('ch0322', 'shader', 'common', 'packages-com.unity'))])
    # Some original shaders are distributed in the startup cache instead of
    # the downloadable member catalog. Resolve the renderer references first.
    bundles = CachedBundles()
    for environment in (env, role_env):
        for obj in list(environment.objects):
            if obj.type.name != 'Material':
                continue
            mat = obj.read()
            if mat.m_Name.startswith(('CH0322', 'CH0355', 'my_event097_computerbench', 'my_event093_dioramapool')):
                refs = [mat.m_Shader, *(ref.m_Texture for _, ref in mat.m_SavedProperties.m_TexEnvs)]
                for ref in refs:
                    if ref.m_PathID:
                        bundles.resolve(environment, ref)

    output = SOURCE / 'coverage-characters'
    output.mkdir(exist_ok=True)
    title = '拉娜 · 原版'
    actions = [('idle', '待机', 'Cafe_Idle'), ('interact', '咖啡厅互动', 'Cafe_Reaction'),
               ('walk', '原地走路', 'Cafe_Walk'), ('pickup', '编队提起', 'Formation_Pickup'),
               ('formation_idle', '编队待机', 'Formation_Idle'), ('formation_random', '编队随机动作', 'Formation_Random'),
               ('tactical_start', '战斗开始', 'Tactical_Start')]
    actions += [(f'cutin_{i}', f'技能演出 · {i}', f'Exs_Cutin_{i:02}') for i in range(1, 6)]
    profiles = {'rana': {'exportDirectory': 'coverage', 'actions': [[key, name, 'CH0322_' + clip] for key, name, clip in actions]}}
    os.environ.update(BA_ROSTER_SPECS=write(SOURCE / 'coverage-roster.json', {'rana': ['CH0322', title]}),
                      BA_ROSTER_PROFILES=write(SOURCE / 'coverage-roster-profiles.json', profiles),
                      BA_CHARACTER_OUTPUT=str(output), BA_HALO_REPORT=str(SOURCE / 'coverage-halo.json'))
    sys.argv = ['prepare-roster.py', 'rana']
    runpy.run_path(str(ROOT / 'scripts/prepare-roster.py'), init_globals={'source_environment': role_env})
    runpy.run_path(str(ROOT / 'scripts/prepare-halo-follow.py'), init_globals={'source_environment': role_env})
    path = output / 'rana/character.json'
    manifest = json.loads(path.read_text('utf8'))
    manifest['source'] = {'url': BASE + 'BundlePackingInfo.json',
                          'description': 'Official JP r97 CH0322 prefab, original near-field rig, textures and animation events.'}
    write(path, manifest)
    model = output / 'rana/model.glb'
    doc, data = load(model)
    save(model, doc, compact(doc, data))

    existing = ROOT / 'characters/shun_swimsuit_small'
    stage = output / existing.name
    stage.mkdir(exist_ok=True)
    for filename in ('model.glb', 'character.json'):
        shutil.copyfile(existing / filename, stage / filename)
    bench = 'my_event097_computerbench'
    pool = 'my_event093_dioramapool'
    bench_tracks = tracks_of(get_director(env, bench), env, bundles)
    pool_tracks = tracks_of(get_director(env, pool), env, bundles)
    student = next(t for t in bench_tracks if t['name'] == '26017')
    child = next(t for t in pool_tracks if any(c['name'] == 'CH0355_02_Cafe_my_event093_dioramapool_02' for c in t['clips']))
    # The second branch keeps the parent RequiredTrack_10143 even though the
    # bound actor is the child rig. Keep its group and use the exact clip.
    child_track = {**child, 'name': '10144_1'}
    furniture_names = json.loads((ASSETS / 'furniture-wave16-cn.json').read_text('utf8'))
    plans = [
        {'character': 'rana', 'icon': bench, 'furnitureId': 211320, 'name': furniture_names['211320']['Name'],
         'root': 'CH0322', 'participants': ['26017'], 'group': student['parents'][0],
         'studentTrack': student, 'furnitureTracks': [t for t in bench_tracks if t['parents'] == student['parents'] and t['binding']]},
        {'character': stage.name, 'icon': pool, 'furnitureId': 211307, 'name': furniture_names['211307']['Name'],
         'root': 'CH0355_02', 'participants': ['10144'], 'group': child['parents'][0],
         'studentTrack': child_track, 'furnitureTracks': [t for t in pool_tracks if t['name'] == 'furniturecontrol_1'
                                                         and t['binding'] == 'my_event093_dioramapool_Mesh']},
    ]
    report_path = SOURCE / 'coverage-characters-report.json'
    os.environ.update(BA_FURNITURE_PROFILES=write(SOURCE / 'coverage-interaction-profiles.json', plans),
                      BA_FURNITURE_APPEND='1', BA_FURNITURE_EXPORT=str(exported), BA_FURNITURE_REPORT=str(report_path))
    sys.argv = ['prepare-furniture.py']
    runpy.run_path(str(ROOT / 'scripts/prepare-furniture.py'), init_globals={'source_environment': env})
    report = json.loads(report_path.read_text('utf8'))
    if len(report) != 2 or any(r['status'] != 'ready' for r in report):
        raise RuntimeError(f'Unresolved furniture timelines: {report}')
    for record, plan in zip(report, plans):
        record['effects'] = attach_interaction_effects(output / record['character'] / record['model'], plan, env, bundles)
    manifest = json.loads(path.read_text('utf8'))
    next(f for f in manifest['furniture'] if f['id'] == 'f211320_0')['yaw'] = math.pi * .17
    write(path, manifest)
    write(report_path, report)


if __name__ == '__main__':
    main()
