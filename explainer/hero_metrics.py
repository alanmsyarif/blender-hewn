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


def background_check(frames, alpha_dir, margin=150):
    """Do the three frames agree outside the post ? Mean |difference| (0..255, per channel) between every pair of
    frames in the sky left of the post and on the sand/sea right of it (neither holds the post's cast shadow, which
    differs a little by the method), at least 'margin' px from the post. Frames are the final JPGs."""
    from PIL import Image
    a = {v: read_alpha(os.path.join(alpha_dir, f'alpha_{v}.exr')) > 0.5 for v in ('plain', 'hewn', 'gt')}
    union = a['plain'] | a['hewn'] | a['gt']
    cols = np.nonzero(union.any(0))[0]
    x0, x1 = int(cols.min()), int(cols.max())
    ims = {v: np.asarray(Image.open(p).convert('RGB'), np.float32) for v, p in zip(('plain', 'hewn', 'gt'), frames)}
    h, w, _ = ims['gt'].shape
    right = np.zeros((h, w), bool)
    right[:, min(x1 + margin, w):] = True
    left_sky = np.zeros((h, w), bool)
    left_sky[: int(h * 0.55), : max(x0 - margin, 0)] = True       # above the horizon (0.40 of the height from the bottom)
    out = {}
    for name, region in (('right_of_post', right), ('sky_left_of_post', left_sky)):
        out[name] = {}
        for p, q in (('plain', 'hewn'), ('hewn', 'gt'), ('plain', 'gt')):
            d = np.abs(ims[p] - ims[q])[region]
            out[name][f'{p}_vs_{q}'] = {'mean_abs': float(d.mean()), 'p99': float(np.percentile(d, 99))}
    return out


def frame_facts(dir_):
    """Render settings, times and post mesh sizes of the delivered frames, from scene_post.py's sidecar files."""
    out = {}
    for name, f in (('hero_plain', 'hero_plain'), ('hero_hewn', 'hero_hewn'), ('hero_gt', 'hero_gt'),
                    ('wide_three_posts', 'wide'), ('vertical_short', 'vertical')):
        p = os.path.join(dir_, f + '.json')
        if not os.path.exists(p):
            continue
        with open(p) as fh:
            j = json.load(fh)
        a = j['args']
        out[name] = {'resolution': a['res'], 'samples_max': a['samples'], 'adaptive_threshold': a['threshold'],
                     'denoise': a['denoise'], 'look': a.get('look'), 'exposure_ev': a['exposure'], 'hewn_plain_mesh_quads_around_x_along': a.get('mesh'),
                     'render_seconds': round(j['render_seconds'], 1), 'build_seconds': round(j['build_seconds'], 1),
                     'post_triangles': j.get('post_triangles')}
    return out


def uniform_dense_post(radius=0.24, taper=0.035, length=2.35):
    """Triangles of the whole post meshed uniformly at the true displacement's spacing (computed, not built) : the
    constants are scene_post.py's RADIUS, TAPER and Z_TOP - Z_BOT."""
    circ = 2 * np.pi * radius * (1 - taper * 0.5)
    return {step_mm: int(round(2 * (circ / (step_mm * 1e-3)) * (length / (step_mm * 1e-3)))) for step_mm in (0.6, 1.0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dir', required=True)
    ap.add_argument('--out', default=None)
    ap.add_argument('--frames', nargs=3, default=None, metavar=('PLAIN', 'HEWN', 'GT'),
                    help='the three final frames : adds a check that they agree away from the post')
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
    facts = frame_facts(args.dir)
    if facts:
        res['frames'] = facts
    res['uniform_true_displacement_whole_post_triangles_computed_not_built'] = {
        f'{k} mm': v for k, v in uniform_dense_post().items()}
    if args.frames:
        res['frames_agree_outside_the_post'] = background_check(args.frames, args.dir)
        print(json.dumps(res['frames_agree_outside_the_post'], indent=1))
    if args.out:
        with open(args.out, 'w') as f:
            json.dump(res, f, indent=1)
    return res


if __name__ == '__main__':
    main()
