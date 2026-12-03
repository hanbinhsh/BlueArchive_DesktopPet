"""Attach exported official character interaction particles (pickup, interact,
victory, callsign, tactical_start, idle, walk) into each character's model.glb.

Idempotent: backs up each character's pristine model.glb into
.assets/char-action-fx/base/<cid>/model.glb before first attachment.
"""
import copy, json, pathlib, shutil, sys
from glb import load, save, compact
from fx_attacher import attach_effect

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
fxdir = W / 'char-action-fx'
base_dir = fxdir / 'base'
base_dir.mkdir(parents=True, exist_ok=True)


def find_target_node(doc, binding_name):
    nodes = doc.get('nodes', [])
    # Exact match preferring non-mesh transform node
    exact = [i for i, n in enumerate(nodes) if n.get('name') == binding_name]
    if len(exact) > 1:
        no_mesh = [i for i in exact if 'mesh' not in nodes[i]]
        if no_mesh:
            exact = no_mesh
    if exact:
        return exact[0]
    # Case-insensitive match
    bl = binding_name.lower()
    ci = [i for i, n in enumerate(nodes) if n.get('name', '').lower() == bl]
    if ci:
        return ci[0]
    # Fallback to bone_root or Bip001 or first scene root
    for fb in ('bone_root', 'Bip001'):
        m = [i for i, n in enumerate(nodes) if n.get('name') == fb]
        if m:
            return m[0]
    return doc['scenes'][0]['nodes'][0]


def main():
    source = json.loads((fxdir / 'source.json').read_text(encoding='utf8'))
    effects = source['effects']
    only = set(sys.argv[1:])

    report = []
    total_chars = 0
    total_particles = 0
    total_omitted = 0

    for cid, spawns in sorted(source['characters'].items()):
        if only and cid not in only:
            continue
        char_dir = R / 'characters' / cid
        manifest_path = char_dir / 'character.json'
        if not manifest_path.exists():
            continue
        manifest = json.loads(manifest_path.read_text(encoding='utf8'))
        model_path = char_dir / manifest['model']
        backup = base_dir / cid / manifest['model']
        backup.parent.mkdir(parents=True, exist_ok=True)
        if not backup.exists():
            shutil.copyfile(model_path, backup)

        doc, binary = load(backup)
        cur_doc, cur_binary = load(model_path)
        bak_clips = {a['name'] for a in doc.get('animations', [])}
        cur_clips = {a['name'] for a in cur_doc.get('animations', [])}
        # If model_path gained new clips (e.g. Victory_Interaction) since backup was created,
        # attach only the newly missing clip spawns directly onto model_path so we NEVER lose clips!
        already_attached_clips = set()
        if not cur_clips.issubset(bak_clips):
            doc, binary = cur_doc, cur_binary
            for m in doc.get('materials', []):
                sp_ex = (m.get('extras') or {}).get('BA_cafeParticle')
                if sp_ex and sp_ex.get('clip'):
                    already_attached_clips.add(sp_ex['clip'])
        # Ensure all target clips actually exist in model.glb
        existing_clips = {a['name'] for a in doc.get('animations', [])}
        material_templates = {m['name']: copy.deepcopy(m) for m in doc.get('materials', []) if m.get('name')}
        texture_cache = {}
        mesh_cache = {}
        entry = {'character': cid, 'spawns': 0, 'particles': 0, 'actions': [], 'omitted': []}

        for sp in spawns:
            clip_name = sp['clip']
            if clip_name not in existing_clips or clip_name in already_attached_clips:
                continue
            effect_tree = effects.get(sp['prefab'])
            if not effect_tree:
                continue
            parent_idx = find_target_node(doc, sp['binding'])
            ctrl = {
                'start': sp['start'],
                'duration': sp['duration'],
                'clipIn': sp.get('clipIn', 0.0),
                'speed': sp.get('speed', 1.0),
                'seed': sp.get('seed', 0),
                'existing': False,
                'persistent': False,
            }
            before = entry['particles']
            attach_effect(
                doc, binary, fxdir, effect_tree, parent_idx, clip_name, ctrl,
                material_templates=material_templates,
                texture_cache=texture_cache,
                mesh_cache=mesh_cache,
                entry=entry,
                max_particles_per_emitter=48,
                namespace='action_fx',
            )
            if entry['particles'] > before:
                entry['spawns'] += 1
                if sp['action'] not in entry['actions']:
                    entry['actions'].append(sp['action'])

        if entry['particles'] > 0:
            doc['extensionsUsed'] = list(set(doc.get('extensionsUsed', []) + ['KHR_materials_unlit']))
            save(model_path, doc, compact(doc, binary))
            total_chars += 1
            total_particles += entry['particles']
        total_omitted += len(entry['omitted'])
        report.append(entry)
        if total_chars % 25 == 0 and entry['particles'] > 0:
            print(f'  Attached FX to {total_chars} characters ({total_particles} particles)...', flush=True)

    (R / 'test-results').mkdir(exist_ok=True)
    (R / 'test-results/char-action-fx-report.json').write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf8')
    print(f'DONE attach-character-action-fx: {total_chars} characters patched, {total_particles} total particles, {total_omitted} omitted emitters', flush=True)


if __name__ == '__main__':
    main()
