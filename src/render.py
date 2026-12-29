import bpy, math, random, sys
from mathutils import Vector, Matrix
from common import *

HERO = load(ROOT / "character.json")
LOOK = {"raja": ("#C8102E", "#8E1020", "#E8E8E8"), "penyihir": ("#6A2FB5", "#3E1C70", "#CFCFCF"),
        "bajak_laut": ("#1F9E77", "#5A3620", "#222222"), "warga": ("#3FA34D", "#6B5844", "#5B3A1E")}
MATS = {}

def rgb(h): return [(int(h[i:i + 2], 16) / 255) ** 2.2 for i in (1, 3, 5)] + [1]

def mat(h):
    if h not in MATS:
        m = bpy.data.materials.new(h); m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = rgb(h)
        b.inputs["Roughness"].default_value = 0.6
        MATS[h] = m
    return MATS[h]

def obj(color, loc, scale, parent=None, bevel=0.0):
    o = bpy.context.object
    o.data.transform(Matrix.Diagonal((*scale, 1)))
    o.location, o.parent = loc, parent
    o.data.materials.append(mat(color))
    if bevel:
        m = o.modifiers.new("b", "BEVEL"); m.width, m.segments = bevel, 3
    return o

def box(color, loc, size, parent=None, bevel=0.06):
    bpy.ops.mesh.primitive_cube_add(size=1)
    return obj(color, loc, size, parent, bevel)

def ball(color, loc, size, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=0.5)
    bpy.ops.object.shade_smooth()
    return obj(color, loc, size, parent)

def cone(color, loc, size, parent=None, top=0.0):
    bpy.ops.mesh.primitive_cone_add(vertices=16, radius1=0.5, radius2=top, depth=1)
    return obj(color, loc, size, parent)

def empty(loc=(0, 0, 0), parent=None):
    e = bpy.data.objects.new("e", None); bpy.context.collection.objects.link(e)
    e.location, e.parent = loc, parent
    return e

def person(who):
    shirt, pants, hair = (HERO["baju"], HERO["celana"], HERO["rambut"]) if who == "hero" else LOOK[who]
    skin = HERO["kulit"]
    r = empty()
    hips, knees, arms, elbows = [], [], [], []
    for s in (-1, 1):
        h = empty((s * .28, 0, 1.1), r)
        box(pants, (0, 0, -.27), (.5, .55, .58), h, .12)
        k = empty((0, 0, -.525), h)
        box(pants, (0, 0, -.22), (.46, .5, .5), k, .12)
        box("#222222", (0, -.08, -.48), (.54, .7, .18), k, .07)
        hips.append(h); knees.append(k)
    box(shirt, (0, 0, 1.7), (1.15, .65, 1.3), r, .16)
    for s in (-1, 1):
        a = empty((s * .76, 0, 2.22), r)
        box(shirt, (0, 0, -.23), (.34, .42, .55), a, .12)
        e = empty((0, 0, -.5), a)
        box(shirt, (0, 0, -.2), (.3, .38, .46), e, .12)
        ball(skin, (0, 0, -.52), (.36, .36, .36), e)
        arms.append(a); elbows.append(e)
    head = empty((0, 0, 2.42), r)
    box(skin, (0, 0, .6), (1.2, .95, 1.15), head, .25)
    box(hair, (0, .08, 1.2), (1.28, 1.02, .3), head, .12)
    box(hair, (0, .48, .75), (1.24, .15, .8), head)
    eyes, brows = [], []
    for s in (-1, 1):
        eyes.append(ball("#FFFFFF", (s * .28, -.48, .7), (.32, .08, .32), head))
        ball("#111111", (s * .27, -.53, .69), (.14, .04, .16), head)
        brows.append(box("#2A1A10", (s * .28, -.53, .94), (.32, .05, .07), head, .02))
    mouth = box("#5A1620", (0, -.49, .3), (.36, .05, .08), head, .02)
    if who == "hero":
        for i in range(3):
            cone(hair, ((i - 1) * .25, -.2, 1.48 + (i == 1) * .12), (.36, .36, .5), head)
        for s in (-1, 1): ball(HERO["headphone"], (s * .66, 0, .65), (.25, .5, .55), head)
    if who == "raja":
        cone("#FFD21F", (0, 0, 1.5), (.95, .8, .32), head, .5)
        cone("#F4F4F4", (0, -.5, -.1), (.85, .2, -.6), head)
    if who == "penyihir":
        cone(shirt, (0, 0, 1.9), (1.2, 1.1, 1.25), head)
        cone("#F4F4F4", (0, -.5, -.15), (.75, .2, -.7), head)
    if who == "bajak_laut":
        box("#111111", (0, 0, 1.42), (1.4, 1.05, .25), head)
        box("#111111", (.28, -.56, .7), (.36, .04, .3), head)
    return {"root": r, "hips": hips, "knees": knees, "elbows": elbows, "arms": arms, "head": head, "eyes": eyes, "brows": brows, "mouth": mouth}

def prop(kind):
    r = empty()
    if kind == "pedang":
        box("#C9D2DC", (0, 0, 1.3), (.35, .12, 2.2), r)
        box("#FFC41F", (0, 0, 2.45), (1.3, .25, .2), r)
        box("#7A3E17", (0, 0, 2.85), (.22, .22, .65), r)
        ball("#E3222E", (0, 0, 3.25), (.34, .34, .34), r)
        ball("#9AA0A6", (0, 0, .2), (1.7, 1.2, .7), r)
    elif kind == "peti":
        box("#8A4B1F", (0, 0, .55), (1.6, 1, 1.1), r)
        box("#FFC41F", (0, 0, 1.16), (1.7, 1.1, .2), r)
        box("#FFC41F", (0, -.52, .75), (.3, .08, .4), r)
    elif kind == "pintu":
        box("#5C4433", (0, 0, 1.9), (1.8, .2, 3.8), r)
        box("#B36A2E", (0, -.13, 1.85), (1.45, .1, 3.5), r)
        ball("#FFC41F", (.45, -.25, 1.8), (.22, .22, .22), r)
    elif kind == "perahu":
        box("#8A4B1F", (0, 0, .55), (1.8, 1.1, .8), r, .3)
        box("#5C3A20", (0, 0, 2), (.12, .12, 2.4), r)
        box("#FFFFFF", (.45, 0, 2.3), (.8, .06, 1.3), r)
    elif kind == "batu":
        ball("#8D9298", (0, 0, .75), (1.8, 1.4, 1.6), r)
    elif kind == "kunci":
        ball("#FFC41F", (-.3, 0, 0), (.45, .15, .45), r)
        box("#FFC41F", (.15, 0, 0), (.7, .12, .14), r)
        box("#FFC41F", (.4, 0, -.14), (.14, .12, .24), r)
    elif kind == "telur":
        ball("#FFF3D6", (0, 0, 0), (.6, .6, .8), r)
    elif kind == "mahkota":
        cone("#FFD21F", (0, 0, 0), (.9, .9, .4), r, .5)
        ball("#E3222E", (0, -.4, 0), (.16, .16, .16), r)
    return r

def scenery(loc, seed):
    rnd = random.Random(seed)
    ground = {"pantai": "#F2DDA4", "kastil": "#B9B3A8", "desa": "#7FBF4D", "hutan": "#4E8F3A", "malam": "#2F4A38", "kamar": "#B98655"}[loc]
    sky = {"malam": "#10163A", "kamar": "#E9CFA8", "hutan": "#A8D8D0"}.get(loc, "#63B7F2")
    w = bpy.data.worlds.new("w"); bpy.context.scene.world = w; w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = rgb(sky)
    bg.inputs["Strength"].default_value = .9
    box(ground, (0, 20, -.5), (80, 70, 1), bevel=0)
    if loc == "kamar":
        box("#D9A86C", (0, 5, 5), (30, .5, 10))
        box("#8A5A32", (-3.6, 4, .9), (2, 1, 1.8)); box("#3E9B46", (-3.6, 3.9, 2.3), (.8, .8, 1))
        box("#C0473D", (3.2, 3.8, .7), (2.8, 1.4, .7)); box("#C0473D", (3.2, 4.5, 1.4), (2.8, .4, 1.4))
        box("#8E4C9E", (0, 0, .01), (7, 4, .04), bevel=0); box("#FFC41F", (0, 4.6, 4.6), (1.6, .1, 1.2))
        for x in (-3, 3):
            box("#FFFFFF", (x, 4.7, 4), (2, .1, 2)); box("#63B7F2", (x, 4.6, 4), (1.7, .1, 1.7))
    elif loc == "kastil":
        box("#E8DCC0", (0, 12, 2.5), (9, 2, 5))
        for x in (-5, -2, 2, 5):
            cone("#EFE5CC", (x, 11, 3.5), (2, 2, 7), top=.5)
            cone(rnd.choice(["#2F6FD6", "#D64550"]), (x, 11, 8), (2.6, 2.6, 2.2))
    elif loc == "desa":
        for x in (-6, -2, 2, 6):
            y = rnd.uniform(8, 13)
            box("#F3E3C3", (x, y, 1.5), (3, 2.5, 3))
            cone(rnd.choice(["#D6603A", "#2F6FD6"]), (x, y, 4), (4, 3.6, 2))
            box("#6B3E1E", (x, y - 1.3, .8), (.8, .1, 1.6))
    elif loc == "pantai":
        box("#1E9FD1", (0, 33, .02), (80, 45, .06), bevel=0)
    if loc in ("hutan", "malam", "desa", "pantai"):
        for _ in range(14 if loc == "hutan" else 7):
            x = rnd.choice([-1, 1]) * rnd.uniform(5.5, 11); y = rnd.uniform(6, 10)
            box("#7A4A24", (x, y, 1), (.5, .5, 2))
            for k in range(3):
                ball("#3E9B46", (x + (k - 1) * .7, y, 2.6 + (k == 1) * .7), (1.8, 1.8, 1.8))
    if loc == "malam": ball("#FFF2B8", (3, 18, 11), (3, 3, 3))
    elif loc != "kamar":
        for _ in range(6):
            x, z = rnd.uniform(-14, 14), rnd.uniform(9, 15)
            for k in range(3): ball("#FFFFFF", (x + k, 30, z + (k == 1) * .5), (2.2, 1.5, 1.4))

def setup(a, idx):
    bpy.ops.wm.read_factory_settings(use_empty=True); MATS.clear()
    sc = bpy.context.scene
    scenery(a["lokasi"], idx)
    bpy.ops.object.light_add(type="SUN", rotation=(math.radians(45), math.radians(25), 0))
    sun = bpy.context.object.data
    sun.energy, sun.angle = (1.2 if a["lokasi"] == "malam" else 3), math.radians(8)
    big = a["objek"] in BESAR
    cast = a["pemain"]
    # posisi tetap dan berjarak agar karakter/objek tidak saling tembus
    slots = [-2.7, 2.7] if big else {1: [0], 2: [-1.6, 1.6], 3: [-2.9, 0, 2.9]}[len(cast)]
    people = [(p, person(p["siapa"]), x) for p, x in zip(cast, slots)]
    thing = prop(a["objek"]) if a["objek"] else None
    holder = next((h for p, h, x in people if p["aksi"] == "angkat"), None)
    if thing and not big and holder is None: thing.location = (0, -2.2, .5)
    cam = bpy.data.objects.new("c", bpy.data.cameras.new("c"))
    sc.collection.objects.link(cam); sc.camera = cam
    cam.data.lens, cam.data.sensor_fit, cam.data.sensor_height = 40, "VERTICAL", 36
    sc.render.engine = "CYCLES"; sc.cycles.device = "CPU"
    sc.cycles.samples = 6; sc.cycles.use_denoising = True; sc.cycles.max_bounces = 2
    sc.cycles.use_adaptive_sampling = True; sc.cycles.adaptive_threshold = .1
    sc.render.resolution_x, sc.render.resolution_y = 432, 768
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = "Standard"
    return people, thing, holder, cam

def ease(x):
    x = max(0, min(1, x)); return x * x * (3 - 2 * x)

def back(x):  # sedikit melewati target lalu kembali, supaya terasa hidup
    x = max(0, min(1, x)) - 1; return 1 + 2.4 * x ** 3 + 1.4 * x ** 2

def target(act, t, n):
    """Pose tujuan. arm = angkat samping, fwd/el = bahu/siku (negatif = ke depan)."""
    b = math.sin(t * 2.3 + n)
    p = {"arm": [9 + 2 * b] * 2, "fwd": [3 * b, -3 * b], "el": [-12, -12], "hip": [0, 0], "knee": [0, 0],
         "z": 0, "x": 0, "tilt": 0, "turn": 0, "lean": 0}
    if act == "bicara":
        p.update(fwd=[-28 - 14 * math.sin(t * 4.2), -12 - 8 * math.sin(t * 2.9)],
                 el=[-55 - 25 * math.sin(t * 5), -30], turn=6 * math.sin(t * 2), tilt=4 * math.sin(t * 4))
    elif act == "lompat":
        c = (t * 1.3) % 1
        if c < .3: bend = 40 * math.sin(math.pi * c / .3); p.update(hip=[-bend] * 2, knee=[2 * bend] * 2, z=-1.05 * (1 - math.cos(math.radians(bend))))
        else: a = math.sin(math.pi * (c - .3) / .7); p.update(z=.9 * a, hip=[-25 * a] * 2, knee=[50 * a] * 2, arm=[30 + 115 * a] * 2)
    elif act == "kaget":
        a = math.sin(math.pi * min(1, t / .5))
        p.update(arm=[135, 135], el=[-25, -25], z=.45 * a, lean=-10, tilt=-8, knee=[45 * a] * 2, hip=[-20 * a] * 2)
    elif act == "sorak":
        w = math.sin(t * 9)
        p.update(arm=[145 + 10 * w, 145 - 10 * w], el=[-20 - 15 * w, -20 + 15 * w], z=.18 * abs(w), turn=8 * math.sin(t * 4))
    elif act == "angkat": p.update(arm=[160, 160], el=[-8, -8], tilt=-8, lean=-4)
    elif act == "tunjuk": p.update(fwd=[0, -88], el=[-20, -4], lean=7, turn=-8)
    elif act == "nangis": p.update(fwd=[-60, -60], el=[-100, -100], tilt=16, lean=8, x=.03 * math.sin(t * 18))
    elif act == "marah": p.update(fwd=[-20, -20], el=[-95, -95], lean=11, tilt=7, x=.05 * math.sin(t * 24), knee=[10, 10], hip=[-5, -5])
    return p

def mix(a, b, w):
    f = lambda x, y: [f(i, j) for i, j in zip(x, y)] if isinstance(x, list) else x + (y - x) * w
    return {k: f(a[k], b[k]) for k in a}

def facing(a, people, shot, p, x):
    """Arah badan: ke lawan bicara, objek, atau sekitar. Ke kamera hanya bila sutradara meminta (lihat)."""
    who = p["siapa"]
    if shot.get("lihat") and shot["fokus"] == who: return 0
    others = [ox for q, _, ox in people if q["siapa"] != who]
    act = shot["aksi"].get(who, p["aksi"])
    if a["objek"] in BESAR and act in ("tunjuk", "kaget", "diam", "marah"): tx = 0
    elif shot["fokus"] != who: tx = next((ox for q, _, ox in people if q["siapa"] == shot["fokus"]), None)
    else: tx = min(others, key=lambda ox: abs(ox - x)) if others else None
    if tx is None or tx == x: return 65 if shot["kamera"] in ("low", "push") else -65  # sendirian: lihat sekitar
    return 80 if tx > x else -80

def pose(a, people, thing, holder, cam, f):
    t = f / FPS
    shots = a["shot"]
    si = max(i for i, sh in enumerate(shots) if sh["t"] <= t or i == 0)
    shot, local = shots[si], t - shots[si]["t"]
    for n, (p, h, x) in enumerate(people):
        who = p["siapa"]
        act = shot["aksi"].get(who, p["aksi"]); emo = shot["emosi"].get(who, p["emosi"])
        prev = shots[si - 1]["aksi"].get(who, p["aksi"]) if si else "diam"
        P = mix(target(prev, t, n), target(act, local, n), back(local / .4))
        yaw = facing(a, people, shot, p, x)
        before = facing(a, people, shots[si - 1], p, x) if si else yaw
        yaw = before + (yaw - before) * ease(local / .45)
        px, py = x, 0
        if "masuk" in (act, p["aksi"]) and t < 1.6:
            w = ease(t / 1.6); c = t * 8
            if x < 0: px = x - 5 * (1 - w)
            elif x > 0: px = x + 5 * (1 - w)
            else: py = 4 * (1 - w)
            k = 1 - ease((t - 1.3) / .3)
            P["hip"] = [32 * math.sin(c) * k, -32 * math.sin(c) * k]
            P["knee"] = [45 * max(0, math.cos(c)) * k, 45 * max(0, -math.cos(c)) * k]
            P["fwd"] = [-30 * math.sin(c) * k, 30 * math.sin(c) * k]; P["z"] = .08 * abs(math.cos(c)) * k
            walk = 80 if x < 0 else -80 if x > 0 else 0  # badan menghadap arah jalan
            yaw = walk + (yaw - walk) * ease((t - 1.3) / .4)
        h["root"].location = (px + P["x"], py, P["z"] + .012 * math.sin(t * 2.3 + n))
        h["root"].rotation_euler = (math.radians(P["lean"] * .4), 0, math.radians(yaw + P["turn"]))
        for i, s in enumerate((-1, 1)):
            h["arms"][i].rotation_euler = (math.radians(P["fwd"][i]), math.radians(-s * P["arm"][i]), 0)
            h["elbows"][i].rotation_euler = (math.radians(P["el"][i]), 0, 0)
            h["hips"][i].rotation_euler = (math.radians(P["hip"][i]), 0, 0)
            h["knees"][i].rotation_euler = (math.radians(P["knee"][i]), 0, 0)
        h["head"].rotation_euler = (math.radians(P["tilt"] + 2 * math.sin(t * 3 + n)), math.radians(2 * math.sin(t * 1.7 + n)),
                                    math.radians(8 * math.sin(t * .9 + n * 2)))
        blink = .12 if (t + n * .7) % 2.8 < .12 else 1
        for e in h["eyes"]: e.scale = (1, 1, blink * (1.25 if emo == "kaget" else 1))
        ang = {"marah": 22, "curiga": 12, "sedih": -20}.get(emo, 0)
        for s, br in zip((-1, 1), h["brows"]):
            br.rotation_euler = (0, math.radians(-s * ang), 0); br.location.z = .94 + (.1 if emo == "kaget" else 0)
        talking = act == "bicara" and any(s <= t <= e for s, e, _ in a["words"])
        h["mouth"].scale = (1, 1, 1 + 2.5 * abs(math.sin(t * 13)) if talking else 3.5 if emo == "kaget" else 1)
        if thing and h is holder and a["objek"] in KECIL:
            thing.location = (px, -.1, P["z"] + 3.3 + .9 * ease(local / .4))
    focus = next((x for p, h, x in people if p["siapa"] == shot["fokus"]), 0)
    mode, u = shot["kamera"], ease(local / 3)
    tx, dist, height, tz = 0, 18.5, 4.2, 2.6
    if mode == "close": tx, dist, height, tz = focus, 10, 3.4, 2.9
    elif mode == "low": dist, height = 17.5, 1.2
    dist *= 1 - (.18 if mode == "push" else .05) * u
    side = (.9 if si % 2 else -.9) * (1 - .5 * u)  # kamera bergeser pelan
    target_point = Vector((tx, 0, tz))
    # kamera bergeser ke sisi yang dihadapi tokoh fokus, supaya wajahnya tetap terlihat (tampak 3/4)
    def side_of(sh):
        for p, _, x in people:
            if p["siapa"] == sh["fokus"]: y = facing(a, people, sh, p, x); break
        else: y = 0
        return 0 if y == 0 else math.copysign(1, y)
    az = math.radians(side_of(shot) * (34 if mode in ("close", "push") else 18))
    cam.location = Vector((tx + side + dist * math.sin(az), -dist * math.cos(az), height))
    cam.rotation_euler = (target_point - cam.location).to_track_quat("-Z", "Y").to_euler()

if __name__ == "__main__":
    shard, total = int(sys.argv[-2]), int(sys.argv[-1])
    tl = load(BUILD / "timeline.json"); out = BUILD / "frames"; out.mkdir(exist_ok=True)
    for idx, a in enumerate(tl["adegan"]):
        mine = [f for f in range(a["frames"]) if (a["start"] + f) % total == shard]
        if not mine: continue
        state = setup(a, idx)
        for f in mine:
            pose(a, *state, f)
            bpy.context.scene.render.filepath = str(out / f"{a['start'] + f:05}.png")
            bpy.ops.render.render(write_still=True)
