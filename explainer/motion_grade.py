"""Brighten rendered PNG frames (display-referred) without re-rendering.

A plain exposure lift washes out the bright mist and a flat shadow lift greys the bark, so this is a local
shadow lift: each pixel is multiplied (texture and local contrast kept) by a gain that depends on the BLURRED
luminance around it, up to +LIFT EV in dark regions, fading to 0 EV by bright mist. Optional small global --ev.
    python explainer/motion_grade.py IN_DIR OUT_DIR --lift 1.5 [--ev 0.0]
"""
import argparse, glob, os
import numpy as np
from PIL import Image, ImageFilter

def to_lin(d): return np.where(d <= 0.04045, d / 12.92, ((d + 0.055) / 1.055) ** 2.4)
def to_srgb(l): return np.where(l <= 0.0031308, l * 12.92, 1.055 * np.power(np.maximum(l, 0), 1 / 2.4) - 0.055)

def grade(img, lift=1.5, ev=0.0, radius=None, lo=0.01, hi=0.35):
    img = img.convert('RGB')
    d = np.asarray(img, np.float32) / 255.0
    l = to_lin(d)
    y = l @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    r = radius or max(4, img.width / 64)
    yb = np.asarray(Image.fromarray((np.sqrt(np.clip(y, 0, 1)) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32) / 255
    yb = yb ** 2
    t = np.clip((np.log2(np.maximum(yb, 1e-5)) - np.log2(lo)) / (np.log2(hi) - np.log2(lo)), 0, 1)
    w = 1 - t * t * (3 - 2 * t)          # 1 in dark surroundings, 0 in bright ones
    l = l * (2.0 ** (lift * w + ev))[..., None]
    knee = 0.8
    over = np.maximum(l - knee, 0)
    l = np.where(l > knee, knee + (1 - knee) * (1 - np.exp(-over / (1 - knee))), l)
    return Image.fromarray((np.clip(to_srgb(l), 0, 1) * 255 + 0.5).astype(np.uint8))

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('dst')
    ap.add_argument('--lift', type=float, default=1.5); ap.add_argument('--ev', type=float, default=0.0)
    a = ap.parse_args()
    os.makedirs(a.dst, exist_ok=True)
    for p in sorted(glob.glob(os.path.join(a.src, 'f_*.png'))):
        grade(Image.open(p), a.lift, a.ev).save(os.path.join(a.dst, os.path.basename(p)))
