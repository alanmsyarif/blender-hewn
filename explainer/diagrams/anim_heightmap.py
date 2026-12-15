"""Intro piece : what a height map is. The real processed height map of the stone wall (the one Hewn samples) as a grey image,
one row of it lifted off and raised into a relief strip, 54 mm deep. Nothing here is illustrated : the grey values are the
height texels, the strip's profile is the same texels times the depth, its colours are the albedo along the same row.

    python anim_heightmap.py --still 9.0 [--out FILE] [--scale 0.5]
    python anim_heightmap.py --sheet 1,3,5,7,9,11
    python anim_heightmap.py --video [--scale 0.5]
"""
import argparse
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import skia  # noqa: E402
from PIL import Image  # noqa: E402
import hgeom  # noqa: E402
from hdraw import (C, Gfx, Fonts, Writer, Beats, RGB, mix, lerp, clamp01, seg, IN_OUT, OUT, IN, back_out)  # noqa: E402
from world_view import lift, BODY  # noqa: E402

FPS = 30
W, H = 3840, 2160
CAP = 0.18 * H


class HeightIntro:
    IMG_T = (0.2, 1.0)
    CHIPS = (1.45, 2.2)
    ROW = (2.7, 3.7)
    LIFT = (3.9, 5.0)
    RISE = (5.0, 6.5)
    EXTRUDE = (6.4, 7.2)
    DIM = (7.4, 8.1)
    END = 11.4

    def __init__(self):
        D = self.D = hgeom.Data()
        self.depth_mm = D.depth_mm
        h = D.height  # (4096, 4096) float64, row 0 = lowest v
        self.N = h.shape[0]
        # the displayed map : true height as grey (white = the surface of the mesh), north up
        grey = (h[::-1] * 255.0 + 0.5).astype(np.uint8)
        im = Image.fromarray(grey, 'L').resize((1000, 1000), Image.BOX)
        rgba = np.dstack([np.asarray(im)] * 3 + [np.full((1000, 1000), 255, np.uint8)])
        self.img = skia.Image.fromarray(np.ascontiguousarray(rgba), colorType=skia.kRGBA_8888_ColorType)
        # the slice's row, and the stretch of it that rises
        self.row_bl = int(round(D.v_row * self.N - 0.5))  # texel row from the bottom
        self.row_top = self.N - 1 - self.row_bl  # from the top (image row)
        self.i0, self.i1 = 2250, 3950
        idx = np.arange(self.i0, self.i1 + 1)
        self.h_seg = h[self.row_bl, idx]
        u = (idx + 0.5) / self.N
        self.col_seg = D.colour_at(np.stack([u, np.full(len(u), D.v_row)], -1))
        self.mm_per_texel = (2 * math.pi * D.R / D.uv_scale[0]) / self.N
        # layout
        self.img_xy = (190.0, 640.0)
        self.img_sz = 1000.0
        self.strip_x = (1560.0, 3290.0)
        self.px_mm = (self.strip_x[1] - self.strip_x[0]) / ((len(idx) - 1) * self.mm_per_texel)  # px per mm, both axes
        self.y_surf = 880.0
        self.y_bottom = self.y_surf + self.depth_mm * self.px_mm + 150.0
        self.n = len(idx)
        self.xs = np.linspace(self.strip_x[0], self.strip_x[1], self.n)
        self.y_prof = self.y_surf + (1.0 - self.h_seg) * self.depth_mm * self.px_mm
        self.beats = Beats(FPS)
        for t, kind, name in ((self.CHIPS[0], 'tap', 'chip: Surface'), (self.CHIPS[0] + 0.28, 'tap', 'chip: Deep'),
                              (self.ROW[0], 'whoosh', 'row scan'), (self.LIFT[0], 'whoosh', 'the row lifts off'),
                              (self.RISE[0], 'whoosh', 'the relief rises'), (self.DIM[0], 'tap', '54 mm deep')):
            self.beats.add(kind, t, name=name)
        self.beats.add('cue', self.IMG_T[0], name='height map in')
        self.fnt_h = Fonts.get('display', 76)
        self.fnt_u = Fonts.get('ui', 58)
        self.col_top = [C(lift(c)) for c in self.col_seg]
        self.col_bot = [C(mix(tuple(lift(c)), BODY, 0.9)) for c in self.col_seg]
        self.col_back = [C(mix(tuple(lift(c, 1.05)), (255, 255, 255), 0.18)) for c in self.col_seg]
        self.col_grey = [C((g * 255,) * 3) for g in self.h_seg]

    # ---------------------------------------------------------------------------------------------------------------
    def img_pt(self, i_tex, j_row):
        x0, y0 = self.img_xy
        return x0 + self.img_sz * i_tex / self.N, y0 + self.img_sz * j_row / self.N

    def draw(self, g, t):
        g.clear(C('ground'))
        x0, y0 = self.img_xy
        s = self.img_sz
        # ---- the height map
        a_img = seg(t, *self.IMG_T, OUT)
        if a_img > 0:
            sc = 0.94 + 0.06 * a_img
            cx, cy = x0 + s / 2, y0 + s / 2
            dst = skia.Rect.MakeXYWH(cx - s * sc / 2, cy - s * sc / 2, s * sc, s * sc)
            p = skia.Paint(AntiAlias=True)
            p.setAlphaf(a_img)
            g.c.drawImageRect(self.img, dst, skia.SamplingOptions(skia.FilterMode.kLinear), p)
            g.rect_stroke(dst.left(), dst.top(), dst.width(), dst.height(), C('rule', a_img), 2.0)
            g.text('Height map', x0, y0 - 44 + (1 - a_img) * 16, self.fnt_h, C('chalk', a_img), 'l')
        # ---- chips : white = surface, dark = deep
        for k, (name, grey) in enumerate((('Surface', 247), ('Deep', 76))):
            t0 = self.CHIPS[0] + 0.28 * k
            a = seg(t, t0, t0 + 0.4, OUT)
            if a <= 0:
                continue
            pop = back_out((t - t0) / 0.3, 2.6)
            cx = x0 + 28 + k * 380
            cy = y0 + s + 96
            g.rect(cx - 28 * pop, cy - 28 * pop, 56 * pop, 56 * pop, C((grey,) * 3, a), radius=10)
            g.rect_stroke(cx - 28 * pop, cy - 28 * pop, 56 * pop, 56 * pop, C('rule', a), 2.0, radius=10)
            g.text(name, cx + 52, cy + 20 + (1 - a) * 10, self.fnt_u, C('chalk', a), 'l')
        # ---- the row : a scan line sweeps to it, the stretch that will rise is marked
        r_k = seg(t, *self.ROW, IN_OUT)
        y_row = self.img_pt(0, self.row_top + 0.5)[1]
        if r_k > 0 and t < self.LIFT[1] + 0.3:
            y_now = lerp(y0 - 6, y_row, r_k)
            xa, xb = self.img_pt(self.i0, 0)[0], self.img_pt(self.i1, 0)[0]
            fade = 1 - seg(t, self.LIFT[0] + 0.5, self.LIFT[1] + 0.3)
            # the rest of the map steps back while the row is picked out
            dim = 0.62 * r_k * fade
            g.rect(x0, y0, s, max(0.0, y_now - 22 - y0), C('ground', dim))
            g.rect(x0, y_now + 22, s, max(0.0, y0 + s - (y_now + 22)), C('ground', dim))
            g.line((x0, y_now), (x0 + s, y_now), C('oxide_bright', 0.55 * fade), 4.0)
            if r_k > 0.98:
                g.line((xa, y_row), (xb, y_row), C('oxide_bright', fade), 9.0, cap='butt')
                g.rect_stroke(xa - 4, y_row - 17, xb - xa + 8, 34, C('oxide_bright', 0.95 * fade), 3.4, radius=5)
        # ---- the lifted row : a grey bar that flies to the strip, then rises into the relief
        l_k = seg(t, *self.LIFT, IN_OUT)
        if l_k > 0:
            xa, xb = self.img_pt(self.i0, 0)[0], self.img_pt(self.i1, 0)[0]
            # the bar : from its place in the image to the strip's baseline
            ya = y_row
            yb = self.y_bottom
            ang = math.sin(math.pi * l_k) * 70.0  # a small arc, up
            xl = lerp(xa, self.strip_x[0], l_k)
            xr = lerp(xb, self.strip_x[1], l_k)
            yc = lerp(ya, yb, l_k) - ang
            thick = lerp(12.0, 34.0, l_k)
            rise = seg(t, *self.RISE, IN_OUT)
            self.draw_strip(g, t, xl, xr, yc, thick, l_k, rise)

    def draw_strip(self, g, t, xl, xr, yc, thick, l_k, rise_t):
        """The strip : a grey bar of the row's texels while it travels, then each column rises to its height (a ripple from
        left to right) and turns to stone."""
        n = self.n
        xs = np.linspace(xl, xr, n)
        stag = 0.55  # share of the rise time spent on the ripple
        idx = np.arange(n) / (n - 1)
        pr = np.array([IN_OUT(clamp01((rise_t * (1 + stag) - stag * k) / 1.0)) for k in idx]) if rise_t > 0 else np.zeros(n)
        landed = l_k >= 0.999
        y_base = self.y_bottom
        if not landed or rise_t <= 0:
            # grey bar (one texel colour per column)
            top = np.stack([xs, np.full(n, yc - thick / 2)], -1)
            bot = np.stack([xs, np.full(n, yc + thick / 2)], -1)
            g.vertices_strip(top, bot, self.col_grey, self.col_grey)
            g.polyline(top, C('chalk', 0.35), 1.5)
            return
        # relief : tops move from the baseline up to the profile
        y_top = y_base - (y_base - self.y_prof) * pr
        prof = np.stack([self.xs, y_top], -1)
        base = np.stack([self.xs, np.full(n, y_base)], -1)
        # grey -> stone : cross-fade of each column
        k_col = pr
        top_cols = [C(mix(tuple(self.col_seg[i] * 0 + (self.h_seg[i] * 255,) * 3), tuple(lift(self.col_seg[i])), k_col[i])) for i in range(0, n)]
        bot_cols = [C(mix(tuple((self.h_seg[i] * 255,) * 3), tuple(mix(tuple(lift(self.col_seg[i])), BODY, 0.9)), k_col[i])) for i in range(0, n)]
        # extrusion backwards (oblique), after the rise
        ex_k = seg(t, *self.EXTRUDE, OUT)
        off = np.array([74.0, -42.0]) * ex_k * (1.0 + 0.4 * seg(t, self.EXTRUDE[1], self.END, IN_OUT))
        if ex_k > 0.01:
            back = prof + off
            g.vertices_strip(prof, back, [self.col_back[i] if k_col[i] > 0.98 else top_cols[i] for i in range(n)],
                             [C(mix(tuple(lift(self.col_seg[i], 1.1)), (255, 255, 255), 0.35)) for i in range(n)])
            # the right-hand side face of the block
            g.polygon(np.array([prof[-1], back[-1], base[-1] + off, base[-1]]), C(mix(BODY, (0, 0, 0), 0.25)))
            # the back edge, so the thickness reads
            g.polyline(back, C('chalk', 0.35 * ex_k), 2.0)
            g.line(prof[0], back[0], C('chalk', 0.35 * ex_k), 2.0)
            g.line(prof[-1], back[-1], C('chalk', 0.35 * ex_k), 2.0)
        # front face : a skin of stone colour over a dark body
        poly = np.vstack([prof, base[::-1]])
        g.polygon(poly, C(BODY))
        skin = np.stack([self.xs, y_top + 6.0 * self.px_mm], -1)
        g.vertices_strip(prof, skin, top_cols, bot_cols)
        g.polyline(prof, C('chalk', 0.62), 2.6)
        # the front of the ripple
        k_front = (rise_t * (1 + stag))
        if 0.0 < rise_t < 1.0:
            xf = self.strip_x[0] + (self.strip_x[1] - self.strip_x[0]) * clamp01(k_front)
            g.line((xf, self.y_surf - 40), (xf, y_base), C('oxide_bright', 0.55 * (1 - seg(t, self.RISE[1] - 0.3, self.RISE[1]))), 3.0)
        # surface line + the depth
        d_k = seg(t, *self.DIM, OUT)
        if d_k > 0:
            xa, xb = self.strip_x
            xe = xa + (xb - xa) * d_k
            g.polyline(np.array([[xa - 50, self.y_surf], [xe, self.y_surf]]), C('muted', 0.8), 2.4, dash=(16, 12))
            y_deep = self.y_surf + self.depth_mm * self.px_mm
            xr = xb + 40 + off[0]
            for yy, a in ((self.y_surf, 1.0), (y_deep, 1.0)):
                g.line((xr - 14, yy), (xr + 14, yy), C('oxide_bright', d_k), 3.4)
            g.line((xr, self.y_surf), (xr, self.y_surf + (y_deep - self.y_surf) * d_k), C('oxide_bright', d_k), 3.4)
            g.text('54 mm deep', xr + 30, (self.y_surf + y_deep) / 2 + 20, self.fnt_u, C('oxide_bright', d_k), 'l')
            g.text('Surface', xa - 50, self.y_surf - 22, self.fnt_u, C('muted', d_k), 'l')


def render_still(A, t, scale=1.0):
    g = Gfx(W, H, scale)
    A.draw(g, t)
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--still', type=float, default=None)
    ap.add_argument('--sheet', default=None)
    ap.add_argument('--video', action='store_true')
    ap.add_argument('--out', default=None)
    ap.add_argument('--scale', type=float, default=1.0)
    ap.add_argument('--crf', type=int, default=15)
    ap.add_argument('--preset', default='slow')
    args = ap.parse_args()
    A = HeightIntro()
    if args.still is not None:
        g = render_still(A, args.still, args.scale)
        out = args.out or os.path.join(HERE, 'out', f'heightmap_{args.still:05.2f}.png')
        g.save_png(out)
        print('wrote', out)
    if args.sheet:
        ts = [float(x) for x in args.sheet.split(',')]
        ims = [Image.fromarray(render_still(A, t, args.scale).bgra()[:, :, [2, 1, 0]]) for t in ts]
        cols = 3
        rows = (len(ims) + cols - 1) // cols
        w, h = ims[0].size
        sheet = Image.new('RGB', (cols * w + (cols + 1) * 8, rows * h + (rows + 1) * 8), (60, 60, 60))
        for n, im in enumerate(ims):
            sheet.paste(im, (8 + (n % cols) * (w + 8), 8 + (n // cols) * (h + 8)))
        out = args.out or os.path.join(HERE, 'out', 'sheet_heightmap.png')
        sheet.save(out)
        print('wrote', out, sheet.size)
    if args.video:
        out = args.out or os.path.join(HERE, 'out', 'heightmap_intro.mp4')
        n = int(round(A.END * FPS))
        g = Gfx(W, H, args.scale)
        wr = Writer(out, int(round(W * args.scale)), int(round(H * args.scale)), FPS, crf=args.crf, preset=args.preset)
        t0 = time.time()
        for f in range(n):
            A.draw(g, f / FPS)
            wr.write(g)
            if f % 60 == 0:
                print(f'  frame {f}/{n}  {time.time() - t0:.0f}s', flush=True)
        wr.close()
        print(f'wrote {out}  ({n} frames, {n / FPS:.2f}s, {os.path.getsize(out) / 1e6:.1f} MB)')
        bj = os.path.splitext(out)[0] + '.beats.json'
        A.beats.dump(bj, piece='heightmap_intro', size=[W, H], duration_s=n / FPS, frames=n, caption_safe_band_px=[0, int(CAP)],
                     note='taps = a chip or label pops in, whooshes = a move (scan, lift off, rise)')
        print('wrote', bj)


if __name__ == '__main__':
    main()
