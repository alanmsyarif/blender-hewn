"""Edge contrast on the 'edge' camera : mean luminance of a 30 px band just OUTSIDE the trunk limb vs a 30 px band just
INSIDE it, from the trunk's alpha mask (explainer/concept_tree/alpha/alpha_hewn_mask.png : the trunk alone, same camera).
Reports  ratio = outside / inside  and  difference = outside - inside, for display luma (0..1, what a viewer sees) and, if an
EXR is given, for scene-linear luma.   The mask is 1920x1080 ; images are resized to it if they are not.

    python explainer/green_edge.py image.jpg [--exr image.exr] [--mask M.png] [--band 30]
"""
import json
import sys

import numpy as np
from PIL import Image

MASK = 'explainer/concept_tree/alpha/alpha_hewn_mask.png'


def _shift_or(m, kind):
    o = m.copy()
    o[1:] |= m[:-1]
    o[:-1] |= m[1:]
    o[:, 1:] |= m[:, :-1]
    o[:, :-1] |= m[:, 1:]
    if kind == 8:
        o[1:, 1:] |= m[:-1, :-1]
        o[:-1, :-1] |= m[1:, 1:]
        o[1:, :-1] |= m[:-1, 1:]
        o[:-1, 1:] |= m[1:, :-1]
    return o


def dilate(m, r):
    for i in range(r):
        m = _shift_or(m, 8 if i % 2 == 0 else 4)
    return m


def bands(mask, w=30):
    m = mask > 0
    out = dilate(m, w) & ~m
    inn = m & ~dilate(~m, w)
    return out, inn


def measure(img_path, exr_path=None, mask_path=MASK, w=30):
    mk = np.asarray(Image.open(mask_path).convert('L'))
    if mk.shape != (1080, 1920):
        mk = np.asarray(Image.fromarray(mk).resize((1920, 1080)))
    out, inn = bands(mk > 127, w)
    res = {}
    im = Image.open(img_path).convert('RGB')
    if im.size != (1920, 1080):
        im = im.resize((1920, 1080), Image.LANCZOS)
    a = np.asarray(im, np.float32) / 255.0
    lum = a @ np.array([.2126, .7152, .0722], np.float32)
    lo, li = float(lum[out].mean()), float(lum[inn].mean())
    res['display'] = dict(outside=lo, inside=li, ratio=lo / li, diff=lo - li)
    if exr_path:
        sys.path.insert(0, 'explainer')
        import green_post
        e = green_post.read_exr(exr_path)
        if e.shape[:2] != (1080, 1920):
            e = np.asarray(Image.fromarray(np.clip(e, 0, None)[..., 0]).resize((1920, 1080)))[..., None].repeat(3, -1)
        ll = e @ np.array([.2126, .7152, .0722], np.float32)
        lo, li = float(ll[out].mean()), float(ll[inn].mean())
        res['linear'] = dict(outside=lo, inside=li, ratio=lo / li, diff=lo - li)
    return res


if __name__ == '__main__':
    a = sys.argv
    exr = a[a.index('--exr') + 1] if '--exr' in a else None
    mask = a[a.index('--mask') + 1] if '--mask' in a else MASK
    print(json.dumps(measure(a[1], exr, mask), indent=1))
