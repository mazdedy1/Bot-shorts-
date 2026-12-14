"""Helper bersama. Hanya pustaka standar, supaya bisa diimpor dari Python Blender."""
import json
import math
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def bone_side(name):
    """'left' / 'right' / None untuk nama Mixamo, VRM, Rigify, atau 3ds Max Biped."""
    n = name.split(":")[-1]
    if re.search(r"(?i)left", n) or re.search(r"(^|[ _.])[Ll]([ _.]|$)", n):
        return "left"
    if re.search(r"(?i)right", n) or re.search(r"(^|[ _.])[Rr]([ _.]|$)", n):
        return "right"
    return None


def find_leg_bones(names):
    """Cari bone paha (up) dan betis (low) kiri dan kanan."""
    found = {}
    for name in names:
        low = name.split(":")[-1].lower()
        side = bone_side(name)
        if not side or re.search(r"twist|ik|pole|end|toe|foot", low):
            continue
        if re.search(r"up_?leg|upper_?leg|thigh", low):
            found.setdefault(f"{side}_up", name)
        elif re.search(r"leg|shin|calf", low):
            found.setdefault(f"{side}_low", name)
    return found


def deep_merge(base, extra):
    """Nilai dari overrides.json menang; objek digabung, lainnya diganti."""
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            deep_merge(base[key], value)
        else:
            base[key] = value
    return base


def load_rig(char_dir):
    rig = load_json(char_dir / "rig.json")
    overrides = char_dir / "overrides.json"
    if overrides.is_file():
        deep_merge(rig, load_json(overrides))
    rig["_model_path"] = str(char_dir / rig.get("model", "model.glb"))
    return rig


def probe_duration(audio_path):
    """Durasi asli audio dalam detik, lewat ffprobe."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    duration = float(out)
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"Durasi audio tidak valid: {out}")
    return duration


def load_story(story_path):
    """Baca story.json beserta rig.json setiap karakter di cast."""
    story_path = Path(story_path).resolve()
    story = load_json(story_path)
    story_dir = story_path.parent
    story.setdefault("id", story_dir.name)
    story.setdefault("fps", 24)
    story.setdefault("resolution", [1280, 720])
    story.setdefault("audio", "voice.mp3")

    audio = story_dir / story["audio"]
    if not audio.is_file():
        raise FileNotFoundError(f"Audio tidak ditemukan: {audio}")
    if not story.get("cast"):
        raise ValueError("story.json wajib punya 'cast' minimal satu karakter")

    rigs, seen = {}, set()
    for member in story["cast"]:
        member.setdefault("character", member.get("id"))
        member.setdefault("id", member["character"])
        member.setdefault("position", [0, 0, 0])
        member.setdefault("rotation", [0, 0, 0])
        if member["id"] in seen:
            raise ValueError(f"ID cast ganda: {member['id']}")
        seen.add(member["id"])
        char_dir = ROOT / "characters" / member["character"]
        rig_path = char_dir / "rig.json"
        if not rig_path.is_file():
            raise FileNotFoundError(
                f"{rig_path} belum ada. Jalankan workflow Generate Hero JSON dulu.")
        rigs[member["id"]] = load_rig(char_dir)
    return story, rigs, story_dir, audio
