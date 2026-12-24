"""Dragon hide: a seamless tile of overlapping scales. Usage: python blender/make_scales.py
Writes assets/world/scales.webp (shading) and scales-n.webp (surface relief)."""
import os, numpy as np
from PIL import Image
from scipy import ndimage as nd
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'world'); S, N = 512, 8     # N scales across the tile
v, u = np.mgrid[0:S, 0:S] / S * N; rng = np.random.default_rng(2); tone = rng.random((N * 2, N))
H = np.zeros((S, S)); C = np.zeros((S, S)); R = v * 2                                          # rows are half a scale apart, each shifted by half
for k in range(3, -1, -1):              # nearest rows are laid over the ones behind them, like roof tiles
    r = np.floor(R) + k - 1; x = u - .5 * np.mod(r, 2); cx = np.floor(x); a = x - cx - .5; b = (r + 1.2 - R) / 2.0         # a = across, b = distance back from the tip
    edge = b - .95 * (np.abs(a) * 1.9) ** 2.4 * .55; on = (edge > 0) & (np.abs(a) < .53) & (b < 1.4)
    h = 1.0 - .75 * b + .22 * np.exp(-(a / .10) ** 2) * np.clip(1 - b, 0, 1) + .25 * np.clip(edge / .06, 0, 1) - .5 * a * a
    t = tone[np.mod(r, N * 2).astype(int), np.mod(cx, N).astype(int)]; c = (.62 + .38 * np.clip(edge / .16, 0, 1)) * (.86 + .28 * t) * (1 - .35 * np.clip(b - .35, 0, 1)); H = np.where(on, h, H); C = np.where(on, c, C)
H = nd.gaussian_filter(H, .9, mode='wrap'); C = nd.gaussian_filter(np.where(C > 0, C, .5), .7, mode='wrap')
gx = (np.roll(H, -1, 1) - np.roll(H, 1, 1)) * 5; gy = (np.roll(H, -1, 0) - np.roll(H, 1, 0)) * 5; n = np.dstack([-gx, -gy, np.ones_like(gx)]); n /= np.linalg.norm(n, axis=2, keepdims=True)
Image.fromarray((np.clip(C[::-1], 0, 1) * 255).astype(np.uint8)).convert('RGB').save(f'{OUT}/scales.webp', quality=82); Image.fromarray(((n[::-1] * .5 + .5) * 255).astype(np.uint8)).save(f'{OUT}/scales-n.webp', quality=88)
