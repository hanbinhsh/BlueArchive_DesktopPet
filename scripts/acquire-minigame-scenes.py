"""Acquire official r98 3D bundles for non-battle minigame scenes (DreamMaker, Shooting OldMansion,
Defense Beach, Janken) via verified HTTP byte-range ZIP extraction."""
import concurrent.futures
import io
import json
import pathlib
import re
import struct
import sys
import time
import zipfile
import zlib
import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORK = ROOT / '.assets/r98'
CDN_ROOT = (WORK / 'root.txt').read_text('utf8').strip().rstrip('/') + '/'
PATCH_BASE = CDN_ROOT + 'Windows_PatchPack/'
catalog = json.loads((WORK / 'catalog.json').read_text('utf8'))
out_dir = WORK / 'minigames'
out_dir.mkdir(parents=True, exist_ok=True)

PAT = re.compile(
    r'^(?:'
    r'assets-_mx-minigame-(?:dreammaker|shooting|defense|janken)-_mxdependency-(?:meshes|materials|textures|prefabs)|'
    r'minigame-dreammaker-artlevel-_mxload-scenes-|'
    r'minigame-shooting-artlevel-mb_03_oldmansion_p01_d-_mxload-prefabs-|'
    r'minigame-defense-artlevel-artlevelprefab-_mxload-prefabs-|'
    r'minigame-janken-background-_mxload-prefabs-|'
    r'assets-_mx-scenes-battle-oldmansion-_mxdependency-(?:meshes|materials|textures|prefabs)|'
    r'assets-_mx-scenes-battle-beach-_mxdependency-(?:meshes|materials|textures|prefabs)'
    r')',
    re.I,
)


def selected(name: str) -> bool:
    return bool(PAT.search(name)) and 'audio' not in name.lower()


def acquire_pack(pack):
    wanted = {b['Name']: b for b in pack['BundleFiles'] if selected(b['Name'])}
    if not wanted:
        return []
    cached = []
    all_cached = True
    for name, expected in wanted.items():
        target = out_dir / name
        if target.exists():
            raw = target.read_bytes()
            if len(raw) == expected['Size'] and zlib.crc32(raw) == expected['Crc']:
                cached.append({'pack': pack['PackName'], 'name': name, 'size': expected['Size']})
                continue
        all_cached = False
        break
    if all_cached:
        print(f'{pack["PackName"]}: {len(cached)} cached', flush=True)
        return cached

    def fetch(start, end):
        last_err = None
        for attempt in range(5):
            try:
                with httpx.Client(timeout=30, follow_redirects=True) as client:
                    r = client.get(PATCH_BASE + pack['PackName'], headers={'Range': f'bytes={start}-{end}'})
                    r.raise_for_status()
                    if r.status_code != 206 or len(r.content) != end - start + 1:
                        raise RuntimeError(f'Invalid range {r.status_code}')
                    return r.content
            except Exception as err:
                last_err = err
                time.sleep(0.5 * (attempt + 1))
        raise last_err

    size = pack['PackSize']
    start = max(0, size - 524288)
    tail = fetch(start, size - 1)
    end = tail.rfind(b'PK\x05\x06')
    if end < 0:
        start = max(0, size - 2097152)
        tail = fetch(start, size - 1)
        end = tail.rfind(b'PK\x05\x06')
    if end < 0:
        raise RuntimeError(f'Missing EOCD in {pack["PackName"]}')
    central_size, central_offset = struct.unpack_from('<II', tail, end + 12)
    stream = io.BytesIO()
    stream.seek(start)
    stream.write(tail)
    if central_offset < start:
        stream.seek(central_offset)
        stream.write(fetch(central_offset, central_offset + central_size - 1))
    with zipfile.ZipFile(stream) as archive:
        infos = [i for i in archive.infolist() if i.filename in wanted]
    res = []
    for info in infos:
        expected = wanted[info.filename]
        target = out_dir / info.filename
        raw = target.read_bytes() if target.exists() else b''
        if len(raw) != expected['Size'] or zlib.crc32(raw) != expected['Crc']:
            header = fetch(info.header_offset, info.header_offset + 29)
            name_len, extra_len = struct.unpack_from('<HH', header, 26)
            offset = info.header_offset + 30 + name_len + extra_len
            payload = fetch(offset, offset + info.compress_size - 1)
            raw = zlib.decompress(payload, -15) if info.compress_type == 8 else payload
            if len(raw) != expected['Size'] or zlib.crc32(raw) != expected['Crc']:
                raise RuntimeError(f'CRC mismatch for {info.filename}')
            target.write_bytes(raw)
        res.append({'pack': pack['PackName'], 'name': info.filename, 'size': expected['Size']})
    kb = sum(x['size'] for x in res) // 1024
    print(f'{pack["PackName"]}: {len(res)} bundles ({kb} KB)', flush=True)
    return res


def main():
    packs = catalog.get('FullPatchPacks', []) + catalog.get('UpdatePacks', [])
    if '--dry-run' in sys.argv:
        tot = 0
        cnt = 0
        for pk in packs:
            for b in pk['BundleFiles']:
                if selected(b['Name']):
                    tot += b['Size']
                    cnt += 1
                    print(f"  [{pk['PackName']:18s}] {b['Size']//1024:6d} KB  {b['Name']}")
        print(f'Total: {cnt} bundles, {tot/1024/1024:.1f} MB')
        return
    all_res = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [ex.submit(acquire_pack, pk) for pk in packs]
        for f in concurrent.futures.as_completed(futs):
            all_res.extend(f.result())
    print(f'Acquired {len(all_res)} minigame bundles ({sum(x["size"] for x in all_res)/1024/1024:.1f} MB).')


if __name__ == '__main__':
    main()
