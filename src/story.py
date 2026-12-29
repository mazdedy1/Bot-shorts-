import json, os, sys, time, urllib.request, urllib.error
from common import *

MODELS = [m for m in [os.getenv("GEMINI_MODEL"), "gemini-3.8-flash", "gemini-3.5-flash-lite"] if m]

def prompt():
    hero = load(ROOT / "character.json")
    old = [h["judul"] for h in load(ROOT / "history.json")][-60:]
    return f"""Tulis cerita ORISINAL YouTube Shorts bahasa Indonesia, santai, lucu, penuh plot twist.
Tokoh utama selalu {hero['nama']} ({hero['sifat']}), id "hero". Pilih sendiri ide yang absurd dan mudah dipahami.
Jangan mengulang judul/ide ini: {old}. {os.getenv('IDE', '')}
Aturan: 22-26 adegan; total narasi 280-320 kata; kalimat pendek; hook di adegan pertama; minimal 3 plot twist
yang petunjuknya ditanam lebih dulu; twist terbesar di akhir. Narasi harus cocok dengan yang terlihat.
Hanya pakai pilihan berikut. lokasi: {LOC}. siapa: {SIAPA}. aksi: {AKSI}. emosi: {EMOSI}.
objek: {BESAR + KECIL} atau null. Objek kecil bisa diangkat dengan aksi "angkat". kamera: {KAMERA}.
Maksimal 3 pemain per adegan, maksimal 2 jika ada objek besar. stiker: efek suara pendek (mis. "KRAAK!") atau null, maksimal 8 adegan.
gaya: arahan ekspresi suara adegan itu dalam bahasa Inggris, maksimal 6 kata (mis. "whispering, suspicious").
vokal: salah satu "<gasp>", "<laugh>", "<sigh>", "<short pause>" atau null (pakai seperlunya).
tempo: "lambat" (tegang, misteri, sebelum twist), "normal", atau "cepat" (aksi, panik, kejar-kejaran).
jeda: diam setelah adegan dalam detik, 0 sampai 1.5. Pakai 0.8-1.5 tepat sebelum dan sesudah twist, 0-0.2 saat aksi cepat.
gaya hanya berisi emosi/nada, jangan menyebut kecepatan.
Balas JSON saja:
{{"judul":"","twist":["","",""],"adegan":[{{"narasi":"","lokasi":"","objek":null,"kamera":"","fokus":"hero","stiker":null,"gaya":"","vokal":null,"tempo":"normal","jeda":0.2,
"pemain":[{{"siapa":"hero","aksi":"","emosi":""}}]}}]}}"""

def call(model, text):
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": text}]}],
                         "generationConfig": {"responseMimeType": "application/json"}}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    with urllib.request.urlopen(req, timeout=300) as r:
        res = json.load(r)
    if res.get("promptFeedback", {}).get("blockReason"):
        raise ValueError("Permintaan DITOLAK: " + res["promptFeedback"]["blockReason"])
    c = res["candidates"][0]
    if c.get("finishReason") != "STOP":
        raise ValueError("Jawaban tidak selesai: " + str(c.get("finishReason")))
    return json.loads("".join(p.get("text", "") for p in c["content"]["parts"]))

def clean(s):
    pick = lambda v, opts: v if v in opts else opts[0]
    out = []
    for a in s["adegan"]:
        objek = a.get("objek") if a.get("objek") in BESAR + KECIL else None
        pemain, seen = [], set()
        for p in a.get("pemain", []):
            who = pick(p.get("siapa"), SIAPA)
            if who in seen: continue
            seen.add(who)
            aksi = pick(p.get("aksi"), AKSI)
            if aksi == "angkat" and objek not in KECIL: aksi = "tunjuk"
            pemain.append({"siapa": who, "aksi": aksi, "emosi": pick(p.get("emosi"), EMOSI)})
        pemain = pemain[:2 if objek in BESAR else 3] or [{"siapa": "hero", "aksi": "diam", "emosi": "kaget"}]
        out.append({"narasi": str(a["narasi"]).strip(), "lokasi": pick(a.get("lokasi"), LOC), "objek": objek,
                    "kamera": pick(a.get("kamera"), KAMERA), "fokus": a.get("fokus"),
                    "gaya": str(a.get("gaya") or "cheerful storyteller")[:60],
                    "tempo": a.get("tempo") if a.get("tempo") in ("lambat", "normal", "cepat") else "normal",
                    "jeda": max(0.0, min(1.5, float(a.get("jeda") or 0))),
                    "vokal": a.get("vokal") if a.get("vokal") in ("<gasp>", "<laugh>", "<sigh>", "<short pause>") else None,
                    "stiker": (str(a.get("stiker") or "")[:12].upper().replace("{", "") or None), "pemain": pemain})
    return {"judul": s["judul"], "twist": s.get("twist", []), "adegan": [a for a in out if a["narasi"]]}

def check(s):
    words = sum(len(a["narasi"].split()) for a in s["adegan"])
    if not 260 <= words <= 350: raise ValueError(f"jumlah kata {words}, harus 260-350")
    if len(s["twist"]) < 3: raise ValueError("twist kurang dari 3")

if __name__ == "__main__":
    if "--mock" in sys.argv:
        save(BUILD / "story.json", clean(load(ROOT / "sample_story.json"))); sys.exit()
    note = ""
    for i in range(6):
        model = MODELS[min(i // 2, len(MODELS) - 1)]
        try:
            s = clean(call(model, prompt() + note)); check(s)
            save(BUILD / "story.json", s); print("OK:", model, s["judul"]); break
        except urllib.error.HTTPError as e:
            print(model, "HTTP", e.code, e.read()[:300]); time.sleep(40)
        except Exception as e:
            print(model, "gagal:", e); note = f"\nPercobaan sebelumnya gagal: {e}. Perbaiki."; time.sleep(10)
    else:
        sys.exit("Gemini gagal 6 kali, lihat log di atas.")
