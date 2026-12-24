"""Ground photo textures for Sim Look from Poly Haven CC0 scans. Usage: python blender/make_ground.py <folder of 1k scans>"""
import sys, os
from PIL import Image, ImageEnhance
S = sys.argv[1]; OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'world')
SETS = {'meadow': 'rocky_terrain_02', 'wild': 'aerial_grass_rock', 'cliff': 'aerial_rocks_02', 'rock': 'rock_boulder_dry', 'floor': 'sparse_grass'}
for k, n in SETS.items():
    im = Image.open(f'{S}/{n}/1k/{n}_diff_1k.jpg').convert('RGB'); sz = 512 if k == 'floor' else 1024
    if k == 'wild': im = ImageEnhance.Color(im).enhance(.72)
    im.resize((sz, sz), Image.LANCZOS).save(f'{OUT}/ground-{k}.webp', quality=80, method=6)
    if k in ('meadow', 'cliff', 'rock'):
        Image.open(f'{S}/{n}/1k/{n}_nor_gl_1k.jpg').convert('RGB').resize((1024, 1024) if k == 'cliff' else (512, 512), Image.LANCZOS).save(f'{OUT}/ground-{k}-n.webp', quality=82, method=6)
