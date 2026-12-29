"""Tahap syuting: Gemini menyusun shot berdasarkan waktu narasi yang sudah jadi."""
import json, sys
from common import *

def fallback(a):
    """Shot otomatis tiap +-2,5 detik bila Gemini gagal."""
    dur = a["frames"] / FPS
    n = max(1, round(dur / 2.5))
    who = [p["siapa"] for p in a["pemain"]]
    return [{"t": i * dur / n, "kamera": a["kamera"] if i == 0 else ("close" if i % 2 else "wide"),
             "fokus": who[i % len(who)], "aksi": {}, "emosi": {}} for i in range(n)]

def clean(a, shots):
    who = [p["siapa"] for p in a["pemain"]]
    dur, out = a["frames"] / FPS, []
    for s in sorted(shots, key=lambda s: float(s.get("t", 0))):
        t = max(0.0, float(s.get("t", 0)))
        if out and (t - out[-1]["t"] < 1.2 or t > dur - .8): continue
        aksi = {k: v for k, v in (s.get("aksi") or {}).items() if k in who and v in AKSI and v != "masuk"
                and (v not in ("angkat", "beri", "rebut") or a["objek"] in KECIL)}
        out.append({"t": t if out else 0.0, "kamera": s.get("kamera") if s.get("kamera") in KAMERA else "wide",
                    "fokus": s.get("fokus") if s.get("fokus") in who else who[0], "aksi": aksi, "lihat": bool(s.get("lihat")),
                    "efek": s.get("efek") if s.get("efek") in EFEK else None,
                    "ubah": s.get("ubah") if a["objek"] and s.get("ubah") in BESAR + KECIL else None,
                    "emosi": {k: v for k, v in (s.get("emosi") or {}).items() if k in who and v in EMOSI}})
    return out

def ask(scenes):
    from story import call, MODELS
    info = [{"i": i, "durasi": round(a["frames"] / FPS, 1), "objek": a["objek"], "pemain": a["pemain"],
             "kata": [[round(w[0], 1), w[2]] for w in a["words"]]} for i, a in enumerate(scenes)]
    text = f"""Kamu sutradara animasi Shorts. Untuk tiap adegan susun shot yang mengikuti waktu kata narasi:
ganti shot tiap 1,5-3 detik tepat saat kata penting, aksi dan reaksi harus sesuai kata yang sedang diucapkan,
tokoh yang tidak beraksi boleh bereaksi. Pilihan kamera {KAMERA}, aksi {AKSI}, emosi {EMOSI}.
fokus = siapa yang jadi pusat. Tokoh TIDAK menghadap kamera; mereka saling berhadapan atau melihat objek.
Isi "lihat": true hanya bila benar-benar perlu menatap penonton (mis. momen twist terbesar), maksimal 2 kali seluruh video. Hanya pakai pemain yang ada di adegan itu.
WAJIB ada interaksi: "lari" (mendekati fokus), "beri"/"rebut" (pindah objek kecil), "dorong" (fokus terjatuh), "jatuh".
"efek" per shot (atau null): {EFEK}. Pakai saat ada kejadian, terutama twist. "ubah": objek berubah jadi {BESAR + KECIL}.
Kamera "wajah" = close-up reaksi lebay. Balas JSON: {{"adegan":[{{"i":0,"shot":[{{"t":0,"kamera":"wide","fokus":"hero","aksi":{{"hero":"bicara"}},"emosi":{{"hero":"senang"}}}}]}}]}}
Data: {json.dumps(info, ensure_ascii=False)}"""
    for model in MODELS:
        try:
            return {d["i"]: d["shot"] for d in call(model, text)["adegan"]}
        except Exception as e:
            print(model, "gagal:", e)
    print("Sutradara Gemini gagal, pakai shot otomatis."); return {}

if __name__ == "__main__":
    tl = load(BUILD / "timeline.json")
    plan = {} if "--mock" in sys.argv else ask(tl["adegan"])
    for i, a in enumerate(tl["adegan"]):
        try: a["shot"] = clean(a, plan.get(i, [])) or fallback(a)
        except Exception as e: print("adegan", i, e); a["shot"] = fallback(a)
    used = 0  # batasi tatapan ke kamera
    for a in tl["adegan"]:
        for s in a["shot"]:
            if s.get("lihat"):
                used += 1
                if used > 2: s["lihat"] = False
    save(BUILD / "timeline.json", tl)
    print("Total shot:", sum(len(a["shot"]) for a in tl["adegan"]))
