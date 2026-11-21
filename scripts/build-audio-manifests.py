"""Resolve and extract official Unity audio schedules for all 297 character packs and 311 furniture items."""
import glob, io, json, os, pathlib, re, shutil, struct, sys, time
import soundfile as sf
import UnityPy

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
SELECTED = W / 'selected'
AUDIO_OUT = R / 'audio'

EMOTION_PATTERNS = [
    ('SFX_Emoticon_Motion_Heart', [r'heart', r'love']),
    ('SFX_Emoticon_Motion_Music', [r'music', r'note', r'rhythm', r'melody', r'sing']),
    ('SFX_Emoticon_Motion_Zzz', [r'zzz', r'sleep']),
    ('SFX_Emoticon_Motion_Shy', [r'shy', r'blush']),
    ('SFX_Emoticon_Motion_Sweat', [r'sweat', r'drop']),
    ('SFX_Emoticon_Motion_Exclaim', [r'exclaim', r'mark', r'notice', r'alert']),
    ('SFX_Emoticon_Motion_Question', [r'question']),
    ('SFX_Emoticon_Motion_Angry', [r'angry', r'anger', r'mad']),
    ('SFX_Emoticon_Motion_Sad', [r'sad', r'depress', r'gloom']),
    ('SFX_Emoticon_Motion_Tear', [r'tear', r'cry']),
    ('SFX_Emoticon_Motion_Sigh', [r'sigh', r'breath']),
    ('SFX_Emoticon_Motion_Steam', [r'steam', r'puff']),
    ('SFX_Emoticon_Motion_Bulb', [r'bulb', r'idea', r'flash_bulb']),
    ('SFX_Emoticon_Motion_Chat', [r'chat', r'talk', r'dialog', r'balloon']),
    ('SFX_Emoticon_Motion_Dot', [r'dot', r'silence', r'ellipsis']),
    ('SFX_Emoticon_Motion_Think', [r'think', r'worry']),
    ('SFX_Emoticon_Motion_Upset', [r'upset', r'helix', r'dizzy', r'confus', r'panic']),
    ('SFX_Emoticon_Motion_Surprise', [r'surprise', r'shock', r'eye_motion_16', r'ghost']),
    ('SFX_Emoticon_Motion_Twinkle', [r'twinkle', r'star', r'shine', r'spark', r'open_01', r'emo_01', r'cam_flare', r'bokeh', r'bokhe']),
    ('SFX_Emoticon_Motion_Respond', [r'\brespond\b']),
]
EMO_PRIORITY = {name: i for i, (name, _) in enumerate(EMOTION_PATTERNS)}

WEAPON_SHOT_FALLBACK = {
    'AR': 'SFX_Common_AR_01',
    'HG': 'SFX_Common_HG_01',
    'SMG': 'SFX_Common_SMG_01',
    'SR': 'SFX_Common_SR_01',
    'SG': 'SFX_Common_SG_01',
    'MG': 'SFX_Common_MG_01',
    'GL': 'SFX_Common_GL_01',
    'RL': 'SFX_Common_RL_01',
    'MT': 'SFX_Common_RL_01',
    'FT': 'SFX_Common_MG_01',
    'RG': 'SFX_Shot_Laser_Gun_01',
}
WEAPON_RELOAD_FALLBACK = {
    'AR': 'SFX_Common_AR_Reload_01',
    'HG': 'SFX_Common_HG_Reload_01',
    'SMG': 'SFX_Common_SMG_Reload_01',
    'SR': 'SFX_Common_SR_Reload_01',
    'SG': 'SFX_Common_SG_Reload_Cart_01',
    'MG': 'SFX_Common_MG_Reload_01',
    'GL': 'SFX_Common_GL_Reload_01',
    'RL': 'SFX_Common_RL_Reload_01',
    'MT': 'SFX_Common_RL_Reload_01',
    'FT': 'SFX_Common_MG_Reload_01',
    'RG': 'SFX_Common_AR_Reload_01',
}

FURNITURE_BGM = {
    ('hina_dress', 'f15305_0'): [('Hina_Piano_40sec', 0.0, 0.85, True)],
    ('hina', 'field_piano_start'): [('SFX_Field_Piano_First', 0.5, 0.85, False)],
    ('hina', 'field_piano_ing'): [('Hina_Piano_40sec', 0.0, 0.85, True)],
    ('sakurako_idol', 'f210354_0'): [('FurnituerBGM_241023_1', 0.0, 0.85, True)],
    ('sakurako_idol', 'f210354_1'): [('FurnituerBGM_241023_1', 0.0, 0.85, True)],
    ('mari_idol', 'f210354_0'): [('FurnituerBGM_241023_1', 0.0, 0.85, True)],
    ('mari_idol', 'f210354_1'): [('FurnituerBGM_241023_1', 0.0, 0.85, True)],
    ('mine_idol', 'f210354_0'): [('FurnituerBGM_241023_1', 0.0, 0.85, True)],
    ('mine_idol', 'f210354_1'): [('FurnituerBGM_241023_1', 0.0, 0.85, True)],
    ('airi_band', 'f210338_0'): [('FurnitureBGM_240722_1', 0.0, 0.85, True)],
    ('kazusa_band', 'f210336_0'): [('FurnitureBGM_240722_1', 0.0, 0.85, True)],
    ('yoshimi_band', 'f210337_0'): [('FurnitureBGM_240722_1', 0.0, 0.85, True)],
    ('natsu_band', 'f210370_0'): [('FurnitureBGM_240722_1', 0.0, 0.85, True)],
    ('saori_swimsuit', 'f17304_0'): [('FurnitureBGM_240722_1', 0.0, 0.85, True)],
    ('serina_christmas', 'f207309_0'): [('FurnitureBGM_240124_1', 0.0, 0.75, True)],
    ('wakamo_swimsuit', 'f4201_0'): [('FurnitureBGM_240124_1', 0.0, 0.75, True)],
    ('tsumugi', 'f211318_0'): [('FurnitureBGM_240722_1', 0.0, 0.85, True)],
}

def classify_emotion(texts):
    joined = ' '.join(t for t in texts if t).lower()
    for clip_name, patterns in EMOTION_PATTERNS:
        for pat in patterns:
            if re.search(pat, joined):
                return clip_name
    return None

def read_glb_json(p):
    with open(p, 'rb') as f:
        _, _, _ = struct.unpack('<III', f.read(12))
        chunk_len, _ = struct.unpack('<II', f.read(8))
        return json.loads(f.read(chunk_len))

def ptr_cab_key(owner, ptr):
    if not ptr or not ptr.get('m_PathID'):
        return None
    fid = ptr.get('m_FileID', 0)
    pid = ptr.get('m_PathID')
    if fid == 0:
        cab = owner.assets_file.name.lower()
    else:
        try:
            cab = owner.assets_file.externals[fid - 1].path.split('/')[-1].lower()
        except Exception:
            return None
    return f'{cab}:{pid}'

def local_deref(env_objs, owner, ptr):
    key = ptr_cab_key(owner, ptr)
    return env_objs.get(key) if key else None

def main():
    t0 = time.time()
    clip_index = json.loads((W / 'audio-clip-index.json').read_text('utf8'))
    by_cab = clip_index['byCab']
    by_name = clip_index['byName']
    voc_index_path = W / 'r97' / 'voc-jp-index.json'
    voc_index = json.loads(voc_index_path.read_text('utf8')) if voc_index_path.exists() else {}

    students_en = json.loads((W / 'students-2026-10-28-en.json').read_text('utf8'))
    weapon_by_path = {}
    for s in (students_en.values() if isinstance(students_en, dict) else students_en):
        if s.get('PathName') and s.get('WeaponType'):
            weapon_by_path[s['PathName']] = s['WeaponType']

    all_bundles = sorted(SELECTED.glob('*.bundle'))
    non_heavy_bundles = [
        p for p in all_bundles
        if not any(k in p.name for k in ['-textures-', '-meshes-', '-materials-', '-audio-', 'spine'])
    ]

    chars = sorted((R / 'characters').glob('*/character.json'))
    total_action_audio = 0
    total_furniture_audio = 0
    chars_with_audio = 0
    referenced_clips = set()

    for cp in chars:
        c = json.loads(cp.read_text('utf8'))
        cid = c['id']
        desc = c['source']['description']
        idle = c['animations']['idle'].split('--')[0]
        m = re.search(r'patch \d+ ([A-Za-z0-9_]+)', desc)
        tok = m.group(1).lower() if m else idle.split('_')[0].lower()
        base = re.sub(r'_(?:01|02|carrier2?|scenario(?:_0[12])?|nonweapon|enemy)$', '', tok)
        idle_prefix = idle.lower().split('_cafe_')[0].split('_normal_')[0].split('_idle')[0]
        tokens = {tok, base, f'{tok}_original', f'{base}_original', idle_prefix}
        if cid == 'hoshino_battle':
            tokens.update({'ch0258', 'ch0258_01', 'ch0258_02'})

        char_bundles = [
            p for p in non_heavy_bundles
            if any(
                p.name.startswith(f'character-{t}-')
                or p.name.startswith(f'assets-_mx-characters-{t}-')
                or p.name.startswith(f'cafe-characteranimation-{t}-')
                or p.name.startswith(f'{t}_ex')
                or p.name.startswith(f'{t}_skill')
                or p.name.startswith(f'assets-_mx-npcs-{t}-')
                for t in tokens
            )
        ]

        char_audio_clips = [
            v['name'] for v in by_name.values()
            if any(f'-{t}-' in v['bundle'] for t in tokens)
        ]

        env = UnityPy.load(*map(str, char_bundles)) if char_bundles else None
        env_objs = {}
        exposed_go_map = {}
        if env:
            for o in env.objects:
                env_objs[f'{o.assets_file.name.lower()}:{o.path_id}'] = o
            for o in env.objects:
                if o.type.name == 'PlayableDirector':
                    try:
                        d = o.read_typetree()
                        for k, ptr in d.get('m_ExposedReferences', {}).get('m_References', []):
                            target = local_deref(env_objs, o, ptr)
                            if target and target.type.name == 'GameObject':
                                exposed_go_map[str(k)] = target
                    except Exception:
                        pass

        def resolve_clip_ptr(owner, ptr):
            key = ptr_cab_key(owner, ptr)
            if key and key in by_cab:
                return by_cab[key]['name']
            return None

        def collect_go_audio(go_obj, base_time, visited=None):
            if visited is None:
                visited = set()
            if not go_obj or go_obj.path_id in visited:
                return [], []
            visited.add(go_obj.path_id)
            events = []
            names = []
            try:
                go = go_obj.read()
                names.append(go.m_Name)
            except Exception:
                return events, names
            for comp_pair in go.m_Component:
                comp = local_deref(env_objs, go_obj, {'m_FileID': comp_pair.component.m_FileID, 'm_PathID': comp_pair.component.m_PathID})
                if not comp:
                    continue
                if comp.type.name == 'MonoBehaviour':
                    try:
                        d = comp.read_typetree()
                        for asd in d.get('AudioSourceDatas', []):
                            vol = round(float(asd.get('Volume', 1.0)), 3)
                            delay = float(asd.get('Delay', 0.0))
                            for cptr in asd.get('AudioClips', []):
                                cname = resolve_clip_ptr(comp, cptr)
                                if cname:
                                    events.append((round(max(0.0, base_time + delay), 3), cname, vol))
                                    break
                    except Exception:
                        pass
                elif comp.type.name == 'Transform':
                    try:
                        tr = comp.read()
                        for ch in tr.m_Children:
                            ch_tr = local_deref(env_objs, comp, {'m_FileID': ch.m_FileID, 'm_PathID': ch.m_PathID})
                            if ch_tr:
                                ch_go_ptr = ch_tr.read().m_GameObject
                                ch_go = local_deref(env_objs, ch_tr, {'m_FileID': ch_go_ptr.m_FileID, 'm_PathID': ch_go_ptr.m_PathID})
                                if ch_go:
                                    sub_ev, sub_names = collect_go_audio(ch_go, base_time, visited)
                                    events.extend(sub_ev)
                                    names.extend(sub_names)
                    except Exception:
                        pass
            return events, names

        def walk_track(track_obj, allow_muted_sfx=False):
            events = []
            anim_clips = []
            if not track_obj:
                return events, anim_clips
            try:
                d = track_obj.read_typetree()
            except Exception:
                return events, anim_clips
            if d.get('m_Muted') and not allow_muted_sfx:
                return events, anim_clips
            for clip in d.get('m_Clips', []):
                start = float(clip.get('m_Start', 0.0))
                asset = local_deref(env_objs, track_obj, clip.get('m_Asset'))
                if not asset:
                    continue
                try:
                    ad = asset.read_typetree()
                except Exception:
                    continue
                if 'm_Clip' in ad and ad['m_Clip'].get('m_PathID'):
                    ac = local_deref(env_objs, asset, ad['m_Clip'])
                    if ac:
                        try:
                            anim_clips.append((round(start, 3), ac.read().m_Name))
                        except Exception:
                            pass
                elif 'bgmX1' in ad and ad['bgmX1'].get('m_PathID'):
                    cname = resolve_clip_ptr(asset, ad['bgmX1'])
                    if cname:
                        events.append((round(max(0.0, start), 3), cname, 1.0))
                elif 'AudioData' in ad:
                    asd = ad['AudioData']
                    vol = round(float(asd.get('Volume', 1.0)), 3)
                    delay = float(asd.get('Delay', 0.0))
                    for cptr in asd.get('AudioClips', []):
                        cname = resolve_clip_ptr(asset, cptr)
                        if cname:
                            events.append((round(max(0.0, start + delay), 3), cname, vol))
                            break
                elif 'prefabGameObject' in ad:
                    pgo = None
                    if ad['prefabGameObject'].get('m_PathID'):
                        pgo = local_deref(env_objs, asset, ad['prefabGameObject'])
                    if not pgo:
                        exp = str(ad.get('sourceGameObject', {}).get('exposedName', ''))
                        pgo = exposed_go_map.get(exp)
                    if pgo:
                        sub_ev, _ = collect_go_audio(pgo, start)
                        events.extend(sub_ev)
            for ch in d.get('m_Children', []):
                sub_ev, sub_ac = walk_track(local_deref(env_objs, track_obj, ch), allow_muted_sfx)
                events.extend(sub_ev)
                anim_clips.extend(sub_ac)
            return events, anim_clips

        # 1. Gather timelines and their audio schedules
        timeline_by_anim = {}
        timeline_by_role = {'cutin': [], 'exs': [], 'public': []}
        if env:
            for o in env.objects:
                if o.type.name == 'MonoBehaviour':
                    try:
                        d = o.read_typetree()
                        if 'm_Tracks' not in d:
                            continue
                        tname = d.get('m_Name', '')
                        tl = tname.lower()
                        is_cutin_tl = 'cutin' in tl or 'cut_in' in tl
                        evs, acs = [], []
                        for tr in d['m_Tracks']:
                            e1, a1 = walk_track(local_deref(env_objs, o, tr), False)
                            evs.extend(e1)
                            acs.extend(a1)
                        if not evs:
                            for tr in d['m_Tracks']:
                                e1, _ = walk_track(local_deref(env_objs, o, tr), True)
                                evs.extend(e1)
                        if not evs:
                            continue
                        for a_start, a_name in acs:
                            al = a_name.lower()
                            clean_anim = re.sub(r'_cam(_0[12])?$', r'\1', al)
                            if is_cutin_tl and 'cutin' not in clean_anim:
                                continue
                            shifted = [(round(max(0.0, t - a_start), 3), cn, v) for t, cn, v in evs]
                            timeline_by_anim.setdefault(clean_anim, []).extend(shifted)
                        if is_cutin_tl:
                            timeline_by_role['cutin'].extend(evs)
                        elif 'public' in tl:
                            timeline_by_role['public'].extend(evs)
                        elif 'ex' in tl:
                            timeline_by_role['exs'].extend(evs)
                    except Exception:
                        pass

        # 2. Gather AnimationClip.m_Events audio & FX
        anim_event_audio = {}
        if env:
            for o in env.objects:
                if o.type.name == 'AnimationClip':
                    try:
                        d = o.read_typetree()
                        cname = d['m_Name'].lower()
                        for e in d.get('m_Events', []):
                            fn = e['functionName']
                            if fn in ('SetMouthTile', 'SetHorizontallyFlippedMouthTile', 'SetMouthTileToDefault'):
                                continue
                            t = round(max(0.0, float(e['time'])), 3)
                            ref = e.get('objectReferenceParameter', {})
                            if fn in ('PlayAudio', 'PlayAudioFootstep'):
                                direct = resolve_clip_ptr(o, ref)
                                if direct:
                                    anim_event_audio.setdefault(cname, []).append((t, direct, 0.9))
                                else:
                                    mb = local_deref(env_objs, o, ref)
                                    if mb:
                                        try:
                                            mbd = mb.read_typetree()
                                            asd = mbd.get('AudioData', {})
                                            vol = round(float(asd.get('Volume', 0.8)), 3)
                                            for cptr in asd.get('AudioClips', []):
                                                cn = resolve_clip_ptr(mb, cptr)
                                                if cn:
                                                    anim_event_audio.setdefault(cname, []).append((t, cn, vol))
                                                    break
                                            else:
                                                if 'down' in mbd.get('m_Name', '').lower():
                                                    anim_event_audio.setdefault(cname, []).append((t, 'SFX_Common_Cloth_02', 0.6))
                                        except Exception:
                                            pass
                            elif fn in ('AniEvt_InstantiateFx', 'InstantiateFx'):
                                fx_go = local_deref(env_objs, o, ref)
                                if fx_go:
                                    fx_evs, fx_names = collect_go_audio(fx_go, t)
                                    if fx_evs:
                                        anim_event_audio.setdefault(cname, []).extend(fx_evs)
                                    else:
                                        emo = classify_emotion(fx_names)
                                        if emo:
                                            anim_event_audio.setdefault(cname, []).append((t, emo, 0.75))
                            elif fn == 'AniEvt_Shot':
                                wt = weapon_by_path.get(cid, 'AR')
                                shot_clip = WEAPON_SHOT_FALLBACK.get(wt, 'SFX_Common_AR_01')
                                anim_event_audio.setdefault(cname, []).append((t, shot_clip, 0.75))
                    except Exception:
                        pass

        # 3. Map each character action to its resolved audio events
        action_audio = {}
        wt = weapon_by_path.get(cid, 'AR')
        for act in c.get('actions', []):
            aid = act['id']
            src = (act.get('sourceName') or act['clip'].split('--')[0]).lower()
            evs = []
            if src in timeline_by_anim:
                evs.extend(timeline_by_anim[src])
            if src in anim_event_audio:
                evs.extend(anim_event_audio[src])

            is_cutin_act = 'cutin' in aid or 'cutin' in src
            is_exs_act = ('_exs' in aid or src.endswith('_exs') or '_exs0' in src or '_exs_' in src) and not is_cutin_act
            is_pub_act = 'public' in aid or 'public' in src

            if is_cutin_act and src not in timeline_by_anim:
                if timeline_by_role['cutin']:
                    evs.extend(timeline_by_role['cutin'])
                else:
                    cutin_clips = sorted([cn for cn in char_audio_clips if 'cutin' in cn.lower() or 'cut_in' in cn.lower()])
                    if cutin_clips:
                        evs.append((0.033, cutin_clips[0], 1.0))
            elif is_exs_act and src not in timeline_by_anim:
                if timeline_by_role['exs']:
                    evs.extend(timeline_by_role['exs'])
                else:
                    ex_clips = sorted([cn for cn in char_audio_clips if ('_ex' in cn.lower() or 'skill_' in cn.lower()) and 'cutin' not in cn.lower() and 'cut_in' not in cn.lower() and 'public' not in cn.lower()])
                    if ex_clips:
                        evs.append((0.033, ex_clips[0], 0.9))
            elif is_pub_act and src not in timeline_by_anim:
                if timeline_by_role['public']:
                    evs.extend(timeline_by_role['public'])
                else:
                    pub_clips = sorted([cn for cn in char_audio_clips if 'public' in cn.lower()])
                    evs.append((0.0, 'SFX_Common_Public', 0.85))
                    if pub_clips:
                        evs.append((0.4, pub_clips[0], 0.9))
            elif not evs:
                if 'reload' in aid or 'reload' in src:
                    rel_clips = sorted([
                        v['name'] for k, v in by_name.items()
                        if 'reload' in k and any(t in k for t in [tok, base])
                    ])
                    clip_name = rel_clips[0] if rel_clips else WEAPON_RELOAD_FALLBACK.get(wt, 'SFX_Common_AR_Reload_01')
                    evs.append((0.1, clip_name, 0.75))
                elif 'attack_ing' in aid or 'attack_ing' in src:
                    shot_clips = sorted([
                        v['name'] for k, v in by_name.items()
                        if ('shot' in k or 'normal_attack' in k or 'norrmal_attack' in k) and any(t in k for t in [tok, base])
                    ])
                    clip_name = shot_clips[0] if shot_clips else WEAPON_SHOT_FALLBACK.get(wt, 'SFX_Common_AR_01')
                    evs.append((0.1, clip_name, 0.7))
                elif aid == 'pickup':
                    evs.append((0.0, 'SFX_Common_Cloth_01', 0.7))
                elif ('victory_start' in aid or aid == 'original_victory') and 'end' not in aid:
                    evs.append((0.15, 'SFX_Emoticon_Motion_Twinkle', 0.7))
                elif 'death' in aid or 'death' in src:
                    evs.append((0.2, 'SFX_Common_Cloth_02', 0.65))
                elif 'tactical_start' in aid or 'st_formation' in aid:
                    evs.append((0.05, 'SFX_Common_Cloth_01', 0.65))

            out_events = []
            if evs:
                dedup = []
                for t, cn, vol in sorted(evs, key=lambda x: (x[0], EMO_PRIORITY.get(x[1], 99), x[1])):
                    if cn.lower() not in by_name:
                        continue
                    stem_real = by_name[cn.lower()]['name']
                    real_name = stem_real + '.ogg'
                    if any(abs(t - dt) < 0.05 and real_name == dcn for dt, dcn, _ in dedup):
                        continue
                    if stem_real.startswith('SFX_Emoticon_Motion_') and any(
                        abs(t - dt) < 0.3 and dcn.startswith('SFX_Emoticon_Motion_') for dt, dcn, _ in dedup
                    ):
                        continue
                    dedup.append((t, real_name, round(max(0.05, min(1.0, vol)), 3)))
                for t, cn, v in dedup:
                    out_events.append({'time': t, 'clip': cn, 'volume': v})
                    referenced_clips.add(cn[:-4])

            # Attach official JP voice (VOC_JP) with random non-repeating variants
            vmap = voc_index.get(cid, {})
            v_clips = None
            v_time = 0.08
            if aid == 'interact' and (vmap.get('cafe_act') or vmap.get('cafe_monolog')):
                v_clips = vmap.get('cafe_act') or vmap.get('cafe_monolog')
                v_time = 0.05
            elif aid == 'pickup' and vmap.get('formation_select'):
                v_clips = vmap['formation_select']
                v_time = 0.05
            elif ('cutin' in aid or 'cutin' in src) and (vmap.get('exskill_level') or vmap.get('exskill')):
                v_clips = vmap.get('exskill_level') or vmap.get('exskill')
                v_time = 0.15
            elif (aid.startswith('original_exs') or '_exs' in src) and 'end' not in aid and (vmap.get('exskill') or vmap.get('exskill_level')):
                v_clips = vmap.get('exskill') or vmap.get('exskill_level')
                v_time = 0.15
            elif ('public' in aid or 'public' in src) and vmap.get('commonskill'):
                v_clips = vmap['commonskill']
                v_time = 0.1
            elif (aid == 'victory' or 'victory_start' in aid or aid == 'original_victory') and 'end' not in aid:
                v_clips = vmap.get('battle_victory') or vmap.get('growup')
                v_time = 0.15
            elif ('tactical_start' in aid or 'st_formation' in aid or aid == 'original_formation_idle') and (vmap.get('formation_in') or vmap.get('battle_tactical')):
                v_clips = vmap.get('battle_tactical') if 'tactical' in aid and vmap.get('battle_tactical') else (vmap.get('formation_in') or vmap.get('battle_tactical'))
                v_time = 0.1
            elif ('death' in aid or 'retreat' in aid) and vmap.get('battle_retire'):
                v_clips = vmap['battle_retire']
                v_time = 0.1

            if v_clips:
                vev = {'time': v_time, 'clip': v_clips[0], 'volume': 0.95, 'category': 'voice'}
                if len(v_clips) > 1:
                    vev['variants'] = v_clips
                out_events.append(vev)

            if out_events:
                out_events.sort(key=lambda e: (e['time'], e.get('category', 'sfx'), e['clip']))
                action_audio[aid] = out_events
                total_action_audio += 1

        # 4. Map furniture interactions to BGM + BA_cafeParticle emotion SFX + anim_event_audio
        for f in c.get('furniture', []):
            fid = f['id']
            fevs = []
            for bgm_name, bgm_t, bgm_vol, bgm_loop in FURNITURE_BGM.get((cid, fid), []):
                if bgm_name.lower() in by_name:
                    fevs.append((bgm_t, by_name[bgm_name.lower()]['name'], bgm_vol, bgm_loop))

            f_clip_lower = f['clip'].split('--')[0].lower()
            if f_clip_lower in anim_event_audio:
                for t, cn, vol in anim_event_audio[f_clip_lower]:
                    if cn.lower() in by_name:
                        fevs.append((t, by_name[cn.lower()]['name'], vol, False))

            f_glb_path = cp.parent / f['model']
            if f_glb_path.exists():
                fg = read_glb_json(f_glb_path)
                for mat in fg.get('materials', []):
                    cp_spec = mat.get('extras', {}).get('BA_cafeParticle')
                    if not cp_spec:
                        continue
                    if cp_spec.get('clip') and cp_spec['clip'] != f['clip']:
                        continue
                    start = round(max(0.0, float(cp_spec.get('control', {}).get('start', 0.0))), 3)
                    sn = cp_spec.get('sourceName', '')
                    tn = cp_spec.get('texture', {}).get('name', '')
                    combined = (sn + ' ' + tn).lower()
                    if any(k in combined for k in ['sweat', 'shy', 'heart', 'music', 'zzz', 'sigh', 'angry', 'sad', 'surprise', 'exclaim', 'question', 'think', 'twinkle', 'bulb', 'chat', 'steam', 'tear', 'upset', 'mark', 'note', 'rhythm', 'shine', 'flare', 'bokeh', 'bokhe', 'respond', 'helix', 'dot', 'shock', 'ghost']):
                        emo = classify_emotion([sn, tn])
                        if emo and emo.lower() in by_name:
                            fevs.append((start, by_name[emo.lower()]['name'], 0.7, False))
                    elif 'swing' in combined:
                        fevs.append((start, 'SFX_Swing_01', 0.55, False))

            dedup_f = []
            for t, cn, vol, loop in sorted(fevs, key=lambda x: (x[0], 0 if x[3] else 1, EMO_PRIORITY.get(x[1], 99), x[1])):
                if cn.lower() not in by_name:
                    continue
                stem_real = by_name[cn.lower()]['name']
                real_name = stem_real + '.ogg'
                if any(abs(t - dt) < 0.15 and real_name == dcn for dt, dcn, _, _ in dedup_f):
                    continue
                if stem_real.startswith('SFX_Emoticon_Motion_') and any(
                    abs(t - dt) < 0.35 and dcn.startswith('SFX_Emoticon_Motion_') for dt, dcn, _, _ in dedup_f
                ):
                    continue
                dedup_f.append((t, real_name, round(max(0.05, min(1.0, vol)), 3), loop))
            if dedup_f:
                f['audio'] = [
                    {'time': t, 'clip': cn, 'volume': v, **({'loop': True, 'category': 'bgm'} if lp else {})}
                    for t, cn, v, lp in dedup_f
                ]
                total_furniture_audio += 1
                for _, cn, _, _ in dedup_f:
                    referenced_clips.add(cn[:-4])
            else:
                f.pop('audio', None)

        if action_audio:
            c['audio'] = action_audio
            chars_with_audio += 1
        else:
            c.pop('audio', None)

        cp.write_text(json.dumps(c, ensure_ascii=False, indent=2) + '\n', 'utf8')

    print(f'Updated 297 character.json manifests in {time.time()-t0:.2f}s:')
    print(f'  Characters with audio: {chars_with_audio} / {len(chars)}')
    print(f'  Total actions with audio: {total_action_audio}')
    print(f'  Total furniture items with audio: {total_furniture_audio}')
    print(f'  Unique referenced AudioClips to extract: {len(referenced_clips)}')

    # 5. Extract all referenced_clips to audio/<ClipName>.ogg
    AUDIO_OUT.mkdir(parents=True, exist_ok=True)
    exported_map = {}
    for root in [W / 'exported', W / 'r97' / 'exported']:
        if not root.exists():
            continue
        for ext in ('*.ogg', '*.wav'):
            for p in root.rglob(ext):
                name, e = os.path.splitext(p.name)
                if name.endswith('_0') and name[:-2].lower() in exported_map:
                    continue
                exported_map[name.lower()] = (p, e.lower())

    copied_ogg = 0
    converted_ogg = 0
    needed_by_bundle = {}
    for clip_name in sorted(referenced_clips):
        info = by_name[clip_name.lower()]
        real_name = info['name']
        dst = AUDIO_OUT / f'{real_name}.ogg'
        if dst.exists() and dst.stat().st_size > 0:
            copied_ogg += 1
            continue
        exp = exported_map.get(real_name.lower())
        if exp and exp[1] == '.ogg':
            shutil.copy2(exp[0], dst)
            copied_ogg += 1
        elif exp and exp[1] == '.wav':
            data, sr = sf.read(str(exp[0]))
            sf.write(str(dst), data, sr, format='OGG', subtype='VORBIS')
            converted_ogg += 1
        else:
            needed_by_bundle.setdefault(info['bundle'], []).append(real_name)

    for bname, clip_names in sorted(needed_by_bundle.items()):
        bpath = SELECTED / bname
        env = UnityPy.load(str(bpath))
        wanted = {n.lower(): n for n in clip_names}
        fsb_dir = W / 'raw-fsb'
        fsb_dir.mkdir(parents=True, exist_ok=True)
        from UnityPy.helpers.ResourceReader import get_resource_data
        for o in env.objects:
            if o.type.name == 'AudioClip':
                ac = o.read()
                if ac.m_Name.lower() in wanted:
                    real_name = wanted[ac.m_Name.lower()]
                    dst = AUDIO_OUT / f'{real_name}.ogg'
                    if dst.exists() and dst.stat().st_size > 0:
                        continue
                    raw = bytes(ac.m_AudioData) if ac.m_AudioData else get_resource_data(
                        ac.m_Resource.m_Source, ac.object_reader.assets_file, ac.m_Resource.m_Offset, ac.m_Resource.m_Size
                    )
                    (fsb_dir / f'{real_name}.fsb').write_bytes(raw)

    missing_clips = [
        by_name[cn.lower()]['name']
        for cn in sorted(referenced_clips)
        if not (AUDIO_OUT / f"{by_name[cn.lower()]['name']}.ogg").exists()
    ]
    total_bytes = sum(p.stat().st_size for p in AUDIO_OUT.glob('*.ogg'))
    print(f'Audio extraction complete: {copied_ogg} copied, {converted_ogg} encoded to OGG, {len(missing_clips)} missing, total size: {total_bytes / (1024*1024):.2f} MiB')
    if missing_clips:
        print('MISSING CLIPS:', missing_clips)
        raise SystemExit(1)

if __name__ == '__main__':
    main()
