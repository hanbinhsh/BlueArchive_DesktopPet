"""Restore only the three EX clips and framing from a known-good desktop build."""
import argparse
import gzip
import json
from pathlib import Path
import struct

from glb import append_accessor, compact, load, read_accessor, save


def restore(previous):
    folder = Path(__file__).resolve().parents[1] / 'characters' / 'erina'
    path = folder / 'model.glb'
    raw = gzip.decompress((previous / 'model.glb.gz').read_bytes())
    json_size = struct.unpack_from('<I', raw, 12)[0]
    original, original_data = json.loads(raw[20:20 + json_size]), raw[28 + json_size:]
    doc, data = load(path)
    node = lambda asset: next(n for n in asset['nodes'] if n['name'] == 'CH0321_Prop' and 'mesh' in n)
    source = original['meshes'][node(original)['mesh']]['primitives']
    target = doc['meshes'][node(doc)['mesh']]['primitives']
    if len(source) != len(target):
        raise ValueError('EX prop primitive layout differs')

    def copy_accessor(index):
        spec = original['accessors'][index]
        return append_accessor(doc, data, read_accessor(original, original_data, index), spec['type'], spec['componentType'])

    for before, after in zip(source, target):
        for key, index in before['attributes'].items():
            if read_accessor(original, original_data, index) != read_accessor(doc, data, after['attributes'][key]):
                raise ValueError(f'EX prop vertex data differs: {key}')
        after['indices'] = copy_accessor(before['indices'])

    def targeted_channels(asset, clip):
        return {asset['nodes'][c['target']['node']]['name']: clip['samplers'][c['sampler']]
                for c in clip['channels'] if c['target']['path'] == 'translation'
                and asset['nodes'][c['target']['node']]['name'] in ('bone_bottle01','bone_bottle02')}

    before = next(c for c in original['animations'] if c['name'].startswith('CH0321_Exs_Cutin_04--'))
    after = next(c for c in doc['animations'] if c['name'] == before['name'])
    for name, sampler in targeted_channels(original, before).items():
        current = targeted_channels(doc, after)[name]
        if read_accessor(original, original_data, sampler['input']) != read_accessor(doc, data, current['input']):
            raise ValueError(f'EX timeline differs: {name}')
        current['output'] = copy_accessor(sampler['output'])

    removed = {i for i, n in enumerate(doc['nodes']) if n['name'].startswith('CH0321_Prop_CutinGroup')}
    if removed:
        # This version appended the temporary prop groups at the end. Keep
        # actor, clip, particle and speech bubble node references intact.
        if removed != set(range(min(removed), len(doc['nodes']))):
            raise ValueError('Temporary EX props are not terminal nodes')
        for parent in [*doc['scenes'], *doc['nodes']]:
            for field in ('nodes', 'children'):
                if field in parent:
                    parent[field] = [i for i in parent[field] if i not in removed]
        for index in sorted(removed, reverse=True):
            mesh = doc['nodes'].pop(index)['mesh']
            if mesh != len(doc['meshes']) - 1:
                raise ValueError('Temporary EX prop mesh is not terminal')
            doc['meshes'].pop()
        visibility = doc['scenes'][0]['extras']['BA_pet_visibility']
        for i in removed:
            visibility['defaults'].pop(str(i), None)
        for clip, tracks in visibility['clips'].items():
            visibility['clips'][clip] = [t for t in tracks if t['node'] not in removed]

    save(path, doc, compact(doc, data))
    manifest_path = folder / 'character.json'
    manifest = json.loads(manifest_path.read_text('utf8'))
    framing = json.loads((previous / 'character.json').read_text('utf8'))['framing']['actions']
    manifest.setdefault('framing', {}).setdefault('actions', {}).update(framing)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', 'utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('previous_erina_assets', type=Path)
    restore(parser.parse_args().previous_erina_assets)
