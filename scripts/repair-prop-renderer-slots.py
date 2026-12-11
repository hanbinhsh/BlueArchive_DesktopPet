"""Restore child-renderer event targets in packs affected by a shifted weapon slot."""
from pathlib import Path

from glb import load, save
from renderer_event_layout import LAYOUTS, renderer_event_layout
from visibility import attach_visibility

ROOT = Path(__file__).resolve().parents[1]

# Obsolete targets in shipped GLBs. Replace their event tracks alongside
# the corrected ones, leaving other scene animation/visibility work intact.
OLD_TARGETS = {
    'hoshino_swimsuit': {'Hoshino_Swimsuit_Weapon'},
    'aris_battle': {'CH0334_Weapon01'},
    'aris_battle_carrier': {'CH0334_Head_Body', 'CH0334_Body'},
    'izuna': {'Izuna_Original_Halo'},
}


def repair(path, actor):
    doc, binary = load(path)
    extras = doc['scenes'][0]['extras']
    vis = extras.get('BA_pet_visibility', {}).get('clips', {})
    names = renderer_event_layout(actor, [])
    targets = set(LAYOUTS[actor].values()) | OLD_TARGETS[actor]
    trial = {'nodes':doc['nodes'], 'scenes':[{'extras':{'BAAD_unity_animation':extras['BAAD_unity_animation']}}]}
    attach_visibility(trial, names)
    new = trial['scenes'][0]['extras']['BA_pet_visibility']['clips']
    changed = False
    for clip in extras['BAAD_unity_animation']['clips']:
        if not any('ChildRenderer' in e['function'] for e in clip['events']):
            continue
        track = clip['track']
        def targeted(entry):
            return doc['nodes'][entry['node']]['name'] in targets
        kept = [entry for entry in vis[track] if not targeted(entry)]
        result = kept + [entry for entry in new[track] if targeted(entry)]
        if result != vis[track]:
            vis[track] = result
            changed = True
    if changed:
        temp = path.with_suffix('.glb.tmp')
        save(temp, doc, binary)
        temp.replace(path)
        print(path.relative_to(ROOT))


if __name__ == '__main__':
    for actor in OLD_TARGETS:
        for path in sorted((ROOT/'characters'/actor).glob('*.glb')):
            repair(path, actor)
