"""Attach ALL missing official Field-Cafe particle FX prefabs & SFX audio clips across:
  - Seia (Field 843): Cabinet (拉柚子柜门), Mic (麦克风), GymBall (健身球),
    VendingMachine 01/02 (自动贩卖机), RiosBot (莉音机械犬)
  - Niko / np0283 (Field Ex2): Bench (公园长椅)
  - Hina / Hina Dress / Hina Pajamas (Field 833): Bed, Windowsofa, Bookshelf, Cat, Table, Piano

Idempotent: backs up pristine GLBs into .assets/field-cafe-fx-base/<char>/ before attaching FX.
"""
import copy, io, json, pathlib, shutil, sys
import soundfile as sf
import UnityPy
from UnityPy.classes import PPtr

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save, compact
from fx_attacher import attach_effect
from source_dependencies import resolve_cached
from unity_effect_source import EffectSource

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'
SEL = W / 'selected'
AUDIO_OUT = R / 'audio'
FX_DEST = W / 'field-cafe-fx-source'
FX_BASE = W / 'field-cafe-fx-base'
FX_DEST.mkdir(parents=True, exist_ok=True)
FX_BASE.mkdir(parents=True, exist_ok=True)
AUDIO_OUT.mkdir(parents=True, exist_ok=True)

# Map official Unity Timeline name -> (characterId, furnitureId, glbFile, parentNodeName)
TIMELINE_TARGETS = {
    # Seia (Field 843)
    'Prop_Field_843_Zone05_Cabinet_Start': ('seia', 'field_cabinet_start', 'field_cabinet_start.glb', 'furniture_0_Prop_Field_843_Zone05_Cabinet'),
    'Prop_Field_843_Zone05_Cabinet_Ing': ('seia', 'field_cabinet_ing', 'field_cabinet_ing.glb', 'furniture_0_Prop_Field_843_Zone05_Cabinet'),
    'Prop_Field_843_Zone05_Cabinet_End': ('seia', 'field_cabinet_end', 'field_cabinet_end.glb', 'furniture_0_Prop_Field_843_Zone05_Cabinet'),
    'Prop_Field_843_Zone01_Mic_Start': ('seia', 'field_mic_start', 'field_mic_start.glb', 'furniture_0_Prop_Field_843_Zone01_Mic'),
    'Prop_Field_843_Zone01_Mic_Ing': ('seia', 'field_mic_ing', 'field_mic_ing.glb', 'furniture_0_Prop_Field_843_Zone01_Mic'),
    'Prop_Field_843_Zone01_Mic_End': ('seia', 'field_mic_end', 'field_mic_end.glb', 'furniture_0_Prop_Field_843_Zone01_Mic'),
    'Prop_Field_843_Zone11_GymBall_Start': ('seia', 'field_gymball_start', 'field_gymball_start.glb', 'furniture_0_Prop_Field_843_Zone11_GymBall'),
    'Prop_Field_843_Zone11_GymBall_Ing': ('seia', 'field_gymball_ing', 'field_gymball_ing.glb', 'furniture_0_Prop_Field_843_Zone11_GymBall'),
    'Prop_Field_843_Zone11_GymBall_End': ('seia', 'field_gymball_end', 'field_gymball_end.glb', 'furniture_0_Prop_Field_843_Zone11_GymBall'),
    'Prop_Field_843_Zone07_VendingMachine_01_Start': ('seia', 'field_vending01_start', 'field_vending01_start.glb', 'furniture_0_Prop_Field_843_Zone07_VendingMachine'),
    'Prop_Field_843_Zone07_VendingMachine_01_Ing': ('seia', 'field_vending01_ing', 'field_vending01_ing.glb', 'furniture_0_Prop_Field_843_Zone07_VendingMachine'),
    'Prop_Field_843_Zone07_VendingMachine_01_End': ('seia', 'field_vending01_end', 'field_vending01_end.glb', 'furniture_0_Prop_Field_843_Zone07_VendingMachine'),
    'Prop_Field_843_Zone07_VendingMachine_02_Start': ('seia', 'field_vending02_start', 'field_vending02_start.glb', 'furniture_0_Prop_Field_843_Zone07_VendingMachine'),
    'Prop_Field_843_Zone07_VendingMachine_02_Ing': ('seia', 'field_vending02_ing', 'field_vending02_ing.glb', 'furniture_0_Prop_Field_843_Zone07_VendingMachine'),
    'Prop_Field_843_Zone07_VendingMachine_02_End': ('seia', 'field_vending02_end', 'field_vending02_end.glb', 'furniture_0_Prop_Field_843_Zone07_VendingMachine'),
    'Field_843_Common_RiosBot_Start': ('seia', 'field_riosbot_start', 'field_riosbot_start.glb', 'furniture_0_Field_843_Common_RiosBot'),
    'Field_843_Common_RiosBot_Ing': ('seia', 'field_riosbot_ing', 'field_riosbot_ing.glb', 'furniture_0_Field_843_Common_RiosBot'),
    'Field_843_Common_RiosBot_End': ('seia', 'field_riosbot_end', 'field_riosbot_end.glb', 'furniture_0_Field_843_Common_RiosBot'),
    # Niko / np0283 (Field Ex2)
    'Prop_Field_Ex2_Zone02_bench_Ing': ('np0283', 'field_bench_ing', 'field_bench_ing.glb', 'furniture_0_Prop_Field_Ex2_Zone02_bench'),
    # Hina / Hina Dress / Hina Pajamas (Field 833) — audio schedules (Bed FX already attached by attach-bedroom-bed-fx.py)
    'Prop_Field_833_Zone01_Bed_Day00_Ing': ('hina_pajamas', 'bedroom_bed_day00_ing', None, None),
    'Prop_Field_833_Zone01_Bed_Day01_Ing': ('hina_pajamas', 'bedroom_bed_day01_ing', None, None),
    'Prop_Field_833_Zone01_Bed_Day02_Ing': ('hina_pajamas', 'bedroom_bed_day02_ing', None, None),
    'Prop_Field_833_Zone01_Bed_Day03_Ing': ('hina_pajamas', 'bedroom_bed_day03_ing', None, None),
    'Prop_Field_833_Zone01_Windowsofa_Start': ('hina_pajamas', 'bedroom_windowsofa_start', None, None),
    'Prop_Field_833_Zone01_Windowsofa_End': ('hina_pajamas', 'bedroom_windowsofa_end', None, None),
    'field_833_common_bookshelf_01_Start': ('hina', 'field_bookshelf_start', None, None),
    'field_833_common_bookshelf_01_End': ('hina', 'field_bookshelf_end', None, None),
    'Prop_Field_833_Zone06_Cat_Ing': ('hina', 'field_cat_ing', None, None),
    'Field_05_piano_01_Ing': ('hina', 'field_piano_ing', None, None),
    'field_833_common_table_04_Start': ('hina_dress', 'field_table_start', None, None),
}

# Collect all transitive dependencies of field-cafe bundles (including FX & audio!)
cabs = json.loads((W / 'cab-index.json').read_text('utf8'))['cabs']
bundle_names = set()

def collect(bname, depth=0):
    if bname in bundle_names or depth > 3:
        return
    p = SEL / bname
    if not p.exists() or 'monoscripts' in bname.lower():
        return
    bundle_names.add(bname)
    try:
        env0 = UnityPy.load(str(p))
    except Exception:
        return
    for asset in env0.files.values():
        for f in getattr(asset, 'files', {}).values():
            for ref in getattr(f, 'externals', []):
                cab = ref.path.split('/')[-1].lower()
                if cab in cabs:
                    collect(cabs[cab][1], depth + 1)

for rb in sorted(set(list(SEL.glob('*field-cafe*')) + list(SEL.glob('*field_cafe*')))):
    collect(rb.name, 0)
for extra in sorted(SEL.glob('*shader*.bundle')) + sorted(SEL.glob('*effectsfreezed*.bundle')):
    bundle_names.add(extra.name)

print(f'Loading {len(bundle_names)} bundles (Field-Cafe + FX + Audio)...', flush=True)
env = UnityPy.load(*[str(SEL / n) for n in sorted(bundle_names)])

def pointer(owner, p):
    return resolve_cached(env, lambda: PPtr(**p, assetsfile=owner.assets_file).deref())

def read(ptr):
    return resolve_cached(env, ptr.read)

def deref(af, ptr):
    pid = ptr.get('m_PathID', 0)
    if not pid:
        return None
    try:
        return PPtr(m_FileID=ptr.get('m_FileID', 0), m_PathID=pid, assetsfile=af).deref()
    except Exception:
        return None

def collect_tracks_recursive(af, track_ptrs, prefix=''):
    res = []
    for tp in track_ptrs:
        tobj = deref(af, tp)
        if not tobj:
            continue
        try:
            ttt = tobj.read_typetree()
        except Exception:
            continue
        tname = ttt.get('m_Name', '')
        full = f'{prefix}/{tname}' if prefix else tname
        res.append((full, ttt))
        if ttt.get('m_Children'):
            res.extend(collect_tracks_recursive(af, ttt['m_Children'], full))
    return res

errors = []
visit = EffectSource(FX_DEST, read, pointer, errors).visit

fx_spawns_by_tl = {}
audio_events_by_tl = {}
audio_clips_to_extract = {}  # lower_name -> (real_name, AudioClip object)

for o in env.objects:
    if o.type.name != 'MonoBehaviour':
        continue
    try:
        tt = o.read_typetree()
    except Exception:
        continue
    if 'm_Tracks' not in tt:
        continue
    tname = tt.get('m_Name', '')
    if tname not in TIMELINE_TARGETS:
        continue
    all_tracks = collect_tracks_recursive(o.assets_file, tt.get('m_Tracks', []))
    for full, ttt in all_tracks:
        for c in ttt.get('m_Clips', []):
            aobj = deref(o.assets_file, c.get('m_Asset', {}))
            if not aobj:
                continue
            try:
                att = aobj.read_typetree()
            except Exception:
                continue
            st = float(c.get('m_Start', 0.0))
            dur = float(c.get('m_Duration', 0.0))
            # 1) Particle Prefabs (ControlPlayableAsset)
            pgo_ptr = att.get('prefabGameObject')
            if isinstance(pgo_ptr, dict) and pgo_ptr.get('m_PathID', 0):
                pobj = deref(aobj.assets_file, pgo_ptr)
                if pobj:
                    pgo = pobj.read()
                    fx_spawns_by_tl.setdefault(tname, []).append((pgo, pgo.m_Name, st, dur))
            # 2) Audio Events (TimeLineAudioController)
            ad = att.get('AudioData')
            if isinstance(ad, dict):
                vol = round(float(ad.get('Volume', 1.0)), 3)
                vol = max(0.25, min(1.0, vol))  # keep quiet bed rustles audible at normal volume
                for acp in ad.get('AudioClips', []):
                    acobj = deref(aobj.assets_file, acp)
                    if acobj:
                        try:
                            ac = acobj.read()
                            cname = ac.m_Name
                            if cname:
                                audio_clips_to_extract[cname.lower()] = (cname, ac)
                                audio_events_by_tl.setdefault(tname, []).append({
                                    'time': round(st, 3),
                                    'clip': f'{cname}.ogg',
                                    'volume': vol,
                                })
                                break  # use primary AudioClip for this event
                        except Exception:
                            pass

# 1. Extract all needed AudioClips to audio/<name>.ogg
extracted_audio = 0
for low, (cname, ac) in sorted(audio_clips_to_extract.items()):
    dst = AUDIO_OUT / f'{cname}.ogg'
    if dst.exists() and dst.stat().st_size > 0:
        continue
    try:
        samples = ac.samples
        if samples:
            wav_bytes = next(iter(samples.values()))
            data, sr = sf.read(io.BytesIO(wav_bytes))
            sf.write(str(dst), data, sr, format='OGG', subtype='VORBIS')
            extracted_audio += 1
            print(f'  AUDIO OK: {dst.name} ({dst.stat().st_size/1024:.1f} KB)', flush=True)
        else:
            print(f'  AUDIO WARN: no samples decoded for {cname}', flush=True)
    except Exception as e:
        print(f'  AUDIO ERR: {cname}: {e}', flush=True)

print(f'Audio extraction done: {extracted_audio} new OGG clips, total referenced={len(audio_clips_to_extract)}', flush=True)

# 2. Attach particle prefabs to all target GLBs (with pristine backups)
fx_attached_glbs = 0
total_particles = 0
for tname, (cid, fid, glb_file, parent_name) in TIMELINE_TARGETS.items():
    spawns = fx_spawns_by_tl.get(tname)
    if not spawns or not glb_file:
        continue
    target_glb = R / 'characters' / cid / glb_file
    if not target_glb.exists():
        print(f'  [SKIP] Missing GLB {target_glb}')
        continue
    backup_glb = FX_BASE / cid / glb_file
    backup_glb.parent.mkdir(parents=True, exist_ok=True)
    if not backup_glb.exists():
        shutil.copyfile(target_glb, backup_glb)

    doc, binary_bytes = load(backup_glb)
    binary = bytearray(binary_bytes)
    parent_idx = next((i for i, n in enumerate(doc['nodes']) if n.get('name') == parent_name), None)
    if parent_idx is None:
        parent_idx = doc['scenes'][0]['nodes'][0]
    dur_total = float(doc.get('scenes', [{}])[0].get('extras', {}).get('BA_furniture', {}).get('duration', 5.0))
    material_templates = {m['name']: copy.deepcopy(m) for m in doc.get('materials', []) if m.get('name')}
    texture_cache = {}
    mesh_cache = {}

    glb_ps = 0
    for si, (pgo, fx_name, st, dur) in enumerate(spawns):
        fx_tree = visit(pgo, fx_name)
        ctrl = {
            'start': st,
            'duration': dur if dur > 0 else max(0.5, dur_total - st),
            'period': dur_total,
            'clipIn': 0.0,
            'speed': 1.0,
            'control': fx_name,
        }
        res = attach_effect(
            doc, binary, FX_DEST, fx_tree, parent_idx, fid, ctrl,
            material_templates, texture_cache, mesh_cache,
            namespace=f'field_fx_{si}',
        )
        glb_ps += res['particles']
        print(f'  FX OK: {cid}/{glb_file} <- {fx_name} (t={st:.2f}..{st+dur:.2f}s): particles={res["particles"]} omitted={len(res["omitted"])}', flush=True)

    if glb_ps > 0:
        doc['extensionsUsed'] = sorted(set(doc.get('extensionsUsed', []) + ['KHR_materials_unlit']))
        save(target_glb, doc, compact(doc, binary))
        fx_attached_glbs += 1
        total_particles += glb_ps

print(f'FX attachment done: {fx_attached_glbs} GLBs updated, {total_particles} total particle emitters attached (errors={len(errors)})', flush=True)

# 3. Wire extracted audio schedules into characters/<cid>/character.json
by_char_audio = {}
for tname, evs in audio_events_by_tl.items():
    cid, fid, _, _ = TIMELINE_TARGETS[tname]
    # Keep only clips whose .ogg exists on disk
    valid_evs = sorted(
        [e for e in evs if (AUDIO_OUT / e['clip']).exists()],
        key=lambda x: (x['time'], x['clip']),
    )
    if valid_evs:
        by_char_audio.setdefault(cid, {})[fid] = valid_evs

for cid, fmap in sorted(by_char_audio.items()):
    mp = R / 'characters' / cid / 'character.json'
    if not mp.exists():
        continue
    man = json.loads(mp.read_text('utf8'))
    updated = 0
    for f in man.get('furniture', []):
        if f['id'] in fmap:
            existing = f.get('audio', [])
            # Preserve any existing BGM (loop=True) and merge official SFX cleanly
            bgm = [e for e in existing if e.get('loop')]
            merged = sorted(bgm + fmap[f['id']], key=lambda x: (x['time'], x['clip']))
            f['audio'] = merged
            updated += 1
    mp.write_text(json.dumps(man, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f'  MANIFEST OK: characters/{cid}/character.json updated {updated} furniture audio schedules', flush=True)
