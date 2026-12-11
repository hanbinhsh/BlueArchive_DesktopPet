"""Check published GLB materials against the original prop shaders in the local JP bundles."""
import argparse
import collections
import json
import pathlib
import struct

import UnityPy

from glb import load, save
from prop_materials import TRANSPARENT_PROP_SHADERS, set_transparent_prop

ROOT = pathlib.Path(__file__).resolve().parents[1]


def source_state(material):
    shader = material.m_Shader
    archive = material.object_reader.assets_file
    cab = archive.name if not shader.m_FileID else archive.externals[shader.m_FileID - 1].path.split('/')[-1]
    name = TRANSPARENT_PROP_SHADERS.get((cab.lower(), shader.m_PathID))
    props = material.m_SavedProperties
    cull = int(dict(props.m_Floats).get('_Cull', 0))
    tint = dict(props.m_Colors).get('_Tint') if name == 'MX/C-Simple-Transparent' else None
    return name, cull, tuple(getattr(tint, ch) for ch in 'rgba') if tint else None


def source_materials():
    bundles = {}
    for path in (ROOT / '.assets').rglob('*.bundle'):
        if '-materials-' in path.name or '-prefabs-' in path.name:
            bundles.setdefault(path.name, path)
    definitions = collections.defaultdict(set)
    for path in bundles.values():
        env = UnityPy.load(str(path))
        for obj in env.objects:
            if obj.type.name != 'Material':
                continue
            material = obj.read()
            definitions[material.m_Name].add(source_state(material))
    return definitions, bundles


def renderer_sources(names, bundles):
    by_renderer = collections.defaultdict(set)
    prefixes = {name.split('_')[0].lower() for name in names}
    for prefix in prefixes:
        files = [str(p) for n, p in bundles.items() if ('-'+prefix+'-') in n]
        env = UnityPy.load(*files)
        for obj in env.objects:
            if obj.type.name not in ('MeshRenderer', 'SkinnedMeshRenderer'):
                continue
            renderer = obj.read()
            for ptr in renderer.m_Materials:
                if not ptr.m_PathID:
                    continue
                try:
                    mat = ptr.read()
                except FileNotFoundError:
                    continue
                if mat.m_Name in names:
                    by_renderer[mat.m_Name, renderer.m_GameObject.read().m_Name].add(source_state(mat))
    return by_renderer


def header(path):
    with path.open('rb') as file:
        file.seek(12)
        size, kind = struct.unpack('<I4s', file.read(8))
        if kind != b'JSON':
            raise ValueError(path)
        return json.loads(file.read(size))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--report', type=pathlib.Path, required=True)
    args = parser.parse_args()
    definitions, bundles = source_materials()
    ambiguous = {name for name, choices in definitions.items() if len(choices) > 1 and any(s for s, _, _ in choices)}
    bindings = renderer_sources(ambiguous, bundles)
    report = {'models': 0, 'sourceNames': len(definitions), 'matched': 0, 'changes': [], 'ambiguous': []}
    for folder in ('characters', 'furniture'):
        for path in sorted((ROOT / folder).rglob('*.glb')):
            report['models'] += 1
            doc = header(path)
            changed = []
            for mi, m in enumerate(doc.get('materials', [])):
                options = definitions.get(m.get('name'), set())
                # Same-name source materials may appear with different shaders.
                if not any(shader for shader, _, _ in options):
                    continue
                if len(options) != 1:
                    users = [n.get('name', '') for n in doc['nodes'] if 'mesh' in n and
                             any(p.get('material') == mi for p in doc['meshes'][n['mesh']]['primitives'])]
                    resolved = [set().union(*(states for (name, owner), states in bindings.items()
                                if name == m['name'] and (user == owner or user.endswith('_'+owner)))) for user in users]
                    if resolved and all(resolved):
                        options = set.union(*resolved)
                if len(options) != 1:
                    report['ambiguous'].append([str(path.relative_to(ROOT)), m['name']])
                    continue
                shader, cull, rgba = next(iter(options))
                if not shader:
                    continue
                report['matched'] += 1
                if m.get('alphaMode') == 'BLEND' and m.get('extras', {}).get('BA_depthWrite') is not True:
                    continue
                before = m.get('alphaMode', 'OPAQUE')
                set_transparent_prop(m, shader, cull, rgba)
                changed.append({'material': m['name'], 'previous': before, 'shader': shader})
            if changed:
                if args.apply:
                    _, binary = load(path)
                    temp = path.with_suffix('.glb.tmp')
                    save(temp, doc, binary)
                    temp.replace(path)
                report['changes'].append({'path': path.relative_to(ROOT).as_posix(), 'materials': changed})
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', 'utf8')
    print('GLBs:', report['models'], 'matched materials:', report['matched'], 'changed GLBs:', len(report['changes']),
          'ambiguous references:', len(report['ambiguous']))


if __name__ == '__main__':
    main()
