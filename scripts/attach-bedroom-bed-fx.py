"""Attach official Field833 Zone01 Bed sleeping particle FX into characters/hina_pajamas/scene_bedroom_bed.glb:
  1. FX_my_event058_parasolandsunbed_emotion_01 (zzz, yawn, glow, pong) -> bedroom_bed_day00_ing (start=0.633, dur=6.8)
  2. FX_Prop_Field_833_Zone01_Bed_02 (particle_pong sleep bubbles)       -> bedroom_bed_day01_ing (start=0.733, dur=2.767)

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

# 1. Load pre-exported FX_my_event058_parasolandsunbed_emotion_01 from .assets/cafe-wave14
wave14_dir = W / 'cafe-wave14'
wave14 = json.loads((wave14_dir / 'source.json').read_text(encoding='utf8'))
emotion_fx = wave14['effects']['FX_my_event058_parasolandsunbed_emotion_01']
# Copy referenced pngs from wave14_dir into fx_dest so attach_effect finds all textures in one directory
def copy_fx_pngs(node, src_dir, dst_dir):
    if isinstance(node, dict):
        if 'file' in node and isinstance(node['file'], str):
            sp = src_dir / node['file']
            dp = dst_dir / node['file']
            if sp.exists() and not dp.exists():
                shutil.copyfile(sp, dp)
        for v in node.values():
            copy_fx_pngs(v, src_dir, dst_dir)
    elif isinstance(node, list):
        for v in node:
            copy_fx_pngs(v, src_dir, dst_dir)

copy_fx_pngs(emotion_fx, wave14_dir, fx_dest)

# 2. Export FX_Prop_Field_833_Zone01_Bed_02 directly from Unity bundles via EffectSource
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
bed02_fx = None
for o in env.objects:
    if o.type.name == 'GameObject' and o.assets_file.name.lower() == 'cab-1ca5e95413d3eb27792968fd4d5caac8':
        go = o.read()
        if go.m_Name == 'FX_Prop_Field_833_Zone01_Bed_02':
            bed02_fx = visit(go, go.m_Name)
            break
assert bed02_fx is not None, 'Failed to locate FX_Prop_Field_833_Zone01_Bed_02'
print(f'Exported FX_Prop_Field_833_Zone01_Bed_02 (errors={len(errors)})')

# 3. Attach both official sleep FX prefabs to characters/hina_pajamas/scene_bedroom_bed.glb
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
    ('bedroom_bed_day00_ing', 'FX_my_event058_parasolandsunbed_emotion_01', emotion_fx, {'start': 0.633333, 'duration': 6.8, 'period': 7.433333333333334, 'clipIn': 0.0, 'speed': 1.0, 'control': 'FX_my_event058_parasolandsunbed_emotion_01'}),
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
