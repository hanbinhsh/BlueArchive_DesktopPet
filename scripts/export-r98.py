"""Export r98 (v1.75) new characters (CH0339 Manami, CH0340 Urara, CH0338_Enemy Asuka)
and event098 furniture prefabs with their original Unity animation bindings via AssetRipperExporter.
"""
import json
import os
import pathlib
import re
import subprocess
import UnityPy

ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / '.assets'
R98 = ASSETS / 'r98'
SEL = R98 / 'selected'

inputs = {}
for p in sorted(SEL.glob('*.bundle')):
    if 'audio' in p.name.lower():
        continue
    inputs[p.name] = p

# Include unity default resources from extracted v1.75 (or v1.73) APK
builtins = sorted(ASSETS.glob('jp/windows/.state/runtime/*/Package/Extracted/assets/bin/Data/unity default resources'))
if builtins:
    builtin = builtins[-1]
    inputs[builtin.name] = builtin

target_patterns = (
    'character-ch0339-_mxload-prefabs-',
    'character-ch0340-_mxload-prefabs-',
    'character-ch0338_enemy-_mxload-prefabs-',
    'cafe-_mxload-prefabs-2026-10-29_',
)
targets = {name for name in inputs if any(name.lower().startswith(tp) for tp in target_patterns)}
print(f'Targets ({len(targets)}):', sorted(targets))
assert len(targets) == 7, f'Expected 7 target prefab bundles, got {len(targets)}: {sorted(targets)}'

anim_files = [str(p) for n, p in inputs.items() if '-animationclips-' in n or '-timelines-' in n]
env = UnityPy.load(*anim_files)
clips = sorted({o.read().m_Name for o in env.objects if o.type.name == 'AnimationClip'})

skip_re = re.compile(r'(?:_Cam(?:$|_)|_Dron|_prop|_Soldier|_bg_01_frame|_Dummy_)', re.I)

ch0339_clips = [c for c in clips if c.startswith('CH0339_') and not skip_re.search(c)]
ch0340_clips = [c for c in clips if c.startswith('CH0340_') and not skip_re.search(c)]
ch0338_clips = [c for c in clips if c.startswith('CH0338_') and not skip_re.search(c)]

bindings = {
    'CH0339': ch0339_clips,
    'Cafe_CH0339': ch0339_clips,
    'CH0340': ch0340_clips,
    'Cafe_CH0340': ch0340_clips,
    'CH0338_Enemy': ch0338_clips,
}

for icon in ('my_event098_fancychair', 'my_event098_flowertable', 'my_event098_blanketset'):
    own = [c for c in clips if c.lower() == icon or c.lower().startswith(icon + '_')]
    bindings[icon] = own
    bindings[icon + '_Mesh'] = own

out_dir = ASSETS / 'exported/r98'
out_dir.mkdir(parents=True, exist_ok=True)

request = {
    'schema_version': 0,
    'operation': 'export_primary_content',
    'inputs': [{'path': str(p), 'node_id': n, 'target': n in targets} for n, p in sorted(inputs.items())],
    'output_directory': str(out_dir),
    'concurrency': 2,
}
req_path = R98 / 'r98-export-request.json'
bind_path = R98 / 'r98-export-bindings.json'
res_path = R98 / 'r98-export-result.json'
log_path = R98 / 'r98-export.log'

req_path.write_text(json.dumps(request, indent=2), 'utf8')
bind_path.write_text(json.dumps(bindings, indent=2), 'utf8')

print(f'Exporting {len(targets)} targets with {len(inputs)} total inputs to {out_dir}...', flush=True)
with log_path.open('w', encoding='utf8') as log:
    proc = subprocess.run(
        [str(ROOT / '.cache/dotnet/dotnet.exe'), str(ASSETS / 'euler-exporter/AssetRipperExporter.dll'),
         str(req_path), str(res_path)],
        env={**os.environ, 'BA_FURNITURE_BINDINGS': str(bind_path), 'BA_COMPLETE_PATH_CACHE': '1'},
        stdout=log,
        stderr=subprocess.STDOUT,
    )
if proc.returncode != 0:
    print(log_path.read_text('utf8', errors='replace')[-2000:])
    raise SystemExit(proc.returncode)
print('Export succeeded! Result:', res_path)
for p in sorted(out_dir.rglob('*.glb')):
    print(f'  {p.relative_to(out_dir)} ({p.stat().st_size // 1024} KB)')
