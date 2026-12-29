import array, math, random, subprocess, sys, time, wave
from common import *

def ts(s):
    cs = round(s * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"

def chunks(words):  # sekitar 4 kata, dipotong di tanda baca
    out, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= 5 or (len(cur) >= 3 and w[2][-1] in ",.!?") or (w[2][-1] in ".!?" and len(cur) >= 2):
            out.append(cur); cur = []
    if cur:
        if len(cur) == 1 and out: out[-1] += cur
        else: out.append(cur)
    return out

def subtitles(tl):
    head = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: S,Montserrat,78,&H00FFFFFF,&H00101010,&H80000000,-1,1,7,3,8,90,90,190,1
[Events]
Format: Layer,Start,End,Style,Text
"""
    ev = []
    for a in tl["adegan"]:
        t0, t1 = a["start"] / FPS, (a["start"] + a["frames"]) / FPS
        groups = chunks(a["words"])
        for g, group in enumerate(groups):
            end = t0 + groups[g + 1][0][0] if g + 1 < len(groups) else min(t1, t0 + group[-1][1] + .35)
            for i, w in enumerate(group):
                s = t0 + w[0] if i or g else t0
                e = t0 + group[i + 1][0] if i + 1 < len(group) else end
                parts = []
                for j, x in enumerate(group):
                    word = x[2].replace("{", "").replace("}", "")
                    size = r"\fscx118\fscy118" if any(c.isdigit() for c in word) else r"\fscx100\fscy100"
                    color = r"\c&H00E5FF&" if i == j else r"\c&HFFFFFF&"
                    parts.append("{" + color + size + "}" + word)
                ev.append(f"Dialogue: 1,{ts(s)},{ts(e)},S,{' '.join(parts)}")
        if a["stiker"]:
            pts = []
            for k in range(24):
                r = 250 if k % 2 == 0 else 170
                pts.append(f"{round(312 + r * 1.25 * math.cos(k * math.pi / 12))} {round(200 + r * .8 * math.sin(k * math.pi / 12))}")
            shape = "m " + pts[0] + " l " + " ".join(pts[1:])
            pop = r"\fscx30\fscy30\t(0,150,\fscx110\fscy110)\t(150,240,\fscx100\fscy100)"
            end = min(t1, t0 + 1.3)
            ev.append(f"Dialogue: 2,{ts(t0)},{ts(end)},S,{{\\an5\\pos(540,1560){pop}\\c&H1FD2FF&\\3c&H1A1AD0&\\bord14\\p1}}{shape}")
            ev.append(f"Dialogue: 3,{ts(t0)},{ts(end)},S,{{\\an5\\pos(540,1560){pop}\\fs96}}{a['stiker']}")
    (BUILD / "sub.ass").write_text(head + "\n".join(ev), encoding="utf-8")

RATE = 48000

def tone(dur, f0, f1, vol, noise=0.0):
    rnd = random.Random(int(f0 + f1)); out, ph = [], 0.0
    for i in range(int(dur * RATE)):
        u = i / (dur * RATE); ph += 2 * math.pi * (f0 + (f1 - f0) * u) / RATE
        env = min(1, i / 200) * (1 - u) ** 2
        out.append(vol * env * ((1 - noise) * math.sin(ph) + noise * rnd.uniform(-1, 1)))
    return out

def soundtrack(tl, path):
    buf = array.array("f", bytes(4 * int(tl["total"] / FPS * RATE)))
    def put(sound, t):
        i = int(t * RATE)
        for k, v in enumerate(sound[:max(0, len(buf) - i)]): buf[i + k] += v
    fx = {"ledakan": tone(.7, 120, 35, .5, .6), "asap": tone(.45, 600, 150, .2, .9), "pecah": tone(.3, 2200, 400, .3, .7),
          "kilau": tone(.5, 1200, 2400, .15), "seru": tone(.25, 900, 1500, .25), "tanya": tone(.3, 500, 1000, .2),
          "getar": tone(.4, 90, 60, .4, .3), "lari": tone(.4, 300, 900, .15, .85), "beri": tone(.12, 500, 900, .3),
          "rebut": tone(.2, 900, 300, .3, .4), "dorong": tone(.25, 200, 60, .45, .4), "jatuh": tone(.35, 500, 90, .35),
          "lompat": tone(.25, 250, 700, .25), "stiker": tone(.25, 180, 180, .4)}
    for a in tl["adegan"]:
        t0 = a["start"] / FPS
        if a["stiker"]: put(fx["stiker"], t0)
        for sh in a.get("shot", []):
            if sh.get("efek") in fx: put(fx[sh["efek"]], t0 + sh["t"])
            elif sh.get("ubah"): put(fx["kilau"], t0 + sh["t"])
            for act in set(sh.get("aksi", {}).values()):
                if act in fx: put(fx[act], t0 + sh["t"])
    if not (ROOT / "assets" / "music.mp3").exists():  # musik latar sederhana buatan sendiri
        bar = []
        for f in (262, 330, 392, 330, 294, 349, 440, 349):
            note = tone(.3, f, f, .035)
            for k, v in enumerate(tone(.3, f / 2, f / 2, .03)): note[k] += v
            bar += note
        t = 0.0
        while t < tl["total"] / FPS: put(bar, t); t += len(bar) / RATE
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes(array.array("h", (int(max(-1, min(1, v)) * 32767) for v in buf)).tobytes())

def run(args): subprocess.run(["ffmpeg", "-v", "error", "-y"] + args, check=True)

if __name__ == "__main__":
    tl = load(BUILD / "timeline.json")
    missing = [i for i in range(tl["total"]) if not (BUILD / "frames" / f"{i:05}.png").exists()]
    if missing: sys.exit(f"{len(missing)} frame hilang, mis. {missing[:5]}")
    subtitles(tl)
    inputs = ["-framerate", str(FPS), "-i", str(BUILD / "frames" / "%05d.png"), "-i", str(BUILD / "voice.wav")]
    soundtrack(tl, BUILD / "sfx.wav")
    inputs += ["-i", str(BUILD / "sfx.wav")]
    mix, labels = ["[1:a]apad[v0]"], "[v0][2:a]"
    music = ROOT / "assets" / "music.mp3"
    if music.exists():
        inputs += ["-stream_loop", "-1", "-i", str(music)]
        mix.append("[3:a]volume=0.12[m]"); labels += "[m]"
    mix.append(f"{labels}amix=inputs={labels.count('[')}:duration=first:normalize=0,alimiter=limit=0.95[a]")
    mix.append(f"[0:v]scale=1080:1920:flags=lanczos,ass={BUILD / 'sub.ass'}[v]")
    run(inputs + ["-filter_complex", ";".join(mix), "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
                  "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                  "-t", f"{tl['total'] / FPS:.5f}", str(BUILD / "short.mp4")])
    if "--mock" not in sys.argv:
        save(ROOT / "history.json", load(ROOT / "history.json") + [{"judul": tl["judul"], "tanggal": time.strftime("%Y-%m-%d")}])
