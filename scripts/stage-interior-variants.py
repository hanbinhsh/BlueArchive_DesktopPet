"""Index original floor, wall, and background prefabs and their visible variants."""
import csv
import json
import re

from coverage_source import ROOT, SOURCE


def main():
    audit = ROOT / 'test-results/coverage-2026-11-23'
    with (audit / 'all-furniture-coverage.csv').open(encoding='utf-8-sig') as stream:
        rows = list(csv.DictReader(stream))
    prefabs = {p['stem']: p for p in json.loads((audit / 'cafe-prefabs-0250.json').read_text('utf8'))}
    labels = {'left': '左墙', 'right': '右墙', 'side': '侧墙'}
    variants, records = {}, []
    for row in rows:
        if row['category'] != 'Interiors':
            continue
        fid = row['id']
        if row['subCategory'] == 'Wallpaper':
            prefix = row['icon'].lower().split('_wall', 1)[0] + '_wall'
            for direction in ('right', 'left', 'side'):
                match = next((p for stem, p in prefabs.items()
                              if re.fullmatch(prefix + '_' + direction + r'(?:_\d+x\d+)?', stem)), None)
                if not match:
                    continue
                source = dict(bundle=match['bundle'], prefab=match['path'], icon=match['stem'])
                if not row['bundle']:
                    row.update(source)
                elif row['prefab'].lower() != match['path'].lower():
                    vid = f'{fid}-{direction}'
                    variants[vid] = {'baseId': 'f' + fid, 'variantLabel': labels[direction]}
                    records.append({**row, **source, 'id': vid})
            direction = re.search(r'_wall_(right|left|side)', row['prefab'].lower())
            if direction and any(v.get('baseId') == 'f' + fid for v in variants.values()):
                variants[fid] = {'variantLabel': labels[direction[1]]}
        if row['subCategory'] == 'Floor':
            prefix = re.sub(r'_tile_(?:\d+x\d+|\d\d)$', '_tile', row['icon'].lower())
            for stem, source in prefabs.items():
                if re.fullmatch(prefix + r'_0[12]', stem) and source['path'].lower() != row['prefab'].lower():
                    vid = f'{fid}-tile{stem[-2:]}'
                    variants[vid] = {'baseId': 'f' + fid, 'variantLabel': '地板 ' + stem[-2:]}
                    records.append({**row, 'id': vid, 'bundle': source['bundle'], 'prefab': source['path'], 'icon': stem})
        if not row['bundle']:
            raise ValueError(f'No prefab for {fid}')
        records.append(row)
    data = SOURCE / 'interior-variants-0250.csv'
    with data.open('w', encoding='utf8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(records)
    (SOURCE / 'interior-variants-0250.json').write_text(json.dumps(variants, ensure_ascii=False, indent=2), 'utf8')
    print(len(records), 'original interiors and variants')


if __name__ == '__main__':
    main()
