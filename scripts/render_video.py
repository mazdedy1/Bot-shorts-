"""Render episode di Blender (EEVEE) lalu gabungkan dengan MP3 asli via FFmpeg.

Pemakaian:
  blender -b --python-exit-code 1 -P scripts/render_video.py -- \
      --story stories/ep001/story.json [--timeline ...] [--output ...] \
      [--scale 50] [--samples 16] [--engine eevee|workbench] [--resume]
"""
import argparse
import math
import shutil
import subprocess
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, find_leg_bones, load_json, load_story  # noqa: E402


def parse_args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--story", required=True)
    ap.add_argument("--timeline")
    ap.add_argument("--output")
    ap.add_argument("--scale", type=int, default=100, help="persen resolusi render")
    ap.add_argument("--samples", type=int)
    ap.add_argument("--engine", choices=["eevee", "workbench"], default="eevee")
    ap.add_argument("--resume", action="store_true", help="lewati frame yang sudah ada")
    return ap.parse_args(argv)


def fcurves_of(id_block):
    """Semua F-curve milik objek. Blender 4.x: action.fcurves; 5.x: layered action."""
    data = id_block.animation_data
    action = data.action if data else None
    if action is None:
        return []
    if hasattr(action, "fcurves"):
        return list(action.fcurves)
    return [fc for layer in action.layers for strip in layer.strips
            for bag in strip.channelbags for fc in bag.fcurves]


def set_interpolation(id_block, data_path, kind="LINEAR"):
    """Ubah interpolasi semua keyframe pada satu properti (mis. 'location')."""
    for fc in fcurves_of(id_block):
        if fc.data_path == data_path:
            for point in fc.keyframe_points:
                point.interpolation = kind
            fc.update()


def import_glb(path):
    """Impor GLB dan kembalikan objek barunya (tanpa bentuk bantu bone)."""
    if not Path(path).is_file():
        raise FileNotFoundError(f"Model tidak ditemukan: {path}")
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    objs = [o for o in bpy.data.objects if o not in before]
    widgets = set()
    for o in objs:
        if o.type == "ARMATURE":
            for pb in o.pose.bones:
                if pb.custom_shape:
                    widgets.add(pb.custom_shape)
                    pb.custom_shape = None
    for w in widgets:
        if w in objs:
            objs.remove(w)
            bpy.data.objects.remove(w)
    return objs


def bounds(objs):
    points = [o.matrix_world @ Vector(c) for o in objs if o.type == "MESH" for c in o.bound_box]
    if not points:
        raise ValueError("Model tidak punya mesh")
    low = Vector([min(p[i] for p in points) for i in range(3)])
    high = Vector([max(p[i] for p in points) for i in range(3)])
    return low, high


class Character:
    def __init__(self, member, rig):
        self.id = member["id"]
        self.rig = rig
        self.member = member
        objs = import_glb(rig["_model_path"])

        for o in objs:
            o.animation_data_clear()
            if o.type == "MESH" and o.data.shape_keys:
                o.data.shape_keys.animation_data_clear()
                for key in o.data.shape_keys.key_blocks[1:]:
                    key.value = 0.0
            if o.type == "ARMATURE":
                for pb in o.pose.bones:
                    pb.matrix_basis = Matrix.Identity(4)
        bpy.context.view_layer.update()

        self.armatures = [o for o in objs if o.type == "ARMATURE"]
        self.meshes = [o for o in objs if o.type == "MESH"]

        # Normalisasi: tinggi = height_m * scale, telapak di z=0, pusat di x=y=0.
        low, high = bounds(objs)
        factor = rig.get("height_m", 1.7) * rig.get("scale", 1.0) / max(high.z - low.z, 1e-6)
        fit = bpy.data.objects.new(f"{self.id}_fit", None)
        self.root = bpy.data.objects.new(f"{self.id}_root", None)
        self.pivot = bpy.data.objects.new(f"{self.id}_pivot", None)
        for empty in (fit, self.root, self.pivot):
            bpy.context.scene.collection.objects.link(empty)
        for o in objs:
            if o.parent is None or o.parent not in objs:
                world = o.matrix_world.copy()
                o.parent = fit
                o.matrix_world = world
        self.pivot.parent = self.root
        fit.parent = self.pivot
        fit.scale = (factor,) * 3
        fit.location = (-(low.x + high.x) / 2 * factor,
                        -(low.y + high.y) / 2 * factor,
                        -low.z * factor)

    def find_bones(self, name):
        return [a.pose.bones[name] for a in self.armatures if name in a.pose.bones]

    def find_keys(self, name):
        found = []
        for m in self.meshes:
            keys = m.data.shape_keys
            if keys and name in keys.key_blocks:
                found.append(keys.key_blocks[name])
        return found

    def local_quat(self, pose_bone, delta_deg, previous):
        """Ubah rotasi sumbu ruang karakter (derajat) menjadi quaternion lokal bone."""
        def quat(v):
            return Euler([math.radians(a) for a in v], "XYZ").to_quaternion()

        base = self.rig.get("base_pose", {}).get(pose_bone.name, [0, 0, 0])
        rest = pose_bone.bone.matrix_local.to_quaternion()
        q = rest.inverted() @ (quat(delta_deg) @ quat(base)) @ rest
        if previous is not None:
            q.make_compatible(previous)
        return q

    def apply_keyframes(self, keyframes, fps, last_frame):
        states = [kf["characters"][self.id] for kf in keyframes]
        bone_names = set(self.rig.get("base_pose", {}))
        shape_names = set()
        for s in states:
            bone_names.update(s["bones"])
            shape_names.update(s["shapes"])

        previous = {}
        for kf, state in zip(keyframes, states):
            frame = min(last_frame, 1 + round(kf["t"] * fps))
            pos, rot = self.member["position"], self.member["rotation"]
            self.root.location = [pos[i] + state["location"][i] for i in range(3)]
            self.root.rotation_euler = (
                math.radians(rot[0]),
                math.radians(rot[1]),
                math.radians(rot[2] + state["rot_z"] + self.rig.get("facing_offset_deg", 0)),
            )
            self.root.keyframe_insert("location", frame=frame)
            self.root.keyframe_insert("rotation_euler", frame=frame)

            for name in bone_names:
                for pb in self.find_bones(name):
                    pb.rotation_mode = "QUATERNION"
                    q = self.local_quat(pb, state["bones"].get(name, [0, 0, 0]),
                                        previous.get((pb.id_data.name, name)))
                    previous[(pb.id_data.name, name)] = q
                    pb.rotation_quaternion = q
                    pb.keyframe_insert("rotation_quaternion", frame=frame)

            for name in shape_names:
                for key in self.find_keys(name):
                    key.value = state["shapes"].get(name, 0.0)
                    key.keyframe_insert("value", frame=frame)

        # Rute manual harus berkecepatan stabil; Bezier bawaan membuat karakter
        # melambat di tiap keyframe sehingga langkah kaki ikut tersendat.
        if self.member.get("path"):
            set_interpolation(self.root, "location", "LINEAR")

    def leg_bones(self):
        names = [b.name for arm in self.armatures for b in arm.data.bones]
        return dict(find_leg_bones(names), **(self.rig.get("leg_bones") or {}))

    def apply_movement(self, fps, total):
        """movement: walk, float, hop, glide, atau none."""
        style = self.member.get("movement") or self.rig.get("movement", "walk")
        if style == "none":
            return
        scene = bpy.context.scene
        samples = []
        for frame in range(1, total + 1):
            scene.frame_set(frame)
            samples.append((self.root.location.copy(), self.root.rotation_euler.copy()))

        legs = self.leg_bones() if style == "walk" else {}
        if style == "walk" and len(legs) < 4:
            print(f"[render] PERINGATAN: {self.id} bone kaki tidak lengkap: {legs}")
        stride = self.rig.get("stride_m", 1.1)  # jarak satu siklus dua langkah
        hover = self.rig.get("float_height_m", 0.25)
        phase, weight = 0.0, 0.0
        previous = {}
        for i, (location, rotation) in enumerate(samples):
            frame = i + 1
            if style == "float":
                bob = 0.06 * math.sin(2 * math.pi * i / fps / 2.5)
                self.root.location = location + Vector((0, 0, hover + bob))
                self.root.keyframe_insert("location", frame=frame)
                continue

            step = samples[min(i + 1, total - 1)][0] - samples[max(i - 1, 0)][0]
            span = max(1, min(i + 1, total - 1) - max(i - 1, 0))
            speed = math.hypot(step.x, step.y) / span * fps
            weight += 0.3 * (min(1.0, max(0.0, speed - 0.05) / 0.3) - weight)
            phase += 2 * math.pi * speed / fps / stride

            # Hadapkan badan ke arah jalan.
            turned = rotation.copy()
            if speed > 0.05:
                heading = math.atan2(step.x, -step.y)
                heading += math.radians(self.rig.get("facing_offset_deg", 0))
                diff = (heading - rotation.z + math.pi) % (2 * math.pi) - math.pi
                turned.z += diff * weight
            if style == "hop":
                self.root.location = location + Vector(
                    (0, 0, 0.14 * abs(math.sin(phase)) * weight))
                self.root.keyframe_insert("location", frame=frame)
            self.root.rotation_euler = turned
            self.root.keyframe_insert("rotation_euler", frame=frame)

            for side, offset in (("left", 0.0), ("right", math.pi)):
                p = phase + offset
                angles = {
                    "up": -28 * math.sin(p) * weight,
                    "low": 45 * max(0.0, math.cos(p)) * weight,
                }
                for part, angle in angles.items():
                    name = legs.get(f"{side}_{part}")
                    for pb in self.find_bones(name or ""):
                        pb.rotation_mode = "QUATERNION"
                        q = self.local_quat(pb, [angle, 0, 0], previous.get(name))
                        previous[name] = q
                        pb.rotation_quaternion = q
                        pb.keyframe_insert("rotation_quaternion", frame=frame)

    def apply_talk_motion(self, track, style):
        """Untuk hero tanpa mulut: kepala mengangguk atau badan bergoyang saat bicara."""
        heads = self.find_bones(self.rig.get("head_bone") or "")
        if style == "head" and heads:
            scene = bpy.context.scene
            samples = []
            for i in range(len(track)):
                scene.frame_set(i + 1)
                samples.append([pb.rotation_quaternion.copy()
                                if pb.rotation_mode == "QUATERNION"
                                else pb.matrix_basis.to_quaternion() for pb in heads])
            for i, v in enumerate(track):
                for pb, current in zip(heads, samples[i]):
                    rest = pb.bone.matrix_local.to_quaternion()
                    nod = Euler((math.radians(9 * v), 0, 0)).to_quaternion()
                    pb.rotation_mode = "QUATERNION"
                    pb.rotation_quaternion = current @ (rest.inverted() @ nod @ rest)
                    pb.keyframe_insert("rotation_quaternion", frame=i + 1)
            return
        for i, v in enumerate(track):
            self.pivot.location.z = 0.04 * v
            self.pivot.rotation_euler.x = math.radians(4 * v)
            self.pivot.keyframe_insert("location", frame=i + 1)
            self.pivot.keyframe_insert("rotation_euler", frame=i + 1)

    def apply_lipsync(self, track):
        style = self.rig.get("mouth_type", "shape")
        if style == "none":
            return
        if style in ("head", "body"):
            self.apply_talk_motion(track, style)
            return
        mouth = self.find_keys(self.rig.get("mouth_shape_key") or "")
        if mouth:
            amount = self.rig.get("mouth_open_max", 0.85)
            for i, v in enumerate(track):
                for key in mouth:
                    key.value = v * amount
                    key.keyframe_insert("value", frame=i + 1)
            return
        jaws = self.find_bones(self.rig.get("mouth_bone") or "")
        if not jaws:
            self.apply_talk_motion(track, "head")
            return
        degrees = self.rig.get("mouth_bone_open_deg", 15)
        for i, v in enumerate(track):
            for pb in jaws:
                pb.rotation_mode = "QUATERNION"
                pb.rotation_quaternion = self.local_quat(pb, [v * degrees, 0, 0], None)
                pb.keyframe_insert("rotation_quaternion", frame=i + 1)


def add_camera(keyframes, fps, last_frame):
    scene = bpy.context.scene
    cam = bpy.data.objects.new("Camera", bpy.data.cameras.new("Camera"))
    target = bpy.data.objects.new("CameraTarget", None)
    scene.collection.objects.link(cam)
    scene.collection.objects.link(target)
    track = cam.constraints.new("TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    scene.camera = cam

    def key(state, frame):
        cam.location = state["location"]
        target.location = state["target"]
        cam.data.lens = state["lens"]
        cam.keyframe_insert("location", frame=frame)
        target.keyframe_insert("location", frame=frame)
        cam.data.keyframe_insert("lens", frame=frame)

    previous = None
    previous_frame = 0
    for kf in keyframes:
        frame = min(last_frame, 1 + round(kf["t"] * fps))
        # Cut: tahan shot lama sampai satu frame sebelum pindah.
        if kf["camera"].get("cut") and previous and frame - 1 > previous_frame:
            key(previous, frame - 1)
        key(kf["camera"], frame)
        previous, previous_frame = kf["camera"], frame


def add_environment(story, story_dir):
    env = story.get("environment", {})
    scene = bpy.context.scene

    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (*env.get("sky_color", [0.35, 0.5, 0.8]), 1)
    bg.inputs["Strength"].default_value = env.get("ambient", 0.8)

    if env.get("model"):
        import_glb(story_dir / env["model"])
    else:
        bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, -0.001))
        mat = bpy.data.materials.new("Ground")
        mat.use_nodes = True
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (*env.get("ground_color", [0.3, 0.27, 0.24]), 1)
        bsdf.inputs["Roughness"].default_value = 0.9
        bpy.context.object.data.materials.append(mat)

    for name, rotation, energy, color in (
        ("Key", (50, 0, 35), 3.0, (1.0, 0.92, 0.82)),
        ("Fill", (65, 0, -50), 1.2, (0.75, 0.83, 1.0)),
        ("Rim", (-55, 0, 160), 2.0, (0.8, 0.9, 1.0)),
    ):
        light = bpy.data.lights.new(name, "SUN")
        light.energy = energy
        light.color = color
        obj = bpy.data.objects.new(name, light)
        obj.rotation_euler = [math.radians(a) for a in rotation]
        scene.collection.objects.link(obj)


def configure_render(story, args, frames_dir, total_frames, fps):
    scene = bpy.context.scene
    if args.engine == "workbench":
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "TEXTURE"
        scene.display.render_aa = "8"
    else:
        # Nama engine berbeda antara Blender 4.2-4.5 dan 5.x.
        try:
            scene.render.engine = "BLENDER_EEVEE_NEXT"
        except TypeError:
            scene.render.engine = "BLENDER_EEVEE"
        scene.eevee.taa_render_samples = args.samples or story.get("samples", 16)

    width, height = story["resolution"]
    layout = story.get("layout") or {}
    if layout.get("mode") == "stacked":
        width, height = layout.get("video_size", [720, 406])
    scene.render.resolution_x = width
    scene.render.resolution_y = height
    scene.render.resolution_percentage = args.scale
    scene.render.fps = fps
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.use_overwrite = not args.resume
    scene.render.filepath = str(frames_dir / "frame_")


def encode(story, story_dir, audio, frames_dir, output, fps, duration):
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-framerate", str(fps), "-start_number", "1", "-i", str(frames_dir / "frame_%04d.png"),
           "-i", str(audio)]
    layout = story.get("layout") or {}
    if layout.get("mode") == "stacked":
        # Header di atas, video 3D di tengah, latar blur di sisanya.
        w, h = layout.get("canvas", [720, 1280])
        vw, vh = layout.get("video_size", [720, 406])
        y = layout.get("video_y", 436)
        graph = (f"[0:v]scale={vw}:{vh},split=2[fg][bg];"
                 f"[bg]scale={w}:{h}:force_original_aspect_ratio=increase,"
                 f"crop={w}:{h},boxblur=24:2[back];"
                 f"[back][fg]overlay=(W-w)/2:{y}[v0]")
        label = "[v0]"
        if layout.get("header_image"):
            cmd += ["-i", str(story_dir / layout["header_image"])]
            graph += (f";[2:v]scale={w}:{y}:force_original_aspect_ratio=decrease[head];"
                      f"[v0][head]overlay=(W-w)/2:0[v1]")
            label = "[v1]"
        cmd += ["-filter_complex", graph, "-map", label]
    else:
        cmd += ["-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-map", "0:v"]
    cmd += ["-map", "1:a", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
            "-t", f"{duration:.6f}", "-movflags", "+faststart", str(output)]
    subprocess.run(cmd, check=True)


def main():
    args = parse_args()
    story, rigs, story_dir, audio = load_story(args.story)
    build = ROOT / "build" / story["id"]
    timeline = load_json(args.timeline or build / "timeline.json")
    fps, total = timeline["fps"], timeline["total_frames"]
    keyframes = timeline["keyframes"]

    frames_dir = build / "frames"
    if frames_dir.exists() and not args.resume:
        shutil.rmtree(frames_dir)
    frames_dir.mkdir(parents=True, exist_ok=True)
    output = Path(args.output).resolve() if args.output else ROOT / "output" / f"{story['id']}.mp4"
    output.parent.mkdir(parents=True, exist_ok=True)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    add_environment(story, story_dir)
    for member in story["cast"]:
        character = Character(member, rigs[member["id"]])
        character.apply_keyframes(keyframes, fps, total)
        character.apply_movement(fps, total)
        character.apply_lipsync(timeline["lipsync"][member["id"]])
    add_camera(keyframes, fps, total)
    configure_render(story, args, frames_dir, total, fps)

    print(f"[render] {total} frame @ {fps} fps")
    bpy.ops.render.render(animation=True)
    encode(story, story_dir, audio, frames_dir, output, fps, timeline["duration"])
    print(f"[render] selesai: {output}")


if __name__ == "__main__":
    main()
