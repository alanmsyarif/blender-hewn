"""Silhouette metrics of the tree's close edge shot : plain parallax and Hewn against true displacement, from the alpha
renders of explainer/scene_tree.py --mode alpha (trunk alone, film transparent, the locked 'edge' camera).

    python explainer/tree_metrics.py --dir DIR [--out metrics.json]      (DIR holds alpha_plain|hewn|gt.exr)

Same numbers as explainer/hero_metrics.py (whose functions are reused) : masks are alpha > 0.5, IoU = |a & g| / |a | g|,
outline error = mismatched pixels per outline pixel of the ground truth (~ the mean distance in px between the two
outlines). Added : the limb's roughness, i.e. the RMS (px) of the limb's deviation from its own straight-line fit, per
version : what plain parallax lacks (a smooth tube outline has ~0) and what the true displacement has.
The 'limb' is the trunk's free edge : per row, the last mask pixel before the fog (the trunk is on the left of the
frame), for the rows where the edge is inside the frame."""
import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hero_metrics import mask_metrics, read_alpha  # noqa: E402


def limb_x(mask):
    """x (px, right edge of the last trunk pixel) per row, NaN where the row has no free edge inside the frame."""
    h, w = mask.shape
    out = np.full(h, np.nan)
    for r in range(h):
        cols = np.nonzero(mask[r])[0]
        if len(cols) and cols.max() < w - 2:
            out[r] = cols.max() + 1.0
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--out', default=None)
    args = ap.parse_args()
    alphas = {v: read_alpha(os.path.join(args.dir, f'alpha_{v}.exr')) for v in ('plain', 'hewn', 'gt')}
    masks = {v: a > 0.5 for v, a in alphas.items()}
    h, w = masks['gt'].shape
    res = {'resolution': [w, h], 'metric': 'alpha > 0.5 ; IoU ; mismatched px per ground-truth outline px '
           '(explainer/hero_metrics.mask_metrics = tests/pom_harness.compare)'}
    lg = limb_x(masks['gt'])
    ok = ~np.isnan(lg)
    rows = np.nonzero(ok)[0]
    coef = np.polyfit(rows, lg[ok], 1)
    for v in ('plain', 'hewn', 'gt'):
        lx = limb_x(masks[v])
        both = ok & ~np.isnan(lx)
        fit = np.polyfit(rows, lx[ok], 1) if v != 'gt' else coef
        ent = {'limb_rows': int(both.sum()),
               'limb_roughness_rms_px': float(np.sqrt(np.nanmean((lx[both] - np.polyval(np.polyfit(np.nonzero(both)[0], lx[both], 1),
                                                                                         np.nonzero(both)[0])) ** 2)))}
        if v != 'gt':
            iou, edge, outline, wrong = mask_metrics(alphas[v], alphas['gt'])
            d = lx[both] - lg[both]
            ent.update({'iou': iou, 'outline_error_px': edge, 'gt_outline_px': outline, 'mismatched_px': wrong,
                        'limb_offset_vs_gt_px': {'mean_abs': float(np.mean(np.abs(d))), 'max_abs': float(np.max(np.abs(d))),
                                                 'mean_signed': float(np.mean(d))}})
            print(f'{v:6s} IoU {iou:.5f}  outline error {edge:.2f} px ({wrong} mismatched / {outline} outline px)  '
                  f'limb offset mean|.| {np.mean(np.abs(d)):.2f} max {np.max(np.abs(d)):.2f} px  '
                  f'limb roughness {ent["limb_roughness_rms_px"]:.2f} px')
        else:
            print(f'gt     limb roughness {ent["limb_roughness_rms_px"]:.2f} px over {ent["limb_rows"]} rows')
        res[v] = ent
    side = {}
    for v in ('plain', 'hewn', 'gt'):
        p = os.path.join(args.dir, f'alpha_{v}.json')
        if os.path.exists(p):
            with open(p) as f:
                j = json.load(f)
            side[v] = {'samples': j['args']['samples'], 'render_seconds': round(j['render_seconds'], 1),
                       'trunk_quads': j.get('trunk_quads'), 'blender': j.get('blender')}
    if side:
        res['alpha_renders'] = side
    if args.out:
        with open(args.out, 'w') as f:
            json.dump(res, f, indent=1)
    return res


if __name__ == '__main__':
    main()
