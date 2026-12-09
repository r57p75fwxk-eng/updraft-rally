"""Render a preview picture of each plane .glb (Cycles). Output: assets/planes/<name>.png"""
import bpy, math, os, sys
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, '..', 'assets', 'planes')
views = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []

def render(name, az=35, el=22, out=None, w=480, h=300, clear=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=os.path.join(DIR, name + '.glb'))
    obs = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    pts = [o.matrix_world @ Vector(c) for o in obs for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    cen, size = (lo + hi) / 2, (hi - lo).length
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'; sc.cycles.samples = 48; sc.cycles.device = 'CPU'
    sc.render.resolution_x, sc.render.resolution_y = w, h; sc.render.film_transparent = clear
    sc.view_settings.view_transform = 'AgX'
    world = bpy.data.worlds.new('W'); sc.world = world; world.use_nodes = True
    bg = world.node_tree.nodes['Background']; bg.inputs[0].default_value = (.55, .7, .95, 1); bg.inputs[1].default_value = .9
    sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN')); sun.data.energy = 4; sun.rotation_euler = (math.radians(40), 0, math.radians(30)); sc.collection.objects.link(sun)
    cam = bpy.data.objects.new('Cam', bpy.data.cameras.new('Cam')); sc.collection.objects.link(cam); sc.camera = cam
    cam.data.lens = 50
    sc.render.image_settings.color_mode = 'RGBA'
    a, e = math.radians(az), math.radians(el)
    d = size * 1.05
    cam.location = cen + Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e))) * d
    cam.rotation_euler = (cen - cam.location).to_track_quat('-Z', 'Y').to_euler()
    sc.render.filepath = out or os.path.join(DIR, name + '.png')
    bpy.ops.render.render(write_still=True)

for n in (os.environ.get('PLANES') or 'trainer biplane jetliner seaplane helicopter b29 b2 f117 f16 f20 v22').split():
    if views:
        for i, v in enumerate(views):
            az, el = map(float, v.split(','))
            render(n, az, el, out=os.path.join(os.environ.get('PREV_DIR', DIR), f'_prev_{n}_{i}.png'), w=640, h=400, clear=False)
    else:
        render(n)
