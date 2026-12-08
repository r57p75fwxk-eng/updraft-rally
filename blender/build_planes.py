"""
Updraft Rally - plane models built in Blender (original designs).

Builds three planes from code and exports each as a .glb file:
  trainer.glb   - single-engine low-wing sport trainer
  biplane.glb   - open-cockpit stunt biplane with a radial engine
  jetliner.glb  - twin-engine airliner-style jet

Run on Windows (PowerShell 7), from the repo folder:
  & "C:\\Program Files\\Blender Foundation\\Blender 4.5\\blender.exe" -b -P blender\\build_planes.py
  (adjust the version folder to the Blender you installed)
Or with the bpy Python module:  python blender/build_planes.py

Axis rules: nose points +Y, up is +Z, right wing is +X (Blender).
The glTF exporter turns that into three.js: nose -Z, up +Y.
Material "Trim" is recoloured per player in the game. Objects whose
name starts with "Spin" (propellers, jet fans) spin around their own
forward axis in the game.
"""
import bpy, bmesh, math, os, sys
from mathutils import Vector, Matrix

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'planes')
V = Vector

# ---------------------------------------------------------------- materials
MATS = {}
def mat(name, color, metal=0.0, rough=0.5, alpha=1.0, emit=None):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get('Principled BSDF')
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rough
    b.inputs['Alpha'].default_value = alpha
    if emit:
        b.inputs['Emission Color'].default_value = (*emit, 1)
        b.inputs['Emission Strength'].default_value = 4.0
    MATS[name] = m
    return m

def srgb(h):
    c = [((h >> s) & 255) / 255 for s in (16, 8, 0)]
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c)

def setup_mats():
    mat('Paint', srgb(0xf2f1ec), .05, .32)
    mat('Trim', srgb(0xd8322a), .1, .35)
    mat('Glass', srgb(0x1b2a3a), .2, .05, alpha=.55)
    mat('Dark', srgb(0x2a2e35), .3, .55)
    mat('Metal', srgb(0xc9ccd1), .9, .25)
    mat('Tire', srgb(0x141414), 0, .9)
    mat('Cream', srgb(0xefe2bf), .0, .55)
    mat('Wood', srgb(0x7a5230), .0, .6)
    mat('NavRed', srgb(0xff2020), 0, .3, emit=srgb(0xff2020))
    mat('NavGreen', srgb(0x20ff60), 0, .3, emit=srgb(0x20ff60))
    mat('Disc', srgb(0x3a3a3a), 0, .8, alpha=.15)
    mat('Skin', srgb(0xe0ac85), 0, .6)
    mat('Suit', srgb(0x3d5a80), 0, .8)
    mat('Helmet', srgb(0xf4f4f0), .1, .3)

# ---------------------------------------------------------------- mesh helpers
class Builder:
    """Collects geometry for one object, with per-face material names."""
    def __init__(self):
        self.bm = bmesh.new(); self.mats = []
    def mi(self, name):
        if name not in self.mats: self.mats.append(name)
        return self.mats.index(name)
    def face(self, verts, m):
        try:
            f = self.bm.faces.new(verts); f.material_index = self.mi(m); f.smooth = True; return f
        except ValueError:
            return None
    def loft(self, rings, mat_fn, cap0=True, cap1=True, closed=True):
        """rings: list of lists of Vector (same length). mat_fn(i_ring, j, centre) -> material name."""
        vs = [[self.bm.verts.new(p) for p in r] for r in rings]
        n = len(rings[0])
        for i in range(len(rings) - 1):
            for j in range(n if closed else n - 1):
                a, b = vs[i][j], vs[i][(j + 1) % n]
                c, d = vs[i + 1][(j + 1) % n], vs[i + 1][j]
                cen = (a.co + b.co + c.co + d.co) / 4
                self.face([a, b, c, d], mat_fn(i, j, cen))
        for cap, ring, rev in ((cap0, vs[0], True), (cap1, vs[-1], False)):
            if not cap: continue
            cen = sum((v.co for v in ring), V()) / n
            m = mat_fn(0 if rev else len(rings) - 2, 0, cen)
            c = self.bm.verts.new(cen)
            for j in range(n):
                a, b = ring[j], ring[(j + 1) % n]
                self.face([c, b, a] if rev else [c, a, b], m)
        return vs
    def lathe(self, prof, axis_o, axis, mat_fn, seg=28, cap0=True, cap1=True):
        """prof: list of (radius, distance along axis)."""
        axis = axis.normalized()
        u = axis.cross(V((0, 0, 1)) if abs(axis.z) < .9 else V((1, 0, 0))).normalized(); w = axis.cross(u)
        rings = []
        for r, d in prof:
            rings.append([axis_o + axis * d + (u * math.cos(t) + w * math.sin(t)) * max(r, 1e-4)
                          for t in (2 * math.pi * k / seg for k in range(seg))])
        return self.loft(rings, mat_fn, cap0, cap1)
    def box(self, c, size, m, rot=None):
        g = bmesh.ops.create_cube(self.bm, size=1.0)['verts']
        mtx = Matrix.Translation(c) @ (rot or Matrix.Identity(4)) @ Matrix.Diagonal((*size, 1))
        bmesh.ops.transform(self.bm, matrix=mtx, verts=g)
        for f in {f for v in g for f in v.link_faces}: f.material_index = self.mi(m); f.smooth = False
    def mark(self):
        self.bm.faces.ensure_lookup_table(); self._mark = set(self.bm.faces)
    def mirror_x(self):
        """Mirror everything built since mark() to the other side (x -> -x)."""
        fs = [f for f in self.bm.faces if f not in self._mark]
        vs = list({v for f in fs for v in f.verts}); es = list({e for f in fs for e in f.edges})
        bmesh.ops.mirror(self.bm, geom=vs + es + fs, axis='X', merge_dist=0.0)
    def to_object(self, name, origin=None, sharp=0.6):
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts[:], dist=1e-5)
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces[:])
        me = bpy.data.meshes.new(name); self.bm.to_mesh(me); self.bm.free()
        for m in self.mats: me.materials.append(MATS[m])
        me.set_sharp_from_angle(angle=sharp)
        ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
        if origin is not None:
            me.transform(Matrix.Translation(-origin)); ob.location = origin
        return ob

def const(m): return lambda i, j, c: m

# ---------------------------------------------------------------- shapes
def naca(t, camber=0.0, cpos=0.4, n=14):
    """Closed airfoil loop (chord 1): upper TE->LE then lower LE->TE (no duplicate TE)."""
    xs = [(1 - math.cos(math.pi * k / n)) / 2 for k in range(n + 1)]
    up, lo = [], []
    for x in xs:
        yt = 5 * t * (.2969 * math.sqrt(x) - .126 * x - .3516 * x * x + .2843 * x ** 3 - .1036 * x ** 4)
        if camber and x < cpos: yc = camber / cpos ** 2 * (2 * cpos * x - x * x)
        elif camber: yc = camber / (1 - cpos) ** 2 * ((1 - 2 * cpos) + 2 * cpos * x - x * x)
        else: yc = 0
        up.append((x, yc + yt)); lo.append((x, yc - yt))
    return list(reversed(up)) + lo[1:-1]

def surface(B, root, span_dir, half_span, chords, sweep, mat_fn, t=.12, camber=.02, twist=(0, 0), stations=None, tip=True, cap_root=True):
    """Tapered lifting surface. root = leading edge at the root. Chord runs toward -Y."""
    span_dir = span_dir.normalized(); chord_dir = V((0, -1, 0))
    thick = chord_dir.cross(span_dir).normalized()
    stations = stations or [0, .25, .5, .75, 1]
    foil = naca(t, camber)
    rings = []
    for s in stations:
        c = chords[0] + (chords[1] - chords[0]) * s
        tw = math.radians(twist[0] + (twist[1] - twist[0]) * s)
        le = root + span_dir * s * half_span + chord_dir * (sweep * s * half_span)
        cd = chord_dir * math.cos(tw) + thick * math.sin(tw); td = thick * math.cos(tw) - chord_dir * math.sin(tw)
        rings.append([le + cd * (x * c) + td * (y * c) for x, y in foil])
    if tip:  # rounded tip: two shrinking extra rings
        last = rings[-1]; c = chords[1]
        cen = sum(last, V()) / len(last)
        for k, (out, sh) in enumerate(((.04, .7), (.07, .25))):
            rings.append([cen + (p - cen) * V((1, 1, 1)) * 1 + span_dir * (out * c) - (p - cen).project(thick) * (1 - sh) - (p - cen).project(chord_dir) * (.06 * (k + 1)) for p in last])
    return B.loft(rings, mat_fn, cap0=cap_root, cap1=True)

def superellipse_body(B, keys, mat_fn, seg=32, steps=4, cx=0.0):
    """keys: (y, centre_z, half_width, top, bottom, exponent). Catmull-Rom smoothed between keys."""
    def cr(p0, p1, p2, p3, t):
        return tuple(.5 * ((2 * b) + (-a + c) * t + (2 * a - 5 * b + 4 * c - d) * t * t + (-a + 3 * b - 3 * c + d) * t ** 3)
                     for a, b, c, d in zip(p0, p1, p2, p3))
    ks = [keys[0]] + keys + [keys[-1]]
    st = []
    for i in range(1, len(ks) - 2):
        for k in range(steps): st.append(cr(ks[i - 1], ks[i], ks[i + 1], ks[i + 2], k / steps))
    st.append(keys[-1])
    rings = []
    for y, cz, w, top, bot, e in st:
        ring = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            ca, sa = math.cos(a), math.sin(a)
            x = cx + w * math.copysign(abs(ca) ** (2 / e), ca)
            z = cz + (top if sa > 0 else bot) * math.copysign(abs(sa) ** (2 / e), sa)
            ring.append(V((x, y, z)))
        rings.append(ring)
    return B.loft(rings, mat_fn)

def wheel(B, c, r, w, axle=V((1, 0, 0)), hub='Metal'):
    prof = [(r * .55, -w / 2), (r * .85, -w / 2), (r, -w * .3), (r, w * .3), (r * .85, w / 2), (r * .55, w / 2)]
    B.lathe(prof, c, axle, lambda i, j, cc: 'Tire', seg=20)
    B.lathe([(r * .56, -w * .52), (r * .56, w * .52)], c, axle, const(hub), seg=12)

def strut(B, a, b, r, m='Dark', seg=8, flat=1.0):
    d = (b - a); L = d.length; ax = d.normalized()
    u = ax.cross(V((0, 1, 0)) if abs(ax.y) < .9 else V((1, 0, 0))).normalized(); w = ax.cross(u)
    rings = [[p + (u * math.cos(t) * r + w * math.sin(t) * r * flat) for t in (2 * math.pi * k / seg for k in range(seg))] for p in (a, b)]
    B.loft(rings, const(m))

def propeller(name, hub, radius, blades=2, chord=.16, spinner=(.2, .45), mat_blade='Dark', mat_spin='Trim', disc=True):
    B = Builder()
    for k in range(blades):
        ang = 2 * math.pi * k / blades
        rad = V((math.cos(ang), 0, math.sin(ang))); tan = V((-math.sin(ang), 0, math.cos(ang)))
        foil = naca(.1, .03, n=8); rings = []
        for s in (.12, .3, .55, .8, .97):
            beta = math.radians(52 - 38 * s)  # blade twist: coarse at root, fine at tip
            c = chord * (1.25 - .55 * s) * (1 if s < .95 else .6)
            cd = tan * math.cos(beta) - V((0, 1, 0)) * math.sin(beta)
            td = V((0, 1, 0)) * math.cos(beta) + tan * math.sin(beta)
            p0 = hub + rad * (s * radius) - cd * (c * .35)
            rings.append([p0 + cd * (x * c) + td * (y * c) for x, y in foil])
        B.loft(rings, lambda i, j, cc, s=None: mat_blade if i < 3 else 'Trim')
    r0, L = spinner
    B.lathe([(r0, -.05), (r0 * .98, L * .25), (r0 * .8, L * .55), (r0 * .45, L * .85), (0.0, L)], hub, V((0, 1, 0)), const(mat_spin), seg=24, cap1=False)
    if disc:
        B.lathe([(radius * .2, -.03), (radius, -.03)], hub, V((0, 1, 0)), const('Disc'), seg=36, cap0=False, cap1=False)
    return B.to_object(name, origin=hub)

def jet_fan(name, c, r):
    B = Builder()
    for k in range(18):
        a = 2 * math.pi * k / 18
        rad = V((math.cos(a), 0, math.sin(a))); tan = V((-math.sin(a), 0, math.cos(a)))
        cd = (tan * .6 - V((0, 1, 0)) * .8).normalized()
        p0, p1 = c + rad * r * .3, c + rad * r * .97
        B.loft([[p0 - cd * .14, p0 + cd * .14 + rad * .01], [p1 - cd * .2, p1 + cd * .2 + rad * .01]], const('Metal'), cap0=False, cap1=False, closed=False)
    B.lathe([(r * .32, -.2), (r * .3, .15), (r * .2, .35), (0.0, .55)], c, V((0, 1, 0)), const('Dark'), seg=20, cap1=False)
    return B.to_object(name, origin=c, sharp=1.2)

def nav_lights(B, left, right):
    for p, m in ((left, 'NavRed'), (right, 'NavGreen')):
        B.lathe([(.001, -.06), (.05, -.04), (.06, 0), (.05, .04), (.001, .06)], p, V((0, 1, 0)), const(m), seg=10)


def pilot(B, hip, s=1.0, look=V((0, 1, 0))):
    """Seated pilot from the hips up: flight suit, face, helmet and headset (simple, readable at game size)."""
    up = V((0, 0, 1))
    B.lathe([(.001, -.02 * s), (.2 * s, 0), (.23 * s, .22 * s), (.2 * s, .42 * s), (.09 * s, .54 * s), (.06 * s, .6 * s)], hip, up, const('Suit'), seg=14)
    hc = hip + up * (.72 * s)
    B.lathe([(.001, -.13 * s), (.09 * s, -.115 * s), (.13 * s, -.04 * s), (.13 * s, .04 * s), (.09 * s, .115 * s), (.001, .13 * s)], hc, up, const('Skin'), seg=14)
    B.lathe([(.148 * s, -.01 * s), (.15 * s, .04 * s), (.12 * s, .11 * s), (.06 * s, .15 * s), (.001, .162 * s)], hc + look * (-.012 * s), up, const('Helmet'), seg=16, cap0=False)
    for sx in (-1, 1):
        B.lathe([(.05 * s, -.025 * s), (.055 * s, .0), (.05 * s, .025 * s)], hc + V((sx * .13 * s, 0, -.01 * s)), V((1, 0, 0)), const('Dark'), seg=10)

def rotor(name, hub, axis, blade_dir, radius, chord, blades=2, t=.09, hub_r=.12, disc=True, tip_mat='Trim'):
    """Rotor of thin flat blades around an axis. blade_dir = direction of the first blade (perpendicular to axis)."""
    B = Builder(); axis = axis.normalized(); b0 = blade_dir.normalized(); b1 = axis.cross(b0)
    for k in range(blades):
        a = 2 * math.pi * k / blades
        d = b0 * math.cos(a) + b1 * math.sin(a); cd = axis.cross(d).normalized()
        foil = naca(t, .0, n=6); rings = []
        for sst in (.06, .2, .5, .85, .93, 1.0):
            c = chord * (.75 if sst < .1 else 1.0); p0 = hub + d * (sst * radius) - cd * (c * .3)
            tw = math.radians(8 - 8 * sst); cdd = cd * math.cos(tw) + axis * math.sin(tw); tdd = axis * math.cos(tw) - cd * math.sin(tw)
            rings.append([p0 + cdd * (x * c) + tdd * (y * c) for x, y in foil])
        B.loft(rings, lambda i, j, cc: tip_mat if i >= 4 else 'Dark')
    B.lathe([(hub_r, -hub_r * .8), (hub_r * 1.1, 0), (hub_r * .7, hub_r * .9), (0.0, hub_r * 1.2)], hub, axis, const('Metal'), seg=16, cap1=False)
    if disc:
        B.lathe([(radius * .12, -.02), (radius, -.02)], hub, axis, const('Disc'), seg=48, cap0=False, cap1=False)
    return B.to_object(name, origin=hub)

# ---------------------------------------------------------------- the planes
def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    setup_mats()

def bake_ao(obs, dist=1.2, samples=64):
    """Bake ambient occlusion (soft contact shadows in corners, under wings, between floats) into a vertex colour
    layer with Cycles. The game multiplies it with the paint colour, which makes the models look far more solid."""
    if not obs: return
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = samples
    w = bpy.data.worlds.new('AOWorld'); sc.world = w; w.light_settings.distance = dist
    for o in obs:
        me = o.data
        # subdivide long thin faces a little so the shading has enough points to land on
        ca = me.color_attributes.new('AO', 'BYTE_COLOR', 'CORNER'); me.color_attributes.active_color = ca
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs: o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.bake(type='AO', target='VERTEX_COLORS')
    for o in obs:   # lift the floor so open surfaces stay bright: AO 0..1 -> 0.35..1, then back to linear
        for d in o.data.color_attributes['AO'].data:
            a = d.color[0]; v = .35 + .65 * a
            d.color = (v, v, v, 1)

def finish(root_name, parts, fname):
    root = bpy.data.objects.new(root_name, None); bpy.context.collection.objects.link(root)
    for p in parts: p.parent = root
    bake_ao([p for p in parts if p.type == 'MESH' and not p.name.startswith('Spin')])
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, fname)
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', export_yup=True, export_apply=True,
                              export_texcoords=False, export_normals=True, export_animations=False,
                              export_vertex_color='ACTIVE', export_all_vertex_colors=False,
                              export_materials='EXPORT', export_extras=False, use_selection=False)
    tris = sum(len(o.data.polygons) for o in parts if o.type == 'MESH')
    print(f'{fname}: {os.path.getsize(path)/1024:.0f} KB, {tris} faces')

def build_trainer():
    reset(); B = Builder()
    # fuselage: y, cz, half-width, top, bottom, squareness
    keys = [(3.55, .05, .30, .30, .30, 2.2), (3.25, .07, .48, .46, .44, 2.4), (2.5, .1, .56, .55, .52, 2.6),
            (1.4, .1, .58, .58, .55, 2.6), (.2, .1, .57, .55, .55, 2.5), (-1.0, .14, .48, .45, .45, 2.3),
            (-2.4, .22, .3, .33, .3, 2.2), (-3.6, .32, .14, .24, .14, 2.1), (-4.15, .36, .05, .14, .05, 2)]
    def fus_m(i, j, c):
        if c.y > 2.6: return 'Trim'                         # cowling
        if abs(c.z - .02) < .09 and c.y < 2.6: return 'Trim'  # cheat line
        return 'Paint'
    superellipse_body(B, keys, fus_m)
    # canopy bubble
    can = []
    for k in range(9):
        t = k / 8; y = 1.35 - 2.6 * t
        h = .5 * math.sin(math.pi * (t ** .8)) + .02; w = .5 * math.sin(math.pi * min(1, t * 1.15 + .05)) + .02
        can.append([V((w * math.cos(a), y, .55 + h * math.sin(a))) for a in (math.pi * q / 16 for q in range(17))])
    B.loft(can, const('Glass'), cap0=False, cap1=False, closed=False)
    B.lathe([(.04, -.04), (.04, .04)], V((0, -.05, 1.02)), V((1, 0, 0)), const('Dark'), seg=6)  # canopy frame bow (small)
    strut(B, V((-.5, .05, .62)), V((.5, .05, .62)), .03)
    pilot(B, V((0, .35, .12)), .95)
    B.mark()
    # wing (one side, mirrored)
    surface(B, V((.45, 1.55, -.3)), V((1, 0, .09)), 4.7, (1.65, 1.1), .06,
            lambda i, j, c: 'Trim' if abs(c.x) > 4.2 else 'Paint', t=.14, camber=.025, stations=[0, .3, .6, .85, .93, 1], twist=(1, -1.5))
    # horizontal tail and fin
    surface(B, V((.08, -3.2, .3)), V((1, 0, 0)), 1.6, (.95, .55), .35, lambda i, j, c: 'Paint' if abs(c.x) < 1.25 else 'Trim', t=.09, camber=0)
    nav_lights(B, V((-5.18, .9, .14)), V((5.18, .9, .14)))
    B.mirror_x()
    surface(B, V((0, -2.75, .45)), V((0, -.28, 1)).normalized(), 1.35, (1.25, .6), .5, const('Trim'), t=.1, camber=0, cap_root=False)
    # main gear: spring legs, wheels and wheel pants
    for sx in (-1, 1):
        a, b = V((sx * .45, .9, -.4)), V((sx * 1.3, .85, -1.1))
        strut(B, a, b, .05, 'Paint', flat=.35)
        wheel(B, V((sx * 1.38, .85, -1.22)), .25, .15)
        B.lathe([(.001, -.65), (.18, -.5), (.24, -.1), (.22, .25), (.12, .5), (.001, .6)], V((sx * 1.38, .8, -1.17)), V((0, 1, 0)), const('Trim'), seg=16)
    strut(B, V((0, 2.9, -.35)), V((0, 3.0, -1.1)), .045, 'Metal')
    wheel(B, V((0, 3.0, -1.22)), .21, .13)
    B.lathe([(.001, -.5), (.15, -.35), (.19, 0), (.15, .35), (.001, .45)], V((0, 2.98, -1.17)), V((0, 1, 0)), const('Trim'), seg=14)
    # exhaust, antenna, intake
    for sx in (-1, 1): strut(B, V((sx * .25, 2.75, -.38)), V((sx * .27, 2.6, -.6)), .04, 'Metal')
    strut(B, V((0, -1.4, .55)), V((0, -1.75, 1.0)), .02, 'Dark')
    B.lathe([(.12, 0), (.12, .02)], V((0, 3.4, -.15)), V((0, 1, 0)), const('Dark'), seg=14)
    body = B.to_object('Body')
    spin = propeller('SpinProp', V((0, 3.6, .05)), .95)
    finish('Trainer', [body, spin], 'trainer.glb')

def build_biplane():
    reset(); B = Builder()
    keys = [(2.55, .0, .42, .42, .42, 2.0), (2.2, .0, .48, .48, .48, 2.0), (1.4, .02, .45, .5, .45, 2.4),
            (.0, .05, .42, .48, .45, 2.6), (-1.4, .12, .34, .4, .34, 2.4), (-2.7, .22, .18, .26, .18, 2.2), (-3.3, .27, .05, .14, .05, 2)]
    superellipse_body(B, keys, lambda i, j, c: 'Metal' if c.y > 2.1 else 'Trim')
    # radial engine cylinders peeking from the cowl
    for k in range(9):
        a = 2 * math.pi * k / 9; d = V((math.cos(a), 0, math.sin(a)))
        strut(B, V((0, 2.35, 0)) + d * .2, V((0, 2.35, 0)) + d * .52, .08, 'Dark', seg=10)
    # two open cockpits with windscreens
    for y in (.75, -.55):
        B.lathe([(.27, -.02), (.27, .04)], V((0, y, .5)), V((0, 0, 1)), const('Dark'), seg=16)
        B.loft([[V((-.22, y + .32, .5)), V((.22, y + .32, .5))], [V((-.2, y + .22, .72)), V((.2, y + .22, .72))]], const('Glass'), cap0=False, cap1=False, closed=False)
    pilot(B, V((0, -.62, -.1)), .95)
    B.mark()
    # wings: upper and lower, mirrored
    surface(B, V((0, 1.25, 1.45)), V((1, 0, .02)), 3.75, (1.2, 1.1), .05, lambda i, j, c: 'Trim' if abs(c.x) > 3.3 else 'Cream', t=.12, camber=.03, stations=[0, .3, .6, .85, .93, 1])
    surface(B, V((.35, .95, -.35)), V((1, 0, .06)), 3.35, (1.1, 1.0), .05, lambda i, j, c: 'Trim' if abs(c.x) > 3.0 else 'Cream', t=.12, camber=.03, stations=[0, .3, .6, .85, .93, 1])
    for sx in (1,):
        x = 2.6 * sx
        strut(B, V((x, .75, -.15)), V((x - .05, 1.05, 1.47)), .035, 'Wood', flat=.4)
        strut(B, V((x, .2, -.12)), V((x - .05, .5, 1.47)), .035, 'Wood', flat=.4)
        strut(B, V((x, .75, -.15)), V((x - .05, .5, 1.47)), .012, 'Metal')  # flying wire
        strut(B, V((.3, 1.0, .5)), V((.25, 1.05, 1.47)), .03, 'Dark')       # cabane struts
        strut(B, V((.3, .4, .5)), V((.25, .5, 1.47)), .03, 'Dark')
        # landing gear V and wheel
        strut(B, V((.3, 1.2, -.38)), V((.75, .95, -1.05)), .035, 'Dark'); strut(B, V((.3, .4, -.38)), V((.75, .95, -1.05)), .035, 'Dark')
        wheel(B, V((.82, .95, -1.05)), .32, .14, hub='Trim')
    surface(B, V((.08, -2.55, .3)), V((1, 0, 0)), 1.25, (.75, .5), .25, lambda i, j, c: 'Cream' if abs(c.x) < 1.0 else 'Trim', t=.08, camber=0)
    nav_lights(B, V((-3.78, .6, 1.58)), V((3.78, .6, 1.58)))
    B.mirror_x()
    strut(B, V((-.75, .95, -1.05)), V((.75, .95, -1.05)), .03, 'Dark')
    surface(B, V((0, -2.3, .4)), V((0, -.35, 1)).normalized(), 1.05, (1.0, .45), .55, const('Trim'), t=.09, camber=0, cap_root=False)
    strut(B, V((0, -3.0, .1)), V((0, -3.2, -.25)), .03, 'Dark')  # tail skid
    body = B.to_object('Body')
    spin = propeller('SpinProp', V((0, 2.62, 0)), 1.05, chord=.2, spinner=(.16, .3), mat_blade='Wood', mat_spin='Metal')
    finish('Biplane', [body, spin], 'biplane.glb')

def build_jetliner():
    reset(); B = Builder()
    R = 2.0
    keys = [(19.2, -.25, .08, .08, .08, 2), (18.6, -.15, .85, .8, .9, 2), (17.4, 0, 1.55, 1.5, 1.6, 2.05), (15.5, 0, 1.95, 1.95, 1.98, 2.1),
            (13.5, 0, R, R, R, 2.1), (-8.5, 0, R, R, R, 2.1), (-12.5, .45, 1.65, 1.55, 1.45, 2.05),
            (-16.5, 1.05, .9, .8, .55, 2), (-18.8, 1.35, .3, .3, .2, 2)]
    def fus_m(i, j, c):
        if c.z < -.6 and c.z > -1.05 and -8.5 < c.y < 16: return 'Trim'  # belly cheat line
        return 'Paint'
    superellipse_body(B, keys, fus_m, seg=40, steps=3)
    # cockpit windows and cabin window row (thin dark tiles on the skin)
    for sx in (-1, 1):
        for k in range(4):
            y0 = 17.25 - k * .5
            rad = 1.55 + (17.4 - y0) / 1.9 * .4
            p = V((sx * (math.sqrt(rad * rad - .62 * .62) + .01), y0, .62))
            B.box(p, (.06, .42, .33), 'Glass', Matrix.Rotation(sx * .7, 4, 'Y'))
        for k in range(30):
            y = 12.5 - k * .75
            B.box(V((sx * R * .985, y, .35)), (.04, .26, .36), 'Glass')
    # belly fairing
    B.lathe([(.01, -6.5), (1.0, -5.0), (1.25, 0), (1.0, 4.0), (.01, 5.5)], V((0, .5, -1.45)), V((0, 1, 0)), const('Paint'), seg=20)
    B.mark()
    # wing with winglets
    def wm(i, j, c): return 'Trim' if abs(c.x) > 16.4 else 'Paint'
    surface(B, V((1.2, 5.0, -1.25)), V((1, 0, .1)), 16.8, (7.2, 1.6), .55, wm, t=.12, camber=.025, stations=[0, .12, .35, .6, .85, 1], tip=False)
    tip_le = V((1.2, 5.0, -1.25)) + V((1, 0, .1)).normalized() * 16.8 + V((0, -1, 0)) * (.55 * 16.8)
    surface(B, tip_le + V((0, -.1, 0)), V((.35, -.25, 1)).normalized(), 2.4, (1.5, .55), .8, const('Trim'), t=.08, camber=0, cap_root=True)
    # engines under the wing
    ec = V((6.0, 2.9, -2.55))
    B.lathe([(.98, 1.9), (1.12, 1.85), (1.18, 1.4), (1.15, 0), (.95, -1.6), (.6, -2.3), (.5, -2.4)], ec, V((0, 1, 0)), lambda i, j, c: 'Metal' if i == 0 else 'Paint', seg=32, cap0=False, cap1=False)
    B.lathe([(.98, 1.88), (.95, 1.0)], ec, V((0, 1, 0)), const('Dark'), seg=32, cap0=False, cap1=False)  # inlet wall
    B.lathe([(.5, -2.35), (.3, -3.2), (.01, -3.4)], ec, V((0, 1, 0)), const('Dark'), seg=20, cap0=False)  # exhaust cone
    surface(B, V((6.0, 4.0, -1.55)), V((0, 0, 1)), .75, (3.9, 3.9), 0, const('Paint'), t=.1, camber=0, tip=False)  # pylon
    # stabiliser
    surface(B, V((.4, -13.6, 1.0)), V((1, 0, .1)), 6.4, (3.6, 1.3), .65, lambda i, j, c: 'Paint', t=.1, camber=0)
    nav_lights(B, V((-17.9, -4.4, .45)), V((17.9, -4.4, .45)))
    B.mirror_x()
    surface(B, V((0, -11.5, 1.6)), V((0, -.75, 1)).normalized(), 7.2, (5.6, 2.0), .0, const('Trim'), t=.1, camber=0, cap_root=False)
    body = B.to_object('Body', sharp=0.75)
    fans = [jet_fan('SpinFanL', V((-6.0, 4.15, -2.55)), .95), jet_fan('SpinFanR', V((6.0, 4.15, -2.55)), .95)]
    finish('Jetliner', [body] + fans, 'jetliner.glb')

def build_seaplane():
    """High-wing bush plane on twin floats (original design)."""
    reset(); B = Builder()
    keys = [(4.25, .35, .32, .32, .32, 2.0), (3.95, .35, .55, .55, .55, 2.0), (3.2, .38, .62, .62, .6, 2.2), (2.4, .45, .62, .78, .62, 2.8),
            (1.2, .5, .64, .9, .6, 3.2), (-.6, .5, .6, .88, .56, 3.0), (-1.8, .55, .48, .72, .42, 2.6), (-3.4, .7, .3, .42, .22, 2.3),
            (-4.9, .85, .12, .2, .1, 2.0), (-5.3, .88, .05, .1, .05, 2)]
    def fus_m(i, j, c):
        if c.y > 3.15: return 'Trim'                                              # cowling
        if 2.0 < c.y < 2.55 and c.z > .95: return 'Glass'                           # windshield
        if -.5 < c.y < 2.0 and c.z > .82 and abs(c.x) > .45: return 'Glass'        # cabin side windows
        if abs(c.z - .3) < .09 and c.y < 3.15: return 'Trim'                        # cheat line
        return 'Paint'
    superellipse_body(B, keys, fus_m, seg=36)
    pilot(B, V((-.27, .95, .35)), 1.0); pilot(B, V((.27, .95, .35)), 1.0)
    for sx in (-1, 1):   # exhaust stacks
        strut(B, V((sx * .5, 3.0, .05)), V((sx * .62, 2.75, -.2)), .05, 'Metal')
    B.mark()
    # high wing, struts, floats and their struts (one side, mirrored)
    surface(B, V((0, 1.9, 1.36)), V((1, 0, .03)), 6.9, (1.8, 1.55), .02, lambda i, j, c: 'Trim' if abs(c.x) > 6.3 else 'Paint',
            t=.14, camber=.035, stations=[0, .3, .6, .85, .93, 1], twist=(1.5, -1))
    strut(B, V((.55, 1.45, -.05)), V((2.95, 1.55, 1.44)), .045, 'Paint', flat=.4)
    strut(B, V((.55, .55, -.05)), V((2.95, .6, 1.44)), .045, 'Paint', flat=.4)
    fl = [(3.9, -1.62, .05, .05, .05, 2), (3.6, -1.68, .28, .22, .18, 2.2), (2.8, -1.78, .4, .3, .32, 2.6), (1.0, -1.82, .42, .32, .4, 2.8),
          (-.3, -1.82, .42, .32, .42, 2.8), (-.4, -1.78, .4, .32, .32, 2.6), (-2.4, -1.72, .3, .26, .22, 2.4), (-3.8, -1.66, .08, .1, .06, 2)]
    superellipse_body(B, fl, lambda i, j, c: 'Trim' if c.z < -1.98 else 'Metal', seg=24, steps=3, cx=1.45)
    strut(B, V((.42, 2.2, -.1)), V((1.45, 2.25, -1.48)), .05, 'Dark'); strut(B, V((.42, 2.2, -.1)), V((1.45, 1.2, -1.48)), .04, 'Dark')
    strut(B, V((.42, -.1, -.05)), V((1.45, -.2, -1.48)), .05, 'Dark'); strut(B, V((.42, -.1, -.05)), V((1.45, .9, -1.48)), .04, 'Dark')
    B.box(V((1.45, -3.85, -1.85)), (.04, .25, .3), 'Dark')   # water rudder
    surface(B, V((.1, -3.9, .78)), V((1, 0, 0)), 2.1, (1.2, .75), .28, lambda i, j, c: 'Paint' if abs(c.x) < 1.7 else 'Trim', t=.09, camber=0)
    nav_lights(B, V((-6.92, .6, 1.62)), V((6.92, .6, 1.62)))
    B.mirror_x()
    for y in (2.25, -.2):
        strut(B, V((-1.45, y, -1.48)), V((1.45, y, -1.48)), .045, 'Dark')
    surface(B, V((0, -3.35, .95)), V((0, -.4, 1)).normalized(), 1.75, (1.6, .75), .45, const('Trim'), t=.1, camber=0, cap_root=False)
    surface(B, V((0, -4.4, .7)), V((0, -.5, -1)).normalized(), .45, (.7, .4), .3, const('Trim'), t=.08, camber=0, cap_root=False)
    body = B.to_object('Body')
    spin = propeller('SpinProp', V((0, 4.35, .35)), 1.25, blades=3, chord=.18, spinner=(.22, .45))
    finish('Seaplane', [body, spin], 'seaplane.glb')

def build_helicopter():
    """Light turbine helicopter with skids (original design)."""
    reset(); B = Builder()
    keys = [(2.05, .1, .06, .06, .06, 2), (1.85, .1, .55, .58, .55, 2.0), (1.2, .18, .85, .95, .8, 2.1), (.2, .25, .9, 1.0, .82, 2.3),
            (-.8, .3, .82, .95, .78, 2.5), (-1.6, .45, .55, .7, .5, 2.4), (-2.1, .58, .3, .38, .28, 2.2)]
    def cab_m(i, j, c):
        if c.y > .35 and c.z > -.3 and not (abs(c.x) < .06 and c.z > .2): return 'Glass'   # big front bubble, centre frame
        if -.75 < c.y < .2 and .3 < c.z < .95 and abs(c.x) > .55: return 'Glass'          # door windows
        if c.z < -.25: return 'Trim'
        return 'Paint'
    superellipse_body(B, keys, cab_m, seg=40)
    pilot(B, V((.38, .85, -.55)), 1.05, )
    # engine and transmission fairing on top
    eng = [(.75, 1.1, .08, .06, .06, 2), (.45, 1.12, .42, .28, .12, 2.6), (-1.1, 1.12, .46, .32, .12, 2.8), (-1.9, 1.0, .28, .2, .1, 2.4), (-2.25, .95, .1, .08, .08, 2)]
    superellipse_body(B, eng, lambda i, j, c: 'Dark' if c.y < -1.85 else 'Paint', seg=24, steps=3)
    strut(B, V((0, 0, 1.3)), V((0, 0, 1.78)), .08, 'Metal')     # rotor mast
    # tail boom
    B.lathe([(.36, 0), (.3, 1.0), (.2, 3.0), (.14, 4.4), (.12, 4.7), (.001, 4.75)], V((0, -1.75, .62)), V((0, -1, .045)),
            lambda i, j, c: 'Trim' if i == 1 else 'Paint', seg=20, cap0=False)
    B.mark()
    surface(B, V((.1, -5.0, .84)), V((1, 0, 0)), .8, (.5, .38), .12, lambda i, j, c: 'Paint' if abs(c.x) < .65 else 'Trim', t=.1, camber=0)
    # skids and cross tubes
    strut(B, V((1.0, 1.55, -1.3)), V((1.0, -1.55, -1.3)), .055, 'Metal', seg=10)
    strut(B, V((1.0, 1.55, -1.3)), V((1.0, 1.95, -1.1)), .055, 'Metal', seg=10)
    for y in (.95, -.8):
        strut(B, V((1.0, y, -1.3)), V((.6, y, -.72)), .05, 'Metal', seg=10)
    nav_lights(B, V((-.95, -5.2, .87)), V((.95, -5.2, .87)))
    B.mirror_x()
    for y in (.95, -.8):
        strut(B, V((-.6, y, -.72)), V((.6, y, -.72)), .05, 'Metal', seg=10)
    surface(B, V((0, -6.05, .85)), V((0, -.45, 1)).normalized(), 1.0, (.75, .4), .3, const('Trim'), t=.1, camber=0, cap_root=False)
    surface(B, V((0, -6.05, .8)), V((0, -.45, -1)).normalized(), .55, (.6, .35), .3, const('Trim'), t=.1, camber=0, cap_root=False)
    strut(B, V((0, -6.0, .45)), V((0, -6.3, .05)), .025, 'Metal')    # tail skid
    body = B.to_object('Body')
    main = rotor('SpinRotor', V((0, 0, 1.85)), V((0, 0, 1)), V((1, 0, 0)), 4.6, .3, blades=2, hub_r=.16)
    tail = rotor('SpinTail', V((.24, -6.3, 1.0)), V((1, 0, 0)), V((0, 0, 1)), .72, .13, blades=2, hub_r=.06, t=.12)
    finish('Helicopter', [body, main, tail], 'helicopter.glb')

if __name__ == '__main__':
    only = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    for n, f in (('trainer', build_trainer), ('biplane', build_biplane), ('jetliner', build_jetliner), ('seaplane', build_seaplane), ('helicopter', build_helicopter)):
        if not only or n in only: f()
