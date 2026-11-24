"""Prepare the original café memory-player video and audio pairs."""
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import zlib

import httpx

from coverage_source import BASE, ROOT, SOURCE


entries = {'f30230' + str(i): token for i, token in enumerate(
    ('pv_1', 'pv_2', 'pv_3', 'pv_4', 'pv_4_ep', 'pv_5', 'ev_dessert', 'pv_6', 'pv_7'), 1
)}
original = SOURCE / 'cafe-videos'
output = ROOT / 'furniture/media'
original.mkdir(exist_ok=True)
output.mkdir(exist_ok=True)
catalog = json.loads((SOURCE / 'MediaCatalog.json').read_text('utf8'))['Table']
media_base = BASE.replace('Windows_PatchPack/', 'MediaResources/')


def download(client, key):
    entry = catalog['cafe/pv/' + key]
    local = original / entry['FileName']
    if local.is_file() and local.stat().st_size == entry['Bytes'] and zlib.crc32(local.read_bytes()) == entry['Crc']:
        return local
    response = client.get(media_base + entry['path'].replace('\\', '/'))
    response.raise_for_status()
    data = response.content
    if len(data) != entry['Bytes'] or zlib.crc32(data) != entry['Crc']:
        raise ValueError(f'Original media checksum mismatch: {key}')
    local.write_bytes(data)
    return local


def prepare(pair):
    furniture_id, key = pair
    with httpx.Client(timeout=60, follow_redirects=True, transport=httpx.HTTPTransport(retries=2)) as client:
        video, audio = (download(client, key + suffix) for suffix in ('_video', '_sound'))
    temporary = original / (furniture_id + '.mp4')
    subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-i', str(video), '-i', str(audio),
                    '-map', '0:v:0', '-map', '1:a:0', '-vf', r'scale=min(1280\,iw):-2', '-filter_threads', '2',
                    '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-pix_fmt', 'yuv420p', '-threads', '4',
                    '-c:a', 'aac', '-b:a', '144k', '-movflags', '+faststart', str(temporary)], check=True)
    temporary.replace(output / temporary.name)
    print(furniture_id, key, flush=True)


with ThreadPoolExecutor(max_workers=3) as pool:
    list(pool.map(prepare, entries.items()))
manifest = ROOT / 'furniture/catalog.json'
data = json.loads(manifest.read_text('utf8'))
for entry in data:
    if entry['id'] in entries:
        entry['video'] = entry['id'] + '.mp4'
manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', 'utf8')
