import json, os, sys, time, urllib.request, urllib.error
from common import *

MODELS = [m for m in [os.getenv("GEMINI_MODEL"), "gemini-3.8-flash", "gemini-3.6-flash", "gemini-3.5-flash-lite"] if m]

def prompt():
    hero = load(ROOT / "character.json")
    old = [h["judul"] for h in load(ROOT / "history.json")][-60:]
    return f"""Tulis cerita ORISINAL YouTube Shorts bahasa Indonesia, santai, lucu, penuh plot twist.
Tokoh utama selalu {hero['nama']} ({hero['sifat']}), id "hero". Pilih sendiri ide yang absurd dan mudah dipahami.
Jangan mengulang judul/ide ini: {old}. {os.getenv('IDE', '')}
Cerita utuh terdiri dari 3 babak (total 24 adegan), hook di adegan pertama, minimal 3 plot twist
yang petunjuknya ditanam lebih dulu, twist terbesar di akhir. Narasi harus cocok dengan yang terlihat.
Hanya pakai pilihan berikut. lokasi: {LOC}. siapa: {SIAPA}. aksi: {AKSI}. emosi: {EMOSI}.
objek: {BESAR + KECIL} atau null. Objek kecil bisa diangkat dengan aksi "angkat". kamera: {KAMERA}.
Maksimal 3 pemain per adegan, maksimal 2 jika ada objek besar. stiker: efek suara pendek (mis. "KRAAK!") atau null, maksimal 8 adegan.
gaya: arahan ekspresi suara adegan itu dalam bahasa Inggris, maksimal 6 kata (mis. "whispering, suspicious").
vokal: salah satu "<gasp>", "<laugh>", "<sigh>", "<short pause>" atau null (pakai seperlunya).
tempo: "lambat" (tegang, misteri, sebelum twist), "normal", atau "cepat" (aksi, panik, kejar-kejaran).
jeda: diam setelah adegan dalam detik, 0 sampai 1.5. Pakai 0.8-1.5 tepat sebelum dan sesudah twist, 0-0.2 saat aksi cepat.
gaya hanya berisi emosi/nada, jangan menyebut kecepatan.
NARASI ADALAH DONGENG, BUKAN PETUNJUK ADEGAN. Ceritakan keinginan, masalah, akibat, dan kejutan.
Buruk: "Kiko bicara gembira kepada penyihir." Bagus: "Kiko yakin telur ini bakal bikin dia kaya raya!"
Jangan menulis "bicara", "masuk lalu", "menangis gembira". Sebut tokoh utama dengan namanya, jangan "hero".
Benda penting yang diceritakan harus ada di objek. Tiap adegan harus ada kejadian, saling berkaitan sebab-akibat.
Ganti lokasi setiap 2-4 adegan; lokasi "kamar" maksimal 4 adegan.
Balas JSON saja:
{{"judul":"","twist":["","",""],"adegan":[{{"narasi":"","lokasi":"","objek":null,"kamera":"","fokus":"hero","stiker":null,"gaya":"","vokal":null,"tempo":"normal","jeda":0.2,
"pemain":[{{"siapa":"hero","aksi":"","emosi":""}}]}}]}}"""

def call(model, text):
    req = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": text}]}],
                         "generationConfig": {"responseMimeType": "application/json"}}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    with urllib.request.urlopen(req, timeout=150) as r:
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

BABAK = ["Babak 1 dari 3: hook, pengenalan, tanam petunjuk, akhiri dengan plot twist pertama. Isi judul.",
         "Babak 2 dari 3: lanjutkan, masalah membesar, akhiri dengan plot twist kedua.",
         "Babak 3 dari 3: klimaks, plot twist terbesar, lalu penutup lucu."]

def words(adegan): return sum(len(str(a.get("narasi", "")).split()) for a in adegan)

def write_part(n, story):
    """Satu babak = 8 adegan. Permintaan pendek lebih mudah dipenuhi model ringan."""
    ask = (prompt() + f"\n\nTULIS HANYA {BABAK[n]}\nTepat 8 adegan. SETIAP narasi 11-14 kata (total sekitar 100 kata). "
           "Isi twist dengan 1 twist babak ini.")
    if story: ask += "\nCerita sejauh ini (lanjutkan, jangan diulang): " + json.dumps(
        {"judul": story[0].get("judul"), "narasi": [a["narasi"] for p in story for a in p["adegan"]]}, ensure_ascii=False)
    note = ""
    for i in range(9):
        model = MODELS[i % len(MODELS)]  # model sibuk -> langsung ganti model
        try:
            part = call(model, ask + note)
            count = words(part["adegan"])
            if len(part["adegan"]) < 6 or not 75 <= count <= 140:
                note = (f"\nDraf tadi hanya {len(part['adegan'])} adegan, {count} kata. Tulis ulang: 8 adegan, "
                        "tiap narasi 11-14 kata.\nDraf: " + json.dumps(part, ensure_ascii=False))
                raise ValueError(f"{count} kata, harus 75-140")
            print(f"Babak {n + 1}: {model}, {count} kata"); return part
        except urllib.error.HTTPError as e:
            print(model, "HTTP", e.code, e.read()[:200]); time.sleep(20 if i < 3 else 60)
        except Exception as e:
            print(model, "gagal:", e); time.sleep(8)
    sys.exit(f"Babak {n + 1} gagal 9 kali, lihat log di atas. Coba Run lagi nanti.")

def write_story():
    parts = []
    for n in range(3): parts.append(write_part(n, parts))
    return clean({"judul": parts[0].get("judul") or "Tanpa judul",
                  "twist": [t for p in parts for t in p.get("twist", []) if t],
                  "adegan": [a for p in parts for a in p["adegan"]]})

if __name__ == "__main__":
    if "--mock" in sys.argv:
        save(BUILD / "story.json", clean(load(ROOT / "sample_story.json"))); sys.exit()
    s = write_story()
    save(BUILD / "story.json", s); print("OK:", s["judul"])
