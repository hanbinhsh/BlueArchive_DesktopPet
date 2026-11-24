"""Convert the missing original r97 cafe prefabs into standalone GLBs."""
import argparse
import csv
import io
import json
import math
import pathlib
import zipfile

import UnityPy
from UnityPy.classes import PPtr
from UnityPy.helpers.MeshHelper import MeshHandler

from compressed_skin import repair_compressed_skin
from coverage_source import CachedBundles, ROOT, SOURCE
from furniture_fx import adapt_masked_fx
from furniture_tint import adapt_simple_tint
from furniture_water_fx import adapt_water_fx
from fx_attacher import attach_effect
from glb import append_accessor, append_view, compact, save
from unity_effect_source import EffectSource


SUBCATEGORIES = {
    'Table': '桌子', 'Chair': '椅子', 'Prop': '摆件', 'HomeAppliance': '家电',
    'WallDecoration': '壁饰', 'FloorDecoration': '地面装饰', 'Bed': '床铺',
    'Closet': '柜子', 'Floor': '地板', 'Wallpaper': '墙纸', 'Background': '背景',
}


def vec(value, components):
    return [getattr(value, component) for component in components]


def gltf_transform(transform, name):
    x, y, z = vec(transform.m_LocalPosition, 'xyz')
    qx, qy, qz, qw = vec(transform.m_LocalRotation, 'xyzw')
    return {'name': name, 'translation': [-x, y, z], 'rotation': [qx, -qy, -qz, qw],
            'scale': vec(transform.m_LocalScale, 'xyz')}


class PrefabExport:
    def __init__(self, env, bundles, animated_renderers=()):
        self.env = env
        self.bundles = bundles
        self.doc = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
                    'extensionsUsed': ['KHR_materials_unlit'], 'nodes': [], 'materials': [], 'meshes': []}
        self.data = bytearray()
        self.transforms = {}
        self.renderers = []
        self.materials = {}
        self.textures = {}
        self.particle_roots = []
        self.effects = {'particles': 0, 'omitted': []}
        self.animated_renderers = set(animated_renderers)
        self.visibility = {}

    def read(self, pointer):
        return self.bundles.resolve(self.env, pointer)

    def visit(self, go, active=True, under_particle=False):
        active = active and go.m_IsActive
        components = {p.component.deref().type.name: p.component for p in go.m_Component if p.component.m_PathID}
        transform = self.read(components['Transform'])
        index = len(self.doc['nodes'])
        self.transforms[(transform.object_reader.assets_file.name, transform.object_reader.path_id)] = index
        node = gltf_transform(transform, go.m_Name)
        self.doc['nodes'].append(node)
        if active:
            if 'ParticleSystem' in components and not under_particle:
                self.particle_roots.append((index, go))
                under_particle = True
        if active or go.m_Name in self.animated_renderers:
            if 'MeshRenderer' in components and 'MeshFilter' in components:
                renderer = self.read(components['MeshRenderer'])
                mesh = self.read(components['MeshFilter']).m_Mesh
                if mesh.m_PathID and (renderer.m_Enabled or go.m_Name in self.animated_renderers):
                    self.renderers.append((node, renderer, mesh, False))
                    self.visibility[index] = bool(active and renderer.m_Enabled)
            if 'SkinnedMeshRenderer' in components:
                renderer = self.read(components['SkinnedMeshRenderer'])
                bound = any(bone.m_PathID for bone in renderer.m_Bones)
                enabled = renderer.m_Enabled or go.m_Name in self.animated_renderers
                if (bound or not renderer.m_Bones) and enabled and renderer.m_Mesh.m_PathID and any(p.m_PathID for p in renderer.m_Materials):
                    self.renderers.append((node, renderer, renderer.m_Mesh, bound))
                    self.visibility[index] = bool(active and renderer.m_Enabled)
        children = [self.visit(self.read(self.read(child).m_GameObject), active, under_particle) for child in transform.m_Children]
        if children:
            node['children'] = children
        return index

    def texture(self, reference):
        source = self.read(reference.m_Texture)
        key = (source.object_reader.assets_file.name, source.object_reader.path_id)
        if key not in self.textures:
            png = io.BytesIO()
            source.image.save(png, format='PNG')
            images = self.doc.setdefault('images', [])
            textures = self.doc.setdefault('textures', [])
            samplers = self.doc.setdefault('samplers', [])
            images.append({'bufferView': append_view(self.doc, self.data, png.getvalue()), 'mimeType': 'image/png'})
            settings = source.m_TextureSettings
            wraps = {0: 10497, 1: 33071, 2: 33648, 3: 33071}
            filter_mode = 9728 if settings.m_FilterMode == 0 else 9729
            samplers.append({'wrapS': wraps[settings.m_WrapU], 'wrapT': wraps[settings.m_WrapV],
                             'magFilter': filter_mode, 'minFilter': 9984 if filter_mode == 9728 else 9987})
            self.textures[key] = len(textures)
            textures.append({'source': len(images) - 1, 'sampler': len(samplers) - 1})
        info = {'index': self.textures[key]}
        sx, sy = vec(reference.m_Scale, 'xy')
        ox, oy = vec(reference.m_Offset, 'xy')
        if (sx, sy, ox, oy) != (1, 1, 0, 0):
            info['extensions'] = {'KHR_texture_transform': {'scale': [sx, sy], 'offset': [ox, 1 - sy - oy]}}
            if 'KHR_texture_transform' not in self.doc['extensionsUsed']:
                self.doc['extensionsUsed'].append('KHR_texture_transform')
        return info

    def material(self, pointer):
        original = self.read(pointer)
        key = (original.object_reader.assets_file.name, original.object_reader.path_id)
        if key in self.materials:
            return self.materials[key]
        properties = original.m_SavedProperties
        floats = dict(properties.m_Floats)
        colors = dict(properties.m_Colors)
        shader_asset = self.read(original.m_Shader) if original.m_Shader.m_PathID else None
        shader = getattr(getattr(shader_asset, 'm_ParsedForm', None), 'm_Name', None) or getattr(shader_asset, 'm_Name', '')
        pbr = {'metallicFactor': 0, 'roughnessFactor': 1}
        base_slots = ('_colortex',) if shader in ('MX/C-Colour', 'MX/C-Colour-Lite') else ('_maintex', '_basemap', '_basecolormap')
        texture = next((ref for slot, ref in properties.m_TexEnvs
                        if slot.lower() in base_slots and ref.m_Texture.m_PathID), None)
        if texture:
            pbr['baseColorTexture'] = self.texture(texture)
        blended = (original.m_CustomRenderQueue >= 3000 or 'Transparent' in shader
                   or (floats.get('_SrcBlend') in (1, 5) and floats.get('_DstBlend') == 10))
        cutout = (floats.get('_AlphaClip') or floats.get('_AlphaClipEnable') or 'Cutout' in shader
                  or '_ENV_CUTOUT_MODE' in (original.m_ValidKeywords or []))
        mode = 'MASK' if cutout else 'BLEND' if blended else 'OPAQUE'
        material = {'name': original.m_Name, 'pbrMetallicRoughness': pbr,
                    'alphaMode': mode, 'doubleSided': floats.get('_Cull', floats.get('_CullMode', 2)) == 0,
                    'extensions': {'KHR_materials_unlit': {}}}
        color = colors.get('_Color') or colors.get('_BaseColor') or colors.get('_Main_Color')
        if color and (not texture or mode == 'BLEND'):
            pbr['baseColorFactor'] = [max(0, min(1, v)) for v in vec(color, 'rgba')]
        if mode == 'MASK':
            material['alphaCutoff'] = floats.get('_Cutoff', 0.5)
        if mode == 'BLEND':
            # This shader's UniversalForward pass hardcodes ZWrite Off.
            material['extras'] = {'BA_depthWrite': shader != 'MX/C-General/Transparent' and bool(floats.get('_ZWrite', 0))}
        for slot, ref in properties.m_TexEnvs:
            if ref.m_Texture.m_PathID and slot in ('_Main_Tex', '_Mask_Tex', '_Tex_Main', '_Tex_Mask',
                                                 '_Tex_Distort', '_Matcap_Tex', '_Dis_Tex'):
                self.read(ref.m_Texture)
        adapt_simple_tint(original, material)
        adapt_masked_fx(original, material, self.doc, self.data)
        adapt_water_fx(original, material, self.doc, self.data)
        if '_StencilIndex' in floats and ('CafeStencil' in shader or shader == 'FX/Stencil/Mask Simple'):
            mask = shader == 'FX/Stencil/Mask Simple'
            queue = original.m_CustomRenderQueue if original.m_CustomRenderQueue >= 0 else 2000
            material.setdefault('extras', {}).update(BA_sourceShader=shader, BA_stencil={
                'mode': 'mask' if mask else 'not-equal', 'ref': int(floats['_StencilIndex']), 'order': queue - 2000,
            })
            if mask:
                material['extras']['BA_nonVisual'] = True
                material['alphaMode'] = 'BLEND'
                material['pbrMetallicRoughness']['baseColorFactor'] = [1, 1, 1, 0]
        if '_DepthColor' in colors and '_SurfaceColor' in colors:
            surface = colors['_SurfaceColor']
            depth = colors['_DepthColor']
            linear = [c / 12.92 if c < 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in vec(depth, 'rgb')]
            material['pbrMetallicRoughness']['baseColorFactor'] = [*linear, surface.a]
            material['alphaMode'] = 'BLEND'
            material.setdefault('extras', {}).update(BA_waterSurface=True, BA_depthWrite=False)
        idx = len(self.doc['materials'])
        self.doc['materials'].append(material)
        self.materials[key] = idx
        return idx

    def add_skin(self, node, renderer, source, geometry, attributes):
        joints = []
        bind_poses = []
        remap = {}
        for i, (bone, pose) in enumerate(zip(renderer.m_Bones, geometry.m_BindPose)):
            if not bone.m_PathID:
                continue
            transform = self.read(bone).object_reader
            remap[i] = len(joints)
            joints.append(self.transforms[(transform.assets_file.name, transform.path_id)])
            bind_poses.append(pose)
        if not joints or not source.m_BoneIndices:
            raise ValueError(f'Missing skin weights on {node["name"]}')
        repair_compressed_skin(source)
        indices = [tuple(row) + (0,) * (4 - len(row)) for row in source.m_BoneIndices]
        raw_weights = source.m_BoneWeights or [(1,)] * len(indices)
        weights = [tuple(float(value) / sum(row) for value in row) + (0,) * (4 - len(row))
                   if sum(row) > 0 else (1, 0, 0, 0) for row in raw_weights]
        if any(j not in remap for row, weight in zip(indices, weights) for j, w in zip(row, weight) if w):
            raise ValueError(f'Skin references a missing joint on {node["name"]}')
        indices = [tuple(remap.get(j, 0) for j in row) for row in indices]
        attributes['JOINTS_0'] = append_accessor(self.doc, self.data, indices, 'VEC4', 5123)
        attributes['WEIGHTS_0'] = append_accessor(self.doc, self.data, weights, 'VEC4')
        flip = (-1, 1, 1, 1)
        poses = [[getattr(pose, f'e{row}{col}') * flip[row] * flip[col] for col in range(4) for row in range(4)]
                 for pose in bind_poses]
        if len(poses) != len(joints):
            raise ValueError(f'Mismatched inverse bind matrices on {node["name"]}')
        skins = self.doc.setdefault('skins', [])
        node['skin'] = len(skins)
        skins.append({'joints': joints, 'inverseBindMatrices': append_accessor(self.doc, self.data, poses, 'MAT4')})

    def add_mesh(self, node, renderer, pointer, skinned):
        geometry = self.read(pointer)
        source = MeshHandler(geometry)
        source.process()
        positions = [(-v[0], v[1], v[2]) for v in source.m_Vertices]
        ai = append_accessor(self.doc, self.data, positions, 'VEC3')
        self.doc['accessors'][ai].update(min=list(map(min, zip(*positions))), max=list(map(max, zip(*positions))))
        attributes = {'POSITION': ai}
        if source.m_Normals:
            attributes['NORMAL'] = append_accessor(self.doc, self.data, [(-v[0], v[1], v[2]) for v in source.m_Normals], 'VEC3')
        if source.m_UV0:
            attributes['TEXCOORD_0'] = append_accessor(self.doc, self.data, [(v[0], 1 - v[1]) for v in source.m_UV0], 'VEC2')
        if skinned:
            self.add_skin(node, renderer, source, geometry, attributes)
        primitives = []
        for i, triangles in enumerate(source.get_triangles()):
            if not triangles:
                continue
            ref = renderer.m_Materials[min(i, len(renderer.m_Materials) - 1)]
            if not ref.m_PathID:
                continue
            values = [(v,) for a, b, c in triangles for v in (a, c, b)]
            component = 5123 if len(positions) <= 65536 else 5125
            primitives.append({'attributes': attributes, 'indices': append_accessor(self.doc, self.data, values, 'SCALAR', component),
                               'material': self.material(ref)})
        if primitives:
            node['mesh'] = len(self.doc['meshes'])
            self.doc['meshes'].append({'name': geometry.m_Name, 'primitives': primitives})
        else:
            node.pop('skin', None)

    def export(self, go, row, path):
        self.visit(go)
        for args in self.renderers:
            self.add_mesh(*args)
        if not self.doc['meshes']:
            raise ValueError('The active prefab contains no renderable meshes')
        stencil = [m['extras']['BA_stencil'] for m in self.doc['materials'] if 'BA_stencil' in m.get('extras', {})]
        if any(s['mode'] == 'mask' and s['ref'] == 7 for s in stencil):
            for state in stencil:
                if state['mode'] == 'not-equal' and state['ref'] == 4:
                    state.update(mode='equal', ref=7)
        # Keep the authored pose for models without an idle timeline. The
        # standalone player expects an idle clip, so hold the root unchanged.
        times = append_accessor(self.doc, self.data, [(0,), (1,)], 'SCALAR')
        self.doc['accessors'][times].update(min=[0], max=[1])
        position = append_accessor(self.doc, self.data, [self.doc['nodes'][0]['translation']] * 2, 'VEC3')
        self.doc['animations'] = [{'name': 'idle', 'channels': [{'sampler': 0, 'target': {'node': 0, 'path': 'translation'}}],
                                   'samplers': [{'input': times, 'output': position, 'interpolation': 'LINEAR'}]}]
        self.doc['scenes'][0]['extras'] = {'BA_furniture': {'id': 'f' + row['id'], 'sourceTimeline': row['icon'],
                                                          'empty': True, 'duration': 1, 'sourcePrefab': row['prefab']}}
        self.attach_particles(path.parent.parent / 'fx-textures')
        save(path, self.doc, compact(self.doc, self.data))

    def attach_particles(self, directory):
        if not self.particle_roots:
            return
        errors = []

        def pointer(owner, ref):
            return self.read(PPtr(**ref, assetsfile=owner.assets_file)).object_reader

        def keep_particles(node):
            if node.get('staticRenderer'):
                for key in ('materials', 'mesh', 'renderer', 'staticRenderer'):
                    node.pop(key, None)
            for child in node['children']:
                keep_particles(child)

        source = EffectSource(directory, self.read, pointer, errors)
        control = {'start': 0, 'duration': 30, 'clipIn': 0, 'speed': 1, 'existing': True, 'persistent': True}
        textures, meshes = {}, {}
        for index, go in self.particle_roots:
            try:
                tree = source.visit(go)
                keep_particles(tree)
                attach_effect(self.doc, self.data, directory, tree, index, 'idle', control,
                              texture_cache=textures, mesh_cache=meshes, entry=self.effects,
                              max_particles_per_emitter=48, namespace='idle_fx')
            except (FileNotFoundError, KeyError, ValueError) as error:
                errors.append({'effect': go.m_Name, 'reason': str(error)})
        self.effects['omitted'].extend(errors)


def entry(row):
    fid = 'f' + row['id']
    return {'id': fid, 'name': row['name'], 'category': row['category'], 'subCategory': row['subCategory'],
            'subCategoryLabel': SUBCATEGORIES.get(row['subCategory'], '摆件'), 'model': fid + '.glb', 'clip': 'idle',
            'duration': 1, 'yaw': math.pi * 0.75, 'sourceTimeline': row['icon']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=pathlib.Path)
    parser.add_argument('output', type=pathlib.Path)
    parser.add_argument('--only', nargs='+')
    args = parser.parse_args()
    with args.inventory.open(encoding='utf-8-sig') as stream:
        rows = [row for row in csv.DictReader(stream) if not args.only or row['id'] in args.only]
    models = args.output / 'models'
    models.mkdir(parents=True, exist_ok=True)
    bundles = CachedBundles()
    env = UnityPy.load()
    installed = []
    failed = []
    report = []
    with zipfile.ZipFile(SOURCE / 'packs/FullPatch_091.zip') as archive:
        for row in rows:
            try:
                prefab = env.load_file(archive.read(row['bundle']), name=row['bundle'])
                containers = [o.read() for f in prefab.files.values() for o in getattr(f, 'objects', {}).values()
                              if o.type.name == 'AssetBundle']
                root = next(v.asset.read() for c in containers for path, v in c.m_Container if path.lower() == row['prefab'].lower())
                exporter = PrefabExport(env, bundles)
                item = entry(row)
                exporter.export(root, row, models / item['model'])
                installed.append(item)
                report.append({'id': row['id'], 'meshes': len(exporter.doc['meshes']), 'textures': len(exporter.doc.get('images', [])),
                               'skins': len(exporter.doc.get('skins', [])), 'particleRoots': len(exporter.particle_roots),
                               'effects': exporter.effects})
            except Exception as error:
                failed.append({'id': row['id'], 'icon': row['icon'], 'error': f'{type(error).__name__}: {error}'})
            if (len(installed) + len(failed)) % 50 == 0:
                print(f'{len(installed)} converted, {len(failed)} pending', flush=True)
    (args.output / 'catalog.json').write_text(json.dumps(installed, ensure_ascii=False, indent=2), 'utf8')
    (args.output / 'import-report.json').write_text(json.dumps({'ready': report, 'pending': failed}, indent=2), 'utf8')
    print(f'{len(installed)} converted, {len(failed)} pending', flush=True)


if __name__ == '__main__':
    main()
