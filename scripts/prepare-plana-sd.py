"""Build an authentic Blue Archive SD chibi Plana package (npc_plana_sd).

Performs a weight-partitioned 3D bind-pose chibi sculpt (2.5-head-tall official
BA SD proportions, round peach/mochi face, wide expressive heterochromic chibi
eyes, warm porcelain-peach skin & rosy cheek blush, tailored A-line overcoat,
mid-thigh sailor skirt, straight plump chibi legs, chunky loafers, snug headband
bow, and proportional halo), updates inverseBindMatrices, normals, and OL_*
outline tangents via the exact finite-difference inverse-transpose Jacobian,
and retargets both official BA SD Cafe/Walk/Pickup animations and Plana's 8
authentic Shittim Gacha animations.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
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
# 1. 3D Chibi Anatomical & Clothing Diffeomorphism (v2 Official 2.5-Head Ratio)
# ---------------------------------------------------------------------------

class ChibiSculptor:
    """Smooth 3D spatial maps for each anatomical & clothing layer of Plana."""

    def __init__(self, nodes: list[dict], worlds: dict[int, np.ndarray]):
        by_name = {n.get("name"): i for i, n in enumerate(nodes) if n.get("name")}
        self.by_name = by_name

        self.head_orig = worlds[by_name["Bip001 Head"]][:3, 3].copy()
        self.neck_orig = worlds[by_name["Bip001 Neck"]][:3, 3].copy()
        self.pelvis_orig = worlds[by_name["Bip001 Pelvis"]][:3, 3].copy()

        # Arm bind-pose axes (L: +X, R: -X)
        self.arm_info: dict[str, tuple[np.ndarray, np.ndarray, float, np.ndarray]] = {}
        for side, sgn in (("L", 1.0), ("R", -1.0)):
            u0 = worlds[by_name[f"Bip001 {side} UpperArm"]][:3, 3].copy()
            h0 = worlds[by_name[f"Bip001 {side} Hand"]][:3, 3].copy()
            vec = h0 - u0
            length = float(np.linalg.norm(vec))
            axis = vec / length
            # Compact chibi shoulder position matching official BA SD torso
            u_target = np.array([sgn * 0.068, 0.544, -0.004], dtype=float)
            self.arm_info[side] = (u0, axis, length, u_target)

        # Head vertical spline (~2.45-head-tall chibi ratio: head+hair = 0.570..0.935 = 0.365m on 0.935m body):
        # Chin 1.4225 -> 0.572 (overlaps collar cleanly, short cute rounded chin!)
        # Mouth 1.468 -> 0.598
        # Eye bottom 1.5107 -> 0.625 (chin-to-eye = 0.053m)
        # Eye top 1.5657 -> 0.706 (eye height = 0.081m = 1.47x vertical, paired with +34% horizontal for round chibi eyes!)
        # Brow 1.595 -> 0.742
        # Skull top 1.7253 -> 0.876 (face height = 0.304m, width ~0.306m -> true 1:1 round chibi head!)
        # Hair crown 1.791 -> 0.935
        self.head_y_spline = PchipInterpolator(
            [1.340, 1.4225, 1.468, 1.5107, 1.5382, 1.5657, 1.595, 1.665, 1.7253, 1.795, 2.050],
            [0.525, 0.5720, 0.598, 0.6250, 0.6655, 0.7060, 0.742, 0.818, 0.8760, 0.938, 1.110],
        )

        # Body torso/leg vertical spline:
        # Soles 0.0 -> 0.0
        # Ankle (Foot) 0.1291 -> 0.048
        # Knee (Calf) 0.5573 -> 0.186
        # Hip (Pelvis/Thigh) 0.9370 -> 0.336 (balanced 1.09:1 thigh:calf!)
        # Spine 1.0359 -> 0.394, Spine1 1.1569 -> 0.452, Spine2 1.2769 -> 0.510
        # Neck 1.3794 -> 0.558
        # Head pivot 1.4748 -> 0.592
        self.body_y_spline = PchipInterpolator(
            [-0.05, 0.000, 0.060, 0.1291, 0.340, 0.5573, 0.750, 0.9370, 1.0359, 1.1569, 1.2769, 1.3794, 1.4748, 1.600],
            [-0.02, 0.000, 0.024, 0.0480, 0.116, 0.1860, 0.261, 0.3360, 0.3940, 0.4520, 0.5100, 0.5580, 0.5920, 0.650],
        )

        # Skirt vertical spline (cute BA SD mid-thigh pleated skirt hem at Y' = 0.226m, covering inner shorts & above 0.186m knees!)
        self.skirt_y_spline = PchipInterpolator(
            [0.450, 0.560, 0.750, 0.937, 1.050, 1.200],
            [0.196, 0.226, 0.282, 0.336, 0.400, 0.478],
        )

        # Coat vertical spline (tailored BA SD overcoat hem at Y' = 0.142m, mid-shin like Ibuki/Aris)
        self.coat_y_spline = PchipInterpolator(
            [0.050, 0.138, 0.550, 0.937, 1.157, 1.379, 1.480],
            [0.104, 0.144, 0.248, 0.336, 0.452, 0.558, 0.600],
        )

        # Smooth non-squashing long hair & side-braid vertical spline below head (y <= 1.44):
        # Preserves vertical proportion through collar/chest (1.44 -> 0.582, 1.28 -> 0.482, 1.10 -> 0.382)
        # so her right-side braid & pink hair-tie ring stay plump and 3D!
        self.hair_y_spline = PchipInterpolator(
            [0.250, 0.330, 0.650, 0.950, 1.150, 1.300, 1.440],
            [0.145, 0.175, 0.265, 0.345, 0.412, 0.495, 0.582],
        )

        self.ribbon_anchor_orig = np.array([-0.1445, 1.6907, -0.0146], dtype=float)
        # Seat ribbon knot directly onto the sculpted black headband from all 360-deg angles!
        self.ribbon_anchor_new = self.map_head(self.ribbon_anchor_orig[None, :])[0] + np.array([0.025, -0.017, 0.022])

    def map_head(self, pts: np.ndarray) -> np.ndarray:
        """Unified smooth 3D head/face/eyes/emo/FX/skull sculpt."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        y_new = self.head_y_spline(y)

        # 1. Round Peach / Mochi Chibi Head Contour (no flat box-jaw!):
        #    - Overall 1.11x chibi head width (~0.306m with ears, wider than chibi shoulders!)
        #    - Soft mochi cheek fullness peaking at mid-cheek (y ~ 1.478), tapering smoothly to chin (1.4225)
        #      so lower face forms a soft rounded peach oval (\___/) rather than a square box or sharp V!
        cheek_band = np.exp(-(((y - 1.478) / 0.046) ** 2))
        front_weight = smoothstep(-0.03, 0.045, z)
        dome_band = smoothstep(1.55, 1.66, y) * (1.0 - smoothstep(1.74, 1.81, y))

        # Tiny 2mm tip rounding ONLY at the very bottom point of V-chin (|x| < 0.020)
        chin_tip_soft = np.exp(-((x / 0.020) ** 2)) * (1.0 - smoothstep(1.422, 1.445, y)) * smoothstep(1.39, 1.422, y)
        y_new = y_new + 0.0022 * chin_tip_soft

        sx = 1.11 + 0.145 * cheek_band * (0.40 + 0.60 * front_weight) + 0.05 * dome_band
        x_new = x * sx

        # 2. Wide, Round Expressive BA SD Eye Sockets (+24% local horizontal widening on top of 1.11x base = ~1.37x wide,
        #    matching 1.47x vertical so the iris & eye socket stay round and expressive!)
        eye_y_w = smoothstep(1.488, 1.512, y) * (1.0 - smoothstep(1.564, 1.594, y))
        eye_z_w = smoothstep(0.028, 0.055, z)
        eye_w = eye_y_w * eye_z_w
        for sgn in (1.0, -1.0):
            cx = sgn * 0.057
            dx = x - cx
            local = np.exp(-((dx / 0.048) ** 2))
            x_new = x_new + eye_w * local * (0.23 * dx + sgn * 0.002)

        # 3. Lower ears slightly to align with chibi lower eye/cheek level
        ear_mask = (
            smoothstep(0.098, 0.118, np.abs(x))
            * (1.0 - smoothstep(0.03, 0.06, z))
            * smoothstep(1.46, 1.51, y)
            * (1.0 - smoothstep(1.58, 1.63, y))
        )
        y_new = y_new - 0.015 * ear_mask

        # 4. Depth (Z) sculpt: round chibi profile, delicate button nose, smooth mouth plane
        z0 = self.head_orig[2]
        z_base = -0.002 + 0.92 * (z - z0)

        nose_lip_zone = (
            np.exp(-((x / 0.040) ** 2))
            * smoothstep(1.426, 1.450, y)
            * (1.0 - smoothstep(1.520, 1.548, y))
            * smoothstep(0.068, 0.082, z)
        )
        protrusion = np.maximum(0.0, z - 0.070)
        z_new = z_base - 0.52 * protrusion * nose_lip_zone

        lip_zone = (
            np.exp(-((x / 0.028) ** 2))
            * smoothstep(1.448, 1.458, y)
            * (1.0 - smoothstep(1.476, 1.488, y))
            * smoothstep(0.082, 0.096, z)
        )
        z_new = z_new - 0.24 * np.maximum(0.0, z - 0.082) * lip_zone

        cheek_puff = (
            np.exp(-(((np.abs(x) - 0.062) / 0.032) ** 2))
            * cheek_band
            * smoothstep(0.025, 0.065, z)
        )
        z_new = z_new + 0.0085 * cheek_puff

        return np.column_stack([x_new, y_new, z_new])

    def map_hair_ribbon(self, pts: np.ndarray) -> np.ndarray:
        """Snug, cute chibi headband bow (~0.68x) seated directly on the black headband."""
        p = np.asarray(pts, dtype=float)
        rel = p - self.ribbon_anchor_orig[None, :]
        tilt = Rotation.from_rotvec([0.0, 0.0, -np.deg2rad(5.0)]).as_matrix()
        scaled = (rel * np.array([0.68, 0.64, 0.68])[None, :]) @ tilt.T
        return self.ribbon_anchor_new[None, :] + scaled

    def map_hair_strands(self, pts: np.ndarray) -> np.ndarray:
        """Seamless transition from head-sculpted bangs to chibi back hair (cleared behind coat!) & plump side braid."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        head_mapped = self.map_head(p)

        # Outward cheek clearance on front/side locks so mochi cheeks never clip bangs
        bang_cheek = (
            smoothstep(1.42, 1.45, y)
            * (1.0 - smoothstep(1.52, 1.56, y))
            * smoothstep(0.00, 0.045, z)
            * smoothstep(0.045, 0.075, np.abs(x))
        )
        head_mapped[:, 0] += np.sign(x) * 0.005 * bang_cheek
        head_mapped[:, 2] += 0.003 * bang_cheek

        # Lower hair flow (below Y = 1.44)
        y_low = self.hair_y_spline(np.minimum(y, 1.44))
        t_down = smoothstep(1.44, 0.40, y)
        sx_low = 1.08 - 0.24 * t_down
        sz_low = 0.92 - 0.14 * t_down
        x_low = x * sx_low
        z_low = -0.002 + (z - self.head_orig[2]) * sz_low

        # Critical fix: push long BACK hair (z < -0.02) backward in -Z behind the A-line overcoat
        # so pink hair tips never poke forward between her legs, while leaving front right side-braid (z > 0) in front!
        back_hair_mask = (1.0 - smoothstep(-0.05, 0.01, z)) * smoothstep(1.40, 0.75, y)
        z_low = z_low - 0.052 * back_hair_mask

        low_mapped = np.column_stack([x_low, y_low, z_low])

        # Smooth blend below y = 1.44
        w_low = smoothstep(1.44, 1.30, y)[:, None]
        return (1.0 - w_low) * head_mapped + w_low * low_mapped

    def map_torso_neck(self, pts: np.ndarray) -> np.ndarray:
        """Compact BA SD chibi torso & short neck."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        y_new = self.body_y_spline(y)
        t_hip = smoothstep(1.36, 0.94, y)
        sx = 0.57 + 0.06 * t_hip
        sz = 0.62 + 0.06 * t_hip

        w_neck = smoothstep(1.375, 1.435, y)
        sx = sx * (1.0 - w_neck) + 0.68 * w_neck
        sz = sz * (1.0 - w_neck) + 0.68 * w_neck

        z_center_orig = np.interp(y, [0.937, 1.157, 1.379, 1.475], [-0.0122, 0.0134, -0.0275, -0.0285])
        z_center_new = np.interp(y, [0.937, 1.157, 1.379, 1.475], [0.004, 0.012, -0.003, -0.002])

        return np.column_stack([x * sx, y_new, z_center_new + (z - z_center_orig) * sz])

    def map_skirt(self, pts: np.ndarray) -> np.ndarray:
        """Cute mid-thigh pleated chibi sailor skirt (hem at Y' ~ 0.246m, inner blue lining tucked cleanly)."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        y_new = self.skirt_y_spline(y)
        # In Plana's bind mesh, the back/inner royal-blue skirt lining hangs ~5cm lower than the front hem (0.56 vs 0.61).
        # Lift z < 0.035 smoothly so the back inner lining stays tucked cleanly behind the horizontal front skirt hem!
        back_lining = 1.0 - smoothstep(-0.015, 0.040, z)
        y_new = y_new + 0.032 * back_lining * (1.0 - smoothstep(0.55, 0.85, y))

        t_hem = smoothstep(1.00, 0.56, y)
        sx = 0.63 + 0.09 * t_hem
        sz = 0.68 + 0.10 * t_hem

        z_center_orig = np.interp(y, [0.56, 0.937, 1.157], [0.000, -0.0122, 0.0134])
        z_center_new = np.interp(y, [0.56, 0.937, 1.157], [0.006, 0.004, 0.012])

        return np.column_stack([x * sx, y_new, z_center_new + (z - z_center_orig) * sz])

    def map_coat_body(self, pts: np.ndarray) -> np.ndarray:
        """Tailored gentle A-line chibi black overcoat (hem Y' ~ 0.144m, compact width like Ibuki/Aris)."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]

        y_new = self.coat_y_spline(y)
        t_hem = smoothstep(1.32, 0.15, y)
        # Compact gentle A-line (0.57 at shoulders -> 0.67 at hem, NOT a wide 0.85 cape!)
        sx = 0.57 + 0.10 * t_hem
        sz = 0.62 + 0.12 * t_hem

        z_center_orig = np.interp(y, [0.14, 0.56, 0.937, 1.157, 1.379], [-0.010, -0.005, -0.0122, 0.0134, -0.0275])
        z_center_new = np.interp(y, [0.14, 0.56, 0.937, 1.157, 1.379], [-0.003, 0.002, 0.004, 0.012, -0.003])

        x_new = x * sx
        front_lapel = smoothstep(0.01, 0.06, z) * smoothstep(1.18, 0.60, y) * smoothstep(0.02, 0.08, np.abs(x))
        x_new = x_new + np.sign(x) * 0.009 * front_lapel

        return np.column_stack([x_new, y_new, z_center_new + (z - z_center_orig) * sz])

    def map_arm(self, pts: np.ndarray, side: str) -> np.ndarray:
        """Axis-aligned chibi arm, puffy coat sleeve, and plump rounded chibi hand/fingers."""
        p = np.asarray(pts, dtype=float)
        u0, axis, arm_len, u_target = self.arm_info[side]

        d = p - u0[None, :]
        ell = d @ axis
        d_perp = d - ell[:, None] * axis[None, :]

        wrist_blend = smoothstep(arm_len - 0.025, arm_len + 0.025, ell)
        ell_linear_arm = 0.44 * ell
        ell_linear_hand = 0.44 * arm_len + 0.40 * (ell - arm_len)
        ell_pos = (1.0 - wrist_blend) * ell_linear_arm + wrist_blend * ell_linear_hand
        ell_new = np.where(ell > 0.0, ell_pos, 0.53 * ell)

        t_cuff = smoothstep(0.0, 0.78 * arm_len, ell)
        t_hand = smoothstep(0.92 * arm_len, 1.05 * arm_len, ell)
        s_perp = (0.59 + 0.16 * t_cuff) * (1.0 - t_hand) + 0.70 * t_hand

        return u_target[None, :] + ell_new[:, None] * axis[None, :] + d_perp * s_perp[:, None]

    def map_leg(self, pts: np.ndarray, side: str) -> np.ndarray:
        """Straight, smooth, plump BA SD chibi legs (no knee bulge!) & cute chunky loafers."""
        p = np.asarray(pts, dtype=float)
        x, y, z = p[:, 0], p[:, 1], p[:, 2]
        sgn = 1.0 if side == "L" else -1.0

        y_new = self.body_y_spline(y)

        xc_orig = sgn * np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [0.1120, 0.1162, 0.1004, 0.0921])
        zc_orig = np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [-0.0166, -0.0166, 0.0168, -0.0122])

        # Match Aris bind-pose leg centerline (~+-0.072 hip -> +-0.084 ankle) so Cafe_Idle leaves a clean 3.5cm shoe gap!
        xc_new = sgn * np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [0.0820, 0.0840, 0.0770, 0.0720])
        zc_new = np.interp(y, [0.00, 0.1291, 0.5573, 0.9370], [-0.0050, -0.0050, 0.0080, 0.0040])

        dx = x - xc_orig
        dz = z - zc_orig

        # Smooth straight chibi leg taper from plump upper thigh (0.76x) through knee (0.68x) to ankle (0.66x)
        w_shoe = 1.0 - smoothstep(0.115, 0.160, y)
        s_leg = np.interp(y, [0.14, 0.557, 0.937], [0.66, 0.68, 0.76])

        sx = (1.0 - w_shoe) * s_leg + w_shoe * 0.80
        sz = (1.0 - w_shoe) * s_leg + w_shoe * 0.55

        toe_puff = w_shoe * smoothstep(0.005, 0.055, z) * smoothstep(0.008, 0.035, y)
        y_new = y_new + 0.005 * toe_puff

        return np.column_stack([xc_new + dx * sx, y_new, zc_new + dz * sz])


def classify_joint_group(name: str, parent_names: set[str]) -> str:
    low = name.lower()
    if low.startswith("bone_hair_ribbon"):
        return "hair_ribbon"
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
            if grp == "head":
                return sculptor.map_head(p1)[0], 0.96
            if grp == "hair_ribbon":
                return sculptor.map_hair_ribbon(p1)[0], 0.70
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
    all_groups = ("head", "hair_ribbon", "hair_strands", "torso", "skirt", "coat_body", "arm_L", "arm_R", "leg_L", "leg_R")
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
                # Crisp official BA SD halo (~0.244m diameter = 1.20x original 0.204m, ~80% of 0.306m head width),
                # hovering ~5.2cm above her 0.935m hair crown
                halo_center_orig = np.array([0.0, 1.9243, -0.0207], dtype=float)
                halo_center_new = np.array([0.0, 0.990, -0.008], dtype=float)
                fn = lambda pts, c0=halo_center_orig, c1=halo_center_new: c1[None, :] + (pts - c0[None, :]) * np.array([1.20, 0.96, 1.20])[None, :]
            elif nm in prop_mesh_roots:
                r_name, p_scale = prop_mesh_roots[nm]
                r0 = bind_world[by_name[r_name]][:3, 3].copy()
                fn = lambda pts, c0=r0, sc=p_scale: c0[None, :] + sc * (pts - c0[None, :])
            elif nm == "Plana_Original_Body":
                # Critical: BOTH Eyebrow (prim 2) AND FX bangs-shadow overlay (prim 1) MUST follow map_head
                # 100% identically to Face so the bangs shadow stays flush under bangs and never smudges cheeks!
                if "Eyebrow" in mat_name or "FX" in mat_name:
                    fn = sculptor.map_head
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
                                    mp = sculptor.map_head(sub)
                                elif g == "hair_ribbon":
                                    mp = sculptor.map_hair_ribbon(sub)
                                elif g == "hair_strands":
                                    mp = sculptor.map_hair_strands(sub)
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

    return retarget_info


# ---------------------------------------------------------------------------
# 2. BA SD Facial & Eye Texture Polish (tex_4 & tex_7)
# ---------------------------------------------------------------------------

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

    # 1. Warm pale skin pixels ([244, 239, 239] cool gray -> [252, 241, 237] warm BA SD ivory-porcelain)
    #    Only affects light skin pixels (R>200, G>190, B>190), leaving dark purple-brown eyelashes untouched!
    farr = np.array(face_img, dtype=np.float32)
    skin_mask = (farr[:, :, 0] > 195) & (farr[:, :, 1] > 185) & (farr[:, :, 2] > 185)
    # Exclude top-right teeth white square (u > 0.88, v < 0.22)
    yy, xx = np.mgrid[0:h, 0:w]
    teeth_box = (xx > int(0.88 * w)) & (yy < int(0.22 * h))
    warm_mask = skin_mask & (~teeth_box)
    farr[warm_mask, 0] = np.clip(farr[warm_mask, 0] + 8.0, 0, 255)
    farr[warm_mask, 1] = np.clip(farr[warm_mask, 1] + 2.5, 0, 255)
    farr[warm_mask, 2] = np.clip(farr[warm_mask, 2] - 2.0, 0, 255)
    face_img = Image.fromarray(farr.astype(np.uint8), mode="RGBA")

    # Also warm tex_6 (FaceEmo skin base) identically so closed-eye Smile/Blink skin matches 100% seamlessly!
    emo_mat = next((m for m in doc["materials"] if m.get("name") == "Plana_Original_FaceEmo"), None)
    if emo_mat:
        emo_tex_idx = emo_mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        emo_img_idx = doc["textures"][emo_tex_idx]["source"]
        if emo_img_idx != face_img_idx:
            emo_img = read_image_pil(doc, binary, emo_img_idx)
            earr6 = np.array(emo_img, dtype=np.float32)
            sm6 = (earr6[:, :, 0] > 195) & (earr6[:, :, 1] > 185) & (earr6[:, :, 2] > 185)
            earr6[sm6, 0] = np.clip(earr6[sm6, 0] + 8.0, 0, 255)
            earr6[sm6, 1] = np.clip(earr6[sm6, 1] + 2.5, 0, 255)
            earr6[sm6, 2] = np.clip(earr6[sm6, 2] - 2.0, 0, 255)
            replace_image_png(doc, binary, emo_img_idx, Image.fromarray(earr6.astype(np.uint8), mode="RGBA"))

    # 2. Soft warm coral-rose BA SD cheek blush ovals right below outer lower eyes.
    #    Blur an "L" alpha mask only (never an RGBA (0,0,0,0) image, which bleeds black RGB into the feather!)
    blush_alpha = Image.new("L", (w, h), 0)
    adraw = ImageDraw.Draw(blush_alpha)
    for cu in (0.252, 0.635):
        cx = cu * w
        cy = 0.484 * h
        rx = 0.074 * w
        ry = 0.041 * h
        adraw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=112)
        adraw.ellipse([cx - rx * 0.56, cy - ry * 0.54, cx + rx * 0.56, cy + ry * 0.54], fill=152)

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

    # Subtle cute anime blush slash lines (pure coral-pink RGB + blurred "L" alpha!)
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

    # 3. Crisp, delicate BA SD chibi closed-mouth line along exact 3D lip seam (u=0.425..0.462, v=0.5715)
    mouth_alpha = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mouth_alpha)
    mx0, mx1 = 0.425 * w, 0.462 * w
    my = 0.5715 * h
    mdraw.line([(mx0, my - 0.3), (0.5 * (mx0 + mx1), my + 0.6), (mx1, my - 0.3)], fill=205, width=2)
    mouth_alpha = mouth_alpha.filter(ImageFilter.GaussianBlur(radius=0.45))
    mouth_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    mouth_rgba[:, :, :3] = (186, 122, 128)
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

    out_earr = earr.copy()
    grid_y, grid_x = np.mgrid[0:eh, 0:ew].astype(np.float32)
    for cu in (0.246, 0.738):
        cx = cu * ew
        cy = 0.395 * eh
        rx = 0.14 * ew
        ry = 0.20 * eh
        norm_r2 = ((grid_x - cx) / rx) ** 2 + ((grid_y - cy) / ry) ** 2
        w_warp = np.exp(-1.6 * norm_r2) * (norm_r2 < 1.35)
        src_x = cx + (grid_x - cx) / (1.0 + 0.42 * w_warp)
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
        hdraw.ellipse([cx - 0.115 * ew, 0.46 * eh, cx + 0.115 * ew, 0.61 * eh], fill=(238, 242, 255, 52))
        sx, sy = cx + 0.074 * ew, 0.252 * eh
        hdraw.ellipse([sx - 8, sy - 9.5, sx + 8, sy + 9.5], fill=(255, 255, 255, 242))
        px, py = cx - 0.082 * ew, 0.468 * eh
        hdraw.ellipse([px - 4.0, py - 4.5, px + 4.0, py + 4.5], fill=(255, 255, 255, 205))

    eye_polished = Image.alpha_composite(eye_polished, hl)
    replace_image_png(doc, binary, eye_img_idx, eye_polished)


# ---------------------------------------------------------------------------
# 3. Animation Retargeting (Shittim Clips + Hybrid Official BA SD Clips)
# ---------------------------------------------------------------------------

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
    kind = "VEC4" if path == "rotation" else "VEC3"
    out_acc = append_accessor(doc, binary, values.tolist(), kind)
    doc["bufferViews"][doc["accessors"][out_acc]["bufferView"]].pop("target", None)
    sampler_idx = len(anim["samplers"])
    anim["samplers"].append({"input": time_acc, "output": out_acc, "interpolation": "LINEAR"})
    anim["channels"].append({"sampler": sampler_idx, "target": {"node": node_idx, "path": path}})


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

    # Relax shoulders downward by 26 deg so chibi hands hold the Shittim envelope at chest height below her chin!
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

        s_root = 0.336 / 0.937
        bip_orig_pos = orig_worlds[bip_idx][:, :3, 3]
        bip_orig_rot = Rotation.from_matrix(orig_worlds[bip_idx][:, :3, :3])

        rel_xz = bip_orig_pos - bip_idle0_orig[None, :]
        unrot_new_bip = np.column_stack([
            s_root * rel_xz[:, 0],
            0.336 + s_root * (bip_orig_pos[:, 1] - 0.937),
            s_root * rel_xz[:, 2],
        ])
        new_bip_pos = unrot_new_bip @ turn_y_mat.T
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

        new_worlds = eval_clip_worlds(doc, binary, nodes, parent, anim, times)
        new_hand_mid = 0.5 * (new_worlds[l_hand][:, :3, 3] + new_worlds[r_hand][:, :3, 3])

        for prop_idx in (prop_letter, prop_sack):
            orig_p_pos = orig_worlds[prop_idx][:, :3, 3]
            orig_p_rot = Rotation.from_matrix(orig_worlds[prop_idx][:, :3, :3])
            offset_orig = orig_p_pos - orig_hand_mid
            offset_rot = (PROP_SCALE * offset_orig) @ turn_y_mat.T
            clearance = np.array([0.0, -0.026, 0.022])[None, :]
            new_p_pos = new_hand_mid + offset_rot + clearance
            new_p_rot = (turn_y * orig_p_rot).as_quat()
            write_anim_channel(doc, binary, anim, time_acc, prop_idx, "translation", new_p_pos)
            write_anim_channel(doc, binary, anim, time_acc, prop_idx, "rotation", new_p_rot)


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


def add_official_sd_animations(doc: dict, binary: bytearray) -> dict[str, str]:
    """Build hybrid official BA SD animations:
    - Cafe_Idle & Cafe_Blink: Aris's straight parallel chibi lower-body stance +
      Miyako's calm empty-handed upper-body idle + Plana's authentic Blink visibility!
    - Cafe_Reaction (`interact`): Mari's serene chest-clasp Cafe_Reaction (never blocks face!) +
      Plana's precious closed-eye happy FaceEmo03 smile!
    - Cafe_Walk (`walk`): Miyako empty-handed upper body + Aris clean straight leg stride!
    - Formation_Pickup (`pickup`): Aris upright collar dangle pitched -15 deg for horizontal pet view + cute blinks!
    """
    miyako = SdSourceRig(SD_MIYAKO / "model.glb")
    aris = SdSourceRig(SD_ARIS / "model.glb")
    mari = SdSourceRig(SD_MARI / "model.glb")

    t_nodes = doc["nodes"]
    t_parent = {c: i for i, n in enumerate(t_nodes) for c in n.get("children", [])}
    t_byname = {n.get("name"): i for i, n in enumerate(t_nodes) if n.get("name")}
    t_bind = compute_node_worlds(t_nodes, t_parent)
    t_bind_r = {i: SdSourceRig._pure_rot(m) for i, m in t_bind.items()}

    lower_body_bones = {
        "Bip001 Pelvis",
        "Bip001 L Thigh",
        "Bip001 L Calf",
        "Bip001 L Foot",
        "Bip001 L Toe0",
        "Bip001 R Thigh",
        "Bip001 R Calf",
        "Bip001 R Foot",
        "Bip001 R Toe0",
    }

    shared_bip_names = [
        nm
        for nm in t_byname
        if nm in miyako.byname
        and nm in aris.byname
        and nm in mari.byname
        and nm.startswith("Bip001")
        and nm not in ("Bip001", "Bip001 Spine", "Bip001 Spine1", "Bip001 Spine2")
    ]

    def depth(idx: int) -> int:
        d = 0
        cur = t_parent.get(idx)
        while cur is not None:
            d += 1
            cur = t_parent.get(cur)
        return d

    shared_bip_names.sort(key=lambda nm: depth(t_byname[nm]))

    head_idx = t_byname["Bip001 Head"]
    plana_face_bones: list[int] = []

    def collect_face_sub(idx: int) -> None:
        for c in t_nodes[idx].get("children", []):
            nm = t_nodes[c].get("name", "")
            if not nm.startswith("bone_hair") and nm != "Plana_Original_Halo":
                plana_face_bones.append(c)
                collect_face_sub(c)

    collect_face_sub(head_idx)

    hair_root_bones = [
        t_byname[nm]
        for nm in t_byname
        if nm.startswith("bone_hair_") and (nm.endswith("_01") or nm.endswith("_02")) and "ribbon" not in nm
    ]
    coat_bones = [
        t_byname[nm]
        for nm in t_byname
        if nm.startswith("Bone_coat_") and (nm.endswith("_01") or nm.endswith("_02")) and "sleeve" not in nm
    ]

    plana_blink_clip = next(a for a in doc["animations"] if "_Blink--" in a["name"])
    plana_smile_clip = next(a for a in doc["animations"] if "_Smile--" in a["name"])
    plana_idle_clip = next(a for a in doc["animations"] if "_Idle--" in a["name"])

    vis_clips = doc["scenes"][0]["extras"]["BA_pet_visibility"]["clips"]
    blink_vis_tracks = vis_clips.get(plana_blink_clip["name"], [])

    mesh_nodes_by_name: dict[str, list[int]] = {}
    for idx, nd in enumerate(t_nodes):
        if "mesh" in nd:
            mesh_nodes_by_name.setdefault(nd.get("name", ""), []).append(idx)

    # Specs: (action_key, clip_name, upper_rig, upper_clip, lower_rig, lower_clip, face_anim, mode)
    sd_specs = [
        ("idle", "Plana_SD_Cafe_Idle", miyako, miyako.find_clip("Cafe_Idle"), aris, aris.find_clip("Cafe_Idle"), plana_idle_clip, "idle"),
        ("cafe_blink", "Plana_SD_Cafe_Blink", miyako, miyako.find_clip("Cafe_Idle"), aris, aris.find_clip("Cafe_Idle"), plana_blink_clip, "blink"),
        ("interact", "Plana_SD_Cafe_Reaction", mari, mari.find_clip("Cafe_Reaction"), mari, mari.find_clip("Cafe_Reaction"), plana_smile_clip, "smile"),
        ("walk", "Plana_SD_Cafe_Walk", miyako, miyako.find_clip("Cafe_Walk"), aris, aris.find_clip("Cafe_Walk"), plana_idle_clip, "walk"),
        ("pickup", "Plana_SD_Formation_Pickup", aris, aris.find_clip("Formation_Pickup"), aris, aris.find_clip("Formation_Pickup"), plana_blink_clip, "pickup"),
    ]

    t_bip_idx = t_byname["Bip001"]
    t_pelvis_idx = t_byname["Bip001 Pelvis"]
    t_spine_idx = t_byname["Bip001 Spine"]
    t_spine1_idx = t_byname["Bip001 Spine1"]
    t_spine2_idx = t_byname["Bip001 Spine2"]
    t_bip_bind_pos = t_bind[t_bip_idx][:3, 3].copy()

    added_clips: dict[str, str] = {}

    for action_key, clip_name, u_rig, u_anim, l_rig, l_anim, face_anim, mode in sd_specs:
        u_dur = u_rig.clip_duration(u_anim)
        l_dur = l_rig.clip_duration(l_anim)
        f_dur = float(max(doc["accessors"][s["input"]]["max"][0] for s in face_anim["samplers"]))

        duration = f_dur if mode == "blink" else u_dur
        n_frames = max(2, int(np.ceil(60.0 * duration)) + 1)
        times = np.linspace(0.0, duration, n_frames)

        u_times = np.mod(times, u_dur) if duration > u_dur else times
        l_times = np.mod(times * (l_dur / u_dur), l_dur) if abs(l_dur - u_dur) > 1e-4 and mode == "walk" else (np.mod(times, l_dur) if duration > l_dur else np.minimum(times, l_dur))

        u_worlds = eval_clip_worlds(u_rig.doc, u_rig.bin, u_rig.nodes, u_rig.parent, u_anim, u_times)
        l_worlds = u_worlds if (u_rig is l_rig and u_anim is l_anim) else eval_clip_worlds(l_rig.doc, l_rig.bin, l_rig.nodes, l_rig.parent, l_anim, l_times)

        new_anim = {"name": clip_name, "samplers": [], "channels": []}
        time_acc = append_accessor(doc, binary, times[:, None].tolist(), "SCALAR")
        doc["accessors"][time_acc].update(min=[0.0], max=[duration])
        doc["bufferViews"][doc["accessors"][time_acc]["bufferView"]].pop("target", None)

        t_anim_r: dict[int, np.ndarray] = {}
        for idx in range(len(t_nodes)):
            if idx not in t_parent:
                t_anim_r[idx] = np.tile(t_bind_r[idx], (n_frames, 1, 1))

        # Upright pitch adjustment for Formation_Pickup so dangling chibi faces eye-level desktop viewer cleanly!
        pickup_upright = Rotation.from_rotvec([-np.deg2rad(16.0), 0.0, 0.0]).as_matrix() if mode == "pickup" else np.eye(3)

        # 1. Root (Bip001) position & Pelvis rotation from lower-body rig
        l_pelvis_idx = l_rig.byname["Bip001 Pelvis"]
        l_pelvis_bind_pos = l_rig.bind[l_pelvis_idx][:3, 3]
        pelvis_scale = t_bip_bind_pos[1] / max(l_pelvis_bind_pos[1], 1e-4)

        l_pelvis_pos = l_worlds[l_pelvis_idx][:, :3, 3]
        delta_pelvis = (l_pelvis_pos - l_pelvis_bind_pos[None, :]) * pelvis_scale
        if mode == "pickup":
            delta_pelvis = delta_pelvis @ pickup_upright.T
        new_bip_pos = t_bip_bind_pos[None, :] + delta_pelvis
        t_anim_r[t_bip_idx] = np.tile(t_bind_r[t_bip_idx], (n_frames, 1, 1))

        write_anim_channel(doc, binary, new_anim, time_acc, t_bip_idx, "translation", new_bip_pos)
        write_anim_channel(doc, binary, new_anim, time_acc, t_bip_idx, "rotation", Rotation.from_matrix(t_anim_r[t_bip_idx]).as_quat())

        l_pelvis_r = np.array([SdSourceRig._pure_rot(m) for m in l_worlds[l_pelvis_idx]])
        d_pelvis = np.einsum("nij,jk->nik", l_pelvis_r, l_rig.bind_r[l_pelvis_idx].T)
        if mode == "pickup":
            d_pelvis = np.einsum("ij,njk->nik", pickup_upright, d_pelvis)
        t_pelvis_r = np.einsum("nij,jk->nik", d_pelvis, t_bind_r[t_pelvis_idx])
        t_anim_r[t_pelvis_idx] = t_pelvis_r
        loc_pelvis_r = np.einsum("nji,njk->nik", t_anim_r[t_parent[t_pelvis_idx]], t_pelvis_r)
        write_anim_channel(doc, binary, new_anim, time_acc, t_pelvis_idx, "rotation", Rotation.from_matrix(loc_pelvis_r).as_quat())
        write_anim_channel(
            doc,
            binary,
            new_anim,
            time_acc,
            t_pelvis_idx,
            "translation",
            np.tile(t_nodes[t_pelvis_idx].get("translation", [0, 0, 0]), (n_frames, 1)),
        )

        # 2. Split upper-body 2-bone torso across Plana's 3 spine bones
        u_spine1_idx = u_rig.byname["Bip001 Spine1"]
        u_spine1_r = np.array([SdSourceRig._pure_rot(m) for m in u_worlds[u_spine1_idx]])
        d_chest_world = np.einsum("nij,jk->nik", u_spine1_r, u_rig.bind_r[u_spine1_idx].T)
        if mode == "pickup":
            d_chest_world = np.einsum("ij,njk->nik", pickup_upright, d_chest_world)
        r_bend_total = np.einsum("nij,nkj->nik", d_chest_world, d_pelvis)
        bend_rotvec = Rotation.from_matrix(r_bend_total).as_rotvec()

        for step_k, sp_idx in enumerate((t_spine_idx, t_spine1_idx, t_spine2_idx), start=1):
            frac = step_k / 3.0
            r_partial = Rotation.from_rotvec(bend_rotvec * frac).as_matrix()
            d_sp = np.einsum("nij,njk->nik", r_partial, d_pelvis)
            t_sp_r = np.einsum("nij,jk->nik", d_sp, t_bind_r[sp_idx])
            t_anim_r[sp_idx] = t_sp_r
            par_r = t_anim_r[t_parent[sp_idx]]
            loc_r = np.einsum("nji,njk->nik", par_r, t_sp_r)
            write_anim_channel(doc, binary, new_anim, time_acc, sp_idx, "rotation", Rotation.from_matrix(loc_r).as_quat())

        # 3. Retarget remaining shared Bip001 bones (legs from l_rig, upper body/arms/head from u_rig)
        for nm in shared_bip_names:
            if nm == "Bip001 Pelvis":
                continue
            use_lower = nm in lower_body_bones
            rig = l_rig if use_lower else u_rig
            worlds_src = l_worlds if use_lower else u_worlds

            s_i = rig.byname[nm]
            t_i = t_byname[nm]
            s_r = np.array([SdSourceRig._pure_rot(m) for m in worlds_src[s_i]])
            d_world = np.einsum("nij,jk->nik", s_r, rig.bind_r[s_i].T)

            if mode == "pickup":
                d_world = np.einsum("ij,njk->nik", pickup_upright, d_world)

            if nm in ("Bip001 L UpperArm", "Bip001 R UpperArm") and mode in ("idle", "blink", "walk", "smile"):
                sgn = 1.0 if " L " in nm else -1.0
                deg = 4.8 if mode == "smile" else 3.5
                flare = Rotation.from_rotvec([0.0, 0.0, sgn * np.deg2rad(deg)]).as_matrix()
                d_world = np.einsum("ij,njk->nik", flare, d_world)

            if nm in ("Bip001 L Thigh", "Bip001 R Thigh") and mode in ("idle", "blink", "smile"):
                sgn = 1.0 if " L " in nm else -1.0
                # Note: e_z x (-e_y) = +e_x, so +sgn around Z abducts each foot outward cleanly!
                straighten = Rotation.from_rotvec([0.0, sgn * np.deg2rad(5.0), sgn * np.deg2rad(3.2)]).as_matrix()
                d_world = np.einsum("ij,njk->nik", straighten, d_world)

            t_r = np.einsum("nij,jk->nik", d_world, t_bind_r[t_i])
            t_anim_r[t_i] = t_r
            par_idx = t_parent[t_i]
            par_r = t_anim_r.get(par_idx, np.tile(t_bind_r[par_idx], (n_frames, 1, 1)))
            loc_r = np.einsum("nji,njk->nik", par_r, t_r)
            write_anim_channel(doc, binary, new_anim, time_acc, t_i, "rotation", Rotation.from_matrix(loc_r).as_quat())

        # 4. Overlay Plana's authentic facial bone tracks (syncing open-mouth smile with FaceEmo03 in interact!)
        f_tracks = {(c["target"]["node"], c["target"]["path"]): face_anim["samplers"][c["sampler"]] for c in face_anim["channels"]}
        if mode == "smile":
            f_times = np.interp(times, [0.0, 0.28, 1.95, duration], [0.0, 0.12, 0.78, 1.50])
        elif mode == "pickup":
            f_times = np.mod(times, f_dur)
        else:
            f_times = np.clip(times, 0.0, f_dur)
        for fb_idx in plana_face_bones:
            for path, dflt in (("translation", [0.0, 0.0, 0.0]), ("rotation", [0.0, 0.0, 0.0, 1.0])):
                if (fb_idx, path) in f_tracks:
                    vals = sample_track(doc, binary, f_tracks[(fb_idx, path)], t_nodes[fb_idx].get(path, dflt), f_times)
                    write_anim_channel(doc, binary, new_anim, time_acc, fb_idx, path, vals)

        # 5. Subtle procedural secondary sway on hair & coat
        phase = 2.0 * np.pi * times / max(duration, 1e-4)
        amp_deg = 2.5 if mode == "walk" else (3.0 if mode == "pickup" else 1.0)
        freq = 2.0 if mode == "walk" else (3.0 if mode == "pickup" else 1.0)
        smile_env = smoothstep(0.05, 0.45, times) * (1.0 - smoothstep(1.85, 2.45, times)) if mode == "smile" else np.zeros(n_frames)
        for k_idx, h_idx in enumerate(hair_root_bones):
            h_nm = t_nodes[h_idx].get("name", "")
            q0 = Rotation.from_quat(t_nodes[h_idx].get("rotation", [0.0, 0.0, 0.0, 1.0]))
            wave = np.deg2rad(amp_deg) * np.sin(freq * phase - 0.35 * (k_idx % 4))
            rv = np.column_stack([np.zeros(n_frames), 0.4 * wave, wave])
            if mode == "smile" and any(tag in h_nm for tag in ("_R_", "_FR", "_D_")):
                rv[:, 2] -= np.deg2rad(10.0) * smile_env
                rv[:, 1] += np.deg2rad(6.0) * smile_env
            dq = Rotation.from_rotvec(rv)
            write_anim_channel(doc, binary, new_anim, time_acc, h_idx, "rotation", (q0 * dq).as_quat())

        for k_idx, c_idx in enumerate(coat_bones):
            q0 = Rotation.from_quat(t_nodes[c_idx].get("rotation", [0.0, 0.0, 0.0, 1.0]))
            wave = np.deg2rad(amp_deg * 0.7) * np.sin(freq * phase - 0.5 * (k_idx % 3))
            dq = Rotation.from_rotvec(np.column_stack([np.zeros(n_frames), 0.3 * wave, wave]))
            write_anim_channel(doc, binary, new_anim, time_acc, c_idx, "rotation", (q0 * dq).as_quat())

        doc["animations"].append(new_anim)
        added_clips[action_key] = clip_name

        # 6. Visibility tracks: hide Gacha props; drive facial blink / closed-eye smile cleanly!
        clip_vis: list[dict] = []
        for hide_nm in (
            "Plana_Original_Sack",
            "Plana_Original_Umbrella",
            "AronaPlana_Original_Sack",
            "Plana_Original_Tablet_01",
            "Plana_Original_Tablet_010",
            "Plana_Original_Eye02_Mesh",
            "Plana_Original_FaceEmo01",
            "Plana_Original_FaceEmo02",
            "Plana_Original_FaceEmo03",
            "Plana_Original_FaceBase",
        ):
            for m_ni in mesh_nodes_by_name.get(hide_nm, []):
                clip_vis.append({"node": m_ni, "keys": [[0.0, False]]})

        for show_nm in ("Plana_Original_Body", "Plana_Original_Face", "Plana_Original_Eye01_Mesh", "Plana_Original_Halo"):
            for m_ni in mesh_nodes_by_name.get(show_nm, []):
                clip_vis.append({"node": m_ni, "keys": [[0.0, True]]})

        if mode == "blink" and blink_vis_tracks:
            # Copy exact Blink facial visibility tracks (blinks cleanly at t = 1.933s..1.967s!)
            face_vis_names = {"Plana_Original_Face", "Plana_Original_Eye01_Mesh", "Plana_Original_FaceBase", "Plana_Original_FaceEmo02"}
            override_nodes = {tr["node"] for tr in blink_vis_tracks if t_nodes[tr["node"]].get("name", "") in face_vis_names}
            clip_vis = [tr for tr in clip_vis if tr["node"] not in override_nodes]
            for tr in blink_vis_tracks:
                if tr["node"] in override_nodes:
                    clip_vis.append({"node": tr["node"], "keys": [list(kv) for kv in tr["keys"]]})

        elif mode == "smile":
            # In Mari's 2.60s Cafe_Reaction, show Plana's warm closed-eye happy smile (FaceEmo03)
            # during t = 0.28s .. 1.95s, then open smoothly back to calm eyes!
            face_ni = mesh_nodes_by_name["Plana_Original_Face"][0]
            eye1_ni = mesh_nodes_by_name["Plana_Original_Eye01_Mesh"][0]
            base_ni = mesh_nodes_by_name["Plana_Original_FaceBase"][0]
            emo3_ni = mesh_nodes_by_name["Plana_Original_FaceEmo03"][0]
            override_nodes = {face_ni, eye1_ni, base_ni, emo3_ni}
            clip_vis = [tr for tr in clip_vis if tr["node"] not in override_nodes]
            clip_vis.extend([
                {"node": face_ni, "keys": [[0.0, True], [0.28, False], [1.95, True]]},
                {"node": eye1_ni, "keys": [[0.0, True], [0.28, False], [1.95, True]]},
                {"node": base_ni, "keys": [[0.0, False], [0.28, True], [1.95, False]]},
                {"node": emo3_ni, "keys": [[0.0, False], [0.28, True], [1.95, False]]},
            ])

        elif mode == "pickup":
            # Cute double blink at t = 1.2s and t = 4.2s during 7.0s dangling pickup!
            face_ni = mesh_nodes_by_name["Plana_Original_Face"][0]
            eye1_ni = mesh_nodes_by_name["Plana_Original_Eye01_Mesh"][0]
            base_ni = mesh_nodes_by_name["Plana_Original_FaceBase"][0]
            emo2_ni = mesh_nodes_by_name["Plana_Original_FaceEmo02"][0]
            override_nodes = {face_ni, eye1_ni, base_ni, emo2_ni}
            clip_vis = [tr for tr in clip_vis if tr["node"] not in override_nodes]
            clip_vis.extend([
                {"node": face_ni, "keys": [[0.0, True], [1.20, False], [1.30, True], [4.10, False], [4.20, True]]},
                {"node": eye1_ni, "keys": [[0.0, True], [1.20, False], [1.30, True], [4.10, False], [4.20, True]]},
                {"node": base_ni, "keys": [[0.0, False], [1.20, True], [1.30, False], [4.10, True], [4.20, False]]},
                {"node": emo2_ni, "keys": [[0.0, False], [1.20, True], [1.30, False], [4.10, True], [4.20, False]]},
            ])

        vis_clips[clip_name] = clip_vis

    return added_clips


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
                "Custom Blue Archive SD chibi Plana sculpted in 3D bind pose from Plana_Original "
                "with official BA SD proportions, warm porcelain-peach skin & rosy cheek blush, "
                "retargeted Cafe_Idle/Reaction/Walk/Pickup, and chibi-proportioned Shittim Gacha animations."
            ),
        },
        "scale": 1,
        "yaw": 0,
        "animations": {
            "idle": added_clips["idle"],
            "interact": added_clips["interact"],
        },
        "actions": actions,
        "idleBlink": {
            "action": "cafe_blink",
            "interval": 6,
        },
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
