"""Read verified Unity bundle members from the r97 Windows catalog."""
import concurrent.futures
import io
import json
import pathlib
import struct
import zipfile
import zlib
from importlib.machinery import SourceFileLoader

import httpx


ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / '.assets'
SOURCE = ASSETS / 'r97'
BASE = 'https://prod-clientpatch.bluearchiveyostar.com/r97_s71wespocqarqo4ywey2/Windows_PatchPack/'


class CachedBundles:
    """Resolve native PPtrs against cached bundles without loading unrelated assets."""

    def __init__(self):
        self.catalog = {b['Name']: b for p in json.loads((SOURCE / 'catalog.json').read_text('utf8'))['FullPatchPacks']
                        for b in p['BundleFiles']}
        self.index = json.loads((ASSETS / 'cab-index.json').read_text('utf8'))['cabs']
        self.local = json.loads((ASSETS / 'local-cab-index.json').read_text('utf8'))['cabs']
        self.overlay = {}
        self.archives = {}
        cached_headers = SOURCE / 'cab-index.json'
        self.current = json.loads(cached_headers.read_text('utf8')) if cached_headers.exists() else {}
        headers = SourceFileLoader('cab_headers', str(ROOT / 'scripts/find-cab.py')).load_module()
        for path in (SOURCE / 'selected').glob('*.bundle'):
            with path.open('rb') as stream:
                try:
                    cabs = headers.cab_names(stream.read(16384))
                except ValueError:
                    cabs = headers.cab_names(path.read_bytes())
            for cab in cabs:
                if not cab.endswith(('.ress', '.resource')):
                    self.overlay[cab] = path

    def archive(self, path):
        if path not in self.archives:
            self.archives[path] = zipfile.ZipFile(path)
        return self.archives[path]

    def dependency(self, cab, materialize=False):
        if cab == 'unity default resources':
            return next(ASSETS.glob('jp/windows/.state/runtime/*/Package/Extracted/assets/bin/Data/unity default resources'))
        if cab in self.overlay:
            return self.overlay[cab]
        if cab in self.current:
            pack, name = self.current[cab]
            member = self.catalog[name]
            selected = SOURCE / 'selected' / name
            if matches(selected, member):
                return selected
            data = self.archive(SOURCE / 'packs' / pack).read(name)
            if not materialize:
                return name, data
            store(selected.parent, member, data)
            return selected
        if cab in self.index:
            pack, name = self.index[cab]
            member = self.catalog.get(name)
            candidate = ASSETS / 'selected' / name
            if candidate.exists() and (not member or matches(candidate, member)):
                return candidate
            archive_path = ASSETS / 'packs' / pack
            if member and archive_path.exists():
                archive = self.archive(archive_path)
                if archive.getinfo(name).CRC == member['Crc']:
                    data = archive.read(name)
                    if not materialize:
                        return name, data
                    store(SOURCE / 'selected', member, data)
                    return SOURCE / 'selected' / name
        if cab in self.local:
            candidate = pathlib.Path(self.local[cab])
            member = self.catalog.get(candidate.name)
            if candidate.exists() and (not member or matches(candidate, member)):
                return candidate
        raise FileNotFoundError(cab)

    def resolve(self, env, pointer):
        if pointer.m_FileID:
            external = pointer.assetsfile.externals[pointer.m_FileID - 1]
            cab = pathlib.PurePosixPath(external.path.replace('\\', '/')).name.lower()
            if cab not in env.cabs:
                source = self.dependency(cab)
                if isinstance(source, tuple):
                    name, data = source
                    env.load_file(data, name=name)
                else:
                    env.load_file(str(source))
        return pointer.read()


def acquire(names):
    catalog = json.loads((SOURCE / 'catalog.json').read_text('utf8'))
    packs = [(pack, [b for b in pack['BundleFiles'] if b['Name'] in names])
             for pack in catalog['FullPatchPacks']]

    def read_pack(item):
        pack, members = item
        archive_name = pack['PackName']
        cache = SOURCE / 'selected'
        cache.mkdir(parents=True, exist_ok=True)
        pending = []
        for member in members:
            target = cache / member['Name']
            if matches(target, member) or (not target.exists() and matches(ASSETS / 'selected' / target.name, member)):
                continue
            pending.append(member)
        if not pending:
            return
        for folder in (SOURCE, ASSETS):
            path = folder / 'packs' / archive_name
            if not path.exists():
                continue
            with zipfile.ZipFile(path) as archive:
                entries = {info.filename: info for info in archive.infolist()}
                cached = [b for b in pending if b['Name'] in entries
                          and entries[b['Name']].CRC == b['Crc']]
                for member in cached:
                    store(cache, member, archive.read(member['Name']))
            pending = [member for member in pending if member not in cached]
        if pending:
            read_remote(pack, pending, cache)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(read_pack, (item for item in packs if item[1])))
    return {name: next(path for path in (SOURCE / 'selected' / name, ASSETS / 'selected' / name)
                       if path.exists()) for name in sorted(names)}


def matches(path, member):
    return (path.exists() and path.stat().st_size == member['Size']
            and zlib.crc32(path.read_bytes()) == member['Crc'])


def store(folder, member, data):
    if len(data) != member['Size'] or zlib.crc32(data) != member['Crc']:
        raise ValueError(f"Bundle checksum mismatch: {member['Name']}")
    (folder / member['Name']).write_bytes(data)


def read_remote(pack, pending, cache):
    url = BASE + pack['PackName']
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        def fetch(start, end):
            response = client.get(url, headers={'Range': f'bytes={start}-{end}'})
            response.raise_for_status()
            if response.status_code != 206 or len(response.content) != end - start + 1:
                raise ValueError(f'Invalid range response from {url}')
            return response.content

        size = pack['PackSize']
        start = max(0, size - 262144)
        tail = fetch(start, size - 1)
        end = tail.rfind(b'PK\x05\x06')
        if end < 0:
            raise ValueError(f'Missing ZIP end record in {url}')
        central_size, central_offset = struct.unpack_from('<II', tail, end + 12)
        with io.BytesIO() as stream:
            stream.seek(start)
            stream.write(tail)
            if central_offset < start:
                stream.seek(central_offset)
                stream.write(fetch(central_offset, central_offset + central_size - 1))
            with zipfile.ZipFile(stream) as archive:
                entries = [archive.getinfo(b['Name']) for b in pending]

        for member, entry in zip(pending, entries):
            header = fetch(entry.header_offset, entry.header_offset + 29)
            name_len, extra_len = struct.unpack_from('<HH', header, 26)
            offset = entry.header_offset + 30 + name_len + extra_len
            payload = fetch(offset, offset + entry.compress_size - 1)
            if entry.compress_type == zipfile.ZIP_DEFLATED:
                payload = zlib.decompress(payload, -15)
            store(cache, member, payload)
        print(pack['PackName'], len(entries), flush=True)
