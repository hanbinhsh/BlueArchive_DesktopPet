"""Export Field833 Zone01 (Hina's Pajama Bedroom) stage GLB and empty Bed/Windowsofa GLBs.

Outputs:
  - furniture/models/field_833_zone01_stage.glb
  - furniture/models/field_833_zone01_bed.glb
  - furniture/models/field_833_zone01_windowsofa.glb
  - Prints exact centered coordinates & collider obstacles for src/field-stages.ts / src/cafe-presets.json
"""
import copy
import glob
import io
import json
import math
import pathlib
import struct
import sys
import numpy as np
from PIL import Image
import texture2ddecoder
import UnityPy

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from glb import load, save

# Exact bedroom floor center in Unity world space (from Cube_16 floor collider)
ORIGIN_X = 1.90
ORIGIN_Y = 0.0
ORIGIN_Z = 12.05

SKIP_OBJECTS = {
    'Fade', 'Fade_1', 'Plane',
    'Prop_Field_833_Zone01_Bed', 'Prop_Field_833_Zone01_Bed_OL',
    'Prop_Field_833_Zone01_Windowsofa', 'Prop_Field_833_Zone01_Windowsofa_OL',
    'Main Camera',
}

# Official Unity Layer 9 mirror-only wall: hidden from main scene camera, visible only in mirror reflections.
MIRROR_ONLY_OBJECTS = {
    'ield_833_zone01_wall_01',
}


def quat_mul(q1, q2):
    x1, y1, z1, w1 = q1
    x2, y2, z2, w2 = q2
    return (
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2,
    )


def quat_to_mat3(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=np.float64)


def world_matrix(tr):
    chain = []
    cur = tr
    while True:
        chain.append(cur)
        if cur.m_Father.path_id == 0:
            break
        cur = cur.m_Father.read()
    m = np.eye(4, dtype=np.float64)
    for t in reversed(chain):
        lp = np.array([t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z], dtype=np.float64)
        lr = (t.m_LocalRotation.x, t.m_LocalRotation.y, t.m_LocalRotation.z, t.m_LocalRotation.w)
        ls = np.array([t.m_LocalScale.x, t.m_LocalScale.y, t.m_LocalScale.z], dtype=np.float64)
        lm = np.eye(4, dtype=np.float64)
        lm[:3, :3] = quat_to_mat3(lr) * ls[None, :]
        lm[:3, 3] = lp
        m = m @ lm
    return m


from UnityPy.export.MeshExporter import MeshHandler

def decode_mesh(mesh_obj):
    """Extract positions (N,3), normals (N,3), uv0 (N,2), uv1 (N,2) or None, and list of submesh index arrays using UnityPy MeshHandler."""
    m = mesh_obj.read()
    mh = MeshHandler(m)
    mh.process()
    if not mh.m_Vertices:
        return None, None, None, None, []
    raw_pos = np.array(mh.m_Vertices, dtype=np.float32)
    pos = raw_pos.reshape(-1, 3) if raw_pos.ndim == 1 else raw_pos[:, :3]
    vcount = len(pos)
    def to_vec(seq, dims):
        if not seq:
            return None
        a = np.array(seq, dtype=np.float32)
        if a.size == 0 or a.size % vcount != 0:
            return None
        c = a.size // vcount
        if c < dims:
            return None
        return a.reshape(vcount, c)[:, :dims]
    nrm = to_vec(mh.m_Normals, 3)
    uv0 = to_vec(mh.m_UV0, 2)
    uv1 = to_vec(mh.m_UV1, 2)
    # Submesh triangles directly from MeshHandler (preserves exact Unity submesh indexing)
    submeshes = []
    for sm_tris in mh.get_triangles():
        if sm_tris:
            submeshes.append(np.array(sm_tris, dtype=np.uint32).reshape(-1))
        else:
            submeshes.append(np.empty(0, dtype=np.uint32))
    return pos, nrm, uv0, uv1, submeshes


def build_stage_glb():
    bundles = [
        *glob.glob('.assets/selected/field-scenes-artlevel-field833-_mxload-scenes-*.bundle'),
        *glob.glob('.assets/selected/assets-_mx-field-scenes-_mxdependency-*-2025-07-02_*.bundle'),
        *glob.glob('.assets/selected/assets-_mx-field-cafe-_mxdependency-*-2025-07-02_*.bundle'),
        *glob.glob('.assets/selected/assets-_mx-characters-ch0217-_mxdependency-textures-*.bundle'),
    ]
    env = UnityPy.load(*bundles)
    sf1 = next(
        sf for bf in env.files.values()
        for fn, sf in getattr(bf, 'files', {}).items()
        if '1e7835f5656799735f852d495f091eab' in fn and not fn.endswith('.sharedAssets')
    )
    by_pid = {o.path_id: o for o in env.objects}

    # Decode official 1024x1024 BC6H HDR bedroom lightmap (warm bedside lamp + window moonlight + baked shadows)
    lm_pil = None
    for o in sf1.objects.values():
        if o.type.name == 'LightmapSettings':
            tt = o.read_typetree()
            lms = tt.get('m_Lightmaps', [])
            if lms and lms[0]['m_Lightmap']['m_PathID'] in by_pid:
                lm_tex = by_pid[lms[0]['m_Lightmap']['m_PathID']].read()
                try:
                    raw = lm_tex.get_image_data()
                    if int(lm_tex.m_TextureFormat) == 24 and raw:
                        dec = texture2ddecoder.decode_bc6(raw, lm_tex.m_Width, lm_tex.m_Height)
                        bgra = np.frombuffer(dec, dtype=np.uint8).reshape(lm_tex.m_Height, lm_tex.m_Width, 4)
                        # Unity bottom-up -> PNG top-down, BGRA -> RGB linear [0..1]
                        lin = bgra[::-1, :, [2, 1, 0]].astype(np.float32) / 255.0
                        # Cozy bedroom ambient lift so shadows stay soft & warm, then encode to sRGB for Three.js SRGBColorSpace lightMap
                        lin_lifted = np.clip(0.30 + 0.85 * lin, 0.30, 1.0)
                        srgb = np.clip(np.power(lin_lifted, 1.0 / 2.2) * 255.0, 0, 255).astype(np.uint8)
                        lm_pil = Image.fromarray(srgb, 'RGB')
                        print(f'Decoded BC6H Lightmap: {lm_tex.m_Name} {lm_pil.size}, lin mean={lin.mean(axis=(0,1)).round(3).tolist()}')
                    else:
                        lm_pil = lm_tex.image.convert('RGB')
                        print(f'Loaded Lightmap: {lm_tex.m_Name} {lm_pil.size}')
                except Exception as e:
                    print(f'Skipping lightmap {lm_tex.m_Name} (format {lm_tex.m_TextureFormat}): {e}')

    # Build glTF doc + bin
    bin_buf = bytearray()
    buffer_views = []
    accessors = []
    images = []
    textures = []
    samplers = [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}]
    materials = []
    meshes = []
    nodes = []

    def add_bytes(data: bytes, target=None):
        while len(bin_buf) % 4:
            bin_buf.append(0)
        off = len(bin_buf)
        bin_buf.extend(data)
        bv = {'buffer': 0, 'byteOffset': off, 'byteLength': len(data)}
        if target is not None:
            bv['target'] = target
        idx = len(buffer_views)
        buffer_views.append(bv)
        return idx

    def add_accessor(arr: np.ndarray, comp_type: int, acc_type: str, target=None, include_minmax=False):
        bv = add_bytes(arr.tobytes(), target)
        acc = {'bufferView': bv, 'componentType': comp_type, 'count': len(arr), 'type': acc_type}
        if include_minmax and len(arr):
            acc['min'] = arr.min(axis=0).astype(float).tolist()
            acc['max'] = arr.max(axis=0).astype(float).tolist()
        idx = len(accessors)
        accessors.append(acc)
        return idx

    tex_cache = {}
    def add_texture_from_unity(tex_obj):
        pid = tex_obj.object_reader.path_id
        if pid in tex_cache:
            return tex_cache[pid]
        img = tex_obj.image.convert('RGBA')
        bio = io.BytesIO()
        img.save(bio, format='PNG', optimize=True)
        bv = add_bytes(bio.getvalue())
        img_idx = len(images)
        images.append({'bufferView': bv, 'mimeType': 'image/png', 'name': tex_obj.m_Name})
        tex_idx = len(textures)
        textures.append({'sampler': 0, 'source': img_idx, 'name': tex_obj.m_Name})
        tex_cache[pid] = tex_idx
        print(f'  Packed texture {tex_obj.m_Name}: {img.size} ({len(bio.getvalue())/1024:.1f} KB)')
        return tex_idx

    lm_tex_idx = None
    if lm_pil is not None:
        bio = io.BytesIO()
        lm_pil.save(bio, format='PNG', optimize=True)
        bv = add_bytes(bio.getvalue())
        img_idx = len(images)
        images.append({'bufferView': bv, 'mimeType': 'image/png', 'name': 'Lightmap-0_comp_light'})
        lm_tex_idx = len(textures)
        textures.append({'sampler': 0, 'source': img_idx, 'name': 'Lightmap-0_comp_light'})
        print(f'  Packed lightmap texture Lightmap-0_comp_light: {lm_pil.size} ({len(bio.getvalue())/1024:.1f} KB)')

    mat_cache = {}
    def get_material(mat_pptr, obj_name, has_lightmap=False):
        if not mat_pptr.path_id:
            return None
        is_mirror = (obj_name == 'Mirror_RT')
        is_mirror_sheen = (obj_name == 'light')
        is_mirror_only = (obj_name in MIRROR_ONLY_OBJECTS)
        key = (mat_pptr.path_id, is_mirror, is_mirror_sheen, is_mirror_only, has_lightmap)
        if key in mat_cache:
            return mat_cache[key]
        mo = mat_pptr.deref()
        tt = mo.read_typetree()
        mname = tt.get('m_Name', 'mat')
        sp = tt.get('m_SavedProperties', {})
        tex_map = {k: v['m_Texture']['m_PathID'] for k, v in sp.get('m_TexEnvs', []) if v['m_Texture']['m_PathID']}
        col_map = {k: [v['r'], v['g'], v['b'], v['a']] for k, v in sp.get('m_Colors', [])}
        flt_map = {k: v for k, v in sp.get('m_Floats', [])}

        tex_idx = None
        if not is_mirror and 'Mirror' not in mname and not mname.endswith('_OL'):
            for tk in ('_MainTex', '_BaseMap', '_Texture'):
                pid = tex_map.get(tk)
                if pid and pid in by_pid:
                    try:
                        tex_idx = add_texture_from_unity(by_pid[pid].read())
                    except Exception:
                        tex_idx = None
                    break

        base_col = [1.0, 1.0, 1.0, 1.0]
        extras = {}
        alpha_mode = 'OPAQUE'
        double_sided = False

        if mname.endswith('_OL'):
            # Official pre-baked outline hull meshes (dark warm charcoal outline)
            c = col_map.get('_OutlineTint', col_map.get('_Color', [0.22, 0.20, 0.22, 1.0]))
            base_col = [min(1.0, c[0]), min(1.0, c[1]), min(1.0, c[2]), 1.0]
            tex_idx = None
            extras['BA_fieldOutline'] = True
        elif is_mirror or 'Mirror' in mname:
            # Soft reflective bedroom vanity mirror surface (+X normal facing into the room)
            base_col = [0.84, 0.88, 0.94, 1.0]
            tex_idx = None
            extras['BA_mirrorSurface'] = {
                'normal': [1.0, 0.0, 0.0],
                'reflectivity': 0.88,
                'tint': [0.80, 0.85, 0.92],
            }
        elif is_mirror_sheen:
            # Official FX_MAT_Wind_Traill_01 / FX_TEX_Light_07 additive anime glass reflection sheen over Mirror_RT
            base_col = [1.0, 1.0, 1.0, 0.30]
            alpha_mode = 'BLEND'
            double_sided = False
            extras['BA_additive'] = True
            extras['BA_depthWrite'] = False
            extras['BA_fieldEmissive'] = True
            extras['BA_renderOrder'] = 5
        elif is_mirror_only:
            # Unity Layer 9 mirror-only opposite bedroom wall: invisible to main camera, reflected by Mirror_RT
            double_sided = True
            extras['BA_mirrorOnly'] = True
        elif 'light' in mname:
            # Warm bedside lamp bulb glow (HDR _Color=[36.8, 22.6, 12.7]) - exempt from lightmap/toon darkening
            base_col = [1.0, 0.94, 0.76, 1.0]
            double_sided = True
            extras['BA_fieldEmissive'] = True
        elif 'alpha_01' in mname:
            # Glowing translucent glass bedside lampshade (_Color=[5.99, 5.99, 5.99, 0.149])
            base_col = [1.0, 0.96, 0.86, 0.24]
            alpha_mode = 'BLEND'
            double_sided = True
            extras['BA_depthWrite'] = False
            extras['BA_fieldEmissive'] = True
        elif 'alpha' in mname or (flt_map.get('_SrcBlend', 1.0) == 5.0 and flt_map.get('_DstBlend', 0.0) == 10.0):
            alpha_mode = 'BLEND'
            double_sided = True
            extras['BA_depthWrite'] = False
            if has_lightmap and lm_tex_idx is not None:
                extras['BA_fieldLightmap'] = {'texture': lm_tex_idx, 'intensity': 1.0}
        elif 'temp' in mname:
            c = col_map.get('_Color', [0.75, 0.75, 0.75, 1.0])
            base_col = [min(1.0, c[0]), min(1.0, c[1]), min(1.0, c[2]), 1.0]
            double_sided = False
        elif 'bg' in mname:
            double_sided = False
            extras['BA_fieldBackdrop'] = True
        else:
            # Main bedroom surfaces: single-sided respects official Unity cutaway normals + per-pixel baked lightmap
            double_sided = False
            if has_lightmap and lm_tex_idx is not None:
                extras['BA_fieldLightmap'] = {'texture': lm_tex_idx, 'intensity': 1.0}

        pbr = {
            'baseColorFactor': [round(float(x), 4) for x in base_col],
            'metallicFactor': 0.0,
            'roughnessFactor': 1.0,
        }
        if tex_idx is not None:
            pbr['baseColorTexture'] = {'index': tex_idx}

        mat = {
            'name': f'{mname}__mirrorOnly' if is_mirror_only else (f'{mname}__sheen' if is_mirror_sheen else (f'{mname}__lm' if (has_lightmap and 'BA_fieldLightmap' in extras) else mname)),
            'pbrMetallicRoughness': pbr,
            'extensions': {'KHR_materials_unlit': {}},
            'alphaMode': alpha_mode,
            'doubleSided': double_sided,
        }
        if extras:
            mat['extras'] = extras
        midx = len(materials)
        materials.append(mat)
        mat_cache[key] = midx
        return midx

    # Cache decoded Unity meshes
    mesh_decode_cache = {}
    root_children = []
    exported_count = 0
    total_tris = 0
    overall_min = np.array([1e9, 1e9, 1e9])
    overall_max = np.array([-1e9, -1e9, -1e9])

    for o in sf1.objects.values():
        if o.type.name != 'GameObject':
            continue
        go = o.read()
        if not go.m_IsActive or go.m_Name in SKIP_OBJECTS:
            continue
        comps = {c.component.deref().type.name: c.component for c in go.m_Component}
        if 'MeshFilter' not in comps or 'MeshRenderer' not in comps:
            continue
        mf = comps['MeshFilter'].read()
        mr = comps['MeshRenderer'].read()
        if not mr.m_Enabled or not mf.m_Mesh.path_id:
            continue
        try:
            mesh_obj = mf.m_Mesh.deref()
        except Exception:
            continue
        mpid = mesh_obj.path_id
        if mpid not in mesh_decode_cache:
            mesh_decode_cache[mpid] = decode_mesh(mesh_obj)
        pos, nrm, uv0, uv1, submeshes = mesh_decode_cache[mpid]
        if pos is None:
            continue

        tr = comps['Transform'].read()
        sb = getattr(mr, 'm_StaticBatchInfo', None)
        is_batched = bool(sb and sb.subMeshCount > 0)
        wm = np.eye(4, dtype=np.float64) if is_batched else world_matrix(tr)
        if is_batched:
            sub_indices = list(range(sb.firstSubMesh, sb.firstSubMesh + sb.subMeshCount))
        else:
            sub_indices = list(range(len(submeshes)))

        # Per-pixel lightmap UV1 for baked bedroom lighting (warm bedside lamp + window moonlight + AO)
        lm_idx = getattr(mr, 'm_LightmapIndex', 65535)
        lm_st = getattr(mr, 'm_LightmapTilingOffset', None)
        use_lm = (lm_tex_idx is not None and lm_idx == 0 and uv1 is not None and lm_st is not None and not go.m_Name.endswith('_OL'))

        prims = []
        for mat_slot, sm_i in enumerate(sub_indices):
            if sm_i >= len(submeshes) or mat_slot >= len(mr.m_Materials):
                continue
            raw_idx = submeshes[sm_i]
            if len(raw_idx) < 3:
                continue
            try:
                midx = get_material(mr.m_Materials[mat_slot], go.m_Name, has_lightmap=use_lm)
            except Exception as e:
                print(f'  Skip material on {go.m_Name}: {e}')
                continue
            if midx is None:
                continue

            # Compact vertices used by this submesh
            uniq, inv = np.unique(raw_idx, return_inverse=True)
            p_u = pos[uniq].astype(np.float64)
            # Apply world matrix (Unity space)
            p_h = np.hstack([p_u, np.ones((len(p_u), 1))])
            p_w = (p_h @ wm.T)[:, :3]
            # Convert Unity -> centered glTF -> rotate +180° Y so BOTH solid bedroom walls sit at -X (bed/desk) and -Z (window/windowsofa),
            # opening cleanly toward Cafe's default (+X, +Y, +Z) camera!
            # Step 1 (Unity -> glTF): gx0 = -(ux - OX), gz0 = uz - OZ
            # Step 2 (rotateY 180°):  gx = -gx0 = ux - OX, gz = -gz0 = OZ - uz
            p_g = np.empty_like(p_w, dtype=np.float32)
            p_g[:, 0] = p_w[:, 0] - ORIGIN_X
            p_g[:, 1] = p_w[:, 1] - ORIGIN_Y
            p_g[:, 2] = ORIGIN_Z - p_w[:, 2]

            # Place the starry sky backdrop cleanly behind the full bay-window recess
            # (Windowsofa extends back to z=-3.475, x=[-1.397,+0.734], y=[0.0,+2.735]) so it never clips cushions or spills outside walls.
            if go.m_Name == 'field_833_zone01_BG_01':
                p_g[:, 0] = np.clip(p_g[:, 0], -1.36, 0.70)
                p_g[:, 1] = np.clip(p_g[:, 1], 0.35, 2.70)
                p_g[:, 2] = -3.50
            elif go.m_Name == 'Mirror_RT':
                # Offset mirror disc slightly forward (+X) so it sits cleanly in front of dressingtable_01 backing (-1.9356)
                # and dressingtable_01_OL (-1.9296) while staying recessed inside the oval wooden rim (-1.839).
                p_g[:, 0] = -1.920
            elif go.m_Name == 'light':
                # Official mirror reflection sheen overlay sits 3mm in front of Mirror_RT
                p_g[:, 0] = -1.917

            if go.m_Name not in ('field_833_zone01_BG_01', 'light') and go.m_Name not in MIRROR_ONLY_OBJECTS and not go.m_Name.endswith('_OL'):
                overall_min = np.minimum(overall_min, p_g.min(axis=0))
                overall_max = np.maximum(overall_max, p_g.max(axis=0))

            # Normals (same transform: nx = nx_u, ny = ny_u, nz = -nz_u)
            if go.m_Name in ('Mirror_RT', 'light'):
                n_g = np.tile(np.array([1.0, 0.0, 0.0], dtype=np.float32), (len(uniq), 1))
            elif nrm is not None:
                n_u = nrm[uniq].astype(np.float64)
                nm3 = np.linalg.inv(wm[:3, :3]).T if not is_batched else np.eye(3)
                n_w = n_u @ nm3.T
                n_len = np.linalg.norm(n_w, axis=1, keepdims=True)
                n_w = np.divide(n_w, np.maximum(n_len, 1e-6))
                n_g = np.empty_like(n_w, dtype=np.float32)
                n_g[:, 0] = n_w[:, 0]
                n_g[:, 1] = n_w[:, 1]
                n_g[:, 2] = -n_w[:, 2]
            else:
                n_g = None

            # Flip triangle winding because Z was negated (and handle negative determinant scales)
            det = np.linalg.det(wm[:3, :3])
            tris = inv.astype(np.uint32).reshape(-1, 3)
            if det > 0:
                tris = tris[:, [0, 2, 1]]
            if go.m_Name in ('Mirror_RT', 'light'):
                # Guarantee outward +X winding on mirror disc & reflection sheen
                v0, v1, v2 = p_g[tris[:, 0]], p_g[tris[:, 1]], p_g[tris[:, 2]]
                if np.cross(v1 - v0, v2 - v0)[:, 0].sum() < 0:
                    tris = tris[:, [0, 2, 1]]
            idx_flat = tris.reshape(-1)
            total_tris += len(tris)

            attrs = {'POSITION': add_accessor(p_g, 5126, 'VEC3', 34962, include_minmax=True)}
            if n_g is not None:
                attrs['NORMAL'] = add_accessor(n_g, 5126, 'VEC3', 34962)
            if go.m_Name == 'field_833_zone01_BG_01':
                # Remap UVs cleanly across the window-fitted night-sky quad (no edge stretching)
                t0 = np.empty((len(uniq), 2), dtype=np.float32)
                t0[:, 0] = np.clip((p_g[:, 0] - (-1.36)) / (0.70 - (-1.36)), 0.0, 1.0)
                t0[:, 1] = np.clip(1.0 - (p_g[:, 1] - 0.35) / (2.70 - 0.35), 0.0, 1.0)
                attrs['TEXCOORD_0'] = add_accessor(t0, 5126, 'VEC2', 34962)
            elif uv0 is not None:
                t0 = uv0[uniq].astype(np.float32).copy()
                if go.m_Name == 'light':
                    # Apply official FX_MAT_Wind_Traill_01 _Texture ST: scale=(0.32, 0.30), offset=(0.19, 0.81)
                    t0[:, 0] = t0[:, 0] * 0.32 + 0.19
                    t0[:, 1] = t0[:, 1] * 0.30 + 0.81
                t0[:, 1] = 1.0 - t0[:, 1]
                attrs['TEXCOORD_0'] = add_accessor(t0, 5126, 'VEC2', 34962)
            if use_lm:
                # Static-batched Unity meshes ALREADY have m_LightmapTilingOffset baked into uv1;
                # non-batched meshes (e.g. hanger_01) need uv1 * st.xy + st.zw!
                t1 = uv1[uniq].astype(np.float32).copy()
                if not is_batched:
                    t1[:, 0] = t1[:, 0] * lm_st.x + lm_st.z
                    t1[:, 1] = t1[:, 1] * lm_st.y + lm_st.w
                t1[:, 1] = 1.0 - t1[:, 1]
                attrs['TEXCOORD_1'] = add_accessor(t1, 5126, 'VEC2', 34962)

            if len(uniq) < 65535:
                idx_acc = add_accessor(idx_flat.astype(np.uint16), 5123, 'SCALAR', 34963)
            else:
                idx_acc = add_accessor(idx_flat.astype(np.uint32), 5125, 'SCALAR', 34963)
            prims.append({'attributes': attrs, 'indices': idx_acc, 'material': midx})

        if prims:
            mesh_idx = len(meshes)
            meshes.append({'name': go.m_Name, 'primitives': prims})
            node_idx = len(nodes)
            node_obj = {'name': go.m_Name, 'mesh': mesh_idx}
            if go.m_Name in MIRROR_ONLY_OBJECTS:
                node_obj['extras'] = {'BA_mirrorOnly': True}
            nodes.append(node_obj)
            root_children.append(node_idx)
            exported_count += 1

    # Add soft warm-gold radial bloom halo billboard over the official HDR bedside lamp bulb
    # (official field_833_zone01_light has HDR _Color=[36.8, 22.6, 12.7] + active Point Light at (-1.54, 1.05, 0.19)).
    glow_sz = 64
    yy, xx = np.mgrid[0:glow_sz, 0:glow_sz].astype(np.float32)
    rr = np.hypot((xx + 0.5) / glow_sz - 0.5, (yy + 0.5) / glow_sz - 0.5) * 2.0
    falloff = np.clip(1.0 - rr, 0.0, 1.0)
    glow_a = np.power(falloff, 2.4)
    glow_rgba = np.zeros((glow_sz, glow_sz, 4), dtype=np.uint8)
    glow_rgba[:, :, 0] = np.clip(255 * glow_a, 0, 255).astype(np.uint8)
    glow_rgba[:, :, 1] = np.clip(226 * glow_a, 0, 255).astype(np.uint8)
    glow_rgba[:, :, 2] = np.clip(158 * glow_a, 0, 255).astype(np.uint8)
    glow_rgba[:, :, 3] = np.clip(165 * glow_a, 0, 255).astype(np.uint8)
    gbio = io.BytesIO()
    Image.fromarray(glow_rgba, 'RGBA').save(gbio, format='PNG', optimize=True)
    gbv = add_bytes(gbio.getvalue())
    g_img_idx = len(images)
    images.append({'bufferView': gbv, 'mimeType': 'image/png', 'name': 'bedside_lamp_glow'})
    g_tex_idx = len(textures)
    textures.append({'sampler': 0, 'source': g_img_idx, 'name': 'bedside_lamp_glow'})
    g_mat_idx = len(materials)
    materials.append({
        'name': 'field_833_zone01_lamp_glow',
        'pbrMetallicRoughness': {
            'baseColorFactor': [1.0, 0.92, 0.72, 0.55],
            'baseColorTexture': {'index': g_tex_idx},
            'metallicFactor': 0.0,
            'roughnessFactor': 1.0,
        },
        'extensions': {'KHR_materials_unlit': {}},
        'alphaMode': 'BLEND',
        'doubleSided': True,
        'extras': {'BA_additive': True, 'BA_depthWrite': False, 'BA_fieldEmissive': True, 'BA_renderOrder': 6},
    })
    hr = 0.34
    g_pos = np.array([[-hr, -hr, 0.0], [hr, -hr, 0.0], [hr, hr, 0.0], [-hr, hr, 0.0]], dtype=np.float32)
    g_uv = np.array([[0.0, 1.0], [1.0, 1.0], [1.0, 0.0], [0.0, 0.0]], dtype=np.float32)
    g_idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint16)
    g_mesh_idx = len(meshes)
    meshes.append({
        'name': 'bedside_lamp_glow',
        'primitives': [{
            'attributes': {
                'POSITION': add_accessor(g_pos, 5126, 'VEC3', 34962, include_minmax=True),
                'TEXCOORD_0': add_accessor(g_uv, 5126, 'VEC2', 34962),
            },
            'indices': add_accessor(g_idx, 5123, 'SCALAR', 34963),
            'material': g_mat_idx,
        }],
    })
    g_node_idx = len(nodes)
    nodes.append({
        'name': 'bedside_lamp_glow',
        'mesh': g_mesh_idx,
        'translation': [-1.828, 0.945, 0.064],
        'extras': {'BA_fxBillboard': {'fixedY': False}},
    })
    root_children.append(g_node_idx)

    root_idx = len(nodes)
    nodes.append({'name': 'field_833_zone01_stage', 'translation': [0.0, 0.0, 0.0], 'children': root_children})

    # Add 1-channel idle clip so SceneView and catalog invariants work uniformly
    t_acc = add_accessor(np.array([0.0, 1.0], dtype=np.float32), 5126, 'SCALAR')
    tr_acc = add_accessor(np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 0.0]], dtype=np.float32), 5126, 'VEC3')
    animations = [{
        'name': 'idle',
        'samplers': [{'input': t_acc, 'interpolation': 'LINEAR', 'output': tr_acc}],
        'channels': [{'sampler': 0, 'target': {'node': root_idx, 'path': 'translation'}}],
    }]

    doc = {
        'asset': {'version': '2.0', 'generator': 'BA Desktop Pet Field833 Zone01 Exporter'},
        'extensionsUsed': ['KHR_materials_unlit'],
        'scene': 0,
        'scenes': [{'name': 'Field_833_Zone01', 'nodes': [root_idx]}],
        'nodes': nodes,
        'meshes': meshes,
        'materials': materials,
        'textures': textures,
        'images': images,
        'samplers': samplers,
        'accessors': accessors,
        'bufferViews': buffer_views,
        'animations': animations,
        'buffers': [{'byteLength': len(bin_buf)}],
    }
    out_stage = pathlib.Path('furniture/models/field_833_zone01_stage.glb')
    save(out_stage, doc, bytes(bin_buf))
    print(f'Saved {out_stage}: {exported_count} objects, {total_tris} tris, {out_stage.stat().st_size/1024:.1f} KB')
    print(f'Room centered glTF bounds: min={overall_min.round(3).tolist()} max={overall_max.round(3).tolist()}')

    # Print centered +180°Y rotated glTF coordinates (gx = ux - OX, gz = OZ - uz)
    print('\n=== Centered Rotated (+180Y) glTF Coordinates (meters & 0.6m cells) ===')
    for name, ux, uz in [
        ('Bed', 0.72, 10.92),
        ('Windowsofa', 1.17, 14.72),
        ('PlayerStart', 2.62, 13.96),
        ('Desk', 0.32, 13.10),
        ('Bookcase', 0.30, 14.28),
        ('DressingTable', 0.13, 9.97),
        ('Hanger', 3.04, 14.80),
        ('DoorTrigger', 3.69, 13.96),
    ]:
        gx, gz = ux - ORIGIN_X, ORIGIN_Z - uz
        print(f'  {name:16s}: m=({gx:+.3f}, {gz:+.3f})  cells=({gx/0.6:+.4f}, {gz/0.6:+.4f})')

    print('\n=== Centered Rotated (+180Y) BoxColliders ===')
    for o in sf1.objects.values():
        if o.type.name == 'BoxCollider':
            bc = o.read()
            go = bc.m_GameObject.read()
            tr = next(c.component.read() for c in go.m_Component if c.component.deref().type.name == 'Transform')
            wm = world_matrix(tr)
            cx, cy, cz = bc.m_Center.x, bc.m_Center.y, bc.m_Center.z
            sx, sy, sz = bc.m_Size.x / 2, bc.m_Size.y / 2, bc.m_Size.z / 2
            corners = np.array([
                [cx + dx * sx, cy + dy * sy, cz + dz * sz, 1.0]
                for dx in (-1, 1) for dy in (-1, 1) for dz in (-1, 1)
            ])
            wpts = (corners @ wm.T)[:, :3]
            gx = wpts[:, 0] - ORIGIN_X
            gz = ORIGIN_Z - wpts[:, 2]
            print(f'  {go.m_Name:10s}: x=[{gx.min():+.3f}, {gx.max():+.3f}] z=[{gz.min():+.3f}, {gz.max():+.3f}] y=[{wpts[:,1].min():+.2f}, {wpts[:,1].max():+.2f}]')


def build_empty_prop_from_scene(src_glb: pathlib.Path, out_glb: pathlib.Path, label: str):
    """Extract unoccupied Bed / Windowsofa directly from hina_pajamas's verified timeline GLB with clean skins & idle clip."""
    doc, buf = load(src_glb)
    bin_buf = bytearray(buf)
    scene_roots = doc['scenes'][0]['nodes']
    furn_roots = [i for i in scene_roots if doc['nodes'][i].get('name', '').startswith('furniture_')]
    assert furn_roots, f'No furniture_* roots in {src_glb}'

    # Collect all reachable nodes from furn_roots
    keep_nodes = []
    seen = set()
    def collect(ni):
        if ni in seen:
            return
        nd = doc['nodes'][ni]
        if nd.get('extras', {}).get('BA_cafeParticle') or nd.get('name', '').startswith('bedroom_fx'):
            return
        seen.add(ni)
        keep_nodes.append(ni)
        for ci in nd.get('children', []):
            collect(ci)
    for ri in furn_roots:
        collect(ri)

    node_map = {old: new for new, old in enumerate(keep_nodes)}
    new_nodes = []
    used_skins = {}
    used_meshes = {}
    for old_i in keep_nodes:
        n = copy.deepcopy(doc['nodes'][old_i])
        if 'children' in n:
            n['children'] = [node_map[c] for c in n['children'] if c in node_map]
        if 'skin' in n:
            os = n['skin']
            if os not in used_skins:
                used_skins[os] = len(used_skins)
            n['skin'] = used_skins[os]
        if 'mesh' in n:
            om = n['mesh']
            if om not in used_meshes:
                used_meshes[om] = len(used_meshes)
            n['mesh'] = used_meshes[om]
        new_nodes.append(n)

    new_skins = []
    for old_s in sorted(used_skins, key=lambda k: used_skins[k]):
        sk = copy.deepcopy(doc['skins'][old_s])
        sk['joints'] = [node_map[j] for j in sk['joints']]
        if 'skeleton' in sk and sk['skeleton'] in node_map:
            sk['skeleton'] = node_map[sk['skeleton']]
        else:
            sk.pop('skeleton', None)
        new_skins.append(sk)

    new_meshes = [copy.deepcopy(doc['meshes'][old_m]) for old_m in sorted(used_meshes, key=lambda k: used_meshes[k])]
    doc['nodes'] = new_nodes
    doc['skins'] = new_skins
    doc['meshes'] = new_meshes
    new_roots = [node_map[ri] for ri in furn_roots]
    doc['scenes'][0] = {'name': label, 'nodes': new_roots}

    # Append minimal 1-channel idle clip targeting first furniture root
    while len(bin_buf) % 4:
        bin_buf.append(0)
    t_bytes = np.array([0.0, 1.0], dtype=np.float32).tobytes()
    t_off = len(bin_buf)
    bin_buf.extend(t_bytes)
    t_bv = len(doc['bufferViews'])
    doc['bufferViews'].append({'buffer': 0, 'byteOffset': t_off, 'byteLength': len(t_bytes)})
    t_acc = len(doc['accessors'])
    doc['accessors'].append({'bufferView': t_bv, 'componentType': 5126, 'count': 2, 'type': 'SCALAR', 'min': [0.0], 'max': [1.0]})

    r0 = doc['nodes'][new_roots[0]]
    tr0 = r0.get('translation', [0.0, 0.0, 0.0])
    v_bytes = np.array([tr0, tr0], dtype=np.float32).tobytes()
    v_off = len(bin_buf)
    bin_buf.extend(v_bytes)
    v_bv = len(doc['bufferViews'])
    doc['bufferViews'].append({'buffer': 0, 'byteOffset': v_off, 'byteLength': len(v_bytes)})
    v_acc = len(doc['accessors'])
    doc['accessors'].append({'bufferView': v_bv, 'componentType': 5126, 'count': 2, 'type': 'VEC3'})

    doc['buffers'][0]['byteLength'] = len(bin_buf)
    doc['animations'] = [{
        'name': 'idle',
        'samplers': [{'input': t_acc, 'interpolation': 'LINEAR', 'output': v_acc}],
        'channels': [{'sampler': 0, 'target': {'node': new_roots[0], 'path': 'translation'}}],
    }]
    save(out_glb, doc, bytes(bin_buf))
    print(f'Saved {out_glb} ({label}): nodes={len(new_nodes)}, skins={len(new_skins)}, meshes={len(new_meshes)}, {out_glb.stat().st_size/1024:.1f} KB')


if __name__ == '__main__':
    build_stage_glb()
    build_empty_prop_from_scene(
        pathlib.Path('characters/hina_pajamas/scene_bedroom_bed.glb'),
        pathlib.Path('furniture/models/field_833_zone01_bed.glb'),
        'Bed (empty)',
    )
    build_empty_prop_from_scene(
        pathlib.Path('characters/hina_pajamas/scene_bedroom_windowsofa.glb'),
        pathlib.Path('furniture/models/field_833_zone01_windowsofa.glb'),
        'Windowsofa (empty)',
    )
