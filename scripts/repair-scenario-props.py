"""Apply the actor controllers and accessory visibility of three scenario models."""
import json
from math import pi, sin, cos

import UnityPy

from coverage_source import CachedBundles, ROOT, SOURCE
from glb import append_accessor, compact, load, read_accessor, save


def set_visibility(doc, props, visible_by_clip):
    visibility = doc['scenes'][0]['extras']['BA_pet_visibility']
    for index in props:
        visibility['defaults'][str(index)] = False
    for clip, visible in visible_by_clip.items():
        tracks = visibility['clips'].setdefault(clip, [])
        tracks[:] = [track for track in tracks if track['node'] not in props]
        tracks.extend({'node': index, 'keys': [[0, index in visible]]} for index in sorted(props))


def set_default_action(manifest, name):
    entry = next(a for a in manifest['actions'] if a['sourceName'] == name)
    idle = next(a for a in manifest['actions'] if a['id'] == 'idle')
    idle.update(clip=entry['clip'], sourceName=name)
    manifest['animations']['idle'] = entry['clip']


def face_finish(doc, binary, clips):
    scene = doc['scenes'][0]
    nodes = doc['nodes']
    display = next((i for i,n in enumerate(nodes) if n['name']=='DiceRaceDisplay'), None)
    if display is None:
        display = len(nodes)
        nodes.append({'name':'DiceRaceDisplay','children':scene['nodes']})
        scene['nodes'] = [display]
    for clip in clips:
        if any(c['target']['node'] == display for c in clip['channels']):
            continue
        times = append_accessor(doc, binary, [(0,)], 'SCALAR')
        rotation = append_accessor(doc, binary, [(0, sin(-pi/4), 0, cos(-pi/4))], 'VEC4')
        clip['channels'].append({'sampler': len(clip['samplers']), 'target': {'node':display,'path':'rotation'}})
        clip['samplers'].append({'input':times,'output':rotation,'interpolation':'STEP'})


def separate_underwater_fish(doc, binary, props):
    nodes = doc['nodes']
    if any(n['name'] == 'CH0218_DiceRace_Fish' for n in nodes):
        return
    prop = next(i for i in props if nodes[i]['name'] == 'CH0218_Prop_Outline')
    node = nodes[prop]
    joints = doc['skins'][node['skin']]['joints']
    fish_joints = {i for i, joint in enumerate(joints) if nodes[joint]['name'].startswith('bone_fish_')}
    mesh = doc['meshes'][node['mesh']]
    detached = []
    for primitive in mesh['primitives']:
        source = {name: read_accessor(doc, binary, i) for name, i in primitive['attributes'].items()}
        indices = [v[0] for v in read_accessor(doc, binary, primitive['indices'])]
        skip = {i for i, (js, ws) in enumerate(zip(source['JOINTS_0'], source['WEIGHTS_0']))
                if any(j in fish_joints and w > 1e-6 for j, w in zip(js, ws))}
        body, fish = [], []
        for i in range(0, len(indices), 3):
            tri = indices[i:i+3]
            (fish if all(v in skip for v in tri) else body).extend(tri)

        def compact_primitive(used):
            mapping = {old: new for new, old in enumerate(sorted(set(used)))}
            attributes = {}
            for name, accessor_id in primitive['attributes'].items():
                spec = doc['accessors'][accessor_id]
                data = [source[name][old] for old in mapping]
                index = append_accessor(doc, binary, data, spec['type'], spec['componentType'])
                if name == 'POSITION':
                    doc['accessors'][index].update(min=list(map(min, zip(*data))), max=list(map(max, zip(*data))))
                attributes[name] = index
            return {**primitive, 'attributes': attributes,
                    'indices': append_accessor(doc, binary, [(mapping[i],) for i in used], 'SCALAR', 5123)}

        if fish:
            detached.append(compact_primitive(fish))
        if body:
            primitive.update(compact_primitive(body))
    if not detached:
        raise ValueError('Missing Miyu fishing geometry')
    new_node = len(nodes)
    nodes.append({**node, 'name': 'CH0218_DiceRace_Fish', 'mesh': len(doc['meshes']),
                  'extras': {'BA_framingIgnore': True}})
    doc['meshes'].append({'primitives': detached})
    next(n for n in nodes if prop in n.get('children', []))['children'].append(new_node)


def dice_race(doc, binary, manifest, number, bundles):
    env = UnityPy.load(*map(str,(SOURCE/'selected').glob(f'character-dr_npc_{number}-*.bundle')))
    controller = next(obj.read() for obj in env.objects if obj.type.name == 'AnimatorOverrideController')
    read = lambda pointer: bundles.resolve(env,pointer)
    overrides = {read(clip.m_OriginalClip).m_Name:read(clip.m_OverrideClip).m_Name for clip in controller.m_Clips}
    idle = overrides['CH0184_DiceRace_Idle']
    click = overrides.get('CH0184_DiceRace_Finish', overrides.get('CH0218_DiceRace_Reward'))
    set_default_action(manifest, idle)
    manifest['animations']['interact'] = next(a['clip'] for a in manifest['actions'] if a['sourceName'] == click)
    outfit = idle.split('_', 1)[0]
    token = 'Miyako_Original_Weapon' if number == '0001' else 'CH0145_Weapon'
    old_props = {i for i,n in enumerate(doc['nodes']) if 'mesh' in n and n['name'].startswith(outfit+'_Prop_')}
    underwater = set()
    if number == '0002':
        separate_underwater_fish(doc, binary, old_props)
        underwater = {i for i,n in enumerate(doc['nodes']) if n['name'] in ('CH0218_DiceRace_Fish', 'CH0218_Prop_Outline_fishingfloat')}
        for index in underwater:
            doc['nodes'][index].setdefault('extras', {})['BA_framingIgnore'] = True
    props = old_props | {i for i,n in enumerate(doc['nodes']) if n['name'] == token and 'mesh' in n}
    set_visibility(doc, props | underwater, {name: (old_props | underwater if '_DiceRace_Reward--' in name else old_props - underwater)
                                            if name.startswith(outfit+'_DiceRace_') else set()
                                            for name in (a['name'] for a in doc['animations'])})
    if number == '0001':
        face_finish(doc, binary, [a for a in doc['animations'] if '_DiceRace_Finish--' in a['name']])
    manifest['name'] = ('宫子' if number == '0001' else '美游') + ' · 泳装（骰子赛）'
    manifest['note'] = '小游戏骰子赛的原版泳装模型，待机与单击使用该角色配置的动作。共用动作保留身体动画。'


def en0002(doc, binary, manifest):
    rig = {
        'EN0002_EX01_Outline': ('bone_dron_root',),
        'EN0002_EX02_Outline': ('bone_EX02',),
        'EN0002_EX05_Outline': ('bone_EX05_Weapon01','bone_EX05_Weapon02','bone_EX05_Weapon_03','bone_EX05_Weapon_04'),
        'EN0002_EX07_Outline': ('bone_EX07_Weapon01','bone_EX07_Weapon02'),
        'EN0002_EX08_Outline': ('bone_EX08',),
        'EN0002_EX_control_Outline': ('bone_EX_control',),
    }
    nodes = {n['name']: i for i,n in enumerate(doc['nodes'])}
    props = {nodes[name]: {nodes[bone] for bone in bones} for name,bones in rig.items()}
    weapon, weapon_joint = nodes['EN0002_Weapon'], nodes['Bip001_Weapon']
    # The original clips park unused skill equipment at scale 0.013. Some
    # helicopter clips omit those scale tracks altogether, leaving the
    # imported prefab's full-sized parked equipment visible.
    visible_by_clip = {}
    for animation in doc['animations']:
        in_use = set()
        for channel in animation['channels']:
            target = channel['target']
            if target['path'] != 'scale' or not any(target['node'] in bones for bones in props.values()):
                continue
            sampler = animation['samplers'][channel['sampler']]
            values = read_accessor(doc,binary,sampler['output'])
            if sampler.get('interpolation') == 'CUBICSPLINE':
                values = values[1::3]
            if any(max(map(abs, value)) > .05 for value in values):
                in_use.add(target['node'])
        show = {i for i,bones in props.items() if bones & in_use}
        if 'Helicopter' not in animation['name'] or any(c['target']['node'] == weapon_joint for c in animation['channels']):
            show.add(weapon)
        visible_by_clip[animation['name']] = show
    set_visibility(doc, set(props) | {weapon}, visible_by_clip)
    idle = next(a for a in manifest['actions'] if a['id'] == 'idle')
    if 'Helicopter' in idle['sourceName']:
        manifest['actions'].append({**idle,'id':'native_helicopter_normal_idle','label':'直升机 · 待机','category':'战斗'})
    set_default_action(manifest, 'EN0002_Normal_Idle')
    manifest['name'] = '白子 · 敌方（EN0002）'


def main():
    bundles = CachedBundles()
    for model in ('npc_dr_npc_0001', 'npc_dr_npc_0002', 'npc_en0002'):
        folder = ROOT / 'characters' / model
        path = folder / 'character.json'
        manifest = json.loads(path.read_text('utf8'))
        doc, binary = load(folder/'model.glb')
        if model.startswith('npc_dr'):
            dice_race(doc,binary,manifest,model[-4:],bundles)
        else:
            en0002(doc,binary,manifest)
        save(folder/'model.glb', doc, compact(doc, binary))
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', 'utf8')


if __name__ == '__main__':
    main()
