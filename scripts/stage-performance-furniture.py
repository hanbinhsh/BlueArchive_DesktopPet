"""Export the original piano, DJ and idol café performances."""
import json
import os
from pathlib import PurePosixPath
import re
import runpy
import shutil
import subprocess
import sys

import UnityPy

from coverage_source import ASSETS, ROOT, SOURCE, CachedBundles, acquire
from coverage_timeline import get_director, tracks_of


specs = (
    ('hina_dress', 'CH0230', 'my_gehennaparty_01_piano_01', 15305, '10086', '豪华钢琴 · 演奏'),
    ('saori_swimsuit', 'CH0266', 'my_event070_djtable', 17304, '10101', 'DJ表演主舞台 · 演出'),
    ('mari_idol', 'CH0273', 'my_event073_idolstage', 210354, '10105', '演出舞台 · 合演'),
    ('sakurako_idol', 'CH0274', 'my_event073_idolstage', 210354, '10106', '演出舞台 · 合演'),
    ('mine_idol', 'CH0275', 'my_event073_idolstage', 210354, '16016', '演出舞台 · 合演'),
)
music = {15305: ('Hina_Piano_40sec.ogg', 3.0), 17304: ('FurnitureBGM_240722_1.ogg', 2.65),
         210354: ('FurnituerBGM_241023_1.ogg', 0.0)}
resolver = CachedBundles()
stage = SOURCE / 'performance-furniture'
stage.mkdir(exist_ok=True)
prefabs = json.loads((ROOT / 'test-results/coverage-2026-11-23/cafe-prefabs-0250.json').read_text('utf8'))
icons = {item[2] for item in specs}
legacy = json.loads((ASSETS / 'furniture-index.json').read_text('utf8'))['prefabs']['my_event073_idolstage']['bundle']
targets = {p['bundle'] for p in prefabs if p['stem'] in icons and p['stem'] != 'my_event073_idolstage'}
targets.update(name for name in resolver.catalog if re.match(r'character-ch02(?:30|66|73|74|75)-_mxload-prefabs-', name))
names = targets | {name for name in resolver.catalog
                   if any(f'-{icon}-' in name for icon in icons)
                   or re.match(r'cafe-characteranimation-ch02(?:30|66|73|74|75)-', name)}
inputs = acquire(names)
targets.add(legacy)
inputs[legacy] = ASSETS / 'selected' / legacy
env = UnityPy.load(*map(str, inputs.values()))
pending = [asset for bundle in env.files.values() for asset in getattr(bundle, 'files', {}).values()
           if hasattr(asset, 'externals')]
visited = set()
while pending:
    assets = pending.pop()
    for dependency in assets.externals or ():
        cab = PurePosixPath(dependency.path.replace('\\', '/')).name.lower()
        if cab in visited or cab in env.cabs:
            continue
        visited.add(cab)
        try:
            path = resolver.dependency(cab, materialize=True)
        except FileNotFoundError:
            continue
        inputs[path.name] = path
        bundle = env.load_file(str(path))
        pending.extend(asset for asset in getattr(bundle, 'files', {}).values() if hasattr(asset, 'externals'))

profiles, bindings = [], {}
for pack, root, icon, item, student_id, title in specs:
    participants = [value[4] for value in specs if value[2] == icon]
    group = 'BgmTrack_' + '_'.join(participants)
    authored = tracks_of(get_director(env, icon), env, resolver)
    performance = [t for t in authored if t['parents'][:1] == [group]]
    student = next(t for t in performance if t['name'] == student_id)
    furniture = [t for t in performance if t['name'] not in participants and t['binding']]
    if not furniture:
        raise ValueError(f'Missing {icon} performance tracks')
    bindings[root] = [c['name'] for c in student['clips']]
    clips = [c['name'] for t in furniture for c in t['clips']]
    bindings[icon], bindings[icon + '_Mesh'] = clips, clips
    for track in furniture:
        bindings[track['binding']] = sorted(set(bindings.get(track['binding'], [])) | {c['name'] for c in track['clips']})
    profiles.append({'character': pack, 'root': root, 'furnitureId': item, 'icon': icon, 'name': title,
                     'group': group, 'participants': participants, 'studentTrack': student, 'furnitureTracks': furniture})


def write(name, value):
    output = stage / name
    output.write_text(json.dumps(value, ensure_ascii=False, indent=2), 'utf8')
    return str(output)


export = stage / 'raw'
export.mkdir(exist_ok=True)
request = {'schema_version': 0, 'operation': 'export_primary_content',
           'inputs': [{'path': str(file), 'node_id': name, 'target': name in targets} for name, file in sorted(inputs.items())],
           'output_directory': str(export), 'concurrency': 2}
with (stage / 'export.log').open('w', encoding='utf8') as log:
    subprocess.run([str(ROOT / '.cache/dotnet/dotnet.exe'), str(ASSETS / 'euler-exporter/AssetRipperExporter.dll'),
                    write('request.json', request), str(stage / 'export-result.json')],
                   env={**os.environ, 'BA_FURNITURE_BINDINGS': write('bindings.json', bindings), 'BA_COMPLETE_PATH_CACHE': '1'},
                   stdout=log, stderr=subprocess.STDOUT, check=True)

for pack, *_ in specs:
    output = stage / pack
    output.mkdir(exist_ok=True)
    source = ROOT / 'characters' / pack
    shutil.copyfile(source / 'model.glb', output / 'model.glb')
    manifest = json.loads((source / 'character.json').read_text('utf8'))
    manifest['furniture'] = [entry for entry in manifest['furniture'] if not entry.get('sourceGroup','').startswith('BgmTrack_')]
    (output / 'character.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), 'utf8')
report = stage / 'build-report.json'
os.environ.update(BA_FURNITURE_PROFILES=write('profiles.json', profiles), BA_FURNITURE_APPEND='1',
                  BA_CHARACTER_OUTPUT=str(stage), BA_FURNITURE_EXPORT=str(export), BA_FURNITURE_REPORT=str(report))
sys.argv = ['prepare-furniture.py']
runpy.run_path(str(ROOT / 'scripts/prepare-furniture.py'), init_globals={'source_environment': env})
records = json.loads(report.read_text('utf8'))
if len(records) != len(specs) or any(record['status'] != 'ready' for record in records):
    raise RuntimeError(records)
helper = runpy.run_path(str(ROOT / 'scripts/stage-coverage-characters.py'))
for record, profile in zip(records, profiles):
    pack = record['character']
    asset = stage / pack / record['model']
    record['effects'] = helper['attach_interaction_effects'](asset, profile, env, resolver)
    manifest = ROOT / 'characters' / pack / 'character.json'
    target = json.loads(manifest.read_text('utf8'))
    generated = json.loads((asset.parent / 'character.json').read_text('utf8'))
    performance = next(entry for entry in generated['furniture'] if entry.get('sourceGroup') == profile['group'])
    ordinary = next(entry for entry in target['furniture'] if entry['id'] == f'f{record["furnitureId"]}_0')
    ordinary['clickAction'] = performance['id']
    ordinary['sourceTimeline'] = profile['icon']
    ordinary['audio'] = [event for event in ordinary.get('audio', []) if event.get('category') != 'bgm']
    if record['furnitureId'] == 210354:
        ordinary['name'] = '演出舞台 · 短互动（多人）'
        ordinary['sourceGroup'] = 'RequiredTrack_10105_10106_16016'
        ordinary['note'] = ordinary['note'].split('。', 1)[0] + '。约 4.7 秒，循环播放三人同台的短动作。'
        performance['note'] = performance['note'].split('。', 1)[0] + '。约 1 分 33 秒，播放完整演出、原版音乐和舞台特效。'
    performance['yaw'] = ordinary['yaw']
    clip, start = music[record['furnitureId']]
    performance['audio'] = [{'time': start, 'clip': clip, 'volume': .85, 'category': 'bgm'}]
    target['furniture'] = [entry for entry in target['furniture'] if entry['id'] != performance['id']] + [performance]
    shutil.copyfile(asset, manifest.parent / asset.name)
    manifest.write_text(json.dumps(target, ensure_ascii=False, indent=2) + '\n', 'utf8')
report.write_text(json.dumps(records, ensure_ascii=False, indent=2), 'utf8')
