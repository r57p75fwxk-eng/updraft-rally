"""Forest pictures for Sim Look, rendered in Blender (Cycles) from Poly Haven's CC0 scanned fir trees.

The scans have up to 5 million polygons each, far too heavy to draw by the thousand, so each tree is photographed once in the
game's own light (same sun direction, same sky) and the game draws the picture on a card that always turns to the camera.
Usage: python blender/build_forest.py <folder with fir_tree_01/1k and fir_sapling_medium/1k> <light.hdr from make_sky.py> [forest] [giant]
Writes assets/world/forest.webp (4 trees side by side) and giant-fir.webp (the tall obstacle tree). Linear light stored as sRGB.
"""
import bpy, sys, os, math, random, numpy as np
from mathutils import Vector as V
SRC, LIGHT = sys.argv[1], sys.argv[2]; WHAT = sys.argv[3:] or ['forest', 'giant']
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'world')
SUN = V((.59 * math.cos(math.radians(38)), -.807 * math.cos(math.radians(38)), math.sin(math.radians(38))))   # to the sun; same as sunDir in sim.html
PITCH = math.radians(10)     # the game looks slightly down on the forest

def scene(w, h, samples):
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = samples; sc.cycles.use_denoising = False
    sc.cycles.max_bounces = 5; sc.render.film_transparent = True; sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.image_settings.file_format = 'OPEN_EXR'; sc.render.image_settings.color_mode = 'RGBA'; sc.view_settings.view_transform = 'Raw'
    wd = bpy.data.worlds.new('W'); sc.world = wd; wd.use_nodes = True; e = wd.node_tree.nodes.new('ShaderNodeTexEnvironment'); e.image = bpy.data.images.load(LIGHT)
    wd.node_tree.links.new(e.outputs[0], wd.node_tree.nodes['Background'].inputs[0])
    l = bpy.data.lights.new('Sun', 'SUN'); l.energy = 5.0; l.color = (1, .93, .80); l.angle = math.radians(.6)
    s = bpy.data.objects.new('Sun', l); s.rotation_euler = SUN.to_track_quat('Z', 'Y').to_euler(); sc.collection.objects.link(s)
    c = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); c.data.type = 'ORTHO'; sc.collection.objects.link(c); sc.camera = c
    return sc, c

def load(name):
    before = set(bpy.data.objects); bpy.ops.import_scene.gltf(filepath=f'{SRC}/{name}/1k/{name}_1k.gltf')
    return {o.name: o for o in bpy.data.objects if o not in before and o.type == 'MESH'}

def shoot(sc, cam, h, w_px, h_px):
    """frame a tree of height h standing at the origin; the picture spans exactly the ground line to the tip"""
    H = h * math.cos(PITCH) * 1.02; sc.render.resolution_x, sc.render.resolution_y = w_px, h_px
    cam.data.sensor_fit = 'VERTICAL'; cam.data.ortho_scale = H
    d = V((0, math.cos(PITCH), -math.sin(PITCH))); cam.location = V((0, 0, h / 2)) - d * 120; cam.data.clip_end = 400; cam.rotation_euler = (math.pi / 2 - PITCH, 0, 0)
    sc.render.filepath = '/tmp/ur_tree.exr'; bpy.ops.render.render(write_still=True)
    im = bpy.data.images.load('/tmp/ur_tree.exr'); im.colorspace_settings.name = 'Non-Color'
    a = np.empty(w_px * h_px * 4, np.float32); im.pixels.foreach_get(a); bpy.data.images.remove(im)
    return a.reshape(h_px, w_px, 4)[::-1]

def save(a, fname):
    """un-premultiply, spread leaf colour into the see-through area (no dark halos), linear -> sRGB, webp"""
    from PIL import Image; from scipy import ndimage as nd
    al = a[..., 3:4].clip(0, 1); rgb = np.where(al > .02, a[..., :3] / np.maximum(al, .02), 0)
    idx = nd.distance_transform_edt(al[..., 0] < .35, return_distances=False, return_indices=True); rgb = rgb[idx[0], idx[1]]
    rgb = np.minimum(rgb, 1); s = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * np.maximum(rgb, 1e-9) ** (1 / 2.4) - .055)
    Image.fromarray((np.concatenate([s, al], 2) * 255 + .5).astype(np.uint8), 'RGBA').save(os.path.join(OUT, fname), quality=82, alpha_quality=80, method=6, exact=True)
    print(fname, a.shape, os.path.getsize(os.path.join(OUT, fname)) // 1024, 'KB')

if 'forest' in WHAT:
    cells = []
    for name, ob, rot in (('fir_sapling_medium', 'fir_sapling_medium_a_LOD0', 0), ('fir_sapling_medium', 'fir_sapling_medium_b_LOD0', 1.1), ('fir_tree_01', 'fir_tree_01_a_LOD0', 0), ('fir_tree_01', 'fir_tree_01_b_LOD0', 2.0)):
        sc, cam = scene(512, 1024, 96); obs = load(name)
        for k, o in obs.items(): o.hide_render = k != ob
        o = obs[ob]; o.location = (0, 0, 0); o.rotation_mode = 'XYZ'; o.rotation_euler.z = rot; bpy.context.view_layer.update()
        h = max(v[2] for v in o.bound_box); cells.append(shoot(sc, cam, h, 512, 1024)); print(ob, 'height', round(h, 2))
    save(np.concatenate(cells, 1), 'forest.webp')

if 'giant' in WHAT:
    # an old-growth fir 48 m tall and 10 m wide (as wide as the obstacle tree's hitbox), grown from many copies of the scanned young fir
    sc, cam = scene(512, 2048, 80); obs = load('fir_sapling_medium'); rng = random.Random(9); HT = 48.0
    for o in obs.values(): o.hide_render = True
    bark = obs['fir_sapling_medium_a_LOD0'].data.materials[0]; src = [o.data for o in obs.values()]
    bpy.ops.mesh.primitive_cone_add(vertices=24, radius1=.62, radius2=.04, depth=HT - 3, location=(0, 0, (HT - 3) / 2)); bpy.context.object.data.materials.append(bark)
    z = 5.0
    while z < HT - 6:
        t = z / HT; s = max(.55, (2.05 - 1.55 * t)) * rng.uniform(.75, 1.12); zs = min(.62, .5 / s + .28)     # squashed crowns, so each whorl of branches shows
        o = bpy.data.objects.new('b', rng.choice(src)); sc.collection.objects.link(o); o.scale = (s, s, zs); o.rotation_euler = (rng.uniform(-.05, .05), rng.uniform(-.05, .05), rng.uniform(0, 6.28))
        o.location = (rng.uniform(-.2, .2), rng.uniform(-.2, .2), min(z, HT - 8.8 * zs)); z += 1.75 * rng.uniform(.8, 1.25)
    o = bpy.data.objects.new('tip', obs['fir_sapling_medium_a_LOD0'].data); sc.collection.objects.link(o); o.scale = (.6, .6, .9); o.location = (0, 0, HT - 8.83 * .9)
    save(shoot(sc, cam, HT, 512, 2048), 'giant-fir.webp')
