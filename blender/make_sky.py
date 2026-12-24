"""Sky for Sim Look: turns the CC0 Poly Haven panorama "Kloofendal 48d Partly Cloudy (Pure Sky)" into the game's sky.
Usage: python blender/make_sky.py <kloofendal_48d_partly_cloudy_puresky_2k.hdr> [light.hdr]      (needs numpy + opencv-python)
Writes assets/world/sky-day.webp: linear light / 4, stored as sRGB, 4096x2048, rolled so the game's forward direction (-Z) looks at
the big cumulus field with the sun behind the right shoulder. The sun itself is clipped; the game adds it back as a real light."""
import sys, os, cv2, numpy as np
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'assets', 'world')
FWD = 400                                    # picture column (of 2048) that ends up straight ahead
h = cv2.imread(sys.argv[1], -1)[:, :, ::-1].astype(np.float32)
h = np.roll(h, 512 - FWD, axis=1) * np.array([.90, 1.02, 1.03], np.float32)   # a touch less violet
H, W = h.shape[:2]
# below the horizon: hazy valley light, so the undersides of the aircraft pick up a natural green-grey bounce
el = 90 - (np.arange(H) + .5) / H * 180
hor = h[int(H * .485):int(H * .497)].mean((0, 1)); ground = np.array([.20, .235, .12], np.float32)
for y in range(H):
    if el[y] < 1.0:
        t = np.clip((1.0 - el[y]) / 3, 0, 1); g = np.clip(-el[y] / 14, 0, 1)
        h[y] = h[y] * (1 - t) + (hor * (1 - g) + ground * g) * t
h = np.minimum(h, 4.0)
if len(sys.argv) > 2: cv2.imwrite(sys.argv[2], cv2.resize(h, (1024, 512), interpolation=cv2.INTER_AREA)[:, :, ::-1])   # small HDR copy that lights the Blender tree renders
big = cv2.resize(np.concatenate([h[:, -8:], h, h[:, :8]], 1), ((W + 16) * 2, H * 2), interpolation=cv2.INTER_CUBIC)[:, 16:-16]
big = np.clip(big + .8 * (big - cv2.GaussianBlur(big, (0, 0), 1.6)), 0, 4)      # crisp cloud edges after the 2x enlargement
l = big / 4; s = np.where(l <= .0031308, l * 12.92, 1.055 * np.maximum(l, 1e-9) ** (1 / 2.4) - .055)
s = s * 255 + np.random.default_rng(1).uniform(-.5, .5, s.shape)               # dither against banding
cv2.imwrite(os.path.join(OUT, 'sky-day.webp'), np.clip(s + .5, 0, 255).astype(np.uint8)[:, :, ::-1], [cv2.IMWRITE_WEBP_QUALITY, 95])
print('horizon colour (linear)', hor)
