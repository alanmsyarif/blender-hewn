"""Silhouette metrics of the hero shot : plain parallax and Hewn against true displacement, from alpha-only renders
(explainer/scene_post.py --mode alpha : the post alone, film transparent, ground hidden, the locked camera).

    python explainer/hero_metrics.py --dir DIR [--out hero_metrics.json]      (DIR holds alpha_plain|hewn|gt.exr)

The numbers are those of tests/pom_harness.compare() and dev/contact_test.mask_metrics() : masks are alpha > 0.5,
IoU = |a & g| / |a | g|, and the outline error is the number of mismatched pixels per outline pixel of the ground truth
(~ the mean distance, in pixels, between the two outlines). Needs numpy and OpenImageIO."""
import argparse
import json
import os

import numpy as np


def read_alpha(path):
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    spec = inp.spec()
    a = inp.read_image(0, 0, 0, spec.nchannels, 'float').reshape(spec.height, spec.width, spec.nchannels)
    inp.close()
    return a[..., 3]


def mask_metrics(a, g):
    a, g = a > 0.5, g > 0.5
    iou = (a & g).sum() / max((a | g).sum(), 1)
    inner = g[1:-1, 1:-1] & g[:-2, 1:-1] & g[2:, 1:-1] & g[1:-1, :-2] & g[1:-1, 2:]
    outline = g[1:-1, 1:-1].sum() - inner.sum()
    return float(iou), float((a ^ g).sum() / max(outline, 1)), int(outline), int((a ^ g).sum())


def limb_profile(a, rows):
    """x position (px, sub-pixel by coverage) of the right limb of a mask, per row."""
    out = []
    for r in rows:
        cols = np.nonzero(a[r] > 0.5)[0]
        out.append(float(cols.max() + 1) if len(cols) else float('nan'))
    return np.array(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--out', default=None)
    args = ap.parse_args()
    alphas = {v: read_alpha(os.path.join(args.dir, f'alpha_{v}.exr')) for v in ('plain', 'hewn', 'gt')}
    res = {'resolution': list(alphas['gt'].shape[::-1]), 'metric': 'alpha > 0.5 ; IoU ; mismatched px per ground-truth '
           'outline px (tests/pom_harness.compare, dev/contact_test.mask_metrics)'}
    rows = np.arange(2, alphas['gt'].shape[0] - 2, 4)
    gt_r = limb_profile(alphas['gt'], rows)
    for v in ('plain', 'hewn'):
        iou, edge, outline, wrong = mask_metrics(alphas[v], alphas['gt'])
        d = limb_profile(alphas[v], rows) - gt_r
        res[v] = {'iou': iou, 'outline_error_px': edge, 'gt_outline_px': outline, 'mismatched_px': wrong,
                  'right_limb_offset_px': {'mean_abs': float(np.nanmean(np.abs(d))), 'max_abs': float(np.nanmax(np.abs(d)))}}
        print(f'{v:6s}  IoU {iou:.5f}  outline error {edge:.2f} px  ({wrong} mismatched / {outline} outline px)  '
              f'right-limb offset mean {np.nanmean(np.abs(d)):.2f} max {np.nanmax(np.abs(d)):.2f} px')
    side = {}
    for v in ('plain', 'hewn', 'gt'):                   # how the masks were rendered (scene_post.py's sidecar files)
        p = os.path.join(args.dir, f'alpha_{v}.json')
        if os.path.exists(p):
            with open(p) as f:
                j = json.load(f)
            side[v] = {'samples': j['args']['samples'], 'render_seconds': round(j['render_seconds'], 1),
                       'shot': j['args']['shot'], 'blender': j.get('blender')}
    if side:
        res['alpha_renders'] = side
    if args.out:
        with open(args.out, 'w') as f:
            json.dump(res, f, indent=1)
    return res


if __name__ == '__main__':
    main()
