"""Generate src/cafe-presets.json strictly from official Blue Archive FurnitureTemplate tables
(.assets/ba-presets/). Every preset is a 1:1 official game layout.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BA = ROOT / '.assets/ba-presets'
cat_list = json.loads((ROOT / 'furniture/catalog.json').read_text(encoding='utf-8'))
cat = {i['id']: i for i in cat_list}
sets = json.loads((ROOT / 'src/furniture-sets.json').read_text(encoding='utf-8'))
labels = sets['labels']

# Build map of base furniture id -> preferred interactive (actor, interaction) for optional auto-populate
char_interactions = {}
for p in sorted((ROOT / 'characters').glob('*/character.json')):
    c = json.loads(p.read_text(encoding='utf-8'))
    for f in c.get('furniture', []):
        base = f['id'].split('_')[0]
        # Prefer multi-person / highest variant or first valid
        char_interactions.setdefault(base, []).append((c['id'], f['id']))

tmpls = json.loads((BA / 'FurnitureTemplateExcelTable.json').read_text(encoding='utf-8'))['DataList']
elems = json.loads((BA / 'FurnitureTemplateElementExcelTable.json').read_text(encoding='utf-8'))['DataList']

by_tid = {}
for e in elems:
    by_tid.setdefault(e['FurnitureTemplateId'], []).append(e)

presets = []

# 1. Exact 1:1 official templates 1..20
for t in sorted(tmpls, key=lambda x: x['FurnitureTemplateId']):
    tid = t['FurnitureTemplateId']
    sub = sorted(by_tid.get(tid, []), key=lambda x: x.get('Order', 0))
    set_ids = [sets['items'].get('f' + str(e['FurnitureId'])) for e in sub]
    set_ids = [s for s in set_ids if s is not None]
    top_set = max(set(set_ids), key=set_ids.count) if set_ids else None
    series_name = labels.get(str(top_set), f'官方样板间 {tid}')

    floor = 'f1'
    wall = 'f2'
    background = ''
    items = []
    skipped = 0

    for e in sub:
        fid = 'f' + str(e['FurnitureId'])
        ci = cat.get(fid)
        if not ci:
            skipped += 1
            continue
        sub_cat = ci.get('subCategory')
        if sub_cat == 'Floor':
            floor = fid
            continue
        if sub_cat == 'Wallpaper':
            wall = fid
            continue
        if sub_cat == 'Background':
            background = fid
            continue
        loc = e['Location']
        px = float(e['PositionX'])
        py = float(e['PositionY'])
        rot = int(e.get('Rotation', 0))
        if loc == 'WallLeft':
            mount = 'left'
            x = 0.0
            z = round(px - 10.0, 2)
            height = round(py * 0.6, 2)
            yaw = 0
        elif loc == 'WallRight':
            mount = 'right'
            x = round(px - 10.0, 2)
            z = 0.0
            height = round(py * 0.6, 2)
            yaw = 0
        else:
            mount = 'floor'
            x = round(py - 10.0, 2)
            z = round(px - 10.0, 2)
            height = 0.0
            yaw = (90 - rot + 360) % 360
        items.append({
            'base': fid,
            'empty': fid,
            'mount': mount,
            'x': x,
            'z': z,
            'height': height,
            'yaw': yaw,
        })

    presets.append({
        'id': f'official-{tid:02d}',
        'name': f'官方 · {series_name}',
        'official': True,
        'width': 20,
        'depth': 20,
        'floor': floor,
        'wall': wall,
        'background': background,
        'items': items,
    })
    print(f'official-{tid:02d}: {series_name} items={len(items)} skipped={skipped} floor={floor} wall={wall} bg={background}')

out_path = ROOT / 'src/cafe-presets.json'
out_path.write_text(json.dumps(presets, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
print(f'\nWrote {len(presets)} official presets to {out_path} ({out_path.stat().st_size} bytes)')
