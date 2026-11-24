"""Repair the child branch of the original model pool scene."""
import argparse
import copy
import json
import pathlib

from glb import append_accessor, compact, load, read_accessor, save
from renderer_event_layout import renderer_event_layout
from visibility import attach_visibility


def isolate_held_ball(doc, data):
    scene = doc['scenes'][0]
    node_index = next(i for i, n in enumerate(doc['nodes']) if 'mesh' in n and n['name'].endswith('_dioramapool_ball'))
    node = doc['nodes'][node_index]
    skin = doc['skins'][node['skin']]
    joint_id = next(i for i, n in enumerate(skin['joints']) if doc['nodes'][n]['name'].endswith('_bone_PoolProp34'))
    mesh = doc['meshes'][node['mesh']]
    if len(mesh['primitives']) != 1:
        raise ValueError('Unexpected ball submesh layout')
    prim = mesh['primitives'][0]
    joints = read_accessor(doc, data, prim['attributes']['JOINTS_0'])
    weights = read_accessor(doc, data, prim['attributes']['WEIGHTS_0'])
    indices = read_accessor(doc, data, prim['indices'])
    held, decorative = [], []
    for i in range(0, len(indices), 3):
        triangle = indices[i:i + 3]
        attached = [any(j == joint_id and w > .5 for j, w in zip(joints[v], weights[v])) for (v,) in triangle]
        if any(attached) and not all(attached):
            raise ValueError('A ball triangle crosses the original prop joints')
        (held if all(attached) else decorative).extend(triangle)
    if not held or not decorative:
        raise ValueError('Original ball triangles were not split')
    component = doc['accessors'][prim['indices']]['componentType']
    prim['indices'] = append_accessor(doc, data, decorative, 'SCALAR', component)
    material = copy.deepcopy(doc['materials'][prim['material']])
    material['name'] += '_held'
    material.setdefault('extras', {}).update(BA_depthWrite=False, BA_renderOrder=3000010001)
    # The native transparent material tints the ball and preserves its
    # atlas. The held piece needs its own sorting point above the water.
    material['pbrMetallicRoughness']['baseColorFactor'] = [1.0, 0.7590420842170715, 0.34433960914611816, 0.8352941274642944]
    ball_primitive = {**prim, 'indices': append_accessor(doc, data, held, 'SCALAR', component),
                      'material': len(doc['materials'])}
    doc['materials'].append(material)
    ball = {**node, 'name': 'my_event093_dioramapool_ball_held', 'mesh': len(doc['meshes'])}
    doc['meshes'].append({'name': ball['name'], 'primitives': [ball_primitive]})
    scene['nodes'].append(len(doc['nodes']))
    doc['nodes'].append(ball)


def fix(path, empty_pool):
    doc, buffer = load(path)
    reference, _ = load(empty_pool)
    extras = doc['scenes'][0]['extras']
    clip = doc['animations'][0]['name']
    current = extras['BA_pet_visibility']
    face_nodes = {i for i, node in enumerate(doc['nodes'])
                  if 'mesh' in node and node['name'] in {'CH0355_02_Face01_Mesh', 'CH0355_02_Face02_Mesh'}}
    # The short and full face meshes share surfaces. Resolve the original
    # renderer indices before applying the clip's authored eyelid motion.
    events = extras['BAAD_unity_animation']['clips'][0]['events']
    if {e['int'] for e in events if e['function'].endswith('ChildRenderer')} != {3, 4}:
        raise ValueError('Unexpected renderer events in the child pool branch')
    attach_visibility(doc, renderer_event_layout('shun_swimsuit_small', []), defaults=None)
    tracks = extras['BA_pet_visibility']['clips'][clip]
    assert {t['node'] for t in tracks} == face_nodes
    extras['BA_pet_visibility']['defaults'] = current['defaults']
    isolate_held_ball(doc, buffer)

    shared_water = {}
    for material in reference['materials']:
        effects = material.get('extras', {})
        part = effects.get('BA_cafeParticle', {})
        name = part.get('sourceName', '')
        if '/pos/' in name:
            shared_water[name.split('/pos/', 1)[1]] = part['renderer']['m_ApplyActiveColorSpace']
        if material['name'] == 'my_event093_dioramapool_water':
            water_color = material['pbrMetallicRoughness']['baseColorFactor']
    for material in doc['materials']:
        name = material['name']
        effects = material.get('extras', {})
        if name == 'my_event093_dioramapool_water' and effects.get('BA_waterSurface'):
            material['pbrMetallicRoughness']['baseColorFactor'] = water_color
            effects['BA_depthWrite'] = False
        particle = effects.get('BA_cafeParticle', {})
        source = particle.get('sourceName', '')
        if source.startswith('/FX_my_event093_dioramapool_02/pos/'):
            suffix = source.split('/pos/', 1)[1]
            if suffix in shared_water:
                particle['renderer']['m_ApplyActiveColorSpace'] = shared_water[suffix]
    save(path, doc, compact(doc, buffer))
    return {'clip': clip, 'faceTracks': tracks, 'sharedWaterEmitters': len(shared_water)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=pathlib.Path)
    parser.add_argument('--reference', type=pathlib.Path, default=pathlib.Path('furniture/models/f211307.glb'))
    options = parser.parse_args()
    print(json.dumps(fix(options.model, options.reference), indent=2))
