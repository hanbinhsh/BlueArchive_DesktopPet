"""Build missing official multi-seat simultaneous furniture interactions:
- f207314 祈祷椅（三人）: sakurako + mari + hinata (RequiredTrack_10061 + AddTrack_23008 + AddTrack_10036)
- f207312 茶话会桌子（三人）: nagisa + mika + seia (MakeTrack_20024 + MakeTrack_10110)
- f19307 千禧年双人书桌（双人）: asuna_uniform + karin_uniform (MakeTrack_10112 + MakeTrack_26014)
- f211303 作战桌（三人）: niko + kurumi + otogi (MakeTrack_10139 + MakeTrack_10140 + MakeTrack_16020)
"""
import copy, io, json, math, os, pathlib, re, subprocess, sys
import numpy as np
import UnityPy
from glb import load, save, read_accessor, append_accessor, append_view, compact
from mouth_events import mouth_events
from visibility import attach_visibility
from timeline_visibility import boolean_curves
from furniture_geometry import restore_geometry
from furniture_fx import adapt_masked_fx
from furniture_water_fx import adapt_water_fx
from furniture_tint import adapt_simple_tint
from prop_materials import adapt_prop_material
from renderer_event_layout import renderer_event_layout

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
export = W / 'furniture-exported/all'

profiles = json.loads((W / 'furniture-profiles.json').read_text(encoding='utf8'))
timelines = json.loads((W / 'furniture-timelines.json').read_text(encoding='utf8'))

NEEDED_KEYS = [
    'prayerchair', 'teapartytable', 'millenniumlounge_01_desk_02', 'strategytable',
    'sakurako_original', 'mari_original', 'hinata_original', 'nagisa_original',
    'ch0069', 'ch0070', 'ch0281', 'ch0282', 'ch0172', 'ch0173', 'ch0174',
    'shader', 'prolog', 'packages-com.unity', 'commontexture', 'commonmaterial', 'mx-characters-common', 'cafe-common',
    'cafe-_mxload-prefabs', 'event20', 'event15', 'event091', 'millenniumlounge',
]
source_files = [
    str(p) for p in (W / 'selected').glob('*.bundle')
    if any(k in p.name.lower() for k in NEEDED_KEYS)
]
builtins = W / 'jp/windows/.state/runtime/1.73.459696/Package/Extracted/assets/bin/Data/unity default resources'
if builtins.exists():
    source_files.append(str(builtins))
print(f'Loading {len(source_files)} bundles...', flush=True)
env = UnityPy.load(*source_files)
gameobjects = {}
for obj in list(env.objects):
    if obj.type.name == 'GameObject':
        go = obj.read()
        gameobjects.setdefault(go.m_Name, []).append(go)


def renderers(go):
    found = []
    def visit(go, active=True):
        active = active and bool(go.m_IsActive)
        for cp in go.m_Component:
            obj = cp.component.deref()
            if obj.type.name in ('SkinnedMeshRenderer', 'MeshRenderer'):
                v = obj.read()
                found.append((go.m_Name, v, active and bool(v.m_Enabled)))
            elif obj.type.name == 'Transform':
                for child in obj.read().m_Children:
                    visit(child.read().m_GameObject.read(), active)
    visit(go)
    return found


def prefab(name):
    candidates = gameobjects[name]
    directors = [go for go in candidates if any(c.component.deref().type.name == 'PlayableDirector' for c in go.m_Component)]
    if directors:
        def score(go):
            renderable = sum(bool(getattr(r, 'm_Mesh', None) and r.m_Mesh.m_PathID) for _, r, _ in renderers(go))
            concrete = pathlib.Path(go.object_reader.assets_file.parent.name).name.lower().startswith('cafe-')
            return renderable, concrete
        return max(directors, key=score)
    return next((go for go in candidates if '_mxload-prefabs-' in pathlib.Path(go.object_reader.assets_file.parent.name).name.lower()), candidates[0])


def exported(name):
    files = [p for p in export.rglob(name + '*.glb') if p.stat().st_size >= 20 and re.fullmatch(re.escape(name) + r'(?:_\d+)?', p.stem)]
    if not files:
        raise ValueError('Export missing: ' + name)
    return load(max(files, key=lambda p: p.stat().st_mtime))


def adapt_furniture(doc, data, icon):
    originals = {n: r for n, r, _ in renderers(prefab(icon))}
    defaults = {n: v for n, _, v in renderers(prefab(icon))}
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
        original = mats[mat['name']]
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
        if mat['alphaMode'] == 'MASK':
            mat['alphaCutoff'] = floats.get('_Cutoff', .5)
        adapt_masked_fx(original, mat, doc, data)
        adapt_water_fx(original, mat, doc, data)
        adapt_simple_tint(original, mat)
        adapt_prop_material(mat)
    for mesh in doc.get('meshes', []):
        for p in mesh['primitives']:
            p['attributes'].pop('COLOR_0', None)
    return defaults


def merge(doc, data, other, raw, namespace='furniture'):
    offsets = {k: len(doc.setdefault(k, [])) for k in ['bufferViews', 'accessors', 'images', 'textures', 'samplers', 'materials', 'meshes', 'skins', 'nodes']}
    data.extend(b'\0' * (-len(data) % 4))
    start = len(data)
    data.extend(raw)
    other = copy.deepcopy(other)
    for v in other.get('bufferViews', []):
        v['byteOffset'] = v.get('byteOffset', 0) + start
    for a in other.get('accessors', []):
        a['bufferView'] += offsets['bufferViews']
    for i in other.get('images', []):
        i['bufferView'] += offsets['bufferViews']
    for t in other.get('textures', []):
        t['source'] += offsets['images']
        if 'sampler' in t:
            t['sampler'] += offsets['samplers']
    for m in other.get('materials', []):
        def remap_textures(value):
            if not isinstance(value, dict):
                return
            for k, v in value.items():
                if k.endswith('Texture') and isinstance(v, dict) and 'index' in v:
                    v['index'] += offsets['textures']
                else:
                    remap_textures(v)
        remap_textures(m)
    for m in other.get('meshes', []):
        for p in m['primitives']:
            p['attributes'] = {k: v + offsets['accessors'] for k, v in p['attributes'].items()}
            if 'indices' in p:
                p['indices'] += offsets['accessors']
            if 'material' in p:
                p['material'] += offsets['materials']
    for s in other.get('skins', []):
        s['joints'] = [n + offsets['nodes'] for n in s['joints']]
        if 'skeleton' in s:
            s['skeleton'] += offsets['nodes']
        if 'inverseBindMatrices' in s:
            s['inverseBindMatrices'] += offsets['accessors']
    for i, n in enumerate(other['nodes']):
        n['name'] = f'{namespace}_{i}_{n.get("name", "node")}'
        if 'children' in n:
            n['children'] = [v + offsets['nodes'] for v in n['children']]
        for k in ['mesh', 'skin']:
            if k in n:
                n[k] += offsets[k + 'es' if k == 'mesh' else 'skins']
    for k in offsets:
        doc[k].extend(other.get(k, []))
    doc['scenes'][0]['nodes'].extend(n + offsets['nodes'] for n in other['scenes'][0]['nodes'])
    return offsets['nodes']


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


def bake(doc, data, source, raw, track, node_map, duration, animation):
    segments = sorted(track['clips'], key=lambda c: c['start'])
    channels = {}
    for segment in segments:
        clip = next((a for a in source.get('animations', []) if a['name'].split('--')[0] == segment['name']), None)
        if not clip:
            metadata = source['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])
            if any(c['name'] == segment['name'] for c in metadata):
                continue
            raise ValueError('Animation export missing ' + segment['name'])
        for channel in clip['channels']:
            key = (node_map[channel['target']['node']], channel['target']['path'])
            sampler = clip['samplers'][channel['sampler']]
            channels.setdefault(key, []).append((segment, sampler))
    for (node, kind), items in channels.items():
        times = np.unique(np.array([0., duration] + [i / 30 for i in range(math.ceil(duration * 30))] + [max(0, c['start']) for c, _ in items] + [min(duration, c['start'] + c['duration']) for c, _ in items]))
        size = 4 if kind == 'rotation' else 3
        values = np.tile(np.array(doc['nodes'][node].get(kind, {'rotation': [0, 0, 0, 1], 'translation': [0, 0, 0], 'scale': [1, 1, 1]}[kind])), (len(times), 1)).astype(float)
        first, first_sampler = items[0]
        if first['start'] > 0:
            pre = times < first['start']
            st = np.array(read_accessor(source, raw, first_sampler['input']))[:, 0]
            sv = np.array(read_accessor(source, raw, first_sampler['output']))
            values[pre] = interpolate(st, sv, np.full(int(pre.sum()), first['clipIn']), first_sampler.get('interpolation', 'LINEAR'), kind == 'rotation')
        prev_end = None
        for k, (segment, sampler) in enumerate(items):
            start = max(0, segment['start'])
            seg_end = segment['start'] + segment['duration']
            next_start = items[k + 1][0]['start'] if k + 1 < len(items) else duration + 1
            overlaps_next = k + 1 < len(items) and seg_end > next_start + 1e-6
            end = max(next_start, min(seg_end, duration + 1)) if overlaps_next else next_start
            mask = (times >= start - 1e-8) & (times <= end + 1e-8 if overlaps_next else (times < end - 1e-8 if k + 1 < len(items) else times <= end))
            local = (np.minimum(times[mask], seg_end) - segment['start']) * segment['speed'] + segment['clipIn']
            st = np.array(read_accessor(source, raw, sampler['input']))[:, 0]
            sv = np.array(read_accessor(source, raw, sampler['output']))
            sampled = interpolate(st, sv, local, sampler.get('interpolation', 'LINEAR'), kind == 'rotation')
            if prev_end is not None and prev_end > start + 1e-6:
                overlap_end = min(prev_end, seg_end)
                t_mask = times[mask]
                ov = t_mask <= overlap_end + 1e-8
                if ov.any():
                    u = np.clip((t_mask[ov] - start) / max(overlap_end - start, 1e-9), 0., 1.)[:, None]
                    w = 3. * u * u - 2. * u * u * u
                    a, b = values[mask][ov], sampled[ov]
                    if kind == 'rotation':
                        dot = np.sum(a * b, axis=1, keepdims=True)
                        b = np.where(dot < 0, -b, b)
                        theta = np.arccos(np.clip(np.abs(dot), 0., 1.))
                        sin_t = np.sin(theta)
                        small = sin_t < 1e-6
                        s0 = np.where(small, 1. - w, np.sin((1. - w) * theta) / np.where(small, 1., sin_t))
                        s1 = np.where(small, w, np.sin(w * theta) / np.where(small, 1., sin_t))
                        blended = a * s0 + b * s1
                        blended /= np.maximum(np.linalg.norm(blended, axis=1, keepdims=True), 1e-12)
                    else:
                        blended = a * (1. - w) + b * w
                    sampled[ov] = blended
            values[mask] = sampled
            prev_end = seg_end
        ai = append_accessor(doc, data, [(float(t),) for t in times], 'SCALAR')
        doc['accessors'][ai]['min'] = [float(times[0])]
        doc['accessors'][ai]['max'] = [float(times[-1])]
        bi = append_accessor(doc, data, values.tolist(), 'VEC4' if size == 4 else 'VEC3')
        animation['channels'].append({'sampler': len(animation['samplers']), 'target': {'node': node, 'path': kind}})
        animation['samplers'].append({'input': ai, 'output': bi, 'interpolation': 'LINEAR'})


def timeline_metadata(body, track, key):
    metadata = body['scenes'][0]['extras']['BAAD_unity_animation']['clips']
    combined = {'track': key, 'name': key, 'events': [], 'unity_curves': []}
    for segment in track['clips']:
        source = next(c for c in metadata if c['name'] == segment['name'])
        for event in source.get('events', []):
            time = (event['time'] - segment['clipIn']) / segment['speed']
            if 0 <= time <= segment['duration']:
                combined['events'].append({**event, 'time': time + segment['start']})
    combined['unity_curves'] = boolean_curves(metadata, track)
    combined['events'].sort(key=lambda e: e['time'])
    return combined


def get_profile(fid, cid, group=None):
    for p in profiles:
        if p['furnitureId'] == fid and p['character'] == cid and (group is None or p['group'] == group):
            return p
    raise ValueError(f'Profile not found: f{fid} {cid} {group}')


def collect_merged_audio(fid, chars):
    events = []
    seen = set()
    for cid in chars:
        d = json.loads((R / 'characters' / cid / 'character.json').read_text(encoding='utf8'))
        # Prefer solo entry for each char so we don't double-count an existing pair entry
        f_entries = [f for f in d.get('furniture', []) if f['id'].startswith(f'f{fid}_') and '三人' not in f['name'] and '双人' not in f['name']]
        if not f_entries:
            f_entries = [f for f in d.get('furniture', []) if f['id'].startswith(f'f{fid}_')]
        for f in f_entries[:1]:
            for ev in f.get('audio', []):
                key = (round(ev['time'], 2), ev['clip'])
                if key not in seen:
                    seen.add(key)
                    events.append(copy.deepcopy(ev))
    events.sort(key=lambda e: e['time'])
    deduped = []
    for ev in events:
        if ev['clip'].startswith('SFX_Emoticon_Motion_'):
            if any(prev['clip'].startswith('SFX_Emoticon_Motion_') and abs(ev['time'] - prev['time']) < 0.15 for prev in deduped):
                continue
        deduped.append(ev)
    return deduped


def renderer_list_for(pack, root_name):
    rlist = [n for n, _, _ in renderers(prefab(root_name))]
    if root_name == 'CH0174_CafeOnly':
        while len(rlist) <= 10:
            rlist.append('')
        rlist[10] = 'my_event091_strategytable_prop_03'
    return rlist


SPECS = [
    {
        'fid': 207314,
        'icon': 'my_event20_prayerchair',
        'title': '祈祷椅（三人）',
        'id_suffix': 'multi3',
        'yaw': math.pi * 0.72,
        'furniture_lead': ('sakurako', 'RequiredTrack_10061'),
        'members': [
            ('sakurako', 'RequiredTrack_10061'),
            ('mari', 'AddTrack_23008'),
            ('hinata', 'AddTrack_10036'),
        ],
        'fx_groups': ['RequiredTrack_10061', 'AddTrack_23008', 'AddTrack_10036'],
    },
    {
        'fid': 207312,
        'icon': 'my_event15_teapartytable',
        'title': '茶话会桌子（三人）',
        'id_suffix': 'multi3',
        'yaw': math.pi * 0.92,
        'furniture_lead': ('nagisa', 'MakeTrack_20024'),
        'members': [
            ('nagisa', 'MakeTrack_20024'),
            ('mika', 'MakeTrack_10110'),
            ('seia', 'MakeTrack_10110'),
        ],
        'fx_groups': [],
    },
    {
        'fid': 19307,
        'icon': 'my_millenniumlounge_01_desk_02',
        'title': '千禧年双人书桌（双人）',
        'id_suffix': 'multi2',
        'yaw': math.pi * 1.75,
        'furniture_lead': ('asuna_uniform', 'MakeTrack_10112'),
        'members': [
            ('asuna_uniform', 'MakeTrack_10112'),
            ('karin_uniform', 'MakeTrack_26014'),
        ],
        'fx_groups': [],
    },
    {
        'fid': 211303,
        'icon': 'my_event091_strategytable',
        'title': '作战桌（三人）',
        'id_suffix': 'multi3',
        'yaw': math.pi * 0.75,
        'furniture_lead': ('niko', 'MakeTrack_10139'),
        'members': [
            ('niko', 'MakeTrack_10139'),
            ('kurumi', 'MakeTrack_10140'),
            ('otogi', 'MakeTrack_16020'),
        ],
        'fx_groups': [],
    },
]


def build_for_member(spec, lead_cid, lead_group):
    fid = spec['fid']
    icon = spec['icon']
    key = f"f{fid}_{spec['id_suffix']}"
    target = R / 'characters' / lead_cid
    manifest = json.loads((target / 'character.json').read_text(encoding='utf8'))
    lead_prof = get_profile(fid, lead_cid, lead_group)
    furn_prof = get_profile(fid, spec['furniture_lead'][0], spec['furniture_lead'][1])
    partner_profs = [get_profile(fid, cid, grp) for cid, grp in spec['members'] if cid != lead_cid]

    body_model = R / lead_prof['bodyModel'] if lead_prof.get('bodyModel') else target / 'model.glb'
    doc, data = load(body_model)
    body, bdata = exported(lead_prof['root'])
    furn, fdata = exported(icon)
    restore_geometry(doc, data, {n: r for n, r, _ in renderers(prefab(lead_prof['root']))}, {}, restore_static=False)
    fdefaults = adapt_furniture(furn, fdata, icon)
    base = len(doc['nodes'])
    merge(doc, data, furn, fdata)

    names = {n.get('name'): i for i, n in enumerate(doc['nodes'][:base])}
    mapping = {i: names[n['name']] for i, n in enumerate(body['nodes']) if n.get('name') in names}

    all_tracks = [lead_prof['studentTrack']] + [p['studentTrack'] for p in partner_profs] + furn_prof['furnitureTracks']
    duration = max(c['start'] + c['duration'] for t in all_tracks for c in t['clips'])
    animation = {'name': key, 'channels': [], 'samplers': []}
    bake(doc, data, body, bdata, lead_prof['studentTrack'], mapping, duration, animation)
    for track in furn_prof['furnitureTracks']:
        bake(doc, data, furn, fdata, track, {i: i + base for i in range(len(furn['nodes']))}, duration, animation)

    combined = timeline_metadata(body, lead_prof['studentTrack'], key)
    extras = doc['scenes'][0]['extras']
    oldvis = extras.get('BA_pet_visibility', {'defaults': {}, 'clips': {}})
    extras['BAAD_unity_animation'] = {'clips': [combined], 'schema_version': 0}
    attach_visibility(
        doc,
        renderer_event_layout(lead_cid, renderer_list_for(lead_cid, lead_prof['root'])),
        ignored_events=[{'clip': key, 'index': 10, 'function': 'AniEvt_DisableChildRenderer', 'time': 0}] if lead_cid == 'otogi' else [],
    )
    extras['BA_pet_visibility']['defaults'] = oldvis['defaults']
    for tr in oldvis['clips'].get(manifest['animations']['idle'], []):
        if tr['keys']:
            extras['BA_pet_visibility']['defaults'][str(tr['node'])] = tr['keys'][0][1]
    for i, n in enumerate(furn['nodes']):
        name = n.get('name', '')
        original = name if name in fdefaults else re.sub(r'_\d+$', '', name)
        if original in fdefaults:
            extras['BA_pet_visibility']['defaults'][str(base + i)] = fdefaults[original]

    partner_names = []
    for partner in partner_profs:
        pcid = partner['character']
        pdir = R / 'characters' / pcid
        pmanifest = json.loads((pdir / 'character.json').read_text(encoding='utf8'))
        partner_names.append(pmanifest['name'])
        pbody_model = R / partner['bodyModel'] if partner.get('bodyModel') else pdir / 'model.glb'
        pd, pb = load(pbody_model)
        restore_geometry(pd, pb, {n: r for n, r, _ in renderers(prefab(partner['root']))}, {}, restore_static=False)
        ps, psb = exported(partner['root'])
        offset = merge(doc, data, pd, pb, 'partner_' + pcid)
        pnames = {n.get('name'): i + offset for i, n in enumerate(pd['nodes'])}
        pmap = {i: pnames[n['name']] for i, n in enumerate(ps['nodes']) if n.get('name') in pnames}
        bake(doc, data, ps, psb, partner['studentTrack'], pmap, duration, animation)
        pm = timeline_metadata(ps, partner['studentTrack'], key)
        px = pd['scenes'][0]['extras']
        pv = px.get('BA_pet_visibility', {'defaults': {}, 'clips': {}})
        px['BAAD_unity_animation'] = {'clips': [pm]}
        attach_visibility(
            pd,
            renderer_event_layout(pcid, renderer_list_for(pcid, partner['root'])),
            ignored_events=[{'clip': key, 'index': 10, 'function': 'AniEvt_DisableChildRenderer', 'time': 0}] if pcid == 'otogi' else [],
        )
        for tr in pv['clips'].get(pmanifest['animations']['idle'], []):
            if tr['keys']:
                pv['defaults'][str(tr['node'])] = tr['keys'][0][1]
        extras['BA_pet_visibility']['defaults'].update({str(int(i) + offset): v for i, v in pv['defaults'].items()})
        extras['BA_pet_visibility']['clips'][key].extend({**t, 'node': t['node'] + offset} for t in px['BA_pet_visibility']['clips'][key])
        if px.get('BA_halo_follow'):
            h = px['BA_halo_follow']
            extras.setdefault('BA_halo_follow_extra', []).append({**h, 'node': h['node'] + offset, 'target': h['target'] + offset})
        if pmanifest.get('mouth'):
            m = pmanifest['mouth']
            extras.setdefault('BA_furniture_mouths', []).append({**m, 'events': {key: mouth_events(pm, m['defaultTile'])}})

    extras['BA_furniture'] = {
        'id': fid,
        'group': '+'.join(g for _, g in spec['members']),
        'groups': spec['fx_groups'],
        'sourceTimeline': icon,
        'duration': duration,
    }
    doc['animations'] = [animation]
    doc['extensionsUsed'] = list(set(doc.get('extensionsUsed', []) + ['KHR_materials_unlit']))
    events = mouth_events(combined, manifest.get('mouth', {}).get('defaultTile', 0))
    filename = key + '.glb'
    save(target / filename, doc, compact(doc, data))

    merged_audio = collect_merged_audio(fid, [c for c, _ in spec['members']])
    entry = {
        'id': key,
        'name': spec['title'],
        'model': filename,
        'clip': key,
        'duration': duration,
        'mouthEvents': events,
        'note': f"与{'、'.join(partner_names)}同步互动。",
        'yaw': spec['yaw'],
        'sourceTimeline': icon,
        'sourceGroup': '+'.join(g for _, g in spec['members']),
        'sourceStudentTrack': lead_prof['studentTrack']['name'],
    }
    if merged_audio:
        entry['audio'] = merged_audio

    manifest.setdefault('furniture', [])
    manifest['furniture'] = [f for f in manifest['furniture'] if f['id'] != key]
    manifest['furniture'].append(entry)
    (target / 'character.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf8')
    print(f'BUILT {lead_cid}/{filename} ({duration:.2f}s, partners={partner_names}, audio={len(merged_audio)})', flush=True)


def main():
    fx_chars = []
    for spec in SPECS:
        for cid, grp in spec['members']:
            build_for_member(spec, cid, grp)
            if spec['fx_groups']:
                fx_chars.append((cid, f"f{spec['fid']}_{spec['id_suffix']}"))
    # Run prepare-cafe-effects.py for specs with FX (f207314)
    if fx_chars:
        only_ids = ','.join(sorted({fid for _, fid in fx_chars}))
        chars = sorted({c for c, _ in fx_chars})
        # Clear stale base backup for these new models if any
        for c, fid in fx_chars:
            b = W / 'cafe-fx/base' / c / f'{fid}.glb'
            if b.exists():
                b.unlink()
        env_vars = os.environ.copy()
        env_vars['BA_FX_STAGE'] = str(R / 'characters')
        env_vars['BA_FX_ONLY_ID'] = only_ids
        env_vars['PYTHONPATH'] = str(R / 'scripts')
        print(f'Running prepare-cafe-effects.py for {chars} ({only_ids})...', flush=True)
        subprocess.run([sys.executable, str(R / 'scripts/prepare-cafe-effects.py'), *chars], env=env_vars, check=True)


if __name__ == '__main__':
    main()
