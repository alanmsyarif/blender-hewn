"""Image statistics for the render-vs-real comparison (display-referred JPG/PNG, i.e. what a viewer sees).

    python explainer/green_stats.py render.jpg ref1.jpg ref2.jpg [--json out.json --round R1]

lum_p5/p50/p95 : percentiles of Rec.709 luma of the display sRGB (0..1)
chroma         : mean CIELAB C* (D65) of pixels with L* > 8
green_frac     : fraction of pixels that read as green (HSV hue 70-170 deg, S > 0.18, V > 0.08)
local_contrast : mean over 16x16 blocks of the luma standard deviation (texture / clutter at the pixel scale)
haze_ratio     : p95 / p50 of the luma (how much brighter the haze / sky is than the typical pixel)
"""
import json
import sys

import numpy as np
from PIL import Image


def srgb_to_lin(a):
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)


def stats(path, size=(960, 540)):
    im = Image.open(path).convert('RGB')
    if im.size != size:
        im = im.resize(size, Image.LANCZOS)
    a = np.asarray(im, np.float32) / 255.0
    luma = a @ np.array([.2126, .7152, .0722], np.float32)
    lin = srgb_to_lin(a)
    X = lin @ np.array([[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]]).T
    Xn = X / np.array([.9505, 1.0, 1.089])
    f = np.where(Xn > 0.008856, np.cbrt(Xn), 7.787 * Xn + 16 / 116)
    L = 116 * f[..., 1] - 16
    A, B = 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])
    C = np.hypot(A, B)
    hsv = np.asarray(im.convert('HSV'), np.float32) / 255.0
    h, s, v = hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]
    green = (h > 70) & (h < 170) & (s > 0.18) & (v > 0.08)
    hh, ww = luma.shape
    bl = luma[:hh // 16 * 16, :ww // 16 * 16].reshape(hh // 16, 16, ww // 16, 16)
    lc = float(bl.std(axis=(1, 3)).mean())
    p5, p50, p95 = np.percentile(luma, [5, 50, 95])
    return dict(lum_p5=float(p5), lum_p50=float(p50), lum_p95=float(p95), chroma=float(C[L > 8].mean()),
                green_frac=float(green.mean()), local_contrast=lc, haze_ratio=float(p95 / max(p50, 1e-3)),
                mean_rgb=[float(x) for x in a.reshape(-1, 3).mean(0)])


def table(paths):
    rows = [(p.split('/')[-1], stats(p)) for p in paths]
    hdr = ['image', 'p5', 'p50', 'p95', 'chroma', 'green', 'loc.con', 'haze']
    lines = ['| ' + ' | '.join(hdr) + ' |', '|' + '---|' * len(hdr)]
    for n, s in rows:
        lines.append(f"| {n} | {s['lum_p5']:.3f} | {s['lum_p50']:.3f} | {s['lum_p95']:.3f} | {s['chroma']:.1f} | {s['green_frac']:.2f} | "
                     f"{s['local_contrast']:.3f} | {s['haze_ratio']:.2f} |")
    return '\n'.join(lines), dict(rows)


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    js = None
    if '--json' in sys.argv:
        js = sys.argv[sys.argv.index('--json') + 1]
        args = [a for a in args if a != js]
    rd = None
    if '--round' in sys.argv:
        rd = sys.argv[sys.argv.index('--round') + 1]
        args = [a for a in args if a != rd]
    t, d = table(args)
    print(t)
    if js:
        try:
            cur = json.load(open(js))
        except Exception:
            cur = {}
        cur.setdefault('rounds', {})[rd or 'x'] = d
        json.dump(cur, open(js, 'w'), indent=1)
