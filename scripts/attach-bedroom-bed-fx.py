"""Attach official Field833 Zone01 Bed sleeping particle FX into characters/hina_pajamas/scene_bedroom_bed.glb:
  1. FX_Prop_Field_833_Zone01_Bed_01 (path_id=783423126234502064, particle_pong at (-0.124,0.839,0.308)) -> bedroom_bed_day00_ing (start=0.633, dur=6.8)
  2. FX_Prop_Field_833_Zone01_Bed_02 (path_id=-3239881545893930102, particle_pong at (0.387,0.703,0.002)) -> bedroom_bed_day01_ing (start=0.733, dur=2.767)

Note: In Unity's Prop_Field_833_Zone01_Bed_Day00_Ing Timeline, the Control Track clip's display name was left as
'FX_my_event058_parasolandsunbed_emotion_01', but its actual prefabGameObject PPtr (path_id=783423126234502064)
resolves to FX_Prop_Field_833_Zone01_Bed_01 inside CAB-1ca5e95413d3eb27792968fd4d5caac8.

Idempotent: backs up pristine scene_bedroom_bed.glb into .assets/bedroom-fx-base/ before attaching.
"""
import copy, glob, json, pathlib, shutil, sys
import UnityPy
from UnityPy.classes import PPtr

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save, compact
from fx_attacher import attach_effect
from source_dependencies import resolve_cached
from unity_effect_source import EffectSource

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
fx_dest = W / 'bedroom-bed-fx'
fx_dest.mkdir(parents=True, exist_ok=True)
base_backup = W / 'bedroom-fx-base' / 'scene_bedroom_bed.glb'
base_backup.parent.mkdir(parents=True, exist_ok=True)

# Export BOTH official Bed particle prefabs (Bed_01 & Bed_02) directly from Unity bundles via EffectSource
sel = W / 'selected'
bundles = sorted(set([
    *glob.glob(str(sel / '*833*')),
    *glob.glob(str(sel / 'assets-_mx-field-scenes-_mxdependency-*.bundle')),
    *glob.glob(str(sel / 'assets-_mx-field-cafe-_mxdependency-*.bundle')),
    *glob.glob(str(sel / 'assets-_mx-cafe-chocolate-my_chocolatecafe_01_p_chair-*')),
    *glob.glob(str(sel / '*shader*.bundle')),
    *glob.glob(str(sel / '*effectsfreezed*.bundle')),
    *glob.glob(str(sel / 'assets-_mx-effects-*.bundle')),
]))
env = UnityPy.load(*bundles)
errors = []
def pointer(owner, p):
    return resolve_cached(env, lambda: PPtr(**p, assetsfile=owner.assets_file).deref())
def read(ptr):
    return resolve_cached(env, ptr.read)

visit = EffectSource(fx_dest, read, pointer, errors).visit
bed01_fx = None
bed02_fx = None
for o in env.objects:
    if o.type.name == 'GameObject' and o.assets_file.name.lower() == 'cab-1ca5e95413d3eb27792968fd4d5caac8':
        go = o.read()
        if go.m_Name == 'FX_Prop_Field_833_Zone01_Bed_01':
            bed01_fx = visit(go, go.m_Name)
        elif go.m_Name == 'FX_Prop_Field_833_Zone01_Bed_02':
            bed02_fx = visit(go, go.m_Name)
assert bed01_fx is not None, 'Failed to locate FX_Prop_Field_833_Zone01_Bed_01'
assert bed02_fx is not None, 'Failed to locate FX_Prop_Field_833_Zone01_Bed_02'
print(f'Exported FX_Prop_Field_833_Zone01_Bed_01 & Bed_02 (errors={len(errors)})')

# Attach both official Bed FX prefabs to characters/hina_pajamas/scene_bedroom_bed.glb
target_glb = R / 'characters/hina_pajamas/scene_bedroom_bed.glb'
if not base_backup.exists():
    shutil.copyfile(target_glb, base_backup)

doc, binary_bytes = load(base_backup)
binary = bytearray(binary_bytes)
parent_idx = next(i for i, n in enumerate(doc['nodes']) if n.get('name') == 'furniture_0_Prop_Field_833_Zone01_Bed_Mesh')
material_templates = {m['name']: copy.deepcopy(m) for m in doc.get('materials', []) if m.get('name')}
texture_cache = {}
mesh_cache = {}

spawns = [
    ('bedroom_bed_day00_ing', 'FX_Prop_Field_833_Zone01_Bed_01', bed01_fx, {'start': 0.633333, 'duration': 6.8, 'period': 7.433333333333334, 'clipIn': 0.0, 'speed': 1.0, 'control': 'FX_Prop_Field_833_Zone01_Bed_01'}),
    ('bedroom_bed_day01_ing', 'FX_Prop_Field_833_Zone01_Bed_02', bed02_fx, {'start': 0.733333, 'duration': 2.766667, 'period': 3.5, 'clipIn': 0.0, 'speed': 1.0, 'control': 'FX_Prop_Field_833_Zone01_Bed_02'}),
]

for clip_name, fx_name, fx_tree, ctrl in spawns:
    res = attach_effect(
        doc, binary, fx_dest, fx_tree, parent_idx, clip_name, ctrl,
        material_templates, texture_cache, mesh_cache,
        namespace='bedroom_fx',
    )
    print(f'Attached {fx_name} -> {clip_name}: particles={res["particles"]}, omitted={len(res["omitted"])}')
    if res['omitted']:
        print('  omitted:', res['omitted'])

doc['extensionsUsed'] = sorted(set(doc.get('extensionsUsed', []) + ['KHR_materials_unlit']))
save(target_glb, doc, compact(doc, binary))
print(f'Saved {target_glb} ({target_glb.stat().st_size/1024:.1f} KB)')
