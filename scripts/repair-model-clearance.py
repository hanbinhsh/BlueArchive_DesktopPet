"""Adapt sampled tongue clearance and restore the swimsuit umbrella's source rendering."""
from pathlib import Path

from glb import append_accessor, compact, load, read_accessor, save

ROOT = Path(__file__).resolve().parent.parent
CHARACTERS = ROOT / 'characters'
TONGUE_CLEARANCE = [
    (0, (0, 0, 0)), (3.433333, (0, 0, 0)),
    (3.466667, (.0249525, .0148309, .0000013)), (3.5, (.177005, .1094147, -.0001622)),
    (3.533333, (.3655976, .2351085, -.0014294)), (3.566667, (.480509, .3207054, -.0041293)),
    (3.6, (.4831254, .3329547, -.0070719)), (3.633333, (.4821848, .3409027, -.010467)),
    (3.666667, (.4825892, .3481414, -.0142143)), (3.7, (.4829001, .3541657, -.0181205)),
    (3.733333, (.4653132, .3458363, -.0212021)), (3.766667, (.3186622, .2392553, -.0169602)),
    (3.8, (.1240771, .0938311, -.0074617)), (3.833333, (.0042578, .0032371, -.0002777)),
    (3.866667, (0, 0, 0)),
]
# The colour mesh crosses the chest slightly earlier in the same source clip.
COLOUR_CLEARANCE = [
    (0, (0, 0, 0)), (3.266667, (0, 0, 0)),
    (3.3, (.0055369, .0027666, -.0000034)), (3.333333, (.0519465, .0267652, -.000026)),
    (3.366667, (.1318308, .0701926, -.0000503)), (3.4, (.2284513, .125974, -.0000568)),
    (3.433333, (.3260345, .1865453, -.0000339)), (3.466667, (.4105247, .2440016, .000021)),
    (3.5, (.4696172, .2902914, -.0004303)), (3.533333, (.4925624, .316757, -.0019257)),
    (3.566667, (.48671, .3248441, -.0041826)),
] + [key for key in TONGUE_CLEARANCE if key[0] >= 3.6]


def repair_tongue(path):
    doc, binary = load(path)
    nodes = doc['nodes']
    clip = next(a for a in doc['animations'] if a['name'].startswith('Perorozilla_Original_Exs01--'))
    keys = COLOUR_CLEARANCE if path.parent.name.endswith('_colour') else TONGUE_CLEARANCE
    clearance = next((i for i, node in enumerate(nodes) if node['name'] == 'PerorozillaTongueClearance'), None)
    if clearance is None:
        # The extra track keeps the original tongue and beak animation intact.
        hinge = next(i for i, node in enumerate(nodes) if node['name'] == 'bone_Perorozilla_tongue_02')
        parent = next(node for node in nodes if hinge in node.get('children', []))
        clearance = len(nodes)
        nodes.append({'name': 'PerorozillaTongueClearance', 'children': [hinge]})
        parent['children'][parent['children'].index(hinge)] = clearance
        sampler = {}
        clip['channels'].append({'sampler': len(clip['samplers']), 'target': {'node': clearance, 'path': 'translation'}})
        clip['samplers'].append(sampler)
    else:
        channel = next(c for c in clip['channels'] if c['target']['node'] == clearance)
        sampler = clip['samplers'][channel['sampler']]
        existing = read_accessor(doc, binary, sampler['input'])
        if len(existing) == len(keys) and all(abs(t[0] - key[0]) < 1e-6 for t, key in zip(existing, keys)):
            return
    sampler.update(input=append_accessor(doc, binary, [(t,) for t, _ in keys], 'SCALAR'),
                   output=append_accessor(doc, binary, [p for _, p in keys], 'VEC3'), interpolation='LINEAR')
    save(path, doc, compact(doc, binary))


def restore_umbrella(path):
    doc, binary = load(path)
    halo = doc['scenes'][0]['extras'].get('BA_halo_follow', {})
    halo.pop('avoidNode', None)
    halo.pop('avoidDirection', None)
    for material in doc['materials']:
        if material['name'] not in ('CH0175_Umbrella_Alpha', 'CH0175_Umbrella_Alpha2'):
            continue
        # MX/C-General/Transparent's UniversalForward pass fixes alpha blending
        # and disables depth writes, independent of saved material _ZWrite.
        material['alphaMode'] = 'BLEND'
        material['doubleSided'] = material['name'].endswith('Alpha2')
        material.setdefault('extras', {})['BA_depthWrite'] = False
    save(path, doc, binary)


def mask_sweeper_outline(path):
    doc, binary = load(path)
    for material in doc['materials']:
        if material['name'].startswith('Sweeper_'):
            material.setdefault('extras', {})['BA_outlineSilhouette'] = True
    save(path, doc, binary)


def restore_transparent_depth(path, material_name):
    doc, binary = load(path)
    material = next(m for m in doc['materials'] if m['name'] == material_name)
    if material.get('alphaMode') != 'BLEND':
        raise ValueError(f'Expected the transparent pass for {material_name}')
    material.setdefault('extras', {})['BA_depthWrite'] = False
    save(path, doc, binary)


if __name__ == '__main__':
    for model in sorted(CHARACTERS.glob('npc_perorozilla_*')):
        repair_tongue(model / 'model.glb')
    for name in ('npc_wakamo_swimsuit_original', 'wakamo_swimsuit'):
        restore_umbrella(CHARACTERS / name / 'model.glb')
    restore_umbrella(CHARACTERS / 'wakamo_swimsuit' / 'f4201_0.glb')
    for name, material in (('npc_ch0173_enemy', 'CH0173_Enemy_Weapon_Alpha'),
                           ('npc_mafia_genryumon_hg', 'Mafia_Genryumon_AR_Alpha')):
        restore_transparent_depth(CHARACTERS / name / 'model.glb', material)
    for model in sorted(CHARACTERS.glob('npc_*sweeper*')):
        mask_sweeper_outline(model / 'model.glb')
