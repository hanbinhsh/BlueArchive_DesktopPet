"""Extract official Unity Timeline HaloRoot Override (m_InfiniteClip) curves into BA_halo_follow.overrideTrack."""
import math
import pathlib
import struct
import zlib

import UnityPy

HALO_PATH_CRC = zlib.crc32(b'HaloRoot') & 0xFFFFFFFF
ATTR_TO_KEY = {
    zlib.crc32(name.encode()) & 0xFFFFFFFF: name
    for name in (
        'TargetRelativePosition.x',
        'TargetRelativePosition.y',
        'TargetRelativePosition.z',
        'TargetRelativeRotation.x',
        'TargetRelativeRotation.y',
        'TargetRelativeRotation.z',
        'TargetRelativeRotation.w',
    )
}


def _decode_streamed_segments(sc: dict):
    data = sc.get('data', [])
    if not data:
        return {}
    raw = struct.pack(f'<{len(data)}I', *[x & 0xFFFFFFFF for x in data])
    pos = 0
    curves = {}
    while pos + 8 <= len(raw):
        t, count = struct.unpack_from('<fI', raw, pos)
        pos += 8
        for _ in range(count):
            if pos + 20 > len(raw):
                break
            idx, c0, c1, c2, c3 = struct.unpack_from('<Iffff', raw, pos)
            pos += 20
            curves.setdefault(idx, []).append((t, c0, c1, c2, c3))
    return curves


def _eval_streamed(segs, t: float) -> float:
    chosen = segs[0]
    for s in segs:
        if s[0] <= t + 1e-6:
            chosen = s
        else:
            break
    t0, c0, c1, c2, c3 = chosen
    if t0 < -1e30:
        return float(c3)
    dt = max(0.0, t - t0)
    return float(((c0 * dt + c1) * dt + c2) * dt + c3)


def _eval_dense(dc: dict, local_idx: int, t: float) -> float:
    n_dc = dc.get('m_CurveCount', 0)
    fc = dc.get('m_FrameCount', 0)
    sr = dc.get('m_SampleRate', 30.0) or 30.0
    begin = dc.get('m_BeginTime', 0.0)
    vals = dc.get('m_SampleArray', [])
    if not n_dc or not fc or not vals:
        return 0.0
    f = (t - begin) * sr
    i0 = max(0, min(fc - 1, int(math.floor(f))))
    i1 = max(0, min(fc - 1, i0 + 1))
    u = max(0.0, min(1.0, f - i0))
    v0 = vals[i0 * n_dc + local_idx]
    v1 = vals[i1 * n_dc + local_idx]
    return float(v0 * (1.0 - u) + v1 * u)


def extract_halo_override_track(bundle_path: pathlib.Path, base_follow: dict):
    """Return an overrideTrack dict {'times', 'offsets', 'rotations'} in glTF coordinates, or None."""
    env = UnityPy.load(str(bundle_path))
    objs = {o.path_id: o for o in env.objects}
    clip_ids = []
    for o in env.objects:
        if o.type.name != 'MonoBehaviour':
            continue
        d = o.read_typetree()
        if d.get('m_Muted'):
            continue
        ic = d.get('m_InfiniteClip', {})
        pid = ic.get('m_PathID', 0) if isinstance(ic, dict) else 0
        if pid and pid in objs and objs[pid].type.name == 'AnimationClip':
            clip_ids.append(pid)

    for pid in clip_ids:
        d = objs[pid].read_typetree()
        gbs = d.get('m_ClipBindingConstant', {}).get('genericBindings', [])
        matched = {}
        for gi, g in enumerate(gbs):
            if g.get('path') == HALO_PATH_CRC and g.get('attribute') in ATTR_TO_KEY:
                matched[ATTR_TO_KEY[g['attribute']]] = gi
        if not matched:
            continue

        mc = d.get('m_MuscleClip', {})
        stop_time = float(mc.get('m_StopTime', 0.0) or 0.0)
        clip_data = mc.get('m_Clip', {}).get('data', {})
        sc = clip_data.get('m_StreamedClip', {})
        dc = clip_data.get('m_DenseClip', {})
        cc = clip_data.get('m_ConstantClip', {}).get('data', [])
        n_sc = int(sc.get('curveCount', 0))
        n_dc = int(dc.get('m_CurveCount', 0))
        s_curves = _decode_streamed_segments(sc)

        def eval_curve(gi: int, t: float) -> float:
            if gi < n_sc:
                return _eval_streamed(s_curves[gi], t)
            if gi < n_sc + n_dc:
                return _eval_dense(dc, gi - n_sc, t)
            ci = gi - n_sc - n_dc
            return float(cc[ci]) if 0 <= ci < len(cc) else 0.0

        # Collect exact knot times plus 15Hz samples across non-constant segments
        knots = {0.0}
        if stop_time > 0:
            knots.add(stop_time)
        for gi in matched.values():
            if gi < n_sc:
                for seg in s_curves.get(gi, []):
                    if -1e-6 <= seg[0] <= stop_time + 1e-4:
                        knots.add(max(0.0, min(stop_time, float(seg[0]))))
        sorted_knots = sorted(knots)
        sample_times = set(sorted_knots)
        # Add 15Hz intermediate points inside each interval that has cubic/non-zero motion
        for a, b in zip(sorted_knots, sorted_knots[1:]):
            span = b - a
            if span <= 1e-4:
                continue
            steps = max(1, int(math.ceil(span * 15.0)))
            for k in range(1, steps):
                sample_times.add(a + span * k / steps)
        times = sorted(sample_times)

        base_off = base_follow['offset']
        base_rot = base_follow['rotation']
        has_pos = any(k.startswith('TargetRelativePosition.') for k in matched)
        has_rot = any(k.startswith('TargetRelativeRotation.') for k in matched)

        raw_offsets = []
        raw_rotations = []
        prev_q = None
        for t in times:
            if has_pos:
                ux = eval_curve(matched['TargetRelativePosition.x'], t) if 'TargetRelativePosition.x' in matched else -base_off[0]
                uy = eval_curve(matched['TargetRelativePosition.y'], t) if 'TargetRelativePosition.y' in matched else base_off[1]
                uz = eval_curve(matched['TargetRelativePosition.z'], t) if 'TargetRelativePosition.z' in matched else base_off[2]
                raw_offsets.append([-ux, uy, uz])
            if has_rot:
                qx = eval_curve(matched['TargetRelativeRotation.x'], t) if 'TargetRelativeRotation.x' in matched else base_rot[0]
                qy = eval_curve(matched['TargetRelativeRotation.y'], t) if 'TargetRelativeRotation.y' in matched else -base_rot[1]
                qz = eval_curve(matched['TargetRelativeRotation.z'], t) if 'TargetRelativeRotation.z' in matched else -base_rot[2]
                qw = eval_curve(matched['TargetRelativeRotation.w'], t) if 'TargetRelativeRotation.w' in matched else base_rot[3]
                # Unity (qx, qy, qz, qw) -> glTF (qx, -qy, -qz, qw)
                gq = [qx, -qy, -qz, qw]
                norm = math.sqrt(sum(v * v for v in gq)) or 1.0
                gq = [v / norm for v in gq]
                if prev_q is not None and sum(a * b for a, b in zip(prev_q, gq)) < 0:
                    gq = [-v for v in gq]
                prev_q = gq
                raw_rotations.append(gq)

        # Compact redundant linearly-interpolated interior samples (tolerance 1e-4)
        keep = [0]
        for i in range(1, len(times) - 1):
            p = keep[-1]
            t_prev, t_cur, t_next = times[p], times[i], times[i + 1]
            span = t_next - t_prev
            u = (t_cur - t_prev) / span if span > 1e-9 else 0.0
            err = 0.0
            if has_pos:
                for c in range(3):
                    lin = raw_offsets[p][c] * (1 - u) + raw_offsets[i + 1][c] * u
                    err = max(err, abs(raw_offsets[i][c] - lin))
            if has_rot:
                for c in range(4):
                    lin = raw_rotations[p][c] * (1 - u) + raw_rotations[i + 1][c] * u
                    err = max(err, abs(raw_rotations[i][c] - lin))
            if err > 1e-4:
                keep.append(i)
        if len(times) > 1:
            keep.append(len(times) - 1)

        track = {'times': [round(times[i], 5) for i in keep]}
        if has_pos:
            track['offsets'] = [[round(v, 5) for v in raw_offsets[i]] for i in keep]
        if has_rot:
            track['rotations'] = [[round(v, 5) for v in raw_rotations[i]] for i in keep]
        return track
    return None
