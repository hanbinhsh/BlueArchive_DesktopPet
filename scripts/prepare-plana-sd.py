"""Build the custom Plana SD from the local NPC mesh and SD motion references.

The NPC and SD rigs have different spine counts, finger chains and rest poses.
Sculpt in bind space, bake the desktop colours, then solve motion in world space.
Run with numpy, scipy and Pillow from the workspace root.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.ndimage import gaussian_filter1d
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation

from glb import (
    append_accessor,
    append_view,
    compact,
    load,
    read_accessor,
    sanitize_cubicspline_quat_tangents,
    save,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "characters/plana"
SD_MIYAKO = ROOT / "characters/miyako"
SD_ARIS = ROOT / "characters/aris"
SD_MARI = ROOT / "characters/mari"
TARGET = ROOT / "characters/npc_plana_sd"

PROP_SCALE = 0.45
# Seat the chin just above the choker. Move the head pivot, cap, bow and
# halo together, tapering the offset to zero along the long back hair.
HEAD_DROP = 0.013


def smoothstep(edge0: float, edge1: float, x: np.ndarray | float) -> np.ndarray:
    t = np.clip((np.asarray(x, dtype=float) - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def compute_node_worlds(nodes: list[dict], parent: dict[int, int]) -> dict[int, np.ndarray]:
    worlds: dict[int, np.ndarray] = {}

    def get_w(i: int) -> np.ndarray:
        if i in worlds:
            return worlds[i]
        n = nodes[i]
        if "matrix" in n:
            loc = np.array(n["matrix"], dtype=float).reshape(4, 4).T
        else:
            loc = np.eye(4)
            q = np.array(n.get("rotation", [0.0, 0.0, 0.0, 1.0]), dtype=float)
            q /= np.linalg.norm(q)
            s = np.array(n.get("scale", [1.0, 1.0, 1.0]), dtype=float)
            loc[:3, :3] = Rotation.from_quat(q).as_matrix() * s[None, :]
            loc[:3, 3] = n.get("translation", [0.0, 0.0, 0.0])
        worlds[i] = (get_w(parent[i]) @ loc) if i in parent else loc
        return worlds[i]

    for idx in range(len(nodes)):
        get_w(idx)
    return worlds


# ---------------------------------------------------------------------------
# 1. Rest geometry, joints and inverse binds
# ---------------------------------------------------------------------------

class ChibiSculptor:
    """Smooth 3D spatial maps for each anatomical & clothing layer of Plana."""

    def __init__(self, nodes: list[dict], worlds: dict[int, np.ndarray]):
        by_name = {n.get("name"): i for i, n in enumerate(nodes) if n.get("name")}
        self.head_orig = worlds[by_name["Bip001 Head"]][:3, 3].copy()

        # Arm bind-pose axes (L: +X, R: -X)
        self.arm_info: dict[str, tuple[np.ndarray, np.ndarray, float, np.ndarray]] = {}
        for side, sgn in (("L", 1.0), ("R", -1.0)):
            u0 = worlds[by_name[f"Bip001 {side} UpperArm"]][:3, 3].copy()
            h0 = worlds[by_name[f"Bip001 {side} Hand"]][:3, 3].copy()
            vec = h0 - u0
            length = float(np.linalg.norm(vec))
            axis = vec / length
            # Compact chibi shoulder position matching official BA SD torso
            u_target = np.array([sgn * 0.070, 0.573, 0.005], dtype=float)
            self.arm_info[side] = (u0, axis, length, u_target)

        # Fit chin, mouth, nose, lower lids and brows independently. The NPC's
        # original mandible is deeper than the jaw on the student SD heads.
        self.head_y_spline = PchipInterpolator(
            [1.340, 1.4225, 1.456, 1.468, 1.497, 1.5107, 1.5382, 1.5657, 1.595, 1.665, 1.7253, 1.795],
            [0.534, 0.606, 0.635, 0.643, 0.666, 0.675, 0.706, 0.736, 0.761, 0.827, 0.886, 0.950],
        )
        # Half-widths sampled at horizontal sections of the local Miyako
        # and Noa SD faces, excluding the ears. Map the NPC rings to those
        # widths rather than applying a uniform scale to the lower face.
        self.jaw_width = PchipInterpolator(
            [1.34, 1.423, 1.433, 1.449, 1.465, 1.481, 1.497, 1.513, 1.537, 1.561, 1.595, 1.66, 1.73],
            [1.0, 1.08, 1.15, 71/64, 87/83, 96/92, 102/97, 105/102, 108/109, 112/116, 116/120, 0.97, 0.97],
        )

        # Leg joint spacing follows the SD walking rig, including the
        # forward displacement of the knee relative to the ankle.
        self.body_y_spline = PchipInterpolator(
            [-0.05, 0.000, 0.060, 0.1291, 0.340, 0.5573, 0.750, 0.9370, 1.0359, 1.1569, 1.2769, 1.3794, 1.4748, 1.600],
            [-0.02, 0.000, 0.028, 0.052, 0.122, 0.195, 0.271, 0.355, 0.411, 0.469, 0.529, 0.579, 0.615, 0.674],
        )

        self.skirt_y_spline = PchipInterpolator(
            [0.450, 0.560, 0.650, 0.937, 1.050, 1.200],
            [0.209, 0.246, 0.273, 0.355, 0.416, 0.492],
        )
        self.coat_y_spline = PchipInterpolator(
            [0.050, 0.163, 0.550, 0.937, 1.157, 1.379, 1.480],
            [0.126, 0.166, 0.253, 0.355, 0.469, 0.579, 0.618],
        )
        # A single monotone curve spans the crown, ears and back lengths.
        # No cheek or socket deformation is applied to the hair shell.
        self.hair_y_spline = PchipInterpolator(
            [0.25, 0.33, 0.65, 0.95, 1.15, 1.30, 1.44, 1.53, 1.66, 1.795, 2.05],
            [0.064, 0.096, 0.214, 0.345, 0.440, 0.522, 0.616, 0.696, 0.827, 0.952, 1.164],
        )
        self.ribbon_anchor_orig = np.array([-0.1445, 1.6907, -0.0146])
        self.ribbon_anchor_new = self.map_hair_strands(self.ribbon_anchor_orig[None, :])[0] + [0.004, -0.005, 0.010]

    def map_head(self, pts: np.ndarray) -> np.ndarray:
        x, y, z = pts.T
        front = smoothstep(0.015, 0.068, z)
        ear = smoothstep(0.096, 0.122, np.abs(x)) * smoothstep(0.034, 0.009, z)
        xx = x * (self.jaw_width(y) * (1 - ear) + 0.976 * ear)
        yy = self.head_y_spline(y) - HEAD_DROP
        # Round the eye aperture, keeping the corners on the cheek and
        # the eyelids, irises and alternate expression meshes registered.
        eye = smoothstep(1.483, 1.515, y) * smoothstep(1.60, 1.565, y) * front
        delta = np.abs(x) - 0.057
        xx += np.sign(x) * eye * np.exp(-(delta / 0.049)**2) * (0.17 * delta + 0.003)
        yy += 0.005 * eye * np.exp(-(delta / 0.029)**2) * smoothstep(1.54, 1.562, y)
        zz = 0.012 + (z - self.head_orig[2]) * 0.744
        return np.column_stack([xx, yy, zz])

    def map_hair_ribbon(self, pts: np.ndarray) -> np.ndarray:
        rel = pts - self.ribbon_anchor_orig
        # Turn the white tails out from the silver hair, away from the halo.
        tilt = Rotation.from_euler("yz", [26, 13], degrees=True)
        return self.ribbon_anchor_new + tilt.apply(rel * [0.86, 0.665, 0.83])

    def map_hair_strands(self, pts: np.ndarray) -> np.ndarray:
        x, y, z = pts.T
        # Maintain the natural sweep of the source locks. In particular
        # the silhouette should not flare at cheek height or pinch at the neck.
        fall = smoothstep(1.32, 0.36, y)
        back = smoothstep(0.02, -0.10, z)
        xx = x * (0.987 - 0.265 * fall)
        # Gently tuck the loose lock under the bow against the hair cap,
        # tapering only its outer edge as it descends past the cheek.
        tuck = smoothstep(1.23, 1.39, y) * smoothstep(1.71, 1.57, y)
        xx += 0.013 * tuck * smoothstep(0.150, 0.180, -x)
        yy = self.hair_y_spline(y) - HEAD_DROP * smoothstep(0.65, 1.32, y)
        depth = 0.765 + 0.255 * back - 0.475 * fall * back
        zz = 0.012 + (z - self.head_orig[2]) * depth - 0.038 * back * smoothstep(1.34, 0.73, y)
        # Ease the outer lengths into the curl over the full lower back.
        # Leave the inner layer in place for clearance above the coat.
        outer = smoothstep(-0.205, -0.355, z)
        zz += 0.026 * outer * np.exp(-((y - 0.79) / 0.30)**2)
        # Follow the diagonal parting all the way to the temple. A depth
        # cutoff alone folds the fine lock as it curves away from the face.
        across = z + 0.84 * np.maximum(0, x - 0.060)
        fringe = smoothstep(0.055, 0.105, across) * smoothstep(1.68, 1.51, y) * smoothstep(1.38, 1.47, y)
        # Leave the covered eye behind the fringe but open the middle part
        # enough to read the cheeks, nose and outer corner of the visible eye.
        yy += fringe * (0.012 * np.exp(-(x / 0.043)**2) - 0.012 * np.exp(-((x + 0.070) / 0.057)**2))
        sweep = fringe * np.exp(-((x - 0.095) / 0.083)**2) * smoothstep(0.008, 0.058, x)
        yy += 0.019 * sweep
        xx += 0.024 * sweep - 0.010 * fringe * smoothstep(0.030, -0.012, x)
        zz += 0.006 * fringe
        return np.column_stack([xx, yy, zz])

    def map_braid(self, pts: np.ndarray) -> np.ndarray:
        # The magenta ring and braid use different materials but share a pivot.
        braid = self.map_hair_strands(pts)
        w = smoothstep(1.52, 1.345, pts[:, 1])
        return braid + w[:, None] * [-0.035, -0.032, 0.028]

    def map_torso_neck(self, pts: np.ndarray) -> np.ndarray:
        """Compact BA SD chibi torso & short neck."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        y_new = self.body_y_spline(y)
        t_hip = smoothstep(1.36, 0.94, y)
        sx = 0.585 + 0.048 * t_hip
        sz = 0.62 + 0.06 * t_hip

        w_neck = smoothstep(1.375, 1.435, y)
        sx = sx * (1.0 - w_neck) + 0.68 * w_neck
        sz = sz * (1.0 - w_neck) + 0.68 * w_neck

        z_center_orig = np.interp(y, [0.937, 1.157, 1.379, 1.475], [-0.0122, 0.0134, -0.0275, -0.0285])
        z_center_new = np.interp(y, [0.937, 1.157, 1.379, 1.475], [0.028, 0.017, 0.002, 0.002])

        return np.column_stack([x * sx, y_new, z_center_new + (z - z_center_orig) * sz])

    def map_skirt(self, pts: np.ndarray) -> np.ndarray:
        """Shape the pleats and keep the skirt lining behind the hem."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        y_new = self.skirt_y_spline(y)
        # Compensate for the longer inner lining beneath the back pleats.
        back_lining = 1.0 - smoothstep(-0.015, 0.040, z)
        y_new = y_new + 0.060 * back_lining * (1.0 - smoothstep(0.55, 0.85, y))

        t_hem = smoothstep(1.00, 0.56, y)
        sx = 0.63 + 0.04 * t_hem
        sz = 0.71 + 0.12 * t_hem

        z_center_orig = np.interp(y, [0.56, 0.937, 1.157], [0.000, -0.0122, 0.0134])
        z_center_new = np.interp(y, [0.56, 0.937, 1.157], [0.034, 0.030, 0.017])

        return np.column_stack([x * sx, y_new, z_center_new + (z - z_center_orig) * sz])

    def map_coat_body(self, pts: np.ndarray) -> np.ndarray:
        """Taper the coat at the waist and keep its tails inside the back hair."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        y_new = self.coat_y_spline(y)
        t_hem = smoothstep(1.32, 0.15, y)
        sx = 0.593 + 0.071 * t_hem
        sz = 0.60 - 0.115 * t_hem + 0.17 * smoothstep(-0.1, 0.01, z)

        z_center_orig = np.interp(y, [0.14, 0.56, 0.937, 1.157, 1.379], [-0.010, -0.005, -0.0122, 0.0134, -0.0275])
        z_center_new = np.interp(y, [0.14, 0.56, 0.937, 1.157, 1.379], [0.012, 0.023, 0.028, 0.017, 0.002])

        x_new = x * sx
        front_lapel = smoothstep(0.01, 0.06, z) * smoothstep(1.18, 0.60, y) * smoothstep(0.02, 0.08, np.abs(x))
        x_new = x_new + np.sign(x) * 0.016 * front_lapel

        return np.column_stack([x_new, y_new, z_center_new + (z - z_center_orig) * sz])

    def map_arm(self, pts: np.ndarray, side: str) -> np.ndarray:
        """Axis-aligned chibi arm, puffy coat sleeve, and plump rounded chibi hand/fingers."""
        p = np.asarray(pts, dtype=float)
        u0, axis, arm_len, u_target = self.arm_info[side]

        d = p - u0[None, :]
        ell = d @ axis
        d_perp = d - ell[:, None] * axis[None, :]

        wrist_blend = smoothstep(arm_len - 0.025, arm_len + 0.025, ell)
        ell_linear_arm = 0.475 * ell
        ell_linear_hand = 0.475 * arm_len + 0.415 * (ell - arm_len)
        ell_pos = (1.0 - wrist_blend) * ell_linear_arm + wrist_blend * ell_linear_hand
        ell_new = np.where(ell > 0.0, ell_pos, 0.53 * ell)

        t_cuff = smoothstep(0.0, 0.78 * arm_len, ell)
        t_hand = smoothstep(0.92 * arm_len, 1.05 * arm_len, ell)
        s_perp = (0.625 + 0.12 * t_cuff) * (1.0 - t_hand) + 0.67 * t_hand

        return u_target[None, :] + ell_new[:, None] * axis[None, :] + d_perp * s_perp[:, None]

    def map_leg(self, pts: np.ndarray, side: str) -> np.ndarray:
        """Scale legs about their centerlines and retain the shoe profile."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]
        sgn = 1.0 if side == "L" else -1.0

        y_new = self.body_y_spline(y)

        xc_orig = sgn * np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [0.1120, 0.1162, 0.1004, 0.0921])
        zc_orig = np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [-0.0166, -0.0166, 0.0168, -0.0122])

        xc_new = sgn * np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [0.088, 0.092, 0.091, 0.074])
        zc_new = np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [-0.008, -0.008, 0.034, 0.036])
        # Straighten the S curve of the NPC calf without changing the joints.
        dx = x - xc_orig - sgn * 0.011 * np.exp(-((y - 0.424) / 0.118)**2)
        dz = z - zc_orig
        w_shoe = smoothstep(0.152, 0.116, y)
        # Fuller ankles and rounded toes are readable even at 160 px.
        s_leg = np.interp(y, [0.14, 0.31, 0.41, 0.557, 0.937], [1.0, 0.802, 0.675, 0.758, 0.635])
        sx = (1.0 - w_shoe) * s_leg + w_shoe * 0.93
        sz = (1.0 - w_shoe) * s_leg + w_shoe * 0.57
        toe_puff = w_shoe * smoothstep(0.005, 0.055, z) * smoothstep(0.008, 0.035, y)
        y_new = y_new + 0.009 * toe_puff

        return np.column_stack([xc_new + dx * sx, y_new, zc_new + dz * sz])


def classify_joint_group(name: str, parent_names: set[str]) -> str:
    low = name.lower()
    if low.startswith("bone_hair_ribbon"):
        return "hair_ribbon"
    if low.startswith("bone_hair_d_"):
        return "braid"
    if low.startswith("bone_hair"):
        return "hair_strands"
    if "head" in low or any(k in low for k in ("eye", "lip", "jaw", "blow", "brow")):
        return "head"
    if low.startswith("bone_skirt"):
        return "skirt"
    if low.startswith("bone_coat_sleeve"):
        return "arm_L" if "_l" in low else "arm_R"
    if low.startswith("bone_coat"):
        return "coat_body"
    if any(k in low for k in ("clavicle", "upperarm", "forearm", "hand", "finger")):
        return "arm_L" if (" l " in low or "_l" in low) else "arm_R"
    if any(k in low for k in ("thigh", "calf", "foot", "toe")):
        return "leg_L" if (" l " in low or "_l" in low) else "leg_R"
    if "Bip001 Head" in parent_names:
        return "head"
    return "torso"


def transform_normals_and_tangents(
    fn,
    wpos: np.ndarray,
    wnorm: np.ndarray | None,
    wtan_xyz: np.ndarray | None,
    eps: float = 1e-4,
) -> tuple[np.ndarray | None, np.ndarray | None]:
    if wnorm is None and wtan_xyz is None:
        return None, None

    jx = (fn(wpos + np.array([[eps, 0.0, 0.0]])) - fn(wpos - np.array([[eps, 0.0, 0.0]]))) / (2.0 * eps)
    jy = (fn(wpos + np.array([[0.0, eps, 0.0]])) - fn(wpos - np.array([[0.0, eps, 0.0]]))) / (2.0 * eps)
    jz = (fn(wpos + np.array([[0.0, 0.0, eps]])) - fn(wpos - np.array([[0.0, 0.0, eps]]))) / (2.0 * eps)
    jac = np.stack([jx, jy, jz], axis=-1)
    inv_t = np.transpose(np.linalg.inv(jac), (0, 2, 1))

    out_norm = None
    if wnorm is not None:
        n_tr = np.einsum("nij,nj->ni", inv_t, wnorm)
        n_len = np.linalg.norm(n_tr, axis=1, keepdims=True)
        out_norm = np.where(n_len > 1e-8, n_tr / np.maximum(n_len, 1e-8), wnorm)

    out_tan = None
    if wtan_xyz is not None:
        orig_len = np.linalg.norm(wtan_xyz, axis=1, keepdims=True)
        t_tr = np.einsum("nij,nj->ni", inv_t, wtan_xyz)
        t_len = np.linalg.norm(t_tr, axis=1, keepdims=True)
        out_tan = np.where((orig_len > 1e-5) & (t_len > 1e-8), t_tr * (orig_len / np.maximum(t_len, 1e-8)), 0.0)

    return out_norm, out_tan


def sculpt_geometry_and_skeleton(doc: dict, binary: bytearray) -> dict[int, tuple[np.ndarray, np.ndarray, float]]:
    nodes = doc["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    by_name = {n.get("name"): i for i, n in enumerate(nodes) if n.get("name")}
    worlds = compute_node_worlds(nodes, parent)

    sculptor = ChibiSculptor(nodes, worlds)

    ancestors: dict[int, set[str]] = {}
    for idx in range(len(nodes)):
        s: set[str] = set()
        cur = parent.get(idx)
        while cur is not None:
            if nodes[cur].get("name"):
                s.add(nodes[cur]["name"])
            cur = parent.get(cur)
        ancestors[idx] = s

    bind_world: dict[int, np.ndarray] = {i: worlds[i].copy() for i in range(len(nodes))}
    skin_mesh_matrix: dict[int, np.ndarray] = {}
    for si, skin in enumerate(doc.get("skins", [])):
        ibms = np.transpose(
            np.asarray(read_accessor(doc, binary, skin["inverseBindMatrices"]), dtype=float).reshape(-1, 4, 4),
            (0, 2, 1),
        )
        m_mesh = worlds[skin["joints"][0]] @ ibms[0]
        skin_mesh_matrix[si] = m_mesh
        for k, j in enumerate(skin["joints"]):
            bind_world[j] = m_mesh @ np.linalg.inv(ibms[k])

    prop_roots = {by_name["bone_prop_letter"], by_name["Bone089"]}
    umbrella_root = by_name["Plana_Original_Umbrella"]

    def map_bone_point(node_idx: int, pt: np.ndarray) -> tuple[np.ndarray, float]:
        nm = nodes[node_idx].get("name", "")
        anc = ancestors[node_idx]
        p1 = pt[None, :]

        if "bone_prop_letter" in anc:
            r0 = bind_world[by_name["bone_prop_letter"]][:3, 3]
            return r0 + PROP_SCALE * (pt - r0), PROP_SCALE
        if "Bone089" in anc:
            r0 = bind_world[by_name["Bone089"]][:3, 3]
            return r0 + PROP_SCALE * (pt - r0), PROP_SCALE
        if node_idx in prop_roots:
            return pt.copy(), PROP_SCALE
        if node_idx == umbrella_root or "Plana_Original_Umbrella" in anc:
            r0 = bind_world[umbrella_root][:3, 3]
            return r0 + 0.55 * (pt - r0), 0.55

        if nm == "Bip001" or "Bip001" in anc:
            grp = classify_joint_group(nm, anc)
            if nm == "Bip001 Head":
                # The head pivot is inside the skull, above the chin.
                return np.array([0.0, 0.625 - HEAD_DROP, 0.012]), 0.96
            if grp == "head":
                return sculptor.map_head(p1)[0], 0.96
            if grp == "hair_ribbon":
                return sculptor.map_hair_ribbon(p1)[0], 0.70
            if grp == "braid":
                return sculptor.map_braid(p1)[0], 0.65
            if grp == "hair_strands":
                return sculptor.map_hair_strands(p1)[0], 0.58
            if grp == "skirt":
                return sculptor.map_skirt(p1)[0], 0.55
            if grp == "coat_body":
                return sculptor.map_coat_body(p1)[0], 0.55
            if grp == "arm_L":
                return sculptor.map_arm(p1, "L")[0], 0.44
            if grp == "arm_R":
                return sculptor.map_arm(p1, "R")[0], 0.44
            if grp == "leg_L":
                return sculptor.map_leg(p1, "L")[0], 0.36
            if grp == "leg_R":
                return sculptor.map_leg(p1, "R")[0], 0.36
            return sculptor.map_torso_neck(p1)[0], 0.48

        return pt.copy(), 1.0

    new_bind_world: dict[int, np.ndarray] = {}
    delta_scales: dict[int, float] = {}
    for idx in range(len(nodes)):
        b_mat = bind_world[idx].copy()
        rot = b_mat[:3, :3]
        col_norms = np.linalg.norm(rot, axis=0, keepdims=True)
        rot_pure = np.where(col_norms > 1e-8, rot / np.maximum(col_norms, 1e-8), np.eye(3))
        new_pos, dscale = map_bone_point(idx, b_mat[:3, 3])
        nb = np.eye(4)
        nb[:3, :3] = rot_pure
        nb[:3, 3] = new_pos
        new_bind_world[idx] = nb
        delta_scales[idx] = dscale

    skin2_idx = nodes[by_name["Plana_Original_Body"]]["skin"]
    skin2_joints = doc["skins"][skin2_idx]["joints"]
    skin2_groups = [classify_joint_group(nodes[j].get("name", ""), ancestors[j]) for j in skin2_joints]
    all_groups = ("head", "hair_ribbon", "hair_strands", "braid", "torso", "skirt", "coat_body", "arm_L", "arm_R", "leg_L", "leg_R")
    group_to_slots = {g: [slot for slot, grp in enumerate(skin2_groups) if grp == g] for g in all_groups}

    head_only_meshes = {
        "Plana_Original_Face",
        "Plana_Original_FaceBase",
        "Plana_Original_FaceEmo01",
        "Plana_Original_FaceEmo02",
        "Plana_Original_FaceEmo03",
        "Plana_Original_Eye01_Mesh",
        "Plana_Original_Eye02_Mesh",
    }
    prop_mesh_roots = {
        "Plana_Original_Sack": ("Bone089", PROP_SCALE),
        "AronaPlana_Original_Sack": ("Bone089", PROP_SCALE),
        "Plana_Original_Tablet_01": ("bone_prop_letter", PROP_SCALE),
        "Plana_Original_Tablet_010": ("bone_prop_letter", PROP_SCALE),
        "Plana_Original_Umbrella": ("Plana_Original_Umbrella", 0.55),
    }

    for ni, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        nm = n.get("name", "")
        mi = n["mesh"]
        mesh = doc["meshes"][mi]
        si = n.get("skin")
        m_mesh = skin_mesh_matrix[si] if si is not None else worlds[ni]
        m_mesh_inv = np.linalg.inv(m_mesh)
        r_mesh = m_mesh[:3, :3]
        r_mesh_inv = np.linalg.inv(r_mesh)

        for prim in mesh["primitives"]:
            attrs = prim["attributes"]
            pos = np.asarray(read_accessor(doc, binary, attrs["POSITION"]), dtype=float)
            wpos = (np.hstack([pos, np.ones((len(pos), 1))]) @ m_mesh.T)[:, :3]

            wnorm = None
            if "NORMAL" in attrs:
                loc_n = np.asarray(read_accessor(doc, binary, attrs["NORMAL"]), dtype=float)
                wnorm = loc_n @ r_mesh.T

            wtan_xyz = None
            tan_w = None
            if "TANGENT" in attrs:
                loc_t = np.asarray(read_accessor(doc, binary, attrs["TANGENT"]), dtype=float)
                wtan_xyz = loc_t[:, :3] @ r_mesh.T
                tan_w = loc_t[:, 3:4]

            mat_name = doc["materials"][prim["material"]].get("name", "")

            if nm in head_only_meshes:
                fn = sculptor.map_head
            elif nm == "Plana_Original_Halo":
                halo_center_orig = np.array([0.0, 1.9243, -0.0207])
                halo_center_new = np.array([0.0, 1.003 - HEAD_DROP, -0.034])
                fn = lambda pts: halo_center_new + (pts - halo_center_orig) * [1.28, 1.02, 1.28]
            elif nm in prop_mesh_roots:
                r_name, p_scale = prop_mesh_roots[nm]
                r0 = bind_world[by_name[r_name]][:3, 3].copy()
                fn = lambda pts, c0=r0, sc=p_scale: c0[None, :] + sc * (pts - c0[None, :])
            elif nm == "Plana_Original_Body":
                if "Eyebrow" in mat_name:
                    fn = sculptor.map_head
                elif "FX" in mat_name:
                    fn = sculptor.map_braid
                else:
                    joints = np.asarray(read_accessor(doc, binary, attrs["JOINTS_0"]), dtype=int)
                    weights = np.asarray(read_accessor(doc, binary, attrs["WEIGHTS_0"]), dtype=float)
                    g_weights: dict[str, np.ndarray] = {}
                    for g, slots in group_to_slots.items():
                        if not slots:
                            continue
                        gw = np.zeros(len(pos), dtype=float)
                        for k in range(4):
                            gw += np.where(np.isin(joints[:, k], slots), weights[:, k], 0.0)
                        if np.any(gw > 1e-6):
                            g_weights[g] = gw

                    w_sum = sum(g_weights.values())
                    w_sum = np.where(w_sum > 1e-6, w_sum, 1.0)
                    norm_gw = {g: gw / w_sum for g, gw in g_weights.items()}

                    def make_blended_fn(gw_map: dict[str, np.ndarray]):
                        def blended(pts: np.ndarray) -> np.ndarray:
                            out = np.zeros_like(pts)
                            for g, gw in gw_map.items():
                                mask = gw > 1e-6
                                if not np.any(mask):
                                    continue
                                sub = pts[mask]
                                if g == "head":
                                    # Locks blend from head to hair bones. Map both ends
                                    # and the headband to the same smooth hair surface.
                                    mp = (sculptor.map_hair_strands(sub) if mat_name.endswith(("_Body", "_Hair"))
                                          else sculptor.map_head(sub))
                                elif g == "hair_ribbon":
                                    mp = sculptor.map_hair_ribbon(sub)
                                elif g == "hair_strands":
                                    mp = sculptor.map_hair_strands(sub)
                                elif g == "braid":
                                    mp = sculptor.map_braid(sub)
                                elif g == "skirt":
                                    mp = sculptor.map_skirt(sub)
                                elif g == "coat_body":
                                    mp = sculptor.map_coat_body(sub)
                                elif g == "arm_L":
                                    mp = sculptor.map_arm(sub, "L")
                                elif g == "arm_R":
                                    mp = sculptor.map_arm(sub, "R")
                                elif g == "leg_L":
                                    mp = sculptor.map_leg(sub, "L")
                                elif g == "leg_R":
                                    mp = sculptor.map_leg(sub, "R")
                                else:
                                    mp = sculptor.map_torso_neck(sub)
                                out[mask] += gw[mask, None] * mp
                            return out

                        return blended

                    fn = make_blended_fn(norm_gw)
            else:
                continue

            new_wpos = fn(wpos)
            new_wnorm, new_wtan_xyz = transform_normals_and_tangents(fn, wpos, wnorm, wtan_xyz)

            if nm == "Plana_Original_Body" and mat_name.endswith(("_Body", "_Hair")):
                colours = sd_vertex_colours(mat_name, wpos, new_wpos, new_wnorm, norm_gw)
                if mat_name.endswith("_Body"):
                    uv = np.asarray(read_accessor(doc, binary, attrs["TEXCOORD_0"]))
                    # The lining has its own narrow swatch on the NPC atlas.
                    # Shade the underside to match the fabric in the unlit pass.
                    lining = (uv[:, 0] < 0.015) & (uv[:, 1] > 0.85)
                    colours[lining] *= [0.15, 0.106, 0.070]
                attrs["COLOR_0"] = append_accessor(doc, binary, colours.tolist(), "VEC3")
            elif nm == "Plana_Original_Body" and mat_name.endswith("_Face"):
                # The neck shares the unlit skin material with the hands.
                # Give only the neck a soft shadow under the jaw.
                shadow = smoothstep(1.32, 1.39, wpos[:, 1]) * smoothstep(0.105, 0.073, np.abs(wpos[:, 0]))
                colours = 1.0 - shadow[:, None] * [0.12, 0.31, 0.33]
                attrs["COLOR_0"] = append_accessor(doc, binary, colours.tolist(), "VEC3")

            new_pos = (np.hstack([new_wpos, np.ones((len(new_wpos), 1))]) @ m_mesh_inv.T)[:, :3]
            pos_acc = append_accessor(doc, binary, new_pos.tolist(), "VEC3")
            doc["accessors"][pos_acc]["min"] = new_pos.min(axis=0).tolist()
            doc["accessors"][pos_acc]["max"] = new_pos.max(axis=0).tolist()
            attrs["POSITION"] = pos_acc

            if new_wnorm is not None:
                loc_n_new = new_wnorm @ r_mesh_inv.T
                n_len = np.linalg.norm(loc_n_new, axis=1, keepdims=True)
                loc_n_new = np.where(n_len > 1e-8, loc_n_new / np.maximum(n_len, 1e-8), loc_n_new)
                attrs["NORMAL"] = append_accessor(doc, binary, loc_n_new.tolist(), "VEC3")

            if new_wtan_xyz is not None and tan_w is not None:
                loc_t_xyz = new_wtan_xyz @ r_mesh_inv.T
                orig_t_len = np.linalg.norm(wtan_xyz, axis=1, keepdims=True)
                cur_t_len = np.linalg.norm(loc_t_xyz, axis=1, keepdims=True)
                loc_t_xyz = np.where(
                    (orig_t_len > 1e-5) & (cur_t_len > 1e-8),
                    loc_t_xyz * (orig_t_len / np.maximum(cur_t_len, 1e-8)),
                    0.0,
                )
                loc_t_full = np.hstack([loc_t_xyz, tan_w])
                attrs["TANGENT"] = append_accessor(doc, binary, loc_t_full.tolist(), "VEC4")

    retarget_info: dict[int, tuple[np.ndarray, np.ndarray, float]] = {}
    for idx, n in enumerate(nodes):
        if "mesh" in n and "skin" not in n:
            if n.get("name") == "Plana_Original_Halo":
                p_idx = parent[idx]
                loc_new = np.linalg.inv(new_bind_world[p_idx]) @ worlds[idx]
                n["translation"] = loc_new[:3, 3].tolist()
                n["rotation"] = Rotation.from_matrix(loc_new[:3, :3]).as_quat().tolist()
                n.pop("scale", None)
                n.pop("matrix", None)
            continue

        if "mesh" in n:
            continue

        orig_t = np.array(n.get("translation", [0.0, 0.0, 0.0]), dtype=float)
        if idx in parent:
            loc_bind_new = np.linalg.inv(new_bind_world[parent[idx]]) @ new_bind_world[idx]
            new_t = loc_bind_new[:3, 3]
            n["translation"] = new_t.tolist()
            n["scale"] = [1.0, 1.0, 1.0]
        else:
            new_t = new_bind_world[idx][:3, 3]
            if "translation" in n or np.linalg.norm(new_t) > 1e-7:
                n["translation"] = new_t.tolist()

        retarget_info[idx] = (orig_t, np.array(n.get("translation", [0.0, 0.0, 0.0]), dtype=float), delta_scales[idx])

    for si, skin in enumerate(doc.get("skins", [])):
        m_mesh = skin_mesh_matrix[si]
        new_ibms = [(np.linalg.inv(new_bind_world[j]) @ m_mesh).T.flatten().tolist() for j in skin["joints"]]
        acc_idx = append_accessor(doc, binary, new_ibms, "MAT4")
        doc["bufferViews"][doc["accessors"][acc_idx]["bufferView"]].pop("target", None)
        skin["inverseBindMatrices"] = acc_idx

    add_halo_follow(doc, binary)
    return retarget_info


def add_halo_follow(doc: dict, binary: bytearray) -> None:
    """Recenter the mesh for the same damped halo follower used by SD students."""
    nodes = doc["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    worlds = compute_node_worlds(nodes, parent)
    i = next(i for i, n in enumerate(nodes) if n.get("name") == "Plana_Original_Halo")
    head = parent[i]
    root = head
    while root in parent:
        root = parent[root]
    halo = nodes[i]
    attrs = doc["meshes"][halo["mesh"]]["primitives"][0]["attributes"]
    vertices = np.array(read_accessor(doc, binary, attrs["POSITION"]))
    center = (vertices.min(0) + vertices.max(0)) / 2
    vertices -= center
    a = append_accessor(doc, binary, vertices.tolist(), "VEC3")
    doc["accessors"][a].update(min=vertices.min(0).tolist(), max=vertices.max(0).tolist())
    attrs["POSITION"] = a
    world = worlds[i].copy()
    world[:3, 3] = (world @ np.r_[center, 1])[:3]
    local = np.linalg.inv(worlds[root]) @ world
    offset = np.linalg.inv(worlds[head]) @ world
    nodes[head]["children"].remove(i)
    nodes[root]["children"].append(i)
    halo["translation"] = local[:3, 3].tolist()
    halo["rotation"] = Rotation.from_matrix(local[:3, :3]).as_quat().tolist()
    reach = np.array([0.022, 0.055, 0.052])
    doc["scenes"][0]["extras"]["BA_halo_follow"] = {
        "node": i, "target": head, "offset": offset[:3, 3].tolist(),
        "rotation": Rotation.from_matrix(offset[:3, :3]).as_quat().tolist(),
        "minOffset": (offset[:3, 3] - reach).tolist(), "maxOffset": (offset[:3, 3] + reach).tolist(),
        "positionPower": 0.16, "rotationPower": 0.10, "fixYRotation": False,
    }


# ---------------------------------------------------------------------------
# 2. Baked colour layers for the unlit desktop renderer
# ---------------------------------------------------------------------------

def sd_vertex_colours(material, original, position, normals, weights):
    """Linear multipliers in rest space so highlights stay on the moving locks."""
    x, y, z = position.T
    nx, ny, nz = normals.T
    side = np.abs(nx)
    if material.endswith("_Hair"):
        root = smoothstep(0.48, 0.83, y)
        inner = smoothstep(-0.05, 0.48, nz) * smoothstep(-0.02, -0.15, z)
        shade = 0.47 * smoothstep(0.15, 0.87, side) + 0.45 * smoothstep(0.22, -0.45, ny)
        shade += 0.36 * (1 - root) + 0.62 * inner
        # A soft, broken sheen across the crown. Cooler edges distinguish
        # the white ribbons and silver hair, with pink reflected at the ends.
        sheen = np.exp(-((y + HEAD_DROP - 0.818 + 0.025 * np.cos(19*x)) / 0.023)**2)
        sheen *= 0.4 + 0.6 * np.cos(x * 46)**2
        colour = [0.98, 1.0, 1.064] - np.clip(shade[:, None], 0, 1.25) * [0.235, 0.213, 0.105]
        colour += sheen[:, None] * [0.19, 0.17, 0.105]
        colour += smoothstep(0.39, 0.11, y)[:, None] * [0.145, -0.04, -0.008]
        colour -= weights["braid"][:, None] * [0.089, 0.077, 0.02]
        return colour

    # Separate coat, uniform and tights even without dynamic lighting.
    legs = weights["leg_L"] + weights["leg_R"]
    sleeves = weights["arm_L"] + weights["arm_R"]
    skirt = weights["skirt"]
    light = nx * -0.24 + ny * 0.74 + nz * 0.45
    shade = smoothstep(0.17, -0.08, light)
    value = 1.1 - 0.29 * shade + 0.45 * smoothstep(0.33, 0.81, light)
    # Follow the existing pleats and cuff boundaries, keeping the coat dark.
    folds = np.cos(14 * np.arctan2(x, z - 0.03) + 0.35)
    value += skirt * (0.38 + 0.19 * folds * smoothstep(0.42, 0.27, y))
    value += 0.29 * sleeves
    value += 0.56 * sleeves * smoothstep(0.47, 0.51, np.abs(original[:, 0]))
    value += 0.46 * weights["coat_body"] * smoothstep(0.044, 0.086, z)
    value += 0.45 * legs * np.exp(-((original[:, 1] - 0.09) / 0.022)**2)
    value += legs * (0.72 + 0.5 * smoothstep(0.05, 0.16, y) - 0.72 * smoothstep(0.17, 0.27, y))
    value -= 0.38 * weights["coat_body"] * smoothstep(0.015, -0.092, z)
    value = np.where(y > 0.68, 1.0 - 0.24 * shade, value)
    value = np.where((original[:,1] < 0.034) & (legs > 0.8), 0.78, value)
    return value[:, None] * [1.0, 1.025, 1.085]


def replace_image_png(doc: dict, binary: bytearray, image_idx: int, pil_img: Image.Image) -> None:
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG", optimize=True)
    raw = buf.getvalue()
    view_idx = append_view(doc, binary, raw)
    doc["images"][image_idx]["bufferView"] = view_idx
    doc["images"][image_idx]["mimeType"] = "image/png"


def read_image_pil(doc: dict, binary: bytearray, image_idx: int) -> Image.Image:
    img_def = doc["images"][image_idx]
    view = doc["bufferViews"][img_def["bufferView"]]
    off = view.get("byteOffset", 0)
    raw = bytes(binary[off : off + view["byteLength"]])
    return Image.open(io.BytesIO(raw)).convert("RGBA")


def polish_sd_textures(doc: dict, binary: bytearray) -> None:
    """Warm Plana's pale gray skin into BA SD luminous porcelain-peach (like Miyako),
    paint soft warm rosy cheek blush + crisp closed-lip chibi mouth line, and round her SD irises."""
    face_mat = next(m for m in doc["materials"] if m.get("name") == "Plana_Original_Face")
    face_tex_idx = face_mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    face_img_idx = doc["textures"][face_tex_idx]["source"]

    face_img = read_image_pil(doc, binary, face_img_idx)
    w, h = face_img.size

    # Keep the shadow colours, lashes and teeth out of the skin adjustment.
    farr = np.array(face_img, dtype=np.float32)
    skin_mask = (farr[:, :, 0] > 195) & (farr[:, :, 1] > 185) & (farr[:, :, 2] > 185)
    # Exclude top-right teeth white square (u > 0.88, v < 0.22)
    yy, xx = np.mgrid[0:h, 0:w]
    teeth_box = (xx > int(0.88 * w)) & (yy < int(0.22 * h))
    warm_mask = skin_mask & (~teeth_box)
    farr[warm_mask, 0] = np.clip(farr[warm_mask, 0] + 7.0, 0, 255)
    farr[warm_mask, 1] = np.clip(farr[warm_mask, 1] - 4.0, 0, 255)
    farr[warm_mask, 2] = np.clip(farr[warm_mask, 2] - 10.0, 0, 255)
    face_img = Image.fromarray(farr.astype(np.uint8), mode="RGBA")

    # 2. Soft warm coral-rose BA SD cheek blush ovals right below outer lower eyes.
    #    Blur an "L" alpha mask only (never an RGBA (0,0,0,0) image, which bleeds black RGB into the feather!)
    blush_alpha = Image.new("L", (w, h), 0)
    adraw = ImageDraw.Draw(blush_alpha)
    for cu in (0.252, 0.635):
        cx = cu * w
        cy = 0.484 * h
        rx = 0.074 * w
        ry = 0.041 * h
        adraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=80)
        adraw.ellipse([cx - rx * 0.56, cy - ry * 0.54, cx + rx * 0.56, cy + ry * 0.54], fill=119)

    blush_alpha = blush_alpha.filter(ImageFilter.GaussianBlur(radius=w * 0.025))
    alpha_arr = np.array(blush_alpha, dtype=np.uint8)
    valid_cheek = (xx >= int(0.13 * w)) & (xx <= int(0.76 * w)) & (yy >= int(0.42 * h)) & (yy <= int(0.61 * h))
    alpha_arr[~valid_cheek] = 0
    blush_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    blush_rgba[:, :, 0] = 255
    blush_rgba[:, :, 1] = 142
    blush_rgba[:, :, 2] = 152
    blush_rgba[:, :, 3] = alpha_arr
    face_img = Image.alpha_composite(face_img, Image.fromarray(blush_rgba, mode="RGBA"))

    # Short cheek hatches in the same UV region as the blush.
    slash_alpha = Image.new("L", (w, h), 0)
    sdraw = ImageDraw.Draw(slash_alpha)
    for cu in (0.252, 0.635):
        cx, cy = cu * w, 0.478 * h
        for dx_off in (-7.0, 0.0, 7.0):
            sdraw.line([(cx + dx_off + 1.5, cy - 4.5), (cx + dx_off - 1.5, cy + 4.5)], fill=86, width=2)
    slash_alpha = slash_alpha.filter(ImageFilter.GaussianBlur(radius=0.7))
    slash_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    slash_rgba[:, :, :3] = (246, 120, 136)
    slash_rgba[:, :, 3] = np.array(slash_alpha, dtype=np.uint8)
    face_img = Image.alpha_composite(face_img, Image.fromarray(slash_rgba, mode="RGBA"))

    # Define the lip seam without covering the animated mouth opening.
    mouth_alpha = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mouth_alpha)
    mx0, mx1 = 0.42 * w, 0.467 * w
    my = 0.5715 * h
    mdraw.line([(mx0, my - 0.3), (0.5 * (mx0 + mx1), my + 0.6), (mx1, my - 0.3)], fill=230, width=3)
    mouth_alpha = mouth_alpha.filter(ImageFilter.GaussianBlur(radius=0.45))
    mouth_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    mouth_rgba[:, :, :3] = (150, 85, 101)
    mouth_rgba[:, :, 3] = np.array(mouth_alpha, dtype=np.uint8)
    face_img = Image.alpha_composite(face_img, Image.fromarray(mouth_rgba, mode="RGBA"))

    replace_image_png(doc, binary, face_img_idx, face_img)

    # --- Polish tex_7 (Eyes iris texture, 512x512) ---
    eye_mat = next(m for m in doc["materials"] if m.get("name") == "Plana_Original_Eyes")
    eye_tex_idx = eye_mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    eye_img_idx = doc["textures"][eye_tex_idx]["source"]

    eye_img = read_image_pil(doc, binary, eye_img_idx)
    ew, eh = eye_img.size
    earr = np.array(eye_img, dtype=np.float32)

    # Deep upper lash shade and a more saturated pupil at desktop size.
    earr[:, :, :3] = np.clip((earr[:, :, :3] - 92) * 1.17 + 90, 0, 255)
    out_earr = earr.copy()
    grid_y, grid_x = np.mgrid[0:eh, 0:ew].astype(np.float32)
    for cu in (0.246, 0.738):
        cx = cu * ew
        cy = 0.395 * eh
        rx = 0.14 * ew
        ry = 0.20 * eh
        norm_r2 = ((grid_x - cx) / rx) ** 2 + ((grid_y - cy) / ry) ** 2
        w_warp = np.exp(-1.6 * norm_r2) * (norm_r2 < 1.35)
        src_x = cx + (grid_x - cx) / (1.0 + 0.65 * w_warp)
        x0 = np.clip(np.floor(src_x).astype(int), 0, ew - 1)
        x1 = np.clip(x0 + 1, 0, ew - 1)
        fx = (src_x - x0)[:, :, None]
        yi = np.arange(eh)[:, None]
        sampled = (1.0 - fx) * earr[yi, x0] + fx * earr[yi, x1]
        mask = w_warp > 0.01
        out_earr[mask] = sampled[mask]

    eye_polished = Image.fromarray(np.clip(out_earr, 0, 255).astype(np.uint8), mode="RGBA")

    hl = Image.new("RGBA", (ew, eh), (0, 0, 0, 0))
    hdraw = ImageDraw.Draw(hl)
    for cu in (0.246, 0.738):
        cx = cu * ew
        hdraw.ellipse([cx - 0.11 * ew, 0.49 * eh, cx + 0.11 * ew, 0.614 * eh], fill=(253, 217, 237, 54))
        sx, sy = cx + 0.074 * ew, 0.252 * eh
        hdraw.ellipse([sx - 12, sy - 13, sx + 12, sy + 13], fill=(255, 255, 255, 242))
        px, py = cx - 0.082 * ew, 0.468 * eh
        hdraw.ellipse([px - 4.0, py - 4.5, px + 4.0, py + 4.5], fill=(255, 255, 255, 205))

    eye_polished = Image.alpha_composite(eye_polished, hl)
    replace_image_png(doc, binary, eye_img_idx, eye_polished)


# ---------------------------------------------------------------------------
# 3. Retarget the Shittim and SD clips
# ---------------------------------------------------------------------------

def continuous_quats(values: np.ndarray) -> np.ndarray:
    # q and -q describe one pose. Interpolate along the short arc even when
    # a matrix conversion changes hemisphere halfway through a clip.
    dots = np.sum(values[1:] * values[:-1], axis=1)
    signs = np.cumprod(np.where(dots < 0, -1, 1))
    return values * np.r_[1, signs][:, None]


def sample_track(doc: dict, binary: bytearray, track: dict | None, default: list[float], times: np.ndarray) -> np.ndarray:
    if track is None:
        return np.tile(np.asarray(default, dtype=float), (len(times), 1))
    times_in = np.asarray(read_accessor(doc, binary, track["input"]), dtype=float).ravel()
    values = np.asarray(read_accessor(doc, binary, track["output"]), dtype=float)
    interp = track.get("interpolation", "LINEAR")
    if interp == "CUBICSPLINE":
        if len(times_in) == 1:
            val = np.tile(values[1], (len(times), 1))
        else:
            left = np.clip(np.searchsorted(times_in, times, side="right") - 1, 0, len(times_in) - 2)
            right = left + 1
            dt = np.maximum(1e-8, (times_in[right] - times_in[left]))[:, None]
            u = np.clip((times[:, None] - times_in[left, None]) / dt, 0.0, 1.0)
            val = (
                (2 * u**3 - 3 * u**2 + 1) * values[3 * left + 1]
                + (u**3 - 2 * u**2 + u) * dt * values[3 * left + 2]
                + (-2 * u**3 + 3 * u**2) * values[3 * right + 1]
                + (u**3 - u**2) * dt * values[3 * right]
            )
    elif interp == "STEP":
        idx = np.clip(np.searchsorted(times_in, times, side="right") - 1, 0, len(times_in) - 1)
        val = values[idx]
    else:
        if len(times_in) == 1:
            val = np.tile(values[0], (len(times), 1))
        else:
            if values.shape[1] == 4:
                values = continuous_quats(values)
            val = np.column_stack([np.interp(times, times_in, v) for v in values.T])
    if val.shape[1] == 4:
        norms = np.linalg.norm(val, axis=1, keepdims=True)
        val = val / np.maximum(norms, 1e-8)
    return val


def eval_clip_worlds(doc: dict, binary: bytearray, nodes: list[dict], parent: dict[int, int], anim: dict, times: np.ndarray) -> dict[int, np.ndarray]:
    tracks = {(c["target"]["node"], c["target"]["path"]): anim["samplers"][c["sampler"]] for c in anim["channels"]}
    n_t = len(times)
    worlds: dict[int, np.ndarray] = {}

    def get_w(i: int) -> np.ndarray:
        if i in worlds:
            return worlds[i]
        nd = nodes[i]
        t_val = sample_track(doc, binary, tracks.get((i, "translation")), nd.get("translation", [0.0, 0.0, 0.0]), times)
        r_val = sample_track(doc, binary, tracks.get((i, "rotation")), nd.get("rotation", [0.0, 0.0, 0.0, 1.0]), times)
        s_val = sample_track(doc, binary, tracks.get((i, "scale")), nd.get("scale", [1.0, 1.0, 1.0]), times)
        loc = np.tile(np.eye(4), (n_t, 1, 1))
        loc[:, :3, :3] = Rotation.from_quat(r_val).as_matrix() * s_val[:, None, :]
        loc[:, :3, 3] = t_val
        worlds[i] = (get_w(parent[i]) @ loc) if i in parent else loc
        return worlds[i]

    for idx in range(len(nodes)):
        get_w(idx)
    return worlds


def write_anim_channel(doc: dict, binary: bytearray, anim: dict, time_acc: int, node_idx: int, path: str, values: np.ndarray) -> None:
    if path == "rotation":
        values = continuous_quats(values)
    kind = "VEC4" if path == "rotation" else "VEC3"
    out_acc = append_accessor(doc, binary, values.tolist(), kind)
    doc["bufferViews"][doc["accessors"][out_acc]["bufferView"]].pop("target", None)
    sampler_idx = len(anim["samplers"])
    anim["samplers"].append({"input": time_acc, "output": out_acc, "interpolation": "LINEAR"})
    anim["channels"].append({"sampler": sampler_idx, "target": {"node": node_idx, "path": path}})


def stance_roll(dx, dy, target_x):
    """Rotate a downward leg segment to a lateral offset at fixed length."""
    return np.arcsin(target_x / np.hypot(dx, dy)) - np.arctan2(dx, -dy)


def retarget_shittim_animations(
    orig_doc: dict,
    orig_bin: bytearray,
    doc: dict,
    binary: bytearray,
    retarget_info: dict[int, tuple[np.ndarray, np.ndarray, float]],
) -> None:
    nodes = doc["nodes"]
    orig_nodes = orig_doc["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    orig_parent = {c: i for i, n in enumerate(orig_nodes) for c in n.get("children", [])}
    by_name = {n.get("name"): i for i, n in enumerate(nodes) if n.get("name")}

    bip_idx = by_name["Bip001"]
    prop_letter = by_name["bone_prop_letter"]
    prop_sack = by_name["Bone089"]
    l_hand = by_name["Bip001 L Hand"]
    r_hand = by_name["Bip001 R Hand"]
    l_clav = by_name["Bip001 L Clavicle"]
    r_clav = by_name["Bip001 R Clavicle"]

    idle_orig = next(a for a in orig_doc["animations"] if "_Idle--" in a["name"])
    w_idle0 = eval_clip_worlds(orig_doc, orig_bin, orig_nodes, orig_parent, idle_orig, np.array([0.0]))
    bip_idle0_orig = w_idle0[bip_idx][0, :3, 3].copy()

    turn_y = Rotation.from_rotvec([0.0, -0.43, 0.0])
    turn_y_mat = turn_y.as_matrix()

    # Lower the envelope to clear the chin of the larger head.
    arm_drop_chest = Rotation.from_rotvec([0.0, 0.0, np.deg2rad(26.0)])

    for ai, anim in enumerate(doc["animations"]):
        orig_anim = orig_doc["animations"][ai]
        duration = max(orig_doc["accessors"][s["input"]]["max"][0] for s in orig_anim["samplers"])
        n_frames = max(2, int(np.ceil(60.0 * duration)) + 1)
        times = np.linspace(0.0, duration, n_frames)

        orig_worlds = eval_clip_worlds(orig_doc, orig_bin, orig_nodes, orig_parent, orig_anim, times)
        orig_hand_mid = 0.5 * (orig_worlds[l_hand][:, :3, 3] + orig_worlds[r_hand][:, :3, 3])

        override_pairs = {
            (bip_idx, "translation"),
            (bip_idx, "rotation"),
            (prop_letter, "translation"),
            (prop_letter, "rotation"),
            (prop_sack, "translation"),
            (prop_sack, "rotation"),
            (l_clav, "rotation"),
            (r_clav, "rotation"),
        }
        for side in ("L", "R"):
            for segment in ("Thigh", "Calf"):
                override_pairs.add((by_name[f"Bip001 {side} {segment}"], "rotation"))
        kept_channels = []
        updated_samplers: dict[tuple[int, int, str], int] = {}

        for ch in anim["channels"]:
            ni = ch["target"]["node"]
            path = ch["target"]["path"]
            if (ni, path) in override_pairs:
                continue
            if path == "translation" and ni in retarget_info:
                s_idx = ch["sampler"]
                sampler = dict(anim["samplers"][s_idx])
                interp = sampler.get("interpolation", "LINEAR")
                cache_key = (sampler["output"], ni, interp)
                if cache_key not in updated_samplers:
                    vals = np.asarray(read_accessor(doc, binary, sampler["output"]), dtype=float)
                    orig_t, new_t, dscale = retarget_info[ni]
                    if interp == "CUBICSPLINE":
                        out_vals = vals.copy()
                        out_vals[0::3] = vals[0::3] * dscale
                        out_vals[1::3] = new_t[None, :] + (vals[1::3] - orig_t[None, :]) * dscale
                        out_vals[2::3] = vals[2::3] * dscale
                    else:
                        out_vals = new_t[None, :] + (vals - orig_t[None, :]) * dscale
                    out_acc = append_accessor(doc, binary, out_vals.tolist(), "VEC3")
                    doc["bufferViews"][doc["accessors"][out_acc]["bufferView"]].pop("target", None)
                    sampler["output"] = out_acc
                    new_s_idx = len(anim["samplers"])
                    anim["samplers"].append(sampler)
                    updated_samplers[cache_key] = new_s_idx
                ch = {"sampler": updated_samplers[cache_key], "target": ch["target"]}
            kept_channels.append(ch)

        anim["channels"] = kept_channels

        time_acc = append_accessor(doc, binary, times[:, None].tolist(), "SCALAR")
        doc["accessors"][time_acc].update(min=[0.0], max=[float(duration)])
        doc["bufferViews"][doc["accessors"][time_acc]["bufferView"]].pop("target", None)

        orig_tracks = {(c["target"]["node"], c["target"]["path"]): orig_anim["samplers"][c["sampler"]] for c in orig_anim["channels"]}

        hip_height = retarget_info[bip_idx][1][1]
        s_root = hip_height / 0.937
        bip_orig_pos = orig_worlds[bip_idx][:, :3, 3]
        bip_orig_rot = Rotation.from_matrix(orig_worlds[bip_idx][:, :3, :3])

        rel_xz = bip_orig_pos - bip_idle0_orig[None, :]
        unrot_new_bip = np.column_stack([
            s_root * rel_xz[:, 0],
            hip_height + s_root * (bip_orig_pos[:, 1] - 0.937),
            s_root * rel_xz[:, 2],
        ])
        new_bip_pos = unrot_new_bip @ turn_y_mat.T
        # The NPC timeline enters from below and exits sideways. Ease its
        # travel near the edge of the pet's local viewport.
        travel = new_bip_pos - [0, hip_height, 0]
        limits = np.array([0.245, 0.098, 0.205])
        new_bip_pos = limits * np.tanh(travel / limits) + [0, hip_height, 0]
        new_bip_rot = (turn_y * bip_orig_rot).as_quat()

        write_anim_channel(doc, binary, anim, time_acc, bip_idx, "translation", new_bip_pos)
        write_anim_channel(doc, binary, anim, time_acc, bip_idx, "rotation", new_bip_rot)

        for clav_idx in (l_clav, r_clav):
            q_orig = sample_track(
                orig_doc,
                orig_bin,
                orig_tracks.get((clav_idx, "rotation")),
                orig_nodes[clav_idx].get("rotation", [0, 0, 0, 1]),
                times,
            )
            q_new = (arm_drop_chest * Rotation.from_quat(q_orig)).as_quat()
            write_anim_channel(doc, binary, anim, time_acc, clav_idx, "rotation", q_new)

        # These clips lean from the pelvis with the legs in a shared fixed
        # pose. Work in pelvis space (Z across, X up) so the entrance and
        # exit retain that lean. Keep extra room for the staggered shoes.
        for side, sign in (("L", 1), ("R", -1)):
            thigh, calf = (by_name[f"Bip001 {side} {bone}"] for bone in ("Thigh", "Calf"))
            # Both source tracks are constant, with just the two end keys.
            leg_time = orig_tracks[(thigh, "rotation")]["input"]
            leg_times = np.array(read_accessor(orig_doc, orig_bin, leg_time)).ravel()
            upper, lower = (Rotation.from_quat(sample_track(
                orig_doc, orig_bin, orig_tracks[(j, "rotation")], orig_nodes[j]["rotation"], leg_times
            )) for j in (thigh, calf))
            dy, _, dx = upper.apply(nodes[calf]["translation"]).T
            offset = sign * 0.061 - nodes[thigh]["translation"][2]
            tucked = Rotation.from_euler("y", stance_roll(dx, dy, offset)) * upper
            # Cancel the thigh correction at the knee to preserve foot tilt.
            shin = tucked.inv() * upper * lower
            write_anim_channel(doc, binary, anim, leg_time, thigh, "rotation", tucked.as_quat())
            write_anim_channel(doc, binary, anim, leg_time, calf, "rotation", shin.as_quat())

        new_worlds = eval_clip_worlds(doc, binary, nodes, parent, anim, times)
        new_hand_mid = 0.5 * (new_worlds[l_hand][:, :3, 3] + new_worlds[r_hand][:, :3, 3])

        for prop_idx in (prop_letter, prop_sack):
            orig_p_pos = orig_worlds[prop_idx][:, :3, 3]
            orig_p_rot = Rotation.from_matrix(orig_worlds[prop_idx][:, :3, :3])
            offset_orig = orig_p_pos - orig_hand_mid
            offset_rot = (PROP_SCALE * offset_orig) @ turn_y_mat.T
            clearance = np.array([0.0, -0.026, 0.022])[None, :]
            # Preserve the hand-off but keep the released letter within reach.
            separation = offset_rot - offset_rot[:1]
            limit = np.array([0.48, 0.50, 0.42])
            new_p_pos = new_hand_mid + offset_rot[:1] + limit * np.tanh(separation / limit) + clearance
            new_p_rot = (turn_y * orig_p_rot).as_quat()
            write_anim_channel(doc, binary, anim, time_acc, prop_idx, "translation", new_p_pos)
            write_anim_channel(doc, binary, anim, time_acc, prop_idx, "rotation", new_p_rot)

        # Drop old timeline samplers superseded by the new tracks.
        used = sorted({c["sampler"] for c in anim["channels"]})
        remap = {old: new for new, old in enumerate(used)}
        anim["samplers"] = [anim["samplers"][i] for i in used]
        for c in anim["channels"]:
            c["sampler"] = remap[c["sampler"]]


class SdSourceRig:
    def __init__(self, path: Path):
        self.doc, self.bin = load(path)
        self.nodes = self.doc["nodes"]
        self.parent = {c: i for i, n in enumerate(self.nodes) for c in n.get("children", [])}
        self.byname = {n.get("name"): i for i, n in enumerate(self.nodes) if n.get("name")}
        self.bind = compute_node_worlds(self.nodes, self.parent)
        self.bind_r = {i: self._pure_rot(m) for i, m in self.bind.items()}

    @staticmethod
    def _pure_rot(mat: np.ndarray) -> np.ndarray:
        r = mat[:3, :3].copy()
        r /= np.maximum(np.linalg.norm(r, axis=0, keepdims=True), 1e-8)
        return r

    def find_clip(self, substr: str) -> dict:
        return next(a for a in self.doc["animations"] if substr in a["name"])

    def clip_duration(self, anim: dict) -> float:
        return float(max(self.doc["accessors"][s["input"]]["max"][0] for s in anim["samplers"]))


def smooth_cycle(values: np.ndarray, sigma: float, delay: int = 0) -> np.ndarray:
    """Filter the unique samples on a circle. Duplicate t=0 only after filtering."""
    loop = gaussian_filter1d(values[:-1], sigma, axis=0, mode="wrap")
    loop = np.roll(loop, delay, axis=0)
    return np.concatenate([loop, loop[:1]])


def body_motion(rig, clip, times, mode, bind):
    """Transfer one complete pose per frame, preserving shoulder/hip counter-rotation."""
    src = eval_clip_worlds(rig.doc, rig.bin, rig.nodes, rig.parent, clip, times % rig.clip_duration(clip))
    def position(name):
        return src[rig.byname["Bip001 " + name]][:, :3, 3]

    def delta(name):
        i = rig.byname["Bip001 " + name]
        rot = Rotation.from_matrix(src[i][:, :3, :3] @ rig.bind_r[i].T)
        sigma = 1.85 if name.endswith(("Foot", "Toe0")) else 1.28 if mode == "walk" else 1.7
        return smooth_cycle(rot.as_rotvec(), sigma)

    pelvis = delta("Pelvis")
    chest = delta("Spine1")
    head = delta("Head")
    neck = delta("Neck")
    scale = bind["Bip001"][1] / rig.bind[rig.byname["Bip001 Pelvis"]][1, 3]
    root = smooth_cycle(position("Pelvis"), 1.3) * scale
    if mode == "pickup":
        # The donor hunches over a large prop. Unfold the upper back and
        # pivot the swing under the shoulders, keeping the feet dangling.
        root[:, 0] *= 0.80
        root[:, 1] -= 0.064
        root[:, 2] -= 0.086
        pelvis[:, 0] *= 0.25
        chest[:, 0] *= 0.23
        neck[:, 0] *= 0.24
        head[:, 0] -= np.deg2rad(13)
    elif mode in ("idle", "cafe_blink"):
        root[:, 0] += 0.008
        root[:, 2] -= 0.011
        # A slight gaze shift over the two breaths in the idle cycle.
        phase = 2 * np.pi * times / times[-1]
        head[:, 1] += np.deg2rad(3.1) * np.sin(phase) * np.sin(phase/2)**2
        head[:, 0] += np.deg2rad(1.55) * (1 - np.cos(phase*2)) / 2
        head[:, 2] += np.deg2rad(2.6) * (1 - np.cos(phase)) / 2
    elif mode == "interact":
        root[:, 2] -= 0.003
        head[:, 0] *= 0.84
        chest[:, 0] *= 0.85

    # Interpolate the two-segment source spine over the NPC's three pivots.
    hip = Rotation.from_rotvec(pelvis)
    bend = (Rotation.from_rotvec(chest) * hip.inv()).as_rotvec()
    motion = {"Bip001 Pelvis": hip, "Bip001 Neck": Rotation.from_rotvec(neck),
              "Bip001 Head": Rotation.from_rotvec(head)}
    for k, suffix in enumerate(("", "1", "2"), 1):
        motion["Bip001 Spine" + suffix] = Rotation.from_rotvec(bend * (k / 3)) * hip

    for side, sign in (("L", 1), ("R", -1)):
        for bone in ("Clavicle", "UpperArm", "Forearm", "Hand", "Thigh", "Calf", "Foot", "Toe0"):
            key = side + " " + bone
            vec = delta(key)
            if bone == "UpperArm":
                vec[:, 2] += sign * np.deg2rad(4.5 if mode == "interact" else 2.5)
            if mode in ("idle", "cafe_blink", "interact") and bone in ("Thigh", "Calf", "Foot", "Toe0"):
                # Set the lateral position of each joint, not a common angle
                # for both leg segments. The NPC's rest pose splays the
                # thighs more than the shins. Keep the small breathing sway.
                vec -= vec.mean(axis=0)
                if bone in ("Thigh", "Calf"):
                    prefix = f"Bip001 {side} "
                    hip_x = bind[prefix + "Thigh"][0]
                    knee_x, ankle_x = sign * 0.052, sign * 0.058
                    child, offset = (("Calf", knee_x - hip_x) if bone == "Thigh"
                                     else ("Foot", ankle_x - knee_x))
                    dx, dy, _ = bind[prefix + child] - bind[prefix + bone]
                    vec[:, 2] += stance_roll(dx, dy, offset)
                else:
                    vec[:, 1] += sign * np.deg2rad(3.0)
            if mode == "walk" and bone in ("Thigh", "Calf"):
                vec[:, 2] += sign * np.deg2rad(3.8)
            if mode == "pickup":
                if bone in ("Thigh", "Calf"):
                    vec[:, 0] *= 0.55
                    vec[:, 2] += sign * np.deg2rad(2.5)
            rotation = Rotation.from_rotvec(vec)
            if mode == "pickup" and bone in ("Forearm", "UpperArm", "Hand"):
                # Roll the clasp forward from the donor's pitched rib cage.
                angle = {"UpperArm": -69, "Forearm": -37, "Hand": -26}[bone]
                rotation = Rotation.from_euler("x", angle, degrees=True) * rotation
            if mode == "interact" and bone == "Hand":
                rotation = Rotation.from_euler("y", -sign * 12, degrees=True) * rotation
            motion["Bip001 " + key] = rotation

    # Feet are measured in the new bind pose. Use heel and toe contact
    # points on both shoes to remove vertical drift after retargeting.
    if mode != "pickup":
        contacts = []
        for side in ("L", "R"):
            prefix = "Bip001 " + side + " "
            foot = root + hip.apply(bind[prefix+"Thigh"] - bind["Bip001 Pelvis"])
            for joint, child in (("Thigh", "Calf"), ("Calf", "Foot")):
                foot += motion[prefix+joint].apply(bind[prefix+child] - bind[prefix+joint])
            for z in (-0.024, 0.036, 0.085):
                sole = motion[prefix+"Foot"].apply([0, -0.049, z])
                contacts.append(foot[:, 1] + sole[:, 1])
        root[:, 1] -= smooth_cycle(np.min(contacts, axis=0), 1.05)
    return root, motion


def secondary_motion(motion, root, bind, mode):
    """Solve delayed world rotations, distributing the swing down each chain."""
    head = motion["Bip001 Head"].as_rotvec()
    torso = motion["Bip001 Spine1"].as_rotvec()
    waist = motion["Bip001 Spine"].as_rotvec()
    # Inertial response to the lateral swing and step impacts. All clips
    # are sampled at 60 Hz, including the warm-up across the loop boundary.
    velocity = np.gradient(smooth_cycle(root, 2.0), axis=0) * 60
    velocity[[0, -1]] = (root[1] - root[-2]) * 30
    sway = np.zeros_like(root)
    sway[:, 2] = np.clip(-0.32 * velocity[:, 0], -0.18, 0.18)
    sway[:, 0] = np.clip(0.28 * velocity[:, 2] + 0.24 * velocity[:, 1], -0.09, 0.09)
    if mode == "walk":
        sway[:, 0] += 0.065
    if mode in ("idle", "cafe_blink"):
        sway[:, 0] += 0.58 * (torso[:, 0] - torso[:, 0].mean())

    def lag(base, depth, strength):
        follow = smooth_cycle(base, 1.3 + depth * 0.65, depth * 2)
        arc = follow - base
        arc[:, 0] -= strength * follow[:, 0]
        arc[:, 2] -= 0.35 * strength * follow[:, 2]
        arc += smooth_cycle(sway, 1 + 0.8 * depth, depth) * strength
        return Rotation.from_rotvec(arc) * Rotation.from_rotvec(base)

    for name in bind:
        if name.startswith(("bone_hair_", "Bone_coat_", "bone_skirt_", "bone_ribbon_")):
            suffix = name.split("_")[-1]
            if not suffix.isdigit() or int(suffix) < 1:
                continue
            depth = int(suffix)
            if name.startswith(("bone_hair_B", "bone_hair_T_")):
                if name.startswith("bone_hair_T_"):
                    continue  # skull cap
                motion[name] = lag(head, depth, [0, 0.29, 0.56, 0.78, 0.91][depth])
            elif name.startswith("bone_hair_"):
                # Short locks, the braid and bow trail by a few frames only.
                strength = 0.13 if "_D_" in name or "ribbon" in name else 0.035
                tip = smooth_cycle(head, 1.5, depth + 1) - head
                motion[name] = Rotation.from_rotvec(strength*(tip + sway)) * motion["Bip001 Head"]
            elif name.startswith("Bone_coat_"):
                strength = [0, 0.20, 0.63, 0.82, 0.94, 0.96][depth]
                motion[name] = lag(torso, depth, strength)
            elif name.startswith("bone_skirt_"):
                # Give the leading knee clearance without lifting the back.
                direction = name.split("_")[2]
                thigh = [motion[f"Bip001 {s} Thigh"].as_rotvec()[:, 0] for s in ("L", "R") if s in direction or direction == "F"]
                lead = np.minimum(0, np.min(thigh, axis=0))
                swing = smooth_cycle(lead, 1.6) * smoothstep(1, 4, depth) * (0.75 if "F" in direction else 0.25)
                motion[name] = Rotation.from_euler("x", swing) * lag(waist, depth, 0.55)
            elif name.startswith("bone_ribbon_"):
                motion[name] = lag(torso, depth, depth * 0.09)


def add_face(doc, binary, anim, time_acc, times, mode, nodes, names, parent):
    """Sample the NPC lids at the same instants as the closed-face switches."""
    smile = mode == "interact"
    centers = {"idle": [2.06, 5.69], "cafe_blink": [0.48], "pickup": [1.14, 3.94]}.get(mode, [])
    if smile:
        source = "_Smile--"
        sample_times = np.interp(times, [0, 0.32, 0.51, 1.71, 1.92, times[-1]], [0, 1/30, 0.17, 0.7, 26/30, 1.5])
        closed = [(0.32, 1.92)]
    elif centers:
        source = "_Blink--"
        distance = times - np.asarray(centers)[np.argmin(np.abs(times[:, None] - centers), axis=1)]
        # Return to the same open-eye pose between events. A nearest-event
        # time jump must never reset the pupils halfway through a breath.
        sample_times = np.clip(distance + 59/30, 1.65, 2.31)
        blink_weight = smoothstep(0.35, 0.19, np.abs(distance))[:, None]
        closed = [(t-1/30, t+1/30) for t in centers]
    else:
        source, sample_times, closed = "_Idle--", times, []

    face = next(a for a in doc["animations"] if source in a["name"])
    head = names["Bip001 Head"]
    for channel in face["channels"]:
        idx, path = channel["target"]["node"], channel["target"]["path"]
        ancestor = idx
        while ancestor in parent and parent[ancestor] != head:
            ancestor = parent[ancestor]
        if parent.get(ancestor) != head or not nodes[ancestor]["name"].startswith("Bip001 "):
            continue
        sampler = face["samplers"][channel["sampler"]]
        vals = sample_track(doc, binary, sampler, [], sample_times)
        if path == "translation" and "eye" in nodes[idx]["name"].lower():
            rest = np.array(nodes[idx].get(path, [0, 0, 0]))
            vals = rest + (vals - rest) * 1.17
        if path == "scale" and np.allclose(vals, 1):
            continue
        if centers:
            # Fade the pose, never the time cursor. Rewinding through the
            # closed lids would create a second, one-frame blink.
            if path == "rotation":
                vals = continuous_quats(vals)
            vals = vals[0] + blink_weight * (vals - vals[0])
            if path == "rotation":
                vals = Rotation.from_quat(vals).as_quat()
        else:
            # Match both ends of the face track without touching the smile.
            amount = smoothstep(times[-1] - 0.3, times[-1], times)
            if path == "rotation":
                vals = continuous_quats(vals)
            vals += amount[:, None] * (vals[0] - vals[-1])
            if path == "rotation":
                vals = Rotation.from_quat(vals).as_quat()
        write_anim_channel(doc, binary, anim, time_acc, idx, path, vals)

    tracks = []
    always = {"Plana_Original_Halo", "Plana_Original_Body"}
    open_face = {"Plana_Original_Face", "Plana_Original_Eye01_Mesh"}
    shut_face = {"Plana_Original_FaceBase", "Plana_Original_FaceEmo03" if smile else "Plana_Original_FaceEmo02"}
    for i, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        name = node["name"]
        on = name in always or name in open_face
        keys = [[0, on]]
        if name in open_face or name in shut_face:
            for start, end in closed:
                keys.extend([[start, not on], [end, on]])
        tracks.append({"node": i, "keys": keys})
    doc["scenes"][0]["extras"]["BA_pet_visibility"]["clips"][anim["name"]] = tracks


def add_official_sd_animations(doc: dict, binary: bytearray) -> dict[str, str]:
    nodes = doc["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    names = {n["name"]: i for i, n in enumerate(nodes) if "name" in n}
    worlds = compute_node_worlds(nodes, parent)
    bind = {key: worlds[i][:3, 3] for key, i in names.items()}
    rest = {key: Rotation.from_matrix(worlds[i][:3, :3]) for key, i in names.items()}

    miyako = SdSourceRig(SD_MIYAKO / "model.glb")
    specs = [
        ("idle", "Cafe_Idle", miyako, "Cafe_Idle", 2),
        ("cafe_blink", "Cafe_Blink", miyako, "Cafe_Idle", 1),
        ("interact", "Cafe_Reaction", SdSourceRig(SD_MARI / "model.glb"), "Cafe_Reaction", 1),
        ("walk", "Cafe_Walk", miyako, "Cafe_Walk", 1),
        ("pickup", "Formation_Pickup", SdSourceRig(SD_ARIS / "model.glb"), "Formation_Pickup", 1),
    ]
    added = {}
    for mode, suffix, rig, reference, cycles in specs:
        clip = rig.find_clip(reference)
        duration = rig.clip_duration(clip) * cycles
        times = np.linspace(0, duration, round(60 * duration) + 1)
        root, motion = body_motion(rig, clip, times, mode, bind)
        if mode == "idle":
            neutral = {k: rot[0] for k, rot in motion.items()}
            standing = root[0].copy()
        if mode == "interact":
            # Ease the hands up from rest, then unfold all the way back.
            envelope = smoothstep(0, 0.40, times) * smoothstep(duration, duration - 0.45, times)
            root = standing + envelope[:, None] * (root - standing)
            for k, rot in motion.items():
                relative = (neutral[k].inv() * rot).as_rotvec()
                motion[k] = neutral[k] * Rotation.from_rotvec(envelope[:, None] * relative)
        secondary_motion(motion, root, bind, mode)
        name = "Plana_SD_" + suffix
        added[mode] = name
        anim = {"name": name, "samplers": [], "channels": []}
        time_acc = append_accessor(doc, binary, times[:, None].tolist(), "SCALAR")
        doc["accessors"][time_acc].update(min=[0.0], max=[duration])
        doc["bufferViews"][doc["accessors"][time_acc]["bufferView"]].pop("target", None)
        write_anim_channel(doc, binary, anim, time_acc, names["Bip001"], "translation", root)
        if mode in ("idle", "cafe_blink"):
            # Lengthen the upper torso slightly on the inhale, keeping the
            # shoulders, hands and collar on the same breathing cycle.
            spine = names["Bip001 Spine1"]
            inhale = 1 - np.cos(2*np.pi*times / rig.clip_duration(clip))
            distance = np.array(nodes[spine]["translation"])
            stretch = distance * (1 + 0.045 * inhale[:, None])
            write_anim_channel(doc, binary, anim, time_acc, spine, "translation", stretch)
        for bone, world_delta in motion.items():
            i = names[bone]
            ancestor = parent[i]
            while ancestor in parent and nodes[ancestor]["name"] not in motion:
                ancestor = parent[ancestor]
            parent_delta = motion.get(nodes[ancestor]["name"], Rotation.identity())
            base = Rotation.from_quat(nodes[i].get("rotation", [0, 0, 0, 1]))
            local = base * rest[bone].inv() * parent_delta.inv() * world_delta * rest[bone]
            write_anim_channel(doc, binary, anim, time_acc, i, "rotation", local.as_quat())

        # Retain all five fingers. The SD donor has only three digit chains
        # and its axes differ from Plana's. Curl in the palm frame instead.
        for side in ("L", "R"):
            palm = rest[f"Bip001 {side} Hand"]
            for finger in range(1, 5):
                digit = f"Bip001 {side} Finger{finger}"
                reach = palm.inv().apply(bind[digit + "2"] - bind[digit])
                gather = np.arctan2(reach[2], reach[0]) * 0.90
                grip = 0.34 if mode == "pickup" else 0.53
                if mode == "interact":
                    grip = 0.53 - 0.31 * envelope
                for segment, weight in (("", 1), ("1", 1.1), ("2", 0.56)):
                    key = digit + segment
                    i = names[key]
                    bend = np.broadcast_to(grip * weight, times.shape)
                    curl = Rotation.from_euler("z", bend)
                    if not segment:
                        curl = curl * Rotation.from_euler("y", gather)
                    offset = rest[key].inv() * palm
                    q = Rotation.from_quat(nodes[i]["rotation"]) * offset * curl * offset.inv()
                    write_anim_channel(doc, binary, anim, time_acc, i, "rotation", q.as_quat())
        add_face(doc, binary, anim, time_acc, times, mode, nodes, names, parent)
        compact_static_tracks(doc, binary, anim, duration)
        doc["animations"].append(anim)
    return added


def compact_static_tracks(doc, binary, anim, duration):
    """Avoid dense copies of the rest pose on the face and finger joints."""
    endpoints = append_accessor(doc, binary, [[0], [duration]], "SCALAR")
    doc["accessors"][endpoints].update(min=[0.0], max=[duration])
    doc["bufferViews"][doc["accessors"][endpoints]["bufferView"]].pop("target", None)
    channels, samplers = [], []
    for channel in anim["channels"]:
        sampler = anim["samplers"][channel["sampler"]]
        target = channel["target"]
        values = np.array(read_accessor(doc, binary, sampler["output"]))
        if np.max(np.abs(values - values[0])) < 1e-6:
            node = doc["nodes"][target["node"]]
            rest = node.get(target["path"])
            if rest is not None and np.allclose(rest, values[0], atol=1e-6):
                continue
            kind = doc["accessors"][sampler["output"]]["type"]
            output = append_accessor(doc, binary, values[[0, -1]].tolist(), kind)
            doc["bufferViews"][doc["accessors"][output]["bufferView"]].pop("target", None)
            sampler.update(input=endpoints, output=output)
        channel["sampler"] = len(samplers)
        channels.append(channel)
        samplers.append(sampler)
    anim.update(channels=channels, samplers=samplers)


def build_manifest(source_manifest: dict, added_clips: dict[str, str]) -> dict:
    orig_actions = source_manifest.get("actions", [])
    by_id = {a["id"]: a["clip"] for a in orig_actions}

    actions = [
        {"id": "idle", "label": "待机", "clip": added_clips["idle"], "category": "常用"},
        {"id": "interact", "label": "咖啡厅互动", "clip": added_clips["interact"], "category": "常用"},
        {"id": "walk", "label": "原地走路", "clip": added_clips["walk"], "category": "常用"},
        {"id": "pickup", "label": "编队提起", "clip": added_clips["pickup"], "category": "常用"},
        {"id": "cafe_blink", "label": "眨眼", "clip": added_clips["cafe_blink"], "category": "常用"},
        {"id": "shittim_idle", "label": "什亭信封 · 待机", "clip": by_id["idle"], "category": "常用"},
        {"id": "shittim_interact", "label": "什亭信封 · 回应", "clip": by_id["interact"], "category": "常用"},
        {"id": "smile", "label": "什亭信封 · 微笑", "clip": by_id["smile"], "category": "常用"},
        {"id": "blink", "label": "什亭信封 · 眨眼", "clip": by_id["blink"], "category": "编队与胜利"},
        {"id": "blink2", "label": "什亭信封 · 眨眼（二）", "clip": by_id["blink2"], "category": "编队与胜利"},
    ]
    for a in orig_actions:
        if a["id"].startswith("original_"):
            actions.append(dict(a))

    return {
        "id": TARGET.name,
        "name": "普拉娜 · SD",
        "model": "model.glb",
        "source": {
            "url": source_manifest["source"]["url"],
            "description": (
                "Custom SD adaptation of the local Plana NPC model with Miyako idle and walk, "
                "Mari reaction, Aris pickup, secondary hair and garment motion, and Shittim clips."
            ),
        },
        "scale": 1,
        "yaw": 0,
        "animations": {
            "idle": added_clips["idle"],
            "interact": added_clips["interact"],
        },
        "actions": actions,
        "aliases": ["Plana SD", "プラナ", "普拉娜小人"],
        "modelKind": "sd",
    }


def main() -> None:
    orig_doc, orig_bin = load(SOURCE / "model.glb")
    doc, binary = load(SOURCE / "model.glb")

    retarget_info = sculpt_geometry_and_skeleton(doc, binary)
    polish_sd_textures(doc, binary)
    retarget_shittim_animations(orig_doc, orig_bin, doc, binary, retarget_info)
    added_clips = add_official_sd_animations(doc, binary)

    sanitize_cubicspline_quat_tangents(doc, binary)
    binary = compact(doc, binary)

    TARGET.mkdir(parents=True, exist_ok=True)
    save(TARGET / "model.glb", doc, binary)

    source_manifest = json.loads((SOURCE / "character.json").read_text(encoding="utf-8"))
    manifest = build_manifest(source_manifest, added_clips)
    (TARGET / "character.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Built {TARGET / 'model.glb'} ({len(binary) / 1024:.1f} KB binary, {len(doc['animations'])} animations)")


if __name__ == "__main__":
    main()
