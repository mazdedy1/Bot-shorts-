"""Buat dua karakter boneka sederhana (GLB) untuk uji pipeline.

  blender -b --python-exit-code 1 -P scripts/make_demo_characters.py
File model.glb yang sudah ada tidak ditimpa.
"""
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent

# nama: (bone induk, head, tail)
BONES = {
    "Hips": (None, (0, 0, 0.8), (0, 0, 1.0)),
    "Spine": ("Hips", (0, 0, 1.0), (0, 0, 1.35)),
    "LeftUpLeg": ("Hips", (0.11, 0, 0.8), (0.11, 0, 0.42)),
    "LeftLeg": ("LeftUpLeg", (0.11, 0, 0.42), (0.11, 0, 0.02)),
    "RightUpLeg": ("Hips", (-0.11, 0, 0.8), (-0.11, 0, 0.42)),
    "RightLeg": ("RightUpLeg", (-0.11, 0, 0.42), (-0.11, 0, 0.02)),
    "Head": ("Spine", (0, 0, 1.38), (0, 0, 1.7)),
    "LeftArm": ("Spine", (0.27, 0, 1.3), (0.3, 0, 1.02)),
    "LeftForeArm": ("LeftArm", (0.3, 0, 1.02), (0.32, 0, 0.74)),
    "RightArm": ("Spine", (-0.27, 0, 1.3), (-0.3, 0, 1.02)),
    "RightForeArm": ("RightArm", (-0.3, 0, 1.02), (-0.32, 0, 0.74)),
}


def material(name, rgb):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*rgb, 1)
    return mat


def sphere(name, center, size, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=1, location=center)
    obj = bpy.context.object
    obj.name = name
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    return obj


def attach(obj, arm, bone):
    bpy.context.view_layer.update()
    world = obj.matrix_world.copy()
    obj.parent = arm
    obj.parent_type = "BONE"
    obj.parent_bone = bone
    obj.matrix_world = world


def shape_key(obj, name, transform):
    if not obj.data.shape_keys:
        obj.shape_key_add(name="Basis", from_mix=False)
    key = obj.shape_key_add(name=name, from_mix=False)
    key.value = 0.0
    for i, vert in enumerate(obj.data.vertices):
        key.data[i].co = transform(Vector(vert.co))


def build(folder, shirt):
    out = ROOT / "characters" / folder / "model.glb"
    if out.is_file():
        print(f"[demo] lewati, sudah ada: {out}")
        return
    bpy.ops.wm.read_factory_settings(use_empty=True)
    skin = material("Skin", (0.8, 0.5, 0.35))
    cloth = material("Cloth", shirt)
    dark = material("Dark", (0.04, 0.02, 0.02))

    arm = bpy.data.objects.new("Armature", bpy.data.armatures.new("Armature"))
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name, (parent, head, tail) in BONES.items():
        bone = arm.data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        if parent:
            bone.parent = arm.data.edit_bones[parent]
    bpy.ops.object.mode_set(mode="OBJECT")

    attach(sphere("Torso", (0, 0, 1.13), (0.23, 0.15, 0.3), cloth), arm, "Spine")
    attach(sphere("Pelvis", (0, 0, 0.82), (0.2, 0.14, 0.14), dark), arm, "Hips")
    for prefix, x in (("Left", 0.11), ("Right", -0.11)):
        attach(sphere(f"{prefix}Thigh", (x, 0, 0.61), (0.09, 0.09, 0.21), dark),
               arm, f"{prefix}UpLeg")
        attach(sphere(f"{prefix}Shin", (x, 0, 0.22), (0.075, 0.075, 0.22), dark),
               arm, f"{prefix}Leg")
    for prefix, s in (("Left", 1), ("Right", -1)):
        attach(sphere(f"{prefix}Upper", (0.285 * s, 0, 1.16), (0.07, 0.07, 0.17), cloth),
               arm, f"{prefix}Arm")
        attach(sphere(f"{prefix}Lower", (0.31 * s, 0, 0.88), (0.055, 0.055, 0.17), skin),
               arm, f"{prefix}ForeArm")

    attach(sphere("HeadMesh", (0, 0, 1.55), (0.2, 0.19, 0.22), skin), arm, "Head")
    for side, x in (("L", 0.07), ("R", -0.07)):
        eye = sphere(f"Eye{side}", (x, -0.18, 1.6), (0.028, 0.02, 0.035), dark)
        shape_key(eye, "blink", lambda co: Vector((co.x, co.y, co.z * 0.1)))
        attach(eye, arm, "Head")
    mouth = sphere("Mouth", (0, -0.185, 1.47), (0.065, 0.02, 0.01), dark)
    shape_key(mouth, "mouthOpen", lambda co: Vector((co.x * 0.85, co.y, co.z * 5)))
    shape_key(mouth, "smile", lambda co: Vector((co.x * 1.2, co.y, co.z + abs(co.x) * 0.45)))
    attach(mouth, arm, "Head")

    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_morph=True)
    print(f"[demo] dibuat: {out}")


build("hero_a", (0.03, 0.12, 0.6))
build("hero_b", (0.6, 0.05, 0.08))
