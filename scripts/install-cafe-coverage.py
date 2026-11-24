"""Install the validated r97 additions from the local staging directories."""
import csv
import json
import shutil

from coverage_source import ROOT, SOURCE
from glb import load


def read(path):
    return json.loads(path.read_text('utf8'))


def write(path, obj):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', 'utf8')
    temporary.replace(path)


def validate(path, clip):
    document, buffer = load(path)
    if not document.get('meshes') or not document.get('images') or not buffer:
        raise ValueError(f'Incomplete source geometry or textures: {path}')
    if not any(a['name'] == clip and a['channels'] for a in document['animations']):
        raise ValueError(f'Unbound clip {clip}: {path}')
    if any(entry.get('uri') for key in ('images', 'buffers') for entry in document.get(key, [])):
        raise ValueError(f'External resource referenced: {path}')


def main():
    assets = SOURCE / 'coverage-furniture'
    expected = ROOT / 'test-results/coverage-2026-11-23/missing-modeled-furniture.csv'
    with expected.open(encoding='utf-8-sig') as stream:
        required = {'f' + row['id'] for row in csv.DictReader(stream)}
    entries = read(assets / 'catalog.json')
    if len(entries) != len(required) or {entry['id'] for entry in entries} != required:
        raise ValueError('Staged furniture inventory differs from the r97 coverage audit')
    for entry in entries:
        validate(assets / 'models' / entry['model'], entry['clip'])
    characters = SOURCE / 'coverage-characters'
    plans = read(SOURCE / 'coverage-characters-report.json')
    if len(plans) != 2 or any(plan['status'] != 'ready' for plan in plans):
        raise ValueError('The two new character timelines must be ready before installing')
    for plan in plans:
        key = plan['character']
        staged = characters / key
        manifest = read(staged / 'character.json')
        model = plan['model']
        interaction = next(f for f in manifest['furniture'] if f['model'] == model)
        validate(staged / model, interaction['clip'])
        if key == 'rana':
            validate(staged / manifest['model'], manifest['animations']['idle'])

    target = ROOT / 'furniture'
    original = read(target / 'catalog.json')
    for entry in entries:
        shutil.copyfile(assets / 'models' / entry['model'], target / 'models' / entry['model'])
    write(target / 'catalog.json', [entry for entry in original if entry['id'] not in required] + entries)
    for plan in plans:
        key = plan['character']
        staged = characters / key
        target = ROOT / 'characters' / key
        target.mkdir(exist_ok=True)
        if key == 'rana':
            shutil.copyfile(staged / 'model.glb', target / 'model.glb')
            if (staged / 'thumbnail.png').exists():
                shutil.copyfile(staged / 'thumbnail.png', target / 'thumbnail.png')
        shutil.copyfile(staged / plan['model'], target / plan['model'])
        write(target / 'character.json', read(staged / 'character.json'))
    print(f'{len(entries)} standalone furniture models and {len(plans)} student interactions installed')


if __name__ == '__main__':
    main()
