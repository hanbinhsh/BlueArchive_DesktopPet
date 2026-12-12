"""Translate the draw state of selected props with verified source materials."""

# Serialized JP shader references, usable when an incremental export loaded
# the material bundle without also loading the shared shader bundle.
TRANSPARENT_PROP_SHADERS = {
    ('cab-38d7f184c16228480d78cd7ea10cae27', -312890765942551451): 'MX/C-General/Transparent',
    ('cab-38d7f184c16228480d78cd7ea10cae27', 5280280719002934475): 'MX/C-Simple-Transparent',
}

def source_shader_name(original):
    shader = original.m_Shader
    if getattr(shader, 'm_PathID', None) == 0:
        return ''
    try:
        return shader.read().m_ParsedForm.m_Name
    except FileNotFoundError:
        archive = original.object_reader.assets_file
        cab = archive.externals[shader.m_FileID - 1].path.split('/')[-1] if shader.m_FileID else archive.name
        return TRANSPARENT_PROP_SHADERS.get((cab.lower(), shader.m_PathID), '')

def set_transparent_prop(material, shader, cull, tint=None):
    # These passes alpha-blend the atlas even on assets with opaque legacy
    # _SrcBlend / _DstBlend properties (e.g. swimsuit Hoshino's rifle case).
    material['alphaMode'] = 'BLEND'
    material.pop('alphaCutoff', None)
    material['doubleSided'] = cull == 0
    extras = material.setdefault('extras', {})
    extras.update(BA_sourceShader=shader, BA_depthWrite=False)
    if cull == 1:
        extras['BA_cullFront'] = True
    else:
        extras.pop('BA_cullFront', None)
    if shader == 'MX/C-Simple-Transparent' and tint is not None:
        material['pbrMetallicRoughness']['baseColorFactor'] = [max(0, min(1, v)) for v in tint]
        extras['BA_sourceColorProperty'] = '_Tint'


def adapt_prop_material(material):
    extras = material.get('extras') or {}
    smoke = extras.get('BA_smokeFx')
    particle = extras.get('BA_cafeParticle')
    if (smoke and smoke.get('kind') == 'step' and 'maskTexture' in smoke
            and particle and (particle.get('texture') or {}).get('name', '').startswith('FX_TEX_CH0347_Sandart')):
        # Source Sandart step masks have Unity m_ColorSpace = 1 (sRGB); Unity's
        # authored CustomData threshold curve expects hardware sRGB->linear
        # decoding when comparing mask.r against threshold.
        smoke['maskTexture']['srgb'] = True
        return
    name = material['name']
    factors = material['pbrMetallicRoughness']
    if name == 'CH0280_Hair_Alpha':
        material['alphaMode'] = 'BLEND'
        material.setdefault('extras', {})['BA_sourceShader'] = 'MX/C-Hair-Transparent'
        return
    elif name == 'CH0100_Table_02':
        # The glass samples an opaque patch of the shared tray atlas. Keep
        # the opaque liquid submesh, but approximate the glass shader's
        # transparency independently of the atlas alpha.
        factors['baseColorFactor'] = [0.9386792, 0.9924694, 1, 0.30]
    elif name == 'CH0123_Alpha':
        factors['baseColorFactor'] = [1, 1, 1, 0.227451]
    elif name == 'CH0123_Alpha2':
        factors['baseColorFactor'] = [0.7729619, 0.8490566, 0.8112414, 0.3607843]
    elif name == 'my_seahouse_01_tableitems _a':
        # ENV_ALPHA_MODE uses the source tint alpha. A 0.5 cutoff applied
        # after the 0.357 multiplier discards the entire cup wall.
        factors['baseColorFactor'] = [1, 1, 1, 0.35686275]
    elif name == 'my_seahouse_01_tableitems':
        # The opaque slot uses this atlas's RGB without its data alpha.
        material['alphaMode'] = 'OPAQUE'
        material.pop('alphaCutoff', None)
        return
    elif name == 'CH0203_Body':
        # Maid Yuzu crouches inside her floor-resting cardboard box in Cafe_Idle /
        # Cafe_Reaction, sinking 9 cm below the cafe floor plane (Y=0). Without a
        # cafe floor, her legs, skirt and hands poke out the closed box bottom.
        # Clip below the closed bottom flaps when the box rests on the floor.
        material.setdefault('extras', {})['BA_liquidReceiver'] = {
            'node': 'bone_root',
            'normal': [0, 0, 1],
            'constant': -0.015,
            'gate': {'node': 'bone_box_b_01', 'maxHeight': 0.025, 'fallbackConstant': 0.01},
        }
        return
    elif name not in {'my_hotsprings_woodenbathtub 1', 'my_event094_sandbath_alpha'}:
        return

    material['alphaMode'] = 'BLEND'
    material['doubleSided'] = False
    material.pop('alphaCutoff', None)
    material.setdefault('extras', {})['BA_depthWrite'] = False
