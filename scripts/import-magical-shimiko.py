"""Import the JP December 9 update (r98 patch 24) using its verified public bundles."""
import concurrent.futures
import io
import json
import os
import pathlib
import re
import runpy
import shutil
import subprocess
import sys
import zipfile
import zlib
from importlib.machinery import SourceFileLoader

import httpx
import UnityPy
from coverage_timeline import get_director, tracks_of
from glb import compact, load, sanitize_cubicspline_quat_tangents, save

ROOT = pathlib.Path(__file__).resolve().parents[1]
ASSETS = ROOT / '.assets'
WORK = ASSETS / 'jp-dec09'
SELECTED = WORK / 'selected'
EXPORT = ASSETS / 'exported/jp-dec09'
STAGE = WORK / 'staged'
BASE = 'https://prod-clientpatch.bluearchiveyostar.com/r98_rkyy5l219nlfi0nk90qf/'
ICON = 'my_event098_blanketset'
CHAR = 'shimiko_magical'


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', 'utf8')


def acquire():
    WORK.mkdir(parents=True, exist_ok=True)
    SELECTED.mkdir(exist_ok=True)
    url = BASE + 'Windows_PatchPack/'
    response = httpx.get(url + 'BundlePackingInfo.json', timeout=60)
    response.raise_for_status()
    catalog = response.json()
    if (catalog['Milestone'], catalog['PatchVersion']) != ('r98', 24):
        raise ValueError('Unexpected catalog revision')
    (WORK / 'catalog.json').write_bytes(response.content)
    previous = ASSETS / 'r98/selected'
    inputs = {p.name for p in previous.glob('*.bundle') if any(k in p.name.lower() for k in
              ('shader', 'mxcommon', 'effectsfreezed', 'packages-com.unity', 'mx_unitybuiltin'))}
    def wanted(name):
        # The bedding set references shock, outline and smoke assets stored with
        # other prefabs. These are the source bundles for its serialized PPtrs.
        fx_dependencies = re.search(r'(?:characters-ch(?:0164|0345|0305|0210)|field-effect)-_mxdependency-(?:materials|textures|meshes)-', name)
        fx_textures = re.search(r'(characters-momiji_original|npcs-en0013_original)-_mxdependency-textures-',name)
        reaction_assets = re.search(r'characters-ch(?:0082|0235)-_mxdependency-(?:materials|meshes|textures)-|characters-ch(?:0220|0182|0205|0218)-_mxdependency-(?:materials|textures)-',name)
        return name in inputs or fx_dependencies or fx_textures or reaction_assets or not any(k in name for k in ('spine', 'scenario', '-audio-')) and (
            re.search(r'(?:characters?|characteranimation)-ch032[567]-', name)
            or ICON in name or name.startswith(('cafe-_mxload-prefabs-2026-10-29', 'effect-_mxload-prefabs-2026-11-29')))
    fetch = SourceFileLoader('r98_acquisition', str(ROOT / 'scripts/acquire-r98.py')).load_module()
    fetch.PATCH_BASE = url
    fetch.out_dir = SELECTED
    fetch.selected = wanted
    pending = []
    for pack in catalog['FullPatchPacks']:
        missing = []
        for bundle in pack['BundleFiles']:
            name = bundle['Name']
            if not wanted(name):
                continue
            for folder in (SELECTED, previous, ASSETS / 'selected'):
                source = folder / name
                if source.is_file() and source.stat().st_size == bundle['Size'] and zlib.crc32(source.read_bytes()) == bundle['Crc']:
                    if source != SELECTED / name:
                        shutil.copyfile(source, SELECTED / name)
                    break
            else:
                missing.append(bundle)
        if missing:
            pending.append({**pack, 'BundleFiles': missing})
    def download(pack):
        if pack['PackSize'] > 40_000_000:
            return fetch.acquire_pack(pack)
        response = httpx.get(url + pack['PackName'], timeout=100)
        response.raise_for_status()
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            for bundle in pack['BundleFiles']:
                data = archive.read(bundle['Name'])
                if len(data) != bundle['Size'] or zlib.crc32(data) != bundle['Crc']:
                    raise ValueError(bundle['Name'])
                (SELECTED / bundle['Name']).write_bytes(data)
        print(pack['PackName'], len(pack['BundleFiles']), flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(download, pending))


def export():
    files = sorted(SELECTED.glob('*.bundle'))
    builtin = next((ASSETS / 'jp/windows/.state/runtime/1.75.479435').rglob('unity default resources'))
    targets = {p.name for p in files if p.name.startswith(('character-ch0327-_mxload-prefabs', 'character-ch0325-_mxload-prefabs', 'character-ch0326-_mxload-prefabs','cafe-_mxload-prefabs-2026-10-29'))}
    env = UnityPy.load(*[str(p) for p in files if '-animationclips-' in p.name or '-timelines-' in p.name])
    clips = sorted({o.peek_name() for o in env.objects if o.type.name == 'AnimationClip'})
    write(WORK / 'clips.json',clips)
    bindings = {}
    for code in ('CH0325','CH0326','CH0327'):
        own = [c for c in clips if c.startswith(code+'_') and (code == 'CH0327' or 'victory' in c.lower()) and not re.search(r'_cam(?:$|_)', c, re.I)]
        bindings[code] = bindings['Cafe_'+code] = own
    furniture_clips = [c for c in clips if c.lower().startswith(ICON)]
    bindings[ICON] = bindings[ICON+'_Mesh'] = furniture_clips
    write(WORK/'bindings.json', bindings)
    write(WORK/'request.json', {'schema_version':0,'operation':'export_primary_content',
          'inputs':[{'path':str(p),'node_id':p.name,'target':p.name in targets} for p in [*files, builtin]],
          'output_directory':str(EXPORT),'concurrency':2})
    EXPORT.mkdir(parents=True, exist_ok=True)
    with (WORK/'export.log').open('w',encoding='utf8') as log:
        subprocess.run([str(ROOT/'.cache/dotnet/dotnet.exe'),str(ASSETS/'euler-exporter/AssetRipperExporter.dll'),
                        str(WORK/'request.json'),str(WORK/'result.json')],check=True,stdout=log,stderr=subprocess.STDOUT,
                       env={**os.environ,'BA_FURNITURE_BINDINGS':str(WORK/'bindings.json'),'BA_COMPLETE_PATH_CACHE':'1'})


def stage():
    previous = SourceFileLoader('r98_staging', str(ROOT/'scripts/stage-r98.py')).load_module()
    previous.STAGE = STAGE
    add_clips = SourceFileLoader('extra_clips', str(ROOT/'scripts/import-missing-actions.py')).load_module()
    # Keep this costume's face renderer order separate from the other two costumes.
    files = sorted(SELECTED.glob('*.bundle'))
    env = UnityPy.load(*(str(p) for p in files if not re.search(r'ch032[56]',p.name) or '-textures-' in p.name or '_mxprolog-' in p.name),
                       str(next((ASSETS/'jp/windows/.state/runtime/1.75.479435').rglob('unity default resources'))))
    bundles = previous.R98Bundles(env)
    role_env = UnityPy.load(*(str(p) for p in files if 'ch0327' in p.name or
                           any(k in p.name for k in ('shader', 'characters-_mxcommon', 'packages-com.unity', 'mx_unitybuiltin'))))
    specs = WORK/'specs.json'
    profiles = WORK/'profiles.json'
    characters = STAGE/'characters'
    write(specs,{CHAR:['CH0327','志美子 · 魔法少女']})
    actions = []
    common = {'Cafe_Idle':('idle','待机'),'Cafe_Reaction':('interact','咖啡厅互动'),
              'Cafe_Walk':('walk','原地走路'),'Formation_Pickup':('pickup','编队提起'),
              'Victory_Start':('victory','胜利动作'),'Normal_Reload':('reload','换弹')}
    labels = {'Exs_Cutin_01':'EX 技能演出 · 1','Exs_Cutin_02':'EX 技能演出 · 2','Public01':'普通技能',
              'Normal_Callsign':'常规 · 呼叫信号','Normal_Callsign_Random':'常规 · 随机呼叫信号',
              'Vital_Dying_Ing':'状态 · 濒死','Vital_Death':'状态 · 倒下','Vital_Retreat':'状态 · 撤退',
              'Vital_Panic':'状态 · 恐慌','Normal_Reload_Random':'常规 · 随机换弹','Move_Jump':'移动 · 跳跃',
              'Normal_Attack_Delay':'常规 · 攻击间隔','Normal_Attack_Start':'常规 · 开始攻击',
              'Normal_Attack_End':'常规 · 结束攻击','Normal_Attack_Ing':'常规 · 持续攻击'}
    for clip in read(WORK/'bindings.json')['CH0327']:
        suffix = clip.removeprefix('CH0327_')
        if ICON in clip or '_Prop_' in clip:
            continue
        _, category, label = add_clips.describe_clip(clip,'CH0327')
        aid, label = common.get(suffix,('original_'+suffix.lower(),labels.get(suffix,label)))
        actions.append((aid,label,clip,'常用' if suffix in common else category))
    write(profiles,{CHAR:{'exportDirectory':'jp-dec09','actions':[list(a[:3]) for a in actions]}})
    os.environ.update(BA_ROSTER_SPECS=str(specs),BA_ROSTER_PROFILES=str(profiles),BA_CHARACTER_OUTPUT=str(characters),
                      BA_HALO_REPORT=str(WORK/'halo.json'),BA_SOURCE_DIRS=json.dumps([str(SELECTED)]))
    sys.argv=['prepare-roster.py',CHAR]
    runpy.run_path(str(ROOT/'scripts/prepare-roster.py'),init_globals={'source_environment':role_env})
    runpy.run_path(str(ROOT/'scripts/prepare-halo-follow.py'),init_globals={'source_environment':role_env})
    model = characters/CHAR/'model.glb'
    doc,data=load(model)
    sanitize_cubicspline_quat_tangents(doc,data)
    save(model,doc,compact(doc,data))
    manifest=characters/CHAR/'character.json'
    char=read(manifest)
    char['source']={'url':BASE+'Windows_PatchPack/BundlePackingInfo.json',
                    'description':'日服 r98 patch 24，CH0327 原版模型、材质、表情事件和骨骼动画。'}
    lookup={a[0]:a for a in actions}
    for action in char['actions']:
        _,_,action['sourceName'],action['category']=lookup[action['id']]
    write(manifest,char)
    tracks=tracks_of(get_director(env,ICON),env,bundles)
    student=next(t for t in tracks if t['name']=='10155')
    plan={'character':CHAR,'icon':ICON,'furnitureId':211325,'name':'图书委员会寝具套装','root':'CH0327',
          'participants':['10155'],'group':student['parents'][0],'studentTrack':student,
          'furnitureTracks':[t for t in tracks if t['parents']==student['parents'] and t['binding']]}
    write(WORK/'furniture-profiles.json',[plan])
    os.environ.update(BA_FURNITURE_PROFILES=str(WORK/'furniture-profiles.json'),BA_FURNITURE_APPEND='1',
                      BA_FURNITURE_EXPORT=str(EXPORT),BA_FURNITURE_REPORT=str(WORK/'furniture-result.json'))
    sys.argv=['prepare-furniture.py',CHAR]
    runpy.run_path(str(ROOT/'scripts/prepare-furniture.py'),init_globals={'source_environment':env})
    record, = read(WORK/'furniture-result.json')
    if record['status'] != 'ready':
        raise ValueError(record)
    path=manifest.parent/record['model']
    fx=previous.attach_interaction_effects(path,plan,env,bundles)
    write(WORK/'furniture-effects.json',fx)
    if fx['omitted']:
        raise ValueError(fx['omitted'])
    # Preserve the existing empty furniture ID used in saved café layouts.
    char=read(manifest)
    char['furniture'][0]['id']='fevent098_blanketset_0'
    char['furniture'][0]['yaw']=-2.5
    write(manifest,char)
    for code,cid in [('CH0325','suzumi_magical'),('CH0326','reisa_magical')]:
        out=characters/cid
        out.mkdir(parents=True,exist_ok=True)
        for filename in ('character.json','model.glb'):
            shutil.copyfile(ROOT/'characters'/cid/filename,out/filename)
        add_clips.ROOT=STAGE
        add_clips.SEL=SELECTED
        add_clips.OUT_EXPORT=EXPORT
        wanted=[code+'_Victory_'+p+'_Interaction_02' for p in ('Start','End')]
        add_clips.TARGETS=[(code.lower(),code,[cid],wanted)]
        add_clips.append_clips()
        if not set(wanted) <= {a.get('sourceName') for a in read(out/'character.json')['actions']}:
            raise ValueError('Missing trio clips for '+cid)


def voice():
    from ba_downloader.infrastructure.regions.jp.catalog_decoder import JPCatalogDecoder
    library=SourceFileLoader('voice_library',str(ROOT/'scripts/fetch-voc-jp.py')).load_module()
    media=httpx.get(BASE+'MediaResources/Catalog/MediaCatalog.bytes',timeout=45)
    media.raise_for_status()
    entries=JPCatalogDecoder._JPCatalogDecoder__decode_media_catalog(JPCatalogDecoder.CatalogReader(media.content))
    entry=next(v for v in entries if v['file_name']=='JP_CH0327.zip')
    response=httpx.get(BASE+'MediaResources/'+entry['path'],timeout=60)
    response.raise_for_status()
    if len(response.content)!=entry['bytes'] or zlib.crc32(response.content)!=entry['crc']:
        raise ValueError('Voice pack checksum mismatch')
    out=STAGE/'audio/voice'
    out.mkdir(parents=True,exist_ok=True)
    categories={}
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        for member in sorted(archive.namelist()):
            name=pathlib.PurePosixPath(member).name.lower()
            if not re.fullmatch(r'ch0327_\w+\.ogg',name):
                continue
            raw=archive.read(member,pwd=library.media_zip_pwd(entry['file_name']))
            if not raw.startswith(b'OggS'):
                raise ValueError(member)
            (out/name).write_bytes(raw)
            categories.setdefault(library.classify_voice_clip(name),[]).append('voice/'+name)
    manifest=STAGE/'characters'/CHAR/'character.json'
    char=read(manifest)
    mapping={'interact':'cafe_act' if 'cafe_act' in categories else 'cafe_monolog','pickup':'formation_select',
             'original_formation_idle':'formation_in','victory':'battle_victory',
             'original_exs':'exskill','original_exs_cutin_01':'exskill_level','original_exs_cutin_02':'exskill_level',
             'original_public01':'commonskill','original_vital_retreat':'battle_retire'}
    char['audio']={}
    for action in char['actions']:
        group=mapping.get(action['id'])
        if group and (clips:=categories.get(group)):
            char['audio'][action['id']]=[{'time':0.1,'clip':clips[0],'variants':clips,'volume':0.95,'category':'voice'}]
    write(manifest,char)


def character_fx():
    char_root = STAGE/'characters'
    extract=SourceFileLoader('reaction_fx',str(ROOT/'scripts/export-character-action-fx.py')).load_module()
    attach=SourceFileLoader('apply_reaction_fx',str(ROOT/'scripts/attach-character-action-fx.py')).load_module()
    extract.R = attach.R = STAGE
    extract.dest = attach.fxdir = WORK/'character-fx'
    extract.dest.mkdir(exist_ok=True)
    attach.base_dir = extract.dest/'base'
    extract.ALL_SELECTED=list(SELECTED.glob('*.bundle'))
    builtin=next((ASSETS/'jp/windows/.state/runtime/1.75.479435').rglob('unity default resources'))
    extract.SHARED_BUNDLES=[str(p) for p in [*extract.ALL_SELECTED,builtin]]
    extract.resolve_cached=lambda env,operation:operation()
    is_emote=extract.is_interaction_action
    extract.is_interaction_action=lambda action,clip: is_emote(action,clip) and (clip.startswith('CH0327_') or clip.lower().endswith('interaction_02'))
    source_path=extract.dest/'source.json'
    write(source_path,{'characters':{},'effects':{},'errors':[]})
    sys.argv=['export-character-action-fx.py',CHAR,'suzumi_magical','reisa_magical']
    extract.main()
    src=read(source_path)
    for cid in src['characters']:
        if cid!=CHAR:
            src['characters'][cid]=[v for v in src['characters'][cid] if 'interaction_02' in v['clip'].lower()]
        # Source for this run is the newly staged, intact model.
        backup=attach.base_dir/cid/'model.glb'
        backup.parent.mkdir(parents=True,exist_ok=True)
        if not backup.exists():
            shutil.copyfile(char_root/cid/'model.glb',backup)
        base,_=load(backup)
        existing=set()
        for material in base.get('materials',[]):
            particle=material.get('extras',{}).get('BA_cafeParticle',{})
            if particle.get('clip'):
                existing.add(particle['clip'])
        src['characters'][cid]=[s for s in src['characters'][cid] if s['clip'] not in existing]
    write(source_path,src)
    attach.main()
    omitted=read(STAGE/'test-results/char-action-fx-report.json')
    if src['errors'] or any(item['omitted'] for item in omitted):
        raise ValueError('Character FX dependencies unresolved; see the staged FX reports')


def install():
    validate=SourceFileLoader('validate_r98',str(ROOT/'scripts/install-r98.py')).load_module().validate_glb
    for cid in (CHAR,'suzumi_magical','reisa_magical'):
        source=STAGE/'characters'/cid
        m=read(source/'character.json')
        validate(source/m['model'],m['animations']['idle'])
        scene,_=load(source/m['model'])
        tracks={a['name'] for a in scene['animations'] if a['channels']}
        if not all(a['clip'] in tracks for a in m['actions']):
            raise ValueError(cid)
        if cid==CHAR:
            for item in m['furniture']:
                validate(source/item['model'],item['clip'])
    for source in [*(STAGE/'characters').glob('*/*'),*(STAGE/'audio/voice').glob('*.ogg')]:
        if source.is_file():
            dest=ROOT/source.relative_to(STAGE)
            dest.parent.mkdir(parents=True,exist_ok=True)
            tmp=dest.with_suffix(dest.suffix+'.tmp')
            shutil.copyfile(source,tmp)
            tmp.replace(dest)
    meta_path=ROOT/'src/catalog-meta.json'
    meta=read(meta_path)
    meta[CHAR]={**meta['shimiko'],'tags':['魔法少女','有家具','可走动']}
    write(meta_path,dict(sorted(meta.items())))
    path=ROOT/'furniture/catalog.json'
    catalog=read(path)
    item=next(f for f in catalog if f['id']=='fevent098_blanketset')
    item['name']='图书委员会寝具套装'
    write(path,catalog)


if __name__ == '__main__':
    {'acquire':acquire,'export':export,'stage':stage,'voice':voice,'fx':character_fx,'install':install}[sys.argv[1]]()
