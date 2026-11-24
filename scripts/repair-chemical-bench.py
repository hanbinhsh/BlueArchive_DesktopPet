"""Bind original nested chemical-bench timelines and the glass/liquid surfaces."""
import csv
import json
import math
import re
import zlib
from collections import defaultdict
from importlib.machinery import SourceFileLoader

import UnityPy
from UnityPy.classes import PPtr

from coverage_source import ROOT, SOURCE, CachedBundles, acquire
from coverage_timeline import effects_of, get_director
from glb import append_accessor, compact, load, save
from unity_recorded import curves, euler_quaternion, sample


asset_import = SourceFileLoader('chemical_import', str(ROOT / 'scripts/import-cafe-catalog.py')).load_module()
ICON = 'my_event096_chemicalbench'


def descendants(read, root, path=''):
    parts = {p.component.deref().type.name: p.component for p in root.m_Component}
    transform = read(parts['Transform'])
    yield path, root, transform, parts
    for child in transform.m_Children:
        obj = read(read(child).m_GameObject)
        yield from descendants(read, obj, f'{path}/{obj.m_Name}'.lstrip('/'))


def gltf_paths(doc, index, path=''):
    yield path, index
    for child in doc['nodes'][index].get('children', []):
        name = re.sub(r'^(?:cafe_fx|furniture)_\d+_', '', doc['nodes'][child]['name'])
        yield from gltf_paths(doc, child, f'{path}/{name}'.lstrip('/'))


def source_tracks(read, director):
    root = read(director.m_PlayableAsset).object_reader
    bindings = {p.key.m_PathID: read(p.value) for p in director.m_SceneBindings if p.value.m_PathID}

    def walk(owner, values, parent=None):
        for ref in values:
            obj = read(PPtr(**ref, assetsfile=owner.assets_file)).object_reader
            track = obj.read_typetree()
            bound = bindings.get(obj.path_id, parent)
            if (clip := track.get('m_InfiniteClip', {})).get('m_PathID') and bound:
                c = read(PPtr(**clip, assetsfile=obj.assets_file))
                yield read(bound.m_GameObject), c.object_reader.read_typetree()
            yield from walk(obj, track.get('m_Children', []), bound)

    yield from walk(root, root.read_typetree()['m_Tracks'])


def bind(doc, data, anim, clip, paths, time, control):
    cs = curves(clip)
    count = 0
    cursor = 0
    for entry in clip['m_ClipBindingConstant']['genericBindings']:
        kind, attr = entry['typeID'], entry['attribute']
        width = (4 if attr == 2 else 3) if kind == 4 else 1
        indices = range(cursor, cursor + width)
        cursor += width
        targets = paths.get(entry['path'], [])
        if kind in (23,137,199) and entry['customType']==22 and targets and all(i in cs for i in indices):
            high = attr >> 28
            category = 'floats' if high==8 else 'colors'
            component = None if high==8 else high-4
            for node in targets:
                if 'mesh' not in doc['nodes'][node]:
                    continue
                for primitive in doc['meshes'][doc['nodes'][node]['mesh']]['primitives']:
                    material = doc['materials'][primitive['material']]
                    extras = material.get('extras',{})
                    spec = extras.get('BA_smokeFx',{})
                    prop = next((k for k in spec.get(category,{}) if zlib.crc32(k.encode())&0xfffffff==attr&0xfffffff),None)
                    if not prop or (component is not None and component not in range(4)):
                        continue
                    values=[sample(cs[cursor-1],max(0,(t-control['start'])*control['speed']+control['clipIn'])) for t in time]
                    tracks=extras.setdefault('BA_staticFxTracks',[])
                    tracks[:]=[t for t in tracks if (t['property'],t['component'])!=(prop,component)]
                    tracks.append({'property':prop,'component':component,'times':time,'values':values})
                    count+=1
            continue
        if kind != 4 or not targets or not all(i in cs for i in indices):
            continue
        values = [[sample(cs[i], max(0, (t-control['start'])*control['speed']+control['clipIn'])) for i in indices] for t in time]
        prop = {1: 'translation', 2: 'rotation', 3: 'scale', 4: 'rotation'}[attr]
        if attr == 1:
            values = [[-x,y,z] for x,y,z in values]
        elif attr == 2:
            values = [[x,-y,-z,w] for x,y,z,w in values]
        elif attr == 4:
            values = [euler_quaternion(v) for v in values]
        anim['channels'] = [c for c in anim['channels'] if not (c['target']['node'] in targets and c['target']['path'] == prop)]
        sampler = len(anim['samplers'])
        anim['samplers'].append({'input': append_accessor(doc,data,[(t,) for t in time],'SCALAR'),
                                 'output': append_accessor(doc,data,values,'VEC4' if prop=='rotation' else 'VEC3'),
                                 'interpolation':'LINEAR'})
        for node in targets:
            anim['channels'].append({'sampler':sampler,'target':{'node':node,'path':prop}})
        count += len(targets)
    return count


def main():
    resolver = CachedBundles()
    with (ROOT/'test-results/coverage-2026-11-23/all-furniture-coverage.csv').open(encoding='utf-8-sig') as stream:
        target = next(r for r in csv.DictReader(stream) if r['id']=='211317')
    bundles = {n for n in resolver.catalog if ICON in n and any(k in n for k in ('prefabs','timelines','animationclips','materials','meshes'))}
    env = UnityPy.load(*map(str,acquire(bundles | {target['bundle']}).values()))
    def read(pointer):
        return resolver.resolve(env,pointer)

    path = ROOT/'characters/erina/f211317_0.glb'
    doc,data = load(path)
    anim = doc['animations'][0]
    # The character's duplicate café props remain parked below the set. The
    # animated bottles and the pudding on the bench keep their original tracks.
    parked = {i for i,n in enumerate(doc['nodes']) if n['name'] in ('bone_bottle03','bone_bottle04') or n['name'].startswith('bone_Pudding')}
    anim['channels'] = [c for c in anim['channels'] if c['target']['node'] not in parked or c['target']['path'] != 'scale']
    for index in parked:
        doc['nodes'][index]['scale'] = [.001,.001,.001]
    time = [min(25.033333333333335,i/30) for i in range(752)]
    report = []
    for track, _, go, control in effects_of(get_director(env, ICON),'RequiredTrack_20062',env,resolver):
        roots = [i for i,n in enumerate(doc['nodes']) if re.fullmatch(r'cafe_fx_\d+_'+re.escape(go.m_Name),n['name'])]
        if not roots:
            continue
        nodes = defaultdict(list)
        for root in roots:
            for key,index in gltf_paths(doc,root):
                nodes[key].append(index)
        local = {key:(obj,transform,parts) for key,obj,transform,parts in descendants(read,go)}
        for key,(obj,transform,parts) in local.items():
            for pointer in obj.m_Component:
                ref = pointer.component.deref()
                if ref.type.name != 'MonoBehaviour':
                    continue
                data_source = ref.read_typetree()
                if data_source.get('m_Enabled') and 'FixedY' in data_source:
                    for index in nodes[key]:
                        doc['nodes'][index].setdefault('extras',{})['BA_fxBillboard']={'fixedY':bool(data_source['FixedY'])}
        if go.m_Name.endswith('Emotion_01'):
            # The prefab keeps its pre-assembly horizontal offset. Align the
            # skinned liquid axis to the main cylinder in the exported set.
            for root in roots:
                doc['nodes'][root]['translation'] = [-.302,0,0]
            exporter = asset_import.PrefabExport(env,resolver)
            exporter.doc,exporter.data=doc,data
            for key,(_,transform,_) in local.items():
                if nodes[key]:
                    exporter.transforms[(transform.object_reader.assets_file.name,transform.object_reader.path_id)] = nodes[key][0]
            for key,(_,_,parts) in local.items():
                if 'SkinnedMeshRenderer' not in parts or not nodes[key]:
                    continue
                renderer=read(parts['SkinnedMeshRenderer'])
                for index in nodes[key]:
                    if 'mesh' not in doc['nodes'][index]:
                        exporter.add_mesh(doc['nodes'][index],renderer,renderer.m_Mesh,any(p.m_PathID for p in renderer.m_Bones))
                        doc['nodes'][index].setdefault('extras',{})['BA_auxiliary']=True
        if go.m_Name.endswith('Emotion_02'):
            # Keep the authored left/right spacing around the actor when the
            # desk is rotated relative to the original isometric camera.
            for index in nodes['_fx_bill']:
                doc['nodes'][index].setdefault('extras',{})['BA_fxBillboard']={'fixedY':True}
        component = next((p.component for p in go.m_Component if p.component.deref().type.name=='PlayableDirector'),None)
        if not component:
            continue
        for bound,clip in source_tracks(read,read(component)):
            bound_path=next(k for k,v in local.items() if v[0].object_reader.path_id==bound.object_reader.path_id)
            prefix=bound_path+'/' if bound_path else ''
            bindings = defaultdict(list)
            for key,indices in nodes.items():
                if key==bound_path or key.startswith(prefix):
                    bindings[zlib.crc32(key[len(prefix):].encode())].extend(indices)
            if go.m_Name.endswith(('Beaker01_1','Beaker02_1')):
                offset=0 if go.m_Name.endswith('Beaker01_1') else 1
                native=[i for i,n in enumerate(doc['nodes']) if re.fullmatch(r'furniture_\d+_FX_MESH_CH0321_Beaker01_Water(?:_1)?',n['name']) and 'mesh' not in n][offset]
                for key,index in gltf_paths(doc,native):
                    for candidate in [key,re.sub(r'_0(?=/|$)','',key)]:
                        h=zlib.crc32(candidate.encode())
                        if h in bindings:
                            bindings[h].append(index)
                            break
            count=bind(doc,data,anim,clip,bindings,time,control)
            report.append({'effect':go.m_Name,'clip':clip['m_Name'],'channels':count})
    for material in doc['materials']:
        if material['name']==ICON+'_beaker':
            material['pbrMetallicRoughness']['baseColorFactor']=[1,1,1,.42]
            material.setdefault('extras',{}).update(BA_depthWrite=False,BA_renderOrder=3000000001)
    save(path,doc,compact(doc,data))
    (ROOT/'test-results/chemical-bench-0250.json').write_text(json.dumps(report,indent=2),'utf8')
    print(report)


if __name__=='__main__':
    main()
