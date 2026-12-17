#!/usr/bin/env python3
"""Trace the right-hand silhouette (the limb) of the post in a real render and write it as data for the opening shots.

The new-look Fix opens ON the real Hewn render (explainer/stills/hero_post_hewn.jpg), the new-look Busted ON the plain one
(explainer/stills/hero_post_plain.jpg).  A thin line follows the post's right edge, lies down and turns into the outline (Fix) or the smooth
skin (Busted) the diagram studies : a match cut, a device, NOT a registration between render and diagram.

Method : above the horizon the render's background is sky, which is clearly bluer than the stone (sky mask : B - R > 18).  For every row
the first non-sky pixel found scanning left from the sky is the silhouette ; the crossing is placed at sub-pixel precision by linear
interpolation of (B - R) between the last sky pixel and the first stone pixel.  A [1 2 1] filter removes JPEG noise (the stone's bumps, which are
6 to 10 px, are kept).

usage : python3 make_edge.py [target ...] [--sheet out.png]
        targets : hewn (default), plain, hewn_v, plain_v, all.   Each writes assets/p3/edge_<target>.js
        hewn_v / plain_v are the vertical (1080x1920) stills ; plain_v is a crop of the plain landscape still, see make_plain_v() below.
"""
import json
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
STILLS = os.path.join(HERE, '..', '..', 'stills')
IMG = os.path.join(HERE, 'assets', 'img')

# target -> (source image, output module, rows traced (all above the horizon, where the background is still sky), start x of the scan (in the sky), stop x, scan row)
TARGETS = {
    'hewn':    dict(src=os.path.join(STILLS, 'hero_post_hewn.jpg'), rel='explainer/stills/hero_post_hewn.jpg', y0=0, y1=600, step=2, x_start=1262, x_min=1100, y_scan=470, note='the Fix'),
    'plain':   dict(src=os.path.join(STILLS, 'hero_post_plain.jpg'), rel='explainer/stills/hero_post_plain.jpg', y0=0, y1=640, step=2, x_start=1262, x_min=1100, y_scan=470, note='the Busted'),
    'hewn_v':  dict(src=os.path.join(STILLS, 'short_hewn_edge_1080x1920.jpg'), rel='explainer/stills/short_hewn_edge_1080x1920.jpg', y0=0, y1=1120, step=2, x_start=800, x_min=560, y_scan=900, note='the vertical Fix'),
    'plain_v': dict(src=os.path.join(IMG, 'hero_post_plain_v.jpg'), rel='explainer/diagrams/hf2d/assets/img/hero_post_plain_v.jpg', y0=0, y1=1040, step=2, x_start=1000, x_min=500, y_scan=900, note='the vertical Busted'),
}
THR = 18.0


def make_plain_v():
    """The vertical Busted opens on a crop of the plain landscape render (there is no vertical plain render : Blender is not part of this machine, the stills
    take 1.5 h of Cycles) : a 607x1080 window on the post's right limb, scaled 1.7778x to 1080x1920 (Lanczos).  It is a dissolve-length opening under a dim
    grade, so the softness of the 1.78x scale is acceptable ; it is disclosed in the report."""
    src = Image.open(os.path.join(STILLS, 'hero_post_plain.jpg')).convert('RGB')
    x0 = 1191 - 388                                   # the post's right edge is at x ~ 1191 of the landscape still ; the window puts it at 388 of 607 (x 690 of 1080 once scaled), where the vertical Hewn still has its edge (x ~ 690)
    crop = src.crop((x0, 0, x0 + 607, 1080)).resize((1080, 1920), Image.LANCZOS)
    os.makedirs(IMG, exist_ok=True)
    crop.save(os.path.join(IMG, 'hero_post_plain_v.jpg'), quality=94)


def trace(name):
    t = TARGETS[name]
    if name == 'plain_v':
        make_plain_v()
    img = Image.open(t['src']).convert('RGB')
    im = np.asarray(img).astype(np.float64)
    h, w = im.shape[:2]
    v = im[..., 2] - im[..., 0]                      # B - R : large for sky, small or negative for sunlit stone
    xs = []
    for y in range(t['y0'], t['y1'] + 1):
        x = t['x_start']
        while x > t['x_min'] and v[y, x] > THR:
            x -= 1
        if x <= t['x_min']:
            raise SystemExit(f'{name} row {y}: no silhouette found')
        v0, v1 = v[y, x], v[y, x + 1]                # v0 <= THR (stone side), v1 > THR (sky side)
        frac = (THR - v0) / (v1 - v0) if v1 != v0 else 0.0
        xs.append(x + frac + 0.5)
    xs = np.asarray(xs)
    sm = xs.copy()
    sm[1:-1] = 0.25 * xs[:-2] + 0.5 * xs[1:-1] + 0.25 * xs[2:]
    ys = np.arange(t['y0'], t['y1'] + 1)
    idx = np.arange(0, len(ys), t['step'])
    data = {
        'src': t['rel'], 'w': w, 'h': h, 'y0': t['y0'], 'step': t['step'],
        'yScan': t['y_scan'], 'xScan': round(float(np.interp(t['y_scan'], ys, sm)), 2),
        'x': [round(float(sm[i]), 2) for i in idx],
    }
    out = os.path.join(HERE, 'assets', 'p3', f'edge_{name}.js')
    with open(out, 'w') as f:
        f.write(f'// right silhouette of the post in the real render ({t["note"]}), make_edge.py : x of the edge for rows y0, y0+step, ... ; used by the opening match cut\n')
        f.write('export default ' + json.dumps(data) + ';\n')
    print(name, 'rows', len(idx), 'x', min(data['x']), '..', max(data['x']), 'scan row', t['y_scan'], 'at x', data['xScan'], '->', os.path.relpath(out, HERE))
    return img, data, t


def sheet(img, data, t, path):
    from PIL import ImageDraw
    crop = img.copy()
    d = ImageDraw.Draw(crop)
    pts = [(data['x'][k], t['y0'] + k * t['step']) for k in range(len(data['x']))]
    d.line(pts, fill=(255, 0, 80), width=1)
    cx = int(min(data['x']))
    crop.crop((max(0, cx - 200), 0, min(img.width, cx + 200), min(img.height, 700))).resize((800, 1400), Image.LANCZOS).save(path)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    sheet_path = sys.argv[sys.argv.index('--sheet') + 1] if '--sheet' in sys.argv else None
    if sheet_path and sheet_path in args:
        args.remove(sheet_path)
    names = args or ['hewn']
    if 'all' in names:
        names = list(TARGETS)
    for n in names:
        img, data, t = trace(n)
        if sheet_path:
            sheet(img, data, t, sheet_path.replace('.png', f'_{n}.png'))


if __name__ == '__main__':
    main()
