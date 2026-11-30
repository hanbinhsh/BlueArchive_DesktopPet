"""Acquire verified r98 (v1.75) bundles and VOC_JP voice packs via HTTP byte-range ZIP extraction."""
import concurrent.futures
import io
import json
import pathlib
import re
import struct
import zipfile
import zlib
import httpx

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORK = ROOT / '.assets/r98'
CDN_ROOT = (WORK / 'root.txt').read_text('utf8').strip().rstrip('/') + '/'
PATCH_BASE = CDN_ROOT + 'Windows_PatchPack/'
MEDIA_BASE = CDN_ROOT + 'MediaResources/'

catalog = json.loads((WORK / 'catalog.json').read_text('utf8'))

PAT = re.compile(
    r'(?:'
    r'ch0338|ch0339|ch0340|'
    r'my_event098_|'
    r'cafe-_mxload-prefabs-2026-10-29_|'
    r'character-ch032[56]-_mxload-animationclips-2026-10-29_|'
    r'assets-_mx-characters-ch0334-_mxdependency-prefabs-2026-10-29_|'
    r'hyakkiyako-desk_03-_mxdependency-meshes-2026-10-29_|'
    r'MX_unitybuiltinassets_'
    r')',
    re.I,
)
SKIP = re.compile(r'spinecharacters|spinelobbies|uis-03_scenario', re.I)


import sys
SHARED = '--shared' in sys.argv
SHARED_PAT = re.compile(
    r'(?:'
    r'assets-_mx-shaders-|'
    r'prologdepengroup-assets-_mx-shaders-|'
    r'packages-com\.unity\.render-pipelines\.universal-|'
    r'characters-_mxcommon-(?:_mxdependency-(?:materials|textures|meshes|prefabs|assets)|_mxprolog)|'
    r'effectsfreezed-(?:material|texture|mesh|cafe|common)|'
    r'prologdepengroup-assets-_mx-effectsfreezed-(?:material|texture|mesh|effect_list-_mxprolog)'
    r')',
    re.I,
)


def selected(name: str) -> bool:
    if SHARED:
        return bool(SHARED_PAT.search(name)) and 'audio' not in name.lower()
    return bool(PAT.search(name)) and not bool(SKIP.search(name))


out_dir = WORK / 'selected'
out_dir.mkdir(parents=True, exist_ok=True)


import time


def acquire_pack(pack):
    wanted = {b['Name']: b for b in pack['BundleFiles'] if selected(b['Name'])}
    if not wanted:
        return []
    # Fast path if all wanted files already cached & CRC-verified
    cached_res = []
    all_cached = True
    for name, expected in wanted.items():
        target = out_dir / name
        if target.exists():
            raw = target.read_bytes()
            if len(raw) == expected['Size'] and zlib.crc32(raw) == expected['Crc']:
                cached_res.append({'pack': pack['PackName'], 'name': name, 'size': expected['Size'], 'crc': expected['Crc']})
                continue
        all_cached = False
        break
    if all_cached:
        print(f'{pack["PackName"]}: {len(cached_res)} cached', flush=True)
        return cached_res

    def fetch(start, end):
        last_err = None
        for attempt in range(5):
            try:
                with httpx.Client(timeout=30, follow_redirects=True) as client:
                    r = client.get(PATCH_BASE + pack['PackName'], headers={'Range': f'bytes={start}-{end}'})
                    r.raise_for_status()
                    if r.status_code != 206 or len(r.content) != end - start + 1:
                        raise RuntimeError(f'Invalid byte range {r.status_code} for {pack["PackName"]}')
                    return r.content
            except Exception as err:
                last_err = err
                print(f'retry {attempt+1} {pack["PackName"]} {start}-{end}: {err}', flush=True)
                time.sleep(0.5 * (attempt + 1))
        raise last_err

    if True:

        size = pack['PackSize']
        start = max(0, size - 524288)
        tail = fetch(start, size - 1)
        end = tail.rfind(b'PK\x05\x06')
        if end < 0:
            start = max(0, size - 2097152)
            tail = fetch(start, size - 1)
            end = tail.rfind(b'PK\x05\x06')
        if end < 0:
            raise RuntimeError(f'Missing ZIP EOCD in {pack["PackName"]}')
        central_size, central_offset = struct.unpack_from('<II', tail, end + 12)
        stream = io.BytesIO()
        stream.seek(start)
        stream.write(tail)
        if central_offset < start:
            stream.seek(central_offset)
            stream.write(fetch(central_offset, central_offset + central_size - 1))
        with zipfile.ZipFile(stream) as archive:
            infos = [i for i in archive.infolist() if i.filename in wanted]
        if len(infos) != len(wanted):
            raise RuntimeError(f'Count mismatch in {pack["PackName"]}: {len(infos)} vs {len(wanted)}')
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
            res.append({'pack': pack['PackName'], 'name': info.filename, 'size': expected['Size'], 'crc': expected['Crc']})
        pack_name = pack['PackName']
        kb = sum(x['size'] for x in res) // 1024
        print(f'{pack_name}: {len(res)} bundles ({kb} KB)', flush=True)
        return res


def download_voices():
    mc = json.loads((WORK / 'MediaCatalog.json').read_text('utf8'))['Table']
    voc_dir = WORK / 'voc_jp'
    voc_dir.mkdir(parents=True, exist_ok=True)
    targets = [
        v for v in mc.values()
        if any(code in v.get('path', '').lower() for code in ('jp_ch0339', 'jp_ch0340'))
    ]
    for entry in targets:
        rel_path = entry['path']
        fn = entry['file_name']
        dst = voc_dir / fn
        raw = dst.read_bytes() if dst.exists() else b''
        if len(raw) != entry['bytes'] or zlib.crc32(raw) != entry['crc']:
            for attempt in range(5):
                try:
                    with httpx.Client(timeout=45, follow_redirects=True) as client:
                        r = client.get(MEDIA_BASE + rel_path)
                        r.raise_for_status()
                        raw = r.content
                        break
                except Exception as err:
                    print(f'retry voice {attempt+1} {fn}: {err}', flush=True)
                    if attempt == 4:
                        raise
                    time.sleep(0.5 * (attempt + 1))
            assert len(raw) == entry['bytes'] and zlib.crc32(raw) == entry['crc'], f'Voice CRC mismatch {fn}'
            dst.write_bytes(raw)
        print(f'VOICE: {fn} ({len(raw)//1024} KB)', flush=True)


def main():
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        all_res = [r for grp in pool.map(acquire_pack, catalog['FullPatchPacks']) for r in grp]
    (WORK / ('r98-shared-acquisition.json' if SHARED else 'r98-acquisition.json')).write_text(json.dumps(all_res, indent=2), 'utf8')
    mb = sum(x['size'] for x in all_res) / 1024 / 1024
    print(f'TOTAL BUNDLES ACQUIRED: {len(all_res)} ({mb:.2f} MB)', flush=True)
    if not SHARED:
        download_voices()


if __name__ == '__main__':
    main()
