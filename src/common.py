import json, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
BUILD = ROOT / "build"
FPS = 24
LOC = ["pantai", "kastil", "desa", "hutan", "malam", "kamar"]
AKSI = ["diam", "bicara", "masuk", "lompat", "kaget", "tunjuk", "sorak", "nangis", "marah", "angkat"]
EMOSI = ["senang", "kaget", "sedih", "marah", "curiga"]
BESAR = ["pedang", "peti", "pintu", "perahu", "batu"]
KECIL = ["kunci", "telur", "mahkota"]
KAMERA = ["wide", "close", "low", "push"]
SIAPA = ["hero", "raja", "penyihir", "bajak_laut", "warga"]
def load(p): return json.loads(pathlib.Path(p).read_text(encoding="utf-8"))
def save(p, d):
    pathlib.Path(p).parent.mkdir(parents=True, exist_ok=True)
    pathlib.Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
