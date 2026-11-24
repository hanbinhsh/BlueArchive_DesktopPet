"""Cache and index the official r97 packs needed for NPC and effect imports."""
import argparse
import concurrent.futures
import json
import pathlib
import time
import zipfile
import zlib
from importlib.machinery import SourceFileLoader

import httpx

from coverage_source import ASSETS, BASE, ROOT, SOURCE


def index_pack(pack):
    path = SOURCE / 'packs' / pack['PackName']
    old = ASSETS / 'packs' / path.name
    if not path.exists() and old.exists() and old.stat().st_size == pack['PackSize']:
        raw = old.read_bytes()
        if zlib.crc32(raw) == pack['Crc']:
            path.write_bytes(raw)
    if not path.exists() or path.stat().st_size != pack['PackSize']:
        temporary = path.with_suffix('.partial')
        for attempt in range(3):
            try:
                crc = length = 0
                with httpx.stream('GET', BASE + path.name, timeout=90, follow_redirects=True) as response:
                    response.raise_for_status()
                    with temporary.open('wb') as out:
                        for chunk in response.iter_bytes(1024 * 1024):
                            crc = zlib.crc32(chunk, crc)
                            length += len(chunk)
                            out.write(chunk)
                if length != pack['PackSize'] or crc != pack['Crc']:
                    raise ValueError(f'Official checksum mismatch for {path.name}')
                temporary.replace(path)
                break
            except (httpx.HTTPError, OSError, ValueError):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
    cab_names = SourceFileLoader('cab_headers', str(ROOT / 'scripts/find-cab.py')).load_module().cab_names
    entries = {b['Name']: b for b in pack['BundleFiles']}
    index = {}
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            if not member.filename.endswith('.bundle'):
                continue
            if member.filename not in entries or member.CRC != entries[member.filename]['Crc']:
                raise ValueError(f'Unverified bundle {path.name}/{member.filename}')
            with archive.open(member) as stream:
                try:
                    cabs = cab_names(stream.read(16384))
                except ValueError:
                    cabs = cab_names(archive.read(member))
            for cab in cabs:
                if not cab.endswith(('.ress', '.resource')):
                    index[cab] = [path.name, member.filename]
    print(f'{path.name}: {len(index)} CABs', flush=True)
    return index


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packs', nargs='*')
    args = parser.parse_args()
    catalog = json.loads((SOURCE / 'catalog.json').read_text('utf8'))
    names = set(args.packs)
    packs = [p for p in catalog['FullPatchPacks'] if p['PackName'] in names]
    (SOURCE / 'packs').mkdir(parents=True, exist_ok=True)
    index_path = SOURCE / 'cab-index.json'
    cabs = json.loads(index_path.read_text('utf8')) if index_path.exists() else {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for result in pool.map(index_pack, packs):
            cabs.update(result)
            temp = index_path.with_suffix('.tmp')
            temp.write_text(json.dumps(cabs), 'utf8')
            temp.replace(index_path)


if __name__ == '__main__':
    main()
