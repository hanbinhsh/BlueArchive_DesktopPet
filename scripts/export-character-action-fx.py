"""Export official character interaction particles for all installed characters:
1) AnimationEvent AniEvt_InstantiateFx / InstantiateFx (Cafe_Reaction, Victory, Callsign, Pickup, etc.)
   resolved via objectReferenceParameter -> FX prefab + ParentIndex -> fxParentBones[ParentIndex]
2) Embedded character prefab FX_* ParticleSystems toggled ON by unity_curves m_IsActive > 0.5
   (Formation_Pickup [180+ chars], Cafe_Reaction, Victory, Idle, Walk, etc.)

Outputs .assets/char-action-fx/source.json + PNG textures.
"""
import hashlib, json, pathlib, re, sys
import UnityPy
from UnityPy.classes import PPtr
from UnityPy.helpers.MeshHelper import MeshHandler
from source_dependencies import resolve_cached
from glb import load

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
sel = W / 'selected'
r97_sel = W / 'r97' / 'selected'
r98_sel = W / 'r98' / 'selected'
dest = W / 'char-action-fx'
dest.mkdir(exist_ok=True)

cab_index = json.loads((W / 'cab-index.json').read_text(encoding='utf8'))['cabs']

# Shared tiny shader bundles only — resolve_cached() loads any extra CAB lazily on demand!
ALL_SELECTED = (
    list(sel.glob('*.bundle'))
    + (list(r97_sel.glob('*.bundle')) if r97_sel.exists() else [])
    + (list(r98_sel.glob('*.bundle')) if r98_sel.exists() else [])
)
SHARED_BUNDLES = [
    str(p) for p in ALL_SELECTED
    if 'shader' in p.name.lower()
]
print(f'Shared shader bundles: {len(SHARED_BUNDLES)}', flush=True)

# Actions to SKIP (combat / camera cutin / projectiles / death)
SKIP_ACT_TOKENS = ('exs', 'cutin', 'attack', 'public', 'vital_', 'reload', 'skill', 'reload', 'dead', 'dying', 'panic', 'retreat')


def is_interaction_action(act_id, clip_name):
    al = act_id.lower()
    cl = clip_name.lower()
    if any(tok in al for tok in SKIP_ACT_TOKENS):
        return False
    if any(tok in cl for tok in ('_exs', '_cutin', '_attack', '_public', '_vital_', '_reload', '_skill')):
        return False
    return True


def active_windows_from_keys(keys, clip_dur):
    """Convert Unity step keys [[t, val, ...], ...] into [(start, duration), ...] where val > 0.5."""
    windows = []
    start = None
    for k in keys:
        t = float(k[0])
        v = float(k[1])
        if v > 0.5 and start is None:
            start = t
        elif v <= 0.5 and start is not None:
            if t - start > 0.01:
                windows.append((start, t - start))
            start = None
    if start is not None:
        end = max(clip_dur, start + 0.5)
        if end - start > 0.01:
            windows.append((start, end - start))
    return windows


def char_code_prefixes(cid, manifest):
    prefixes = set()
    for clip in [manifest['animations']['idle'], manifest['animations']['interact']] + [a['clip'] for a in manifest.get('actions', [])[:6]]:
        base = clip.split('--')[0]
        # Match CH0251, CH0355_01, Aru_Newyear, Hina_Original, Reizyo_Original, Zunko_Original, etc.
        m = re.match(r'^((?:CH|NP)\d{4}(?:_\d{2})?|[A-Za-z]+_(?:Original|Newyear|Swimsuit|Dress|Maid|Bunny|Gym|Track|Christmas|Onsen|Sport|Idol|Camp|Band|Pajama|Qipao|Uniform|Riding|Cheerleader|Winter|Casual|Guide|Racing|Magical|Battle|Combat|Armor|Small|Terror|School))_', base, re.I)
        if m:
            code = m.group(1).lower()
            prefixes.add(code)
            if code.startswith(('ch', 'np')) and '_' in code:
                prefixes.add(code.split('_')[0])
    prefixes.add(cid.lower())
    return prefixes


def find_char_bundles(prefixes):
    found = []
    for p in ALL_SELECTED:
        nl = p.name.lower()
        if any(f'-{pre}-' in nl or f'-{pre}_' in nl or nl.startswith(f'character-{pre}-') for pre in prefixes):
            if any(k in nl for k in ('-prefabs-', '-animationclips-', '-materials-', '-textures-', '-meshes-')):
                found.append(str(p))
    return found


def make_serializer(env, errors):
    def pointer(owner, p):
        return resolve_cached(env, lambda: PPtr(**p, assetsfile=owner.assets_file).deref())

    def read(ptr):
        return resolve_cached(env, ptr.read)

    def material(m):
        source_shader = read(m.m_Shader)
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
            # Apply official Blue Archive ParticleSystem color-modifier MonoBehaviour
            # (mixStartColor / mixColorOverLifetime overrides placeholder black startColor)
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
                    try:
                        target = pointer(ps, emitter['emitter'])
                        row['subEmitters'].append({
                            'target': target.assets_file.name + ':' + str(target.path_id),
                            'type': emitter['type'],
                            'properties': emitter['properties'],
                            'probability': emitter['emitProbability'],
                        })
                    except Exception:
                        pass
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

    return pointer, read, visit


def main():
    only = set(sys.argv[1:])
    effects = {}
    characters_out = {}
    errors = []

    # Stage 1: scan all character.json + model.glb (fast, no UnityPy)
    jobs = []
    for cj in sorted((R / 'characters').glob('*/character.json')):
        cid = cj.parent.name
        if only and cid not in only:
            continue
        manifest = json.loads(cj.read_text(encoding='utf8'))
        doc, _ = load(cj.parent / manifest['model'])
        clip_to_act = {a['clip'].split('--')[0]: (a['id'], a['clip']) for a in manifest.get('actions', [])}
        clip_to_act[manifest['animations']['idle'].split('--')[0]] = ('idle', manifest['animations']['idle'])
        clip_to_act[manifest['animations']['interact'].split('--')[0]] = ('interact', manifest['animations']['interact'])

        clip_durs = {}
        for a in doc.get('animations', []):
            dur = max((doc['accessors'][s['input']].get('max', [0.0])[0] for s in a['samplers']), default=1.0)
            clip_durs[a['name']] = float(dur)

        want_inst_clips = {}
        want_emb_clips = {}
        for c in doc['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', []):
            cname = c.get('name', '')
            if cname not in clip_to_act:
                continue
            act_id, glb_clip = clip_to_act[cname]
            if not is_interaction_action(act_id, cname):
                continue
            dur = clip_durs.get(glb_clip, 2.0)
            if any('instantiatefx' in e.get('function', '').lower() for e in c.get('events', [])):
                want_inst_clips[cname] = (act_id, glb_clip, dur)
            emb = []
            for u in c.get('unity_curves', []):
                if u.get('attribute') == 'm_IsActive' and 'fx' in u.get('path', '').lower():
                    if any(k[1] > 0.5 for k in u.get('keys', [])):
                        emb.append((u['path'], u['keys']))
            if emb:
                want_emb_clips[cname] = (act_id, glb_clip, dur, emb)

        if not want_inst_clips and not want_emb_clips:
            continue
        prefixes = char_code_prefixes(cid, manifest)
        cbundles = find_char_bundles(prefixes)
        if not cbundles:
            errors.append({'character': cid, 'reason': f'no bundles found for prefixes {sorted(prefixes)}'})
            continue
        jobs.append((cid, prefixes, cbundles, want_inst_clips, want_emb_clips))

    print(f'Prepared {len(jobs)} character FX export jobs; running in batches of 35...', flush=True)
    BATCH = 35
    for bstart in range(0, len(jobs), BATCH):
        batch = jobs[bstart:bstart + BATCH]
        batch_bundles = set(SHARED_BUNDLES)
        for _, _, cbundles, _, _ in batch:
            batch_bundles.update(cbundles)
        # Load batch directly — resolve_cached() loads any missing external CAB lazily via env.load_file()
        env = UnityPy.load(*sorted(batch_bundles))
        pointer, read, visit = make_serializer(env, errors)

        # Index all AnimationClips and fxParentBones MonoBehaviours ONCE for this batch!
        # Prefer the copy with the most m_Events so duplicate stub clips never shadow AniEvt_InstantiateFx!
        clips_by_name = {}
        for obj in env.objects:
            if obj.type.name == 'AnimationClip':
                tt = obj.read_typetree()
                nm = tt.get('m_Name', '')
                if nm:
                    prev = clips_by_name.get(nm)
                    if prev is None or len(tt.get('m_Events', [])) > len(prev[1].get('m_Events', [])):
                        clips_by_name[nm] = (obj, tt)

        mb_by_goname = {}
        for obj in env.objects:
            if obj.type.name == 'MonoBehaviour':
                try:
                    tt = obj.read_typetree()
                    if 'fxParentBones' in tt and tt['m_GameObject']['m_PathID']:
                        go = obj.assets_file.objects[tt['m_GameObject']['m_PathID']].read()
                        bones = []
                        for bp in tt['fxParentBones']:
                            if bp['m_PathID']:
                                tr = obj.assets_file.objects[bp['m_PathID']].read()
                                bones.append(tr.m_GameObject.read().m_Name)
                            else:
                                bones.append(None)
                        mb_by_goname.setdefault(go.m_Name.lower(), []).append((go, bones))
                except Exception:
                    pass

        for cid, prefixes, _, want_inst_clips, want_emb_clips in batch:
            fx_parent_bones = []
            char_root_gos = []
            for pre in prefixes:
                for cand in (pre, 'cafe_' + pre, 'echelon_' + pre):
                    for go, bones in mb_by_goname.get(cand, []):
                        if len(bones) > len(fx_parent_bones):
                            fx_parent_bones = bones
                        char_root_gos.append(go)

            spawns = []
            for cname, (act_id, glb_clip, dur) in want_inst_clips.items():
                pair = clips_by_name.get(cname)
                if not pair:
                    continue
                obj, tt = pair
                for ev in tt.get('m_Events', []):
                    if 'instantiatefx' not in ev.get('functionName', '').lower():
                        continue
                    ref = ev['objectReferenceParameter']
                    if not ref.get('m_PathID'):
                        continue
                    try:
                        target = pointer(obj, ref).read()
                        if target.object_reader.type.name != 'GameObject':
                            continue
                        parent_idx = 0
                        fx_dur = max(0.5, dur - float(ev['time']))
                        for cp in target.m_Component:
                            comp = cp.component.deref()
                            if comp.type.name == 'MonoBehaviour':
                                mtt = comp.read_typetree()
                                if 'ParentIndex' in mtt:
                                    parent_idx = int(mtt['ParentIndex'])
                                if 'TimerTypeDuration' in mtt and float(mtt['TimerTypeDuration']) > 0:
                                    fx_dur = float(mtt['TimerTypeDuration'])
                        bone_name = fx_parent_bones[parent_idx] if 0 <= parent_idx < len(fx_parent_bones) and fx_parent_bones[parent_idx] else 'bone_root'
                        ef_key = f'{target.m_Name}__{target.object_reader.assets_file.name}_{target.object_reader.path_id}'
                        if ef_key not in effects:
                            effects[ef_key] = visit(target)
                        spawns.append({
                            'kind': 'instantiate',
                            'action': act_id,
                            'clip': glb_clip,
                            'prefab': ef_key,
                            'binding': bone_name,
                            'start': float(ev['time']),
                            'duration': min(fx_dur, max(0.5, dur - float(ev['time']) + 0.5)),
                            'clipIn': 0.0,
                            'speed': 1.0,
                            'seed': 0,
                        })
                    except Exception as ex:
                        errors.append({'character': cid, 'clip': cname, 'reason': str(ex)})

            if want_emb_clips and char_root_gos:
                path_to_go = {}
                for rgo in char_root_gos:
                    def index_go(go, parent_nm, rel):
                        if rel and rel.lower() not in path_to_go:
                            path_to_go[rel.lower()] = (go, parent_nm)
                        for cp in go.m_Component:
                            if cp.component.deref().type.name == 'Transform':
                                for ch in cp.component.read().m_Children:
                                    cgo = read(read(ch).m_GameObject)
                                    crel = (rel + '/' + cgo.m_Name) if rel else cgo.m_Name
                                    index_go(cgo, go.m_Name, crel)
                    index_go(rgo, rgo.m_Name, '')

                for cname, (act_id, glb_clip, dur, emb_list) in want_emb_clips.items():
                    for rel_path, keys in emb_list:
                        hit = path_to_go.get(rel_path.lower())
                        if not hit:
                            leaf = rel_path.rsplit('/', 1)[-1].lower()
                            hit = next((v for k, v in path_to_go.items() if k.endswith('/' + leaf) or k == leaf), None)
                        if not hit:
                            errors.append({'character': cid, 'clip': cname, 'embedded': rel_path, 'reason': 'embedded FX GO not found on prefab'})
                            continue
                        fx_go, parent_nm = hit
                        windows = active_windows_from_keys(keys, dur)
                        if not windows:
                            continue
                        ef_key = f'{cid}__{fx_go.m_Name}__emb_{fx_go.object_reader.path_id}'
                        if ef_key not in effects:
                            try:
                                tree = visit(fx_go)
                                tree['active'] = True
                                effects[ef_key] = tree
                            except Exception as ex:
                                errors.append({'character': cid, 'clip': cname, 'embedded': rel_path, 'reason': str(ex)})
                                continue
                        for w_start, w_dur in windows:
                            spawns.append({
                                'kind': 'embedded',
                                'action': act_id,
                                'clip': glb_clip,
                                'prefab': ef_key,
                                'binding': parent_nm,
                                'start': w_start,
                                'duration': w_dur,
                                'clipIn': 0.0,
                                'speed': 1.0,
                                'seed': 0,
                            })

            if spawns:
                characters_out[cid] = spawns

        print(f'  Batch {bstart // BATCH + 1}/{(len(jobs) + BATCH - 1) // BATCH} done: {len(characters_out)} chars, {len(effects)} FX prefabs', flush=True)

    src_path = dest / 'source.json'
    if only and src_path.exists():
        prev = json.loads(src_path.read_text(encoding='utf8'))
        merged_chars = dict(prev.get('characters', {}))
        merged_chars.update(characters_out)
        merged_fx = dict(prev.get('effects', {}))
        merged_fx.update(effects)
        prev_errs = [e for e in prev.get('errors', []) if e.get('character') not in only]
        merged_errs = prev_errs + errors
        src_path.write_text(
            json.dumps({'characters': merged_chars, 'effects': merged_fx, 'errors': merged_errs}, indent=2),
            encoding='utf8',
        )
    else:
        src_path.write_text(
            json.dumps({'characters': characters_out, 'effects': effects, 'errors': errors}, indent=2),
            encoding='utf8',
        )
    total_spawns = sum(len(v) for v in characters_out.values())
    print(f'DONE char-action-fx: {len(characters_out)} characters, {total_spawns} FX spawns, {len(effects)} unique FX prefabs, {len(errors)} errors', flush=True)


if __name__ == '__main__':
    main()
