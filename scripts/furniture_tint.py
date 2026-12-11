"""Use the declared MX/C-Simple tint, rather than an unused legacy _Color."""
from prop_materials import set_transparent_prop, source_shader_name

def adapt_simple_tint(original, material):
    shader = source_shader_name(original)
    props = original.m_SavedProperties
    color = dict(props.m_Colors).get('_Tint')
    tint = [getattr(color, k) for k in 'rgba'] if color is not None else None
    if shader in ('MX/C-General/Transparent', 'MX/C-Simple-Transparent'):
        set_transparent_prop(material, shader, dict(props.m_Floats).get('_Cull', 0), tint)
        if shader == 'MX/C-Simple-Transparent' and tint is not None:
            material['extras']['BA_sourceTint'] = tint
        return True
    if shader != 'MX/C-Simple' or tint is None:
        return False
    material['pbrMetallicRoughness']['baseColorFactor'] = [max(0, min(1, x)) for x in tint]
    material.setdefault('extras', {}).update(BA_sourceShader=shader, BA_sourceColorProperty='_Tint', BA_sourceTint=tint)
    return True
