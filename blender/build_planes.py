"""
Updraft Rally - plane models built in Blender (original designs).

Builds three planes from code and exports each as a .glb file:
  trainer.glb   - single-engine low-wing sport trainer
  biplane.glb   - open-cockpit stunt biplane with a radial engine
  jetliner.glb  - twin-engine airliner-style jet
  seaplane.glb, helicopter.glb
  b29.glb       - four-engine WWII heavy bomber in polished aluminium (like the flying B-29 "Doc")
  b2.glb        - flying-wing stealth bomber (B-2 style)
  f117.glb      - faceted stealth fighter (F-117 style)
  f16.glb       - single-engine fly-by-wire fighter (F-16 style)
  f20.glb       - light shark-nosed fighter (F-20 style)
  v22.glb       - tiltrotor (V-22 style); the "Tilt*" nodes swing the nacelles from hover to cruise
Military shapes are simplified from public 3-views at real-life size (metres).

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
    mat('Bare', srgb(0xd5d8dc), .85, .24)     # polished aluminium
    mat('Stealth', srgb(0x3b3e44), .1, .6)    # B-2 grey
    mat('Black', srgb(0x1d1e22), .15, .55)    # F-117
    mat('Grey', srgb(0x9aa2aa), .15, .5)      # F-16 light grey
    mat('Navy', srgb(0x6e767e), .15, .55)     # V-22 grey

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

def superellipse_body(B, keys, mat_fn, seg=32, steps=4, cx=0.0, zcuts=(), ycuts=()):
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
    had = set(B.bm.faces); out = B.loft(rings, mat_fn)
    # cut the skin exactly along paint and window edges (heights zcuts, stations ycuts), so stripes are straight instead of stepped
    for co, no in [(V((0, 0, h)), V((0, 0, 1))) for h in zcuts] + [(V((0, h, 0)), V((0, 1, 0))) for h in ycuts]:
        fs = [f for f in B.bm.faces if f not in had]; es = list({e for f in fs for e in f.edges}); vs = list({v for f in fs for v in f.verts})
        bmesh.ops.bisect_plane(B.bm, geom=vs + es + fs, plane_co=co, plane_no=no, dist=1e-5)
    if zcuts or ycuts:
        for f in B.bm.faces:
            if f not in had: f.material_index = B.mi(mat_fn(0, 0, f.calc_center_median())); f.smooth = True
    return out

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

# ---------------------------------------------------------------- skin detail: panel joints, rivet rows, worn paint, polished sheets
#            panel size (share of span), rivets, joint depth, sheet-to-sheet difference, grime
SKIN = {'trainer': (.075, 1, .8, .035, .8), 'biplane': (.045, 0, .9, .03, 1), 'seaplane': (.06, 1, 1, .04, 1), 'helicopter': (.20, 1, .8, .03, .8), 'jetliner': (.045, 1, .8, .03, .6),
        'f16': (.10, 1, 1, .06, 1.1), 'f20': (.10, 1, 1, .06, 1.1), 'f117': (.13, 0, .8, .05, .7), 'v22': (.055, 1, 1, .06, 1.2), 'b29': (.030, 1, .8, .075, .8), 'b2': (.09, 0, .7, .045, .8)}
def skin(obs, pid, size=1024):
    """Unwrap the airframe, then draw its sheet-metal: Blender bakes where every texel sits on the aircraft (position, direction, material);
    numpy lays out sheets between frames and stringers, with joints, rivet rows either side of each joint, slipstream grime and
    small sheet-to-sheet colour and polish differences. Saves <id>-skin.webp (R = colour multiplier, G = roughness multiplier / 2) and <id>-normal.webp."""
    import numpy as np
    from PIL import Image
    from scipy import ndimage as nd
    obs = [o for o in obs if len(o.data.polygons)]
    if pid not in ('trainer', 'biplane', 'helicopter'): size = 2048
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs: o.data.uv_layers.new(name='UV'); o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]; bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(55), island_margin=.002, area_weight=.3); bpy.ops.object.mode_set(mode='OBJECT')
    names = sorted({m.name for o in obs for m in o.data.materials}); keep = {o: list(o.data.materials) for o in obs}
    for o in obs:
        at = o.data.attributes.new('mid', 'FLOAT', 'FACE'); at.data.foreach_set('value', [float(names.index(o.data.materials[p.material_index].name)) for p in o.data.polygons])
    tm = bpy.data.materials.new('Probe'); tm.use_nodes = True; nt = tm.node_tree; em = nt.nodes.new('ShaderNodeEmission'); nt.links.new(em.outputs[0], nt.nodes['Material Output'].inputs[0])
    geo = nt.nodes.new('ShaderNodeNewGeometry'); att = nt.nodes.new('ShaderNodeAttribute'); att.attribute_name = 'mid'; ti = nt.nodes.new('ShaderNodeTexImage')
    for o in obs:
        for i in range(len(o.data.materials)): o.data.materials[i] = tm
    sc = bpy.context.scene; sc.cycles.samples = 1; got = []
    for sock in (geo.outputs['Position'], geo.outputs['True Normal'], att.outputs['Fac']):
        im = bpy.data.images.new('probe', size, size, alpha=True, float_buffer=True); im.colorspace_settings.name = 'Non-Color'; im.pixels.foreach_set(np.full(size * size * 4, -999, np.float32)); ti.image = im; nt.nodes.active = ti
        nt.links.new(sock, em.inputs[0]); bpy.ops.object.bake(type='EMIT', margin=0, use_clear=False)
        a = np.empty(size * size * 4, np.float32); im.pixels.foreach_get(a); got.append(a.reshape(size, size, 4)[..., :3])
    for o in obs:
        for i, m in enumerate(keep[o]): o.data.materials[i] = m
        o.data.attributes.remove(o.data.attributes['mid'])
    P, N, M = got[0], got[1], got[2][..., 0]; ok = P[..., 0] > -900
    ij = nd.distance_transform_edt(~ok, return_distances=False, return_indices=True); P, N, M = P[ij[0], ij[1]], N[ij[0], ij[1]], M[ij[0], ij[1]].round().astype(int)
    span = max(np.ptp(P[ok][:, 0]), .1); k, riv, deep, diff, dirt = SKIN[pid]; S = span * k
    dpx = np.linalg.norm(np.diff(P, axis=1), axis=2)[ok[:, 1:] & ok[:, :-1]]; tx = float(np.median(dpx)); wl = max(tx * .8, span * .0004)     # metres per texel; half-width of a joint
    H = lambda a, b=0, c=0: np.modf(np.abs(np.sin(a * 127.1 + b * 311.7 + c * 74.7) * 43758.5453))[0]
    def planes(v, sp, sd):      # joints at uneven spacing: distance to the nearest one and which bay we are in
        q = v / sp; b = np.floor(q); lo = b + .28 * (H(b, sd) - .5); hi = b + 1 + .28 * (H(b + 1, sd) - .5); b2 = np.where(q < lo, b - 1, np.where(q > hi, b + 1, b))
        lo = b2 + .28 * (H(b2, sd) - .5); hi = b2 + 1 + .28 * (H(b2 + 1, sd) - .5); return np.minimum(q - lo, hi - q) * sp, b2
    ax, ay, az = (np.abs(N[..., i]) for i in range(3)); x, y, z = np.abs(P[..., 0]), P[..., 1], P[..., 2]        # |x|: both sides of the aircraft match
    dy, by = planes(y, S * 1.25, 1); dx, bx = planes(x, S * (.55 if pid == 'biplane' else 1), 2); dz, bz = planes(z + S * .37, S * .8, 3)
    far = np.full_like(x, 9.); flat = az > .72; side = ax > .72
    dl = np.where(flat, dx, np.where(side, dz, np.minimum(dx, dz))); bl = np.where(flat, bx, np.where(side, bz + 40, bx * 7 + bz + 90))
    on = H(by, bl, 5) > (.0 if pid == 'biplane' else .18)
    dl = np.where(on, dl, far); dc = np.where((ay > .8) | ((pid == 'biplane') & flat), far, dy); d = np.minimum(dl, dc); cell = by * 13 + bl * 5
    line = np.clip(1.6 - d / wl, 0, 1)
    h = -line * deep
    if pid == 'biplane': h = np.where(flat, np.exp(-(dl / (wl * 5)) ** 2) * 1.6, h * .4); line = line * .5          # fabric pulled over ribs
    if riv:                    # rivet rows beside the joints, evenly pitched
        pitch, rr = max(tx * 5, span * .0032), max(tx * 1.05, span * .0006)
        for dist, along in ((dc, np.where(flat, x, np.where(side, z, x + z))), (dl, y)):
            u = (np.modf(np.abs(along / pitch))[0] - .5) * pitch; r = np.hypot(u, dist - wl * 3.4); h += .55 * np.clip(1.4 - r / rr, 0, 1)
    rng = np.random.default_rng(3); g3 = [nd.zoom(rng.random((24, 24, 24)), 1) for _ in range(2)]
    def noise(px, py, pz, g): c = np.stack([np.mod(v, 23) for v in (px, py, pz)]); return nd.map_coordinates(g, c, order=1, mode='wrap')
    s = 9 / span; streak = noise(P[..., 0] * s * 9, y * s * 1.1, z * s * 9, g3[0]) * .6 + noise(P[..., 0] * s * 24, y * s * 2.5, z * s * 24, g3[1]) * .4; blot = noise(P[..., 0] * s * 2, y * s * 2, z * s * 2, g3[1])
    near = np.exp(-d / (S * .06)); shade = 1 - .34 * line - dirt * (.10 * near * streak + .13 * np.clip(streak - .45, 0, 1) + .05 * blot) + diff * (H(cell, 3) - .5)
    bare = np.isin(M, [names.index(n) for n in names if n in ('Bare', 'Metal')]); rough = 1 + .5 * dirt * (streak - .5) + .35 * near * dirt + np.where(bare, .6 * (H(cell, 8) - .4), .15 * (H(cell, 8) - .5))
    off = np.isin(M, [names.index(n) for n in names if n in ('Glass', 'Tire', 'Skin', 'Suit', 'Helmet', 'NavRed', 'NavGreen', 'Disc')]); shade = np.where(off, 1, shade); rough = np.where(off, 1, rough); h = np.where(off, 0, h)
    if bare.any() and pid == 'b29': h = h + np.where(bare, .35 * noise(P[..., 0] * s * 14, y * s * 14, z * s * 14, g3[0]), 0)      # thin sheet never lies quite flat (oil canning)
    gy, gx = np.gradient(nd.gaussian_filter(h, .55)); seam = nd.binary_erosion(ok, iterations=2); gx, gy = gx * seam, gy * seam
    n = np.stack([-gx * 1.1, -gy * 1.1, np.ones_like(gx)], -1); n /= np.linalg.norm(n, axis=2, keepdims=True)       # rows run bottom-up here, like UVs
    fl = lambda a: Image.fromarray((np.clip(a, 0, 1)[::-1] * 255 + .5).astype(np.uint8))
    fl(np.stack([shade * .92, rough * .5, np.zeros_like(shade)], -1)).save(os.path.join(OUT, pid + '-skin.webp'), quality=82, method=6); fl(n * .5 + .5).save(os.path.join(OUT, pid + '-normal.webp'), quality=84, method=6)
    print(f'{pid}: {tx * 1000:.0f} mm per texel, unwrap uses {ok.mean() * 100:.0f}% of the sheet,', [os.path.getsize(os.path.join(OUT, pid + e)) // 1024 for e in ('-skin.webp', '-normal.webp')], 'KB')

def finish(root_name, parts, fname):
    root = bpy.data.objects.new(root_name, None); bpy.context.collection.objects.link(root)
    for p in parts: p.parent = root
    bake_ao([o for o in bpy.context.scene.objects if o.type == 'MESH' and not o.name.startswith('Spin')])
    os.makedirs(OUT, exist_ok=True)
    skin([o for o in bpy.context.scene.objects if o.type == 'MESH' and not o.name.startswith('Spin')], fname[:-4])
    path = os.path.join(OUT, fname)
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', export_yup=True, export_apply=True,
                              export_texcoords=True, export_normals=True, export_animations=False,
                              export_vertex_color='ACTIVE', export_all_vertex_colors=False,
                              export_materials='EXPORT', export_extras=False, use_selection=False)
    tris = sum(len(o.data.polygons) for o in bpy.context.scene.objects if o.type == 'MESH')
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
    superellipse_body(B, keys, fus_m, zcuts=(-.07, .11), ycuts=(2.6,))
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
    superellipse_body(B, keys, fus_m, seg=40, steps=3, zcuts=(-.6, -1.05))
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
    superellipse_body(B, keys, fus_m, seg=36, zcuts=(.21, .39, .82, .95), ycuts=(3.15, 2.55, 2.0, -.5))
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

# ---------------------------------------------------------------- military aircraft
def hull(B, pts, mat_fn):
    """Faceted convex solid around the points (flat-shaded, like stealth panels)."""
    bm2 = bmesh.new()
    vs = [bm2.verts.new(V(p)) for p in pts]
    bmesh.ops.convex_hull(bm2, input=vs)
    for f in list(bm2.faces):
        cen = f.calc_center_median()
        nf = B.face([B.bm.verts.new(v.co) for v in f.verts], mat_fn(0, 0, cen))
        if nf: nf.smooth = False
    bm2.free()

def missile(B, c, L=2.9, r=.065):
    B.lathe([(.001, -L / 2), (r, -L / 2 + .1), (r, L / 2 - .35), (r * .6, L / 2 - .1), (.001, L / 2)], c, V((0, 1, 0)), const('Paint'), seg=12)
    for k in range(4):
        a = math.pi / 4 + k * math.pi / 2; d = V((math.cos(a), 0, math.sin(a)))
        B.box(c + d * (r + .08) + V((0, -L / 2 + .25, 0)), (.16 if k % 2 == 0 else .02, .3, .02 if k % 2 == 0 else .16), 'Trim', Matrix.Rotation(-a, 4, 'Y'))

def build_b29():
    """Four-engine heavy bomber, bare aluminium (span 43.1 m, length 30.2 m)."""
    reset(); B = Builder()
    R = 1.45
    keys = [(14.8, -.1, .12, .12, .12, 2), (14.35, -.05, .85, .85, .85, 2), (13.5, 0, 1.25, 1.25, 1.25, 2), (12.4, 0, 1.42, 1.42, 1.42, 2),
            (11.4, 0, R, R, R, 2), (-7.0, 0, R, R, R, 2), (-10.5, .15, 1.2, 1.2, 1.1, 2), (-13.5, .42, .65, .65, .55, 2), (-14.7, .5, .38, .38, .32, 2)]
    def fus_m(i, j, c):
        if c.y > 12.0: return 'Dark' if j % 5 == 0 else 'Glass'      # fully glazed nose with frames
        if c.y < -14.2: return 'Glass'                                 # tail gunner
        return 'Bare'
    superellipse_body(B, keys, fus_m, seg=40)
    pilot(B, V((-.5, 12.3, -.55)), 1.0); pilot(B, V((.5, 12.3, -.55)), 1.0)
    # gun turrets: two on top, two underneath, each with twin guns
    for y, up in ((8.8, 1), (-2.6, 1), (6.2, -1), (-5.6, -1)):
        o = V((0, y, up * 1.36))
        B.lathe([(.62, -.08), (.6, .15), (.44, .36), (.001, .48)], o, V((0, 0, up)), const('Bare'), seg=20)
        for sx in (-.12, .12): strut(B, o + V((sx, .2, up * .24)), o + V((sx, 1.5, up * .24)), .045, 'Dark', seg=6)
    for sx in (-.12, .12): strut(B, V((sx, -14.6, .55)), V((sx, -15.7, .55)), .045, 'Dark', seg=6)   # tail guns
    B.mark()
    # wing: long, high aspect ratio, slight dihedral
    surface(B, V((0, 3.0, -.25)), V((1, 0, .08)), 21.55, (5.4, 2.0), .12, lambda i, j, c: 'Trim' if abs(c.x) > 20.3 else 'Bare',
            t=.17, camber=.03, stations=[0, .15, .35, .6, .85, .93, 1], twist=(2, -1))
    for x in (7.2, 13.1):   # engine nacelles
        zc = -.25 + x * .08 - .12; o = V((x, 3.0 - .12 * x, zc))
        B.lathe([(.5, 3.05), (.82, 2.95), (.9, 2.4), (.88, .8), (.8, -1.5), (.52, -3.6), (.08, -4.7)], o, V((0, 1, 0)),
                lambda i, j, c: 'Trim' if i == 0 else 'Bare', seg=28, cap1=False)
        B.lathe([(.001, -3.8), (.001, -4.2)], o, V((0, 1, 0)), const('Dark'), seg=6)
    surface(B, V((.3, -11.0, .75)), V((1, 0, 0)), 7.0, (4.2, 1.7), .12, lambda i, j, c: 'Trim' if abs(c.x) > 6.0 else 'Bare', t=.1, camber=0)
    B.lathe([(.42, -.05), (.38, .15), (.2, .3), (.001, .34)], V((1.38, -6.8, .35)), V((1, 0, 0)), const('Glass'), seg=16)  # sighting blister
    nav_lights(B, V((-21.6, .4, 1.5)), V((21.6, .4, 1.5)))
    B.mirror_x()
    # tall fin with a long dorsal fillet
    surface(B, V((0, -7.8, 1.2)), V((0, -.62, 1)).normalized(), 5.9, (6.0, 2.4), 0, lambda i, j, c: 'Trim' if c.z > 4.6 else 'Bare', t=.11, camber=0, cap_root=False)
    surface(B, V((0, -4.8, 1.2)), V((0, -1, .38)).normalized(), 3.6, (3.4, 2.2), 0, const('Bare'), t=.1, camber=0, cap_root=False, tip=False)
    body = B.to_object('Body', sharp=0.75)
    props = []
    for k, x in enumerate((-13.1, -7.2, 7.2, 13.1)):
        ax = abs(x); zc = -.25 + ax * .08 - .12
        props.append(propeller(f'SpinProp{k + 1}', V((x, 3.0 - .12 * ax + 3.1, zc)), 2.52, blades=4, chord=.3, spinner=(.32, .55), mat_spin='Bare'))
    finish('B29', [body] + props, 'b29.glb')

def naca_yt(t, x):
    return 5 * t * (.2969 * math.sqrt(max(x, 0)) - .126 * x - .3516 * x * x + .2843 * x ** 3 - .1036 * x ** 4)

def build_b2():
    """Flying-wing stealth bomber (span 52.4 m, length 21 m): 33 deg leading edge, saw-tooth trailing edge."""
    reset(); B = Builder()
    tanle = math.tan(math.radians(33))
    LE = lambda x: 10.5 - tanle * x
    def interp(pts, x):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x <= x1: return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
        return pts[-1][1]
    TE = lambda x: interp([(0, -10.3), (5.4, -6.8), (11.0, -10.4), (26.2, -8.0)], x)
    TK = lambda x: interp([(0, .13), (2.6, .13), (7, .11), (12, .09), (26.2, .08)], x)
    def top(x, y):
        c = LE(x) - TE(x); return naca_yt(TK(x), (LE(x) - y) / c) * c
    sts = [0, 1.2, 2.6, 4, 5.4, 7, 9, 11, 13.5, 16, 19, 22, 24.5, 25.6, 26.2]
    rings = []
    for x in sts:
        c = LE(x) - TE(x); foil = naca(TK(x), .012)
        rings.append([V((x, LE(x) - fx * c, fy * c)) for fx, fy in foil])
    def wm(i, j, c):
        if c.x > 24.0: return 'Trim'
        if c.x > 13 and c.y < TE(c.x) + 1.1: return 'Dark'     # elevon hinge strip, dark
        return 'Stealth'
    B.mark()
    B.loft(rings, wm, cap0=False, cap1=True)
    # engine humps with intakes on top
    xe = 4.4
    ek = [(6.5, top(xe, 6.5) - .2, .15, .1, .1, 2)] + [(y, top(xe, y) - .25, w, h, .2, 2.6) for y, w, h in ((5.7, 1.25, .45), (4.0, 1.45, .62), (0.5, 1.4, .55), (-2.5, 1.0, .3))] + [(-3.8, top(xe, -3.8) - .2, .2, .08, .1, 2)]
    superellipse_body(B, ek, lambda i, j, c: 'Dark' if c.y > 5.9 or c.y < -2.6 else ('Trim' if c.y > 5.3 else 'Stealth'), seg=24, steps=3, cx=xe)
    B.mirror_x()
    # cockpit hump with small windows
    ck = [(9.6, top(0, 9.6) - .1, .08, .06, .06, 2)] + [(y, top(0, y) - .25, w, h, .25, 2.5) for y, w, h in ((8.6, .9, .55), (7.0, 1.2, .72), (4.5, 1.25, .65), (1.5, .9, .4))] + [(-.5, top(0, -.5) - .2, .1, .05, .1, 2)]
    superellipse_body(B, ck, lambda i, j, c: 'Glass' if 7.4 < c.y < 9.0 and c.z > top(0, c.y) + .1 else 'Stealth', seg=28, steps=3)
    body = B.to_object('Body', sharp=0.6)
    finish('B2', [body], 'b2.glb')

def build_f117():
    """Faceted stealth fighter (span 13.2 m, length 20.1 m)."""
    reset(); mat('Glass', srgb(0x8a6a20), .7, .08, alpha=.75); B = Builder()
    m = lambda i, j, c: 'Glass' if 2.8 < c.y < 6.2 and c.z > .8 else 'Black'
    body = [(0, 10.0, 0), (0, 7.0, .55), (0, 4.8, 1.15), (0, 2.6, 1.3), (0, -1.0, 1.15), (0, -6.5, .75), (0, -9.9, .4), (0, 7.2, -.3), (0, -9.9, -.15)]
    for sx in (-1, 1):
        body += [(sx * .7, 6.6, .35), (sx * .6, 4.4, .85), (sx * .75, 2.6, .95), (sx * 1.3, -1, .75), (sx * 1.4, -6.5, .55), (sx * 1.5, -9.9, .35),
                 (sx * 1.4, 6.0, 0), (sx * 2.5, 1.5, .05), (sx * 2.5, -4, .05), (sx * 1.8, -9.9, .05),
                 (sx * .8, 7.5, -.25), (sx * 2.0, 2.5, -.4), (sx * 2.0, -5, -.4), (sx * 1.6, -9.9, -.2)]
    hull(B, body, m)
    B.box(V((0, -9.95, .12)), (3.0, .25, .2), 'Dark')   # flat "platypus" exhaust slot
    B.mark()
    hull(B, [(2.2, 4.6, .05), (2.2, .5, .42), (2.2, .5, -.33), (2.2, -3.6, .05), (4.5, -2.6, .16), (4.5, -2.6, -.1), (6.6, -5.9, .03), (6.35, -6.05, .03)],
         lambda i, j, c: 'Trim' if c.x > 5.7 else 'Black')
    n = V((.675, 0, -.736)) * .05
    tail = []
    for p in ((.9, -5.6, .7), (.9, -8.6, .6), (3.3, -8.0, 2.9), (3.3, -9.6, 2.9)):
        tail += [tuple(V(p) + n), tuple(V(p) - n)]
    hull(B, tail, lambda i, j, c: 'Trim' if c.z > 1.95 else 'Black')
    B.mirror_x()
    ob = B.to_object('Body', sharp=0.2)
    finish('F117', [ob], 'f117.glb')

def build_f16():
    """Single-engine fly-by-wire fighter (span 9.96 m with tip missiles, length 15.06 m)."""
    reset(); B = Builder()
    keys = [(8.0, .1, .04, .04, .04, 2), (7.3, .1, .33, .32, .3, 2), (6.0, .1, .52, .52, .46, 2.1), (4.8, .1, .62, .6, .55, 2.2), (3.0, .05, .78, .6, .7, 2.5),
            (1.0, 0, .98, .62, .75, 2.7), (-1.5, 0, 1.0, .72, .72, 2.7), (-4.0, .05, .85, .68, .66, 2.4), (-6.0, .1, .6, .6, .58, 2.1), (-6.9, .1, .52, .52, .52, 2)]
    superellipse_body(B, keys, lambda i, j, c: 'Grey', seg=36)
    # chin intake
    ik = [(4.3, -.72, .55, .32, .36, 2.6), (3.0, -.75, .56, .4, .42, 2.6), (0.5, -.55, .52, .4, .32, 2.6), (-1.8, -.3, .3, .3, .2, 2.2)]
    superellipse_body(B, ik, lambda i, j, c: 'Dark' if c.y > 4.2 else 'Grey', seg=24, steps=3)
    # bubble canopy
    can = []
    for k in range(9):
        t = k / 8; y = 6.1 - 3.8 * t
        h = .58 * math.sin(math.pi * (t ** .7)) + .02; w = .46 * math.sin(math.pi * min(1, t * 1.1 + .06)) + .02
        can.append([V((w * math.cos(a), y, .5 + h * math.sin(a))) for a in (math.pi * q / 16 for q in range(17))])
    B.loft(can, const('Glass'), cap0=False, cap1=False, closed=False)
    pilot(B, V((0, 4.2, .1)), .95)
    B.lathe([(.55, 0), (.52, -.5), (.46, -1.0)], V((0, -6.85, .1)), V((0, 1, 0)), lambda i, j, c: 'Metal', seg=24, cap0=False, cap1=False)   # nozzle
    B.lathe([(.44, -.95), (.15, -.2)], V((0, -6.85, .1)), V((0, 1, 0)), const('Dark'), seg=24, cap0=False)
    B.mark()
    surface(B, V((.6, 4.4, .0)), V((1, 0, 0)), .55, (5.0, 3.6), 2.0, const('Grey'), t=.04, camber=0, tip=False)   # strake
    surface(B, V((.95, .9, 0)), V((1, 0, -.01)), 3.75, (4.6, 1.1), .84, lambda i, j, c: 'Trim' if c.x > 4.3 else 'Grey', t=.05, camber=0, stations=[0, .3, .6, .85, 1], tip=False)
    B.box(V((4.73, -1.2, 0)), (.08, 2.2, .1), 'Dark')   # tip rail
    missile(B, V((4.78, -1.1, -.13)))
    surface(B, V((.75, -4.6, .05)), V((1, 0, -.1)), 2.1, (2.4, .9), .75, const('Grey'), t=.04, camber=0)
    surface(B, V((.5, -3.2, -.5)), V((.45, 0, -1)).normalized(), .6, (1.3, .7), .5, const('Grey'), t=.05, camber=0)   # ventral fin
    B.mirror_x()
    surface(B, V((0, -2.7, .65)), V((0, -.78, 1)).normalized(), 2.75, (3.5, 1.1), 0, const('Trim'), t=.06, camber=0, cap_root=False)
    ob = B.to_object('Body', sharp=0.7)
    finish('F16', [ob], 'f16.glb')

def build_f20():
    """Light single-engine fighter with a flat shark nose (span 8.1 m with tip missiles, length 14.2 m)."""
    reset(); B = Builder()
    keys = [(7.3, .0, .04, .02, .02, 2), (6.6, .02, .34, .17, .17, 2), (5.4, .05, .5, .32, .28, 2.2), (4.1, .1, .52, .46, .42, 2.3), (2.8, .1, .55, .52, .5, 2.4),
            (1.0, .1, .56, .52, .55, 2.5), (-1.5, .12, .6, .55, .55, 2.5), (-4.0, .15, .6, .52, .5, 2.4), (-6.0, .2, .5, .48, .45, 2.2), (-6.9, .2, .45, .44, .42, 2)]
    superellipse_body(B, keys, lambda i, j, c: 'Trim' if abs(c.z - (-.12)) < .07 and c.y < 5.6 else 'Paint', seg=36, zcuts=(-.05, -.19), ycuts=(5.6,))
    can = []
    for k in range(9):
        t = k / 8; y = 4.8 - 3.0 * t
        h = .5 * math.sin(math.pi * (t ** .7)) + .02; w = .42 * math.sin(math.pi * min(1, t * 1.1 + .06)) + .02
        can.append([V((w * math.cos(a), y, .45 + h * math.sin(a))) for a in (math.pi * q / 16 for q in range(17))])
    B.loft(can, const('Glass'), cap0=False, cap1=False, closed=False)
    pilot(B, V((0, 3.4, .05)), .95)
    B.lathe([(.46, 0), (.44, -.45)], V((0, -6.85, .2)), V((0, 1, 0)), const('Metal'), seg=24, cap0=False, cap1=False)
    B.lathe([(.42, -.4), (.12, .2)], V((0, -6.85, .2)), V((0, 1, 0)), const('Dark'), seg=24, cap0=False)
    B.mark()
    ik = [(2.7, .05, .22, .34, .34, 2.6), (1.6, .05, .32, .42, .42, 2.6), (-1.5, .05, .3, .42, .42, 2.5), (-3.2, .1, .1, .25, .25, 2.2)]
    superellipse_body(B, ik, lambda i, j, c: 'Dark' if c.y > 2.6 else 'Paint', seg=20, steps=3, cx=.72)   # side intakes
    surface(B, V((.5, 3.6, -.12)), V((1, 0, 0)), .5, (4.3, 3.0), 2.0, const('Paint'), t=.035, camber=0, tip=False)   # LERX
    surface(B, V((.85, .7, -.12)), V((1, 0, -.02)), 3.2, (3.3, 1.35), .45, lambda i, j, c: 'Trim' if c.x > 3.7 else 'Paint', t=.045, camber=0, stations=[0, .3, .6, .85, 1], tip=False)
    missile(B, V((4.1, -.1, -.15)))
    surface(B, V((.5, -4.5, .0)), V((1, 0, .05)), 2.0, (1.9, .8), .7, const('Paint'), t=.04, camber=0)
    B.mirror_x()
    surface(B, V((0, -2.5, .55)), V((0, -.72, 1)).normalized(), 2.5, (3.2, 1.0), 0, const('Trim'), t=.06, camber=0, cap_root=False)
    ob = B.to_object('Body', sharp=0.7)
    finish('F20', [ob], 'f20.glb')

def build_v22():
    """Tiltrotor (11.6 m rotors, 25.8 m tip to tip, length 17.5 m). Built in hover mode: nacelles point up.
    The game turns the 'Tilt' nodes to swing them forward into cruise."""
    reset(); B = Builder()
    keys = [(8.6, -.2, .1, .1, .1, 2), (8.0, -.15, .72, .6, .7, 2.2), (7.0, 0, 1.05, .95, 1.0, 2.6), (5.5, .1, 1.2, 1.15, 1.15, 3.4), (3.0, .1, 1.25, 1.2, 1.2, 3.8),
            (-2.5, .1, 1.25, 1.2, 1.2, 3.8), (-4.8, .4, 1.1, .95, .8, 3.2), (-7.0, .9, .7, .6, .35, 2.6), (-8.9, 1.25, .3, .3, .15, 2)]
    def fus_m(i, j, c):
        if 6.0 < c.y < 8.0 and c.z > -.1: return 'Glass'
        if abs(c.z - (-.35)) < .09 and c.y < 6: return 'Trim'
        return 'Navy'
    superellipse_body(B, keys, fus_m, seg=36, zcuts=(-.44, -.26, -.1), ycuts=(6.0, 8.0))
    pilot(B, V((-.45, 6.6, -.55)), 1.0); pilot(B, V((.45, 6.6, -.55)), 1.0)
    strut(B, V((.45, 7.6, -.25)), V((.6, 9.8, -.3)), .05, 'Dark')   # refuelling probe
    B.mark()
    superellipse_body(B, [(2.6, -.85, .08, .2, .2, 2.4), (1.6, -.85, .48, .42, .35, 3), (-2.0, -.85, .48, .42, .35, 3), (-3.3, -.8, .1, .25, .2, 2.4)], const('Navy'), seg=20, steps=3, cx=1.2)   # sponson
    surface(B, V((0, 1.6, 1.55)), V((1, 0, .03)), 6.45, (2.55, 2.55), -.1, const('Navy'), t=.21, camber=.02, tip=False)   # forward-swept wing
    surface(B, V((0, -7.2, 1.3)), V((1, 0, 0)), 2.75, (1.7, 1.5), .05, const('Navy'), t=.1, camber=0, tip=False)
    surface(B, V((2.75, -6.7, .3)), V((0, -.15, 1)).normalized(), 2.4, (1.9, 1.3), 0, const('Trim'), t=.1, camber=0)   # twin fins
    B.mirror_x()
    body = B.to_object('Body', sharp=0.7)
    parts = [body]
    for side, nm in ((-1, 'L'), (1, 'R')):
        pivot = V((side * 7.1, 1.1, 1.65))
        tilt = bpy.data.objects.new('Tilt' + nm, None); bpy.context.collection.objects.link(tilt); tilt.location = pivot
        N = Builder()
        N.lathe([(.05, -2.0), (.45, -1.75), (.62, -.9), (.66, .5), (.6, 1.6), (.42, 2.15)], pivot, V((0, 0, 1)),
                lambda i, j, c: 'Trim' if i == 3 else 'Navy', seg=28, cap1=True)
        nac = N.to_object('Nacelle' + nm, origin=pivot); nac.parent = tilt; nac.location = (0, 0, 0)
        hub = pivot + V((0, 0, 2.55))
        rot = rotor('SpinRotor' + nm, hub, V((0, 0, 1)), V((1, 0, 0)), 5.79, .55, blades=3, hub_r=.36)
        rot.parent = tilt; rot.location = hub - pivot
        parts.append(tilt)
    finish('V22', parts, 'v22.glb')

if __name__ == '__main__':
    only = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    for n, f in (('trainer', build_trainer), ('biplane', build_biplane), ('jetliner', build_jetliner), ('seaplane', build_seaplane), ('helicopter', build_helicopter),
                 ('b29', build_b29), ('b2', build_b2), ('f117', build_f117), ('f16', build_f16), ('f20', build_f20), ('v22', build_v22)):
        if not only or n in only: f()
