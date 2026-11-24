"""Read original Unity effect hierarchies, particles and source textures."""
import hashlib

from UnityPy.helpers.MeshHelper import MeshHandler


class EffectSource:
    def __init__(self, directory, read, pointer, errors):
        self.dest = directory
        self.read = read
        self.pointer = pointer
        self.errors = errors
        self.dest.mkdir(parents=True, exist_ok=True)

    def material(self, m):
        try:
            source_shader = self.read(m.m_Shader)
        except (FileNotFoundError, KeyError) as error:
            raise FileNotFoundError(f'{m.m_Name} shader: {error}') from error
        shader = source_shader.m_ParsedForm
        v = {
            'name': m.m_Name,
            'shader': shader.m_Name,
            'queue': m.m_CustomRenderQueue,
            'floats': dict(m.m_SavedProperties.m_Floats),
            'colors': {k: [x.r, x.g, x.b, x.a] for k, x in m.m_SavedProperties.m_Colors},
            'textures': [],
        }
        for k, tex in m.m_SavedProperties.m_TexEnvs:
            if not tex.m_Texture.m_PathID:
                continue
            try:
                texture = self.read(tex.m_Texture)
            except (FileNotFoundError, KeyError) as error:
                self.errors.append({'material': m.m_Name, 'slot': k, 'reason': str(error)})
                v['textures'].append({'slot': k, 'missing': str(error)})
                continue
            if not hasattr(texture, 'image'):
                continue
            name = hashlib.sha256((texture.object_reader.assets_file.name + str(texture.object_reader.path_id)).encode()).hexdigest()[:16] + '.png'
            out_png = self.dest / name
            if not out_png.exists():
                texture.image.save(out_png)
            v['textures'].append({
                'slot': k,
                'file': name,
                'name': texture.m_Name,
                'srgb': bool(getattr(texture, 'm_ColorSpace', 0) == 1),
                'scale': [tex.m_Scale.x, tex.m_Scale.y],
                'offset': [tex.m_Offset.x, tex.m_Offset.y],
                'wrap': [texture.m_TextureSettings.m_WrapU, texture.m_TextureSettings.m_WrapV],
            })
        return v


    def visit(self, go, path=''):
        row = {
            'name': go.m_Name,
            'path': path + '/' + go.m_Name,
            'objectId': go.object_reader.assets_file.name + ':' + str(go.object_reader.path_id),
            'active': go.m_IsActive,
        }
        parts = {c.component.deref().type.name: c.component.deref() for c in go.m_Component}
        row['components'] = list(parts)
        t = parts['Transform'].read()
        for key, value, axes in [('position', t.m_LocalPosition, 'xyz'), ('rotation', t.m_LocalRotation, 'xyzw'), ('scale', t.m_LocalScale, 'xyz')]:
            row[key] = [getattr(value, k) for k in axes]
        if 'ParticleSystem' in parts:
            ps = parts['ParticleSystem']
            row['particle'] = ps.read_typetree()
            row['particleId'] = ps.assets_file.name + ':' + str(ps.path_id)
            for comp in go.m_Component:
                cref = comp.component.deref()
                if cref.type.name != 'MonoBehaviour':
                    continue
                try:
                    mb = cref.read_typetree()
                except Exception:
                    continue
                if mb.get('mixStartColor') and isinstance(mb.get('startColorInfo'), dict):
                    info = mb['startColorInfo']
                    sc = row['particle'].setdefault('InitialModule', {}).setdefault('startColor', {})
                    sc['minMaxState'] = info.get('m_Mode', sc.get('minMaxState', 0))
                    if 'm_ColorMax' in info:
                        sc['maxColor'] = info['m_ColorMax']
                    if 'm_ColorMin' in info:
                        sc['minColor'] = info['m_ColorMin']
                    if 'm_GradientMax' in info:
                        sc['maxGradient'] = info['m_GradientMax']
                    if 'm_GradientMin' in info:
                        sc['minGradient'] = info['m_GradientMin']
                if mb.get('mixColorOverLifetime') and isinstance(mb.get('lifetimeInfo'), dict):
                    info = mb['lifetimeInfo']
                    cm = row['particle'].setdefault('ColorModule', {})
                    cm['enabled'] = True
                    gr = cm.setdefault('gradient', {})
                    gr['minMaxState'] = info.get('m_Mode', gr.get('minMaxState', 1))
                    if 'm_ColorMax' in info:
                        gr['maxColor'] = info['m_ColorMax']
                    if 'm_ColorMin' in info:
                        gr['minColor'] = info['m_ColorMin']
                    if 'm_GradientMax' in info:
                        gr['maxGradient'] = info['m_GradientMax']
                    if 'm_GradientMin' in info:
                        gr['minGradient'] = info['m_GradientMin']
            sub = row['particle'].get('SubModule', {})
            if sub.get('enabled'):
                row['subEmitters'] = []
                for emitter in sub['subEmitters']:
                    if not emitter['emitter']['m_PathID']:
                        continue
                    target = self.pointer(ps, emitter['emitter'])
                    row['subEmitters'].append({
                        'target': target.assets_file.name + ':' + str(target.path_id),
                        'type': emitter['type'],
                        'properties': emitter['properties'],
                        'probability': emitter['emitProbability'],
                    })
        renderer_kind = 'ParticleSystemRenderer' if 'ParticleSystemRenderer' in parts else 'MeshRenderer' if 'MeshRenderer' in parts and 'MeshFilter' in parts else None
        if renderer_kind:
            r = parts[renderer_kind].read()
            row['renderer'] = parts[renderer_kind].read_typetree()
            row['materials'] = []
            mesh_ptr = r.m_Mesh if renderer_kind == 'ParticleSystemRenderer' else parts['MeshFilter'].read().m_Mesh
            if renderer_kind == 'MeshRenderer':
                row['staticRenderer'] = True
            if mesh_ptr.m_PathID:
                try:
                    mesh = self.read(mesh_ptr)
                    h = MeshHandler(mesh)
                    h.process()
                    row['mesh'] = {
                        'name': mesh.m_Name,
                        'positions': h.m_Vertices,
                        'uv': h.m_UV0,
                        'uv2': h.m_UV1,
                        'colors': h.m_Colors,
                        'triangles': h.get_triangles(),
                    }
                    if h.m_Normals:
                        row['mesh']['normals'] = h.m_Normals
                except (FileNotFoundError, KeyError) as error:
                    row.setdefault('missing', []).append(str(error))
                    self.errors.append({'effect': row['path'], 'reason': str(error)})
            for ptr in r.m_Materials:
                if not ptr.m_PathID:
                    continue
                try:
                    row['materials'].append(self.material(self.read(ptr)))
                except (FileNotFoundError, KeyError) as error:
                    row.setdefault('missing', []).append(str(error))
                    self.errors.append({'effect': row['path'], 'reason': str(error)})
        row['children'] = [self.visit(self.read(self.read(c).m_GameObject), row['path']) for c in t.m_Children]
        return row
