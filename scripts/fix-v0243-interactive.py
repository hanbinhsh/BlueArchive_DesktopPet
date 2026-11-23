"""Apply v0.2.43 interactive furniture fixes using official Unity assets & parameters:
- #5  characters/megu/f6301_0.glb: enable official default-ON bath steam (furniture_24_smoke)
- #6  characters/tsurugi_swimsuit/f4302_0.glb: restore 9 official FX_my_poolparty_01_b_pool_02 ripple meshes
- #17 characters/hina_swimsuit/f4301_0.glb: restore 9 official FX_my_poolparty_01_b_minipool_CH0063 ripple meshes
- #8  characters/kisaki_swimsuit/f211308_0.glb: srgb=True + distinct sortingOrder on indoorpond water layers (fixes flicker)
- #9  characters/michiru_dress/f210388_0.glb: make official FX_my_event087_ramentable_Smoke_01 loop continuously
- #10 characters/miyako_swimsuit/f210310_0.glb: lift Ground_Water_Wave above wooden deck top (Y=0.052)
"""
import pathlib, sys
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save, append_accessor, compact
from furniture_water_fx import adapt_water_fx
from source_dependencies import resolve_cached, load_cached_dependency

R = pathlib.Path(__file__).resolve().parents[1]

# ------------------------------------------------------------------------------
# 1. #5 Megu wooden bathtub (f6301_0.glb): restore all 8 official bath FX meshes
#    (water_shine, water_shine_2, water_shine_3, water_whitefoam, smoke, bubble_2,
#     bubble_3, waterfall) from official empty f6301.glb onto nodes 160..167
# ------------------------------------------------------------------------------
import copy
from glb import read_accessor, append_view

megu_path = R / 'characters/megu/f6301_0.glb'
f6301_empty_path = R / 'furniture/models/f6301.glb'
doc, data = load(megu_path)
edoc, edata = load(f6301_empty_path)
vis = doc['scenes'][0].setdefault('extras', {}).setdefault('BA_pet_visibility', {}).setdefault('defaults', {})

def copy_glb_texture(src_doc, src_bin, dst_doc, dst_bin, src_tex_idx, tex_map):
    if src_tex_idx in tex_map:
        return tex_map[src_tex_idx]
    stex = src_doc['textures'][src_tex_idx]
    simg = src_doc['images'][stex['source']]
    bv = src_doc['bufferViews'][simg['bufferView']]
    off = bv.get('byteOffset', 0)
    raw = bytes(src_bin[off:off + bv['byteLength']])
    new_img = len(dst_doc.setdefault('images', []))
    dst_doc['images'].append({'bufferView': append_view(dst_doc, dst_bin, raw), 'mimeType': simg.get('mimeType', 'image/png')})
    new_tex = {'source': new_img}
    if 'sampler' in stex:
        new_samp = len(dst_doc.setdefault('samplers', []))
        dst_doc['samplers'].append(copy.deepcopy(src_doc['samplers'][stex['sampler']]))
        new_tex['sampler'] = new_samp
    ti = len(dst_doc.setdefault('textures', []))
    dst_doc['textures'].append(new_tex)
    tex_map[src_tex_idx] = ti
    return ti

def remap_material_textures(mat_copy, src_doc, src_bin, dst_doc, dst_bin, tex_map):
    pbr = mat_copy.get('pbrMetallicRoughness', {})
    if 'baseColorTexture' in pbr:
        pbr['baseColorTexture']['index'] = copy_glb_texture(src_doc, src_bin, dst_doc, dst_bin, pbr['baseColorTexture']['index'], tex_map)
    for ext_key in ('BA_waterFx', 'BA_smokeFx'):
        fx = mat_copy.get('extras', {}).get(ext_key)
        if not isinstance(fx, dict):
            continue
        for k, v in fx.items():
            if isinstance(v, dict) and 'index' in v and isinstance(v['index'], int):
                v['index'] = copy_glb_texture(src_doc, src_bin, dst_doc, dst_bin, v['index'], tex_map)

bath_fx_names = ['water_shine', 'water_shine_2', 'water_shine_3', 'water_whitefoam', 'smoke', 'bubble_2', 'bubble_3', 'waterfall']
tex_map = {}
mat_map = {}
megu_restored = 0
for fx_name in bath_fx_names:
    src_node = next((n for n in edoc['nodes'] if n.get('name') == fx_name and 'mesh' in n), None)
    dst_idx = next((i for i, n in enumerate(doc['nodes']) if n.get('name', '').endswith('_' + fx_name) and i >= 160 and i <= 167), None)
    if src_node is None or dst_idx is None:
        continue
    if 'mesh' not in doc['nodes'][dst_idx]:
        smesh = edoc['meshes'][src_node['mesh']]
        new_prims = []
        for prim in smesh['primitives']:
            new_attrs = {}
            for attr_name, acc_idx in prim['attributes'].items():
                acc = edoc['accessors'][acc_idx]
                vals = read_accessor(edoc, edata, acc_idx)
                new_ai = append_accessor(doc, data, vals, acc['type'], acc['componentType'])
                if 'min' in acc:
                    doc['accessors'][new_ai]['min'] = list(acc['min'])
                if 'max' in acc:
                    doc['accessors'][new_ai]['max'] = list(acc['max'])
                new_attrs[attr_name] = new_ai
            idx_acc = edoc['accessors'][prim['indices']]
            idx_vals = read_accessor(edoc, edata, prim['indices'])
            new_idx_ai = append_accessor(doc, data, idx_vals, 'SCALAR', idx_acc['componentType'])
            smi = prim['material']
            if smi not in mat_map:
                mcopy = copy.deepcopy(edoc['materials'][smi])
                remap_material_textures(mcopy, edoc, edata, doc, data, tex_map)
                mat_map[smi] = len(doc['materials'])
                doc['materials'].append(mcopy)
            new_prims.append({'attributes': new_attrs, 'indices': new_idx_ai, 'material': mat_map[smi]})
        doc['nodes'][dst_idx]['mesh'] = len(doc['meshes'])
        doc['meshes'].append({'name': smesh.get('name', fx_name), 'primitives': new_prims})
    vis[str(dst_idx)] = True
    megu_restored += 1
save(megu_path, doc, compact(doc, data))
print(f'[#5] Restored {megu_restored} bath FX meshes (incl. smoke/waterfall/shine) on megu/f6301_0.glb')

# ------------------------------------------------------------------------------
# 2. #6 Tsurugi pool (f4302_0.glb) & #17 Hina minipool (f4301_0.glb) ripples
# ------------------------------------------------------------------------------
pool_env = UnityPy.load(*[str(p) for p in (R / '.assets/selected').glob('*pool_party*.bundle')])
pool_gos = {}
for o in pool_env.objects:
    if o.type.name == 'GameObject':
        go = o.read()
        pool_gos.setdefault(go.m_Name, []).append(go)


def restore_interactive_pool_ripples(glb_path, fx_prefab_name, node_matcher):
    doc, data = load(glb_path)
    vis = doc['scenes'][0].setdefault('extras', {}).setdefault('BA_pet_visibility', {}).setdefault('defaults', {})
    fx_root = pool_gos[fx_prefab_name][0]
    t_root = next(c.component.read() for c in fx_root.m_Component if c.component.deref().type.name == 'Transform')
    fx_children = {}
    for ch in t_root.m_Children:
        cgo = resolve_cached(pool_env, ch.read).m_GameObject.read()
        parts = {c.component.deref().type.name: c.component.deref() for c in cgo.m_Component}
        if 'MeshRenderer' in parts and 'MeshFilter' in parts:
            fx_children[cgo.m_Name] = (cgo, parts['MeshRenderer'].read(), parts['MeshFilter'].read())
    mat_cache = {}
    mesh_cache = {}
    restored = 0
    for ni, node in enumerate(doc['nodes']):
        child_key = node_matcher(ni, node)
        if not child_key or child_key not in fx_children or 'mesh' in node:
            continue
        _, mr, mf = fx_children[child_key]
        if not mf.m_Mesh.m_PathID or not mr.m_Materials or not mr.m_Materials[0].m_PathID:
            continue
        umesh = resolve_cached(pool_env, mf.m_Mesh.read)
        umat = resolve_cached(pool_env, mr.m_Materials[0].read)
        mname = umat.m_Name
        if mname not in mat_cache:
            existing_mi = next((i for i, m in enumerate(doc['materials']) if m.get('name') == mname and 'BA_waterFx' in m.get('extras', {})), None)
            if existing_mi is not None:
                mat_cache[mname] = existing_mi
            else:
                mat_obj = {
                    'name': mname,
                    'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0, 'roughnessFactor': 1},
                    'alphaMode': 'BLEND',
                    'doubleSided': True,
                    'extensions': {'KHR_materials_unlit': {}},
                    'extras': {'BA_depthWrite': False},
                }
                for _ in range(16):
                    try:
                        adapt_water_fx(umat, mat_obj, doc, data)
                        break
                    except FileNotFoundError as fnf:
                        load_cached_dependency(pool_env, fnf)
                mat_cache[mname] = len(doc['materials'])
                doc['materials'].append(mat_obj)
        mi = mat_cache[mname]
        mkey = (umesh.m_Name, mi)
        if mkey not in mesh_cache:
            mh = MeshHandler(umesh)
            mh.process()
            positions = [(-v[0], v[1], v[2]) for v in mh.m_Vertices]
            attrs = {'POSITION': append_accessor(doc, data, positions, 'VEC3')}
            doc['accessors'][attrs['POSITION']].update(
                min=[min(v[i] for v in positions) for i in range(3)],
                max=[max(v[i] for v in positions) for i in range(3)],
            )
            if mh.m_Normals:
                attrs['NORMAL'] = append_accessor(doc, data, [(-v[0], v[1], v[2]) for v in mh.m_Normals], 'VEC3')
            if mh.m_UV0:
                attrs['TEXCOORD_0'] = append_accessor(doc, data, [(v[0], 1 - v[1]) for v in mh.m_UV0], 'VEC2')
            prims = []
            for tris in mh.get_triangles():
                if not tris:
                    continue
                prims.append({
                    'attributes': dict(attrs),
                    'indices': append_accessor(doc, data, [(v,) for a, b, c in tris for v in (a, c, b)], 'SCALAR', 5125),
                    'material': mi,
                })
            mesh_cache[mkey] = len(doc['meshes'])
            doc['meshes'].append({'name': umesh.m_Name, 'primitives': prims})
        node['mesh'] = mesh_cache[mkey]
        vis[str(ni)] = True
        restored += 1
    save(glb_path, doc, compact(doc, data))
    return restored


def match_tsurugi(ni, node):
    nm = node.get('name', '')
    if nm.startswith('cafe_fx_') and 288 <= ni <= 296:
        parts = nm.split('_', 3)
        return parts[3] if len(parts) == 4 else None
    return None


def match_hina(ni, node):
    nm = node.get('name', '')
    if nm.startswith('furniture_') and 165 <= ni <= 173:
        parts = nm.split('_', 2)
        if len(parts) == 3:
            key = parts[2]
            return key[:-2] if key.endswith('_0') else key
    return None


n_tsurugi = restore_interactive_pool_ripples(R / 'characters/tsurugi_swimsuit/f4302_0.glb', 'FX_my_poolparty_01_b_pool_02', match_tsurugi)
print(f'[#6] Restored {n_tsurugi} pool ripple meshes on tsurugi_swimsuit/f4302_0.glb')
n_hina = restore_interactive_pool_ripples(R / 'characters/hina_swimsuit/f4301_0.glb', 'FX_my_poolparty_01_b_minipool_CH0063', match_hina)
print(f'[#17] Restored {n_hina} minipool ripple meshes on hina_swimsuit/f4301_0.glb')

# ------------------------------------------------------------------------------
# 3. #8 Kisaki Swimsuit fancy pond (f211308_0.glb): srgb + sortingOrder
# ------------------------------------------------------------------------------
kisaki_path = R / 'characters/kisaki_swimsuit/f211308_0.glb'
doc, data = load(kisaki_path)
pond_fixed = 0
for m in doc['materials']:
    cp = m.get('extras', {}).get('BA_cafeParticle')
    sf = m.get('extras', {}).get('BA_smokeFx')
    if not cp:
        continue
    src = cp.get('sourceName', '')
    if 'indoorpond' not in src.lower():
        continue
    if sf and sf.get('kind') == 'distort':
        for k in ('mainTexture', 'maskTexture'):
            if k in sf:
                sf[k]['srgb'] = True
    if 'Shadow' in src:
        cp['renderer']['m_SortingOrder'] = -2
    elif 'Hight_Light_G' in src:
        cp['renderer']['m_SortingOrder'] = 0
    elif 'Hight_Light' in src:
        cp['renderer']['m_SortingOrder'] = -1
    pond_fixed += 1
save(kisaki_path, doc, data)
print(f'[#8] Updated {pond_fixed} indoorpond particle materials on kisaki_swimsuit/f211308_0.glb')

# ------------------------------------------------------------------------------
# 4. #9 Michiru Dress ramen table (f210388_0.glb): continuous soft steam
# ------------------------------------------------------------------------------
michiru_path = R / 'characters/michiru_dress/f210388_0.glb'
doc, data = load(michiru_path)
dur = max((max(doc['accessors'][s['input']].get('max', [27.87])) for a in doc.get('animations', []) for s in a.get('samplers', [])), default=27.87)
ramen_fixed = 0
for m in doc['materials']:
    cp = m.get('extras', {}).get('BA_cafeParticle')
    if not cp:
        continue
    if 'FX_my_event087_ramentable_Smoke_01' in cp.get('sourceName', ''):
        cp['control']['start'] = 0.0
        cp['control']['duration'] = float(dur)
        cp['loop'] = True
        cp['persistent'] = True
        cp['emissionPeriod'] = 1.2
        cp['period'] = 1.2
        if 'particle' in cp:
            cp['particle']['looping'] = True
            cp['particle']['lengthInSec'] = 1.2
        ramen_fixed += 1
save(michiru_path, doc, data)
print(f'[#9] Made {ramen_fixed} ramen steam emitters continuous ({dur:.2f}s) on michiru_dress/f210388_0.glb')

# ------------------------------------------------------------------------------
# 5. #10 Miyako Swimsuit shower booth (f210310_0.glb): lift Ground_Water_Wave
# ------------------------------------------------------------------------------
miyako_path = R / 'characters/miyako_swimsuit/f210310_0.glb'
doc, data = load(miyako_path)
lifted = 0
for n in doc['nodes']:
    if 'Ground_Water_Wave' in n.get('name', ''):
        tr = list(n.get('translation', [0.0, 0.0, 0.0]))
        tr[1] = 0.052  # Just above wooden deck top surface (0.0493)
        n['translation'] = tr
        lifted += 1
save(miyako_path, doc, data)
print(f'[#10] Lifted {lifted} Ground_Water_Wave node(s) to Y=0.052 on miyako_swimsuit/f210310_0.glb')
