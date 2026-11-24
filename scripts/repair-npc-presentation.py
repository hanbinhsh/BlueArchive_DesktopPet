"""Restore original NPC mouth atlases and procedural halo binding."""
import argparse
import copy
import json
import re
from importlib.machinery import SourceFileLoader

from glb import append_accessor, append_view, compact, load, read_accessor, save
from mouth_events import mouth_events, normalize_repeat_uv


npc = SourceFileLoader('npc_adapter', 'scripts/prepare-npc-roster.py').load_module()
ROOT, STAGE = npc.ROOT, npc.STAGE


def split_mouth(doc, data, primitive):
    attributes = primitive['attributes']
    if 'TEXCOORD_0' not in attributes:
        return None
    uv = read_accessor(doc, data, attributes['TEXCOORD_0'])
    indices = [i for (i,) in read_accessor(doc, data, primitive['indices'])]
    neighbors = {}
    for i in range(0, len(indices), 3):
        triangle = indices[i:i + 3]
        for v in triangle:
            neighbors.setdefault(v, set()).update(triangle)
    unseen = set(indices)
    mouth_vertices = set()
    while unseen:
        group = set()
        stack = [next(iter(unseen))]
        while stack:
            vertex = stack.pop()
            if vertex not in group:
                group.add(vertex)
                stack.extend(neighbors[vertex] - group)
        unseen -= group
        if all(uv[v][0] <= .2501 and uv[v][1] >= .7499 for v in group):
            mouth_vertices.update(group)
    eyes, mouth = [], []
    for i in range(0, len(indices), 3):
        triangle = indices[i:i + 3]
        (mouth if all(v in mouth_vertices for v in triangle) else eyes).extend((v,) for v in triangle)
    return uv, eyes, mouth


def attach_mouths(exporter, doc, data, materials, source_defaults, clips):
    specs = {}
    for mesh in doc['meshes']:
        for primitive in list(mesh['primitives']):
            material = doc['materials'][primitive['material']]
            original = materials.get(material['name'])
            if original is None:
                continue
            saved = original.m_SavedProperties
            mouth_tex = dict(saved.m_TexEnvs).get('_MouthTileTex')
            if not (mouth_tex and mouth_tex.m_Texture.m_PathID):
                continue
            pieces = split_mouth(doc, data, primitive)
            if not pieces or not pieces[2]:
                continue
            uv, eyes, mouth = pieces
            key = primitive['material']
            index, spec = specs.get(key, (None, None))
            if spec is None:
                dims = dict(saved.m_Floats)
                cols, rows = round(dims.get('_MouthTileCols', 8)), round(dims.get('_MouthTileRows', 8))
                texture = exporter.read(mouth_tex.m_Texture)
                wrap = texture.m_TextureSettings
                origin = source_defaults.get(material['name'], {'x': mouth_tex.m_Offset.x, 'y': mouth_tex.m_Offset.y})
                origin = normalize_repeat_uv(origin, wrap.m_WrapU, wrap.m_WrapV)
                tile = round(origin['y'] * rows) % rows * 100 + round(origin['x'] * cols) % cols
                name = material['name'] + f'_Mouth_{key}'
                events = {clip['track']: mouth_events(clip, tile) for clip in clips}
                spec = {'material': name, 'defaultTile': tile, 'columns': cols, 'rows': rows,
                        'baseUV': [origin['x'], origin['y']], 'events': events}
                index = len(doc['materials'])
                doc['materials'].append({'name': name, 'pbrMetallicRoughness': {'baseColorTexture': {'index': exporter.texture(mouth_tex)['index']}},
                                         'extensions': {'KHR_materials_unlit': {}}, 'doubleSided': True,
                                         'alphaMode': 'MASK', 'alphaCutoff': .1})
                specs[key] = index, spec
                material.update(alphaMode='MASK', alphaCutoff=.1)
            component = doc['accessors'][primitive['indices']]['componentType']
            part = copy.deepcopy(primitive)
            if eyes:
                primitive['indices'] = append_accessor(doc, data, eyes, 'SCALAR', component)
            else:
                mesh['primitives'].remove(primitive)
            x, y = spec['baseUV']
            sx, sy = abs(mouth_tex.m_Scale.x), abs(mouth_tex.m_Scale.y)
            part['attributes']['TEXCOORD_0'] = append_accessor(doc, data, [(u*sx+x, v*sy+1-sy-y) for u, v in uv], 'VEC2')
            part['indices'] = append_accessor(doc, data, mouth, 'SCALAR', component)
            part['material'] = index
            mesh['primitives'].append(part)
    return [spec for _, spec in specs.values()]


def halo_parameters(source, node, target):
    def vector(key):
        v = source[key]
        return [-v['x'], v['y'], v['z']]

    q = source['TargetRelativeRotation']
    lo, hi = vector('ClampMinOffset'), vector('ClampMaxOffset')
    lo[0], hi[0] = hi[0], lo[0]
    return {'node': node, 'target': target, 'offset': vector('TargetRelativePosition'),
            'rotation': [q['x'], -q['y'], -q['z'], q['w']], 'minOffset': lo, 'maxOffset': hi,
            'positionPower': source['FollowPositionPower'], 'rotationPower': source['FollowRotationPower'],
            'fixYRotation': bool(source['FixYRotation'])}


def restore_tracks(doc, data, target):
    source, binary = npc.exported_model(target)
    if not source.get('animations'):
        return 0
    mapped = npc.matched_nodes(doc, source)
    parents = {child: i for i, node in enumerate(source['nodes']) for child in node.get('children', [])}
    inserted = set()
    accessors = {}

    def attach(index):
        if index not in mapped:
            parent = attach(parents[index]) if index in parents else doc['scenes'][0]['nodes'][0]
            node = {k: v for k, v in source['nodes'][index].items() if k in ('name', 'translation', 'rotation', 'scale', 'matrix')}
            mapped[index] = len(doc['nodes'])
            doc['nodes'].append(node)
            doc['nodes'][parent].setdefault('children', []).append(mapped[index])
            inserted.add(index)
        return mapped[index]

    def accessor(index):
        if index not in accessors:
            obj = copy.deepcopy(source['accessors'][index])
            view = source['bufferViews'][obj['bufferView']]
            start = view.get('byteOffset', 0)
            obj['bufferView'] = append_view(doc, data, binary[start:start + view['byteLength']])
            if 'byteStride' in view:
                doc['bufferViews'][-1]['byteStride'] = view['byteStride']
            accessors[index] = len(doc['accessors'])
            doc['accessors'].append(obj)
        return accessors[index]

    emitted = 0
    existing = {a['name']: a for a in doc.get('animations', [])}
    for clip in source['animations']:
        dst = existing.get(clip['name'])
        if not dst:
            continue
        current = {(c['target']['node'], c['target']['path']) for c in dst['channels']}
        for channel in clip['channels']:
            index, path = channel['target']['node'], channel['target']['path']
            if path == 'weights' or (index in mapped and index not in inserted):
                continue
            node = attach(index)
            if (node, path) in current:
                continue
            sampler = clip['samplers'][channel['sampler']]
            dst['channels'].append({'sampler': len(dst['samplers']), 'target': {'node': node, 'path': path}})
            dst['samplers'].append({**sampler, 'input': accessor(sampler['input']), 'output': accessor(sampler['output'])})
            emitted += 1
    return emitted


def attach_colour_materials(exporter, doc, _data, originals):
    names = ('MX/C-Colour', 'MX/C-Colour-Lite')
    for material in doc['materials']:
        if (original := originals.get(material['name'])) is None:
            continue
        shader = exporter.read(original.m_Shader).m_ParsedForm.m_Name
        if shader not in (*names, 'MX/C-Terror'):
            continue
        props = original.m_SavedProperties
        slots = dict(props.m_TexEnvs)
        numbers = dict(props.m_Floats)
        colors = dict(props.m_Colors)

        def color(key):
            c = colors.get(key)
            return [c.r, c.g, c.b, c.a] if c else [1, 1, 1, 1]

        def texture(name):
            ref = slots[name]
            return {'index': exporter.texture(ref)['index'],
                    'st': [ref.m_Scale.x, ref.m_Scale.y, ref.m_Offset.x, ref.m_Offset.y]}

        extras = material.setdefault('extras', {})
        if shader == 'MX/C-Terror':
            if 'BA_terrorMaterial' not in extras and '_MaskTex' in slots and slots['_MaskTex'].m_Texture.m_PathID:
                config = {
                    'maskTexture': texture('_MaskTex'),
                    'glow': [*color('_GlowTint')[:3], numbers.get('_GlowStrength', 0)],
                    'fx': [*color('_FxTint')[:3], numbers.get('_FxStrength', 0)],
                    'speed': numbers.get('_FxSpeed', 0),
                }
                if '_FxTex' in slots and slots['_FxTex'].m_Texture.m_PathID:
                    config['noiseTexture'] = texture('_FxTex')
                extras['BA_terrorMaterial'] = config
            continue
        if 'BA_colourMaterial' in extras:
            continue
        material.setdefault('extras', {})['BA_colourMaterial'] = {
            'lite': shader.endswith('Lite'), 'maskTexture': texture('_MaskTex'),
            'patternATexture': texture('_PatternATex'), 'patternBTexture': texture('_PatternBTex'),
            'warp': numbers.get('_PatternRimWarp', .5),
            'rim': [numbers.get(k, fallback) for k, fallback in zip(
                ('_RimAreaMultiplier', '_RimAreaLeveler', '_RimStrength', '_BrightnessMapStrength'), (3, 2, 1, 1))],
            'view': [numbers.get(k, fallback) for k, fallback in zip(
                ('_ShadowThreshold', '_ViewOffset', '_ViewPower', '_ViewStrength'), (.5, 0, 1, 0))],
            'glow': [*color('_GlowTint')[:3], numbers.get('_GlowStrength', 0)],
            'shadow': color('_ShadowTint'), 'tint': color('_Tint'),
        }


def repair(directory, target, resolver, from_source, restore_tracks):
    path = directory / 'model.glb'
    manifest_path = directory / 'character.json'
    manifest = json.loads(manifest_path.read_text('utf8'))
    doc, data = load(path)
    extras = doc['scenes'][0].setdefault('extras', {})
    env = npc.UnityPy.load(target['path'])
    exporter = npc.PrefabExport(env, resolver)
    go = npc.read_root(env, target)
    exporter.visit(go)
    available_nodes = npc.matched_nodes(doc, exporter.doc)
    native_nodes = set(exporter.transforms)
    exporter.doc, exporter.data = doc, data
    materials, defaults, halos = {}, {}, {}
    for _, renderer, _, _ in exporter.renderers:
        for pointer in renderer.m_Materials:
            if pointer.m_PathID:
                try:
                    original = exporter.read(pointer)
                except FileNotFoundError:
                    # Unused slots from source versions that only exported
                    # successfully through the embedded-material fallback.
                    continue
                materials[original.m_Name] = original
    for o in env.objects:
        if o.type.name != 'MonoBehaviour':
            continue
        data_source = o.read_typetree()
        if not ('MouthDefaultUV' in data_source or 'TargetRelativePosition' in data_source):
            continue
        owner = exporter.read(o.read().m_GameObject)
        component = next((p.component for p in owner.m_Component if p.component.deref().type.name == 'Transform'), None)
        if not component:
            continue
        transform = component.deref()
        key = (transform.assets_file.name, transform.path_id)
        if key not in native_nodes:
            continue
        def pointer(name):
            return npc.UnityPy.classes.PPtr(**data_source[name],assetsfile=o.assets_file)

        if 'MouthDefaultUV' in data_source and data_source.get('MouthRenderer', {}).get('m_PathID'):
            renderer = exporter.read(pointer('MouthRenderer'))
            i = data_source['MouthMaterialIndex']
            if 0 <= i < len(renderer.m_Materials) and renderer.m_Materials[i].m_PathID:
                defaults[exporter.read(renderer.m_Materials[i]).m_Name] = data_source['MouthDefaultUV']
        if 'FollowTarget' in data_source and pointer('FollowTarget').m_PathID:
            following = exporter.read(pointer('FollowTarget')).object_reader
            node = available_nodes.get(exporter.transforms[key])
            head = available_nodes.get(exporter.transforms.get((following.assets_file.name, following.path_id)))
            if node is not None and head is not None:
                halos[node] = halo_parameters(data_source, node, head)
    if halos:
        extras['BA_halo_follow'], *others = halos.values()
        if others:
            extras['BA_halo_follow_extra'] = others
    restored = restore_tracks(doc, data, target) if restore_tracks else 0
    clips = extras.get('BAAD_unity_animation', {}).get('clips', [])
    if 'mouth' not in manifest and 'BA_mouths' not in extras:
        specs = attach_mouths(exporter, doc, data, materials, defaults, clips)
        if specs:
            manifest['mouth'] = specs[0]
            if len(specs) > 1:
                extras['BA_mouths'] = specs[1:]
    if from_source:
        from_source(exporter, doc, data, materials)
        if manifest['id'].startswith('npc_rg_sweeper_decagram_taser_'):
            manifest['yaw'] = 3.141592653589793
        if manifest['id'] == 'npc_sweeper_decagram_colour' and manifest['name'].endswith('Clour'):
            manifest.setdefault('aliases', []).append(manifest['name'])
            manifest['name'] = 'Sweeper Decagram Taser Colour'
    if halos or manifest.get('mouth') or restored or from_source:
        save(path, doc, compact(doc, data))
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', 'utf8')
    return {'id': manifest['id'], 'halos': len(halos), 'mouth': 'mouth' in manifest, 'tracks': restored}


def targets():
    database = {}
    for name in ('inventory.json', 'extra-inventory.json', 'sample.json'):
        database.update({row['prefab']: row for row in json.loads((STAGE / name).read_text('utf8')) if 'prefab' in row})
    return database


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--only', nargs='+')
    cli.add_argument('--repair-tracks', action='store_true')
    cli.add_argument('--colour', action='store_true')
    args = cli.parse_args()
    database = targets()
    resolver = npc.CachedBundles()
    report = []
    for directory in sorted((ROOT / 'characters').glob('npc_*')):
        if args.only and directory.name not in args.only:
            continue
        manifest = json.loads((directory / 'character.json').read_text('utf8'))
        target = database[manifest['source']['description']]
        try:
            row = repair(directory, target, resolver, attach_colour_materials if args.colour else None,
                         restore_tracks if args.repair_tracks else None)
        except (FileNotFoundError, ValueError, KeyError) as exc:
            row = {'id': manifest['id'], 'error': str(exc)}
        report.append(row)
        if row.get('halos') or row.get('mouth') or row.get('error'):
            print(row, flush=True)
    kind = 'targeted' if args.only else 'presentation'
    (ROOT / f'test-results/npc-{kind}-0250.json').write_text(json.dumps(report, indent=2), 'utf8')


if __name__ == '__main__':
    main()
