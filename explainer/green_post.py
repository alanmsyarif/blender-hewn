"""Camera finish for the green-forest stills : the SAME function is applied to the CG EXRs and to the reference stills
(and to the blind-test images), so the finish cannot give the CG away.

    blender-python :  python explainer/green_post.py in1.exr [in2.exr ...] --outdir DIR [--seed 1] [--tag post]
    writes DIR/<name>.jpg (AgX 'Medium High Contrast', exposure --ev, display sRGB, JPEG q92) and DIR/<name>.png (16 bit).

Steps, all in scene-linear before the view transform unless noted :
  1. lens softness     gaussian, sigma 0.55 px @1920 (a real lens + sensor MTF, not a razor-sharp CG pixel)
  2. glare / bloom     three gaussian scales (4, 16, 64 px @1920) of the part of the image above 0.9 linear, weights
                       0.10 / 0.07 / 0.05 : halos round the sun and bright haze, as a real lens scatters
  3. vignette          -0.45 EV in the corners, cos^2-shaped (a real lens, f/2.8-f/5.6)
  4. view transform    AgX + look + exposure (bpy colour management, as the scene)
  5. grain  (display)  sigma 1.1 / 255 mid-tones, x1.8 in shadows, 70 % luminance / 30 % chroma, fixed seed
No global colour grade : saturation, hue and contrast are those of the scene or of the photograph.
"""
import argparse
import os
import sys

import numpy as np
import OpenImageIO as oiio
from PIL import Image

W_REF = 1920.0


def read_exr(path):
    b = oiio.ImageBuf(path)
    s = b.spec()
    a = b.get_pixels(oiio.FLOAT).reshape(s.height, s.width, s.nchannels)
    return a[..., :3].astype(np.float32)


def write_exr(path, a):
    b = oiio.ImageBuf(oiio.ImageSpec(a.shape[1], a.shape[0], 3, oiio.FLOAT))
    b.set_pixels(oiio.ROI(), np.ascontiguousarray(a, np.float32))
    b.write(path)


def fft_gauss(a, sigma):
    if sigma <= 0.01:
        return a
    h, w = a.shape[:2]
    fy = np.fft.rfftfreq(w)[None, :]
    fx = np.fft.fftfreq(h)[:, None]
    g = np.exp(-2 * (np.pi ** 2) * (sigma ** 2) * (fx ** 2 + fy ** 2)).astype(np.float32)
    out = np.empty_like(a)
    for c in range(a.shape[2]):
        out[..., c] = np.fft.irfft2(np.fft.rfft2(a[..., c]) * g, s=(h, w))
    return out


def warp_scale(ch, s):
    """scale one channel about the image centre by factor s (bilinear) : lateral chromatic aberration"""
    h, w = ch.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xs = np.clip((xx - w / 2) / s + w / 2, 0, w - 1.001)
    ys = np.clip((yy - h / 2) / s + h / 2, 0, h - 1.001)
    x0, y0 = xs.astype(int), ys.astype(int)
    fx, fy = xs - x0, ys - y0
    return (ch[y0, x0] * (1 - fx) * (1 - fy) + ch[y0, x0 + 1] * fx * (1 - fy) + ch[y0 + 1, x0] * (1 - fx) * fy
            + ch[y0 + 1, x0 + 1] * fx * fy)


def finish_linear(a, soft=0.55, bloom=((4, 0.10), (16, 0.07), (64, 0.05)), thr=0.9, vig_ev=-0.45, ca=0.0011):
    h, w = a.shape[:2]
    k = w / W_REF
    a = np.maximum(a, 0)
    a = fft_gauss(a, soft * k)
    if ca:   # lateral chromatic aberration : red slightly magnified, blue slightly shrunk, growing to the corners
        a = a.copy()
        a[..., 0] = warp_scale(a[..., 0], 1 + ca)
        a[..., 2] = warp_scale(a[..., 2], 1 - ca)
    hi = np.maximum(a - thr, 0)
    # irregular veiling glare : the bloom source is modulated by a low-frequency random field (dust / smear on a real lens),
    # plus a faint horizontal smear ; the radial halos are therefore never perfectly round
    rg = np.random.default_rng(11)
    fld = fft_gauss(rg.normal(0, 1, (h, w, 1)).astype(np.float32), 70 * k)
    fld = fld / max(float(fld.std()), 1e-6)
    hi_m = hi * np.clip(1.0 + 0.55 * fld, 0.25, 2.0)
    bl = sum(wt * fft_gauss(hi_m, s * k) for s, wt in bloom)
    sm = np.exp(-0.5 * ((np.arange(w) - w / 2) / (140 * k)) ** 2).astype(np.float32)
    bl = bl + 0.035 * np.stack([np.convolve(c, sm / sm.sum(), 'same') for c in hi_m[..., 0].reshape(-1, w)]).reshape(h, w, 1) * np.array([1, 0.97, 0.92], np.float32)
    a = a + bl
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r2 = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (w / 2)) ** 2          # 1.0 at the mid-edge, 1.3 at the corner
    cos2 = 1.0 / (1.0 + 0.55 * r2) ** 2
    v = 2 ** (vig_ev * (1 - cos2) / (1 - 1.0 / (1 + 0.55 * 1.3) ** 2))
    return a * v[..., None]


def add_grain(img8f, seed, sigma=1.1):
    """img8f : display-referred float in 0..255, (h, w, 3)"""
    rng = np.random.default_rng(seed)
    h, w = img8f.shape[:2]
    lum = img8f.mean(-1, keepdims=True) / 255.0
    amp = sigma * (1.0 + 0.8 * (1 - np.clip(lum * 3, 0, 1)))
    n_l = rng.normal(0, 1, (h, w, 1)).astype(np.float32)
    n_c = rng.normal(0, 1, (h, w, 3)).astype(np.float32)
    # a touch of spatial correlation (film / demosaic) : 3-tap blur, renormalised
    def soft(n):
        m = n.copy()
        m[:, 1:-1] = 0.25 * n[:, :-2] + 0.5 * n[:, 1:-1] + 0.25 * n[:, 2:]
        m[1:-1] = 0.25 * m[:-2] + 0.5 * m[1:-1] + 0.25 * m[2:]
        return m / max(m.std(), 1e-6)
    n = 0.84 * soft(n_l) + 0.54 * soft(n_c)
    return img8f + amp * n


def compress_grade(d):
    """display-referred 0..255 : JPEG-ish chroma softness (chroma blurred 1.4 px, luma untouched) and slightly crushed blacks.
    Applied to renders and reference photographs alike."""
    k = d.shape[1] / W_REF
    y = d @ np.array([0.299, 0.587, 0.114], np.float32)
    cb, cr = d[..., 2] - y, d[..., 0] - y
    cb = fft_gauss(cb[..., None], 1.4 * k)[..., 0]
    cr = fft_gauss(cr[..., None], 1.4 * k)[..., 0]
    g = y - 0.114 / 0.587 * cb - 0.299 / 0.587 * cr
    out = np.stack([y + cr, g, y + cb], -1)
    out = (out - 5.0) * (255.0 / 250.0)
    return np.maximum(out, 0) ** 1.0


def view_transform(lin, ev=0.0, look='AgX - Medium High Contrast'):
    """scene-linear (h, w, 3) -> display 8 bit float 0..255 through Blender's colour management"""
    import bpy
    h, w = lin.shape[:2]
    scene = bpy.context.scene
    vs = scene.view_settings
    vs.view_transform, vs.look, vs.exposure, vs.gamma = 'AgX', look, ev, 1.0
    scene.display_settings.display_device = 'sRGB'
    img = bpy.data.images.new('vt', w, h, alpha=False, float_buffer=True)
    img.colorspace_settings.name = 'Linear Rec.709'
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = lin[::-1]
    img.pixels.foreach_set(rgba.ravel())
    out = img.save_render  # noqa
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_vt_tmp.png')
    s = scene.render.image_settings
    s.media_type = 'IMAGE'
    s.file_format, s.color_mode, s.color_depth = 'PNG', 'RGB', '16'
    img.save_render(tmp, scene=scene)
    bpy.data.images.remove(img)
    b = oiio.ImageBuf(tmp)
    sp = b.spec()
    d = b.get_pixels(oiio.FLOAT).reshape(sp.height, sp.width, sp.nchannels)[..., :3].copy()
    os.remove(tmp)
    return d * 255.0


def resize_linear(a, size):
    """area-style resize of a scene-linear image (no ringing on HDR highlights)"""
    w, h = size
    b = oiio.ImageBuf(oiio.ImageSpec(a.shape[1], a.shape[0], 3, oiio.FLOAT))
    b.set_pixels(oiio.ROI(), np.ascontiguousarray(a, np.float32))
    r = oiio.ImageBufAlgo.resize(b, filtername='blackman-harris', filterwidth=0.0, roi=oiio.ROI(0, w, 0, h, 0, 1, 0, 3))
    return r.get_pixels(oiio.FLOAT).reshape(h, w, 3).astype(np.float32)


def process(path, outdir, ev=0.0, seed=1, grain=True, tag=None, finish=True, jpg_q=92, size=None, crop=None):
    lin = read_exr(path)
    if crop:     # (x0, y0, x1, y1) in pixels of the source, taken BEFORE finish so vignette / grain belong to the crop
        lin = lin[crop[1]:crop[3], crop[0]:crop[2]]
    if size and (lin.shape[1], lin.shape[0]) != tuple(size):
        lin = resize_linear(lin, size)
    if finish:
        lin = finish_linear(lin)
    d = view_transform(lin, ev)
    if finish:
        d = compress_grade(d)
    if grain:
        d = add_grain(d, seed)
    name = tag or os.path.splitext(os.path.basename(path))[0]
    os.makedirs(outdir, exist_ok=True)
    im = Image.fromarray(np.clip(d + 0.5, 0, 255).astype(np.uint8))
    im.save(os.path.join(outdir, name + '.jpg'), quality=jpg_q, subsampling=0)
    return os.path.join(outdir, name + '.jpg')


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('inputs', nargs='+')
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--ev', type=float, default=0.0)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--no-finish', action='store_true')
    ap.add_argument('--no-grain', action='store_true')
    ap.add_argument('--size', default=None, help='WxH : resize the linear image first (blind-test kit)')
    ap.add_argument('--crop', default=None, help='x0,y0,x1,y1 of the source')
    ap.add_argument('--tag', default=None)
    a = ap.parse_args(argv)
    size = tuple(int(v) for v in a.size.lower().split('x')) if a.size else None
    crop = tuple(int(v) for v in a.crop.split(',')) if a.crop else None
    for p in a.inputs:
        print(process(p, a.outdir, a.ev, a.seed, not a.no_grain, tag=a.tag, finish=not a.no_finish, size=size, crop=crop), flush=True)


if __name__ == '__main__':
    main(sys.argv[1:])
