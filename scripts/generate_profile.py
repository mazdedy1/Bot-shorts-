"""Lengkapi rig.json tiap hero: movement, ekspresi, gestur, mulut (dibantu Gemini).

  python scripts/generate_profile.py characters/nama [...] [--mock]
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import bone_side, load_json, save_json  # noqa: E402

DEFAULT_MODEL = "gemini-3.8-flash"

SYSTEM = """Anda rigger animasi. Dari foto tampak depan dan data rig sebuah hero,
tentukan profil geraknya. Balas HANYA JSON valid:
{"personality":"1 kalimat",
 "movement":"walk|float|hop|glide|none",
 "mouth_type":"shape|jaw|head|body|none",
 "mouth_shape_key":"nama atau kosong",
 "head_bone":"nama atau kosong",
 "pose_bones":["maks 20 nama bone badan, kepala, lengan"],
 "bone_hints":{"NamaBone":"arah rotasi"},
 "leg_bones":{"left_up":"","left_low":"","right_up":"","right_low":""},
 "expressions":{"netral":{"shapes":{},"bones":{}},"senang":{},"marah":{},"sedih":{},"kaget":{}},
 "gestures":{"diam":{"bones":{}},"tunjuk":{},"lambai":{},"angguk":{},"geleng":{},"khas":{}}}

Aturan:
- Hanya pakai nama dari all_bones dan all_shape_keys. Jangan mengarang nama.
- Rotasi derajat pada sumbu ruang karakter, ikuti bone_hints, maks 60.
- Sesuaikan dengan bentuk hero: tanpa kaki atau melayang pakai float; bentuk kaku pakai
  hop atau glide; mulut tertutup topeng atau tidak ada pakai head atau body.
- Jika tidak ada shape key wajah, ekspresi dibentuk lewat kepala dan badan.
- pose_bones dan leg_bones: pertahankan yang sudah terdeteksi, lengkapi bila kosong.
"""


def default_presets(rig):
    """Preset dasar tanpa AI, disesuaikan dengan bone yang dimiliki hero."""
    bones = rig.get("pose_bones", [])
    hints = rig.get("bone_hints", {})
    head = rig.get("head_bone") or ""
    spine = next((b for b in bones if "spine" in b.lower()), "")

    def arm(side, forearm):
        for b in bones:
            low = b.lower()
            is_fore = "forearm" in low or "lowerarm" in low or "lower_arm" in low
            if "arm" in low and is_fore == forearm and bone_side(b) == side:
                return b
        return ""

    def bend(bone, deg):
        """Tekuk siku mengikuti konvensi di bone_hints."""
        if "z=" in hints.get(bone, ""):
            return [0, 0, -deg if bone_side(bone) == "left" else deg]
        return [-deg, 0, 0]

    def pose(pairs):
        return {"shapes": {}, "bones": {b: v for b, v in pairs if b}}

    right, right_fore = arm("right", False), arm("right", True)
    gestures = {
        "diam": pose([]),
        "tunjuk": pose([(right, [-45, 0, 0])]),
        "lambai": pose([(right, [0, 55, 0]), (right_fore, bend(right_fore, 45))]),
        "jelaskan": pose([(arm("left", True), bend(arm("left", True), 45)),
                          (right_fore, bend(right_fore, 45))]),
        "angguk": pose([(head, [15, 0, 0])]),
        "geleng": pose([(head, [0, 0, 18])]),
    }
    expressions = {
        "netral": pose([]),
        "senang": pose([(head, [-6, 0, 6])]),
        "marah": pose([(head, [8, 0, 0]), (spine, [8, 0, 0])]),
        "sedih": pose([(head, [18, 0, 0]), (spine, [6, 0, 0])]),
        "kaget": pose([(head, [-12, 0, 0]), (spine, [-6, 0, 0])]),
    }
    words = {"senang": ("smile", "joy", "happy"), "marah": ("angry", "anger"),
             "sedih": ("sad", "sorrow"), "kaget": ("surprise", "shock")}
    for name, keys in words.items():
        for shape in rig.get("expression_shape_keys", []):
            if any(k in shape.lower() for k in keys):
                expressions[name]["shapes"][shape] = 0.8
    return expressions, gestures


def clean_presets(value, rig):
    """Buang nama yang tidak dimiliki hero dan batasi nilainya."""
    result = {}
    if not isinstance(value, dict):
        return result
    for name, preset in list(value.items())[:12]:
        if not isinstance(preset, dict):
            continue
        bones = {}
        for bone, rot in (preset.get("bones") or {}).items():
            if (bone in rig["pose_bones"] and isinstance(rot, list) and len(rot) == 3
                    and all(isinstance(v, (int, float)) and math.isfinite(v) for v in rot)):
                bones[bone] = [max(-60, min(60, v)) for v in rot]
        shapes = {}
        for shape, v in (preset.get("shapes") or {}).items():
            if shape in rig["expression_shape_keys"] and isinstance(v, (int, float)):
                shapes[shape] = max(0, min(1, v))
        result[name] = {"shapes": shapes, "bones": bones}
    return result


def merge_presets(target, incoming):
    """Preset dari Gemini menimpa default hanya bila isinya tidak kosong.

    Contoh format di SYSTEM berisi {} untuk beberapa preset; tanpa pengaman ini
    Gemini yang menirunya akan menghapus semua preset default.
    """
    for name, preset in incoming.items():
        if preset["bones"] or preset["shapes"]:
            target[name] = preset


def apply_ai(rig, data):
    names, shapes = set(rig["all_bones"]), set(rig["all_shape_keys"])
    rig["personality"] = str(data.get("personality", ""))[:200]

    extra = [b for b in data.get("pose_bones", []) if b in names and b not in rig["pose_bones"]]
    rig["pose_bones"] = (rig["pose_bones"] + extra)[:30]
    for bone, hint in (data.get("bone_hints") or {}).items():
        if bone in rig["pose_bones"]:
            rig["bone_hints"].setdefault(bone, str(hint)[:200])
    for part, bone in (data.get("leg_bones") or {}).items():
        if part in ("left_up", "left_low", "right_up", "right_low") and bone in names:
            rig["leg_bones"].setdefault(part, bone)
    if data.get("head_bone") in names:
        rig["head_bone"] = data["head_bone"]
    if data.get("mouth_shape_key") in shapes:
        rig["mouth_shape_key"] = data["mouth_shape_key"]
        rig["expression_shape_keys"] = [
            k for k in rig["expression_shape_keys"] if k != rig["mouth_shape_key"]]

    # Pilihan Gemini hanya dipakai bila rig memang mampu.
    mouth = data.get("mouth_type")
    able = {"shape": bool(rig["mouth_shape_key"]), "jaw": bool(rig["mouth_bone"]),
            "head": bool(rig["head_bone"]), "body": True, "none": True}
    if able.get(mouth):
        rig["mouth_type"] = mouth
    movement = data.get("movement")
    if movement in ("float", "hop", "glide", "none") or (
            movement == "walk" and len(rig["leg_bones"]) == 4):
        rig["movement"] = movement
    rig["capabilities"]["has_legs"] = len(rig["leg_bones"]) == 4
    rig["capabilities"]["has_mouth"] = rig["mouth_type"] in ("shape", "jaw")


def call_gemini(rig, preview, model):
    from google import genai
    from google.genai import types

    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("GEMINI_API_KEY belum diset (atau pakai --mock).")
    client = genai.Client(api_key=api_key)
    contents = [json.dumps({k: v for k, v in rig.items() if k not in ("expressions", "gestures")})]
    if preview.is_file():
        contents.insert(0, types.Part.from_bytes(data=preview.read_bytes(), mime_type="image/png"))
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM, response_mime_type="application/json")
    for attempt in range(1, 5):
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
            data = json.loads(response.text)
            if not isinstance(data, dict):
                raise ValueError("balasan bukan objek JSON")
            return data
        except Exception as exc:  # termasuk 429/503 dan JSON rusak
            print(f"[gemini] percobaan {attempt} gagal: {exc}")
            if attempt == 4:
                raise SystemExit(f"Gemini gagal: {exc}")
            time.sleep(5 * 2 ** attempt)


def process(folder, mock, model):
    rig_path = folder / "rig.json"
    rig = load_json(rig_path)
    data = {} if mock else call_gemini(rig, folder / "preview.png", model)
    if data:
        apply_ai(rig, data)
    expressions, gestures = default_presets(rig)
    merge_presets(expressions, clean_presets(data.get("expressions"), rig))
    merge_presets(gestures, clean_presets(data.get("gestures"), rig))
    rig["expressions"], rig["gestures"] = expressions, gestures
    save_json(rig_path, rig)
    print(f"[profil] {folder.name}: movement={rig['movement']}, mulut={rig['mouth_type']}, "
          f"{len(expressions)} ekspresi, {len(gestures)} gestur")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--mock", action="store_true")
    args = ap.parse_args()
    model = os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
    for folder in args.folders:
        process(Path(folder), args.mock, model)


if __name__ == "__main__":
    main()
