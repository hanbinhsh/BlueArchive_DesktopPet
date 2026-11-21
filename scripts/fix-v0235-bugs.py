#!/usr/bin/env python3
"""v0.2.35 character asset fixes:
1. Erina (erina): fix default mouth tile from stale dependency 103 to official prefab 404 (0.5, 0.5).
2. Hanae Christmas (hanae_christmas): add pickup action framing so Santa bag never clips outside viewport.
3. Eri (eri): damp front bang upward swing in Formation_Pickup so hair never pierces the witch hat brim.
4. Junko original (junko): extend 2s Cafe_Idle to 4s and apply her official Formation_Idle eyelid blink tracks.
"""
import json
import pathlib
import struct
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent


def load_glb(path: pathlib.Path):
    data = path.read_bytes()
    jlen = struct.unpack_from('<I', data, 12)[0]
    doc = json.loads(data[20:20 + jlen].decode('utf-8'))
    blen = struct.unpack_from('<I', data, 20 + jlen)[0]
    buf = bytearray(data[28 + jlen:28 + jlen + blen])
    return doc, buf


def save_glb(path: pathlib.Path, doc: dict, buf: bytearray):
    while len(buf) % 4:
        buf.append(0)
    doc['buffers'][0]['byteLength'] = len(buf)
    jbytes = json.dumps(doc, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    while len(jbytes) % 4:
        jbytes += b' '
    total = 12 + 8 + len(jbytes) + 8 + len(buf)
    header = struct.pack('<4sII', b'glTF', 2, total)
    jchunk = struct.pack('<II', len(jbytes), 0x4E4F534A) + jbytes
    bchunk = struct.pack('<II', len(buf), 0x004E4942) + bytes(buf)
    path.write_bytes(header + jchunk + bchunk)


def read_acc(doc: dict, buf: bytearray, idx: int) -> np.ndarray:
    acc = doc['accessors'][idx]
    bv = doc['bufferViews'][acc['bufferView']]
    off = bv.get('byteOffset', 0) + acc.get('byteOffset', 0)
    cnt = acc['count']
    c = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[acc['type']]
    dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32}[acc['componentType']]
    arr = np.frombuffer(buf, dtype=dt, count=cnt * c, offset=off).copy()
    return arr.reshape(cnt, c) if c > 1 else arr


def append_acc(doc: dict, buf: bytearray, arr: np.ndarray, acc_type: str, include_minmax=False) -> int:
    while len(buf) % 4:
        buf.append(0)
    arr32 = np.ascontiguousarray(arr, dtype=np.float32)
    raw = arr32.tobytes()
    off = len(buf)
    buf.extend(raw)
    bv_idx = len(doc['bufferViews'])
    doc['bufferViews'].append({'buffer': 0, 'byteOffset': off, 'byteLength': len(raw)})
    comps = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[acc_type]
    count = arr32.size // comps
    acc = {'bufferView': bv_idx, 'componentType': 5126, 'count': count, 'type': acc_type}
    if include_minmax:
        flat = arr32.reshape(count, comps)
        acc['min'] = [float(x) for x in flat.min(axis=0)]
        acc['max'] = [float(x) for x in flat.max(axis=0)]
    idx = len(doc['accessors'])
    doc['accessors'].append(acc)
    return idx


def slerp(q0: np.ndarray, q1: np.ndarray, t: float) -> np.ndarray:
    q0 = q0 / np.linalg.norm(q0)
    q1 = q1 / np.linalg.norm(q1)
    dot = float(np.dot(q0, q1))
    if dot < 0.0:
        q1 = -q1
        dot = -dot
    if dot > 0.9995:
        res = q0 + t * (q1 - q0)
        return res / np.linalg.norm(res)
    theta = np.arccos(np.clip(dot, -1.0, 1.0))
    s = np.sin(theta)
    return (np.sin((1.0 - t) * theta) * q0 + np.sin(t * theta) * q1) / s


# ==============================================================================
# 1. ERINA: fix mouth default tile 103 -> 404 (baseUV [0.5, 0.5])
# ==============================================================================
print('=== 1. Fixing Erina default mouth tile (103 -> 404) ===')
erina_dir = ROOT / 'characters/erina'
erina_json_path = erina_dir / 'character.json'
ec = json.loads(erina_json_path.read_text('utf-8'))
if ec['mouth']['defaultTile'] != 404:
    old_u, old_v = ec['mouth'].get('baseUV', [0.375, 0.125])
    new_u, new_v = 0.5, 0.5
    du = new_u - old_u
    dv = -(new_v - old_v)  # glTF V increases downward
    for gp in sorted(erina_dir.glob('*.glb')):
        doc, buf = load_glb(gp)
        mi = next((i for i, m in enumerate(doc['materials']) if m.get('name') == 'CH0321_Mouth'), None)
        if mi is None:
            continue
        for mesh in doc['meshes']:
            for pr in mesh['primitives']:
                if pr.get('material') != mi:
                    continue
                uv_acc = doc['accessors'][pr['attributes']['TEXCOORD_0']]
                uv_bv = doc['bufferViews'][uv_acc['bufferView']]
                stride = uv_bv.get('byteStride', 8)
                base = uv_bv.get('byteOffset', 0) + uv_acc.get('byteOffset', 0)
                idx_arr = np.unique(read_acc(doc, buf, pr['indices']))
                for vi in idx_arr:
                    u, v = struct.unpack_from('<ff', buf, base + int(vi) * stride)
                    struct.pack_into('<ff', buf, base + int(vi) * stride, u + du, v + dv)
        save_glb(gp, doc, buf)
        print(f'  Shifted {gp.name} CH0321_Mouth indexed UVs by ({du:+.4f}, {dv:+.4f})')
    ec['mouth']['defaultTile'] = 404
    ec['mouth']['baseUV'] = [0.5, 0.5]
    for evs in ec['mouth']['events'].values():
        for e in evs:
            if e.get('reset') and e.get('tile') == 103:
                e['tile'] = 404
    erina_json_path.write_text(json.dumps(ec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('  Updated characters/erina/character.json mouth.defaultTile -> 404')
else:
    print('  Erina already at defaultTile 404')


# ==============================================================================
# 2. HANAE CHRISTMAS: add pickup framing so Santa gift bag stays inside viewport
# ==============================================================================
print('\n=== 2. Fixing Hanae Christmas pickup framing ===')
hc_path = ROOT / 'characters/hanae_christmas/character.json'
hc = json.loads(hc_path.read_text('utf-8'))
hc.setdefault('framing', {}).setdefault('actions', {})['pickup'] = {
    'zoom': 0.92,
    'centerY': 0.72,
}
hc_path.write_text(json.dumps(hc, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('  Updated characters/hanae_christmas/character.json framing.actions.pickup')


# ==============================================================================
# 3. ERI: damp front bang upward swing in Formation_Pickup to stop hat clipping
# ==============================================================================
print('\n=== 3. Fixing Eri Formation_Pickup hat/hair clipping ===')
eri_glb = ROOT / 'characters/eri/model.glb'
doc, buf = load_glb(eri_glb)
nodes = doc['nodes']
anim_idle = next(a for a in doc['animations'] if 'Cafe_Idle' in a['name'])
anim_pick = next(a for a in doc['animations'] if 'Formation_Pickup' in a['name'])

damp_bones = {
    'bone_hair_FR_01': 0.85,
    'bone_hair_FR_02': 0.85,
    'bone_hair_F_01': 0.85,
    'bone_hair_F_02': 0.85,
    'bone_hair_FL_01': 0.80,
    'bone_hair_FL_02': 0.80,
    'bone_hair_R_01': 0.85,
    'bone_hair_R_02': 0.85,
    'bone_hair_L_01': 0.75,
    'bone_hair_L_02': 0.75,
}
# Get idle rest rotations for those bones
idle_rot = {}
for ch in anim_idle['channels']:
    nm = nodes[ch['target']['node']].get('name', '')
    if nm in damp_bones and ch['target']['path'] == 'rotation':
        s = anim_idle['samplers'][ch['sampler']]
        vs = read_acc(doc, buf, s['output'])
        if s.get('interpolation') == 'CUBICSPLINE':
            ts = read_acc(doc, buf, s['input'])
            vs = vs.reshape(len(ts), 3, 4)[:, 1, :]
        idle_rot[nm] = vs[0]

patched_eri = 0
for ch in anim_pick['channels']:
    nm = nodes[ch['target']['node']].get('name', '')
    if nm in damp_bones and ch['target']['path'] == 'rotation' and nm in idle_rot:
        s = anim_pick['samplers'][ch['sampler']]
        ts = read_acc(doc, buf, s['input'])
        vs = read_acc(doc, buf, s['output'])
        rest = idle_rot[nm]
        w = damp_bones[nm]
        if s.get('interpolation') == 'CUBICSPLINE':
            raw = vs.reshape(len(ts), 3, 4)
            new_vals = np.zeros((len(ts), 4), dtype=np.float32)
            for k in range(len(ts)):
                new_vals[k] = slerp(raw[k, 1], rest, w)
            # Ensure hemisphere continuity
            for k in range(1, len(ts)):
                if np.dot(new_vals[k - 1], new_vals[k]) < 0:
                    new_vals[k] = -new_vals[k]
            s['interpolation'] = 'LINEAR'
            s['output'] = append_acc(doc, buf, new_vals, 'VEC4')
        else:
            new_vals = np.zeros_like(vs)
            for k in range(len(ts)):
                new_vals[k] = slerp(vs[k], rest, w)
            for k in range(1, len(ts)):
                if np.dot(new_vals[k - 1], new_vals[k]) < 0:
                    new_vals[k] = -new_vals[k]
            s['output'] = append_acc(doc, buf, new_vals, 'VEC4')
        patched_eri += 1
save_glb(eri_glb, doc, buf)
print(f'  Damped {patched_eri} front bang channels in Eri Formation_Pickup')


# ==============================================================================
# 4. JUNKO ORIGINAL: extend 2s Cafe_Idle to 4s + apply official Formation_Idle blink
# ==============================================================================
print('\n=== 4. Adding official Formation_Idle blink to Junko Cafe_Idle ===')
junko_glb = ROOT / 'characters/junko/model.glb'
doc, buf = load_glb(junko_glb)
nodes = doc['nodes']
anim_ci = next(a for a in doc['animations'] if 'Cafe_Idle' in a['name'])
anim_fi = next(a for a in doc['animations'] if 'Formation_Idle' in a['name'])

# Check current Cafe_Idle duration
ci_dur = max(float(read_acc(doc, buf, anim_ci['samplers'][ch['sampler']]['input'])[-1]) for ch in anim_ci['channels'])
print(f'  Current Zunko_Original_Cafe_Idle duration: {ci_dur:.2f}s')

if ci_dur < 3.5:
    # Build lookup of Formation_Idle eye blink channels
    fi_eye_channels = {}
    for ch in anim_fi['channels']:
        nid = ch['target']['node']
        nm = nodes[nid].get('name', '')
        path = ch['target']['path']
        if 'eye_' in nm.lower() and 'xtra' not in nm.lower():
            s = anim_fi['samplers'][ch['sampler']]
            ts = read_acc(doc, buf, s['input'])
            vs = read_acc(doc, buf, s['output'])
            key_vs = vs.reshape(len(ts), 3, -1)[:, 1, :] if s.get('interpolation') == 'CUBICSPLINE' else vs
            if float(np.max(key_vs.max(axis=0) - key_vs.min(axis=0))) > 0.005:
                fi_eye_channels[(nid, path)] = s

    # Double all non-blink channels in Cafe_Idle from 2.0s -> 4.0s, and replace blink channels with Formation_Idle's!
    replaced_blink = 0
    for ch in anim_ci['channels']:
        nid = ch['target']['node']
        path = ch['target']['path']
        s = anim_ci['samplers'][ch['sampler']]
        if (nid, path) in fi_eye_channels:
            src_s = fi_eye_channels[(nid, path)]
            s['input'] = src_s['input']
            s['output'] = src_s['output']
            s['interpolation'] = src_s.get('interpolation', 'LINEAR')
            replaced_blink += 1
            continue
        ts = read_acc(doc, buf, s['input'])
        vs = read_acc(doc, buf, s['output'])
        if len(ts) < 2 or ts[-1] >= 3.5:
            continue
        dur = float(ts[-1])
        new_ts = np.concatenate([ts, ts[1:] + dur])
        acc_type = doc['accessors'][s['output']]['type']
        if s.get('interpolation') == 'CUBICSPLINE':
            comps = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[acc_type]
            raw = vs.reshape(len(ts), 3, comps)
            new_vs = np.concatenate([raw, raw[1:]], axis=0).reshape(-1, comps)
        else:
            new_vs = np.concatenate([vs, vs[1:]], axis=0)
        s['input'] = append_acc(doc, buf, new_ts, 'SCALAR', include_minmax=True)
        s['output'] = append_acc(doc, buf, new_vs, acc_type)
    save_glb(junko_glb, doc, buf)
    print(f'  Extended Zunko_Original_Cafe_Idle to 4.00s and applied {replaced_blink} official eyelid blink channels')
else:
    print('  Junko Cafe_Idle already extended to >= 3.5s')
