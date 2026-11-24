"""Export the r97 additions that need the original Unity animation bindings."""
import csv
import json
import os
import pathlib
import re
import subprocess
import zipfile

import UnityPy

from coverage_source import ASSETS, ROOT, SOURCE, CachedBundles, acquire


with (ROOT / 'test-results/coverage-2026-11-23/missing-modeled-furniture.csv').open(encoding='utf-8-sig') as stream:
    missing = list(csv.DictReader(stream))
with zipfile.ZipFile(SOURCE / 'packs/FullPatch_091.zip') as archive:
    furniture = [row for row in missing if any(o.type.name == 'PlayableDirector'
                 for o in UnityPy.load(archive.read(row['bundle'])).objects)]
catalog = json.loads((SOURCE / 'catalog.json').read_text('utf8'))
pool = json.loads((ASSETS / 'furniture-index.json').read_text('utf8'))['prefabs']['my_event093_dioramapool']['bundle']
icons = {row['icon'].lower() for row in furniture} | {'my_event093_dioramapool'}
furniture_prefabs = {pool} | {row['bundle'] for row in furniture}
names = {b['Name'] for p in catalog['FullPatchPacks'] for b in p['BundleFiles']
         if b['Name'] in furniture_prefabs or re.search(r'characters?-ch(?:0322|0355_02)-|characteranimation-ch(?:0322|0355_02)-', b['Name'])
         or any(f'-{icon}-' in b['Name'].lower() for icon in icons)}
inputs = acquire(names)
for folder in (ASSETS / 'selected', SOURCE / 'selected'):
    for path in folder.glob('*.bundle'):
        if re.search('shader|packages-com.unity|characters-common|effectsfreezed', path.name):
            inputs[path.name] = path
builtin = next(ASSETS.glob('jp/windows/.state/runtime/*/Package/Extracted/assets/bin/Data/unity default resources'))
inputs[builtin.name] = builtin
targets = furniture_prefabs | {n for n in names if n.startswith(('character-ch0322-_mxload-prefabs-', 'character-ch0355_02-_mxload-prefabs-'))}
resolver = CachedBundles()
# Several cafe series pack their shared meshes, materials and clips under
# the room's name. Use the concrete prefab's CAB references to find them.
prefabs = UnityPy.load(*[str(inputs[n]) for n in targets])
queue = [asset for bundle in prefabs.files.values() for asset in bundle.files.values() if hasattr(asset, 'externals')]
visited = set()
while queue:
    asset = queue.pop()
    for dependency in asset.externals:
        cab = pathlib.PurePosixPath(dependency.path.replace('\\', '/')).name.lower()
        if cab in visited:
            continue
        visited.add(cab)
        try:
            found = resolver.dependency(cab, materialize=True)
        except FileNotFoundError:
            continue
        inputs[found.name] = found
        if found.name.endswith('.bundle'):
            bundle = prefabs.load_file(str(found))
            queue.extend(asset for asset in bundle.files.values() if hasattr(asset, 'externals'))
env = UnityPy.load(*[str(p) for n, p in inputs.items() if '-animationclips-' in n or '-timelines-' in n])
clips = {o.read().m_Name for o in env.objects if o.type.name == 'AnimationClip'}
bindings = {
    'CH0322': sorted(n for n in clips if n.startswith('CH0322_')
                     and not re.search(r'(?:_Cam(?:$|_)|_Dron|_prop|_Soldier)', n, re.I)),
    'CH0355_02': ['CH0355_02_Cafe_my_event093_dioramapool_02'],
}
for icon in sorted(icons):
    own = sorted(n for n in clips if n.lower() == icon or n.lower().startswith(icon + '_'))
    bindings[icon] = own
    bindings[icon + '_Mesh'] = own
bindings['my_event097_computerbench_Mesh'] += ['Recorded', 'Recorded_1', 'Recorded_2']
request = {'schema_version': 0, 'operation': 'export_primary_content',
           'inputs': [{'path': str(p), 'node_id': n, 'target': n in targets} for n, p in sorted(inputs.items())],
           'output_directory': str(ASSETS / 'exported/coverage'), 'concurrency': 2}
req = SOURCE / 'coverage-export-request.json'
bp = SOURCE / 'coverage-export-bindings.json'
req.write_text(json.dumps(request), 'utf8')
bp.write_text(json.dumps(bindings), 'utf8')
print(f'Exporting {len(targets)} prefabs with {len(inputs)} bundles', flush=True)
with (SOURCE / 'coverage-export.log').open('w', encoding='utf8') as log:
    subprocess.run([str(ROOT / '.cache/dotnet/dotnet.exe'), str(ASSETS / 'euler-exporter/AssetRipperExporter.dll'),
                    str(req), str(SOURCE / 'coverage-export-result.json')],
                   env={**os.environ, 'BA_FURNITURE_BINDINGS': str(bp), 'BA_COMPLETE_PATH_CACHE': '1'},
                   stdout=log, stderr=subprocess.STDOUT, check=True)
