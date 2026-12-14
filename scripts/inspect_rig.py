"""Ekstrak bone dan shape key dari .glb ke rig.json.

Pemakaian:
  blender -b --python-exit-code 1 -P scripts/inspect_rig.py -- characters/nama/model.glb [...]

rig.json selalu dibuat ulang. Koreksi manual ditaruh di overrides.json (tidak pernah ditimpa).
"""
import math
import re
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import bone_side, find_leg_bones, save_json  # noqa: E402

MOUTH_CANDIDATES = [
    "mouthOpen", "jawOpen", "MouthOpen", "mouth_open", "viseme_aa",
    "Fcl_MTH_A", "A", "aa", "Ah",
]


def classify(name):
    """Kembalikan (bagian, sisi) dari nama bone."""
    side = bone_side(name)
    low = name.split(":")[-1].lower()
    if re.search(r"thumb|index|middle|ring|pinky|little|finger|toe|end|twist|ik|pole|leg|thigh|calf", low):
        return None, side
    if re.search(r"fore_?arm|lower_?arm", low):
        return "forearm", side
    if "shoulder" in low or "clavicle" in low:
        return "shoulder", side
    if "hand" in low:
        return "hand", side
    if "arm" in low and side:
        return "arm", side
    if "pelvis" in low:
        return "hips", side
    for part in ("head", "neck", "chest", "spine", "hips"):
        if part in low:
            return part, side
    return None, side


def hint_for(part, side, t_pose):
    """Petunjuk arah rotasi (sumbu ruang karakter) untuk Gemini."""
    s = 1 if side == "left" else -1
    if part in ("head", "neck", "spine", "chest", "hips"):
        return ("x+ menunduk/condong depan, z+ menoleh ke kiri karakter, "
                "y+ miring ke kiri karakter. Maks 25.")
    if part == "arm":
        return f"Lengan atas {side}: y={-30 * s} mengangkat ke samping; x negatif ke depan. Maks 60."
    if part == "forearm":
        bend = f"z={-40 * s}" if t_pose else "x=-40"
        return f"Siku {side}: {bend} menekuk ke depan. Arah sebaliknya dilarang."
    if part == "hand":
        return "Pergelangan tangan: maks 25."
    return "Bahu: maks 10."


def render_preview(path):
    """Foto tampak depan, dipakai Gemini untuk mengenali bentuk hero."""
    scene = bpy.context.scene
    meshes = [o for o in scene.objects if o.type == "MESH" and o.visible_get()]
    points = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    low = Vector([min(p[i] for p in points) for i in range(3)])
    high = Vector([max(p[i] for p in points) for i in range(3)])
    center, size = (low + high) / 2, max(high.x - low.x, high.z - low.z)
    cam = bpy.data.objects.new("PreviewCam", bpy.data.cameras.new("PreviewCam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = size * 1.15
    cam.data.clip_end = size * 20
    cam.location = (center.x, low.y - size * 3, center.z)
    cam.rotation_euler = (math.radians(90), 0, 0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "TEXTURE"
    scene.render.resolution_x = scene.render.resolution_y = 768
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def inspect(model_path):
    model_path = Path(model_path).resolve()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(model_path))
    # Buang bentuk bantu bone agar tidak ikut terfoto.
    widgets = set()
    for arm in (o for o in bpy.context.scene.objects if o.type == "ARMATURE"):
        for pb in arm.pose.bones:
            if pb.custom_shape:
                widgets.add(pb.custom_shape)
                pb.custom_shape = None
    for widget in widgets:
        bpy.data.objects.remove(widget)
    # Sebagian GLB menyimpan bobot shape key bukan nol; foto harus pose netral.
    for mesh in (o for o in bpy.context.scene.objects if o.type == "MESH"):
        if mesh.data.shape_keys:
            for key in mesh.data.shape_keys.key_blocks[1:]:
                key.value = 0.0
    bpy.context.view_layer.update()

    bones, parts, base_pose, jaw, head = [], {}, {}, "", ""
    armatures = [o for o in bpy.context.scene.objects if o.type == "ARMATURE"]
    for arm in armatures:
        for bone in arm.data.bones:
            bones.append(bone.name)
            if "jaw" in bone.name.lower() and not jaw:
                jaw = bone.name
            part, side = classify(bone.name)
            if not part or (part in ("arm", "forearm", "hand", "shoulder") and not side):
                continue
            parts[bone.name] = (part, side)
            if part == "head" and not head:
                head = bone.name
            if part == "arm":
                d = arm.matrix_world.to_3x3() @ (bone.tail_local - bone.head_local)
                below = math.degrees(math.asin(max(-1, min(1, -d.normalized().z))))
                lower = round(max(0.0, 75.0 - below), 1)
                if lower > 5:
                    base_pose[bone.name] = [0, lower if side == "left" else -lower, 0]

    shape_keys = []
    for mesh in (o for o in bpy.context.scene.objects if o.type == "MESH"):
        if mesh.data.shape_keys:
            for key in mesh.data.shape_keys.key_blocks[1:]:
                if key.name not in shape_keys:
                    shape_keys.append(key.name)
    mouth = next((c for c in MOUTH_CANDIDATES if c in shape_keys), "")
    if not mouth:
        mouth = next((k for k in shape_keys if re.search(r"(?i)(mouth|jaw).*open", k)), "")

    legs = find_leg_bones(bones)
    mouth_type = "shape" if mouth else "jaw" if jaw else "head" if head else "body"
    movement = "walk" if len(legs) == 4 else "float" if armatures else "hop"
    rig = {
        "model": model_path.name,
        "height_m": 1.7,
        "scale": 1.0,
        "facing_offset_deg": 0,
        "movement": movement,
        "mouth_type": mouth_type,
        "mouth_shape_key": mouth,
        "mouth_open_max": 0.85,
        "mouth_bone": jaw,
        "mouth_bone_open_deg": 15,
        "head_bone": head,
        "leg_bones": legs,
        "expression_shape_keys": [k for k in shape_keys if k != mouth][:60],
        "pose_bones": list(parts),
        "bone_hints": {n: hint_for(p, s, bool(base_pose)) for n, (p, s) in parts.items()},
        "base_pose": base_pose,
        "capabilities": {
            "has_skeleton": bool(armatures),
            "has_mouth": mouth_type in ("shape", "jaw"),
            "has_face": bool(shape_keys),
            "has_arms": any(p == "arm" for p, _ in parts.values()),
            "has_legs": len(legs) == 4,
        },
        "expressions": {},
        "gestures": {},
        "all_bones": bones,
        "all_shape_keys": shape_keys,
    }
    save_json(model_path.parent / "rig.json", rig)
    render_preview(model_path.parent / "preview.png")
    print(f"[inspect] {model_path.parent.name}: {len(bones)} bone, {len(shape_keys)} shape key, "
          f"movement={movement}, mulut={mouth_type}")


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if not args:
        raise SystemExit("Berikan path .glb setelah '--'")
    for m in args:
        inspect(m)
