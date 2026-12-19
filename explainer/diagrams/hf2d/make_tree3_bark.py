# builds the bark variants for tree3_puppet.html (new file; reads the concept render, writes assets/p3/bark_v*.jpg)
import numpy as np
from PIL import Image, ImageFilter
import random, math
src = Image.open('../../concept_tree/renders/edge_hewn.jpg').convert('RGB')
crop = src.crop((420, 300, 740, 940))            # 320x640 : the lit bark ridges
a = np.asarray(crop).astype(np.float32) / 255
def lift(a, g=0.68, gain=1.0):
    return np.clip(np.power(a, g) * gain, 0, 1)
def lum(a): return (a * np.array([.2126, .7152, .0722])).sum(2, keepdims=True)
def mix(a, tint, k):            # keep luminance structure, push toward a tint
    L = lum(a); return np.clip(a * (1 - k) + (L / max(L.mean(), 1e-3)) * np.array(tint) * k, 0, 1)
base = lift(a)
def sharpen(a, amt):
    im = Image.fromarray((a * 255).astype(np.uint8)).filter(ImageFilter.UnsharpMask(radius=2, percent=int(amt), threshold=2))
    return np.asarray(im).astype(np.float32) / 255
def cracks(a, n, seed, col=(0.05, 0.04, 0.035)):
    im = Image.fromarray((a * 255).astype(np.uint8)); from PIL import ImageDraw
    d = ImageDraw.Draw(im); r = random.Random(seed)
    for _ in range(n):
        x, y = r.uniform(0, 320), r.uniform(0, 640); ang = r.uniform(1.1, 2.0)
        pts = [(x, y)]
        for _ in range(r.randint(4, 9)):
            ang += r.uniform(-.5, .5); x += math.cos(ang) * r.uniform(8, 22); y += math.sin(ang) * r.uniform(8, 22); pts.append((x, y))
        d.line(pts, fill=tuple(int(c * 255) for c in col), width=r.choice([1, 1, 2]))
    return np.asarray(im).astype(np.float32) / 255
V = []
V.append(lift(a, .66, 1.0))                                                            # v0 : the bark as rendered, lifted
V.append(mix(lift(a, .7, .95), (0.62, 0.72, 0.80), .42))                              # v1 : repainted cool slate
V.append(sharpen(mix(lift(a, .68, 1.0), (1.2, 0.95, 0.62), .38), 150))                # v2 : ochre, more detail
V.append(cracks(sharpen(mix(lift(a, .7, .9), (0.68, 0.84, 0.6), .3), 200), 26, 3, (0.03, 0.03, 0.03)))   # v3 : moss, fine cracks
V.append(cracks(sharpen(mix(lift(a, .68, .95), (1.25, 0.72, 0.55), .32), 240), 60, 9, (0.03, 0.025, 0.025)))  # v4 : ember, heavy detail
for i, v in enumerate(V):
    Image.fromarray((np.clip(v, 0, 1) * 255).astype(np.uint8)).save(f'assets/p3/bark_v{i}.jpg', quality=92)
W = Image.new('RGB', (320 * 5, 640))
for i in range(5): W.paste(Image.open(f'assets/p3/bark_v{i}.jpg'), (320 * i, 0))
W.resize((800,160)).save('/tmp/claude-0/s/113507982874/scratchpad/barks.jpg')
