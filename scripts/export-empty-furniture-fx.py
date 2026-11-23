"""Export official Object_Idle timeline ControlPlayable FX AND prefab-embedded
active ParticleSystems for all 211 cafe furniture prefabs into .assets/empty-furniture-fx/source.json.
"""
import hashlib, json, pathlib, re
import UnityPy
from UnityPy.classes import PPtr
from UnityPy.helpers.MeshHelper import MeshHandler
from source_dependencies import resolve_cached
from glb import load

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
dest = W / 'empty-furniture-fx'
dest.mkdir(exist_ok=True)

timelines_meta = json.loads((W / 'furniture-timelines.json').read_text(encoding='utf8'))
idx = json.loads((W / 'furniture-index.json').read_text(encoding='utf8'))
needed_icons = {e['icon'].lower() for e in idx.get('entries', [])} | {t['icon'].lower() for t in timelines_meta} | {'my_event097_racinggame'}

# Collect Object_Idle unity_curves m_IsActive > 0.5 from newly exported idle GLBs
idle_dir = W / 'furniture-exported/idle'
idle_active_paths = {}  # icon_lower -> {path_lower: [(start, dur), ...]}
for p in idle_dir.rglob('*.glb'):
    stem = re.sub(r'_\d+$', '', p.stem)
    if stem.lower() not in needed_icons:
        continue
    doc, _ = load(p)
    clips = doc['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])
    for c in clips:
        for u in c.get('unity_curves', []):
            if u.get('attribute') == 'm_IsActive':
                keys = u.get('keys', [])
                if any(k[1] > 0.5 for k in keys):
                    idle_active_paths.setdefault(stem.lower(), {})[u['path'].lower()] = keys

# Load all furniture bundles + timelines + shaders + common textures
deps = json.loads((W / 'furniture-dependencies.json').read_text(encoding='utf8'))
sel = W / 'selected'
bundle_set = {str(sel / n) for n in deps if (sel / n).exists()}
for p in sel.glob('*.bundle'):
    nl = p.name.lower()
    if (
        nl.startswith('cafe-')
        or 'my_event' in nl
        or 'furniture' in nl
        or 'cafe_fx' in nl
        or 'shader' in nl
        or 'prolog' in nl
        or 'packages-com.unity' in nl
        or 'effectsfreezed' in nl
    ):
        bundle_set.add(str(p))

print(f'Loading {len(bundle_set)} bundles for empty furniture FX...', flush=True)
env = UnityPy.load(*sorted(bundle_set))

effects = {}
timelines_out = []
errors = []


def pointer(owner, p):
    return resolve_cached(env, lambda: PPtr(**p, assetsfile=owner.assets_file).deref())


def read(ptr):
    return resolve_cached(env, ptr.read)


def material(m):
    try:
        source_shader = read(m.m_Shader)
    except (FileNotFoundError, KeyError) as error:
        raise FileNotFoundError(f'{m.m_Name} shader: {error}') from error
    shader = source_shader.m_ParsedForm
    v = {
        'name': m.m_Name,
        'shader': shader.m_Name,
        'queue': m.m_CustomRenderQueue,
        'floats': dict(m.m_SavedProperties.m_Floats),
        'colors': {k: [x.r, x.g, x.b, x.a] for k, x in m.m_SavedProperties.m_Colors},
        'textures': [],
    }
    for k, tex in m.m_SavedProperties.m_TexEnvs:
        if not tex.m_Texture.m_PathID:
            continue
        try:
            texture = read(tex.m_Texture)
        except (FileNotFoundError, KeyError) as error:
            errors.append({'material': m.m_Name, 'slot': k, 'reason': str(error)})
            v['textures'].append({'slot': k, 'missing': str(error)})
            continue
        if not hasattr(texture, 'image'):
            continue
        name = hashlib.sha256((texture.object_reader.assets_file.name + str(texture.object_reader.path_id)).encode()).hexdigest()[:16] + '.png'
        out_png = dest / name
        if not out_png.exists():
            texture.image.save(out_png)
        v['textures'].append({
            'slot': k,
            'file': name,
            'name': texture.m_Name,
            'srgb': bool(getattr(texture, 'm_ColorSpace', 0) == 1),
            'scale': [tex.m_Scale.x, tex.m_Scale.y],
            'offset': [tex.m_Offset.x, tex.m_Offset.y],
            'wrap': [texture.m_TextureSettings.m_WrapU, texture.m_TextureSettings.m_WrapV],
        })
    return v


def visit(go, path=''):
    row = {
        'name': go.m_Name,
        'path': path + '/' + go.m_Name,
        'objectId': go.object_reader.assets_file.name + ':' + str(go.object_reader.path_id),
        'active': go.m_IsActive,
    }
    parts = {c.component.deref().type.name: c.component.deref() for c in go.m_Component}
    row['components'] = list(parts)
    t = parts['Transform'].read()
    for key, value, axes in [('position', t.m_LocalPosition, 'xyz'), ('rotation', t.m_LocalRotation, 'xyzw'), ('scale', t.m_LocalScale, 'xyz')]:
        row[key] = [getattr(value, k) for k in axes]
    if 'ParticleSystem' in parts:
        ps = parts['ParticleSystem']
        row['particle'] = ps.read_typetree()
        row['particleId'] = ps.assets_file.name + ':' + str(ps.path_id)
        for comp in go.m_Component:
            cref = comp.component.deref()
            if cref.type.name != 'MonoBehaviour':
                continue
            try:
                mb = cref.read_typetree()
            except Exception:
                continue
            if mb.get('mixStartColor') and isinstance(mb.get('startColorInfo'), dict):
                info = mb['startColorInfo']
                sc = row['particle'].setdefault('InitialModule', {}).setdefault('startColor', {})
                sc['minMaxState'] = info.get('m_Mode', sc.get('minMaxState', 0))
                if 'm_ColorMax' in info:
                    sc['maxColor'] = info['m_ColorMax']
                if 'm_ColorMin' in info:
                    sc['minColor'] = info['m_ColorMin']
                if 'm_GradientMax' in info:
                    sc['maxGradient'] = info['m_GradientMax']
                if 'm_GradientMin' in info:
                    sc['minGradient'] = info['m_GradientMin']
            if mb.get('mixColorOverLifetime') and isinstance(mb.get('lifetimeInfo'), dict):
                info = mb['lifetimeInfo']
                cm = row['particle'].setdefault('ColorModule', {})
                cm['enabled'] = True
                gr = cm.setdefault('gradient', {})
                gr['minMaxState'] = info.get('m_Mode', gr.get('minMaxState', 1))
                if 'm_ColorMax' in info:
                    gr['maxColor'] = info['m_ColorMax']
                if 'm_ColorMin' in info:
                    gr['minColor'] = info['m_ColorMin']
                if 'm_GradientMax' in info:
                    gr['maxGradient'] = info['m_GradientMax']
                if 'm_GradientMin' in info:
                    gr['minGradient'] = info['m_GradientMin']
        sub = row['particle'].get('SubModule', {})
        if sub.get('enabled'):
            row['subEmitters'] = []
            for emitter in sub['subEmitters']:
                if not emitter['emitter']['m_PathID']:
                    continue
                target = pointer(ps, emitter['emitter'])
                row['subEmitters'].append({
                    'target': target.assets_file.name + ':' + str(target.path_id),
                    'type': emitter['type'],
                    'properties': emitter['properties'],
                    'probability': emitter['emitProbability'],
                })
    renderer_kind = 'ParticleSystemRenderer' if 'ParticleSystemRenderer' in parts else 'MeshRenderer' if 'MeshRenderer' in parts and 'MeshFilter' in parts else None
    if renderer_kind:
        r = parts[renderer_kind].read()
        row['renderer'] = parts[renderer_kind].read_typetree()
        row['materials'] = []
        mesh_ptr = r.m_Mesh if renderer_kind == 'ParticleSystemRenderer' else parts['MeshFilter'].read().m_Mesh
        if renderer_kind == 'MeshRenderer':
            row['staticRenderer'] = True
        if mesh_ptr.m_PathID:
            try:
                mesh = read(mesh_ptr)
                h = MeshHandler(mesh)
                h.process()
                row['mesh'] = {
                    'name': mesh.m_Name,
                    'positions': h.m_Vertices,
                    'uv': h.m_UV0,
                    'uv2': h.m_UV1,
                    'colors': h.m_Colors,
                    'triangles': h.get_triangles(),
                }
                if h.m_Normals:
                    row['mesh']['normals'] = h.m_Normals
            except (FileNotFoundError, KeyError) as error:
                row.setdefault('missing', []).append(str(error))
                errors.append({'effect': row['path'], 'reason': str(error)})
        for ptr in r.m_Materials:
            if not ptr.m_PathID:
                continue
            try:
                row['materials'].append(material(read(ptr)))
            except (FileNotFoundError, KeyError) as error:
                row.setdefault('missing', []).append(str(error))
                errors.append({'effect': row['path'], 'reason': str(error)})
    row['children'] = [visit(read(read(c).m_GameObject), row['path']) for c in t.m_Children]
    return row


def has_particle_system(go):
    for c in go.m_Component:
        if c.component.deref().type.name == 'ParticleSystem':
            return True
    for c in go.m_Component:
        if c.component.deref().type.name == 'Transform':
            for ch in c.component.read().m_Children:
                if has_particle_system(read(read(ch).m_GameObject)):
                    return True
    return False


def director_priority(o):
    refs = sum(bool(p['m_PathID']) for _, p in o.read_typetree().get('m_ExposedReferences', {}).get('m_References', []))
    concrete = 1 if pathlib.Path(o.assets_file.parent.name).name.lower().startswith('cafe-') else 0
    return (concrete, refs)


def extract_controls(o, parents, binding):
    d = o.read_typetree()
    name = d.get('m_Name', '')
    result = []
    if parents and parents[0] == 'Object_Idle':
        for c in d.get('m_Clips', []):
            if not c.get('m_Asset', {}).get('m_PathID'):
                continue
            a = pointer(o, c['m_Asset'])
            v = a.read_typetree()
            if 'prefabGameObject' not in v and 'sourceGameObject' not in v:
                continue
            exposed = v.get('sourceGameObject', {}).get('exposedName')
            source_go = binding.get(str(exposed))
            default = v.get('sourceGameObject', {}).get('defaultValue', {})
            if source_go is None and default.get('m_PathID'):
                source_go = pointer(a, default).read()
            existing = not v.get('prefabGameObject', {}).get('m_PathID')
            if existing:
                go = source_go
                if go is None:
                    continue
            else:
                go = pointer(a, v['prefabGameObject']).read()
            n = go.m_Name + ('__existing' if existing else '')
            if n not in effects:
                try:
                    effects[n] = visit(go)
                except (FileNotFoundError, KeyError) as error:
                    errors.append({'effect': n, 'reason': str(error)})
            result.append({
                'parents': parents,
                'track': name,
                'prefab': n,
                'existing': existing,
                'bindingResolved': source_go is not None,
                'exposedReference': exposed,
                'binding': source_go.m_Name if source_go is not None else name,
                'start': c['m_Start'],
                'duration': c['m_Duration'],
                'clipIn': c['m_ClipIn'],
                'speed': c['m_TimeScale'],
                'seed': v.get('particleRandomSeed', 0),
                'persistent': True,
            })
    for p in d.get('m_Children', []):
        if p['m_PathID']:
            result.extend(extract_controls(pointer(o, p), parents + [name], binding))
    return result


seen_icons = set()
directors = [o for o in env.objects if o.type.name == 'PlayableDirector']
for o in sorted(directors, key=director_priority, reverse=True):
    dr = o.read()
    root_go = dr.m_GameObject.read()
    icon = root_go.m_Name
    if icon.lower() not in needed_icons or icon.lower() in seen_icons:
        continue
    seen_icons.add(icon.lower())
    controls = []
    # 1. Extract Object_Idle ControlPlayableAssets
    if dr.m_PlayableAsset.m_PathID:
        try:
            binding = {}
            for key, p in o.read_typetree().get('m_ExposedReferences', {}).get('m_References', []):
                if p['m_PathID']:
                    v = pointer(o, p).read()
                    binding[str(key)] = v if hasattr(v, 'm_Component') else read(v.m_GameObject)
            tl_root = resolve_cached(env, dr.m_PlayableAsset.deref)
            for p in tl_root.read_typetree().get('m_Tracks', []):
                if p['m_PathID']:
                    controls.extend(extract_controls(pointer(tl_root, p), [], binding))
        except Exception as ex:
            errors.append({'icon': icon, 'reason': f'timeline: {ex}'})

    # Track already-captured existing FX objectIds so we don't duplicate
    existing_control_bindings = {c['binding'] for c in controls if c.get('existing')}

    # 2. Extract embedded ParticleSystem subtrees on the concrete prefab that are active by default
    #    OR activated by Object_Idle unity_curves!
    curve_map = idle_active_paths.get(icon.lower(), {})

    def walk_embedded(go, parent_name, rel_path, eff_active):
        cur_active = eff_active and bool(go.m_IsActive)
        comps = {c.component.deref().type.name: c.component.deref() for c in go.m_Component}
        is_ps = 'ParticleSystem' in comps
        stripped = rel_path.split('/', 1)[1].lower() if '/' in rel_path else rel_path.lower()
        is_curve_active = rel_path.lower() in curve_map or stripped in curve_map or go.m_Name.lower() in curve_map
        if (is_ps or (go.m_Name.lower().startswith('fx_') and has_particle_system(go))) and (cur_active or is_curve_active):
            if go.m_Name not in existing_control_bindings:
                ef_key = f'{icon}__{go.m_Name}__embedded'
                try:
                    tree = visit(go)
                    # #4 满的拉面桌 (f210388): keep official vertical steam (smoke_circle_1, smoke_line_2)
                    # inside Food_Light_1 while omitting the bright reveal glare (light_2, light_4)
                    if go.m_Name == 'FX_my_event087_ramentable_Food_Light_1':
                        def strip_glare(node):
                            node['children'] = [strip_glare(c) for c in node.get('children', []) if c['name'] not in ('light_2', 'light_4')]
                            return node
                        strip_glare(tree)
                    # Force root active if activated by unity_curve
                    if is_curve_active:
                        tree['active'] = True
                    effects[ef_key] = tree
                    controls.append({
                        'parents': ['Object_Idle'],
                        'track': 'EmbeddedPrefabFX',
                        'prefab': ef_key,
                        'existing': False,
                        'embedded': True,
                        'nodeName': go.m_Name,
                        'bindingResolved': True,
                        'binding': parent_name,
                        'start': 0.0,
                        'duration': 30.0,
                        'clipIn': 0.0,
                        'speed': 1.0,
                        'seed': 0,
                        'persistent': True,
                    })
                except Exception as ex:
                    errors.append({'icon': icon, 'embedded': go.m_Name, 'reason': str(ex)})
            return  # Don't recurse inside an already-captured FX subtree
        if 'Transform' in comps:
            for ch in comps['Transform'].read().m_Children:
                cgo = read(read(ch).m_GameObject)
                cpath = (rel_path + '/' + cgo.m_Name) if rel_path else cgo.m_Name
                walk_embedded(cgo, go.m_Name, cpath, cur_active)

    walk_embedded(root_go, icon, '', True)

    if controls:
        timelines_out.append({'icon': icon, 'controls': controls})

# 3. Supplement official ambient idle FX from already-exported official Unity FX caches
import copy, shutil

def copy_effect_textures(node, src_dir):
    for m in node.get('materials', []):
        for t in m.get('textures', []):
            fn = t.get('file')
            if fn:
                sp = src_dir / fn
                dp = dest / fn
                if sp.exists() and not dp.exists():
                    shutil.copy2(sp, dp)
    for ch in node.get('children', []):
        copy_effect_textures(ch, src_dir)

def upsert_timeline_control(icon_name, ctrl):
    row = next((t for t in timelines_out if t['icon'].lower() == icon_name.lower()), None)
    if row is None:
        row = {'icon': icon_name, 'controls': []}
        timelines_out.append(row)
    row['controls'].append(ctrl)

# #2 落地窗 (my_cafe_01_b_wall_04): rainy night glass & raindrop trails FX_My_Cafe_Wall_01
wall04_dir = W / 'cafe-fx-wall04'
if (wall04_dir / 'source.json').exists():
    w4 = json.loads((wall04_dir / 'source.json').read_text(encoding='utf8'))
    if 'FX_My_Cafe_Wall_01' in w4['effects']:
        ef = copy.deepcopy(w4['effects']['FX_My_Cafe_Wall_01'])
        copy_effect_textures(ef, wall04_dir)
        effects['FX_My_Cafe_Wall_01'] = ef
        upsert_timeline_control('my_cafe_01_b_wall_04', {
            'parents': ['Object_Idle'], 'track': 'AmbientIdleFX', 'prefab': 'FX_My_Cafe_Wall_01',
            'existing': False, 'bindingResolved': True, 'binding': 'my_cafe_01_b_wall_04',
            'start': 0.0, 'duration': 30.0, 'clipIn': 0.0, 'speed': 1.0, 'seed': 0, 'persistent': True,
        })

# #4 满的拉面桌 (my_event087_ramentable): official vertical steam (smoke_circle_1 + smoke_line_2)
# is already exported via EmbeddedPrefabFX FX_my_event087_ramentable_Food_Light_1 (without light_2/light_4).

# #1 打西瓜套装 (my_event082_breakingwatermelon): official open-icebox cold mist Icebox_smoke_01
cfx33_dir = W / 'cafe-fx-all033'
if (cfx33_dir / 'source.json').exists():
    cfx33 = json.loads((cfx33_dir / 'source.json').read_text(encoding='utf8'))
    wm = cfx33['effects'].get('FX_My_event082_breakingwatermelon_CH0291_Motion_01')
    if wm:
        ice = next((copy.deepcopy(ch) for ch in wm.get('children', []) if ch['name'] == 'Icebox_smoke_01'), None)
        if ice and ice.get('particle'):
            ice['particle']['looping'] = True
            ice['particle']['lengthInSec'] = 2.0
            wrapper = {
                'name': 'FX_my_event082_breakingwatermelon_Icebox_Idle',
                'path': '/FX_my_event082_breakingwatermelon_Icebox_Idle',
                'active': True,
                'position': [0.0, 0.0, 0.0],
                'rotation': [0.0, 0.0, 0.0, 1.0],
                'scale': [1.0, 1.0, 1.0],
                'children': [ice],
            }
            copy_effect_textures(wrapper, cfx33_dir)
            effects['FX_my_event082_breakingwatermelon_Icebox_Idle'] = wrapper
            upsert_timeline_control('my_event082_breakingwatermelon', {
                'parents': ['Object_Idle'], 'track': 'AmbientIdleFX', 'prefab': 'FX_my_event082_breakingwatermelon_Icebox_Idle',
                'existing': False, 'bindingResolved': True, 'binding': 'my_event082_breakingwatermelon',
                'start': 0.0, 'duration': 30.0, 'clipIn': 0.0, 'speed': 1.0, 'seed': 0, 'persistent': True,
            })

(dest / 'source.json').write_text(json.dumps({'timelines': timelines_out, 'effects': effects, 'errors': errors}, indent=2), encoding='utf8')
print(f'DONE empty-furniture-fx: {len(timelines_out)} furniture with Object_Idle/embedded FX, {len(effects)} effect prefabs, {len(errors)} errors', flush=True)
for t in timelines_out[:25]:
    print(' ', t['icon'], [(c['track'], c['prefab'], c['binding']) for c in t['controls']])
