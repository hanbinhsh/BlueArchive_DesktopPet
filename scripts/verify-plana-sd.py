"""Check the generated Plana SD rig, motion loops and expression layers."""
import json
import runpy
from pathlib import Path

import numpy as np

from glb import load, read_accessor

directory = Path(__file__).resolve().parents[1] / "characters/npc_plana_sd"
manifest = json.loads((directory / "character.json").read_text(encoding="utf-8"))
doc, binary = load(directory / manifest["model"])
animations = {a["name"]: a for a in doc["animations"]}
nodes = doc["nodes"]
extras = doc["scenes"][0]["extras"]
assert len(animations) == 13
assert {a["clip"] for a in manifest["actions"]} == set(animations)
assert "idleBlink" not in manifest  # Blinking must leave the idle clock running.

halo = extras["BA_halo_follow"]
assert nodes[halo["node"]]["name"] == "Plana_Original_Halo"
assert nodes[halo["target"]]["name"] == "Bip001 Head"
assert halo["node"] not in nodes[halo["target"]]["children"]

for mesh in doc["meshes"]:
    for primitive in mesh["primitives"]:
        for key in ("POSITION", "NORMAL", "COLOR_0"):
            if key in primitive["attributes"]:
                data = read_accessor(doc, binary, primitive["attributes"][key])
                assert np.isfinite(data).all(), (mesh.get("name"), key)

def silhouette(node, material, heights):
    """Intersect triangle edges in Plana's bind mesh (X across, Z up)."""
    mesh = next(n["mesh"] for n in nodes if n.get("name") == node and "mesh" in n)
    prim = next(p for p in doc["meshes"][mesh]["primitives"]
                if doc["materials"][p["material"]]["name"] == material)
    points = np.asarray(read_accessor(doc, binary, prim["attributes"]["POSITION"]))
    triangles = np.asarray(read_accessor(doc, binary, prim["indices"])).reshape(-1, 3)
    a = points[triangles.ravel()]
    b = points[np.roll(triangles, 1, axis=1).ravel()]
    if node.endswith(("_Face", "_FaceBase")):
        heights = heights + points[:, 2].min()
    widths = []
    for level in heights:
        mask = (a[:, 2] <= level) & (b[:, 2] > level)
        lo, hi = a[mask], b[mask]
        x = lo[:, 0] + (hi[:, 0] - lo[:, 0]) * (level - lo[:, 2]) / (hi[:, 2] - lo[:, 2])
        widths.append((-x.min(), x.max()))
    return np.array(widths)


# Half-widths below the ears sampled from Miyako and Noa. Closing the
# eyes switches the whole face mesh and must leave the chin stationary.
levels = np.array([0.009, 0.017, 0.025, 0.033, 0.041])
jaw = silhouette("Plana_Original_Face", "Plana_Original_Face", levels)
closed = silhouette("Plana_Original_FaceBase", "Plana_Original_Face", levels)
assert np.allclose(jaw, closed, atol=0.001), (jaw, closed)
assert np.allclose(jaw.T, [0.037, 0.059, 0.076, 0.086, 0.093], atol=0.007), jaw
# Measure the side locks below the flyaway at the outer corner of the eye.
locks = silhouette("Plana_Original_Body", "Plana_Original_Hair", np.linspace(0.54, 0.67, 14))
assert np.max(np.ptp(locks, axis=0)) < 0.014, locks
print("Plana SD jaw, expression alignment and side hair OK")

# Check the animated stance in world space. The NPC bind pose is wider
# than these standing poses, and the walk and pickup have moving feet.
eval_worlds = runpy.run_path(str(Path(__file__).with_name("prepare-plana-sd.py")))["eval_clip_worlds"]
parent = {child: i for i, n in enumerate(nodes) for child in n.get("children", [])}
by_name = {n.get("name"): i for i, n in enumerate(nodes)}
for action in manifest["actions"]:
    if action["id"] not in {"idle", "cafe_blink", "interact", "shittim_idle", "shittim_interact", "smile", "blink", "blink2"}:
        continue
    clip = animations[action["clip"]]
    duration = max(doc["accessors"][s["input"]]["max"][0] for s in clip["samplers"])
    sample_times = np.linspace(0.0, duration, round(60 * duration) + 1)
    worlds = eval_worlds(doc, binary, nodes, parent, clip, sample_times)
    for joint, low, high in (("Calf", 0.095, 0.122), ("Foot", 0.108, 0.130)):
        left, right = (worlds[by_name[f"Bip001 {side} {joint}"]][:, 0, 3] for side in ("L", "R"))
        gap = left - right
        assert low < gap.min() and gap.max() < high, (action["id"], joint, gap.min(), gap.max())
print("Plana SD knee and ankle spacing OK")

for name, anim in animations.items():
    if not name.startswith("Plana_SD_"):
        continue
    animated = set()
    peak_angle = 0.0
    lid_closures = {}
    for channel in anim["channels"]:
        target = channel["target"]
        bone = nodes[target["node"]]["name"]
        sampler = anim["samplers"][channel["sampler"]]
        times = np.array(read_accessor(doc, binary, sampler["input"])).ravel()
        values = np.array(read_accessor(doc, binary, sampler["output"]))
        assert len(times) == len(values) and (np.diff(times) > 0).all(), (name, bone)
        assert np.isfinite(values).all(), (name, bone)
        assert np.allclose(values[0], values[-1], atol=1e-6), (name, bone, "loop seam")
        if target["path"] == "translation" and bone in ("Bip001 eye_L", "Bip001 eye_R"):
            excursion = np.linalg.norm(values - values[0], axis=1)
            lid_closures[bone] = np.count_nonzero(np.diff((excursion > 0.014).astype(int)) == 1)
        if target["path"] == "rotation":
            lengths = np.linalg.norm(values, axis=1)
            assert np.allclose(lengths, 1, atol=1e-6), (name, bone)
            unit = values / lengths[:, None]
            dots = np.sum(unit[1:] * unit[:-1], axis=1)
            angle = np.rad2deg(2 * np.arccos(np.clip(dots.min(), -1, 1)))
            assert angle < 16, (name, bone, angle)
            peak_angle = max(peak_angle, angle)
            if angle > 0.001:
                animated.add(bone)
    assert {"Bip001 Head", "bone_hair_B_03", "Bone_coat_L_03", "bone_skirt_F_04"} <= animated, name

    layers = {nodes[t["node"]]["name"]: t["keys"]
              for t in extras["BA_pet_visibility"]["clips"][name]}
    def visible(suffix, time):
        return next(value for t, value in reversed(layers["Plana_Original_" + suffix]) if t <= time)

    for time in {t for keys in layers.values() for t, _ in keys}:
        opened = visible("Face", time)
        assert opened == visible("Eye01_Mesh", time) != visible("FaceBase", time)
        assert opened + visible("FaceEmo02", time) + visible("FaceEmo03", time) == 1
    if name == manifest["animations"]["idle"]:
        assert sum(state for _, state in layers["Plana_Original_FaceEmo02"]) == 2
    if "Reaction" not in name and "Walk" not in name:
        expected = sum(state for _, state in layers["Plana_Original_FaceEmo02"])
        assert list(lid_closures.values()) == [expected, expected], (name, lid_closures)
    print(f"{name}: {len(anim['channels'])} continuous tracks, max rotation step {peak_angle:.2f} deg")
