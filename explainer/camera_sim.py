"""Realistic camera simulation for rendered PNG sequences (display-referred), applied after motion_grade.

Per frame, in this order:
  1. upscale to the delivery size (1280x720 renders -> 1920x1080), Lanczos
  2. handheld operator : smooth multi-frequency translation + roll + a tiny zoom drift (a person holding a camera
     on a shoulder rig: 0.2-1.5 Hz sway, a little 4-7 Hz tremor), cropped 4 % so the borders never show.
     The shake is a smooth function of time, so it is continuous across the cut points of the same shot.
  3. motion blur from that shake (180 degree shutter): 5 sub-positions across half a frame, averaged
  4. lens: softness, lateral chromatic aberration, irregular veiling glare, vignette (green_post.finish_linear,
     the same lens as the stills), in linear light
  5. auto-exposure breathing (+-0.03 EV, slow) and focus breathing (blur sigma 0.4-0.8 px, slow)
  6. sensor: temporal grain (new pattern every frame, stronger in shadows) and compression-like chroma softness
    python explainer/camera_sim.py IN_DIR OUT_DIR --fps 24 [--shake 1.0] [--seed 3] [--size 1920x1080]
"""
import argparse, glob, math, os, sys
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from green_post import finish_linear, add_grain, compress_grade, fft_gauss  # noqa: E402


def to_lin(d): return np.where(d <= 0.04045, d / 12.92, ((d + 0.055) / 1.055) ** 2.4)
def to_srgb(l): return np.where(l <= 0.0031308, l * 12.92, 1.055 * np.power(np.maximum(l, 0), 1 / 2.4) - 0.055)


class Handheld:
    """sum of sines with random phases: smooth, non-repeating, deterministic per seed"""
    def __init__(self, seed, amp_px=7.0, roll_deg=0.18):
        r = np.random.default_rng(seed)
        self.terms = []
        for axis, amp in (('x', amp_px), ('y', amp_px * 0.75), ('r', roll_deg), ('z', 0.004)):
            for f, w in ((0.23, 1.0), (0.41, 0.7), (0.87, 0.45), (1.43, 0.25), (5.3, 0.05), (6.7, 0.04)):
                f2 = f * r.uniform(0.85, 1.15)
                self.terms.append((axis, amp * w / 1.6, f2, r.uniform(0, 2 * math.pi)))

    def at(self, t):
        o = dict(x=0.0, y=0.0, r=0.0, z=0.0)
        for axis, a, f, ph in self.terms:
            o[axis] += a * math.sin(2 * math.pi * f * t + ph)
        return o


def place(img, o, size, crop=1.04):
    """translate (px at delivery size), roll (deg), zoom about the centre; returns delivery-size PIL image"""
    W, H = size
    s = crop * (1 + o['z'])
    a = math.radians(o['r'])
    ca, sa = math.cos(a) / s, math.sin(a) / s
    sx, sy = img.width / W, img.height / H
    # inverse affine: output (u,v) -> input
    cx, cy = W / 2 + o['x'], H / 2 + o['y']
    A = ca * sx; B = sa * sx; D = -sa * sy; E = ca * sy
    C = img.width / 2 - A * cx - B * cy
    F = img.height / 2 - D * cx - E * cy
    return img.transform((W, H), Image.AFFINE, (A, B, C, D, E, F), resample=Image.BICUBIC)


def process(paths, outdir, fps=24, shake=1.0, seed=3, size=(1920, 1080), t0=0.0, sub=5, lens=True, grain=1.3):
    """lens=False for sources that already carry the lens finish (the graded stills): shake, blur, breathing, grain only"""
    os.makedirs(outdir, exist_ok=True)
    hh = Handheld(seed, 7.0 * shake, 0.18 * shake)
    br = np.random.default_rng(seed + 100).uniform(0, 2 * math.pi, 4)
    for i, p in enumerate(paths):
        t = t0 + i / fps
        src = Image.open(p).convert('RGB')
        src = src.resize(size, Image.LANCZOS) if src.size != size else src
        acc = None
        for k in range(sub):                       # 180 degree shutter
            tk = t + (k / (sub - 1) - 0.5) * 0.5 / fps
            fr = np.asarray(place(src, hh.at(tk), size), np.float32)
            acc = fr if acc is None else acc + fr
        lin = to_lin(acc / sub / 255.0)
        ev = 0.03 * math.sin(2 * math.pi * 0.11 * t + br[0]) + 0.015 * math.sin(2 * math.pi * 0.37 * t + br[1])
        lin = lin * 2 ** ev
        foc = 0.6 + 0.2 * math.sin(2 * math.pi * 0.17 * t + br[2])
        if lens:
            lin = finish_linear(lin, soft=foc, thr=0.85, vig_ev=-0.45, ca=0.0011)
        d = np.clip(to_srgb(np.clip(lin, 0, None) / (1 + 0.15 * np.maximum(lin - 0.9, 0))), 0, 1) * 255.0
        if lens:
            d = compress_grade(d)
        d = add_grain(d, seed * 100000 + i, sigma=grain)
        Image.fromarray(np.clip(d + 0.5, 0, 255).astype(np.uint8)).save(os.path.join(outdir, os.path.basename(p)))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('src'); ap.add_argument('dst')
    ap.add_argument('--fps', type=float, default=24); ap.add_argument('--shake', type=float, default=1.0)
    ap.add_argument('--seed', type=int, default=3); ap.add_argument('--size', default='1920x1080')
    a = ap.parse_args()
    process(sorted(glob.glob(os.path.join(a.src, 'f_*.png'))), a.dst, a.fps, a.shake, a.seed,
            tuple(int(v) for v in a.size.split('x')))
