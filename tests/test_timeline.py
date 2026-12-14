"""Uji ketahanan build_timeline.sanitize terhadap keluaran LLM yang salah tipe.

  python tests/test_timeline.py

Hanya butuh numpy dan ffprobe (tanpa Blender, tanpa API).
"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_timeline as bt  # noqa: E402
from common import ROOT, load_story, probe_duration  # noqa: E402

CASES = {
    "kosong": {},
    "keyframes bukan list": {"keyframes": "x"},
    "characters berupa list": {"keyframes": [{"t": 1, "characters": [1, 2]}]},
    "t bukan angka": {"keyframes": [{"t": "abc", "characters": {}}, {"t": None}]},
    "bones/shapes/location string": {"keyframes": [{"t": 0, "characters": {
        "hero_a": {"bones": {"Head": "x"}, "shapes": "x", "location": "x"}}}]},
    "bones berupa list": {"keyframes": [{"t": 0, "characters": {
        "hero_a": {"bones": [1, 2], "expression": ["a"], "gesture": {"x": 1}}}}]},
    "camera string": {"keyframes": [{"t": 0, "camera": "x"}]},
    "camera inf": {"keyframes": [{"t": 0, "camera": {"location": [1e999, -3, 1], "lens": "a"}}]},
    "segments sampah": {"keyframes": [{"t": 0}],
                        "segments": [1, {"speaker": "hero_a"}, {"speaker": "hero_a", "start": "a", "end": 3}]},
    "segments bukan list": {"keyframes": [{"t": 0}], "segments": "x"},
    "t NaN": {"keyframes": [{"t": float("nan")}]},
    "expression berupa dict": {"keyframes": [{"t": 0, "characters": {"hero_a": {"expression": {"a": 1}}}}]},
}
# Kasus tanpa keyframe sama sekali boleh berhenti dengan pesan jelas (SystemExit), tidak boleh crash.
EXPECT_EXIT = {"kosong", "keyframes bukan list"}


def main():
    story, rigs, _, audio = load_story(ROOT / "stories" / "ep001" / "story.json")
    duration = probe_duration(audio)
    failed = 0
    for name, data in CASES.items():
        try:
            bt.sanitize(copy.deepcopy(data), copy.deepcopy(story), rigs, duration)
            ok = name not in EXPECT_EXIT
        except SystemExit:
            ok = name in EXPECT_EXIT
        except Exception as exc:  # noqa: BLE001
            print(f"CRASH {name}: {type(exc).__name__}: {exc}")
            ok = False
        print(("ok    " if ok else "GAGAL ") + name)
        failed += not ok

    bad = copy.deepcopy(story)
    bad["cast"][0]["path"] = [{"t": 0}]
    try:
        bt.sanitize({"keyframes": [{"t": 0}]}, bad, rigs, duration)
        print("GAGAL path tidak valid harus ditolak")
        failed += 1
    except ValueError:
        print("ok    path tidak valid ditolak dengan pesan jelas")

    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
