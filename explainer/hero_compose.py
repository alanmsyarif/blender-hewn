"""Composes the hero shot's stills from the three versions' frames (same camera, light, world, seed) : the side by
side triptych (left to right : plain parallax, Hewn, true displacement) and a 100 % crop of the post's limb in each,
chosen where the plain parallax outline is farthest from the true displacement's. Nothing is labelled, graded or
retouched : frames are cut and placed.

    python explainer/hero_compose.py --frames plain.jpg hewn.jpg gt.jpg --alpha DIR --out stills/ [--crop x,y,w,h]
(DIR holds alpha_plain|hewn|gt.exr from scene_post.py --mode alpha, only to find the limb where the versions differ)"""
import argparse
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def find_crop(alpha_dir, size):
    import hero_metrics as M
    a = {v: M.read_alpha(os.path.join(alpha_dir, f'alpha_{v}.exr')) for v in ('plain', 'gt')}
    h, w = a['gt'].shape
    rows = np.arange(2, h - 2)
    xp, xg = M.limb_profile(a['plain'], rows), M.limb_profile(a['gt'], rows)
    d = np.abs(xp - xg)
    win = size[1]
    score = np.convolve(np.nan_to_num(d), np.ones(win) / win, mode='valid')   # mean outline error per window of rows
    r0 = int(np.argmax(score)) + 2
    cx = int(np.nanmean(xg[r0:r0 + win]))
    x0 = int(np.clip(cx - size[0] // 2, 0, w - size[0]))
    return x0, int(np.clip(r0, 0, h - size[1])), size[0], size[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--frames', nargs=3, required=True)
    ap.add_argument('--alpha', default=None)
    ap.add_argument('--crop', default=None, help='x,y,w,h in pixels of the full frame')
    ap.add_argument('--crop-size', default='640x720')
    ap.add_argument('--scale', type=float, default=0.5)
    ap.add_argument('--gap', type=int, default=8)
    ap.add_argument('--out', required=True)
    ap.add_argument('--quality', type=int, default=92)
    args = ap.parse_args()
    frames = [Image.open(p).convert('RGB') for p in args.frames]
    w, h = frames[0].size
    # triptych : the three whole frames at --scale, a thin white gap between
    tw, th = int(w * args.scale), int(h * args.scale)
    sheet = Image.new('RGB', (3 * tw + 2 * args.gap, th), (255, 255, 255))
    for i, f in enumerate(frames):
        sheet.paste(f.resize((tw, th), Image.LANCZOS), (i * (tw + args.gap), 0))
    sheet.save(os.path.join(args.out, 'hero_post_triptych.jpg'), quality=args.quality)
    # limb crops at 100 %
    size = tuple(int(v) for v in args.crop_size.lower().split('x'))
    if args.crop:
        x, y, cw, ch = (int(v) for v in args.crop.split(','))
    else:
        x, y, cw, ch = find_crop(args.alpha, size)
    print('crop', x, y, cw, ch)
    sheet = Image.new('RGB', (3 * cw + 2 * args.gap, ch), (255, 255, 255))
    for i, f in enumerate(frames):
        sheet.paste(f.crop((x, y, x + cw, y + ch)), (i * (cw + args.gap), 0))
    sheet.save(os.path.join(args.out, 'hero_post_limb_crops.jpg'), quality=args.quality)


if __name__ == '__main__':
    main()
