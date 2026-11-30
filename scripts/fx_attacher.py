"""Reusable official Unity ParticleSystem / FX attacher for both empty furniture
(Object_Idle / embedded prefab FX) and character interaction animations
(AniEvt_InstantiateFx / embedded m_IsActive FX).
"""
import copy, hashlib, io, json, math, pathlib, random
import numpy as np
from PIL import Image
from particle_emission import emission_times, burst_times, limit_births, bounded_constant_births
from glb import append_accessor, append_view
from static_fx_meshes import attach_static_particles
from fx_hierarchy import annotate, reparent
from nested_fx import window_control

R = pathlib.Path(__file__).resolve().parents[1]
W = R / '.assets'

SHADER_KINDS = {
    'FX_SHADER_Explosion_Smoke_Distortion_0': 'smokeDistortion',
    'FX_SHADER_Step_2side_0': 'stepTwoSide',
    'FX_SHADER_Explosion_Smoke_Blur_Flowmap_0': 'flowmap',
    'General Unlit Texture': 'unlit',
    'General Unlit VC-Texture': 'unlitVC',
    'FX_SHADER_AlphaBlend_Add_Double_Distort_Sp_1a': 'doubleSoft',
    'FX_SHADER_AlphaBlend_Add_Distort_Sp_0': 'distortSoft',
    'FX_SHADER_Explosion_Smoke_Blur_1a': 'cloudNoDepth',
    'FX_SHADER_Water_Distortion_0': 'water',
    'FX_SHADER_Water_Distortion_Blur_0': 'waterBlur',
    'FX_SHADER_Step_Distort_1a': 'step1',
    'FX_SHADER_Two_Step_Distort_0': 'twoStep',
    'FX_SHADER_AlphaBlend_Add': 'blend',
    'FX_SHADER_AlphaBlend_Add_Mask_0': 'mask',
    'FX_SHADER_AlphaBlend_Add_Distort_0': 'distort',
    'FX_SHADER_AlphaBlend_Add_Distort_1a': 'distort1',
    'FX_SHADER_Step_0': 'step',
    'FX_SHADER_Multiplicative_0': 'multiply',
    'FX_SHADER_Additive_0': 'add',
    'FX_SHADER_AlwaysView_Add': 'alwaysViewAdd',
    'FX_SHADER_Main_Add_Channel_Distort_1a': 'channel',
    'FX_SHADER_Main_Add_Channel_Distort_0': 'classic',
    'FX_SHADER_Matcap': 'matcap',
    'FX_SHADER_Matcap_0': 'matcapBlend',
    'FX_SHADER_AlphaBlend_Add_Double_Distort_1a': 'doubleDistort',
    'C-Weapon': 'unlit',
}

EXTRA_SHADERS = {
    'DSFX/FX_SHADER_AlphaBlend_0',
    'DSFX/FX_SHADER_Step_Distort_0',
    'DSFX/FX_SHADER_Explosion_Smoke_Blur_Sp_1a',
    'DSFX/FX_SHADER_Smoke_SmoothStep_0',
    'DSFX/FX_SHADER_Explosion_Smoke_Blur_0',
    'DSFX/FX_SHADER_Explosion_Smoke_0',
}

ALLOWED_MODULES = [
    'InitialModule', 'SizeModule', 'RotationModule', 'ColorModule', 'UVModule',
    'ColorBySpeedModule', 'RotationBySpeedModule',
    'VelocityModule', 'CustomDataModule', 'ShapeModule', 'ClampVelocityModule', 'SubModule',
]

_SHADER_PROPS_CACHE = {}


def _shader_props(shader_tail):
    if shader_tail not in _SHADER_PROPS_CACHE:
        p = W / 'carrier-shaders' / (shader_tail + '.json')
        if p.exists():
            _SHADER_PROPS_CACHE[shader_tail] = json.loads(p.read_text('utf8'))['m_PropInfo']['m_Props']
        else:
            _SHADER_PROPS_CACHE[shader_tail] = None
    return _SHADER_PROPS_CACHE[shader_tail]


def curve(c):
    d = {k: v for k, v in c.items() if k in ['minMaxState', 'scalar', 'minScalar']}
    for k in ['maxCurve', 'minCurve']:
        if c.get(k, {}).get('m_Curve'):
            d[k] = copy.deepcopy(c[k])
            for key in d[k]['m_Curve']:
                for slope in ['inSlope', 'outSlope']:
                    if slope in key and not math.isfinite(key[slope]):
                        key[slope] = None
    return d


def trim(value):
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, list):
        return [trim(v) for v in value]
    if not isinstance(value, dict):
        return value
    if 'minMaxState' in value and 'scalar' in value:
        return curve(value)
    return {k: trim(v) for k, v in value.items()}


def attach_effect(
    doc,
    binary,
    fxdir,
    effect_tree,
    parent_node,
    clip_name,
    control,
    material_templates=None,
    texture_cache=None,
    mesh_cache=None,
    entry=None,
    max_particles_per_emitter=64,
    namespace='action_fx',
):
    if material_templates is None:
        material_templates = {m['name']: copy.deepcopy(m) for m in doc.get('materials', []) if m.get('name')}
    if texture_cache is None:
        texture_cache = {}
    if mesh_cache is None:
        mesh_cache = {}
    if entry is None:
        entry = {'particles': 0, 'omitted': []}

    effect = copy.deepcopy(effect_tree)
    ctrl_dur = max(0.05, control['duration'] * control.get('speed', 1.0) + control.get('clipIn', 0.0))
    attach_static_particles(effect, ctrl_dur)
    if control.get('existing'):
        effect.update(position=[0, 0, 0], rotation=[0, 0, 0, 1], scale=[1, 1, 1], active=True)
    elif control.get('activate', True):
        # Unity's ControlPlayableAsset activates the instantiated prefab root
        # during the clip window (active=1) even when the prefab asset itself
        # was saved with m_IsActive=False (e.g. FX_my_event098_fancychair_Fan_Flare_01).
        effect['active'] = True

    sub_nodes = {}
    sub_targets = set()

    def registry(n):
        if n.get('particleId'):
            sub_nodes[n['particleId']] = n
        for sub in n.get('subEmitters', []):
            sub_targets.add(sub['target'])
        for child in n.get('children', []):
            registry(child)

    annotate(effect)
    registry(effect)
    # Ignore dangling sub-emitter targets rather than crashing the whole batch
    sub_targets = sub_targets & set(sub_nodes)

    def texture(t, alpha_from_red=False, white_rgb=False):
        decode_alpha = alpha_from_red and bool(t.get('srgb'))
        cache_key = (t['file'], tuple(t.get('wrap', [0, 0])), alpha_from_red, white_rgb, decode_alpha)
        if cache_key in texture_cache:
            return texture_cache[cache_key]
        raw = (fxdir / t['file']).read_bytes()
        if alpha_from_red or white_rgb:
            pixels = np.array(Image.open(io.BytesIO(raw)).convert('RGBA'))
            if alpha_from_red:
                if decode_alpha:
                    r = pixels[:, :, 0].astype(np.float32) / 255.0
                    r = np.where(r <= 0.04045, r / 12.92, ((r + 0.055) / 1.055) ** 2.4)
                    pixels[:, :, 3] = np.clip(np.round(r * 255.0), 0, 255).astype(np.uint8)
                else:
                    pixels[:, :, 3] = pixels[:, :, 0]
            if white_rgb:
                pixels[:, :, :3] = 255
            png = io.BytesIO()
            Image.fromarray(pixels).save(png, format='PNG')
            raw = png.getvalue()
        image = len(doc.setdefault('images', []))
        doc['images'].append({'bufferView': append_view(doc, binary, raw), 'mimeType': 'image/png'})
        sampler = len(doc.setdefault('samplers', []))
        wrap = lambda n: 10497 if n == 0 else 33648 if n == 2 else 33071
        doc['samplers'].append({'wrapS': wrap(t.get('wrap', [0, 0])[0]), 'wrapT': wrap(t.get('wrap', [0, 0])[1]), 'magFilter': 9729, 'minFilter': 9987})
        index = len(doc.setdefault('textures', []))
        doc['textures'].append({'source': image, 'sampler': sampler})
        texture_cache[cache_key] = index
        return index

    parent_is_head = doc['nodes'][parent_node].get('name', '') == 'Bip001 Head'
    BLUSH_NAMES = {'l', 'r', 'l (1)', 'r (1)', 'l back', 'r back', 'l back (1)', 'r back (1)', 'l_glow', 'r_glow', 'l_blush', 'r_blush'}

    def has_local_blush_descendant(node_dict):
        r = node_dict.get('renderer', {})
        if node_dict.get('particle') and r.get('m_RenderMode') == 0 and r.get('m_RenderAlignment') == 2:
            return True
        return any(has_local_blush_descendant(ch) for ch in node_dict.get('children', []))

    def visit(n, parent, ctrl, active=True, triggered=False, level=0, spawn=None, root_clock=None, head_rot_identity=True):
        root_clock = root_clock or ctrl
        if n.get('activationWindows'):
            for window in n['activationWindows']:
                scoped = window_control(ctrl, root_clock, window)
                if scoped is None:
                    continue
                clone = {**n, 'active': True}
                clone.pop('activationWindows')
                visit(clone, parent, scoped, active, triggered, level, spawn, root_clock, head_rot_identity)
            return
        if level > 8:
            return
        if n.get('particleId') in sub_targets and not triggered:
            return
        active = active and bool(n.get('active', True))
        index = len(doc['nodes'])
        x, y, z = n['position']
        qx, qy, qz, qw = n['rotation']
        # Prevent cheek blush local quads on Bip001 Head from clipping behind the 3D nose tip
        if parent_is_head and head_rot_identity and n['name'].strip().lower() in BLUSH_NAMES and has_local_blush_descendant(n):
            y += 0.011 if 'back' not in n['name'].lower() and 'glow' not in n['name'].lower() else 0.0095
        child_head_identity = head_rot_identity and abs(qx) < 0.01 and abs(qy) < 0.01 and abs(qz) < 0.01 and abs(abs(qw) - 1.0) < 0.01
        doc['nodes'].append({
            'name': f'{namespace}_{index}_{n["name"]}',
            'translation': [-x, y, z],
            'rotation': [qx, -qy, -qz, qw],
            'scale': n['scale'],
            'children': [],
        })
        if n.get('objectId'):
            doc['nodes'][index]['extras'] = {'BA_sourceObjectId': n['objectId']}
        doc['nodes'][parent].setdefault('children', []).append(index)
        if spawn:
            doc['nodes'][index].setdefault('extras', {})['BA_subEmitter'] = spawn

        p = n.get('particle')
        renderer = n.get('renderer', {})
        if active and p and p['EmissionModule']['enabled'] and renderer.get('m_RenderMode') in [0, 1, 2, 4] and (n.get('materials') or n.get('missing')):
            original_shader = n['materials'][0].get('shader') if n.get('materials') else None
            template = material_templates.get(n['materials'][0]['name']) if original_shader in ['MX/E-Standard', 'MX/C-Weapon'] else None
            if original_shader == 'Universal Render Pipeline/Particles/Unlit':
                original = n['materials'][0]
                flags = original['floats']
                main = next((t for t in original['textures'] if t['slot'] == '_BaseMap' and 'file' in t), None)
                if main and flags.get('_ColorMode', 0) == 0 and flags.get('_SrcBlend') == 5 and flags.get('_DstBlend') == 10 and not any(flags.get(k, 0) for k in ['_AlphaClip', '_DistortionEnabled', '_SoftParticlesEnabled', '_CameraFadingEnabled', '_FlipbookBlending']):
                    template = {
                        'pbrMetallicRoughness': {
                            'baseColorTexture': {'index': texture(main)},
                            'baseColorFactor': original['colors'].get('_BaseColor', [1, 1, 1, 1]),
                            'metallicFactor': 0,
                            'roughnessFactor': 1,
                        },
                        'alphaMode': 'BLEND',
                        'doubleSided': flags.get('_Cull', 2) == 0,
                        'extensions': {'KHR_materials_unlit': {}},
                        'extras': {'BA_surfaceAdaptation': 'original-urp-unlit-alpha'},
                    }
            if template is None and original_shader in ['MX/E-Standard', 'MX/E-Standard-FX']:
                original = n['materials'][0]
                main = next((t for t in original['textures'] if t['slot'] == '_MainTex' and 'file' in t), None)
                if main and not any(v for k, v in original['floats'].items() if ('Speed' in k or 'Distortion_Power' in k or k == '_Custom_Data_Offset_Use')):
                    template = {
                        'pbrMetallicRoughness': {
                            'baseColorTexture': {'index': texture(main)},
                            'baseColorFactor': original['colors'].get('_BaseColor', [1, 1, 1, 1]),
                            'metallicFactor': 0,
                            'roughnessFactor': 1,
                        },
                        'alphaMode': 'OPAQUE',
                        'doubleSided': original['floats'].get('_Cull', 2) == 0,
                        'extensions': {'KHR_materials_unlit': {}},
                        'extras': {'BA_surfaceAdaptation': 'original-diffuse'},
                    }

            reason = None
            trail = p.get('TrailModule', {})
            supported_trail = (
                trail.get('enabled') and trail.get('mode') == 0 and trail.get('worldSpace') and trail.get('ratio') == 1
                and not any(trail.get(k) for k in ['sizeAffectsWidth', 'sizeAffectsLifetime', 'inheritParticleColor'])
                and trail['lifetime']['minMaxState'] == 0 and p['moveWithTransform'] == 0
                and not p['ShapeModule']['enabled'] and not p['VelocityModule']['enabled']
                and p['InitialModule']['startSpeed']['minMaxState'] == 0 and p['InitialModule']['startSpeed']['scalar'] == 0
                and len(n.get('materials', [])) == 2 and n['materials'][1]['shader'] == 'DSFX/FX_SHADER_AlphaBlend_Add'
                and not n['materials'][1]['textures']
            )
            if supported_trail:
                initial = p['InitialModule']
                supported_trail = (
                    not p['looping'] and trail['minVertexDistance'] == 0
                    and all(v['minMaxState'] == 0 for v in [initial['startLifetime'], initial['gravityModifier'], p['startDelay']])
                    and initial['gravityModifier']['scalar'] == 0 and renderer.get('m_Enabled') is not False
                )

            shader_tail = n['materials'][0]['shader'].rsplit('/', 1)[-1] if n.get('materials') else ''
            if p['ShapeModule']['enabled'] and p['ShapeModule']['type'] not in [0, 2, 4, 5, 8, 10, 12, 16]:
                reason = 'unsupported emission shape'
            elif renderer.get('m_RenderAlignment') not in [0, 1, 2, 3, 4]:
                reason = 'unsupported particle alignment'
            elif renderer['m_RenderMode'] == 1 and renderer.get('m_CameraVelocityScale'):
                reason = 'unsupported camera-motion stretch'
            elif not n.get('materials'):
                reason = 'missing original material'
            elif any('missing' in t for t in n['materials'][0].get('textures', [])):
                reason = 'missing original texture'
            elif template is None and shader_tail not in SHADER_KINDS and n['materials'][0]['shader'] not in EXTRA_SHADERS:
                reason = 'unsupported original shader ' + n['materials'][0]['shader']
            elif template is None and (shader_tail in SHADER_KINDS or n['materials'][0]['shader'] in EXTRA_SHADERS) and n['materials'][0]['shader'] != 'DSFX/FX_SHADER_AlphaBlend_0' and n['materials'][0]['shader'] != 'DSFX/FX_SHADER_Step_Distort_0' and _shader_props(shader_tail) is None:
                reason = 'missing carrier-shader props ' + shader_tail
            elif p['EmissionModule']['rateOverTime']['minMaxState'] not in [0, 1, 3]:
                reason = 'unsupported random-curve continuous emission'
            elif p['ClampVelocityModule']['enabled'] and (p['ClampVelocityModule']['separateAxis'] or p['ClampVelocityModule']['inWorldSpace']):
                reason = 'unsupported velocity limit space'

            for mod, value in p.items():
                if isinstance(value, dict) and value.get('enabled') and mod.endswith('Module') and mod not in ALLOWED_MODULES + ['EmissionModule', 'ShapeModule'] and not (mod == 'TrailModule' and supported_trail):
                    reason = 'unsupported ' + mod
                    break

            if reason:
                entry['omitted'].append({'node': n['path'], 'reason': reason})
            else:
                original = n['materials'][0]
                tex = next((t for slot in ['_Texture', '_Tex_Main', '_MainTex', '_BaseMap', '_Tex_Mask'] for t in original['textures'] if t['slot'] == slot and 'file' in t), None)
                schedule = []
                shaped = p['ShapeModule']['enabled'] or bool(p['EmissionModule']['rateOverTime']['scalar']) or (p['EmissionModule']['rateOverTime']['minMaxState'] == 3 and bool(p['EmissionModule']['rateOverTime']['minScalar']))
                seed = int.from_bytes(hashlib.sha256((n['path'] + str(p.get('randomSeed') or ctrl.get('seed', 0))).encode()).digest()[:4], 'little')
                rng = random.Random(seed)
                persistent = bool(ctrl.get('persistent')) or (bool(ctrl.get('existing')) and not ctrl.get('restartOnActivation', False))
                source_length = max(0.01, float(p.get('lengthInSec', 1.0)))
                length_sec = source_length
                sim_speed = max(0.01, float(p.get('simulationSpeed', 1.0)))
                bursts = p['EmissionModule'].get('m_Bursts', [])
                lifetime = p['InitialModule']['startLifetime']
                periodic_burst = False
                rate_curve = p['EmissionModule']['rateOverTime']
                if persistent and p['looping'] and rate_curve['minMaxState'] == 0 and rate_curve['scalar'] == 0 and len(bursts) == 1:
                    burst = bursts[0]
                    interval = burst['repeatInterval']
                    if (burst['cycleCount'] == 0 and burst['time'] == 0 and interval > 0
                            and source_length / interval > 100000 and lifetime['minMaxState'] in (0, 3)):
                        # One repeat window contains the complete live set of a
                        # prewarmed emitter with an effectively infinite duration.
                        max_life = lifetime['scalar'] if lifetime['minMaxState'] == 0 else max(lifetime['scalar'], lifetime['minScalar'])
                        length_sec = interval * (math.ceil(max_life / interval) + 1)
                        shaped = True
                        periodic_burst = True
                first_generation = -1 if p.get('prewarm') else 0
                last_generation = max(1, math.ceil(((ctrl['duration'] * ctrl.get('speed', 1.0) + ctrl.get('clipIn', 0.0)) * sim_speed) / length_sec))
                if persistent and shaped and p['looping']:
                    lifetime = p['InitialModule']['startLifetime']
                    if lifetime['minMaxState'] in [0, 3]:
                        last_generation = max(1, math.ceil(max(lifetime['scalar'], lifetime['minScalar']) / length_sec) + 1)
                    else:
                        last_generation = min(last_generation, 3)
                last_generation = first_generation + 1 if periodic_burst else min(last_generation, 12)
                recycle_period = (last_generation - first_generation) * length_sec
                generations = range(first_generation, last_generation) if shaped and p['looping'] else [0]

                for generation in generations:
                    for burst in p['EmissionModule'].get('m_Bursts', []):
                        count = burst['countCurve']
                        if count['minMaxState'] not in [0, 3]:
                            entry['omitted'].append({'node': n['path'], 'reason': 'curved burst count'})
                            continue
                        for burst_time in burst_times(burst, length_sec):
                            if rng.random() > burst['probability']:
                                continue
                            total = round(rng.uniform(count['minScalar'], count['scalar'])) if count['minMaxState'] == 3 else round(count['scalar'])
                            for ordinal in range(min(max_particles_per_emitter, total)):
                                schedule.append((generation * length_sec + burst_time, ordinal, total, rng.getrandbits(32)))

                rate = p['EmissionModule']['rateOverTime']['scalar']
                if rate or p['EmissionModule']['rateOverTime']['minMaxState'] in [1, 3]:
                    end = (ctrl['duration'] * ctrl.get('speed', 1.0) + ctrl.get('clipIn', 0.0)) * sim_speed if p['looping'] else length_sec
                    if persistent and shaped and p['looping']:
                        end = last_generation * length_sec
                    begin = -length_sec if p.get('prewarm') else 0
                    init = p['InitialModule']
                    can_bound = (rate >= 100 and not schedule and not p.get('ringBufferMode', 0)
                                 and p['EmissionModule']['rateOverTime']['minMaxState'] == 0
                                 and init['startLifetime']['minMaxState'] == 0 and p['startDelay']['minMaxState'] == 0)
                    if can_bound:
                        births = bounded_constant_births(rate, begin, end, init['startLifetime']['scalar'],
                                                         init['maxNumParticles'], max_particles_per_emitter)
                    else:
                        births = emission_times(p['EmissionModule']['rateOverTime'], begin, end, length_sec, seed=seed)
                    for birth in births:
                        schedule.append((birth, 0, 1, rng.getrandbits(32)))

                if any(b['cycleCount'] == 0 for b in p['EmissionModule'].get('m_Bursts', [])):
                    if p.get('ringBufferMode', 0) == 2 and p['InitialModule']['maxNumParticles'] == 1:
                        schedule = schedule[:1]

                if not p.get('ringBufferMode', 0) and p['InitialModule']['startLifetime']['minMaxState'] in [0, 3]:
                    init_cap = p['InitialModule']
                    if (
                        init_cap['maxNumParticles'] > 1
                        and p['EmissionModule']['rateOverTime']['minMaxState'] == 0
                        and p['EmissionModule']['rateOverTime']['scalar'] >= 1000
                        and not any(p[m]['enabled'] for m in ['ShapeModule', 'VelocityModule', 'ColorModule', 'SizeModule', 'RotationModule'])
                        and init_cap['startSpeed']['minMaxState'] == 0 and init_cap['startSpeed']['scalar'] == 0
                        and init_cap['gravityModifier']['minMaxState'] == 0 and init_cap['gravityModifier']['scalar'] == 0
                        and all(init_cap[k]['minMaxState'] == 0 for k in ['startLifetime', 'startSize', 'startRotation', 'startColor'])
                        and (not p['UVModule']['enabled'] or p['UVModule']['frameOverTime']['minMaxState'] == 0)
                        and original['shader'] == 'DSFX/FX_SHADER_AlphaBlend_0' and original['colors'].get('_Color', [1, 1, 1, 1])[3] >= 0.99
                    ):
                        init_cap = {**init_cap, 'maxNumParticles': 1}
                    schedule = limit_births(schedule, init_cap, p['startDelay'])

                if len(schedule) > max_particles_per_emitter:
                    step = len(schedule) / max_particles_per_emitter
                    schedule = [schedule[int(i * step)] for i in range(max_particles_per_emitter)]

                for birth, ordinal, total, particle_seed in schedule:
                    mat = len(doc['materials'])
                    name = f'{namespace}_particle_{mat}'
                    spec = {
                        'clip': clip_name,
                        'control': {k: ctrl[k] for k in ('start', 'duration', 'clipIn', 'speed') if k in ctrl},
                        'particle': trim({k: p[k] for k in ALLOWED_MODULES if k in p}),
                        'sourceName': n['path'],
                        'simulationSpeed': sim_speed,
                        'simulationSpace': p.get('moveWithTransform', 0),
                        'renderer': {k: renderer.get(k, 0) for k in ['m_Enabled', 'm_RenderMode', 'm_RenderAlignment', 'm_SortingOrder', 'm_SortingFudge', 'm_LengthScale', 'm_VelocityScale', 'm_CameraVelocityScale', 'm_Flip', 'm_ApplyActiveColorSpace', 'm_VertexStreams', 'm_UseCustomVertexStreams']},
                        'emissionPeriod': source_length,
                        'initialTime': (birth % source_length) / source_length,
                        'persistent': persistent,
                        'delay': curve(p['startDelay']),
                        'burst': birth,
                        'seed': particle_seed,
                        'ordinal': ordinal,
                        'burstCount': total,
                        'loop': bool(p['looping']) and (persistent or not shaped),
                        'period': recycle_period if persistent and shaped and p['looping'] else length_sec,
                        'ringMode': p.get('ringBufferMode', 0),
                        'ringRange': p.get('ringBufferLoopRange', {'x': 0, 'y': 1}),
                        'material': trim({k: v for k, v in original.items() if k != 'textures'}),
                    }
                    if ctrl.get('propertyClock'):
                        spec['propertyClock'] = ctrl['propertyClock']
                    depth = bool(original['floats'].get('_ZWrite_Mode', original['floats'].get('_ZWrite', 0)))
                    mat_obj = {
                        'name': name,
                        'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0, 'roughnessFactor': 1},
                        'alphaMode': 'BLEND',
                        'doubleSided': True,
                        'extensions': {'KHR_materials_unlit': {}},
                        'extras': {'BA_maskedFx': True, 'BA_depthWrite': depth, 'BA_cafeParticle': spec},
                    }
                    if 'retractwindow_BG' in n['path'] and not depth:
                        mat_obj['extras']['BA_clipStencil'] = 7
                    if template is not None:
                        metadata = mat_obj['extras']
                        mat_obj = copy.deepcopy(template)
                        mat_obj['name'] = name
                        mat_obj.setdefault('extras', {}).update(metadata)
                        mat_obj['extras']['BA_depthWrite'] = template.get('alphaMode', 'OPAQUE') != 'BLEND'
                        spec['surfaceTint'] = original['colors'].get('_BaseColor', [1, 1, 1, 1]) if original_shader == 'Universal Render Pipeline/Particles/Unlit' else template.get('pbrMetallicRoughness', {}).get('baseColorFactor', [1, 1, 1, 1])
                        if original_shader == 'Universal Render Pipeline/Particles/Unlit':
                            mat_obj['pbrMetallicRoughness']['baseColorFactor'] = [max(0, min(1, v)) for v in spec['surfaceTint']]
                        spec['texture'] = {k: v for k, v in tex.items() if k not in ['file', 'missing']} if tex else None
                    elif tex:
                        alpha_from_red = not original['floats'].get('_RGBRGBA', 0) if 'Main_Add_Channel' not in original['shader'] else not original['floats'].get('_Main_Tex_Alpha_use', 0)
                        white_rgb = original['shader'] == 'DSFX/FX_SHADER_AlphaBlend_0' and bool(original['floats'].get('_Main_Texture_No', 0))
                        mat_obj['pbrMetallicRoughness']['baseColorTexture'] = {'index': texture(tex, alpha_from_red, white_rgb)}
                        spec['texture'] = {k: v for k, v in tex.items() if k not in ['file', 'missing']}

                    if original['shader'] == 'DSFX/FX_SHADER_Step_Distort_0':
                        water = {'kind': 'step', 'floats': original['floats'], 'color': original['colors']['_Color'], 'uvAddST': original['colors'].get('_UV_Add_TilingOffset', [0, 0, 0, 0])}
                        for slot, key in [('_Tex_Main', 'mainTexture'), ('_Tex_Mask', 'maskTexture'), ('_Tex_Distort', 'distortTexture')]:
                            t = next((t for t in original['textures'] if t['slot'] == slot and 'file' in t), None)
                            if not t:
                                continue
                            tex_entry = {'index': texture(t), 'st': t['scale'] + t['offset']}
                            if key in ('maskTexture', 'distortTexture') and t.get('srgb'):
                                tex_entry['srgb'] = True
                            water[key] = tex_entry
                        mat_obj['extras']['BA_waterFx'] = water

                    if shader_tail in SHADER_KINDS or original['shader'] in (
                        'DSFX/FX_SHADER_Explosion_Smoke_Blur_Sp_1a', 'DSFX/FX_SHADER_Smoke_SmoothStep_0',
                        'DSFX/FX_SHADER_Explosion_Smoke_Blur_0', 'DSFX/FX_SHADER_Explosion_Smoke_0',
                    ):
                        props = _shader_props(shader_tail)
                        if props is not None:
                            fx = {
                                'kind': SHADER_KINDS.get(shader_tail) or ('cloud' if 'Blur_Sp' in original['shader'] else 'puff' if 'Blur_0' in original['shader'] else 'pixel' if original['shader'].endswith('Explosion_Smoke_0') else 'smooth'),
                                'floats': dict(original['floats']),
                                'colors': dict(original['colors']),
                            }
                            declared = {prop['m_Name'] for prop in props}
                            fx['floats'] = {k: v for k, v in fx['floats'].items() if k in declared}
                            fx['colors'] = {k: v for k, v in fx['colors'].items() if k in declared}
                            for prop in props:
                                if prop['m_Type'] in [0, 1]:
                                    fx['colors'].setdefault(prop['m_Name'], [prop['m_DefValue[' + str(i) + ']'] for i in range(4)])
                                elif prop['m_Type'] in [2, 3]:
                                    fx['floats'].setdefault(prop['m_Name'], prop['m_DefValue[0]'])
                            SRGB_VISUAL_KINDS = {
                                'blend', 'add', 'alwaysViewAdd', 'mask', 'distort', 'distortSoft', 'distort1', 'channel',
                                'doubleSoft', 'doubleDistort', 'step', 'step1', 'unlit', 'unlitVC', 'multiply',
                            }
                            for slot, key in [
                                ('_Texture', 'mainTexture'), ('_MainTex', 'mainTexture'), ('_MainTexRGBA', 'mainTexture'),
                                ('_FX_TEX_FocusLine', 'mainTexture'), ('_TextureSample0', 'maskTexture'),
                                ('_FlowTexRGB', 'distortTexture'), ('_Tex_Main', 'mainTexture'), ('_Tex_MainRGB', 'mainTexture'),
                                ('_Tex_DistortRG', 'distortTexture'), ('_Main_TexRGBA', 'mainTexture'), ('_Tex_Mask', 'maskTexture'),
                                ('_Sub_Tex', 'maskTexture'), ('_Tex_Distort', 'distortTexture'), ('_Tex_RDistortGDissolve', 'dissolveTexture'),
                            ]:
                                t = next((t for t in original['textures'] if t['slot'] == slot and 'file' in t), None)
                                if t:
                                    tex_entry = {'index': texture(t), 'st': t['scale'] + t['offset']}
                                    if t.get('srgb') and ((key in ('mainTexture', 'maskTexture') and fx['kind'] in SRGB_VISUAL_KINDS) or (key == 'distortTexture' and fx['kind'] == 'channel')):
                                        tex_entry['srgb'] = True
                                    fx[key] = tex_entry
                            if fx['kind'] in ('matcap', 'matcapBlend'):
                                for slot, key in [('_Main_Tex', 'mainTexture'), ('_Matcap_Tex', 'maskTexture')]:
                                    t = next((t for t in original['textures'] if t['slot'] == slot and 'file' in t), None)
                                    if t:
                                        fx[key] = {'index': texture(t), 'st': t['scale'] + t['offset']}
                            mat_obj['extras']['BA_smokeFx'] = fx

                    doc['materials'].append(mat_obj)
                    mesh = n.get('mesh') if renderer['m_RenderMode'] == 4 else None
                    if mesh and renderer.get('m_RenderAlignment') == 2 and original['shader'] == 'DSFX/FX_SHADER_AlphaBlend_0':
                        mat_obj['doubleSided'] = original['floats'].get('_Cull_Mode', 2) == 0
                    if mesh:
                        mat_obj['extras']['BA_nativeMeshPivot'] = True
                        pivot = renderer.get('m_Pivot', {'x': 0, 'y': 0, 'z': 0})
                        extent = [max(v[i] for v in mesh['positions']) - min(v[i] for v in mesh['positions']) for i in range(3)]
                        positions = [[(v[i] + pivot['xyz'[i]] * extent[i] * (-1 if i == 2 else 1)) * (-1 if i == 0 else 1) for i in range(3)] for v in mesh['positions']]
                        uv = [[v[0], 1 - v[1]] for v in mesh['uv']] if mesh.get('uv') else [[0.0, 0.0]] * len(positions)
                        indices = [(v,) for sub in mesh['triangles'] for tri in sub for v in reversed(tri)]
                    else:
                        positions = [[.5, -.5, 0], [-.5, -.5, 0], [-.5, .5, 0], [.5, .5, 0]]
                        uv = [[0, 1], [1, 1], [1, 0], [0, 0]]
                        indices = [(i,) for i in [2, 1, 0, 3, 2, 0]]
                        pivot = renderer.get('m_Pivot', {'x': 0, 'y': 0, 'z': 0})
                        positions = [[v[0] - pivot['x'], v[1] + pivot['y'], v[2] + pivot['z']] for v in positions]

                    geometry_key = (n.get('particleId') or id(n), renderer['m_RenderMode'])
                    if geometry_key not in mesh_cache:
                        attrs = {
                            'POSITION': append_accessor(doc, binary, positions, 'VEC3'),
                            'TEXCOORD_0': append_accessor(doc, binary, uv, 'VEC2'),
                        }
                        if mesh and mesh.get('normals'):
                            attrs['NORMAL'] = append_accessor(doc, binary, [[-v[0], v[1], v[2]] for v in mesh['normals']], 'VEC3')
                        if mesh and mesh.get('uv2'):
                            attrs['TEXCOORD_1'] = append_accessor(doc, binary, [[v[0], 1 - v[1]] for v in mesh['uv2']], 'VEC2')
                        if mesh and mesh.get('colors'):
                            colors = mesh['colors']
                            if any(v > 1 for color in colors for v in color):
                                colors = [[v / 255 for v in color] for color in colors]
                            attrs['COLOR_0'] = append_accessor(doc, binary, colors, 'VEC4')
                        doc['accessors'][attrs['POSITION']].update(
                            min=[min(v[i] for v in positions) for i in range(3)],
                            max=[max(v[i] for v in positions) for i in range(3)],
                        )
                        mesh_cache[geometry_key] = (dict(attrs), append_accessor(doc, binary, indices, 'SCALAR', 5125))
                    attrs, index_accessor = mesh_cache[geometry_key]
                    mi = len(doc['meshes'])
                    doc['meshes'].append({'primitives': [{'attributes': dict(attrs), 'indices': index_accessor, 'material': mat}]})
                    ni = len(doc['nodes'])
                    doc['nodes'].append({'name': name, 'mesh': mi, 'extras': {'BA_cafeParticle': True}})
                    doc['nodes'][index]['children'].append(ni)
                    entry['particles'] += 1

                    if supported_trail:
                        tm = len(doc['materials'])
                        trail_material = copy.deepcopy(n['materials'][1])
                        doc['materials'].append({
                            'name': name + '_trail',
                            'pbrMetallicRoughness': {'baseColorFactor': [1, 1, 1, 1], 'metallicFactor': 0, 'roughnessFactor': 1},
                            'alphaMode': 'BLEND',
                            'doubleSided': True,
                            'extensions': {'KHR_materials_unlit': {}},
                            'extras': {'BA_maskedFx': True, 'BA_depthWrite': False, 'BA_cafeTrail': {'sourceParticle': name, 'spec': copy.deepcopy(spec), 'trail': trim(trail), 'material': trim(trail_material)}},
                        })
                        ti = len(doc['meshes'])
                        doc['meshes'].append({'primitives': [{'attributes': {'POSITION': append_accessor(doc, binary, [[0, 0, 0]] * 3, 'VEC3')}, 'indices': append_accessor(doc, binary, [[0], [1], [2]], 'SCALAR', 5125), 'material': tm}]})
                        tn = len(doc['nodes'])
                        doc['nodes'].append({'name': name + '_trail', 'mesh': ti, 'extras': {'BA_cafeTrail': True}})
                        doc['nodes'][index]['children'].append(tn)

                    for sub in n.get('subEmitters', []):
                        if sub['target'] not in sub_nodes:
                            continue
                        child_initial = sub_nodes[sub['target']]['particle']['InitialModule']
                        constant_initial = all(v.get('minMaxState') in ([0, 2, 4] if k == 'startColor' else [0, 3]) for k, v in child_initial.items() if isinstance(v, dict) and 'minMaxState' in v)
                        if sub['type'] not in [0, 2] or (sub['properties'] and (sub['type'] != 0 or not constant_initial)):
                            entry['omitted'].append({'node': n['path'], 'reason': 'unsupported sub-emitter'})
                            continue
                        if rng.random() > sub['probability']:
                            continue
                        child = copy.deepcopy(sub_nodes[sub['target']])
                        reparent(child, n)
                        child['active'] = True
                        visit(child, index, copy.deepcopy(ctrl), active, True, level + 1, {'parent': name, 'event': sub['type'], 'properties': sub['properties'] & 31}, root_clock, head_rot_identity=child_head_identity)

        for child in n.get('children', []):
            visit(child, index, ctrl, active, root_clock=root_clock, head_rot_identity=child_head_identity)

    visit(effect, parent_node, control)
    return entry
