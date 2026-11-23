"""Apply v0.2.44 interactive furniture fixes:
- #2 characters/megu/f6301_0.glb: align FX_MAT_Cafe_Bath_Smoke_02 to official Shigure Bath_Smoke_01 opacity/speed & stable renderOrder
- #3 & #6 characters/kisaki_swimsuit/f211308_0.glb: exact Unity m_SortingFudge pond layering (Build_Shadow on top, Hight_Light underneath), srgb on indoorpond_1 & Wave_Loop, symmetric Hight_Light_G sway
- #6 characters/shun_swimsuit/f211307_0.glb: enable srgb on BA_smokeFx water layers & deduplicate doubled dioramapool_02/pos water
- #4 characters/michiru_dress/f210388_0.glb: attach official Food_Light_1 vertical steam (smoke_circle_1 + smoke_line_2) & restore Smoke_01 to original [3.13..6.58s] window
"""
import copy, json, pathlib, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save, compact
from fx_attacher import attach_effect

R = pathlib.Path(__file__).resolve().parents[1]
FX_DIR = R / '.assets/empty-furniture-fx'

# ------------------------------------------------------------------------------
# 1. #2 Megu wooden bathtub (f6301_0.glb): match Shigure Bath_Smoke_01
# ------------------------------------------------------------------------------
megu_path = R / 'characters/megu/f6301_0.glb'
doc, data = load(megu_path)
for m in doc['materials']:
    if m.get('name') == 'FX_MAT_Cafe_Bath_Smoke_02' and 'BA_smokeFx' in m.get('extras', {}):
        sf = m['extras']['BA_smokeFx']
        sf['colors']['_Color'] = [0.5566037893295288, 0.499668151140213, 0.37544500827789307, 0.6117647290229797]
        sf['floats']['_Dis_Speed_X'] = -0.1
        sf['floats']['_Dis_Speed_Y'] = 0.2
        sf['floats']['_Multiply'] = 0.55
        m['extras']['BA_renderOrder'] = 3000000010
save(megu_path, doc, data)
print('[#2] Aligned FX_MAT_Cafe_Bath_Smoke_02 on megu/f6301_0.glb to Shigure Bath_Smoke_01')

# ------------------------------------------------------------------------------
# 2. #3 & #6 Kisaki Swimsuit fancy pond (f211308_0.glb)
# ------------------------------------------------------------------------------
s2l = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
kisaki_path = R / 'characters/kisaki_swimsuit/f211308_0.glb'
doc, data = load(kisaki_path)
pond_count = 0
for m in doc['materials']:
    if m.get('name') == 'my_event093_fancypond_water':
        # Unity official _Color = [0.4575, 0.8076, 1.0, 0.0588] converted sRGB -> Linear
        m['pbrMetallicRoughness']['baseColorFactor'] = [s2l(0.4575), s2l(0.8076), s2l(1.0), 0.0588]
    cp = m.get('extras', {}).get('BA_cafeParticle')
    if not cp:
        continue
    src = cp.get('sourceName', '')
    sf = m.get('extras', {}).get('BA_smokeFx')
    wf = m.get('extras', {}).get('BA_waterFx')
    if 'indoorpond' in src.lower():
        if sf and sf.get('kind') in ('distort', 'channel', 'blend', 'mask'):
            if 'mainTexture' in sf:
                sf['mainTexture']['srgb'] = True
            if 'maskTexture' in sf:
                sf['maskTexture'].pop('srgb', None)
        if 'Build_Shadow' in src:
            cp['renderer']['m_SortingOrder'] = 4
        elif 'indoorpond_2' in src:
            cp['renderer']['m_SortingOrder'] = 1
            cp['renderer']['m_ApplyActiveColorSpace'] = True
        elif 'indoorpond_1' in src:
            cp['renderer']['m_SortingOrder'] = 0
            cp['renderer']['m_ApplyActiveColorSpace'] = True
        elif 'Hight_Light_G' in src:
            cp['renderer']['m_SortingOrder'] = -2
            vel = cp.get('particle', {}).get('VelocityModule')
            if vel and vel.get('enabled'):
                curve = vel.get('x', {}).get('maxCurve', {}).get('m_Curve', [])
                if len(curve) == 2 and curve[-1].get('time', 1.0) < 0.9:
                    curve.append({'time': 1.0, 'value': 1.0, 'inSlope': 0.0, 'outSlope': 0.0, 'weightedMode': 0, 'inWeight': 0.33333334, 'outWeight': 0.33333334})
        elif 'Hight_Light' in src:
            cp['renderer']['m_SortingOrder'] = -3
        elif 'Shadow' in src:
            cp['renderer']['m_SortingOrder'] = -4
        pond_count += 1
    elif 'Wave_Loop' in src:
        cp['renderer']['m_SortingOrder'] = 2
        if wf:
            if 'mainTexture' in wf:
                wf['mainTexture']['srgb'] = True
            if 'maskTexture' in wf:
                wf['maskTexture'].pop('srgb', None)
        pond_count += 1
save(kisaki_path, doc, data)
print(f'[#3/#6] Fixed water color, layering & sRGB on {pond_count} pond/wave materials in kisaki_swimsuit/f211308_0.glb')

# ------------------------------------------------------------------------------
# 3. #6 Shun Swimsuit diorama pool (f211307_0.glb)
# ------------------------------------------------------------------------------
shun_path = R / 'characters/shun_swimsuit/f211307_0.glb'
doc, data = load(shun_path)
srgb_fixed = 0
dedup_hidden = 0
vis = doc['scenes'][0].setdefault('extras', {}).setdefault('BA_pet_visibility', {}).setdefault('defaults', {})
dup_mat_indices = set()
SRGB_KINDS = {'blend', 'add', 'mask', 'distort', 'distortSoft', 'distort1', 'channel', 'step', 'step1', 'multiply'}
for mi, m in enumerate(doc['materials']):
    if m.get('name') == 'my_event093_dioramapool_water':
        # Unity official _DepthColor = [0.2085, 0.5477, 0.8650] converted sRGB -> Linear with _SurfaceColor.a
        m['pbrMetallicRoughness']['baseColorFactor'] = [s2l(0.2085), s2l(0.5477), s2l(0.8650), 0.43921568989753723]
    cp = m.get('extras', {}).get('BA_cafeParticle')
    if not cp:
        continue
    sf = m.get('extras', {}).get('BA_smokeFx')
    if sf and sf.get('kind') in SRGB_KINDS:
        if 'mainTexture' in sf:
            sf['mainTexture']['srgb'] = True
        if 'maskTexture' in sf:
            sf['maskTexture'].pop('srgb', None)
        srgb_fixed += 1
    src = cp.get('sourceName', '')
    if any(k in src for k in ('Out_Line_Water_Wave', 'In_Water_', 'Water_', 'Tray_', 'Tube')):
        cp['renderer']['m_ApplyActiveColorSpace'] = True
    # d02/pos duplicates Water_01..34, In_Water_01/02, Out_Line_Water_Wave already rendered by d01/pos
    if src.startswith('/FX_my_event093_dioramapool_02/pos/'):
        dup_mat_indices.add(mi)
for ni, n in enumerate(doc['nodes']):
    if 'mesh' in n:
        prims = doc['meshes'][n['mesh']].get('primitives', [])
        if any(p.get('material') in dup_mat_indices for p in prims):
            n.pop('mesh', None)
            dedup_hidden += 1
save(shun_path, doc, compact(doc, data))
print(f'[#6] Enabled sRGB on {srgb_fixed} materials and removed {dedup_hidden} duplicated d02/pos water meshes on shun_swimsuit/f211307_0.glb')

# ------------------------------------------------------------------------------
# 4. #4 Michiru Dress ramen table (f210388_0.glb): official Food_Light_1 steam
# ------------------------------------------------------------------------------
michiru_path = R / 'characters/michiru_dress/f210388_0.glb'
doc, data = load(michiru_path)
dur = max((max(doc['accessors'][s['input']].get('max', [27.87])) for a in doc.get('animations', []) for s in a.get('samplers', [])), default=27.87)
clip_name = doc['animations'][0]['name']

# Restore FX_my_event087_ramentable_Smoke_01 back to official [3.133s..6.583s] burst
for m in doc['materials']:
    cp = m.get('extras', {}).get('BA_cafeParticle')
    if cp and 'FX_my_event087_ramentable_Smoke_01' in cp.get('sourceName', ''):
        cp['control']['start'] = 3.1333333333333333
        cp['control']['duration'] = 3.45
        cp['loop'] = False
        cp['persistent'] = False
        cp['emissionPeriod'] = 2.0
        cp['period'] = 2.0
        if 'particle' in cp:
            cp['particle']['looping'] = False
            cp['particle']['lengthInSec'] = 2.0

# Attach official Food_Light_1 vertical steam (smoke_circle_1 + smoke_line_2) if not already attached
already_steam = any(
    'Food_Light_1' in m.get('extras', {}).get('BA_cafeParticle', {}).get('sourceName', '')
    for m in doc['materials']
)
if not already_steam:
    ef_src = json.loads((FX_DIR / 'source.json').read_text(encoding='utf8'))
    eff = copy.deepcopy(ef_src['effects']['my_event087_ramentable__FX_my_event087_ramentable_Food_Light_1__embedded'])
    eff['position'] = [0.0, 0.0, 0.0]
    eff['rotation'] = [0.0, 0.0, 0.0, 1.0]
    eff['scale'] = [1.0, 1.0, 1.0]
    parent_idx = next(i for i, n in enumerate(doc['nodes']) if n.get('name') == 'furniture_32_FX_my_event087_ramentable_Food_Light_1')
    res = attach_effect(
        doc, data, FX_DIR, eff, parent_idx, clip_name,
        {'start': 0.0, 'duration': float(dur), 'clipIn': 0.0, 'speed': 1.0, 'seed': 0, 'persistent': True},
        max_particles_per_emitter=48,
        namespace='ramen_steam',
    )
    print(f'[#4] Attached {res["particles"]} official Food_Light_1 vertical steam particles on michiru_dress/f210388_0.glb')
else:
    print('[#4] Food_Light_1 vertical steam already present on michiru_dress/f210388_0.glb')
save(michiru_path, doc, compact(doc, data))
