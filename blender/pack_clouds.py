"""Turns the .pam pictures from render_clouds.cpp into assets/world/*.webp (light / 2, stored as sRGB). Usage: python blender/pack_clouds.py <folder>"""
import sys, os, glob, numpy as np
from PIL import Image
from scipy import ndimage as nd
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'world')
for f in sorted(glob.glob(sys.argv[1] + '/*.pam')):
    b = open(f, 'rb').read(); i = b.index(b'ENDHDR\n') + 7; w, h = (int(b.split(k)[1].split()[0]) for k in (b'WIDTH', b'HEIGHT'))
    a = np.frombuffer(b, '>u2', offset=i).reshape(h, w, 4).astype(np.float32) / 65535; al = a[..., 3]; rgb = a[..., :3]; n = os.path.basename(f)[:-4]
    if not n.endswith('f'): ix = nd.distance_transform_edt(al < .05, return_distances=False, return_indices=True); rgb = rgb[ix[0], ix[1]]; rgb = np.where((al < .05)[..., None], nd.gaussian_filter(rgb, (4, 4, 0)), rgb)
    s = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * np.maximum(rgb, 1e-9) ** (1 / 2.4) - .055); q = (np.dstack([s, al]) * 255 + .5).astype(np.uint8)
    im = Image.fromarray(q[..., :3], 'RGB') if n.endswith('f') else Image.fromarray(q, 'RGBA')
    im.save(f'{OUT}/{n}.webp', quality=84, alpha_quality=88, method=6, **({} if n.endswith('f') else {'exact': True})); print(n, os.path.getsize(f'{OUT}/{n}.webp') // 1024, 'KB')
