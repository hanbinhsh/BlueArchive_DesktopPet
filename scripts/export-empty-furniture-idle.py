"""Export official Object_Idle animation clips for all cafe furniture prefabs
using AssetRipperExporter.dll, outputting to .assets/furniture-exported/idle.
"""
import json, os, pathlib, subprocess

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'

timelines = json.loads((W / 'furniture-timelines.json').read_text(encoding='utf8'))
idx = json.loads((W / 'furniture-index.json').read_text(encoding='utf8'))
existing_bindings = json.loads((W / 'furniture-bindings.json').read_text(encoding='utf8'))

# Build idle bindings: every furniture binding -> all Object_Idle clips (plus any fallback *_Idle)
idle_bindings = {}
for t in timelines:
    for tr in t.get('tracks', []):
        if tr.get('parents') and tr['parents'][0] == 'Object_Idle' and tr.get('binding'):
            idle_bindings.setdefault(tr['binding'], set()).update(c['name'] for c in tr.get('clips', []))

# Merge with existing interactive bindings for furniture roots only? No, keep ONLY Object_Idle clips so export is super fast!
# Also ensure every furniture icon in index is targeted.
bindings_out = {k: sorted(v) for k, v in idle_bindings.items()}
bindings_path = W / 'furniture-idle-bindings.json'
bindings_path.write_text(json.dumps(bindings_out, indent=2), encoding='utf8')

needed_icons = {e['icon'].lower() for e in idx.get('entries', [])} | {t['icon'].lower() for t in timelines}
targets = {v['bundle'] for k, v in idx.get('prefabs', {}).items() if k.lower() in needed_icons and v.get('bundle')}
# Also include racing game prefab if present in selected/
for p in (W / 'selected').glob('*event097_racinggame*prefab*.bundle'):
    targets.add(p.name)

inputs = [
    {'path': str(p), 'node_id': p.name, 'target': p.name in targets}
    for p in (W / 'selected').glob('*.bundle')
    if p.name in targets or any(k in p.name for k in ['-materials-', '-textures-', '-meshes-', '-animationclips-', '-animatorcontrollers-', '-assets-'])
]
out_dir = W / 'furniture-exported' / 'idle'
out_dir.mkdir(parents=True, exist_ok=True)
request = {
    'schema_version': 0,
    'operation': 'export_primary_content',
    'inputs': inputs,
    'output_directory': str(out_dir),
    'concurrency': 2,
}
req_path = W / 'furniture-idle-request.json'
res_path = W / 'furniture-idle-result.json'
req_path.write_text(json.dumps(request))
env = {**os.environ, 'BA_FURNITURE_BINDINGS': str(bindings_path)}
print(f'Exporting Object_Idle for {len(targets)} furniture bundles ({len(bindings_out)} bound roots)...', flush=True)
with (W / 'furniture-idle-export.log').open('w', encoding='utf8') as log:
    subprocess.run(
        [str(R / '.cache/dotnet/dotnet.exe'), str(W / 'euler-exporter/AssetRipperExporter.dll'), str(req_path), str(res_path)],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        check=True,
    )
print('Export complete!', flush=True)
