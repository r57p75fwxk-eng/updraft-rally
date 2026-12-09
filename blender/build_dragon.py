"""
Updraft Rally - the Jade Sky Dragon, built in Blender (an original design).

A giant long-bodied, wingless sky dragon in an East Asian folk style: jade scales, a gold belly,
crimson flame-shaped mane and back fins, ivory antlers, long gold whiskers and four clawed legs.
It is about 205 m from snout to tail (the planes are 8-18 m), so it reads clearly on a TV.

Saved as assets/world/dragon.glb, plus its big flapping wings in assets/world/dragon-wings.glb\n(WingInL/R hinge at the shoulder, WingOutL/R at the elbow; the game flaps them). The model is built STRAIGHT: snout toward the game's -Z (forward),
head at z = 0, body running back along +Z to the tail tip at z = 192 m. The game bends it in real time
along its flight path (each point at distance z behind the head follows the spine), so the body
needs no armature. Everything ahead of z = 0 (snout, whiskers' roots) moves rigidly with the head.

Run on Windows (PowerShell 7), from the repo folder:
  & "C:\\Program Files\\Blender Foundation\\Blender 4.5\\blender.exe" -b -P blender\\build_dragon.py
Or with the bpy Python module:  python blender/build_dragon.py      (add  -- preview  to also render a picture, -- wings  to rebuild only the wings)
"""
import bpy, bmesh, math, os, sys, random
from mathutils import Vector, noise

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import build_planes as bp
import build_scenery as bs
from build_planes import Builder, const, srgb
V = Vector
def T(x, y, z): return V((x, -z, y))          # game (three.js) coords -> Blender coords
def G(p): return V((p.x, p.z, -p.y))           # Blender coords -> game coords

L = 192.0                                      # tail tip, metres behind the head
def ss(a, b, x): t = min(1, max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t)
def lerp(a, b, t): return a + (b - a) * t
def rad(s):
    """Body radius at distance s behind the head: slim neck, full chest, long tapering tail."""
    return lerp(3.0, 4.3, ss(0, 30, s)) * (1 - .92 * ss(70, L, s))

# ---------------------------------------------------------------- colours
COL = {}
def col(name, hexc, jitter=.1, freq=.15, rough=.6, metal=0.0, emit=None):
    COL[name] = (srgb(hexc), jitter, freq); bp.mat(name, srgb(hexc), metal, rough, emit=emit)
JADE_TOP, JADE_SIDE, JADE_BLUE, GOLD = srgb(0x135c4c), srgb(0x2c9c78), srgb(0x2a8f9a), srgb(0xe8bd52)

def scale_colour(p):
    """Body pattern from the game-space position: overlapping scales on the back and sides, gold plates underneath."""
    s = p.z; th = math.atan2(p.x, p.y)                  # 0 = top of the back, +-pi = belly
    ring = abs(th) / math.pi                            # 0 top .. 1 belly
    if ring > .72:                                      # belly plates
        f = (s / 1.35) % 1; k = .62 + .38 * ss(0, .55, f)
        c = [g * k for g in GOLD]
    else:
        u = s / 2.2; v = th * 11 / (2 * math.pi) + .5 * (math.floor(u) % 2)
        fu, fv = u % 1, (v % 1) - .5
        k = .55 + .45 * (fu ** .7) * (1 - 2.2 * fv * fv)  # each scale bright at its trailing edge, dark in the overlap
        m = ss(.05, .6, ring); hue = .5 + .5 * noise.noise(V((s / 40, 0, 3)))
        base = [lerp(lerp(a, b, m), c2, .35 * hue) for a, b, c2 in zip(JADE_TOP, JADE_SIDE, JADE_BLUE)]
        c = [g * max(.35, k) for g in base]
        if .6 < ring <= .72: c = [lerp(a, b, ss(.6, .72, ring) * .6) for a, b in zip(c, GOLD)]
    return c

def paint(ob, seed=0):
    me = ob.data; ca = me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER')
    for poly in me.polygons:
        name = me.materials[poly.material_index].name
        for li in poly.loop_indices:
            p = G(ob.matrix_world @ me.vertices[me.loops[li].vertex_index].co)
            if name == 'Scales':
                c = scale_colour(p)
            else:
                c0, jit, fr = COL.get(name, ((1, 1, 1), 0, 1))
                k = 1 + jit * noise.noise(p * fr + V((seed, seed * 2, 0)))
                c = [x * k for x in c0]
                if name == 'Mane':   # flame colours: deep crimson at the roots, orange-gold toward the tips
                    t = .5 + .5 * noise.noise(p * .35 + V((0, seed, 0)))
                    c = [lerp(a, b, .55 * t) for a, b in zip(c, srgb(0xf29a2e))]
            ca.data[li].color = (*c[:3], 1)

# ---------------------------------------------------------------- shape helpers (all in game coords)
def blob(B, c, r, m, seg=16):
    bs.blob(B, T(*c), (r[0], r[2], r[1]), m, seg)

def tube(B, pts, r0, r1, m, seg=7, flat=1.0, cap=True):
    """Tapered tube along game-space points pts, radius r0 -> r1 (a horn, whisker, claw or mane lock)."""
    P = [T(*p) for p in pts]; n = len(P); rings = []; ref = V((0, 0, 1))
    for i, p in enumerate(P):
        d = (P[min(i + 1, n - 1)] - P[max(i - 1, 0)]).normalized()
        if abs(d.dot(ref)) > .95: ref = V((1, 0, 0))
        u = d.cross(ref).normalized(); w = d.cross(u); r = lerp(r0, r1, i / (n - 1))
        rings.append([p + (u * math.cos(a) * r + w * math.sin(a) * r * flat) for a in (2 * math.pi * k / seg for k in range(seg))])
    B.loft(rings, const(m), cap0=cap, cap1=cap)

def curve(a, b, c, n=8):
    """Quadratic bend from a through control c to b."""
    out = []
    for i in range(n):
        t = i / (n - 1); out.append(tuple((1 - t) ** 2 * a[k] + 2 * (1 - t) * t * c[k] + t * t * b[k] for k in range(3)))
    return out

def flame(B, base, d, length, r, m='Mane', wave=.25, seed=0, n=8):
    """A flowing, flame-shaped lock: tapered tube with a gentle S wave."""
    d = V(d).normalized(); side = d.cross(V((0, 1, 0))); side = side.normalized() if side.length > .1 else V((1, 0, 0))
    up = side.cross(d)
    pts = []
    for i in range(n):
        t = i / (n - 1); w = math.sin(t * math.pi * 1.6 + seed) * wave * length * t
        pts.append(tuple(V(base) + d * (length * t) + up * w * .6 + side * w * .4))
    tube(B, pts, r, r * .05, m, seg=6)

# ---------------------------------------------------------------- the dragon
def build_dragon():
    bs.reset()
    col('Scales', 0x2c9c78, 0, 1, rough=.45, metal=.15)
    col('Leg', 0x237f63, .12, .4, rough=.5); col('Belly', 0xe8bd52, .08, .3)
    col('Fin', 0xb8282a, .15, .3, rough=.5); col('Mane', 0xc22d26, .2, .3, rough=.8)
    col('Antler', 0xeadcb4, .1, .4, rough=.5); col('Whisker', 0xf2cb60, .06, .4, rough=.35, metal=.3)
    col('Claw', 0xf4ecd8, .05, .5, rough=.3); col('Tooth', 0xfbf7ea, .02, .5, rough=.25)
    col('MouthIn', 0x6e1418, .1, .5, rough=.7); col('Tongue', 0xc0303f, .08, .5, rough=.5)
    col('Nose', 0x1e4d40, .1, .5); col('Pupil', 0x0d0d0d, 0, 1, rough=.2)
    col('GlowEye', 0xffb02a, .02, 1, rough=.2, emit=srgb(0xffa020))
    obs = []

    # ---- body: one long lofted tube, slightly oval with a flatter belly, scale bumps raised in the geometry
    B = Builder(); rings = []; seg = 66
    s = -1.0
    while s <= L + 1e-6:
        r = max(rad(s), .25); ring = []
        for j in range(seg):
            th = 2 * math.pi * j / seg; cs, sn = math.cos(th), math.sin(th)
            u = s / 2.2; v = th * 11 / (2 * math.pi) + .5 * (math.floor(u) % 2); fu, fv = u % 1, (v % 1) - .5
            bump = 1 + (.035 * (fu ** 1.5) * (1 - 4 * fv * fv) if cs > -.5 else .02 * ss(0, .5, (s / 1.35) % 1))
            y = r * cs * (.82 if cs < 0 else 1.0)
            ring.append(T(r * sn * 1.04 * bump, y * bump, s))
        rings.append(ring); s += .45
    B.loft(rings, const('Scales'))
    body = B.to_object('Body', sharp=1.2); obs.append(body)

    # ---- crimson back fins, flame-shaped, sweeping toward the tail
    B = Builder(); s = 7.0
    while s < 178:
        r = rad(s); h = 1.2 + 2.4 * (r / 4.3)
        base = [(-.22, r * .9, s - 1.2), (.22, r * .9, s - 1.2), (.22, r * .9, s + 1.3), (-.22, r * .9, s + 1.3)]
        tip = (0, r + h, s + 2.4); mid = (0, r + h * .55, s + .4)
        vs = [B.bm.verts.new(T(*p)) for p in base]; vt = B.bm.verts.new(T(*tip)); vm = B.bm.verts.new(T(*mid))
        a, b, c, d = vs
        for f in ((a, b, vm), (b, c, vt), (b, vt, vm), (c, d, vt), (d, a, vm), (d, vm, vt)): B.face(list(f), 'Fin')
        s += 2.7
    fins = B.to_object('Fins', sharp=.5); obs.append(fins)

    # ---- tail tuft: a fan of flame locks at the tip
    B = Builder(); rng = random.Random(7)
    for k in range(14):
        a = -1.2 + 2.4 * k / 13
        flame(B, (0, 0, L - 5 + rng.random() * 3), (math.sin(a) * .9, math.cos(a) * .7, 1.2), 11 + rng.random() * 5, .9, seed=k)
    for k in range(10):   # crest locks along the last stretch of tail
        sz = L - 30 + k * 2.6; r = rad(sz)
        flame(B, (0, r * .8, sz), (rng.uniform(-.3, .3), .6, 1), 5 + rng.random() * 3, .45, seed=k * 3)
    tail = B.to_object('TailTuft', sharp=1.0); obs.append(tail)

    # ---- four legs with ivory talons and flame tufts at the elbows (front legs reach forward, back legs trail)
    B = Builder(); M = Builder()
    for s0, reach in ((26.0, -1), (104.0, 1)):
        r = rad(s0)
        for sd in (-1, 1):
            sh = (sd * r * .78, -r * .35, s0); el = (sd * (r + 2.6), -r - 1.2, s0 + 3.0 * reach + 1.5)
            wr = (sd * (r + 2.0), -r - 4.6, s0 + (-2.5 if reach < 0 else 5.5))
            tube(B, curve(sh, el, (sd * (r + 1.2), -r * .4, s0 + 1.5), 6), 1.7, 1.15, 'Leg', seg=12)
            tube(B, curve(el, wr, (sd * (r + 2.6), -r - 3.0, s0 + 1.0 * reach + 1.5), 6), 1.15, .8, 'Leg', seg=12)
            blob(B, wr, (1.1, .7, 1.3), 'Leg', seg=12)
            for k in range(4):   # four talons spread forward, curling down
                ang = (-.55 + .37 * k) * sd; fx = math.sin(ang); fz = -math.cos(ang)
                a = (wr[0] + fx * .7, wr[1] - .2, wr[2] + fz * .7)
                b = (wr[0] + fx * 2.6, wr[1] - 1.5, wr[2] + fz * 2.6)
                tube(B, curve(a, b, (wr[0] + fx * 2.0, wr[1] + .2, wr[2] + fz * 2.0), 6), .42, .04, 'Claw', seg=7)
            for k in range(4):
                flame(M, (el[0] + sd * .3, el[1] + .2 * k - .2, el[2]), (sd * .5, -.2 + .15 * k, 1), 5 + k, .45, seed=k + s0)
    legs = B.to_object('Legs', sharp=1.0); obs.append(legs)

    # ---- head (snout toward -Z): skull, long snout, open jaw with teeth, glowing eyes, antlers, whiskers, beard, mane
    H = Builder()
    blob(H, (0, 1.1, .6), (3.0, 2.6, 3.8), 'Scales', seg=28)
    def snout_ring(z, w, h, cy, seg=24, e=.62):
        out = []
        for j in range(seg):
            a = 2 * math.pi * j / seg; c, s_ = math.cos(a), math.sin(a)
            out.append(T(w * math.copysign(abs(c) ** e, c), cy + h * math.copysign(abs(s_) ** e, s_), z))
        return out
    prof = [(-.5, 2.6, 2.0, 1.1), (-3, 2.3, 1.75, 1.0), (-6, 2.0, 1.45, .85), (-8.5, 1.85, 1.35, .9), (-10.5, 1.95, 1.4, 1.05), (-12, 1.6, 1.15, 1.05), (-12.7, 1.0, .75, 1.05)]
    H.loft([snout_ring(*p) for p in prof], const('Scales'))
    # nose pad and nostrils, brow ridges
    blob(H, (0, 2.2, -11.3), (1.5, .7, 1.2), 'Scales', seg=16)
    for sd in (-1, 1):
        blob(H, (sd * .75, 2.55, -11.9), (.45, .3, .4), 'Nose', seg=10)
        blob(H, (sd * 1.7, 3.0, -2.6), (1.0, .55, 1.6), 'Scales', seg=14)
    # lower jaw, hinged under the skull and opened ~16 degrees, with mouth lining and a forked tongue
    ang = math.radians(16); hy, hz = -.4, 1.0
    def jaw(p):
        x, y, z = p; dy, dz = y - hy, z - hz
        return (x, hy + dy * math.cos(ang) + dz * math.sin(ang), hz - dy * math.sin(ang) + dz * math.cos(ang))
    jprof = [(1.0, 2.4, .9, -.7), (-2, 2.1, .8, -.9), (-5, 1.8, .65, -.85), (-8, 1.55, .55, -.75), (-10.4, 1.15, .45, -.6), (-11.0, .6, .3, -.55)]
    H.loft([[T(*jaw(G(p))) for p in snout_ring(*q)] for q in jprof], const('Scales'))
    blob(H, jaw((0, -.25, -5.0)), (1.55, .35, 5.0), 'MouthIn', seg=16)
    tube(H, [jaw(p) for p in ((0, -.1, -2), (0, .1, -6), (0, .3, -9.5), (0, .2, -11.5))], .55, .3, 'Tongue', seg=8, flat=.4)
    for sd in (-1, 1): tube(H, [jaw(p) for p in ((0, .2, -11.4), (sd * .45, .3, -12.6), (sd * .7, .55, -13.4))], .28, .04, 'Tongue', seg=6, flat=.5)
    for z in (-2.5, -4, -5.5, -7, -8.5, -10.2):   # teeth: upper row points down, lower row points up; fangs at the front
        big = z < -10
        for sd in (-1, 1):
            w = 1.9 if z > -6 else 1.65
            tube(H, [(sd * (w - .25), -.55, z), (sd * (w - .3), -.55 - (1.3 if big else .55), z + .1)], .32 if big else .2, .03, 'Tooth', seg=6)
            p0 = jaw((sd * (w - .45), -.2, z + .3)); p1 = jaw((sd * (w - .5), .45 + (.7 if big else .2), z + .3))
            tube(H, [p0, p1], .26 if big else .17, .03, 'Tooth', seg=6)
    # glowing amber eyes with slit pupils
    for sd in (-1, 1):
        blob(H, (sd * 2.15, 2.3, -2.4), (.32, .4, .5), 'Pupil', seg=10)
    head = H.to_object('Head', sharp=1.0); obs.append(head)
    E = Builder()
    for sd in (-1, 1): blob(E, (sd * 1.95, 2.3, -2.3), (.62, .55, .95), 'GlowEye', seg=16)
    eyes = E.to_object('Eyes', sharp=1.0); obs.append(eyes)
    # ivory antlers, branching, sweeping back
    A = Builder()
    for sd in (-1, 1):
        beam = [(sd * 1.2, 3.2, .4), (sd * 1.6, 5.8, 2.8), (sd * 2.5, 8.3, 6.0), (sd * 3.3, 9.6, 10.0), (sd * 3.7, 10.0, 13.5)]
        tube(A, beam, .7, .12, 'Antler', seg=10)
        tube(A, [(sd * 1.65, 6.0, 3.2), (sd * 1.7, 8.0, 2.4), (sd * 1.5, 9.3, 2.4)], .4, .08, 'Antler', seg=8)
        tube(A, [(sd * 2.7, 8.6, 6.8), (sd * 2.9, 10.8, 6.3), (sd * 2.7, 12.0, 6.8)], .34, .07, 'Antler', seg=8)
        tube(A, [(sd * 3.2, 9.5, 9.6), (sd * 4.4, 11.0, 9.8)], .26, .06, 'Antler', seg=7)
    antlers = A.to_object('Antlers', sharp=1.0); obs.append(antlers)
    # long gold whiskers trailing from the snout, and shorter brow feelers
    W = Builder()
    for sd in (-1, 1):
        tube(W, [(sd * 1.6, 1.0, -10.6), (sd * 4.0, .8, -9.6), (sd * 7.0, -.4, -6.5), (sd * 9.2, -2.0, -1.0), (sd * 10.6, -3.6, 5.5), (sd * 11.4, -4.6, 12.5), (sd * 11.6, -4.8, 18.0)], .32, .05, 'Whisker', seg=7)
        tube(W, [(sd * 2.2, 3.3, -3.4), (sd * 3.6, 4.4, -2.0), (sd * 5.0, 4.6, 1.0), (sd * 6.0, 4.0, 4.5)], .18, .04, 'Whisker', seg=6)
    whiskers = W.to_object('Whiskers', sharp=1.0); obs.append(whiskers)
    # flame mane round the back of the head and down the neck, cheek frills and a beard
    rng = random.Random(3)
    for k in range(22):                                   # head and neck mane
        a = rng.uniform(-1.9, 1.9); z = rng.uniform(1.0, 16.0); r = rad(max(z, 0)) + (.6 if z < 4 else 0)
        base = (math.sin(a) * r * .85, 1.0 * (z < 4) + math.cos(a) * r * .85, z)
        flame(M, base, (math.sin(a) * .7, .35 + math.cos(a) * .4, 1), rng.uniform(6, 10), rng.uniform(.6, .9), seed=k)
    for sd in (-1, 1):                                    # cheek frills
        for k in range(4):
            flame(M, (sd * 2.4, .4 + k * .5, -1.5 + k * .4), (sd * 1.0, .15 * k - .2, .8), 5 + k * .7, .5, seed=k * sd)
    for k in range(6):                                    # beard under the chin
        x = -1.0 + .4 * k
        flame(M, jaw((x, -1.0, -4.5 + abs(x))), (x * .3, -1.0, .45), 5.5 + rng.random() * 2, .5, seed=k)
    mane = M.to_object('Mane', sharp=1.0); obs.append(mane)

    for o in obs: paint(o, hash(o.name) % 17)
    bs.bake(obs, dist=2.0, floor=.42, samples=24)
    bs.export('dragon.glb', obs)

# ---------------------------------------------------------------- wings (assets/world/dragon-wings.glb)
WING_S = 28.0   # the wings join the back this far behind the head; the game bends the shoulder onto the spine there
def membrane(B, edge0, edge1, n=9, m=7, sag=1.2, scallop=.22):
    """Wing skin between two bones (each a (base, tip) pair), billowing down a little, with a scalloped trailing edge."""
    (a0, a1), (b0, b1) = [(V(p), V(q)) for p, q in (edge0, edge1)]
    rows = []
    for i in range(n):
        t = i / (n - 1); pa, pb = a0.lerp(a1, t), b0.lerp(b1, t); row = []
        for j in range(m):
            u = j / (m - 1); q = pa.lerp(pb, u)
            if i == n - 1: q = q.lerp(pa.lerp(pb, u).lerp((a0 + b0) / 2, 1), scallop * math.sin(math.pi * u))   # scallop between bone tips
            q = q + V((0, -sag * math.sin(math.pi * u) * math.sin(math.pi * min(1, t * 1.3)), 0))
            row.append(T(*q))
        rows.append(row)
    B.loft(rows, const('Membrane'), cap0=False, cap1=False, closed=False)

def build_wings():
    bs.reset()
    col('Leg', 0x237f63, .12, .4, rough=.5); col('Claw', 0xf4ecd8, .05, .5, rough=.3)
    col('Membrane', 0xc8432b, .22, .12, rough=.7); col('Mane', 0xc22d26, .2, .3, rough=.8)
    obs = []
    for sd, tag in ((1, 'R'), (-1, 'L')):
        X = lambda p: (p[0] * sd, p[1], p[2])
        S0, E, ET, Bt = X((3.0, 2.8, WING_S)), X((21, 6.5, WING_S + 3)), X((19, 3.5, WING_S + 24)), X((2.6, 2.4, WING_S + 26))
        Wr = X((32, 8.0, WING_S - 1)); tips = [X((54, 6.0, WING_S + 9)), X((48, 4.5, WING_S + 24)), X((37, 3.5, WING_S + 33))]
        # inner wing (hinged at the shoulder): upper arm and the skin to the body
        B = Builder()
        tube(B, curve(S0, E, X((12, 7.5, WING_S + .5)), 7), 1.0, .75, 'Leg', seg=10)
        blob(B, E, (1.0, 1.0, 1.0), 'Leg', seg=10)
        membrane(B, (S0, E), (Bt, ET), sag=1.0, scallop=0)   # its t=1 edge is the elbow seam, so no scallop there
        inner = B.to_object('WingIn' + tag, origin=T(*S0), sharp=1.2); obs.append(inner)
        # outer wing (hinged at the elbow): forearm, three long fingers, a thumb claw and the skin between
        B = Builder()
        tube(B, curve(E, Wr, X((27, 8.0, WING_S + 1.5)), 6), .75, .55, 'Leg', seg=10)
        blob(B, Wr, (.8, .8, .8), 'Leg', seg=10)
        for tp in tips: tube(B, curve(Wr, tp, tuple((Wr[k] + tp[k]) / 2 + (0, 1.2, 0)[k] for k in range(3)), 8), .5, .08, 'Leg', seg=7)
        tube(B, curve(Wr, X((35, 9.0, WING_S - 4)), X((34, 9.8, WING_S - 2.5)), 5), .4, .04, 'Claw', seg=7)
        membrane(B, (Wr, tips[0]), (Wr, tips[1]))
        membrane(B, (Wr, tips[1]), (Wr, tips[2]))
        membrane(B, (Wr, tips[2]), (E, ET), scallop=.15)
        for k in range(4): flame(B, (E[0], E[1] + .3, E[2] + .5), (sd * .25, .2 * k - .3, 1), 5 + k, .45, seed=k)
        outer = B.to_object('WingOut' + tag, origin=T(*E), sharp=1.2); obs.append(outer)
        bs.setp(outer, inner)
    for o in obs: paint(o, hash(o.name) % 13)
    bs.bake(obs, dist=2.0, floor=.5, samples=24)
    bs.export('dragon-wings.glb', obs)

def render_preview(out):
    """Studio picture of the straight model, three-quarter front view (for checking the design)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for f in ('dragon.glb', 'dragon-wings.glb'): bpy.ops.import_scene.gltf(filepath=os.path.join(bs.OUT, f))
    for o in bpy.context.scene.objects:
        if o.name.startswith('WingIn'): o.rotation_mode = 'XYZ'; o.rotation_euler[1] += math.radians(28) * (-1 if o.name.endswith('R') else 1)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.samples = 48; sc.cycles.device = 'CPU'
    sc.render.resolution_x, sc.render.resolution_y = 1280, 720; sc.view_settings.view_transform = 'AgX'
    w = bpy.data.worlds.new('W'); sc.world = w; w.use_nodes = True
    bg = w.node_tree.nodes['Background']; bg.inputs[0].default_value = (.5, .66, .9, 1); bg.inputs[1].default_value = 1.0
    sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN')); sun.data.energy = 4; sun.rotation_euler = (math.radians(45), 0, math.radians(-40)); sc.collection.objects.link(sun)
    for o in sc.objects:   # show the vertex colours (the game multiplies them into its materials)
        if o.type != 'MESH': continue
        for i, m in enumerate(o.data.materials):
            if not m.name.startswith('Glow'): m = o.data.materials[i] = m.copy()
            nt = m.node_tree; b = nt.nodes['Principled BSDF']
            if m.name.startswith('Glow'): continue
            if not any(n.type == 'VERTEX_COLOR' for n in nt.nodes):
                a = nt.nodes.new('ShaderNodeVertexColor'); a.layer_name = o.data.color_attributes[0].name if o.data.color_attributes else 'Col'; nt.links.new(a.outputs['Color'], b.inputs['Base Color'])
    cam = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.lens = 30; cam.location = T(-58, 30, -46); target = T(0, 2, 24)
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = out; bpy.ops.render.render(write_still=True)

if __name__ == '__main__':
    args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    if 'wings' not in args: build_dragon()
    build_wings()
    if 'preview' in args: render_preview(os.path.join(HERE, '..', 'screens', 'blender-dragon.png'))
