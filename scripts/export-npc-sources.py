"""Select concrete r97 NPC prefabs and export their original animation bindings."""
import argparse
import csv
import json
import os
import pathlib
import re
import subprocess
from collections import defaultdict

import UnityPy

from coverage_source import ASSETS, ROOT, SOURCE, CachedBundles, acquire, matches, store


STAGE = SOURCE / 'npc-import'
ALIASES = {
    'boxcat': 'boxcat_01_terror_start',
    'sweeper_decagram_colour': 'sweeper_decagram_taser_clour',
    'lore_kunekune_potal': 'lore_kunekune_potal_01',
}
EXISTING = {'plana': 'plana', 'ch0171_enemy': 'yukino'}
EXTRA_NPCS = {
    'battle_npc_np0184', 'battle_npc_np0185', 'npc_erika_original_nonweapon', 'sm011001',
    'dr_npc_0001', 'dr_npc_0002', 'field_npc_riosbot_millenium_nonweapon', 'heliapache04_original',
    'lore_kunekune_nonepotal_01', 'lore_kunekune_nonepotal_02', 'lore_kunekune_nonepotal_03',
    'lore_kunekune_potal_02', 'lore_kunekune_potal_03', 'np0024', 'np0036', 'np0144',
    'rg_sweeper_decagram_taser_mint', 'rg_sweeper_decagram_taser_pink', 'rg_sweeper_decagram_taser_yellow',
    'sweeper_decagram_taser_black', 'sweeper_decagram_taser_yellow',
}
FIELD_NPCS = {
    'cat01', 'np0060_justice_student', 'field_npc_cat3', 'field_npc_np0143_ar_weapon',
    'field_npc_np0143_sg_weapon', 'field_npc_np0143_sr_weapon', 'np0132', 'np0133',
    'np0138_nonweapon', 'yoheki_normal1', 'market_animal2',
}


class Sources:
    def __init__(self):
        self.bundles = CachedBundles()
        catalog = json.loads((SOURCE / 'catalog.json').read_text('utf8'))
        self.packs = {b['Name']: p['PackName'] for p in catalog['FullPatchPacks'] for b in p['BundleFiles']}

    def path(self, name):
        item = self.bundles.catalog[name]
        pack = self.packs[name]
        for base in (SOURCE, ASSETS):
            selected = base / 'selected' / name
            if matches(selected, item):
                return selected
            archive = base / 'packs' / pack
            if archive.is_file():
                z = self.bundles.archive(archive)
                if name in z.NameToInfo and z.getinfo(name).CRC == item['Crc']:
                    store(SOURCE / 'selected', item, z.read(name))
                    return SOURCE / 'selected' / name
        return acquire({name})[name]


def names_in(env):
    for asset in env.objects:
        if asset.type.name != 'AssetBundle':
            continue
        for path, entry in asset.read().m_Container:
            if path.lower().endswith('.prefab'):
                yield path, entry.asset.read()


def roots_for(group, sources, candidates):
    base = ALIASES.get(group, group)
    choices = []
    for name in candidates:
        path = sources.path(name)
        env = UnityPy.load(str(path))
        for prefab, go in names_in(env):
            stem = pathlib.PurePosixPath(prefab).stem
            lower = stem.lower()
            if lower.startswith(('fx_', 'strategy_', 'echelon_', 'cafe_', 'projectile_')):
                continue
            if group == 'bgnpc_sportsfesta' and not lower.endswith('_idle_01'):
                continue
            if group == 'arona' and lower != 'arona_original_gacha':
                continue
            if '_mxload-prefabs-' not in name and lower not in (base, base + '_mesh', base + '_original_mesh') and not lower.startswith(group + '_'):
                continue
            has_body = any(o.type.name in ('MeshFilter', 'SkinnedMeshRenderer') and o.read().m_Mesh.m_PathID
                           for o in env.objects)
            if has_body:
                row = {'group': group, 'prefab': prefab, 'name': stem, 'bundle': name, 'path': str(path)}
                if group == 'arona':
                    row['animationRoot'] = 'Arona_Original_Mesh'
                choices.append(row)
    if group == 'bgnpc_sportsfesta':
        return choices
    choices.sort(key=lambda x: (x['name'].lower() == base, '_mxload-prefabs-' in x['bundle'], x['bundle']), reverse=True)
    return choices[:1]


def select(sources, groups):
    by_group = defaultdict(list)
    for name in sources.packs:
        match = re.match(r'^character-([^/]+?)-_mxload-prefabs-|^assets-_mx-npcs-(.*?)-_mxdependency-prefabs-', name)
        if match:
            by_group[match[1] or match[2]].append(name)
    result = []
    for group in sorted(groups):
        if group in EXISTING and (ROOT / 'characters' / EXISTING[group] / 'character.json').is_file():
            result.append({'group': group, 'existing': EXISTING[group]})
            continue
        candidates = by_group[group] + by_group[ALIASES[group]] if group in ALIASES and ALIASES[group] != group else by_group[group]
        direct = [n for n in candidates if n.startswith('character-')]
        choices = roots_for(group, sources, direct or candidates)
        if not choices and direct:
            choices = roots_for(group, sources, [n for n in candidates if n not in direct])
        result.extend(choices or [{'group': group, 'reason': 'No independent rendered prefab in the associated bundles'}])
    return result


def select_field_npcs(sources, selected):
    pending = set(selected)
    records = []
    for bundle in sources.packs:
        if not pending or not bundle.startswith('field-npc-_mxload-prefabs-'):
            continue
        path = sources.path(bundle)
        for prefab, go in names_in(UnityPy.load(str(path))):
            key = go.m_Name.lower().removeprefix('npc_')
            if key in pending:
                records.append({'group': 'field_' + key, 'prefab': prefab, 'name': go.m_Name,
                                'bundle': bundle, 'path': str(path)})
                pending.remove(key)
    return records + [{'group': 'field_' + key, 'reason': 'Field prefab missing'} for key in sorted(pending)]


def dependencies(sources, targets):
    resolver = sources.bundles
    groups = {p['group'] for p in targets}
    paths = {p['bundle']: pathlib.Path(p['path']) for p in targets}
    for name in sources.packs:
        match = re.match(r'^assets-_mx-npcs-(.*?)-_mxdependency-(animationclips|meshes|materials|textures|animatorcontrollers)-', name)
        if match and match[1] in groups:
            paths[name] = sources.path(name)
    queue = list(paths.values())
    seen = set()
    while queue:
        env = UnityPy.load(str(queue.pop()))
        for f in env.cabs.values():
            for reference in getattr(f, 'externals', []):
                cab = pathlib.PurePosixPath(reference.path.replace('\\', '/')).name.lower()
                if cab in seen:
                    continue
                seen.add(cab)
                try:
                    path = resolver.dependency(cab, materialize=True)
                except FileNotFoundError:
                    continue
                if path.name in paths:
                    continue
                paths[path.name] = path
                if re.search(r'(?:materials|meshes|animatorcontrollers|prefabs)-', path.name) and 'effect' not in path.name:
                    queue.append(path)
    return paths


def export(sources, targets, index):
    paths = dependencies(sources, targets)
    env = UnityPy.load(*[str(p) for n, p in paths.items() if '-animationclips-' in n])
    clips_by_group = defaultdict(set)
    for o in env.objects:
        if o.type.name != 'AnimationClip':
            continue
        parent = getattr(o.assets_file.parent, 'name', '')
        match = re.match(r'^assets-_mx-npcs-(.*?)-_mxdependency-animationclips-', parent)
        if match:
            clips_by_group[match[1]].add(o.read().m_Name)
    bindings = {}
    for target in targets:
        group, name = target['group'], target['name']
        clips = clips_by_group[group]
        if group == 'bgnpc_sportsfesta':
            prefix = name.lower().split('_idle_')[0]
            clips = {c for c in clips if c.lower().startswith(prefix + '_')}
        original = [c for c in sorted(clips) if not re.search(r'(?:^fx_|_cam(?:0|\b|_)|_uiwork_)', c, re.I)]
        bindings[name] = original
    selected = {p['bundle'] for p in targets}
    out = STAGE / f'exported-{index:02}'
    request = {'schema_version': 0, 'operation': 'export_primary_content', 'output_directory': str(out), 'concurrency': 2,
               'inputs': [{'path': str(p), 'node_id': n, 'target': n in selected} for n, p in sorted(paths.items())]}
    req = STAGE / f'export-{index:02}.json'
    bind = STAGE / f'bindings-{index:02}.json'
    req.write_text(json.dumps(request), 'utf8')
    bind.write_text(json.dumps(bindings), 'utf8')
    print(f'NPC batch {index}: {len(targets)} models, {len(paths)} source bundles', flush=True)
    with (STAGE / f'export-{index:02}.log').open('w', encoding='utf8') as log:
        subprocess.run([str(ROOT / '.cache/dotnet/dotnet.exe'), str(ASSETS / 'euler-exporter/AssetRipperExporter.dll'),
                        str(req), str(STAGE / f'export-{index:02}-result.json')],
                       env={**os.environ, 'BA_FURNITURE_BINDINGS': str(bind), 'BA_COMPLETE_PATH_CACHE': '1'},
                       check=True, stdout=log, stderr=subprocess.STDOUT)
    for row in targets:
        row['export'] = str(out)
        row['request'] = str(req)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--only', nargs='+')
    cli.add_argument('--plan-only', action='store_true')
    args = cli.parse_args()
    with (ROOT / 'test-results/coverage-2026-11-23/non-student-model-groups.csv').open(encoding='utf-8-sig') as stream:
        groups = {r['resourceGroup'] for r in csv.DictReader(stream)} | EXTRA_NPCS
    if args.only:
        groups &= set(args.only)
    STAGE.mkdir(exist_ok=True)
    sources = Sources()
    field = FIELD_NPCS if not args.only else {key for key in FIELD_NPCS if 'field_' + key in args.only}
    plan = select(sources, groups) + select_field_npcs(sources, field)
    file = STAGE / ('sample.json' if args.only else 'inventory.json')
    file.write_text(json.dumps(plan, indent=2), 'utf8')
    if args.plan_only:
        return
    ready = [row for row in plan if 'prefab' in row]
    for i in range(0, len(ready), 16):
        export(sources, ready[i:i + 16], i // 16)
        file.write_text(json.dumps(plan, indent=2), 'utf8')


if __name__ == '__main__':
    main()
