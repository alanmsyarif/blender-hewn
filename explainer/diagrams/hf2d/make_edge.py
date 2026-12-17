#!/usr/bin/env python3
"""Trace the right-hand silhouette (the limb) of the post in a real render and write it as data for the 'Fix' opening shot.

The opening of the new-look Fix starts ON the real render (explainer/stills/hero_post_hewn.jpg). A thin line follows the post's right edge,
lies down and turns into the outline the diagram studies : a match cut, a device, NOT a registration between render and diagram.

Method : above the horizon the render's background is sky, which is clearly bluer than the stone (sky mask : B - R > 18).  For every row
the first non-sky pixel found scanning left from the sky is the silhouette ; the crossing is placed at sub-pixel precision by linear
interpolation of (B - R) between the last sky pixel and the first stone pixel.  A [1 2 1] filter removes JPEG noise (the stone's bumps, which are
6 to 10 px, are kept).

usage : python3 make_edge.py   ->   assets/p3/edge_hewn.js
"""
import json
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, '..', '..', 'stills', 'hero_post_hewn.jpg')
OUT = os.path.join(HERE, 'assets', 'p3', 'edge_hewn.js')

Y0, Y1, STEP = 0, 600, 2           # rows traced (all above the horizon, y ~ 650, where the background is still sky)
X_START, X_MIN, THR = 1262, 1100, 18.0
Y_SCAN = 470                       # the row the scan line (the beam, in the diagram) runs along


def main():
    im = np.asarray(Image.open(SRC).convert('RGB')).astype(np.float64)
    v = im[..., 2] - im[..., 0]                      # B - R : large for sky, small or negative for sunlit stone
    xs = []
    for y in range(Y0, Y1 + 1):
        x = X_START
        while x > X_MIN and v[y, x] > THR:
            x -= 1
        if x <= X_MIN:
            raise SystemExit(f'row {y}: no silhouette found')
        v0, v1 = v[y, x], v[y, x + 1]                # v0 <= THR (stone side), v1 > THR (sky side)
        frac = (THR - v0) / (v1 - v0) if v1 != v0 else 0.0
        xs.append(x + frac + 0.5)
    xs = np.asarray(xs)
    sm = xs.copy()
    sm[1:-1] = 0.25 * xs[:-2] + 0.5 * xs[1:-1] + 0.25 * xs[2:]
    ys = np.arange(Y0, Y1 + 1)
    idx = np.arange(0, len(ys), STEP)
    data = {
        'src': 'explainer/stills/hero_post_hewn.jpg', 'w': 1920, 'h': 1080, 'y0': Y0, 'step': STEP,
        'yScan': Y_SCAN, 'xScan': round(float(np.interp(Y_SCAN, ys, sm)), 2),
        'x': [round(float(sm[i]), 2) for i in idx],
    }
    with open(OUT, 'w') as f:
        f.write('// right silhouette of the post in the real render (make_edge.py) : x of the edge for rows y0, y0+step, ... ; used by the opening match cut of the new-look Fix\n')
        f.write('export default ' + json.dumps(data) + ';\n')
    print('rows', len(idx), 'x range', data['x'][0], '..', min(data['x']), max(data['x']), 'scan row', Y_SCAN, 'at x', data['xScan'])
    # a contact sheet for a quick visual check (not part of the deliverables)
    if len(sys.argv) > 1:
        from PIL import ImageDraw
        crop = Image.open(SRC).convert('RGB')
        d = ImageDraw.Draw(crop)
        pts = [(data['x'][k], Y0 + k * STEP) for k in range(len(data['x']))]
        d.line(pts, fill=(255, 0, 80), width=1)
        crop.crop((1000, 0, 1400, 700)).resize((800, 1400), Image.LANCZOS).save(sys.argv[1])


if __name__ == '__main__':
    main()
