"""
Updraft Rally - scenery built in Blender (original designs).

Builds the Sim Look world pieces from code and saves them in assets/world/:
  tree.glb        - pine tree obstacle (detailed)      unit size: 1.25 tall, foliage radius .42, base at 0
  tree-lo.glb     - light pine for the forests         unit size: 18 tall, radius 5 (thousands are drawn)
  tower.glb       - steel lattice radio tower          unit size: 1.04 tall to the light, base 1 wide
  hill.glb        - grassy hill with a rock outcrop    unit size: radius 1, top 1.1
  keevquatch.glb  - KeevQuatch, the dancing forest giant (1 tall, faces -Z in the game)
  storm.png       - thunderstorm cell (volumetric render) + storm-flash.png lit by lightning, shown as sprites
  sky.jpg         - 360 degree sky panorama (Blender's physical sky, golden-hour sun)
  cloud1-3.png    - fluffy volumetric clouds rendered with Cycles, used as sky sprites

The game now uses only tree, tower, hill and hoop from this script. The sky, clouds, storms, forest and mountains come from
make_sky.py, render_clouds.cpp, build_forest.py and build_mountains.py.

Colours are painted into vertex colours and multiplied by ambient occlusion baked with Cycles,
so every model uses one plain material and looks shaded and solid in the game.

Run on Windows (PowerShell 7), from the repo folder:
  & "C:\\Program Files\\Blender Foundation\\Blender 4.5\\blender.exe" -b -P blender\\build_scenery.py
Or with the bpy Python module:  python blender/build_scenery.py   (add  -- tree keev  to build only some)
Axis rules as in build_planes.py: Blender +Z up, the game's forward (-Z) is Blender +Y.
"""
import bpy, bmesh, math, os, sys, random
from mathutils import Vector, Matrix, noise

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import build_planes as bp
from build_planes import Builder, const, srgb
OUT = os.path.join(HERE, '..', 'assets', 'world')
V = Vector
def T(x, y, z): return V((x, -z, y))          # game (three.js) coords -> Blender coords

# ---------------------------------------------------------------- colour helpers
PAL = {}
def col(name, hexc, jitter=.12, freq=3.0, rough=1.0):
    PAL[name] = (srgb(hexc), jitter, freq)
    bp.mat(name, srgb(hexc), 0, rough)

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bp.MATS.clear(); PAL.clear()
    base = bpy.data.materials.new('Scenery'); base.use_nodes = True
    n = base.node_tree.nodes['Principled BSDF']; n.inputs['Base Color'].default_value = (1, 1, 1, 1); n.inputs['Roughness'].default_value = .95
    bp.MATS['Scenery'] = base

def paint(ob, seed=0):
    """Material colours -> vertex colours, with soft noise so big surfaces aren't flat."""
    me = ob.data; ca = me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER')
    mw = ob.matrix_world
    for poly in me.polygons:
        name = me.materials[poly.material_index].name
        c, jit, fr = PAL.get(name, ((1, 1, 1), 0, 1))
        for li in poly.loop_indices:
            p = mw @ me.vertices[me.loops[li].vertex_index].co
            k = 1 + jit * noise.noise(p * fr + V((seed, seed * 2, 0)))
            ca.data[li].color = (c[0] * k, c[1] * k, c[2] * k, 1)

def bake(obs, dist=.25, floor=.3, samples=48, keep_mats=False):
    """Bake ambient occlusion with Cycles and multiply it into the vertex colours; then use one plain material."""
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = samples
    w = bpy.data.worlds.new('AOWorld'); sc.world = w; w.light_settings.distance = dist
    for o in obs:
        ao = o.data.color_attributes.new('AO', 'FLOAT_COLOR', 'CORNER'); o.data.color_attributes.active_color = ao
    bpy.ops.object.select_all(action='DESELECT')
    for o in obs: o.select_set(True)
    bpy.context.view_layer.objects.active = obs[0]
    bpy.ops.object.bake(type='AO', target='VERTEX_COLORS')
    for o in obs:
        me = o.data; cA, cC = me.color_attributes['AO'], me.color_attributes['Col']
        for a, c in zip(cA.data, cC.data):
            k = floor + (1 - floor) * a.color[0]
            c.color = (c.color[0] * k, c.color[1] * k, c.color[2] * k, 1)
        me.color_attributes.remove(cA)
        me.color_attributes.active_color = me.color_attributes['Col']; me.color_attributes.render_color_index = me.color_attributes.active_color_index
        keep = [m for m in me.materials if m.name.startswith('Glow')]
        if not keep and not keep_mats:
            me.materials.clear(); me.materials.append(bp.MATS['Scenery'])

def export(fname, obs):
    os.makedirs(OUT, exist_ok=True); path = os.path.join(OUT, fname)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', export_yup=True, export_apply=True, export_texcoords=False,
                              export_normals=True, export_animations=False, export_vertex_color='ACTIVE', export_all_vertex_colors=False,
                              export_materials='EXPORT', export_extras=False, use_selection=False)
    tris = sum(len(o.data.polygons) for o in obs if o.type == 'MESH')
    print(f'{fname}: {os.path.getsize(path)/1024:.0f} KB, {tris} faces')

def displace(ob, amt, freq, seed=0, up_only=False):
    for v in ob.data.vertices:
        n = noise.noise(v.co * freq + V((seed, 0, seed))) + .5 * noise.noise(v.co * freq * 2.3 + V((0, seed, 3)))
        d = v.normal * (amt * n)
        if up_only and d.z < 0: d.z *= .3
        v.co += d

# ---------------------------------------------------------------- trees
def pine(B, h, r, tiers, seg, trunk_r, droop=.35, jag=.28, rng=None, foliage=('Needle', 'Needle2')):
    rng = rng or random.Random(1)
    B.lathe([(trunk_r, 0), (trunk_r * .8, h * .3), (trunk_r * .35, h * .9)], V((0, 0, -.02 * h)), V((0, 0, 1)), const('Bark'), seg=max(5, seg // 2))
    for i in range(tiers):
        t = i / tiers
        y0 = h * (.2 + .7 * t); R = r * (1 - .82 * t) * (1 + rng.uniform(-.06, .06)); top = y0 + h * (.24 - .06 * t)
        ring_o, ring_m = [], []
        for k in range(seg):
            a = 2 * math.pi * (k + rng.uniform(-.2, .2)) / seg + i * .7
            rr = R * (1 - jag * (k % 2)) * (1 + rng.uniform(-.1, .1))
            ring_o.append(V((rr * math.cos(a), rr * math.sin(a), y0 - droop * R * .4 * (1 - (k % 2) * .5))))
            ring_m.append(V((rr * .55 * math.cos(a), rr * .55 * math.sin(a), y0 + (top - y0) * .35)))
        tip = V((0, 0, top)); m = foliage[i % 2]
        under = V((0, 0, y0 + h * .02))
        vo = [B.bm.verts.new(p) for p in ring_o]; vm = [B.bm.verts.new(p) for p in ring_m]; vt = B.bm.verts.new(tip); vu = B.bm.verts.new(under)
        for k in range(seg):
            a, b = vo[k], vo[(k + 1) % seg]; c, d = vm[(k + 1) % seg], vm[k]
            B.face([a, b, c, d], m); B.face([d, c, vt], m); B.face([b, a, vu], 'NeedleDark')

def build_tree():
    reset()
    col('Bark', 0x5a3b26, .2, 8); col('Needle', 0x24573a, .18, 6); col('Needle2', 0x2e6a45, .18, 6); col('NeedleDark', 0x173a26, .1, 4)
    B = Builder(); pine(B, 1.25, .44, 6, 14, .07, rng=random.Random(4))
    # a few cones and a branch stub for detail
    ob = B.to_object('Tree', sharp=.9); displace(ob, .012, 9, 2)
    paint(ob, 1); bake([ob], dist=.25, floor=.35); export('tree.glb', [ob])

def build_tree_lo():
    reset()
    col('Bark', 0x5a3b26, .2, .5); col('Needle', 0x2d5d32, .15, .3); col('Needle2', 0x386b3a, .15, .3); col('NeedleDark', 0x1d3d24, .1, .3)
    B = Builder(); pine(B, 18, 5.2, 3, 7, .6, droop=.3, jag=.22, rng=random.Random(9))
    ob = B.to_object('TreeLo', sharp=.9)
    paint(ob, 2); bake([ob], dist=4, floor=.45, samples=32); export('tree-lo.glb', [ob])

# ---------------------------------------------------------------- radio tower
def build_tower():
    reset()
    col('Red', 0xd23a2a, .06, 2); col('White', 0xeeeeea, .04, 2); col('Steel', 0x8d939a, .05, 2); col('Dish', 0xd9dcdf, .03, 2)
    bp.mat('GlowRed', srgb(0xff2a20), 0, .4, emit=srgb(0xff2a20))
    B = Builder()
    H, N = .98, 7
    hw = lambda y: .5 - (.5 - .07) * (y / H)
    band = lambda y: 'Red' if int(y / H * N) % 2 == 0 else 'White'
    corners = [(1, 1), (-1, 1), (-1, -1), (1, -1)]
    for i in range(N):
        y0, y1 = H * i / N, H * (i + 1) / N; m = band((y0 + y1) / 2)
        for cx, cy in corners:   # legs
            bp.strut(B, V((cx * hw(y0), cy * hw(y0), y0)), V((cx * hw(y1), cy * hw(y1), y1)), .022, m, seg=6)
        for k in range(4):      # ring and X braces on each face
            ax, ay = corners[k]; bx, by = corners[(k + 1) % 4]
            bp.strut(B, V((ax * hw(y1), ay * hw(y1), y1)), V((bx * hw(y1), by * hw(y1), y1)), .012, m, seg=5)
            bp.strut(B, V((ax * hw(y0), ay * hw(y0), y0)), V((bx * hw(y1), by * hw(y1), y1)), .008, m, seg=4)
            bp.strut(B, V((bx * hw(y0), by * hw(y0), y0)), V((ax * hw(y1), ay * hw(y1), y1)), .008, m, seg=4)
    bp.strut(B, V((0, 0, H * .85)), V((0, 0, 1.02)), .012, 'White', seg=6)      # top mast
    for y, a in ((.62, 0), (.75, 2.1)):                                        # microwave dishes
        d = V((math.cos(a), math.sin(a), 0)); c = V((0, 0, y)) + d * (hw(y) + .04)
        B.lathe([(.001, -.04), (.06, -.025), (.09, .0), (.095, .01)], c, d, const('Dish'), seg=16)
    for cx, cy in corners:  # concrete footings
        B.box(V((cx * .5, cy * .5, .01)), (.1, .1, .04), 'Steel')
    ob = B.to_object('Tower', sharp=1.0)
    L = Builder(); L.lathe([(.001, -.035), (.035, -.02), (.04, 0), (.035, .02), (.001, .035)], V((0, 0, 1.035)), V((0, 0, 1)), const('GlowRed'), seg=12)
    lt = L.to_object('Light', origin=V((0, 0, 1.035)))
    paint(ob, 3); bake([ob], dist=.08, floor=.5, samples=32); export('tower.glb', [ob, lt])

# ---------------------------------------------------------------- hill
def build_hill():
    reset()
    col('Grass', 0x6b7f45, .2, 2.5); col('Rock', 0x8a8478, .18, 6); col('Dirt', 0x6d5a40, .15, 4)
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=5, radius=1.0)
    me = bpy.data.meshes.new('Hill'); bm.to_mesh(me); bm.free()
    for m in ('Grass', 'Rock', 'Dirt'): me.materials.append(bp.MATS[m])
    ob = bpy.data.objects.new('Hill', me); bpy.context.collection.objects.link(ob)
    for v in me.vertices:   # mound shape: broad shoulders, knobbly rocky crown
        p = v.co; h = max(0, p.z)
        n = noise.noise(p * 2.2 + V((3, 1, 0))) * .14 + noise.noise(p * 6 + V((0, 4, 1))) * .05
        crown = max(0, h - .55) ** 1.5 * (.55 + 1.6 * max(0, noise.noise(p * 3.5 + V((7, 0, 0)))))
        s = 1 + n
        v.co = V((p.x * s * (1 - .1 * h), p.y * s * .85 * (1 - .1 * h), p.z * s * .78 + crown * .45))
    me.update()
    for poly in me.polygons:
        c = poly.center; steep = 1 - abs(poly.normal.z)
        if c.z > .62 + .1 * noise.noise(c * 5) or steep > .72 and c.z > .1: poly.material_index = 1
        elif steep > .55 and c.z > 0: poly.material_index = 2
    for poly in me.polygons: poly.use_smooth = True
    # a few boulders around the foot
    B = Builder(); rng = random.Random(5)
    for k in range(6):
        a = rng.uniform(0, 2 * math.pi); r = rng.uniform(.75, .95); s = rng.uniform(.06, .13)
        c = V((math.cos(a) * r, math.sin(a) * r * .85, .12 + rng.uniform(0, .15)))
        B.lathe([(.001, -s), (s * .9, -s * .6), (s, 0), (s * .8, s * .6), (.001, s * .8)], c, V((rng.uniform(-.3, .3), rng.uniform(-.3, .3), 1)), const('Rock'), seg=7)
    rocks = B.to_object('Boulders', sharp=.5); displace(rocks, .015, 12, 1)
    paint(ob, 4); paint(rocks, 5); bake([ob, rocks], dist=.3, floor=.4)
    export('hill.glb', [ob, rocks])

# ---------------------------------------------------------------- KeevQuatch
def furball(name, centre, radii, mat_name, spike=.18, detail=4, seed=0, origin=None):
    """Shaggy fur blob: an ellipsoid with clumpy, spiky displacement (fur tufts)."""
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=detail, radius=1.0)
    rng = random.Random(seed)
    for v in bm.verts:
        p = v.co.copy(); n = p.normalized()
        clump = noise.noise(p * 5 + V((seed, 0, 0)))
        tuft = (rng.random() ** 3) * spike                     # long hairs here and there
        k = 1 + .12 * clump + tuft
        v.co = V((p.x * radii[0], p.y * radii[1], p.z * radii[2])) * k + centre
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(bp.MATS[mat_name])
    for poly in me.polygons: poly.use_smooth = False
    ob = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(ob)
    if origin is not None:
        me.transform(Matrix.Translation(-origin)); ob.location = origin
    return ob

def blob(B, centre, radii, m, seg=16):
    prof = [(math.sin(math.pi * k / 8) * 1.0, -math.cos(math.pi * k / 8)) for k in range(9)]
    rings = []
    for r, z in prof:
        rings.append([centre + V((math.cos(2 * math.pi * j / seg) * max(r, 1e-3) * radii[0], math.sin(2 * math.pi * j / seg) * max(r, 1e-3) * radii[1], z * radii[2])) for j in range(seg)])
    B.loft(rings, const(m), cap0=True, cap1=True)

def part(B, name, origin, parent=None, sharp=.6):
    ob = B.to_object(name, origin=origin, sharp=sharp)
    if parent is not None: setp(ob, parent)
    return ob

def setp(ob, parent):
    bpy.context.view_layer.update()
    w = ob.matrix_world.copy(); ob.parent = parent; ob.matrix_parent_inverse = parent.matrix_world.inverted(); ob.matrix_world = w

def build_keevquatch():
    reset()
    col('Fur', 0x7a5236, .25, 14); col('FurDark', 0x4d3220, .2, 14); col('Belly', 0xa77b55, .15, 10); col('Skin', 0xd2aa82, .08, 8)
    col('Moss', 0x6a9b3c, .3, 12); col('EyeWhite', 0xfbfbf6, .01, 1); col('Pupil', 0x111111, 0, 1); col('Mouth', 0x3a1a10, .05, 1)
    col('Tongue', 0xff6f8e, .05, 4); col('Teal', 0x2ec4b6, .05, 6); col('Gold', 0xffd23f, .05, 4); col('PropRed', 0xff5a4e, .03, 2)
    col('Nail', 0xe8dcc0, .05, 6)
    root = bpy.data.objects.new('Keev', None); bpy.context.collection.objects.link(root)
    obs = []
    # legs and big feet with toes (positions match the game's dance rig)
    for sd, tag in ((-1, 'L'), (1, 'R')):
        leg = furball('Leg' + tag, T(sd * .12, .15, 0), (.085, .085, .17), 'FurDark', spike=.12, detail=3, seed=10 + sd, origin=T(sd * .12, .15, 0)); setp(leg, root); obs.append(leg)
        B = Builder(); fc = T(sd * .13, .03, -.06)
        blob(B, fc, (.12, .18, .05), 'FurDark')
        for k in range(4):   # giant toes
            blob(B, fc + V((sd * (-.06 + k * .04), .16, -.005)), (.025, .03, .025), 'Skin', seg=10)
            blob(B, fc + V((sd * (-.06 + k * .04), .185, .005)), (.014, .01, .008), 'Nail', seg=8)
        f = part(B, 'Foot' + tag, fc, root); obs.append(f)
    # body: shaggy torso, belly patch, moss on the shoulders
    body = furball('Body', T(0, .52, 0), (.27, .22, .3), 'Fur', spike=.2, detail=4, seed=1); setp(body, root); obs.append(body)
    B = Builder(); blob(B, T(0, .5, -.215), (.15, .05, .19), 'Belly', seg=20)
    for sd in (-1, 1):
        blob(B, T(sd * .18, .75, 0), (.1, .1, .05), 'Moss', seg=12)
    extra = part(B, 'BodyPatch', None, root); obs.append(extra)
    # arms: pivot at the shoulder, arm runs up the pivot's +Y (game) like the original rig
    for sd, tag in ((-1, 'L'), (1, 'R')):
        piv = T(sd * .24, .7, 0)
        arm = furball('Arm' + tag, piv + T(0, .17, 0), (.06, .06, .2), 'Fur', spike=.15, detail=3, seed=20 + sd, origin=piv); setp(arm, root); obs.append(arm)
        B = Builder(); blob(B, piv + T(0, .36, 0), (.07, .07, .07), 'FurDark', seg=12)
        for k in range(3): blob(B, piv + T(sd * (-.03 + k * .03), .42, -.02), (.018, .018, .03), 'Skin', seg=8)
        hand = part(B, 'Hand' + tag, piv, arm); obs.append(hand)
    # head (origin at neck height .92): shaggy skull, face, ears, brows, nose, googly eyes, mouth, tongue
    hp = T(0, .92, 0)
    head = bpy.data.objects.new('Head', None); head.location = hp; bpy.context.collection.objects.link(head); setp(head, root)
    skull = furball('Skull', hp, (.15, .15, .15), 'Fur', spike=.25, detail=4, seed=4); setp(skull, head); obs.append(skull)
    B = Builder()
    blob(B, hp + T(0, -.02, -.12), (.1, .05, .09), 'Skin', seg=20)                  # face
    blob(B, hp + T(0, -.025, -.17), (.03, .025, .022), 'FurDark', seg=12)           # nose
    for sd in (-1, 1):
        blob(B, hp + T(sd * .155, .0, -.02), (.025, .04, .045), 'Skin', seg=10)    # ears
        blob(B, hp + T(sd * .055, .075, -.15), (.04, .012, .012), 'FurDark', seg=8) # brows
    blob(B, hp + T(0, -.065, -.158), (.055, .02, .026), 'Mouth', seg=16)            # open mouth
    for sd in (-1, 1): blob(B, hp + T(sd * .025, -.045, -.172), (.012, .006, .01), 'EyeWhite', seg=8)  # two buck teeth
    # beanie with a gold band
    B.lathe([(.135, .0), (.138, .03), (.12, .08), (.08, .12), (.001, .135)], hp + T(0, .07, 0), V((0, 0, 1)), const('Teal'), seg=24, cap0=False)
    B.lathe([(.137, -.012), (.142, 0), (.137, .012)], hp + T(0, .07, 0), V((0, 0, 1)), const('Gold'), seg=24)
    bp.strut(B, hp + T(0, .195, 0), hp + T(0, .225, 0), .006, 'PropRed', seg=6)
    face = part(B, 'Face', None, head); obs.append(face)
    for sd, tag, r in ((-1, 'L', .04), (1, 'R', .05)):
        B = Builder(); blob(B, hp + T(sd * .05, .02, -.155), (r, r * .8, r), 'EyeWhite', seg=16)
        e = part(B, 'Eye' + tag, hp + T(sd * .05, .02, -.155), head); obs.append(e)
        B = Builder(); blob(B, hp + T(sd * .05, .02, -.2), (.02, .012, .02), 'Pupil', seg=10)
        pu = part(B, 'Pupil' + tag, hp + T(sd * .05, .02, -.2), head); obs.append(pu)
    B = Builder(); blob(B, hp + T(.01, -.09, -.17), (.025, .015, .04), 'Tongue', seg=12)
    tg = part(B, 'Tongue', hp + T(.01, -.09, -.17), head); obs.append(tg)
    B = Builder()
    for i in range(2):
        a = i * math.pi / 2; d = V((math.cos(a), math.sin(a), 0))
        B.box(hp + T(0, .22, 0), (.18 * abs(d.x) + .03 * abs(d.y), .18 * abs(d.y) + .03 * abs(d.x), .006), 'PropRed')
    pr = part(B, 'Prop', hp + T(0, .22, 0), head); obs.append(pr)
    for o in obs: paint(o, hash(o.name) % 17)
    bake([o for o in obs if o.name not in ('PupilL', 'PupilR')], dist=.05, floor=.45, samples=48)
    for o in ('PupilL', 'PupilR'):
        ob = bpy.data.objects[o]; me = ob.data
        me.materials.clear(); me.materials.append(bp.MATS['Scenery'])
    export('keevquatch.glb', obs)

# ---------------------------------------------------------------- sky and clouds
SUN_EL, SUN_AZ = 8.0, 200.0   # matches the game: 8 degrees above the horizon, azimuth 200 (ahead and to the left)

def build_sky():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 8
    w = bpy.data.worlds.new('Sky'); sc.world = w; w.use_nodes = True; nt = w.node_tree
    sky = nt.nodes.new('ShaderNodeTexSky'); sky.sky_type = 'MULTIPLE_SCATTERING'
    sky.sun_elevation = math.radians(SUN_EL); sky.sun_rotation = math.radians(0); sky.altitude = 600; sky.air_density = 1.2; sky.aerosol_density = 2.2
    sky.sun_disc = True; sky.sun_size = math.radians(2.0); sky.sun_intensity = .35
    nt.links.new(sky.outputs[0], nt.nodes['Background'].inputs[0]); nt.nodes['Background'].inputs[1].default_value = .22
    cam = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.type = 'PANO'; cam.data.panorama_type = 'EQUIRECTANGULAR'; cam.rotation_euler = (math.radians(90), 0, 0)
    sc.render.resolution_x, sc.render.resolution_y = 2048, 1024
    sc.view_settings.view_transform = 'AgX'; sc.view_settings.look = 'AgX - Medium High Contrast' if 'AgX - Medium High Contrast' in [i.identifier for i in sc.view_settings.bl_rna.properties['look'].enum_items] else 'None'
    sc.render.image_settings.file_format = 'JPEG'; sc.render.image_settings.quality = 90
    os.makedirs(OUT, exist_ok=True); sc.render.filepath = os.path.join(OUT, 'sky.jpg')
    bpy.ops.render.render(write_still=True)
    print('sky.jpg done')

def build_clouds(n=3):
    for k in range(1, n + 1):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 48
        sc.cycles.volume_bounces = 1; sc.render.film_transparent = True
        sc.render.resolution_x, sc.render.resolution_y = 512, 288
        w = bpy.data.worlds.new('W'); sc.world = w; w.use_nodes = True
        w.node_tree.nodes['Background'].inputs[0].default_value = (.55, .68, .95, 1); w.node_tree.nodes['Background'].inputs[1].default_value = 1.3
        rng = random.Random(k * 11)
        mt = bpy.data.materials.new('Cloud'); mt.use_nodes = True; nt = mt.node_tree
        nt.nodes.remove(nt.nodes['Principled BSDF'])
        vol = nt.nodes.new('ShaderNodeVolumePrincipled'); vol.inputs['Color'].default_value = (1, .97, .94, 1); vol.inputs['Anisotropy'].default_value = .3
        tex = nt.nodes.new('ShaderNodeTexNoise'); tex.inputs['Scale'].default_value = 1.6; tex.inputs['Detail'].default_value = 8; tex.inputs['Roughness'].default_value = .62
        ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].position = .32; ramp.color_ramp.elements[1].position = .72
        tc = nt.nodes.new('ShaderNodeTexCoord'); grad = nt.nodes.new('ShaderNodeTexGradient'); grad.gradient_type = 'SPHERICAL'
        nt.links.new(tc.outputs['Object'], grad.inputs['Vector'])
        soft = nt.nodes.new('ShaderNodeMath'); soft.operation = 'POWER'; soft.inputs[1].default_value = .6; nt.links.new(grad.outputs['Fac'], soft.inputs[0])
        both = nt.nodes.new('ShaderNodeMath'); both.operation = 'MULTIPLY'; nt.links.new(ramp.outputs[0], both.inputs[0]); nt.links.new(soft.outputs[0], both.inputs[1])
        mul = nt.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = 18
        nt.links.new(tex.outputs['Fac'], ramp.inputs[0]); nt.links.new(both.outputs[0], mul.inputs[0]); nt.links.new(mul.outputs[0], vol.inputs['Density'])
        nt.links.new(vol.outputs[0], nt.nodes['Material Output'].inputs['Volume'])
        for i in range(12):   # cauliflower puffs (soft-edged), bigger in the middle, flatter at the base
            x = rng.uniform(-1.7, 1.7); r = rng.uniform(.45, .95) * (1 - abs(x) * .28)
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1, location=(x, rng.uniform(-.3, .3), r * .6 + rng.uniform(0, .3)))
            o = bpy.context.object; o.scale = (r, r, r * .85); o.data.materials.append(mt)
        sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN')); sun.data.energy = 5; sun.data.color = (1, .9, .78)
        sun.rotation_euler = (math.radians(55), 0, math.radians(200)); sc.collection.objects.link(sun)
        cam = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); sc.collection.objects.link(cam); sc.camera = cam
        cam.data.type = 'ORTHO'; cam.data.ortho_scale = 5.0; cam.location = (0, -10, .9); cam.rotation_euler = (math.radians(90), 0, 0)
        sc.view_settings.view_transform = 'AgX'
        sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_mode = 'RGBA'
        sc.render.filepath = os.path.join(OUT, f'cloud{k}.png'); bpy.ops.render.render(write_still=True)
        print(f'cloud{k}.png done')

# ---------------------------------------------------------------- gold hoop
def build_hoop():
    """Gold hoop, radius 1 (the game scales it to the hoop size), faces the flight direction. Built like a real fabricated ring: eight rolled
    tube segments with bolted flange pairs and weld beads, plus a light strip each side of the inner edge ('Glow') that the game turns green or orange."""
    reset()
    col('Gold', 0xffc65a, .02, 3, rough=.2); col('Flange', 0xe0a040, .02, 3, rough=.3); col('Bolt', 0xc9ced4, .02, 3, rough=.25); col('Glow', 0xffb340, 0, 3, rough=.4)
    for n, m in (('Gold', 1), ('Flange', 1), ('Bolt', 1), ('Glow', 0)): bp.MATS[n].node_tree.nodes['Principled BSDF'].inputs['Metallic'].default_value = m
    bpy.ops.mesh.primitive_torus_add(major_radius=1, minor_radius=.09, major_segments=72, minor_segments=12, rotation=(math.pi / 2, 0, 0))
    ring = bpy.context.object; ring.name = 'Ring'; ring.data.materials.append(bp.MATS['Gold'])
    for poly in ring.data.polygons: poly.use_smooth = True
    B = Builder()
    for k in range(8):
        a = 2 * math.pi * (k + .5) / 8; c = V((math.cos(a), 0, math.sin(a))); tng = V((-math.sin(a), 0, math.cos(a)))
        for s in (-1, 1):       # flange discs with a small gap between them, and the weld bead where each meets the tube
            B.lathe([(.088, s * .005), (.131, s * .005), (.136, s * .009), (.136, s * .023), (.131, s * .027), (.102, s * .028), (.097, s * .036), (.089, s * .040)][::s], c, tng, const("Flange"), seg=16, cap0=False, cap1=False)
        for q in range(6):      # through-bolts with hex heads and nuts
            b = 2 * math.pi * q / 6; out = c * math.cos(b) + V((0, 1, 0)) * math.sin(b)
            B.lathe([(.0115, -.040), (.0115, -.027), (.005, -.026), (.005, .026), (.0115, .027), (.0115, .040)], c + out * .117, tng, const('Bolt'), seg=6)
    bands = B.to_object('Bands', sharp=.5)
    L = Builder()
    for y in (-.045, .045):     # light strips on the inner edge, one facing each way
        rings = []
        for q in range(72):
            a = 2 * math.pi * q / 72; d = V((math.cos(a), 0, math.sin(a))); f = V((0, 1, 0)) * (1 if y > 0 else -1)
            rings.append([d * r + V((0, yy, 0)) for r, yy in ((.930, y), (.914, y), (.906, y + f.y * .022), (.922, y + f.y * .030))])
        L.loft(rings + [rings[0]], const('Glow'), False, False)
    glow = L.to_object('Glow', sharp=.8)
    for n in ('Gold', 'Flange', 'Bolt', 'Glow'): PAL[n] = ((1, 1, 1), 0, PAL[n][2])   # vertex colour = shading only; the metal keeps its colour
    for k, o in enumerate((ring, bands)): paint(o, k + 1)
    bake([ring, bands], dist=.10, floor=.45, samples=48, keep_mats=True)
    export('hoop.glb', [ring, bands, glow])

# ---------------------------------------------------------------- storm cloud
def build_storm(size=448, samples=40, frames=(False, True)):
    """Realistic thunderstorm cell rendered as a true volume with Cycles, for the game to show as a camera-facing sprite.
    storm.png       - dark, flat-based cumulonimbus with a billowing top and grey rain shafts hanging underneath
    storm-flash.png - the same cloud lit from inside by lightning, with a forked bolt dropping out of the base
    Picture frame: 3.4 x 3.4 (cloud units), centred .12 below the cloud's middle (base at -.45, top about 1.4, rain to -1.6); the game scales it to the storm size."""
    for flash in frames:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = samples
        sc.cycles.volume_bounces = 1; sc.cycles.max_bounces = 4; sc.cycles.volume_step_rate = 2.0
        sc.cycles.use_denoising = True; sc.render.film_transparent = True
        sc.render.resolution_x = sc.render.resolution_y = size
        w = bpy.data.worlds.new('W'); sc.world = w; w.use_nodes = True    # dim stormy sky light, cool grey-blue
        w.node_tree.nodes['Background'].inputs[0].default_value = (.36, .42, .55, 1); w.node_tree.nodes['Background'].inputs[1].default_value = .55
        rng = random.Random(5)
        def vol_mat(name, colour, dens, scale, stretch=(1, 1, 1), base=None, fade=None, rough=.6, aniso=.2, lo=.38, hi=.7, edge=.45):
            """Principled Volume: density = noise x soft spherical falloff, cut flat at the cloud base, fading out at the bottom for rain."""
            mt = bpy.data.materials.new(name); mt.use_nodes = True; nt = mt.node_tree; L = nt.links.new
            nt.nodes.remove(nt.nodes['Principled BSDF'])
            vol = nt.nodes.new('ShaderNodeVolumePrincipled'); vol.inputs['Color'].default_value = (*colour, 1); vol.inputs['Anisotropy'].default_value = aniso
            tc = nt.nodes.new('ShaderNodeTexCoord'); geo = nt.nodes.new('ShaderNodeNewGeometry')
            mp = nt.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = stretch; L(geo.outputs['Position'], mp.inputs['Vector'])
            tex = nt.nodes.new('ShaderNodeTexNoise'); tex.inputs['Scale'].default_value = scale; tex.inputs['Detail'].default_value = 10
            tex.noise_dimensions = '4D'; tex.inputs['Roughness'].default_value = rough; tex.inputs['W'].default_value = rng.uniform(0, 50); L(mp.outputs[0], tex.inputs['Vector'])
            ramp = nt.nodes.new('ShaderNodeValToRGB'); ramp.color_ramp.elements[0].position = lo; ramp.color_ramp.elements[1].position = hi; L(tex.outputs['Fac'], ramp.inputs[0])
            grad = nt.nodes.new('ShaderNodeTexGradient'); grad.gradient_type = 'SPHERICAL'; L(tc.outputs['Object'], grad.inputs['Vector'])
            soft = nt.nodes.new('ShaderNodeMath'); soft.operation = 'POWER'; soft.inputs[1].default_value = edge; L(grad.outputs['Fac'], soft.inputs[0])
            out = nt.nodes.new('ShaderNodeMath'); out.operation = 'MULTIPLY'; L(ramp.outputs[0], out.inputs[0]); L(soft.outputs[0], out.inputs[1])
            sep = nt.nodes.new('ShaderNodeSeparateXYZ'); L(geo.outputs['Position'], sep.inputs[0])
            for rng_from in (base, fade):    # height cut-offs: (z0, z1) -> 0 below z0, 1 above z1 (or the reverse for fade)
                if not rng_from: continue
                mr = nt.nodes.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = rng_from; L(sep.outputs['Z'], mr.inputs['Value'])
                m2 = nt.nodes.new('ShaderNodeMath'); m2.operation = 'MULTIPLY'; L(out.outputs[0], m2.inputs[0]); L(mr.outputs[0], m2.inputs[1]); out = m2
            mul = nt.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; mul.inputs[1].default_value = dens; L(out.outputs[0], mul.inputs[0])
            L(mul.outputs[0], vol.inputs['Density']); L(vol.outputs[0], nt.nodes['Material Output'].inputs['Volume'])
            return mt
        # the cloud body: a wide flat-bottomed base (z=-.45) under a tall cauliflower tower that leans a little and spreads at the top
        body = vol_mat('StormBody', (.9, .91, .95), 60, 2.2, base=(-.47, -.38), lo=.42, hi=.58, edge=.3)
        puffs = [(-.95, .0, -.2, .45), (-.55, .1, -.15, .55), (-.1, -.05, -.1, .62), (.4, .05, -.15, .55), (.85, -.05, -.22, .45),
                 (-.35, .0, .25, .5), (.2, .05, .3, .55), (-.05, .0, .65, .45), (.3, -.05, .75, .38), (-.4, .05, .62, .34),
                 (.05, .0, 1.0, .33), (-.6, .0, .95, .22), (.6, .0, .98, .24), (1.2, .1, -.3, .3), (-1.25, -.1, -.3, .28)]
        for x, y, z, r in puffs:
            r *= rng.uniform(.95, 1.08)
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1, location=(x, y, z))
            o = bpy.context.object; o.scale = (r * 1.15, r, r * .95); o.data.materials.append(body)
        # rain shafts: streaky grey veils hanging from the base, thinning out towards the ground
        rain = vol_mat('Rain', (.6, .64, .72), 7, 1.4, stretch=(9, 9, .35), base=None, fade=(-1.55, -.55), rough=.5, aniso=0)
        for x, wdt in ((-.55, .45), (.25, .55), (.85, .3)):
            bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=1, depth=1, location=(x, 0, -1.0))
            o = bpy.context.object; o.scale = (wdt, .35, 1.1); o.rotation_euler = (0, math.radians(-6), 0); o.data.materials.append(rain)
        # sunlight from high behind-left, matching the game's warm sun; dim so the base stays dark
        sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN')); sun.data.energy = 4.5; sun.data.color = (1, .9, .8)
        sun.rotation_euler = (math.radians(40), 0, math.radians(200)); sc.collection.objects.link(sun)
        if flash:
            # lightning: a glow inside the cloud plus a forked bolt from the base
            for (lx, lz, e) in ((.1, -.2, 2000), (-.35, .35, 900)):
                pl = bpy.data.objects.new('Flash', bpy.data.lights.new('Flash', 'POINT')); pl.data.energy = e; pl.data.color = (.85, .9, 1)
                pl.data.shadow_soft_size = .3; pl.location = (lx, -.45, lz); sc.collection.objects.link(pl)
            bm = bpy.data.materials.new('Bolt'); bm.use_nodes = True; nt = bm.node_tree; nt.nodes.remove(nt.nodes['Principled BSDF'])
            em = nt.nodes.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (.85, .9, 1, 1); em.inputs['Strength'].default_value = 40
            nt.links.new(em.outputs[0], nt.nodes['Material Output'].inputs['Surface'])
            r2 = random.Random(9)
            def fork(p, n, step, wid):
                pts = [p]
                for i in range(n):
                    p = p + V((r2.uniform(-1.4, 1.4) * step, 0, -step * r2.uniform(.5, 1.5))); pts.append(p)
                for a, b in zip(pts, pts[1:]):
                    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=wid, depth=(b - a).length, location=(a + b) / 2)
                    c = bpy.context.object; c.rotation_mode = 'QUATERNION'; c.rotation_quaternion = (b - a).to_track_quat('Z', 'Y'); c.data.materials.append(bm)
                return pts
            main = fork(V((.12, -.4, -.4)), 14, .085, .012)
            fork(main[4], 6, .07, .007); fork(main[8], 5, .06, .006)
        cam = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); sc.collection.objects.link(cam); sc.camera = cam
        cam.data.type = 'ORTHO'; cam.data.ortho_scale = 3.4; cam.location = (0, -10, -.12 + 10 * math.tan(math.radians(6)))
        cam.rotation_euler = (math.radians(84), 0, 0)     # slightly from above, like the chase camera
        sc.view_settings.view_transform = 'AgX'
        sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_mode = 'RGBA'
        os.makedirs(OUT, exist_ok=True); fn = 'storm-flash.png' if flash else 'storm.png'
        sc.render.filepath = os.path.join(OUT, fn); bpy.ops.render.render(write_still=True)
        print(fn, 'done')

# ---------------------------------------------------------------- seamless surface textures (ground detail + water ripples)
def periodic_noise(nt, uv, scale, detail=6, rough=.55, ntype='FBM', distortion=0.0, seed=0.0):
    """4D noise wrapped round a torus, so the baked picture tiles seamlessly in both directions."""
    sep = nt.nodes.new('ShaderNodeSeparateXYZ'); nt.links.new(uv, sep.inputs[0])
    def m(op, a, b=None, v=None):
        n = nt.nodes.new('ShaderNodeMath'); n.operation = op
        nt.links.new(a, n.inputs[0]) if not isinstance(a, (int, float)) else n.inputs[0].__setattr__('default_value', a)
        if b is not None: nt.links.new(b, n.inputs[1])
        if v is not None: n.inputs[1].default_value = v
        return n.outputs[0]
    R = scale / (2 * math.pi)
    u = m('MULTIPLY', sep.outputs[0], v=2 * math.pi); w = m('MULTIPLY', sep.outputs[1], v=2 * math.pi)
    cu, su, cw, sw = m('COSINE', u), m('SINE', u), m('COSINE', w), m('SINE', w)
    comb = nt.nodes.new('ShaderNodeCombineXYZ')
    for i, sock in enumerate((cu, su, cw)): nt.links.new(m('MULTIPLY', sock, v=R), comb.inputs[i])
    nz = nt.nodes.new('ShaderNodeTexNoise'); nz.noise_dimensions = '4D'; nz.noise_type = ntype
    nt.links.new(comb.outputs[0], nz.inputs['Vector']); nt.links.new(m('ADD', m('MULTIPLY', sw, v=R), v=seed), nz.inputs['W'])
    nz.inputs['Scale'].default_value = 1.0; nz.inputs['Detail'].default_value = detail; nz.inputs['Roughness'].default_value = rough
    nz.inputs['Distortion'].default_value = distortion
    return nz.outputs['Fac']

def bake_tile(fname, build, size=512, kind='EMIT'):
    """Bake a material onto a 1x1 plane into a square image (EMIT = colour, NORMAL = tangent normal map)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene; sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 4
    bpy.ops.mesh.primitive_plane_add(size=1); ob = bpy.context.object
    mt = bpy.data.materials.new('Tile'); mt.use_nodes = True; nt = mt.node_tree; ob.data.materials.append(mt)
    uv = nt.nodes.new('ShaderNodeTexCoord').outputs['UV']
    build(nt, uv)
    img = bpy.data.images.new(fname, size, size, float_buffer=False); img.colorspace_settings.name = 'sRGB' if kind == 'EMIT' else 'Non-Color'
    tn = nt.nodes.new('ShaderNodeTexImage'); tn.image = img; nt.nodes.active = tn
    ob.select_set(True); bpy.context.view_layer.objects.active = ob
    if kind == 'NORMAL': sc.render.bake.normal_space = 'TANGENT'
    bpy.ops.object.bake(type=kind)
    os.makedirs(OUT, exist_ok=True); img.filepath_raw = os.path.join(OUT, fname); img.file_format = 'JPEG'; img.save()
    print(fname, 'done')

def build_textures():
    def ground_col(nt, uv):
        # neutral (near white) detail the game multiplies with its grass/forest/rock/snow colours: clumps, blades and pebbles
        clump = periodic_noise(nt, uv, 6, 8, .6); fine = periodic_noise(nt, uv, 48, 4, .7, seed=3)
        mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'; mix.inputs['Factor'].default_value = .6
        r1 = nt.nodes.new('ShaderNodeValToRGB'); r1.color_ramp.elements[0].color = (.62, .66, .55, 1); r1.color_ramp.elements[1].color = (1, 1, .93, 1)
        r1.color_ramp.elements[0].position = .3; r1.color_ramp.elements[1].position = .7
        r2 = nt.nodes.new('ShaderNodeValToRGB'); r2.color_ramp.elements[0].color = (.75, .75, .72, 1); r2.color_ramp.elements[0].position = .35; r2.color_ramp.elements[1].position = .65
        nt.links.new(clump, r1.inputs[0]); nt.links.new(fine, r2.inputs[0])
        nt.links.new(r1.outputs[0], mix.inputs['A']); nt.links.new(r2.outputs[0], mix.inputs['B'])
        em = nt.nodes.new('ShaderNodeEmission'); nt.links.new(mix.outputs['Result'], em.inputs[0])
        nt.links.new(em.outputs[0], nt.nodes['Material Output'].inputs[0])
    def ground_nrm(nt, uv):
        h = periodic_noise(nt, uv, 40, 6, .65, seed=3); h2 = periodic_noise(nt, uv, 8, 6, .6, 'RIDGED_MULTIFRACTAL')
        add = nt.nodes.new('ShaderNodeMath'); add.operation = 'ADD'; nt.links.new(h, add.inputs[0]); nt.links.new(h2, add.inputs[1])
        bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = .6; bump.inputs['Distance'].default_value = .02
        nt.links.new(add.outputs[0], bump.inputs['Height']); nt.links.new(bump.outputs[0], nt.nodes['Principled BSDF'].inputs['Normal'])
    def water_nrm(nt, uv):
        # wind ripples: stretched long swells plus small chop
        sw = periodic_noise(nt, uv, 5, 3, .5, distortion=.6); ch = periodic_noise(nt, uv, 22, 5, .6, seed=8)
        add = nt.nodes.new('ShaderNodeMath'); add.operation = 'MULTIPLY_ADD'; add.inputs[1].default_value = .45
        nt.links.new(ch, add.inputs[0]); nt.links.new(sw, add.inputs[2])
        bump = nt.nodes.new('ShaderNodeBump'); bump.inputs['Strength'].default_value = .5; bump.inputs['Distance'].default_value = .03
        nt.links.new(add.outputs[0], bump.inputs['Height']); nt.links.new(bump.outputs[0], nt.nodes['Principled BSDF'].inputs['Normal'])
    bake_tile('ground-detail.jpg', ground_col, 512, 'EMIT')
    bake_tile('ground-normal.jpg', ground_nrm, 512, 'NORMAL')
    bake_tile('water-normal.jpg', water_nrm, 512, 'NORMAL')

# ---------------------------------------------------------------- far mountain range
def build_mountains():
    """A ring of snowy peaks 3.6-5.6 km out that follows the player round the horizon (unit: metres)."""
    reset()
    col('MForest', 0x2f4a2a, .2, .004); col('MRock', 0x7a7266, .2, .006); col('MRockDark', 0x5b554c, .2, .006); col('MSnow', 0xf2f3f5, .05, .003)
    NA, NR, R0, R1 = 360, 30, 3600, 5600
    bm = bmesh.new(); rows = []
    for j in range(NR + 1):
        t = j / NR; r = R0 + (R1 - R0) * t; row = []
        for i in range(NA):
            a = 2 * math.pi * i / NA; x, y = math.cos(a) * r, math.sin(a) * r
            p = V((x / 1400, y / 1400, 0))
            ridge = noise.ridged_multi_fractal(p, 1.0, 2.1, 6, .9, 2.0)          # sharp crests
            base = noise.fractal(V((x / 3000, y / 3000, 5)), .8, 2.0, 4)
            env = math.sin(math.pi * min(1, t * 1.25)) ** .8                     # rise from the valley, fall away behind
            h = max(0, (ridge * 520 + base * 320 + 260) * env)
            row.append(bm.verts.new(V((x, y, h - 40))))
        rows.append(row)
    for j in range(NR):
        for i in range(NA):
            bm.faces.new((rows[j][i], rows[j][(i + 1) % NA], rows[j + 1][(i + 1) % NA], rows[j + 1][i]))
    me = bpy.data.meshes.new('Mountains'); bm.to_mesh(me); bm.free()
    for m in ('MForest', 'MRock', 'MRockDark', 'MSnow'): me.materials.append(bp.MATS[m])
    ob = bpy.data.objects.new('Mountains', me); bpy.context.collection.objects.link(ob)
    for poly in me.polygons:
        z = poly.center.z + 60 * noise.noise(poly.center / 300); steep = 1 - poly.normal.z
        poly.material_index = 3 if z > 620 - 260 * steep else 0 if z < 180 and steep < .35 else 2 if steep > .45 else 1
        poly.use_smooth = True
    paint(ob, 6); bake([ob], dist=300, floor=.5, samples=16)
    export('mountains.glb', [ob])

if __name__ == '__main__':
    only = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    for n, f in (('tree', build_tree), ('treelo', build_tree_lo), ('tower', build_tower), ('hill', build_hill),
                 ('keev', build_keevquatch), ('sky', build_sky), ('clouds', build_clouds), ('hoop', build_hoop), ('storm', build_storm), ('textures', build_textures), ('mountains', build_mountains)):
        if not only or n in only: f()
