"""The far alpine range for Sim Look: a 200-degree arc of eroded peaks 3.6-6.6 km out, ahead of the pilots.
numpy grows the rock (noise whose fine detail fades on steep slopes, which carves ridges and gullies the way erosion does) and
paints rock, scree, forest and snow; Blender's Cycles then bakes the game's sun, sky light and real cast shadows into one picture.
Usage: python blender/build_mountains.py <light.hdr from make_sky.py>  -> assets/world/mountains-lit.glb + mountains-lit.webp"""
import bpy, sys, os, math, numpy as np
from mathutils import Vector as V
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'world')
SUN = V((.59 * math.cos(math.radians(38)), -.807 * math.cos(math.radians(38)), math.sin(math.radians(38))))
R0, R1, ARC, TW, TH = 3500., 6600., math.radians(200), 4096, 512
rng = np.random.default_rng(11); PERM = rng.permutation(4096); ANG = rng.uniform(0, 2 * math.pi, 4096)

def noised(x, y):
    """gradient noise with its slope (value, d/dx, d/dy)"""
    xi, yi = np.floor(x).astype(int), np.floor(y).astype(int); fx, fy = x - xi, y - yi
    g = lambda i, j: ANG[PERM[(PERM[(xi + i) & 4095] + yi + j) & 4095]]
    u, v = fx**3 * (fx * (fx * 6 - 15) + 10), fy**3 * (fy * (fy * 6 - 15) + 10); du, dv = 30 * fx**2 * (fx * (fx - 2) + 1), 30 * fy**2 * (fy * (fy - 2) + 1)
    G = [[(np.cos(a), np.sin(a)) for a in (g(i, 0), g(i, 1))] for i in (0, 1)]
    val = [[G[i][j][0] * (fx - i) + G[i][j][1] * (fy - j) for j in (0, 1)] for i in (0, 1)]
    a, b, c, d = val[0][0], val[1][0], val[0][1], val[1][1]; k = a - b - c + d
    n = a + u * (b - a) + v * (c - a) + u * v * k
    gx = G[0][0][0] + u * (G[1][0][0] - G[0][0][0]) + v * (G[0][1][0] - G[0][0][0]) + u * v * (G[0][0][0] - G[1][0][0] - G[0][1][0] + G[1][1][0]) + du * (b - a + v * k)
    gy = G[0][0][1] + u * (G[1][0][1] - G[0][0][1]) + v * (G[0][1][1] - G[0][0][1]) + u * v * (G[0][0][1] - G[1][0][1] - G[0][1][1] + G[1][1][1]) + dv * (c - a + u * k)
    return n, gx, gy

def height(x, y):
    X, Y = x / 1500 + 40, y / 1500 + 40; h = np.zeros_like(X); dx = np.zeros_like(X); dy = np.zeros_like(X); amp, fr = 1., 1.; c, s = .8, .6
    for o in range(10):
        n, gx, gy = noised(X, Y); r = 1 - np.abs(n) * 2.1; sg = -np.sign(n) * 2.1       # ridged: crests where the noise crosses zero
        dx += sg * gx * amp * .55; dy += sg * gy * amp * .55
        h += amp * r * r / (1 + .55 * (dx * dx + dy * dy)); amp *= .47; X, Y = (c * X - s * Y) * 2.03 + 3.1, (s * X + c * Y) * 2.03 + 1.7
    return h

def field(nu, nv):
    a = (np.arange(nu) / (nu - 1) - .5) * ARC; t = np.arange(nv) / (nv - 1); A, T = np.meshgrid(a, t); R = R0 + (R1 - R0) * T
    x, y = np.sin(A) * R, np.cos(A) * R                                                 # Blender: +Y is straight ahead
    big = noised(x / 2600 + 9, y / 2600 + 5)[0]; env = np.sin(np.pi * np.clip(T * .62 + .02, 0, 1)) ** 1.25
    z = env * (height(x, y) * 640 + big * 420 + 240) - 60
    return x, y, z

def main():
    x, y, z = field(TW, TH)
    # slope from the high-res field
    e = 6.; xa, ya = x, y
    dzr = np.gradient(z, axis=0) / ((R1 - R0) / (TH - 1)); R = np.hypot(x, y); dza = np.gradient(z, axis=1) / (R * ARC / (TW - 1)); slope = np.hypot(dzr, dza); ny = 1 / np.sqrt(1 + slope**2)
    n1 = noised(x / 260, y / 260)[0]; n2 = noised(x / 60, y / 60)[0]; n3 = noised(x / 18, y / 18)[0]
    mix = lambda a, b, t: a + (b - a) * t[..., None]; ss = lambda v, a, b: (lambda t: t * t * (3 - 2 * t))(np.clip((v - a) / (b - a), 0, 1))
    rock = mix(np.array([.20, .185, .17]), np.array([.36, .335, .30]), np.clip(.5 + n2 * .8 + n3 * .5 + .25 * np.sin(z / 17 + n1 * 5), 0, 1))
    scree = np.array([.33, .315, .285]); grass = mix(np.array([.095, .13, .045]), np.array([.16, .17, .07]), np.clip(.5 + n1 + n3 * .4, 0, 1)); forest = mix(np.array([.022, .042, .018]), np.array([.045, .07, .03]), np.clip(.5 + n3 * 1.3, 0, 1))
    col = mix(rock, np.broadcast_to(scree, rock.shape), ss(ny, .74, .86) * .7)
    zz = z + 90 * n1 + 35 * n2
    col = mix(col, grass, ss(zz, 620, 420) * ss(ny, .62, .78)); col = mix(col, forest, ss(zz, 430, 330) * ss(ny, .52, .66))
    snow = ss(zz + 260 * (ny - .7), 640, 800) * ss(ny, .50, .66); col = mix(col, np.broadcast_to(np.array([.86, .89, .94]), rock.shape), snow)
    bpy.ops.wm.read_factory_settings(use_empty=True); sc = bpy.context.scene
    def grid(nu, nv, name):
        gx, gy, _ = field(nu, nv); iu = np.linspace(0, TW - 1, nu).round().astype(int); iv = np.linspace(0, TH - 1, nv).round().astype(int); gz = z[np.ix_(iv, iu)]
        me = bpy.data.meshes.new(name); co = np.stack([gx, gy, gz], -1).reshape(-1, 3).astype(np.float32); i = np.arange(nu * nv).reshape(nv, nu)
        f = np.stack([i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]], -1).reshape(-1, 4)
        me.vertices.add(len(co)); me.vertices.foreach_set('co', co.ravel()); me.loops.add(f.size); me.loops.foreach_set('vertex_index', f.ravel().astype(np.int32)); me.polygons.add(len(f)); me.polygons.foreach_set('loop_start', np.arange(0, f.size, 4, dtype=np.int32))
        me.update(calc_edges=True); uv = me.uv_layers.new(name='UV'); u = (np.arange(nu * nv) % nu) / (nu - 1); v = (np.arange(nu * nv) // nu) / (nv - 1)
        uv.data.foreach_set('uv', np.stack([u[f.ravel()], v[f.ravel()]], -1).astype(np.float32).ravel()); me.polygons.foreach_set('use_smooth', np.ones(len(f), bool)); me.validate()
        if me.polygons[0].normal.z < 0: me.flip_normals()
        ob = bpy.data.objects.new(name, me); sc.collection.objects.link(ob); return ob
    hi = grid(2048, 384, 'Hi'); alb = bpy.data.images.new('alb', TW, TH, float_buffer=True); alb.colorspace_settings.name = 'Non-Color'
    alb.pixels.foreach_set(np.concatenate([col, np.ones((*col.shape[:2], 1))], 2).astype(np.float32).ravel())
    mt = bpy.data.materials.new('M'); mt.use_nodes = True; nt = mt.node_tree; hi.data.materials.append(mt)
    ti = nt.nodes.new('ShaderNodeTexImage'); ti.image = alb; df = nt.nodes.new('ShaderNodeBsdfDiffuse'); nt.links.new(ti.outputs[0], df.inputs[0]); nt.links.new(df.outputs[0], nt.nodes['Material Output'].inputs[0])
    out = bpy.data.images.new('out', TW, TH, float_buffer=True); out.colorspace_settings.name = 'Non-Color'; to = nt.nodes.new('ShaderNodeTexImage'); to.image = out; nt.nodes.active = to
    wd = bpy.data.worlds.new('W'); sc.world = wd; wd.use_nodes = True; en = wd.node_tree.nodes.new('ShaderNodeTexEnvironment'); en.image = bpy.data.images.load(sys.argv[1]); wd.node_tree.links.new(en.outputs[0], wd.node_tree.nodes['Background'].inputs[0])
    l = bpy.data.lights.new('Sun', 'SUN'); l.energy = 5; l.color = (1, .93, .80); l.angle = .01; s = bpy.data.objects.new('Sun', l); s.rotation_euler = SUN.to_track_quat('Z', 'Y').to_euler(); sc.collection.objects.link(s)
    sc.render.engine = 'CYCLES'; sc.cycles.device = 'CPU'; sc.cycles.samples = 48; sc.cycles.max_bounces = 2
    hi.select_set(True); bpy.context.view_layer.objects.active = hi; bpy.ops.object.bake(type='COMBINED', margin=2)
    a = np.empty(TW * TH * 4, np.float32); out.pixels.foreach_get(a); a = np.minimum(a.reshape(TH, TW, 4)[::-1, :, :3] / 2, 1)   # light / 2, so sunlit snow keeps its detail
    from PIL import Image; q = np.where(a <= .0031308, a * 12.92, 1.055 * np.maximum(a, 1e-9) ** (1 / 2.4) - .055)
    Image.fromarray((q * 255 + .5).astype(np.uint8)).save(os.path.join(OUT, 'mountains-lit.webp'), quality=84, method=6)
    lo = grid(640, 72, 'Mountains'); bpy.ops.object.select_all(action='DESELECT'); lo.select_set(True)
    bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, 'mountains-lit.glb'), export_format='GLB', use_selection=True, export_yup=True, export_normals=False, export_materials='NONE', export_animations=False)
    print('max height', z.max(), 'snow share', snow.mean(), [os.path.getsize(os.path.join(OUT, f)) // 1024 for f in ('mountains-lit.webp', 'mountains-lit.glb')], 'KB')
main()
