import base64, difflib, json, os, re, subprocess, sys, time, urllib.request, urllib.error, wave
from common import *

MODELS = [m for m in [os.getenv("TTS_MODEL"), "gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"] if m]

def tts(story, out):
    """Satu request untuk seluruh narasi; tiap adegan punya gaya/ekspresi sendiri."""
    voice = load(ROOT / "character.json")["suara"]
    parts = [{"text": f"<short pause> {a['vokal'] or ''} {a['narasi']}", "speech_metadata": {"style": a["gaya"]}}
             for a in story["adegan"]]
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"voice": voice}}}}
    for i in range(4):
        model = MODELS[min(i // 2, len(MODELS) - 1)]
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": os.environ["GEMINI_API_KEY"]})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                res = json.load(r)
            c = res["candidates"][0]
            if c.get("finishReason") not in (None, "STOP"):
                raise ValueError("audio tidak selesai: " + c["finishReason"])
            out.write_bytes(b"".join(base64.b64decode(p["inlineData"]["data"])
                                     for p in c["content"]["parts"] if "inlineData" in p))
            print("Suara:", model); return
        except urllib.error.HTTPError as e:
            print(model, "HTTP", e.code, e.read()[:400]); time.sleep(45)
        except Exception as e:
            print(model, "gagal:", e); time.sleep(15)
    sys.exit("Gemini TTS gagal, lihat log (kemungkinan kuota habis).")

def ffmpeg(args, dst):
    subprocess.run(["ffmpeg", "-v", "error", "-y"] + args + ["-ar", "48000", "-ac", "1", str(dst)], check=True)
    with wave.open(str(dst)) as w: return w.getnframes() / w.getframerate()

def listen(path):
    from faster_whisper import WhisperModel
    model = WhisperModel("small", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(str(path), language="id", word_timestamps=True)
    return [[w.start, w.end, w.word.strip()] for s in segs for w in s.words]

def align(script, heard, dur):
    """Waktu (mulai, selesai) tiap kata naskah berdasarkan kata yang didengar Whisper."""
    norm = lambda w: re.sub(r"\W", "", w.lower())
    sm = difflib.SequenceMatcher(None, [norm(w) for w in script], [norm(w[2]) for w in heard], autojunk=False)
    t = [None] * len(script)
    hits = 0
    for i, j, n in sm.get_matching_blocks():
        for k in range(n): t[i + k] = (heard[j + k][0], heard[j + k][1]); hits += 1
    if hits < len(script) * .5:
        sys.exit(f"Audio tidak cocok dengan naskah ({hits}/{len(script)} kata). Jalankan ulang.")
    known = [(-1, (0, 0))] + [(i, x) for i, x in enumerate(t) if x] + [(len(script), (dur, dur))]
    for (i0, a), (i1, b) in zip(known, known[1:]):
        step = (b[0] - a[1]) / max(1, i1 - i0 - 1)
        for i in range(i0 + 1, i1): t[i] = (a[1] + step * (i - i0 - 1), a[1] + step * (i - i0))
    return t

def snap(times, path, window=.3):
    """Geser waktu kata ke awal/akhir suara yang benar-benar terdengar setelah/sebelum jeda."""
    import numpy as np
    with wave.open(str(path)) as w:
        rate = w.getframerate(); x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float)
    hop = rate // 100  # per 10 ms
    rms = np.sqrt((x[:len(x) // hop * hop].reshape(-1, hop) ** 2).mean(axis=1))
    loud = rms > max(150, np.percentile(rms, 95) * .06)
    onsets, offsets, quiet, last = [], [], 99, None
    for i, on in enumerate(loud):
        if on:
            if quiet >= 12:
                onsets.append(i / 100)
                if last is not None: offsets.append((last + 1) / 100)
            quiet, last = 0, i
        else: quiet += 1
    if last is not None: offsets.append((last + 1) / 100)
    out = [list(t) for t in times]
    for marks, side in ((onsets, 0), (offsets, 1)):
        for m in marks:
            i = min(range(len(out)), key=lambda k: abs(out[k][side] - m))
            if abs(out[i][side] - m) <= window: out[i][side] = m
    for i, t in enumerate(out):  # jaga urutan
        if i: t[0] = max(t[0], out[i - 1][0] + .02)
        t[1] = max(t[1], t[0] + .02)
    return [tuple(t) for t in out]

TEMPO = {"lambat": .9, "normal": 1.0, "cepat": 1.12}

def pace(story, times, src, dur):
    """Potong audio per adegan, atur tempo, tambah jeda. Subtitle ikut terhitung ulang."""
    idx = [0]
    for a in story["adegan"]: idx.append(idx[-1] + len(a["narasi"].split()))
    # titik potong di tengah jeda antar adegan agar kata tidak terpotong
    cuts = [0] + [(times[i - 1][1] + times[i][0]) / 2 for i in idx[1:-1]] + [dur]
    lens = [cuts[k + 1] - cuts[k] for k in range(len(story["adegan"]))]
    speech = sum(l / TEMPO[a["tempo"]] for l, a in zip(lens, story["adegan"]))
    pauses = sum(a["jeda"] for a in story["adegan"])
    fit = max(.9, min(1.15, speech / max(30, 120 - pauses)))  # dekati 2 menit
    scenes, start, pcm = [], 0, []
    for k, a in enumerate(story["adegan"]):
        f = max(.8, min(1.3, TEMPO[a["tempo"]] * fit))
        frames = max(1, round((lens[k] / f + a["jeda"]) * FPS))
        part = BUILD / f"p{k:02}.wav"
        ffmpeg(["-i", str(src), "-af",
                f"atrim={cuts[k]:.3f}:{cuts[k + 1]:.3f},asetpts=PTS-STARTPTS,atempo={f:.3f},apad",
                "-t", f"{frames / FPS:.5f}"], part)
        with wave.open(str(part)) as w: pcm.append(w.readframes(w.getnframes()))
        words = [[max(0, (s - cuts[k]) / f), max(0, (e - cuts[k]) / f), word]
                 for (s, e), word in zip(times[idx[k]:idx[k + 1]], a["narasi"].split())]
        scenes.append({**a, "start": start, "frames": frames, "words": words})
        start += frames
    with wave.open(str(BUILD / "voice.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(b"".join(pcm))
    return scenes, start

if __name__ == "__main__":
    story = load(BUILD / "story.json")
    script = [w for a in story["adegan"] for w in a["narasi"].split()]
    src = BUILD / "src.wav"
    if "--mock" in sys.argv:
        dur = .35 * len(script)
        ffmpeg(["-f", "lavfi", "-t", str(dur), "-i", "anullsrc=r=48000:cl=mono"], src)
        times = [(i * .35, i * .35 + .3) for i in range(len(script))]
    else:
        raw = BUILD / "raw.wav"
        tts(story, raw)
        dur = ffmpeg(["-i", str(raw)], src)
        times = snap(align(script, listen(src), dur), src)
    scenes, total = pace(story, times, src, dur)
    save(BUILD / "timeline.json", {"judul": story["judul"], "total": total, "adegan": scenes})
    print(f"Durasi {total / FPS:.1f} detik, {total} frame")
    for k, a in enumerate(scenes):
        print(f"{k + 1:2} {a['start'] / FPS:6.1f}s {a['tempo']:6} jeda {a['jeda']:.1f}  {a['narasi']}")
