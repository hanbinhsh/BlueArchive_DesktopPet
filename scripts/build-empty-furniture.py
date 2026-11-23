"""Build standalone unoccupied/empty ('无人状态') furniture GLBs using official Unity
prefabs and Object_Idle timeline tracks, plus furniture/catalog.json.
"""
import copy, io, json, math, os, pathlib, re, sys
import numpy as np
import UnityPy
from UnityPy.helpers.MeshHelper import MeshHandler
from glb import load, save, read_accessor, append_accessor, append_view, compact
from furniture_geometry import restore_geometry
from rigid_geometry import rebuild_rigid_mesh
from furniture_fx import adapt_masked_fx
from furniture_water_fx import adapt_water_fx
from furniture_tint import adapt_simple_tint
from prop_materials import adapt_prop_material
from timeline_visibility import boolean_curves
from visibility import attach_visibility
from fx_attacher import attach_effect
from source_dependencies import load_cached_dependency, resolve_cached

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
export_idle = W / 'furniture-exported/idle'
export_all = W / 'furniture-exported/all'
fx_dir = W / 'empty-furniture-fx'
fx_source = json.loads((fx_dir / 'source.json').read_text(encoding='utf8')) if (fx_dir / 'source.json').exists() else {'timelines': [], 'effects': {}}
fx_by_icon = {t['icon'].lower(): t['controls'] for t in fx_source.get('timelines', [])}
out_root = R / 'furniture'
models_dir = out_root / 'models'
models_dir.mkdir(parents=True, exist_ok=True)

timelines = json.loads((W / 'furniture-timelines.json').read_text(encoding='utf8'))
tl_by_icon = {t['icon'].lower(): t for t in timelines}
idx = json.loads((W / 'furniture-index.json').read_text(encoding='utf8'))
fw = json.loads((W / 'furniture-wave16-cn.json').read_text(encoding='utf8'))
view_yaws = json.loads((R / 'scripts/furniture-view-yaw.json').read_text(encoding='utf8'))

# Only load furniture dependency bundles + racing game + cafe prefabs/materials/textures
deps = json.loads((W / 'furniture-dependencies.json').read_text(encoding='utf8'))
sel_dir = W / 'selected'
bundle_set = {str(sel_dir / n) for n in deps if (sel_dir / n).exists()}
for p in sel_dir.glob('*.bundle'):
    nl = p.name.lower()
    if nl.startswith('cafe-') or 'my_event' in nl or 'furniture' in nl or 'cafe_fx' in nl or 'shader' in nl or 'prolog' in nl or 'packages-com.unity' in nl:
        bundle_set.add(str(p))
builtins = W / 'jp/windows/.state/runtime/1.73.459696/Package/Extracted/assets/bin/Data/unity default resources'
if builtins.exists():
    bundle_set.add(str(builtins))

print(f'Loading {len(bundle_set)} furniture bundles...', flush=True)
env = UnityPy.load(*sorted(bundle_set))
gameobjects = {}
for obj in list(env.objects):
    if obj.type.name == 'GameObject':
        go = obj.read()
        gameobjects.setdefault(go.m_Name, []).append(go)
        gameobjects.setdefault(go.m_Name.lower(), []).append(go)


def renderers(go):
    found = []
    def visit(go, active=True, path=''):
        active = active and bool(go.m_IsActive)
        cur_path = (path + '/' + go.m_Name) if path else go.m_Name
        for cp in go.m_Component:
            obj = cp.component.deref()
            if obj.type.name in ('SkinnedMeshRenderer', 'MeshRenderer'):
                v = obj.read()
                found.append((go.m_Name, cur_path, v, active and bool(v.m_Enabled)))
            elif obj.type.name == 'Transform':
                for child in obj.read().m_Children:
                    visit(child.read().m_GameObject.read(), active, cur_path)
    visit(go)
    return found


def prefab(name):
    candidates = gameobjects.get(name) or gameobjects.get(name.lower())
    if not candidates:
        raise ValueError('Prefab missing: ' + name)
    directors = [go for go in candidates if any(c.component.deref().type.name == 'PlayableDirector' for c in go.m_Component)]
    if directors:
        def score(go):
            renderable = sum(bool(getattr(r, 'm_Mesh', None) and r.m_Mesh.m_PathID) for _, _, r, _ in renderers(go))
            concrete = pathlib.Path(go.object_reader.assets_file.parent.name).name.lower().startswith('cafe-')
            return renderable, concrete
        return max(directors, key=score)
    return next((go for go in candidates if '_mxload-prefabs-' in pathlib.Path(go.object_reader.assets_file.parent.name).name.lower()), candidates[0])


def exported(name):
    for root in (export_idle, export_all):
        if not root.exists():
            continue
        files = [p for p in root.rglob('*.glb') if p.stat().st_size >= 20 and re.fullmatch(re.escape(name) + r'(?:_\d+)?', p.stem, re.I)]
        if files:
            return load(max(files, key=lambda p: p.stat().st_mtime))
    raise ValueError('Export missing: ' + name)


def adapt_furniture(doc, data, icon):
    rlist = renderers(prefab(icon))
    originals = {n: r for n, _, r, _ in rlist}
    defaults_by_path = {p.lower(): v for _, p, _, v in rlist}
    defaults_by_parent = {}
    defaults = {}
    for n, p, _, v in rlist:
        parts = p.split('/')
        if len(parts) >= 2:
            defaults_by_parent[(parts[-2].lower(), n.lower())] = v
        # Keep active if ANY sibling with this name is active when falling back to flat name
        defaults[n] = defaults.get(n, False) or v
    restore_geometry(doc, data, originals, defaults)
    used = sorted({n['mesh'] for n in doc['nodes'] if 'mesh' in n})
    remap = {old: new for new, old in enumerate(used)}
    doc['meshes'] = [doc['meshes'][i] for i in used]
    for node in doc['nodes']:
        if 'mesh' in node:
            node['mesh'] = remap[node['mesh']]
    mats = {m.read().m_Name: m.read() for r in originals.values() for m in r.m_Materials if m.m_PathID}
    rebuilt = []
    indices = {}
    seen_meshes = set()
    for node in doc['nodes']:
        if 'mesh' not in node or node['mesh'] in seen_meshes:
            continue
        seen_meshes.add(node['mesh'])
        original_name = node.get('name', '')
        if original_name not in originals:
            original_name = re.sub(r'_\d+$', '', original_name)
        renderer = originals.get(original_name)
        if renderer is not None and renderer.m_Materials and not any(m.m_PathID for m in renderer.m_Materials):
            node.pop('mesh', None)
            node.pop('skin', None)
            defaults[original_name] = False
            continue
        primitives = doc['meshes'][node['mesh']]['primitives']
        for i, primitive in enumerate(primitives):
            name = doc['materials'][primitive['material']]['name']
            renderer = originals.get(original_name)
            if renderer is not None and len(renderer.m_Materials) == len(primitives):
                name = renderer.m_Materials[i].read().m_Name
            if name not in indices:
                indices[name] = len(rebuilt)
                rebuilt.append({'name': name})
            primitive['material'] = indices[name]
    doc['materials'] = rebuilt
    texcache = {}
    for mat in doc['materials']:
        original = mats.get(mat['name'])
        if original is None:
            raise ValueError('Unresolved furniture material ' + mat['name'])
        textures = dict(original.m_SavedProperties.m_TexEnvs)
        tex = textures.get('_MainTex')
        if tex and tex.m_Texture.m_PathID:
            texture = tex.m_Texture.read()
            key = (texture.object_reader.assets_file.name, texture.object_reader.path_id)
            if key not in texcache:
                png = io.BytesIO()
                texture.image.save(png, format='PNG')
                image = len(doc.setdefault('images', []))
                doc['images'].append({'bufferView': append_view(doc, data, png.getvalue()), 'mimeType': 'image/png'})
                texcache[key] = len(doc.setdefault('textures', []))
                doc['textures'].append({'source': image})
            mat['pbrMetallicRoughness'] = {'baseColorTexture': {'index': texcache[key]}, 'metallicFactor': 0, 'roughnessFactor': 1}
        elif 'baseColorTexture' not in mat.get('pbrMetallicRoughness', {}):
            colors_map = dict(original.m_SavedProperties.m_Colors)
            color = colors_map.get('_Color') or colors_map.get('_Main_Color')
            if color is None:
                mat['pbrMetallicRoughness'] = {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0, 'roughnessFactor': 1}
            else:
                mat['pbrMetallicRoughness'] = {'baseColorFactor': [max(0, min(1, v)) for v in [color.r, color.g, color.b, color.a]], 'metallicFactor': 0, 'roughnessFactor': 1}
        mat['extensions'] = {'KHR_materials_unlit': {}}
        floats = dict(original.m_SavedProperties.m_Floats)
        mat['doubleSided'] = floats.get('_Cull', 2) == 0
        blended = original.m_CustomRenderQueue >= 3000 or (floats.get('_SrcBlend') in (1, 5) and floats.get('_DstBlend') == 10)
        mat['alphaMode'] = 'MASK' if floats.get('_AlphaClip', 0) or floats.get('_AlphaClipEnable', 0) or '_ENV_CUTOUT_MODE' in original.m_ValidKeywords else 'BLEND' if blended else 'OPAQUE'
        if blended:
            color = dict(original.m_SavedProperties.m_Colors).get('_Color')
            if color:
                mat['pbrMetallicRoughness'].setdefault('baseColorFactor', [1, 1, 1, 1])[3] = max(0, min(1, color.a))
        if original.m_Name == 'my_event090_electronicgate_glass':
            tint = dict(original.m_SavedProperties.m_Colors)['_Tint']
            mat['pbrMetallicRoughness']['baseColorFactor'] = [tint.r, tint.g, tint.b, tint.a]
            mat['alphaMode'] = 'BLEND'
            mat['extras'] = {'BA_depthWrite': False, 'BA_sourceColorProperty': '_Tint'}
        shader = original.m_Shader
        external = original.object_reader.assets_file.externals[shader.m_FileID - 1].path.lower() if shader.m_FileID else ''
        if shader.m_PathID == -1388563276506995367 and 'cab-38d7f184c16228480d78cd7ea10cae27' in external:
            spec = {
                'floats': dict(original.m_SavedProperties.m_Floats),
                'colors': {k: [v.r, v.g, v.b, v.a] for k, v in original.m_SavedProperties.m_Colors},
            }
            for slot, t in original.m_SavedProperties.m_TexEnvs:
                if slot not in ['_FoamMaskTex', '_FoamTex', '_WaveTex'] or not t.m_Texture.m_PathID:
                    continue
                texture = resolve_cached(env, t.m_Texture.read)
                buf = io.BytesIO()
                texture.image.save(buf, format='PNG')
                im = len(doc.setdefault('images', []))
                doc['images'].append({'bufferView': append_view(doc, data, buf.getvalue()), 'mimeType': 'image/png'})
                sampler = len(doc.setdefault('samplers', []))
                wrap = lambda x: 10497 if x == 0 else 33648 if x == 2 else 33071
                doc['samplers'].append({'wrapS': wrap(texture.m_TextureSettings.m_WrapU), 'wrapT': wrap(texture.m_TextureSettings.m_WrapV), 'magFilter': 9729, 'minFilter': 9987})
                ix = len(doc.setdefault('textures', []))
                doc['textures'].append({'source': im, 'sampler': sampler})
                spec[slot] = {'index': ix, 'srgb': texture.m_ColorSpace == 1, 'st': [t.m_Scale.x, t.m_Scale.y, t.m_Offset.x, t.m_Offset.y]}
            mat['alphaMode'] = 'BLEND'
            if all(k in spec for k in ['_FoamMaskTex', '_FoamTex', '_WaveTex']):
                queue = original.m_CustomRenderQueue if original.m_CustomRenderQueue >= 0 else 3000
                mat['pbrMetallicRoughness'] = {'baseColorFactor': [1, 1, 1, 1], 'roughnessFactor': 1, 'metallicFactor': 0}
                mat['extras'] = {
                    'BA_waterSurface': True,
                    'BA_sourceShader': 'MX/Water',
                    'BA_sourceColorProperty': '_BaseColor',
                    'BA_poolWater': spec,
                    'BA_depthWrite': True,
                    'BA_sourceRenderQueue': queue,
                    'BA_renderOrder': queue * 1000000,
                }
            else:
                color = dict(original.m_SavedProperties.m_Colors)['_BaseColor']
                mat['pbrMetallicRoughness']['baseColorFactor'] = [color.r, color.g, color.b, color.a]
                mat['extras'] = {'BA_waterSurface': True, 'BA_sourceShader': 'MX/Water', 'BA_sourceColorProperty': '_BaseColor'}
        if shader.m_PathID == -1189838917732900529:
            # Unity water shader colors are authored in sRGB; glTF baseColorFactor requires Linear RGB.
            colors_map = dict(original.m_SavedProperties.m_Colors)
            s2l = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
            if original.m_Name == 'my_event093_fancypond_water' and '_Color' in colors_map:
                c = colors_map['_Color']
                mat['pbrMetallicRoughness']['baseColorFactor'] = [s2l(c.r), s2l(c.g), s2l(c.b), c.a]
            elif '_DepthColor' in colors_map and '_SurfaceColor' in colors_map:
                dc, sc = colors_map['_DepthColor'], colors_map['_SurfaceColor']
                mat['pbrMetallicRoughness']['baseColorFactor'] = [s2l(dc.r), s2l(dc.g), s2l(dc.b), sc.a]
            else:
                c = colors_map['_SurfaceColor']
                mat['pbrMetallicRoughness']['baseColorFactor'] = [s2l(c.r), s2l(c.g), s2l(c.b), c.a]
            mat['alphaMode'] = 'BLEND'
            mat['extras'] = {'BA_waterSurface': True}
        if shader.m_PathID == -8245771139842610876 and 'cab-428091522b4007f213bf16532c4528a1' in external:
            mat['extras'] = {'BA_nonVisual': True, 'BA_sourceShader': 'FX/Stencil/Mask Simple', 'BA_stencil': {'mode': 'mask', 'ref': int(floats['_StencilIndex']), 'order': original.m_CustomRenderQueue - 2000}}
            mat['pbrMetallicRoughness']['baseColorFactor'] = [1, 1, 1, 0]
            mat['alphaMode'] = 'BLEND'
        if shader.m_PathID == 4108838956398087977 and 'cab-38d7f184c16228480d78cd7ea10cae27' in external:
            mat['extras'] = {'BA_sourceShader': 'MX/E-CafeStencil', 'BA_stencil': {'mode': 'not-equal', 'ref': int(floats['_StencilIndex']), 'order': original.m_CustomRenderQueue - 2000}}
        if mat['alphaMode'] == 'MASK':
            mat['alphaCutoff'] = floats.get('_Cutoff', .5)
        adapt_masked_fx(original, mat, doc, data)
        adapt_water_fx(original, mat, doc, data)
        adapt_simple_tint(original, mat)
        adapt_prop_material(mat)
        if original.m_Name == 'FX_my_event062_icepool_01':
            mat.setdefault('extras', {})['BA_depthWrite'] = False
        if original.m_Name == 'FX_MAT_Wall_Stretch_Line_01':
            mat['alphaMode'] = 'BLEND'
            mat['doubleSided'] = True
            mat.setdefault('pbrMetallicRoughness', {})['baseColorFactor'] = [0.78, 0.88, 1.0, 0.14]
            mat.setdefault('extras', {})['BA_depthWrite'] = False
            mat['extras']['BA_renderOrder'] = 12
        if original.m_Name == 'FX_MAT_Cafe_Bath_Smoke_02' and 'BA_smokeFx' in mat.get('extras', {}):
            # #2 柏木治愈套装浴缸: match official Shigure Bath_Smoke_01 opacity/speed & stable render order
            sf_b = mat['extras']['BA_smokeFx']
            sf_b['colors']['_Color'] = [0.5566037893295288, 0.499668151140213, 0.37544500827789307, 0.6117647290229797]
            sf_b['floats']['_Dis_Speed_X'] = -0.1
            sf_b['floats']['_Dis_Speed_Y'] = 0.2
            sf_b['floats']['_Multiply'] = 0.55
            mat['extras']['BA_renderOrder'] = 3000000010
    # Convert stencil-portal interior materials from not-equal ref=4 -> equal ref=7 when mask ref=7 is present
    has_hole7 = any(
        m.get('extras', {}).get('BA_stencil', {}).get('mode') == 'mask' and m['extras']['BA_stencil'].get('ref') == 7
        for m in doc['materials']
    )
    if has_hole7:
        for m in doc['materials']:
            st = m.get('extras', {}).get('BA_stencil')
            if st and st.get('mode') == 'not-equal' and st.get('ref') == 4:
                st['mode'] = 'equal'
                st['ref'] = 7
    # #13 夏日色彩水枪架 (my_event081_watergunstand): restore full 8,450+96 tris (wire net!)
    if icon.lower() == 'my_event081_watergunstand':
        smr = originals.get('my_event081_watergunstand')
        if smr is not None and smr.object_reader.type.name == 'SkinnedMeshRenderer' and smr.m_Mesh.m_PathID:
            node_rg = next((n for n in doc['nodes'] if 'mesh' in n and 'skin' in n and n.get('name', '').startswith('my_event081_watergunstand')), None)
            if node_rg is not None:
                mh = MeshHandler(resolve_cached(env, smr.m_Mesh.read))
                mh.process()
                skin_rg = doc['skins'][node_rg['skin']]
                joint_names = [doc['nodes'][ni].get('name', '') for ni in skin_rg['joints']]
                remap = [joint_names.index(resolve_cached(env, bp.read).m_GameObject.read().m_Name) for bp in smr.m_Bones]
                rebuild_rigid_mesh(doc, data, node_rg, smr, mh, remap, weighted=True)
    for mesh in doc.get('meshes', []):
        for p in mesh['primitives']:
            p['attributes'].pop('COLOR_0', None)
    return defaults, defaults_by_path, defaults_by_parent


def restore_pool_ripples(doc, data, vis_defaults, fx_prefab_name):
    """Attach official Unity MeshRenderer ripple rings from FX_my_poolparty_* onto matching pool GLB nodes."""
    gos = [go for go in gameobjects.get(fx_prefab_name, [])]
    if not gos:
        return 0
    fx_root = gos[0]
    fx_children = {}
    t_root = next(c.component.read() for c in fx_root.m_Component if c.component.deref().type.name == 'Transform')
    for ch in t_root.m_Children:
        cgo = resolve_cached(env, ch.read).m_GameObject.read()
        parts = {c.component.deref().type.name: c.component.deref() for c in cgo.m_Component}
        if 'MeshRenderer' in parts and 'MeshFilter' in parts:
            fx_children[cgo.m_Name] = (cgo, parts['MeshRenderer'].read(), parts['MeshFilter'].read())
    restored = 0
    mat_idx_cache = {}
    mesh_idx_cache = {}
    for ni, node in enumerate(doc['nodes']):
        nm = node.get('name', '')
        if nm not in fx_children or 'mesh' in node:
            continue
        cgo, mr, mf = fx_children[nm]
        if not mf.m_Mesh.m_PathID or not mr.m_Materials or not mr.m_Materials[0].m_PathID:
            continue
        umesh = resolve_cached(env, mf.m_Mesh.read)
        umat = resolve_cached(env, mr.m_Materials[0].read)
        mname = umat.m_Name
        if mname not in mat_idx_cache:
            existing_mi = next((i for i, m in enumerate(doc['materials']) if m.get('name') == mname and 'BA_waterFx' in m.get('extras', {})), None)
            if existing_mi is not None:
                mat_idx_cache[mname] = existing_mi
            else:
                mat_obj = {
                    'name': mname,
                    'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0, 'roughnessFactor': 1},
                    'alphaMode': 'BLEND',
                    'doubleSided': True,
                    'extensions': {'KHR_materials_unlit': {}},
                    'extras': {'BA_depthWrite': False},
                }
                adapt_water_fx(umat, mat_obj, doc, data)
                mat_idx_cache[mname] = len(doc['materials'])
                doc['materials'].append(mat_obj)
        mi = mat_idx_cache[mname]
        mesh_key = (umesh.m_Name, mi)
        if mesh_key not in mesh_idx_cache:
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
            mesh_idx_cache[mesh_key] = len(doc['meshes'])
            doc['meshes'].append({'name': umesh.m_Name, 'primitives': prims})
        node['mesh'] = mesh_idx_cache[mesh_key]
        vis_defaults[str(ni)] = True
        restored += 1
    return restored


def interpolate(times, values, t, method, rotation):
    idx = np.maximum(0, np.searchsorted(times, t, side='right') - 1)
    nxt = np.minimum(idx + 1, len(times) - 1)
    span = times[nxt] - times[idx]
    u = np.clip((t - times[idx]) / np.where(span == 0, 1, span), 0, 1)[:, None]
    if method == 'CUBICSPLINE':
        a, b = values[idx * 3 + 1], values[nxt * 3 + 1]
        result = (2 * u**3 - 3 * u**2 + 1) * a + (u**3 - 2 * u**2 + u) * span[:, None] * values[idx * 3 + 2] + (-2 * u**3 + 3 * u**2) * b + (u**3 - u**2) * span[:, None] * values[nxt * 3]
    elif method == 'STEP':
        result = values[idx]
    else:
        a, b = values[idx], values[nxt]
        if rotation:
            b = np.where((a * b).sum(axis=1)[:, None] < 0, -b, b)
        result = a * (1 - u) + b * u
    if rotation:
        result /= np.maximum(np.linalg.norm(result, axis=1)[:, None], 1e-12)
    return result


def bake_tracks(doc, data, tracks, duration):
    animation = {'name': 'idle', 'channels': [], 'samplers': []}
    channels = {}
    for track in tracks:
        for segment in sorted(track['clips'], key=lambda c: c['start']):
            clip = next((a for a in doc.get('animations', []) if a['name'].split('--')[0] == segment['name']), None)
            if not clip:
                continue
            for ch in clip['channels']:
                key = (ch['target']['node'], ch['target']['path'])
                if key[1] == 'weights':
                    continue
                channels.setdefault(key, []).append((segment, clip['samplers'][ch['sampler']]))
    for (node, kind), items in channels.items():
        times = np.unique(np.array([0., duration] + [i / 30 for i in range(math.ceil(duration * 30))]))
        size = 4 if kind == 'rotation' else 3
        values = np.tile(np.array(doc['nodes'][node].get(kind, {'rotation': [0, 0, 0, 1], 'translation': [0, 0, 0], 'scale': [1, 1, 1]}[kind])), (len(times), 1)).astype(float)
        for k, (segment, sampler) in enumerate(items):
            start = max(0, segment['start'])
            seg_end = segment['start'] + segment['duration']
            next_start = items[k + 1][0]['start'] if k + 1 < len(items) else duration + 1
            mask = (times >= start - 1e-8) & (times <= next_start + 1e-8)
            local = (np.minimum(times[mask], seg_end) - segment['start']) * segment['speed'] + segment['clipIn']
            st = np.array(read_accessor(doc, data, sampler['input']))[:, 0]
            sv = np.array(read_accessor(doc, data, sampler['output']))
            values[mask] = interpolate(st, sv, local, sampler.get('interpolation', 'LINEAR'), kind == 'rotation')
        ai = append_accessor(doc, data, [(float(t),) for t in times], 'SCALAR')
        doc['accessors'][ai]['min'] = [float(times[0])]
        doc['accessors'][ai]['max'] = [float(times[-1])]
        bi = append_accessor(doc, data, values.tolist(), 'VEC4' if size == 4 else 'VEC3')
        animation['channels'].append({'sampler': len(animation['samplers']), 'target': {'node': node, 'path': kind}})
        animation['samplers'].append({'input': ai, 'output': bi, 'interpolation': 'LINEAR'})
    return animation


def make_static_clip(doc, data, duration=1.0):
    root_node = doc['scenes'][0]['nodes'][0]
    tr = doc['nodes'][root_node].get('translation', [0.0, 0.0, 0.0])
    ai = append_accessor(doc, data, [(0.0,), (float(duration),)], 'SCALAR')
    doc['accessors'][ai]['min'] = [0.0]
    doc['accessors'][ai]['max'] = [float(duration)]
    bi = append_accessor(doc, data, [list(tr), list(tr)], 'VEC3')
    return {'name': 'idle', 'channels': [{'sampler': 0, 'target': {'node': root_node, 'path': 'translation'}}], 'samplers': [{'input': ai, 'output': bi, 'interpolation': 'LINEAR'}]}


SUBCAT_LABELS = {
    'Table': '桌子',
    'Chair': '椅子',
    'Prop': '摆件',
    'HomeAppliance': '家电',
    'WallDecoration': '壁饰',
    'Bed': '床铺',
    'Closet': '柜子',
}

# Collect all unique cafe furniture targets: from furniture-index.json + fevent097_racinggame
items = {}
for e in idx.get('entries', []):
    fid = f"f{e['furnitureId']}"
    if fid not in items:
        fw_info = fw.get(str(e['furnitureId']), {})
        items[fid] = {
            'id': fid,
            'numericId': str(e['furnitureId']),
            'name': e.get('name') or fw_info.get('Name') or fid,
            'icon': e['icon'],
            'category': fw_info.get('Category', 'Furnitures'),
            'subCategory': fw_info.get('SubCategory', 'Prop'),
            'yaw': math.pi * view_yaws.get(str(e['furnitureId']), 0.75),
        }

# Add fevent097_racinggame
if 'fevent097_racinggame' not in items:
    items['fevent097_racinggame'] = {
        'id': 'fevent097_racinggame',
        'numericId': 'event097_racinggame',
        'name': '赛车游戏机',
        'icon': 'my_event097_racinggame',
        'category': 'Furnitures',
        'subCategory': 'HomeAppliance',
        'yaw': math.pi * 0.75,
    }

# Also fill in more representative yaw from installed character furniture if default
installed_yaws = {}
for cj in (R / 'characters').glob('*/character.json'):
    d = json.loads(cj.read_text(encoding='utf8'))
    for f in d.get('furniture', []):
        base = f['id'].rsplit('_', 1)[0] if '_' in f['id'] and f['id'].rsplit('_', 1)[1].isdigit() else f['id']
        if base in items and f.get('yaw') is not None and base not in installed_yaws:
            installed_yaws[base] = f['yaw']

existing_catalog = {e['id']: e for e in json.loads((out_root / 'catalog.json').read_text(encoding='utf8'))} if (out_root / 'catalog.json').exists() else {}
force = '--force' in sys.argv
only_ids = {a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--only=')}
catalog = []
ok = 0
failed = []
for fid, info in sorted(items.items()):
    icon = info['icon']
    filename = f'{fid}.glb'
    if only_ids and fid not in only_ids:
        if fid in existing_catalog:
            catalog.append(existing_catalog[fid])
            ok += 1
        continue
    if not force and not only_ids and fid in existing_catalog and (models_dir / filename).exists():
        catalog.append(existing_catalog[fid])
        ok += 1
        continue
    try:
        for _attempt in range(16):
            try:
                doc, data = exported(icon)
                fdefaults, fdefaults_path, fdefaults_parent = adapt_furniture(doc, data, icon)
                break
            except FileNotFoundError as fnf:
                load_cached_dependency(env, fnf)
        else:
            raise RuntimeError('Exceeded 16 cached CAB retries for ' + icon)
        tl = tl_by_icon.get(icon.lower())
        idle_tracks = [tr for tr in (tl['tracks'] if tl else []) if tr.get('parents') and tr['parents'][0] == 'Object_Idle' and tr.get('binding')]
        baked_meta_clips = []
        raw_meta = doc['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])
        if idle_tracks:
            duration = max(c['start'] + c['duration'] for tr in idle_tracks for c in tr['clips'])
            duration = max(duration, 0.333)
            anim = bake_tracks(doc, data, idle_tracks, duration)
            if not anim['channels']:
                # Fallback to exported *_Idle clip if track clip name differed
                idle_clip = next((a for a in doc.get('animations', []) if a['name'].split('--')[0].lower().endswith('_idle')), None)
                if idle_clip:
                    duration = max((float(doc['accessors'][s['input']].get('max', [duration])[0]) for s in idle_clip['samplers']), default=duration)
                    anim = copy.deepcopy(idle_clip)
                    anim['name'] = 'idle'
                else:
                    anim = make_static_clip(doc, data, duration)
            # Combine boolean m_IsActive curves from Object_Idle track clips
            combined_curves = []
            for tr in idle_tracks:
                try:
                    combined_curves.extend(boolean_curves(raw_meta, tr))
                except Exception:
                    pass
            baked_meta_clips = [{'track': 'idle', 'name': 'idle', 'events': [], 'unity_curves': combined_curves}]
        else:
            idle_clip = next((a for a in doc.get('animations', []) if a['name'].split('--')[0].lower().endswith('_idle')), None)
            if idle_clip:
                duration = max((float(doc['accessors'][s['input']].get('max', [1.0])[0]) for s in idle_clip['samplers']), default=1.0)
                duration = max(duration, 0.333)
                anim = copy.deepcopy(idle_clip)
                anim['name'] = 'idle'
            else:
                duration = 1.0
                anim = make_static_clip(doc, data, duration)

        # Build parent map to resolve exact node paths for visibility defaults (avoids FX_... vs FX_..._Play collisions)
        parent_of = {}
        for pi, pn in enumerate(doc['nodes']):
            for ch in pn.get('children', []):
                parent_of[ch] = pi

        def node_path_of(idx):
            parts = []
            cur = idx
            while cur is not None:
                parts.append(doc['nodes'][cur].get('name', ''))
                cur = parent_of.get(cur)
            return '/'.join(reversed(parts))

        vis_defaults = {}
        for i, n in enumerate(doc['nodes']):
            name = n.get('name', '')
            original = name if name in fdefaults else re.sub(r'_\d+$', '', name)
            npath = node_path_of(i).lower()
            pidx = parent_of.get(i)
            pname = doc['nodes'][pidx].get('name', '').lower() if pidx is not None else ''
            # Check exact path match (suffix match handles root name differences)
            matched = None
            if npath in fdefaults_path:
                matched = fdefaults_path[npath]
            else:
                # Strip numeric glTF disambiguation suffix on leaf
                npath_clean = re.sub(r'_\d+$', '', npath)
                for fp, fv in fdefaults_path.items():
                    if fp == npath_clean or fp.endswith('/' + npath) or fp.endswith('/' + npath_clean):
                        matched = fv
                        break
            if matched is None and (pname, original.lower()) in fdefaults_parent:
                matched = fdefaults_parent[(pname, original.lower())]
            if matched is None and original in fdefaults:
                matched = fdefaults[original]
            if matched is not None:
                vis_defaults[str(i)] = matched
            # #7 传统格子落地窗 (f203303) & global: never show leaked student Halo meshes in empty mode
            if 'halo' in name.lower():
                vis_defaults[str(i)] = False

        # #6 & #15: restore official Unity MeshRenderer ripple meshes on poolparty large pool & minipool
        if icon.lower() == 'my_poolparty_01_b_pool':
            restore_pool_ripples(doc, data, vis_defaults, 'FX_my_poolparty_01_b_pool_02')
        elif icon.lower() == 'my_poolparty_01_b_minipool':
            restore_pool_ripples(doc, data, vis_defaults, 'FX_my_poolparty_01_b_minipool')

        # #12 (f210356 万魔殿公告板) & #17 (f1105 撞色双层花盆): strip erroneous rotation channel on *_Mesh wrapper above bone_root
        mesh_wrappers = {
            ni for ni, n in enumerate(doc['nodes'])
            if n.get('name', '').endswith('_Mesh') and any(doc['nodes'][c].get('name') == 'bone_root' for c in n.get('children', []))
        }
        if mesh_wrappers and anim.get('channels'):
            anim['channels'] = [
                ch for ch in anim['channels']
                if not (ch['target']['node'] in mesh_wrappers and ch['target']['path'] == 'rotation')
            ]

        # #11 (f210372 随地游水泳池): sync FX_D1/D2/D3 water ripples XY translation to bone_duck01/02/03
        if icon.lower() == 'my_event081_pool':
            node_idx_by_name = {n.get('name'): i for i, n in enumerate(doc['nodes'])}
            for duck_n, fx_n in [('bone_duck01', 'FX_D1'), ('bone_duck02', 'FX_D2'), ('bone_duck03', 'FX_D3')]:
                di, fi = node_idx_by_name.get(duck_n), node_idx_by_name.get(fx_n)
                if di is None or fi is None:
                    continue
                dch = next((c for c in anim['channels'] if c['target']['node'] == di and c['target']['path'] == 'translation'), None)
                if dch is None:
                    continue
                dsamp = anim['samplers'][dch['sampler']]
                dvals = np.array(read_accessor(doc, data, dsamp['output']), dtype=float)
                fvals = dvals.copy()
                fvals[:, 2] = 0.206  # Official water surface height matching kikyou_swimsuit/f210372_0.glb
                bi = append_accessor(doc, data, fvals.tolist(), 'VEC3')
                si = len(anim['samplers'])
                anim['samplers'].append({'input': dsamp['input'], 'output': bi, 'interpolation': dsamp.get('interpolation', 'LINEAR')})
                anim['channels'] = [c for c in anim['channels'] if not (c['target']['node'] == fi and c['target']['path'] == 'translation')]
                anim['channels'].append({'sampler': si, 'target': {'node': fi, 'path': 'translation'}})

        extras = doc['scenes'][0].setdefault('extras', {})
        extras['BAAD_unity_animation'] = {'clips': baked_meta_clips, 'schema_version': 0}
        extras['BA_pet_visibility'] = {'defaults': vis_defaults, 'clips': {}}
        if baked_meta_clips and baked_meta_clips[0]['unity_curves']:
            try:
                attach_visibility(doc, [])
                extras['BA_pet_visibility']['defaults'] = vis_defaults
            except Exception:
                extras['BA_pet_visibility'] = {'defaults': vis_defaults, 'clips': {}}

        # Attach official Object_Idle / embedded prefab FX if present
        controls = fx_by_icon.get(icon.lower(), [])
        fx_count = 0
        if controls:
            mat_templates = {m['name']: copy.deepcopy(m) for m in doc.get('materials', []) if m.get('name')}
            tex_cache = {}
            m_cache = {}
            for ctrl in controls:
                eff = fx_source['effects'].get(ctrl['prefab'])
                if not eff:
                    continue
                eff_to_attach = eff
                cands = []
                # #4 (f1100 白色咖啡桌) & #17: bind EmbeddedPrefabFX directly to its own existing GLB node
                # so it inherits the exact parent transform (including -90° X mesh parent rotations)
                if ctrl.get('embedded') and ctrl.get('nodeName'):
                    own = ctrl['nodeName']
                    cands = [i for i, n in enumerate(doc['nodes']) if n.get('name') == own]
                    if not cands:
                        cands = [i for i, n in enumerate(doc['nodes']) if n.get('name', '').lower() == own.lower()]
                    if cands:
                        eff_to_attach = copy.deepcopy(eff)
                        eff_to_attach['position'] = [0.0, 0.0, 0.0]
                        eff_to_attach['rotation'] = [0.0, 0.0, 0.0, 1.0]
                        eff_to_attach['scale'] = [1.0, 1.0, 1.0]
                if not cands:
                    binding = ctrl['binding'].strip('[]')
                    cands = [i for i, n in enumerate(doc['nodes']) if n.get('name') == binding]
                    if not cands:
                        cands = [i for i, n in enumerate(doc['nodes']) if n.get('name', '').lower() == binding.lower()]
                    if len(cands) > 1:
                        no_mesh = [i for i in cands if 'mesh' not in doc['nodes'][i]]
                        if no_mesh:
                            cands = no_mesh
                if not cands:
                    cands = [doc['scenes'][0]['nodes'][0]]
                ctrl_copy = {**ctrl, 'duration': max(float(ctrl.get('duration', duration)), duration)}
                res = attach_effect(
                    doc, data, fx_dir, eff_to_attach, cands[0], 'idle', ctrl_copy,
                    material_templates=mat_templates,
                    texture_cache=tex_cache,
                    mesh_cache=m_cache,
                    max_particles_per_emitter=48,
                    namespace='idle_fx',
                )
                fx_count += res['particles']

        # Post-FX material polish matching interactive furniture fixes
        for m in doc.get('materials', []):
            cp = m.get('extras', {}).get('BA_cafeParticle')
            if not cp:
                continue
            mname = cp.get('material', {}).get('name', '')
            src = cp.get('sourceName', '')
            if mname == 'FX_MAT_Gra_W_30':
                m['alphaMode'] = 'BLEND'
                m['doubleSided'] = True
                m['extras']['BA_depthWrite'] = False
            elif icon.lower() == 'my_sunshineresort_01_pool_01' and 'FX_my_sunshineresort_01_pool_01' in src and 'BA_smokeFx' in m.get('extras', {}):
                # #14 阳光花水池: match translucent turquoise opacity of yukari_swimsuit/f13302_0.glb
                m['extras']['BA_smokeFx']['colors']['_Main_Color'][3] = 0.19
            elif icon.lower() == 'my_event093_fancypond':
                # #3 & #6 风趣的桥与池塘: preserve exact Unity m_SortingFudge bottom-to-top layering
                # (Build_Shadow fudge=-40 ON TOP, Wave_Loop fudge=-11, indoorpond_1/2 fudge=-10,
                #  Shadow/Hight_Light/Hight_Light_G fudge=+50 underneath) so layers never flip or flash white.
                # Keep maskTexture linear (no sRGB) so step/coverage masks aren't gamma-crushed.
                # Decode sRGB startColor to Linear before Linear->sRGB output encoding to avoid double-gamma washout.
                sf_p = m.get('extras', {}).get('BA_smokeFx')
                if sf_p and 'maskTexture' in sf_p:
                    sf_p['maskTexture'].pop('srgb', None)
                if 'indoorpond_1' in src or 'indoorpond_2' in src:
                    cp['renderer']['m_ApplyActiveColorSpace'] = True
                if 'Build_Shadow' in src:
                    cp['renderer']['m_SortingOrder'] = 4
                elif 'Wave_Loop' in src:
                    cp['renderer']['m_SortingOrder'] = 2
                    wf = m.get('extras', {}).get('BA_waterFx')
                    if wf:
                        if 'mainTexture' in wf:
                            wf['mainTexture']['srgb'] = True
                        if 'maskTexture' in wf:
                            wf['maskTexture'].pop('srgb', None)
                elif 'indoorpond_2' in src:
                    cp['renderer']['m_SortingOrder'] = 1
                elif 'indoorpond_1' in src:
                    cp['renderer']['m_SortingOrder'] = 0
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
            elif icon.lower() == 'my_event093_dioramapool':
                sf_d = m.get('extras', {}).get('BA_smokeFx')
                if sf_d and 'maskTexture' in sf_d:
                    sf_d['maskTexture'].pop('srgb', None)
                if any(k in src for k in ('Out_Line_Water_Wave', 'In_Water_', 'Water_', 'Tray_')):
                    cp['renderer']['m_ApplyActiveColorSpace'] = True
            elif icon.lower() == 'my_event095_divingpool':
                m['extras']['BA_clipStencil'] = 7

        extras['BA_furniture'] = {'id': fid, 'sourceTimeline': icon, 'empty': True, 'duration': duration, 'fxParticles': fx_count}
        doc['animations'] = [anim]
        doc['extensionsUsed'] = list(set(doc.get('extensionsUsed', []) + ['KHR_materials_unlit']))

        filename = f'{fid}.glb'
        save(models_dir / filename, doc, compact(doc, data))
        yaw = installed_yaws.get(fid, info['yaw'])
        catalog.append({
            'id': fid,
            'name': info['name'],
            'category': info['category'],
            'subCategory': info['subCategory'],
            'subCategoryLabel': SUBCAT_LABELS.get(info['subCategory'], '摆件'),
            'model': filename,
            'clip': 'idle',
            'duration': round(duration, 4),
            'yaw': yaw,
            'sourceTimeline': icon,
        })
        ok += 1
        if ok % 30 == 0:
            print(f'  Built {ok}/{len(items)} empty furniture GLBs...', flush=True)
    except Exception as ex:
        import traceback; traceback.print_exc()
        failed.append((fid, icon, str(ex)))
        print(f'FAIL {fid} ({icon}): {ex}', flush=True)

(out_root / 'catalog.json').write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding='utf8')
total_mb = sum(p.stat().st_size for p in models_dir.glob('*.glb')) / (1024 * 1024)
print(f'DONE: {ok}/{len(items)} empty furniture built ({total_mb:.1f} MB total), failed={len(failed)}', flush=True)
if failed:
    for f in failed:
        print('  FAILED:', f)
