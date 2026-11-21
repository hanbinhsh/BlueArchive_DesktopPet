"""Download and extract official JP VOC_JP action voice lines for all desktop pet characters."""
import base64, concurrent.futures, glob, io, json, os, pathlib, re, struct, sys, time, zipfile, zlib
import httpx

def xxh32(data: bytes, seed: int = 0) -> int:
    P1, P2, P3, P4, P5 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D, 0x27D4EB2F, 0x165667B1
    M = 0xFFFFFFFF
    def rotl(x, r): return ((x << r) | (x >> (32 - r))) & M
    n = len(data); p = 0
    if n >= 16:
        v1 = (seed + P1 + P2) & M; v2 = (seed + P2) & M; v3 = seed & M; v4 = (seed - P1) & M
        while p <= n - 16:
            k1, k2, k3, k4 = struct.unpack_from('<4I', data, p)
            v1 = (rotl((v1 + k1 * P2) & M, 13) * P1) & M
            v2 = (rotl((v2 + k2 * P2) & M, 13) * P1) & M
            v3 = (rotl((v3 + k3 * P2) & M, 13) * P1) & M
            v4 = (rotl((v4 + k4 * P2) & M, 13) * P1) & M
            p += 16
        h = (rotl(v1, 1) + rotl(v2, 7) + rotl(v3, 12) + rotl(v4, 18)) & M
    else:
        h = (seed + P5) & M
    h = (h + n) & M
    while p <= n - 4:
        k = struct.unpack_from('<I', data, p)[0]
        h = (rotl((h + k * P3) & M, 17) * P4) & M; p += 4
    while p < n:
        h = (rotl((h + data[p] * P5) & M, 11) * P1) & M; p += 1
    h = ((h ^ (h >> 15)) * P2) & M
    h = ((h ^ (h >> 13)) * P3) & M
    return (h ^ (h >> 16)) & M

def media_zip_pwd(filename: str) -> bytes:
    mt = [0] * 624
    mt[0] = xxh32(filename.lower().encode('utf-8')) & 0xFFFFFFFF
    for i in range(1, 624):
        mt[i] = (1812433253 * (mt[i - 1] ^ (mt[i - 1] >> 30)) + i) & 0xFFFFFFFF
    idx = 624
    out = bytearray()
    while len(out) < 15:
        if idx >= 624:
            for i in range(624):
                y = (mt[i] & 0x80000000) + (mt[(i + 1) % 624] & 0x7FFFFFFF)
                mt[i] = mt[(i + 397) % 624] ^ (y >> 1) ^ (0x9908B0DF if y & 1 else 0)
            idx = 0
        y = mt[idx]; idx += 1
        y ^= (y >> 11); y ^= (y << 7) & 0x9D2C5680; y ^= (y << 15) & 0xEFC60000; y ^= (y >> 18)
        out.extend(struct.pack('<I', (y & 0xFFFFFFFF) >> 1))
    return base64.b64encode(bytes(out[:15]))

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORK = ROOT / '.assets' / 'r97'
CACHE_DIR = WORK / 'voc_jp'
VOICE_OUT = ROOT / 'audio' / 'voice'
BASE_URL = 'https://prod-clientpatch.bluearchiveyostar.com/r97_s71wespocqarqo4ywey2/MediaResources/'

ACTION_VOICE_RE = re.compile(
    r'_(?:'
    r'cafe_act_\d+|cafe_monolog_\d+|'
    r'formation_select|formation_in_\d+|'
    r'exskill_\d+|exskill_level_\d+|'
    r'commonskill|commontsaskill|'
    r'battle_victory_\d+|'
    r'battle_tacticalaction_\d+|battle_tsa_\d+|battle_in_\d+|'
    r'battle_retire|'
    r'battle_move_\d+|'
    r'growup_[12]'
    r')\.ogg$',
    re.IGNORECASE,
)

# Manual alias overrides for variants whose costume token differs from their VOC_JP stem
STEM_OVERRIDES = {
    'toki_armor': 'jp_ch0187',
    'aris_battle_carrier': 'jp_ch0329',
    'aris_battle_light': 'jp_ch0329',
    'hoshino_battle': 'jp_ch0258',
}

def load_catalog():
    cat = json.loads((WORK / 'MediaCatalog.json').read_text(encoding='utf-8'))['Table']
    zips = {}
    standalone = {}
    for k, v in cat.items():
        p = v.get('path', '')
        if 'VOC_JP' not in p:
            continue
        fn = v['FileName']
        low = fn.lower()
        if low.endswith('.zip'):
            stem = low[:-4]
            zips[stem] = v
        elif low.endswith('.ogg') and ACTION_VOICE_RE.search(low):
            # e.g. audio/voc_jp/jp_hasumi/hasumi_battle_victory_1
            parts = k.lower().split('/')
            stem = next((pt for pt in parts if pt.startswith('jp_')), None)
            if stem:
                standalone.setdefault(stem, []).append(v)
    return zips, standalone

def match_character_stem(c, zips):
    cid = c['id']
    if cid in STEM_OVERRIDES and STEM_OVERRIDES[cid] in zips:
        return STEM_OVERRIDES[cid]
    desc = c['source']['description']
    idle = c['animations']['idle'].split('--')[0]
    m = re.search(r'patch \d+ ([A-Za-z0-9_]+)', desc)
    tok = m.group(1).lower() if m else idle.split('_')[0].lower()
    base = re.sub(r'_(?:01|02|carrier2?|scenario(?:_0[12])?|nonweapon|enemy|original)$', '', tok)
    cands = [
        'jp_' + tok.replace('_', ''),
        'jp_' + base.replace('_', ''),
        'jp_' + cid.replace('_', ''),
        'jp_' + cid.split('_')[0],
        'jp_' + idle.split('_')[0].lower(),
    ]
    for cand in cands:
        if cand in zips:
            return cand
    return None

def download_entry(client, entry):
    rel = entry['path'].replace('\\', '/')
    dest = CACHE_DIR / entry['FileName']
    expected_size = entry.get('Bytes', 0)
    expected_crc = entry.get('Crc', 0)
    if dest.exists() and (not expected_size or dest.stat().st_size == expected_size):
        if not expected_crc or (zlib.crc32(dest.read_bytes()) & 0xFFFFFFFF) == expected_crc:
            return dest, False
    url = BASE_URL + rel
    for attempt in range(3):
        try:
            r = client.get(url, timeout=45)
            r.raise_for_status()
            data = r.content
            if expected_size and len(data) != expected_size:
                raise ValueError(f'Size mismatch {len(data)} != {expected_size}')
            if expected_crc and (zlib.crc32(data) & 0xFFFFFFFF) != expected_crc:
                raise ValueError('CRC mismatch')
            dest.write_bytes(data)
            return dest, True
        except Exception as e:
            if attempt == 2:
                raise RuntimeError(f'Failed {url}: {e}')
            time.sleep(1.0 + attempt)

def classify_voice_clip(filename):
    low = filename.lower()
    if re.search(r'_cafe_act_\d+\.ogg$', low):
        return 'cafe_act'
    if re.search(r'_cafe_monolog_\d+\.ogg$', low):
        return 'cafe_monolog'
    if re.search(r'_formation_select\.ogg$', low):
        return 'formation_select'
    if re.search(r'_formation_in_\d+\.ogg$', low):
        return 'formation_in'
    if re.search(r'_exskill_\d+\.ogg$', low):
        return 'exskill'
    if re.search(r'_exskill_level_\d+\.ogg$', low):
        return 'exskill_level'
    if re.search(r'_common(?:tsa)?skill\.ogg$', low):
        return 'commonskill'
    if re.search(r'_battle_victory_\d+\.ogg$', low):
        return 'battle_victory'
    if re.search(r'_battle_(?:tacticalaction|tsa|in)_\d+\.ogg$', low):
        return 'battle_tactical'
    if re.search(r'_battle_retire\.ogg$', low):
        return 'battle_retire'
    if re.search(r'_battle_move_\d+\.ogg$', low):
        return 'battle_move'
    if re.search(r'_growup_[12]\.ogg$', low):
        return 'growup'
    return None

def main():
    t0 = time.time()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    VOICE_OUT.mkdir(parents=True, exist_ok=True)
    zips, standalone = load_catalog()

    char_stems = {}
    needed_entries = {}
    for cp in sorted((ROOT / 'characters').glob('*/character.json')):
        c = json.loads(cp.read_text(encoding='utf-8'))
        stem = match_character_stem(c, zips)
        if stem:
            char_stems[c['id']] = stem
            needed_entries[zips[stem]['FileName']] = zips[stem]
            for se in standalone.get(stem, []):
                needed_entries[se['FileName']] = se

    print(f'Matched {len(char_stems)} / 297 characters -> {len(needed_entries)} unique MediaResources files to ensure')
    downloaded = 0
    cached = 0
    errors = []

    limits = httpx.Limits(max_connections=16, max_keepalive_connections=16)
    with httpx.Client(limits=limits, follow_redirects=True) as client:
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
            futs = {pool.submit(download_entry, client, ent): name for name, ent in needed_entries.items()}
            done = 0
            for fut in concurrent.futures.as_completed(futs):
                done += 1
                try:
                    _, was_dl = fut.result()
                    if was_dl:
                        downloaded += 1
                    else:
                        cached += 1
                except Exception as e:
                    errors.append(str(e))
                if done % 50 == 0 or done == len(futs):
                    print(f'  Progress: {done}/{len(futs)} (downloaded={downloaded}, cached={cached}, errors={len(errors)})', flush=True)

    if errors:
        print('DOWNLOAD ERRORS:', errors[:10])
        sys.exit(1)

    # Extract action voice clips per stem into audio/voice/
    stem_clips = {}
    extracted = 0
    for stem in sorted(set(char_stems.values())):
        buckets = {}
        zpath = CACHE_DIR / zips[stem]['FileName']
        pwd = media_zip_pwd(zips[stem]['FileName'])
        with zipfile.ZipFile(zpath) as zf:
            for member in sorted(zf.namelist()):
                base = os.path.basename(member)
                if not ACTION_VOICE_RE.search(base):
                    continue
                cat_key = classify_voice_clip(base)
                if not cat_key:
                    continue
                safe_name = base.lower()
                if not re.match(r'^[a-z0-9_ .-]+\.ogg$', safe_name):
                    continue
                out_path = VOICE_OUT / safe_name
                if not out_path.exists() or out_path.stat().st_size == 0:
                    try:
                        raw = zf.read(member, pwd=pwd)
                    except RuntimeError:
                        raw = zf.read(member)
                    if raw[:4] != b'OggS':
                        continue
                    out_path.write_bytes(raw)
                    extracted += 1
                buckets.setdefault(cat_key, []).append('voice/' + safe_name)
        for se in standalone.get(stem, []):
            base = se['FileName']
            cat_key = classify_voice_clip(base)
            if not cat_key:
                continue
            safe_name = base.lower()
            src_path = CACHE_DIR / base
            out_path = VOICE_OUT / safe_name
            if not out_path.exists() or out_path.stat().st_size == 0:
                raw = src_path.read_bytes()
                if raw[:4] != b'OggS':
                    continue
                out_path.write_bytes(raw)
                extracted += 1
            if ('voice/' + safe_name) not in buckets.get(cat_key, []):
                buckets.setdefault(cat_key, []).append('voice/' + safe_name)
        for k in buckets:
            buckets[k] = sorted(set(buckets[k]))
        stem_clips[stem] = buckets

    index = {cid: stem_clips[stem] for cid, stem in sorted(char_stems.items())}
    (WORK / 'voc-jp-index.json').write_text(json.dumps(index, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    total_files = list(VOICE_OUT.glob('*.ogg'))
    total_mib = sum(p.stat().st_size for p in total_files) / (1024 * 1024)
    print(f'Done in {time.time()-t0:.1f}s: {len(index)} chars indexed, {len(total_files)} voice .ogg files ({total_mib:.2f} MiB, {extracted} newly extracted)')

if __name__ == '__main__':
    main()
