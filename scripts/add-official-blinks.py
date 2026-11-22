"""Apply official eyelid blink curves to all remaining open-eyed static-idle costumes.

Uses only official animation clips from each character's own verified model.glb
(or identical-rig sibling kei_story -> kei_combat_story). Repeats body channels
an integer number of cycles so body motion loops seamlessly, and splices official
eye_* channels (excluding xtra) cleanly onto the extended loop duration.

Intentionally excluded:
- ichika, ichika_swimsuit, niya: closed/smiling eyes by design in Cafe_Idle
- atsuko, wakamo, toki_armor: opaque mask/visor covering eyes in Cafe_Idle
"""
import json
import math
import pathlib
import sys
import numpy as np
from glb import load, save, read_accessor, append_accessor, compact

ROOT = pathlib.Path(__file__).resolve().parents[1]

# (character_id, donor_clip_prefix, repeat_count, shift_sec, donor_char_override, subwindow)
TARGETS = [
    ('akane',            'Akane_Original_Formation_Idle',    2, 0.0, None, None),       # 1.60 * 2 = 3.20s (donor 3.20s)
    ('asuna_bunnygirl',  'CH0098_Formation_Idle',            2, 0.0, None, None),       # 1.67 * 2 = 3.33s (donor 2.67s)
    ('ayane',            'Ayane_Original_Formation_Idle',    3, 0.0, None, None),       # 1.33 * 3 = 4.00s (donor 4.00s)
    ('azusa',            'Azusa_Original_Formation_Idle',    3, 0.0, None, None),       # 1.33 * 3 = 4.00s (donor 4.00s)
    ('azusa_racing',     'CH0380_Formation_Idle',            2, 0.0, None, None),       # 2.00 * 2 = 4.00s (donor 4.00s)
    ('haruna',           'Haruna_Original_Formation_Idle',   2, 0.0, None, None),       # 2.67 * 2 = 5.33s (donor 4.00s)
    ('hasumi',           'Hasumi_Original_Formation_Idle',   3, 0.0, None, None),       # 1.60 * 3 = 4.80s (donor 4.53s)
    ('kei_story',        'CH0335_Carrier_Idle',              3, 0.0, None, None),       # 1.60 * 3 = 4.80s (donor 4.00s)
    ('kei_combat_story', 'CH0335_Carrier_Idle',              3, 0.0, 'kei_story', None),# 1.60 * 3 = 4.80s (same CH0335 rig)
    ('kisaki_swimsuit',  'CH0356_Formation_Idle',            2, 0.0, None, None),       # 2.00 * 2 = 4.00s (donor 4.00s)
    ('koharu',           'Koharu_Original_Formation_Idle',   2, 0.0, None, None),       # 2.00 * 2 = 4.00s (donor 4.00s)
    ('mari',             'Mari_Original_Formation_Idle',     2, 0.0, None, None),       # 2.00 * 2 = 4.00s (donor 3.33s)
    ('midori_maid',      'CH0202_Formation_Idle',            2, 0.0, None, None),       # 2.00 * 2 = 4.00s (donor 4.00s)
    ('nodoka_onsen',     'CH0165_Formation_Idle',            2, 0.0, None, None),       # 1.67 * 2 = 3.33s (donor 3.33s)
    ('nonomi',           'Nonomi_Original_Formation_Idle',   3, 0.0, None, None),       # 1.67 * 3 = 5.00s (donor 4.27s)
    ('rei',              'CH0245_Formation_Idle',            2, 0.0, None, None),       # 1.67 * 2 = 3.33s (donor 3.33s)
    ('rio_battle',       'CH0331_Formation_Idle',            3, 0.0, None, None),       # 1.67 * 3 = 5.00s (donor 5.00s)
    ('satsuki_swimsuit', 'CH0345_Formation_Idle',            2, 0.0, None, None),       # 2.00 * 2 = 4.00s (donor 4.00s)
    ('sena',             'CH0081_Cafe_Reaction',             2, 0.5, None, (0.0, 1.8)), # 2.00 * 2 = 4.00s (clean single blink at 1.43-1.53s -> 1.93-2.03s)
    ('shizuko',          'Shizuko_Original_Formation_Idle',  3, 0.0, None, None),       # 1.67 * 3 = 5.00s (donor 4.00s)
    ('shun_swimsuit',    'CH0355_01_Formation_Idle',         5, 0.0, None, None),       # 2.00 * 5 = 10.00s (donor 9.33s)
    ('toki_combat',      'CH0187_Formation_Idle',            3, 0.0, None, None),       # 1.73 * 3 = 5.20s (donor 4.00s)
    ('yukino',           'CH0171_Enemy_Normal_Reload',       4, 1.0, None, None),       # 1.00 * 4 = 4.00s (donor 1.83s, blink at 1.0-1.3s -> 2.0-2.3s)
]


def sample_curve(times, values, t_query, interp, is_rot):
    idx = np.maximum(0, np.searchsorted(times, t_query, side='right') - 1)
    nxt = np.minimum(idx + 1, len(times) - 1)
    span = times[nxt] - times[idx]
    u = np.clip((t_query - times[idx]) / np.where(span == 0, 1.0, span), 0.0, 1.0)[:, None]
    if interp == 'CUBICSPLINE':
        a, b = values[idx * 3 + 1], values[nxt * 3 + 1]
        out = ((2 * u**3 - 3 * u**2 + 1) * a
               + (u**3 - 2 * u**2 + u) * span[:, None] * values[idx * 3 + 2]
               + (-2 * u**3 + 3 * u**2) * b
               + (u**3 - u**2) * span[:, None] * values[nxt * 3])
    elif interp == 'STEP':
        out = values[idx]
    else:
        a, b = values[idx], values[nxt]
        if is_rot:
            b = np.where((a * b).sum(axis=1)[:, None] < 0, -b, b)
        out = a * (1.0 - u) + b * u
    if is_rot:
        out = out / np.maximum(np.linalg.norm(out, axis=1)[:, None], 1e-12)
        for k in range(1, len(out)):
            if np.dot(out[k - 1], out[k]) < 0:
                out[k] = -out[k]
    return out


def eye_motion_delta(doc, data, anim):
    eye_ids = {i for i, n in enumerate(doc['nodes'])
               if 'eye_' in n.get('name', '').lower() and 'xtra' not in n.get('name', '').lower()}
    best = 0.0
    for ch in anim['channels']:
        if ch['target'].get('node') not in eye_ids:
            continue
        s = anim['samplers'][ch['sampler']]
        ts = np.array(read_accessor(doc, data, s['input']))[:, 0]
        vs = np.array(read_accessor(doc, data, s['output']))
        if s.get('interpolation') == 'CUBICSPLINE':
            vs = vs.reshape(len(ts), 3, -1)[:, 1, :]
        if len(vs) > 1:
            d = float(np.max(vs.max(axis=0) - vs.min(axis=0)))
            if d > best:
                best = d
    return best


def process_one(cid, donor_prefix, repeats, shift_sec, donor_char, subwindow):
    char_dir = ROOT / 'characters' / cid
    manifest = json.loads((char_dir / 'character.json').read_text(encoding='utf8'))
    glb_path = char_dir / manifest['model']
    doc, data = load(glb_path)
    idle_name = manifest['animations']['idle']
    idle_anim = next(a for a in doc['animations'] if a['name'] == idle_name)

    cur_delta = eye_motion_delta(doc, data, idle_anim)
    if cur_delta > 0.005:
        print(f'SKIP {cid}: already blinks (delta={cur_delta:.4f})')
        return

    if donor_char:
        d_doc, d_data = load(ROOT / 'characters' / donor_char / 'model.glb')
    else:
        d_doc, d_data = doc, data

    donor_anim = next(a for a in d_doc['animations'] if a['name'].split('--')[0] == donor_prefix)

    # Current idle duration
    idle_dur = max(float(doc['accessors'][s['input']].get('max', [0])[0]) for s in idle_anim['samplers'])
    target_dur = round(idle_dur * repeats, 6)

    # Map eye node names -> target node index
    name_to_node = {n.get('name', ''): i for i, n in enumerate(doc['nodes'])
                    if 'eye_' in n.get('name', '').lower() and 'xtra' not in n.get('name', '').lower()}

    # Extract donor eye channels (mapped by node name so cross-rig kei_story -> kei_combat_story works identically)
    donor_eye = {}
    for ch in donor_anim['channels']:
        d_nid = ch['target'].get('node')
        if d_nid is None:
            continue
        nm = d_doc['nodes'][d_nid].get('name', '')
        if nm not in name_to_node:
            continue
        t_nid = name_to_node[nm]
        path = ch['target']['path']
        s = donor_anim['samplers'][ch['sampler']]
        ts = np.array(read_accessor(d_doc, d_data, s['input']), dtype=float)[:, 0]
        vs = np.array(read_accessor(d_doc, d_data, s['output']), dtype=float)
        interp = s.get('interpolation', 'LINEAR')
        key_vs = vs.reshape(len(ts), 3, -1)[:, 1, :] if interp == 'CUBICSPLINE' else vs
        if len(ts) < 2 or float(np.max(key_vs.max(axis=0) - key_vs.min(axis=0))) <= 0.002:
            continue
        donor_eye[(t_nid, path)] = (ts, vs, interp, d_doc['accessors'][s['output']]['type'])

    assert donor_eye, f'{cid}: no animated eye channels in donor {donor_prefix}'

    # Build clean 30Hz timeline on [0, target_dur] for donor eye channels
    n_frames = int(round(target_dur * 30))
    eye_times = np.linspace(0.0, target_dur, n_frames + 1)
    # Build new eye samplers
    new_eye_samplers = {}
    for (nid, path), (ts, vs, interp, acc_type) in donor_eye.items():
        w_start, w_end = subwindow if subwindow else (0.0, float(ts[-1]))
        # Query times in donor space: hold w_start before shift_sec, play [w_start, w_end], hold w_end (or w_start if subwindow) after
        q_times = np.clip(eye_times - shift_sec, w_start, w_end)
        sampled = sample_curve(ts, vs, q_times, interp, path == 'rotation')
        # Ensure exact loop closure: end frame matches start frame smoothly over last 0.1s if needed
        if np.max(np.abs(sampled[-1] - sampled[0])) > 1e-4:
            # Blend final 3 frames (0.1s) back to start frame so loop has zero pop
            ref0 = sampled[0]
            for k in range(1, 5):
                idx = len(sampled) - k
                u = (k - 1) / 4.0  # 0 at last frame -> ref0, 1 at -4 -> sampled
                v = sampled[idx]
                if path == 'rotation':
                    if np.dot(v, ref0) < 0:
                        ref0_use = -ref0
                    else:
                        ref0_use = ref0
                    blended = ref0_use * (1.0 - u) + v * u
                    blended /= max(np.linalg.norm(blended), 1e-12)
                    sampled[idx] = blended
                else:
                    sampled[idx] = ref0 * (1.0 - u) + v * u
        ai = append_accessor(doc, data, [(float(t),) for t in eye_times], 'SCALAR')
        doc['accessors'][ai]['min'] = [float(eye_times[0])]
        doc['accessors'][ai]['max'] = [float(eye_times[-1])]
        bi = append_accessor(doc, data, sampled.tolist(), acc_type)
        new_eye_samplers[(nid, path)] = {'input': ai, 'output': bi, 'interpolation': 'LINEAR'}

    # Repeat all non-eye channels in idle_anim by `repeats`, and replace/add eye channels
    replaced = 0
    seen_eye = set()
    for ch in idle_anim['channels']:
        nid = ch['target'].get('node')
        path = ch['target']['path']
        key = (nid, path)
        if key in new_eye_samplers:
            s_idx = len(idle_anim['samplers'])
            idle_anim['samplers'].append(new_eye_samplers[key])
            ch['sampler'] = s_idx
            seen_eye.add(key)
            replaced += 1
            continue
        s = idle_anim['samplers'][ch['sampler']]
        ts = np.array(read_accessor(doc, data, s['input']), dtype=float)[:, 0]
        vs = np.array(read_accessor(doc, data, s['output']), dtype=float)
        if len(ts) < 2:
            continue
        dur = float(ts[-1])
        if dur <= 1e-6 or dur >= target_dur - 1e-3:
            continue
        interp = s.get('interpolation', 'LINEAR')
        acc_type = doc['accessors'][s['output']]['type']
        comps = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[acc_type]
        ts_parts = [ts]
        for r in range(1, repeats):
            ts_parts.append(ts[1:] + dur * r)
        new_ts = np.concatenate(ts_parts)
        if interp == 'CUBICSPLINE':
            raw = vs.reshape(len(ts), 3, comps)
            vs_parts = [raw] + [raw[1:] for _ in range(1, repeats)]
            new_vs = np.concatenate(vs_parts, axis=0).reshape(-1, comps)
        else:
            vs_parts = [vs] + [vs[1:] for _ in range(1, repeats)]
            new_vs = np.concatenate(vs_parts, axis=0)
            if path == 'rotation':
                for k in range(1, len(new_vs)):
                    if np.dot(new_vs[k - 1], new_vs[k]) < 0:
                        new_vs[k] = -new_vs[k]
        ai = append_accessor(doc, data, [(float(t),) for t in new_ts], 'SCALAR')
        doc['accessors'][ai]['min'] = [float(new_ts[0])]
        doc['accessors'][ai]['max'] = [float(new_ts[-1])]
        bi = append_accessor(doc, data, new_vs.tolist(), acc_type)
        s_idx = len(idle_anim['samplers'])
        idle_anim['samplers'].append({'input': ai, 'output': bi, 'interpolation': interp})
        ch['sampler'] = s_idx

    # Add any donor eye channels that weren't present in idle_anim at all
    added = 0
    for key, sampler in new_eye_samplers.items():
        if key not in seen_eye:
            s_idx = len(idle_anim['samplers'])
            idle_anim['samplers'].append(sampler)
            idle_anim['channels'].append({'sampler': s_idx, 'target': {'node': key[0], 'path': key[1]}})
            added += 1

    # Compact & save
    save(glb_path, doc, compact(doc, data))
    # Reload and verify
    vdoc, vdata = load(glb_path)
    vanim = next(a for a in vdoc['animations'] if a['name'] == idle_name)
    new_delta = eye_motion_delta(vdoc, vdata, vanim)
    new_dur = max(float(vdoc['accessors'][s['input']].get('max', [0])[0]) for s in vanim['samplers'])
    assert new_delta > 0.005, f'{cid}: blink delta too small after patch ({new_delta})'
    print(f'OK {cid:18s}: {idle_dur:.2f}s -> {new_dur:.2f}s | eye_ch={replaced} replaced + {added} added | delta={new_delta:.4f}')


def main():
    only = set(sys.argv[1:])
    for args in TARGETS:
        if only and args[0] not in only:
            continue
        process_one(*args)


if __name__ == '__main__':
    main()
