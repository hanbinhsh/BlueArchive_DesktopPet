"""Install validated r98 additions from .assets/r98/staged into characters/, furniture/, and src/ metadata."""
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from glb import load

STAGE = ROOT / '.assets/r98/staged'


def read_json(path: pathlib.Path):
    return json.loads(path.read_text('utf8'))


def write_json(path: pathlib.Path, obj, compact_json=False):
    tmp = path.with_suffix('.tmp')
    if compact_json:
        tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')), 'utf8')
    else:
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', 'utf8')
    tmp.replace(path)


def validate_glb(path: pathlib.Path, clip: str):
    doc, buf = load(path)
    if not doc.get('meshes') or not doc.get('images') or not buf:
        raise ValueError(f'Incomplete geometry/textures: {path}')
    if not any(a['name'] == clip and a.get('channels') for a in doc.get('animations', [])):
        raise ValueError(f'Unbound clip {clip}: {path}')
    if any(entry.get('uri') for key in ('images', 'buffers') for entry in doc.get(key, [])):
        raise ValueError(f'External resource referenced: {path}')


def main():
    # 1. Validate & install characters
    chars_stage = STAGE / 'characters'
    for cid in ('manami', 'urara', 'asuka'):
        src = chars_stage / cid
        manifest = read_json(src / 'character.json')
        validate_glb(src / manifest['model'], manifest['animations']['idle'])
        for furn in manifest.get('furniture', []):
            validate_glb(src / furn['model'], furn['clip'])
        dst = ROOT / 'characters' / cid
        dst.mkdir(parents=True, exist_ok=True)
        for p in src.iterdir():
            if p.is_file():
                shutil.copyfile(p, dst / p.name)
        print(f'Installed character: {cid} ({len(manifest["actions"])} actions, {len(manifest.get("furniture", []))} furniture)')

    # 2. Validate & install standalone furniture
    furn_stage = STAGE / 'furniture'
    entries = read_json(furn_stage / 'catalog.json')
    new_ids = {e['id'] for e in entries}
    for entry in entries:
        src_glb = furn_stage / 'models' / entry['model']
        validate_glb(src_glb, entry['clip'])
        shutil.copyfile(src_glb, ROOT / 'furniture/models' / entry['model'])
        print(f'Installed furniture: {entry["id"]} ({entry["name"]})')

    cat_path = ROOT / 'furniture/catalog.json'
    orig_cat = read_json(cat_path)
    merged_cat = [e for e in orig_cat if e['id'] not in new_ids] + entries
    write_json(cat_path, merged_cat)

    # 3. Update src/catalog-meta.json
    meta_path = ROOT / 'src/catalog-meta.json'
    meta = read_json(meta_path)
    meta['manami'] = {'school': '狂猎艺术', 'club': '艺术评议会', 'tags': ['原版', '有家具', '可走动']}
    meta['urara'] = {'school': '狂猎艺术', 'club': '艺术评议会', 'tags': ['原版', '有家具', '可走动']}
    meta['asuka'] = {'school': '联邦学生会 / 其他', 'club': '七囚人', 'tags': ['剧情 / 特殊', '可走动']}
    meta = dict(sorted(meta.items()))
    write_json(meta_path, meta)

    # 4. Update src/furniture-comfort.json (add new r98 items + sync fevent097_racinggame official 350 SSR)
    comf_path = ROOT / 'src/furniture-comfort.json'
    comf = read_json(comf_path)
    comf['fevent097_racinggame'] = [350, 'SSR']
    comf['f211322'] = [350, 'SSR']
    comf['f211323'] = [350, 'SSR']
    comf['f211324'] = [350, 'SSR']
    comf['fevent098_blanketset'] = [350, 'SSR']
    comf = dict(sorted(comf.items()))
    write_json(comf_path, comf, compact_json=True)
    print(f'Updated catalog-meta.json ({len(meta)} chars) & furniture-comfort.json ({len(comf)} items)')


if __name__ == '__main__':
    main()
