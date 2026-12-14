"""Durasi MP3 + story + rig.json -> Gemini (keyframe utama) -> lip-sync -> timeline.json."""
import argparse
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, load_story, probe_duration, save_json  # noqa: E402

DEFAULT_MODEL = "gemini-3.8-flash"
SAMPLE_RATE = 16000
INLINE_LIMIT = 14 * 1024 * 1024
MAX_ANGLE = 75.0

SYSTEM = """Anda sutradara animasi 3D. Dengarkan audio lalu buat keyframe UTAMA saja.
Balas HANYA JSON valid dengan bentuk:
{"segments":[{"start":0.0,"end":2.5,"speaker":"id_cast"}],
 "keyframes":[{"t":0.0,
   "characters":{"id_cast":{"bones":{"NamaBone":[x,y,z]},"shapes":{"namaShapeKey":0.5},
                 "location":[dx,dy,dz],"rot_z":0,"expression":"netral","gesture":"diam"}},
   "camera":{"location":[x,y,z],"target":[x,y,z],"lens":50,"cut":false}}]}

Aturan:
- Koordinat Blender dalam meter: x+ kanan layar, y+ menjauhi kamera, z+ atas.
- bones: derajat, sumbu ruang karakter, relatif terhadap pose santai. Ikuti bone_hints.
- Hanya pakai nama cast, bone, shape key, expression, dan gesture yang tercantum. Nilai shape 0..1.
- Utamakan expression dan gesture milik hero; bones dan shapes hanya untuk variasi kecil.
- Perhatikan capabilities: jangan meminta gerakan yang tidak bisa dilakukan hero.
- location: pergeseran dari posisi awal (bukan posisi absolut). Jaga karakter tidak bertabrakan.
- rot_z: tambahan putaran badan dalam derajat; positif = menghadap lebih ke kanan layar.
- Karakter boleh berpindah bila cocok dengan dialog (maks 1 m per detik); diam bila tidak perlu.
- Kamera selalu di depan karakter (y negatif). cut=true berarti pindah shot seketika.
- segments mengikuti siapa yang benar-benar terdengar bicara; jeda tidak perlu dicatat.
- Pembicara menggerakkan tangan dan kepala; pendengar bereaksi halus. Variasikan ekspresi.
"""


def num(value, default=0.0, lo=-1e6, hi=1e6):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v)) if math.isfinite(v) else default


def as_dict(value):
    """Keluaran LLM tidak dijamin bertipe benar; apa pun selain objek dianggap kosong."""
    return value if isinstance(value, dict) else {}


def as_list(value):
    return value if isinstance(value, list) else []


def clean_path(member):
    """Validasi 'path' di story.json (ditulis manusia): pesan error jelas, bukan KeyError."""
    points = []
    for p in as_list(member.get("path")):
        offset = p.get("offset") if isinstance(p, dict) else None
        if not (isinstance(p, dict) and isinstance(offset, list) and len(offset) == 3):
            raise ValueError(
                f"path '{member['id']}' tidak valid; format titik: "
                '{"t": 0, "offset": [x, y, z]}')
        points.append({"t": num(p.get("t"), 0, 0, 1e6),
                       "offset": [num(v, 0, -50, 50) for v in offset]})
    return points


def vec3(value, default, limit):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return list(default)
    return [num(v, default[i], -limit, limit) for i, v in enumerate(value)]


def keyframe_count(duration):
    return max(15, min(30, round(duration / 2.5)))


def build_brief(story, rigs, duration, times):
    cast = []
    for m in story["cast"]:
        rig = rigs[m["id"]]
        bones = rig.get("pose_bones", [])
        cast.append({
            "id": m["id"],
            "role": m.get("role", ""),
            "voice_hint": m.get("voice_hint", ""),
            "start_position": m["position"],
            "start_rotation_deg": m["rotation"],
            "height_m": rig.get("height_m", 1.7),
            "bones": bones,
            "bone_hints": {b: rig.get("bone_hints", {}).get(b, "") for b in bones},
            "expression_shape_keys": rig.get("expression_shape_keys", []),
            "expressions": list(rig.get("expressions", {})),
            "gestures": list(rig.get("gestures", {})),
            "capabilities": rig.get("capabilities", {}),
            "movement": rig.get("movement", "walk"),
            "personality": rig.get("personality", ""),
        })
    return json.dumps({
        "title": story.get("title", ""),
        "synopsis": story.get("synopsis", ""),
        "duration_sec": round(duration, 3),
        "resolution": story["resolution"],
        "default_camera": story.get("camera", {}),
        "cast": cast,
        "keyframe_times_sec": times,
        "instruction": "Buat tepat satu keyframe untuk setiap waktu di keyframe_times_sec.",
    }, ensure_ascii=False)


def call_gemini(audio, brief, model, expected):
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("GEMINI_API_KEY belum diset (atau pakai --mock).")
    client = genai.Client(api_key=api_key)

    uploaded = None
    if audio.stat().st_size <= INLINE_LIMIT:
        audio_part = types.Part.from_bytes(data=audio.read_bytes(), mime_type="audio/mpeg")
    else:
        uploaded = client.files.upload(file=str(audio))
        while uploaded.state and uploaded.state.name == "PROCESSING":
            time.sleep(3)
            uploaded = client.files.get(name=uploaded.name)
        audio_part = uploaded

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM, response_mime_type="application/json")
    error = None
    try:
        for attempt in range(1, 5):
            try:
                response = client.models.generate_content(
                    model=model, contents=[audio_part, brief], config=config)
                data = json.loads(response.text)
                got = len(data.get("keyframes", []))
                if got < min(15, expected):
                    raise ValueError(f"Gemini hanya memberi {got} keyframe")
                return data
            except Exception as exc:  # termasuk 429/503 dan JSON rusak
                error = exc
                print(f"[gemini] percobaan {attempt} gagal: {exc}")
                if attempt < 4:
                    time.sleep(5 * 2 ** attempt)
    finally:
        if uploaded is not None:
            client.files.delete(name=uploaded.name)
    raise SystemExit(f"Gemini gagal: {error}")


def mock_data(story, rigs, duration, times):
    """Animasi prosedural untuk uji pipeline tanpa API."""
    ids = [m["id"] for m in story["cast"]]
    seg_len = duration / max(2, len(ids) * 2)
    segments = []
    i = 0
    while i * seg_len < duration - 1e-6:
        segments.append({"start": i * seg_len, "end": min(duration, (i + 1) * seg_len),
                         "speaker": ids[i % len(ids)]})
        i += 1
    cam = story.get("camera", {})
    keyframes = []
    for k, t in enumerate(times):
        chars = {}
        for n, cid in enumerate(ids):
            phase = k * 1.3 + n * 2.0
            bones = {}
            for bone in rigs[cid].get("pose_bones", []):
                low = bone.lower()
                if "head" in low:
                    bones[bone] = [6 * math.sin(phase), 0, 10 * math.sin(phase * 0.7)]
                elif "forearm" in low:
                    left = "left" in low
                    bend = 30 * abs(math.sin(phase))
                    bones[bone] = [0, 0, -bend if left else bend]
            gestures = list(rigs[cid].get("gestures", {})) or [""]
            expressions = list(rigs[cid].get("expressions", {})) or [""]
            chars[cid] = {"bones": bones, "shapes": {}, "location": [0, 0, 0], "rot_z": 0,
                          "gesture": gestures[(k // 2 + n) % len(gestures)],
                          "expression": expressions[(k // 3 + n) % len(expressions)]}
        keyframes.append({"t": t, "characters": chars, "camera": {
            "location": cam.get("location", [0, -4.5, 1.5]),
            "target": cam.get("target", [0, 0, 1.1]),
            "lens": cam.get("lens", 50), "cut": False}})
    return {"segments": segments, "keyframes": keyframes}


def expand_presets(src, rig):
    """Gabungkan preset expression + gesture dengan bones/shapes eksplisit."""
    bones, shapes = {}, {}
    for library, key in (("expressions", "expression"), ("gestures", "gesture")):
        name = src.get(key)
        preset = as_dict(rig.get(library, {}).get(name)) if isinstance(name, str) else {}
        bones.update(as_dict(preset.get("bones")))
        shapes.update(as_dict(preset.get("shapes")))
    bones.update(as_dict(src.get("bones")))
    shapes.update(as_dict(src.get("shapes")))
    return bones, shapes


def path_offset(path, t):
    """Interpolasi linear 'path' manual: [{"t": detik, "offset": [x,y,z]}]."""
    points = sorted(path, key=lambda p: p["t"])
    times = [p["t"] for p in points]
    return [float(np.interp(t, times, [p["offset"][i] for p in points])) for i in range(3)]


def sanitize(data, story, rigs, duration):
    """Buang nama yang tidak dikenal dan batasi semua angka dari model."""
    members = {m["id"]: m for m in story["cast"]}
    base_cam = story.get("camera", {})
    last_cam = {
        "location": base_cam.get("location", [0, -4.5, 1.5]),
        "target": base_cam.get("target", [0, 0, 1.1]),
        "lens": base_cam.get("lens", 50),
    }
    auto_cam = base_cam.get("auto", True)
    last_loc = {cid: [0, 0, 0] for cid in members}
    last_rz = {cid: 0.0 for cid in members}

    data = as_dict(data)
    raw = sorted((k for k in as_list(data.get("keyframes")) if isinstance(k, dict)),
                 key=lambda k: num(k.get("t")))
    keyframes = []
    for kf in raw:
        t = round(num(kf.get("t"), 0, 0, duration), 3)
        chars = {}
        source = as_dict(kf.get("characters"))
        for cid in members:
            src = as_dict(source.get(cid))
            rig = rigs[cid]
            allowed_bones = set(rig.get("pose_bones", []))
            allowed_shapes = set(rig.get("expression_shape_keys", []))
            allowed_shapes.discard(rig.get("mouth_shape_key"))
            last_loc[cid] = vec3(src.get("location"), last_loc[cid], 3.0)
            last_rz[cid] = num(src.get("rot_z"), last_rz[cid], -180, 180)
            bones, shapes = expand_presets(src, rig)
            chars[cid] = {
                "bones": {b: vec3(v, [0, 0, 0], MAX_ANGLE)
                          for b, v in bones.items() if b in allowed_bones},
                "shapes": {s: num(v, 0, 0, 1)
                           for s, v in shapes.items() if s in allowed_shapes},
                "location": last_loc[cid],
                "rot_z": last_rz[cid],
            }
        cam = as_dict(kf.get("camera"))
        if auto_cam:
            loc = vec3(cam.get("location"), last_cam["location"], 20)
            loc[1] = min(loc[1], -1.0)
            last_cam = {
                "location": loc,
                "target": vec3(cam.get("target"), last_cam["target"], 10),
                "lens": num(cam.get("lens"), last_cam["lens"], 20, 100),
            }
        entry = {"t": t, "characters": chars,
                 "camera": dict(last_cam, cut=bool(cam.get("cut")) and auto_cam)}
        if keyframes and keyframes[-1]["t"] == t:
            keyframes[-1] = entry
        else:
            keyframes.append(entry)
    if not keyframes:
        raise SystemExit("Tidak ada keyframe yang bisa dipakai.")
    if keyframes[0]["t"] > 0:
        keyframes.insert(0, dict(keyframes[0], t=0.0))
    if keyframes[-1]["t"] < duration:
        last = keyframes[-1]
        keyframes.append(dict(last, t=round(duration, 3), camera=dict(last["camera"], cut=False)))

    for cid, member in members.items():
        path = clean_path(member)
        if not path:
            continue
        # Waktu titik path ikut jadi keyframe supaya awal dan akhir jalan tepat.
        for point in path:
            t = round(num(point["t"], 0, 0, duration), 3)
            if all(k["t"] != t for k in keyframes):
                before = [k for k in keyframes if k["t"] < t] or keyframes[:1]
                keyframes.append(json.loads(json.dumps(dict(before[-1], t=t))))
                keyframes[-1]["camera"]["cut"] = False
                keyframes.sort(key=lambda k: k["t"])
        for kf in keyframes:
            kf["characters"][cid] = dict(kf["characters"][cid],
                                         location=path_offset(path, kf["t"]))

    segments = []
    for seg in as_list(story.get("segments")) or as_list(data.get("segments")):
        if not isinstance(seg, dict) or seg.get("speaker") not in members:
            continue
        start = num(seg.get("start"), 0, 0, duration)
        end = num(seg.get("end"), 0, 0, duration)
        if end > start:
            segments.append({"start": start, "end": end, "speaker": seg["speaker"]})
    segments.sort(key=lambda s: s["start"])
    if not segments and len(members) == 1:
        segments = [{"start": 0, "end": duration, "speaker": next(iter(members))}]
    if not segments:
        print("[timeline] PERINGATAN: tidak ada segmen pembicara; mulut tidak bergerak.")
    return keyframes, segments


def amplitude_envelope(audio, fps, total_frames):
    """RMS per frame dari PCM, dinormalisasi 0..1 dengan noise gate dan smoothing."""
    pcm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(audio), "-f", "s16le",
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-"],
        check=True, capture_output=True,
    ).stdout
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    rms = np.zeros(total_frames, dtype=np.float32)
    for i in range(total_frames):
        a = int(i * SAMPLE_RATE / fps)
        b = int((i + 1) * SAMPLE_RATE / fps)
        chunk = samples[a:b]
        if chunk.size:
            rms[i] = np.sqrt(np.mean(chunk * chunk))
    voiced = rms[rms > 0.005]
    if not voiced.size:
        return rms * 0
    floor = max(0.008, float(np.percentile(voiced, 10)) * 0.8)
    peak = max(float(np.percentile(voiced, 95)), floor + 1e-4)
    env = np.clip((rms - floor) / (peak - floor), 0, 1) ** 0.7
    out = np.zeros_like(env)
    prev = 0.0
    for i, v in enumerate(env):
        alpha = 0.8 if v > prev else 0.5  # buka cepat, tutup sedikit lebih halus
        prev += alpha * (v - prev)
        out[i] = prev if prev > 0.02 else 0.0
    return out


def lipsync_tracks(env, segments, ids, fps):
    tracks = {cid: np.zeros_like(env) for cid in ids}
    for seg in segments:
        a = max(0, int(math.floor(seg["start"] * fps)))
        b = min(len(env), int(math.ceil(seg["end"] * fps)))
        for cid in ids:
            tracks[cid][a:b] = 0  # segmen terbaru menang bila tumpang tindih
        tracks[seg["speaker"]][a:b] = env[a:b]
    return {cid: [round(float(v), 3) for v in track] for cid, track in tracks.items()}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--story", required=True)
    ap.add_argument("--out", help="default: build/<episode>/timeline.json")
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL)
    ap.add_argument("--mock", action="store_true", help="tanpa Gemini, untuk uji coba")
    args = ap.parse_args()

    story, rigs, _, audio = load_story(args.story)
    duration = probe_duration(audio)
    fps = int(story["fps"])
    total_frames = math.ceil(duration * fps - 1e-6)
    count = keyframe_count(duration)
    times = [round(duration * i / (count - 1), 3) for i in range(count)]

    if args.mock:
        data = mock_data(story, rigs, duration, times)
    else:
        data = call_gemini(audio, build_brief(story, rigs, duration, times), args.model, count)

    keyframes, segments = sanitize(data, story, rigs, duration)
    env = amplitude_envelope(audio, fps, total_frames)
    ids = [m["id"] for m in story["cast"]]
    out = Path(args.out) if args.out else ROOT / "build" / story["id"] / "timeline.json"
    save_json(out, {
        "episode": story["id"], "duration": duration, "fps": fps,
        "total_frames": total_frames, "keyframes": keyframes, "segments": segments,
        "lipsync": lipsync_tracks(env, segments, ids, fps),
    })
    print(f"[timeline] {out}: {duration:.3f}s, {total_frames} frame, "
          f"{len(keyframes)} keyframe, {len(segments)} segmen")


if __name__ == "__main__":
    main()
