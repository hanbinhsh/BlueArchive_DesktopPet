"""Import missing official Unity AnimationClips into existing NPC GLBs.

Fixes NPCs that originally received `source-pose` or incomplete clip sets because:
1. Field NPCs (`NPC_Cat01`, `NPC_Field_NPC_Cat3`, `NPC_market_animal2`, `NPC_NP0060`,
   `NPC_NP0132`, `NPC_NP0133`, `NPC_NP0138`, `NPC_Yoheki_Normal1`, `NPC_NP0143_*`,
   `Field_NPC_RiosBot_Millenium_NonWeapon`, `NP0024`, `NP0036`) have their official
   clips in `assets-_mx-field-npcs-_mxdependency-animationclips-*.bundle` and their
   Animator on child `Field_NPC_*` GameObjects.
2. `BGNPC_SportsFesta_01..06_Idle_01` share all 9 `BGNPC_SportsFesta_*` clips
   (without `_01_`..`_06_` in the clip name).
3. `RG_Sweeper_Decagram_Taser_{Mint,Pink,Yellow}` share the `Sweeper_Decagram_Taser_*`
   clips (including `Normal_Idle`, attack, move, death, panic).
4. `EN0003` and `HoverCraft_Missile_AntiAirGun` have official clips in their own
   `assets-_mx-npcs-*-_mxdependency-animationclips-*` bundles.
"""
import copy
import json
import os
import pathlib
import re
import subprocess
import sys
from collections import defaultdict
from importlib.machinery import SourceFileLoader

import UnityPy

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from glb import compact, load, save

PREPARE = SourceFileLoader('prepare_npc_roster', str(ROOT / 'scripts/prepare-npc-roster.py')).load_module()
STAGE = ROOT / '.assets/r97/npc-clip-patch'
OUT_DIR = STAGE / 'exported'


def find_local_bundle(pattern: str) -> pathlib.Path:
    for base in (ROOT / '.assets/r97/selected', ROOT / '.assets/selected', ROOT / '.assets/r98/selected'):
        if not base.is_dir():
            continue
        hits = sorted(base.glob(pattern))
        if hits:
            return hits[0]
    raise FileNotFoundError(f'Missing local bundle matching {pattern}')


def list_clips(bundle_path: pathlib.Path) -> list[str]:
    env = UnityPy.load(str(bundle_path))
    return sorted({o.read().m_Name for o in env.objects if o.type.name == 'AnimationClip'})


def filter_clips(clips: list[str], includes: list[str], excludes: list[str] = ()) -> list[str]:
    out = []
    for c in clips:
        cl = c.lower()
        if any(re.search(ex, cl, re.I) for ex in excludes):
            continue
        if re.search(r'(?:^fx_|_cam(?:0|\b|_)|_uiwork_)', cl, re.I):
            continue
        if any(re.search(inc, cl, re.I) for inc in includes):
            out.append(c)
    return sorted(set(out))


def build_specs():
    b_field_prefab_1 = find_local_bundle('field-npc-_mxload-prefabs-2025-07-02_*.bundle')
    b_field_prefab_2 = find_local_bundle('field-npc-_mxload-prefabs-2026-04-27_*.bundle')
    b_field_anim_1 = find_local_bundle('assets-_mx-field-npcs-_mxdependency-animationclips-2025-07-02_*.bundle')
    b_field_anim_2 = find_local_bundle('assets-_mx-field-npcs-_mxdependency-animationclips-2026-04-27_*.bundle')
    b_sports_prefab = find_local_bundle('assets-_mx-npcs-bgnpc_sportsfesta-_mxdependency-prefabs-*.bundle')
    b_sports_anim = find_local_bundle('assets-_mx-npcs-bgnpc_sportsfesta-_mxdependency-animationclips-*.bundle')
    b_sweeper_anim = find_local_bundle('assets-_mx-npcs-sweeper_decagram_taser-_mxdependency-animationclips-*.bundle')
    b_en0003_prefab = find_local_bundle('character-en0003-_mxload-prefabs-*.bundle')
    b_en0003_anim = find_local_bundle('assets-_mx-npcs-en0003-_mxdependency-animationclips-*.bundle')
    b_antiair_prefab = find_local_bundle('character-hovercraft_missile_antiairgun-_mxload-prefabs-*.bundle')
    b_antiair_anim = find_local_bundle('assets-_mx-npcs-hovercraft_missile_antiairgun-_mxdependency-animationclips-*.bundle')
    b_rios_prefab = find_local_bundle('character-field_npc_riosbot_millenium_nonweapon-_mxload-prefabs-*.bundle')
    b_np0024_prefab = find_local_bundle('character-np0024-_mxload-prefabs-*.bundle')
    b_np0036_prefab = find_local_bundle('character-np0036-_mxload-prefabs-*.bundle')
    b_rg_mint = find_local_bundle('character-rg_sweeper_decagram_taser_mint-_mxload-prefabs-*.bundle')
    b_rg_pink = find_local_bundle('character-rg_sweeper_decagram_taser_pink-_mxload-prefabs-*.bundle')
    b_rg_yellow = find_local_bundle('character-rg_sweeper_decagram_taser_yellow-_mxload-prefabs-*.bundle')

    clips_f1 = list_clips(b_field_anim_1)
    clips_f2 = list_clips(b_field_anim_2)
    clips_sports = list_clips(b_sports_anim)
    clips_sweeper = list_clips(b_sweeper_anim)
    clips_en0003 = list_clips(b_en0003_anim)
    clips_antiair = list_clips(b_antiair_anim)

    specs = [
        # Field NPCs (2025-07-02)
        ('npc_field_cat01', 'NPC_Cat01', ['Field_NPC_Cat', 'NPC_Cat01'], b_field_prefab_1, [b_field_anim_1],
         filter_clips(clips_f1, [r'field_npc_cat_'])),
        ('npc_field_np0060_justice_student', 'NPC_NP0060_Justice_Student', ['Field_NPC_NP0060_Justice_Student', 'NPC_NP0060_Justice_Student'], b_field_prefab_1, [b_field_anim_1],
         filter_clips(clips_f1, [r'np0060_justice_student'])),
        ('npc_field_npc_riosbot_millenium_nonweapon', 'Field_NPC_RiosBot_Millenium_NonWeapon', ['Field_NPC_RiosBot_Millenium_NonWeapon'], b_rios_prefab, [b_field_anim_1],
         filter_clips(clips_f1, [r'riosbot_millenium_nonweapon'])),
        ('npc_np0024', 'NP0024', ['NP0024', 'Field_NPC_NP0024_Trinity_Student_NonWeapon'], b_np0024_prefab, [b_field_anim_1],
         filter_clips(clips_f1, [r'field_npc_np0024_trinity_student'])),
        ('npc_np0036', 'NP0036', ['NP0036', 'Field_NPC_NP0036_Millennium_Student_NonWeapon'], b_np0036_prefab, [b_field_anim_1],
         filter_clips(clips_f1, [r'field_npc_np0036_millennium_student'])),

        # Field NPCs (2026-04-27)
        ('npc_field_field_npc_cat3', 'NPC_Field_NPC_Cat3', ['Field_NPC_Cat3', 'NPC_Field_NPC_Cat3'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'field_npc_cat3_'])),
        ('npc_field_market_animal2', 'NPC_market_animal2', ['Field_NPC_market_animal2', 'NPC_market_animal2'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'field_npc_market_animal2_'])),
        ('npc_field_np0132', 'NPC_NP0132', ['Field_NPC_NP0132', 'NPC_NP0132'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'field_npc_np0132_'])),
        ('npc_field_np0133', 'NPC_NP0133', ['Field_NPC_NP0133', 'NPC_NP0133'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'field_npc_np0133_'])),
        ('npc_field_np0138_nonweapon', 'NPC_NP0138_NonWeapon', ['Field_NPC_NP0138_NonWeapon', 'NPC_NP0138_NonWeapon'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'field_npc_np0138_nonweapon_'])),
        ('npc_field_yoheki_normal1', 'NPC_Yoheki_Normal1', ['Field_NPC_Yoheki_Normal1', 'NPC_Yoheki_Normal1'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'field_npc_yoheki_normal1_'])),
        ('npc_field_field_npc_np0143_ar_weapon', 'NPC_Field_NPC_NP0143_AR_Weapon', ['Field_NPC_NP0143_AR_Weapon', 'NPC_Field_NPC_NP0143_AR_Weapon'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'np0143_ar_weapon'])),
        ('npc_field_field_npc_np0143_sg_weapon', 'NPC_Field_NPC_NP0143_SG_Weapon', ['Field_NPC_NP0143_SG_Weapon', 'NPC_Field_NPC_NP0143_SG_Weapon'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'np0143_sg_weapon'])),
        ('npc_field_field_npc_np0143_sr_weapon', 'NPC_Field_NPC_NP0143_SR_Weapon', ['Field_NPC_NP0143_SR_Weapon', 'NPC_Field_NPC_NP0143_SR_Weapon'], b_field_prefab_2, [b_field_anim_2],
         filter_clips(clips_f2, [r'np0143_sr_weapon'])),

        # SportsFesta BGNPCs (all 6 share the 9 clips)
        *[
            (f'npc_bgnpc_sportsfesta_0{i}_idle_01', f'BGNPC_SportsFesta_0{i}_Idle_01',
             [f'BGNPC_SportsFesta_0{i}_Idle_01'], b_sports_prefab, [b_sports_anim],
             filter_clips(clips_sports, [r'bgnpc_sportsfesta_']))
            for i in range(1, 7)
        ],

        # RG Sweeper Decagram Taser (Mint / Pink / Yellow)
        ('npc_rg_sweeper_decagram_taser_mint', 'RG_Sweeper_Decagram_Taser_Mint', ['RG_Sweeper_Decagram_Taser_Mint'], b_rg_mint, [b_sweeper_anim],
         filter_clips(clips_sweeper, [r'sweeper_decagram_taser_'])),
        ('npc_rg_sweeper_decagram_taser_pink', 'RG_Sweeper_Decagram_Taser_Pink', ['RG_Sweeper_Decagram_Taser_Pink'], b_rg_pink, [b_sweeper_anim],
         filter_clips(clips_sweeper, [r'sweeper_decagram_taser_'])),
        ('npc_rg_sweeper_decagram_taser_yellow', 'RG_Sweeper_Decagram_Taser_Yellow', ['RG_Sweeper_Decagram_Taser_Yellow'], b_rg_yellow, [b_sweeper_anim],
         filter_clips(clips_sweeper, [r'sweeper_decagram_taser_'])),

        # EN0003 & HoverCraft_Missile_AntiAirGun
        ('npc_en0003', 'EN0003', ['EN0003', 'Perorozilla_Colour', 'EN0003_Weapon'], b_en0003_prefab, [b_en0003_anim],
         filter_clips(clips_en0003, [r'^en0003_'])),
        ('npc_hovercraft_missile_antiairgun', 'HoverCraft_Missile_AntiAirGun', ['HoverCraft_Missile_AntiAirGun'], b_antiair_prefab, [b_antiair_anim],
         filter_clips(clips_antiair, [r'^hovercraft_missile_antiairgun_'])),
    ]
    return specs


def collect_deps(seed_bundles: list[pathlib.Path]) -> dict[str, pathlib.Path]:
    # Build cab -> bundle map from local selected folders
    cab_map = {}
    for idx_name in ('.assets/r97/cab-index.json', '.assets/cab-index.json', '.assets/local-cab-index.json'):
        p = ROOT / idx_name
        if not p.exists():
            continue
        raw = json.loads(p.read_text('utf8'))
        cabs = raw.get('cabs', raw)
        for cab, val in cabs.items():
            bn = val[1] if isinstance(val, list) else os.path.basename(str(val))
            for folder in (ROOT / '.assets/r97/selected', ROOT / '.assets/selected'):
                fp = folder / bn
                if fp.exists():
                    cab_map[cab.lower()] = fp
                    break
    paths = {b.name: b for b in seed_bundles}
    queue = list(seed_bundles)
    seen = set()
    while queue:
        bp = queue.pop()
        try:
            env = UnityPy.load(str(bp))
        except Exception:
            continue
        for f in env.cabs.values():
            for ext in getattr(f, 'externals', []):
                cab = pathlib.PurePosixPath(ext.path.replace('\\', '/')).name.lower()
                if cab in seen:
                    continue
                seen.add(cab)
                dep = cab_map.get(cab)
                if not dep or dep.name in paths:
                    continue
                if 'effect' in dep.name.lower() or 'audio' in dep.name.lower():
                    continue
                paths[dep.name] = dep
                if re.search(r'(?:meshes|materials|animatorcontrollers|prefabs)-', dep.name):
                    queue.append(dep)
    return paths


def export_all(specs):
    STAGE.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target_bundles = []
    anim_bundles = []
    bindings = {}
    for cid, stem, anim_keys, pref_b, anim_bs, clip_list in specs:
        target_bundles.append(pref_b)
        anim_bundles.extend(anim_bs)
        for k in anim_keys:
            bindings[k] = sorted(set(bindings.get(k, [])) | set(clip_list))
    selected_names = {b.name for b in target_bundles}
    paths = collect_deps(list(dict.fromkeys(target_bundles + anim_bundles)))
    req_obj = {
        'schema_version': 0,
        'operation': 'export_primary_content',
        'output_directory': str(OUT_DIR),
        'concurrency': 2,
        'inputs': [{'path': str(p), 'node_id': n, 'target': n in selected_names} for n, p in sorted(paths.items())],
    }
    req_p = STAGE / 'request.json'
    bind_p = STAGE / 'bindings.json'
    res_p = STAGE / 'result.json'
    log_p = STAGE / 'export.log'
    req_p.write_text(json.dumps(req_obj, indent=2), 'utf8')
    bind_p.write_text(json.dumps(bindings, indent=2), 'utf8')
    print(f'Running AssetRipperExporter on {len(specs)} NPCs ({len(paths)} bundles)...', flush=True)
    with log_p.open('w', encoding='utf8') as log:
        subprocess.run(
            [str(ROOT / '.cache/dotnet/dotnet.exe'), str(ROOT / '.assets/euler-exporter/AssetRipperExporter.dll'),
             str(req_p), str(res_p)],
            env={**os.environ, 'BA_FURNITURE_BINDINGS': str(bind_p), 'BA_COMPLETE_PATH_CACHE': '1'},
            check=True, stdout=log, stderr=subprocess.STDOUT,
        )
    print('AssetRipperExporter complete.', flush=True)


class DummyExporter:
    def __init__(self, doc, data):
        self.doc = doc
        self.data = bytearray(data)
        self.visibility = {}


def merge_clips(specs):
    all_glbs = list(OUT_DIR.rglob('*.glb'))
    print(f'Exported GLBs found: {len(all_glbs)}')
    updated = []
    for cid, stem, anim_keys, pref_b, anim_bs, clip_list in specs:
        # Find best matching exported glb (check stem or any anim_key)
        cands = []
        patterns = [re.compile(re.escape(k) + r'(?:_\d+)?$', re.I) for k in [stem, *anim_keys]]
        for p in all_glbs:
            if p.stat().st_size < 20:
                continue
            if any(pat.fullmatch(p.stem) for pat in patterns):
                cands.append(p)
        if not cands:
            print(f'  SKIP {cid}: no exported GLB for {stem}/{anim_keys}')
            continue
        best_doc, best_raw = None, None
        best_score = (-1, -1)
        for p in cands:
            d, r = load(p)
            sc = (len(d.get('animations', [])), len(d.get('meshes', [])))
            if sc > best_score:
                best_score = sc
                best_doc, best_raw = d, r
        if not best_doc or not best_doc.get('animations'):
            print(f'  SKIP {cid}: exported GLB has 0 animations (candidates={[c.name for c in cands]})')
            continue

        # Load existing character model.glb & character.json
        char_dir = ROOT / 'characters' / cid
        glb_path = char_dir / 'model.glb'
        manifest_path = char_dir / 'character.json'
        cur_doc, cur_raw = load(glb_path)
        manifest = json.loads(manifest_path.read_text('utf8'))

        # Bind exported animations onto cur_doc nodes!
        raw_clips = best_doc['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])
        metadata = {c['track']: c for c in raw_clips}
        dummy = DummyExporter(copy.deepcopy(cur_doc), cur_raw)
        # Keep existing visibility defaults
        old_vis = cur_doc['scenes'][0].get('extras', {}).get('BA_pet_visibility', {})
        dummy.visibility = {int(k): v for k, v in old_vis.get('defaults', {}).items()}
        bound = PREPARE.bind_animations(dummy, best_doc, best_raw, metadata)
        if not bound:
            print(f'  SKIP {cid}: 0 animations bound onto existing nodes!')
            continue

        # Merge with any existing non-source-pose animations
        existing_anims = {a['name']: a for a in cur_doc.get('animations', [])
                          if a['name'] not in ('source-pose', 'source-pose-preview')}
        existing_meta = {c['track']: c for c in cur_doc['scenes'][0].get('extras', {}).get('BAAD_unity_animation', {}).get('clips', [])}
        new_anims = []
        new_meta = []
        seen_names = set()
        for clip_name, (anim_obj, clip_meta, ignored) in bound.items():
            new_anims.append(anim_obj)
            new_meta.append(clip_meta)
            seen_names.add(anim_obj['name'])
        for aname, aobj in existing_anims.items():
            if aname not in seen_names:
                new_anims.append(aobj)
                if aname in existing_meta:
                    new_meta.append(existing_meta[aname])

        dummy.doc['animations'] = new_anims
        vis_tracks = PREPARE.visible_tracks(dummy, bound)
        # Preserve any old clip visibility tracks for kept clips
        merged_vis_clips = dict(old_vis.get('clips', {}))
        merged_vis_clips.update(vis_tracks['clips'])
        extras = dummy.doc['scenes'][0].setdefault('extras', {})
        extras['BA_pet_visibility'] = {'defaults': vis_tracks['defaults'], 'clips': merged_vis_clips}
        extras['BAAD_unity_animation'] = {'schema_version': 0, 'clips': new_meta}

        # Rebuild actions list cleanly using prepare-npc-roster logic
        # Also include existing non-source-pose clips in bound_for_actions if any
        all_bound_for_actions = dict(bound)
        for aname, aobj in existing_anims.items():
            src_name = existing_meta.get(aname, {}).get('name') or aname.split('--')[0]
            if src_name not in all_bound_for_actions:
                all_bound_for_actions[src_name] = (aobj, existing_meta.get(aname, {'name': src_name, 'track': aname}), [])

        actions = PREPARE.authored_actions(all_bound_for_actions, stem)
        if not any(a['id'] == 'idle' for a in actions):
            # Pick first action as idle if none matched idle regex (e.g., EN0003_BattleReady)
            first = actions[0]
            first['id'] = 'idle'
            first['label'] = '待机'
            first['category'] = '常用'

        idle_clip = next(a['clip'] for a in actions if a['id'] == 'idle')
        interact_clip = next((a['clip'] for a in actions if a['id'] == 'interact'), None)
        if not interact_clip:
            other = next((a for a in actions if a['clip'] != idle_clip), None)
            if other:
                interact_clip = other['clip']
            else:
                interact_clip = 'source-pose-preview'
                orig = next(a for a in dummy.doc['animations'] if a['name'] == idle_clip)
                dummy.doc['animations'].append({**copy.deepcopy(orig), 'name': interact_clip})

        manifest['animations'] = {'idle': idle_clip, 'interact': interact_clip}
        manifest['actions'] = actions
        manifest['note'] = '日服 r97 原版 NPC 模型与绑定动作。'

        save(glb_path, dummy.doc, compact(dummy.doc, dummy.data))
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', 'utf8')
        print(f'  OK {cid}: {len(actions)} actions (idle={idle_clip})')
        updated.append((cid, len(actions), idle_clip))
    print(f'\nTotal NPCs updated with official animations: {len(updated)}')


if __name__ == '__main__':
    specs = build_specs()
    if '--merge-only' not in sys.argv:
        export_all(specs)
    merge_clips(specs)
