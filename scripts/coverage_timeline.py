"""Read source bindings and clips from the cafe PlayableDirector."""
from UnityPy.classes import PPtr


def tracks_of(director, env, bundles):
    root = bundles.resolve(env, director.m_PlayableAsset).object_reader
    bindings = {}
    for binding in director.m_SceneBindings:
        if binding.value.m_PathID:
            target = bundles.resolve(env, binding.value)
            if hasattr(target, 'm_GameObject'):
                target = bundles.resolve(env, target.m_GameObject)
            bindings[binding.key.m_PathID] = target.m_Name

    def pointer(owner, value):
        return bundles.resolve(env, PPtr(**value, assetsfile=owner.assets_file)).object_reader

    def walk(owner, children, parents):
        for child in children:
            track = pointer(owner, child)
            data = track.read_typetree()
            name = data['m_Name']
            clips = []
            for segment in data.get('m_Clips', []):
                asset = pointer(track, segment['m_Asset'])
                playable = asset.read_typetree()
                if playable.get('m_Clip', {}).get('m_PathID'):
                    clip_name = pointer(asset, playable['m_Clip']).read().m_Name
                    clips.append({'name': clip_name, 'start': segment['m_Start'], 'duration': segment['m_Duration'],
                                  'clipIn': segment['m_ClipIn'], 'speed': segment['m_TimeScale'],
                                  'offset': playable.get('m_Position'), 'rotation': playable.get('m_EulerAngles')})
            if clips:
                yield {'name': name, 'parents': parents, 'binding': bindings.get(track.path_id), 'clips': clips,
                       'position': data.get('m_Position'), 'rotation': data.get('m_EulerAngles')}
            yield from walk(track, data.get('m_Children', []), parents + [name])

    return list(walk(root, root.read_typetree()['m_Tracks'], []))


def get_director(env, name):
    return next(o.read() for o in env.objects if o.type.name == 'PlayableDirector'
                and o.read().m_GameObject.read().m_Name == name and o.read().m_PlayableAsset.m_PathID)


def effects_of(director, group, env, bundles):
    def read(owner, ref):
        return bundles.resolve(env, PPtr(**ref, assetsfile=owner.assets_file))

    references = dict(director.object_reader.read_typetree()['m_ExposedReferences']['m_References'])
    root = bundles.resolve(env, director.m_PlayableAsset).object_reader

    def visit(track, in_group=False):
        data = track.read_typetree()
        in_group = in_group or data['m_Name'] == group
        if in_group:
            for segment in data.get('m_Clips', []):
                asset = read(track, segment['m_Asset']).object_reader
                playable = asset.read_typetree()
                exposed = playable.get('sourceGameObject')
                if not exposed:
                    continue
                reference = references.get(exposed['exposedName'], exposed['defaultValue'])
                if not reference['m_PathID']:
                    continue
                anchor = read(director.object_reader, reference)
                if not hasattr(anchor, 'm_Component'):
                    anchor = bundles.resolve(env, anchor.m_GameObject)
                prefab = playable.get('prefabGameObject', {})
                existing = not prefab.get('m_PathID')
                go = anchor if existing else read(asset, prefab)
                yield data['m_Name'], anchor, go, {
                    'start': segment['m_Start'], 'duration': segment['m_Duration'],
                    'clipIn': segment['m_ClipIn'], 'speed': segment['m_TimeScale'],
                    'seed': playable.get('particleRandomSeed', 0), 'existing': existing,
                }
        for child in data.get('m_Children', []):
            yield from visit(read(track, child).object_reader, in_group)

    for ref in root.read_typetree()['m_Tracks']:
        yield from visit(read(root, ref).object_reader)


