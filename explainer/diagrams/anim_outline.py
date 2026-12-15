"""The outline builds up, pixel by pixel : one row of the picture (ordinary parallax against Hewn), then many rows, then the real
render. Every pixel is a 4 x 4 grid of lines of sight run through the port (hewn_ray) on the real height map, coloured with the
albedo they land on and the sky where they slip past; the third panel is the Cycles render of the same scene (alpha and colour,
exposure lifted), read from the cache written by hewn_data.py.

    python anim_outline.py --still 11 [--out F] [--scale 0.5] | --sheet 1,2,... | --video | --verify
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
import hgeom  # noqa: E402
from hdraw import (C, Gfx, Fonts, Writer, Beats, RGB, mix, lerp, clamp01, seg, IN_OUT, OUT, IN, back_out)  # noqa: E402
from world_view import lift  # noqa: E402

FPS = 30
W, H = 3840, 2160
CAP = 0.18 * H
SKY = np.array(RGB['sky'], float)


def srgb_enc(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def srgb_dec(x):
    x = np.clip(x, 0, 1)
    return np.where(x <= 0.04045, x / 12.92, np.power((x + 0.055) / 1.055, 2.4))


class OutlineAnim:
    C0, C1 = 300, 372  # block columns
    R0, R1 = 160, 321
    VC0, VC1 = 320, 364  # visible columns
    VR0, VR1 = 205, 276  # visible rows (row 240 is the slice)
    PS1, PS2 = 84.0, 20.0
    SWEEP = (0.9, 3.4)
    BAND = 3.7
    TRANS = (5.6, 7.4)
    RENDER = (7.6, 8.4)
    EDGE = (9.0, 10.8)
    END = 13.6

    def __init__(self):
        D = self.D = hgeom.Data()
        b = D.block
        self.rows, self.cols = b['rows'], b['cols']
        assert self.rows[0] == self.R0 and self.cols[0] == self.C0
        # ---- pixel colours of the two port panels : mean of the 16 sub-rays, albedo where a sub-ray lands, sky where it slips
        self.col_o, self.cov_o = self.pixel_colours(b['subalpha_plain'], b['subuv_plain'])
        self.col_h, self.cov_h = self.pixel_colours(b['subalpha_hewn'], b['subuv_hewn'])
        # ---- the Cycles panel (premultiplied linear RGBA, exposure lifted to the same mean brightness as the Hewn panel)
        cy = D.cycles['rgba'][:, self.C0:self.C1, :].astype(np.float64)
        self.cov_c = cy[..., 3]
        sky_lin = srgb_dec(SKY / 255.0)
        m = self.cov_c > 0.98
        target = (self.col_h[(self.cov_h > 0.98)] / 255.0).mean()
        lo, hi = 1.0, 400.0
        for _ in range(50):
            gmid = math.sqrt(lo * hi)
            enc = srgb_enc(gmid * cy[..., :3][m]).mean()
            lo, hi = (gmid, hi) if enc < target else (lo, gmid)
        self.exposure = math.sqrt(lo * hi)
        lin = self.exposure * cy[..., :3] + (1.0 - cy[..., 3:4]) * sky_lin
        self.col_c = srgb_enc(lin) * 255.0
        # ---- edges : crossing position (in pixel columns) per row
        self.edge = {k: self.C0 + cov.sum(1) for k, cov in (('o', self.cov_o), ('h', self.cov_h), ('c', self.cov_c))}
        # ---- layout
        self.X0 = [525.0 + 1030.0 * p for p in range(3)]
        self.A1 = [1710.0, 1710.0, 1710.0]
        self.B1 = [800.0, 1140.0, 1140.0]
        self.A2 = [x + 400.0 for x in self.X0]
        self.B2 = [1340.0] * 3
        self.fd = Fonts.get('display', 72)
        self.fu = Fonts.get('ui', 58)
        self.beats = Beats(FPS)
        self.schedule_beats()

    def pixel_colours(self, subalpha, subuv):
        """Per pixel : the mean of its 16 sub-rays, each the albedo it lands on (cached band around the slice) or the sky where it
        slips past (or leaves the post). Only the rows that are shown are coloured; the rest of the block keeps its coverage."""
        D = self.D
        n_r, n_c, n_s = subalpha.shape
        rs = slice(self.VR0 - self.R0, self.VR1 - self.R0)
        al = subalpha[rs] > 0.5
        uv = subuv[rs]
        alb = np.zeros(al.shape + (3,))
        alb[al] = np.clip(D.colour_at(uv[al]) * 1.2, 0, 255)
        sub = np.where(al[..., None], alb, SKY)
        col = np.zeros((n_r, n_c, 3))
        col[rs] = sub.mean(2)
        cov = subalpha.mean(2)
        return col, cov

    def t_rev(self, c):
        return self.SWEEP[0] + (c - self.VC0) / (self.VC1 - self.VC0 - 1) * (self.SWEEP[1] - self.SWEEP[0])

    def schedule_beats(self):
        r = 240 - self.R0
        for tag, cov in (('ordinary', self.cov_o), ('hewn', self.cov_h)):
            for c in range(338, 353):
                t = snap(self.t_rev(c))
                kind = 'tap' if cov[r, c - self.C0] > 0.5 else 'whoosh'
                self.beats.add(kind, t, pixel=int(c), row='one row', panel=tag)
        self.beats.add('cue', snap(self.BAND), name='seven pixels differ')
        self.beats.add('cue', snap(self.TRANS[0]), name='zoom out : more rows')
        self.beats.add('whoosh', snap(self.TRANS[0]), name='rows ripple in')
        self.beats.add('tap', snap(self.RENDER[0]), name='the real render appears')
        self.beats.add('whoosh', snap(self.EDGE[0]), name='the outlines draw on')

    # ------------------------------------------------------------------------------------------------------------------
    def tf(self, t):
        k = IN_OUT(seg(t, *self.TRANS, IN_OUT) if False else clamp01((t - self.TRANS[0]) / (self.TRANS[1] - self.TRANS[0])))
        ps = math.exp(lerp(math.log(self.PS1), math.log(self.PS2), k))
        A = [lerp(a, b, k) for a, b in zip(self.A1, self.A2)]
        B = [lerp(a, b, k) for a, b in zip(self.B1, self.B2)]
        return k, ps, A, B

    def rect_of(self, p, ps, A, B):
        x0 = A[p] + (self.VC0 - 340) * ps
        y0 = B[p] - (self.VR1 - 1 - 240) * ps - ps / 2
        return x0, y0, (self.VC1 - self.VC0) * ps, (self.VR1 - self.VR0) * ps

    def panel_image(self, p, t):
        cols = {0: self.col_o, 1: self.col_h, 2: self.col_c}[p]
        cov = {0: self.cov_o, 1: self.cov_h, 2: self.cov_c}[p]
        nR, nC = self.VR1 - self.VR0, self.VC1 - self.VC0
        sub = cols[self.VR0 - self.R0:self.VR1 - self.R0, self.VC0 - self.C0:self.VC1 - self.C0]
        img = np.zeros((nR, nC, 4), np.uint8)
        img[..., :3] = np.clip(sub[::-1] + 0.5, 0, 255).astype(np.uint8)
        # alpha : rows appear (a ripple out of the slice) and pixels of the slice appear with the sweep
        al = np.zeros((nR, nC))
        for j in range(nR):
            r = self.VR1 - 1 - j
            if r == 240:
                if p == 2:
                    a_row = 1.0
                else:
                    a_row = 1.0
            else:
                a_row = IN_OUT(clamp01((t - (self.TRANS[0] + 0.2) - 0.016 * abs(r - 240)) / 0.35))
            al[j, :] = a_row
        # the sweep reveals the slice row
        j240 = self.VR1 - 1 - 240
        for ci in range(nC):
            c = self.VC0 + ci
            al[j240, ci] = 1.0 if t >= self.t_rev(c) - 1e-6 else 0.0
        img[..., 3] = (al * 255).astype(np.uint8)
        # premultiply for skia
        pm = img.copy().astype(np.float32)
        pm[..., :3] *= (pm[..., 3:4] / 255.0)
        return skia.Image.fromarray(np.ascontiguousarray(pm.astype(np.uint8)), colorType=skia.kRGBA_8888_ColorType,
                                    alphaType=skia.kPremul_AlphaType)

    # ------------------------------------------------------------------------------------------------------------------
    def draw(self, g, t):
        g.clear(C('ground'))
        k, ps, A, B = self.tf(t)
        in2 = seg(t, self.RENDER[0], self.RENDER[1], OUT)
        panels = (0, 1, 2) if t >= self.RENDER[0] - 0.05 else (0, 1)
        samp = skia.SamplingOptions(skia.FilterMode.kNearest)
        gap = max(1.8, 0.075 * ps)
        for p in panels:
            a_p = 1.0 if p < 2 else in2
            a_in = seg(t, 0.15, 0.7, OUT) if p < 2 else in2
            x0, y0, w, h = self.rect_of(p, ps, A, B)
            # placeholders of the slice row (before its pixels appear)
            yc = B[p]
            for ci in range(self.VC1 - self.VC0):
                c = self.VC0 + ci
                if t < self.t_rev(c):
                    g.rect(x0 + ci * ps + gap / 2, yc - ps / 2 + gap / 2, ps - gap, ps - gap, C('surface', 0.9 * a_in), radius=min(5.0, ps * 0.07))
            paint = skia.Paint(AntiAlias=False)
            paint.setAlphaf(a_p * (a_in if p < 2 else 1.0))
            g.c.drawImageRect(self.panel_image(p, t), skia.Rect.MakeXYWH(x0, y0, w, h), samp, paint)
            # the pixel grid : ground-coloured lines
            nC, nR = self.VC1 - self.VC0, self.VR1 - self.VR0
            ga = min(1.0, a_p * a_in)
            if ps > 8:
                row_lo = IN_OUT(clamp01((t - (self.TRANS[0] + 0.1)) / 0.4))
                for ci in range(nC + 1):
                    xx = x0 + ci * ps
                    if k < 0.02:
                        g.line((xx, yc - ps / 2), (xx, yc + ps / 2), C('ground', ga), gap)
                    else:
                        g.line((xx, y0), (xx, y0 + h), C('ground', ga * (row_lo if True else 1)), gap)
                if k < 0.02:
                    pass
                else:
                    for rj in range(nR + 1):
                        yy = y0 + rj * ps
                        g.line((x0, yy), (x0 + w, yy), C('ground', ga * row_lo), gap)
                # (the slice row's own top and bottom gaps)
                for yy in (yc - ps / 2, yc + ps / 2):
                    g.line((x0, yy), (x0 + w, yy), C('ground', ga), gap)
            # pops of the pixels as they appear
            if t < self.TRANS[0] + 0.2 and p < 2:
                cov = self.cov_o if p == 0 else self.cov_h
                for c in range(338, 353):
                    age = t - self.t_rev(c)
                    if 0 <= age < 0.28:
                        sc = 1.0 + 0.26 * math.sin(math.pi * age / 0.28)
                        ci = c - self.VC0
                        col = self.col_o if p == 0 else self.col_h
                        rgb = col[240 - self.R0, c - self.C0]
                        cx = x0 + (ci + 0.5) * ps
                        s_ = (ps - gap) * sc
                        g.rect(cx - s_ / 2, yc - s_ / 2, s_, s_, C(rgb), radius=min(6.0, ps * 0.08))
                        if cov[240 - self.R0, c - self.C0] < 0.5:
                            g.rect_stroke(cx - s_ / 2 - 3, yc - s_ / 2 - 3, s_ + 6, s_ + 6, C('oxide_bright', 0.6 * (1 - age / 0.28)), 3.0, radius=8.0)
        # ---- the band : the seven pixels that turn to sky
        a_b = seg(t, self.BAND, self.BAND + 0.35, OUT) * (1 - seg(t, self.TRANS[0], self.TRANS[0] + 0.45))
        if a_b > 0:
            xa = A[0] + (342 - 340) * ps
            xb = A[0] + (349 - 340) * ps
            y_top = B[0] - ps / 2 - 16
            y_bot = B[1] + ps / 2 + 16
            pul = 0.5 + 0.5 * math.sin(2 * math.pi * (t - self.BAND) / 1.4 - math.pi / 2)
            g.rect(xa - 8, y_top, xb - xa + 16, y_bot - y_top, C('oxide_bright', (0.07 + 0.06 * pul) * a_b), radius=12)
            g.rect_stroke(xa - 8, y_top, xb - xa + 16, y_bot - y_top, C('oxide_bright', 0.95 * a_b), 4.0, radius=12)
        # ---- the outlines draw on, over the panels
        e_k = seg(t, *self.EDGE, IN_OUT)
        if e_k > 0:
            rows = np.arange(self.VR1 - 1, self.VR0 - 1, -1)
            n_show = int(round(e_k * len(rows)))
            for p, key, colr in ((0, 'o', 'chalk'), (1, 'h', 'oxide_bright'), (2, 'c', 'oxide_bright')):
                if n_show < 2:
                    continue
                r = rows[:n_show]
                e = np.array([self.edge[key][rr - self.R0] for rr in r])
                x = A[p] + (e - 340) * ps
                yy = B[p] - (r - 240) * ps
                a_p = 1.0 if p < 2 else in2
                g.polyline(np.stack([x, yy], -1), C(colr, 0.95 * a_p), 4.0)
                # the head of the line
                g.circle((x[-1], yy[-1]), 7.0, C(colr, a_p))
        # ---- reference : where the smooth edge is, through all the panels
        a_r = seg(t, self.EDGE[1] - 0.2, self.EDGE[1] + 0.5, OUT)
        if a_r > 0:
            for p in (1, 2):
                xr = A[p] + (349 - 340) * ps
                x0, y0, w, h = self.rect_of(p, ps, A, B)
                g.polyline(np.array([[xr, y0 - 20], [xr, y0 + h + 20]]), C('chalk', 0.55 * a_r), 2.4, dash=(10, 10))
        # ---- labels
        lab = (('Ordinary parallax', 'chalk'), ('Hewn', 'oxide_bright'), ('Real render', 'chalk'))
        for p in (0, 1, 2):
            if p == 2 and in2 <= 0:
                continue
            a = seg(t, 0.25 + 0.2 * p, 0.7 + 0.2 * p, OUT) if p < 2 else in2
            x0, y0, w, h = self.rect_of(p, ps, A, B)
            xl = lerp(60.0, self.X0[p], k)
            yl = lerp(B[p] - ps / 2 - 40, 590.0, k)
            g.text(lab[p][0], xl, yl + (1 - a) * 16, self.fd, C(lab[p][1], a), 'l')


def snap(t):
    return math.ceil(t * FPS - 1e-6) / FPS


def render_still(A, t, scale=1.0):
    g = Gfx(W, H, scale)
    A.draw(g, t)
    return g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--still', type=float, default=None)
    ap.add_argument('--sheet', default=None)
    ap.add_argument('--video', action='store_true')
    ap.add_argument('--verify', action='store_true')
    ap.add_argument('--out', default=None)
    ap.add_argument('--scale', type=float, default=1.0)
    ap.add_argument('--crf', type=int, default=15)
    ap.add_argument('--preset', default='slow')
    args = ap.parse_args()
    A = OutlineAnim()
    if args.verify:
        r = 240 - A.R0
        print('row 240 edge (pixel columns): ordinary %.4f  hewn %.4f  render(Cycles alpha) %.4f' % (A.edge['o'][r], A.edge['h'][r], A.edge['c'][r]))
        d = np.abs(A.edge['h'] - A.edge['c'])
        print('over %d rows : |hewn - render| edge  median %.3f  p95 %.3f  max %.3f px;  hewn edge min %.1f max %.1f;  ordinary %.1f..%.1f' % (
            len(d), np.median(d), np.percentile(d, 95), d.max(), A.edge['h'].min(), A.edge['h'].max(), A.edge['o'].min(), A.edge['o'].max()))
        print('coverage MAE port vs Cycles over the block: %.5f ; exposure lift of the render panel x%.1f' % (np.abs(A.cov_h - A.cov_c).mean(), A.exposure))
    if args.still is not None:
        g = render_still(A, args.still, args.scale)
        out = args.out or os.path.join(HERE, 'out', f'outline_{args.still:05.2f}.png')
        g.save_png(out)
        print('wrote', out)
    if args.sheet:
        from PIL import Image
        ts = [float(x) for x in args.sheet.split(',')]
        ims = [Image.fromarray(render_still(A, t, args.scale).bgra()[:, :, [2, 1, 0]]) for t in ts]
        cols = 3
        rows = (len(ims) + cols - 1) // cols
        w, h = ims[0].size
        sheet = Image.new('RGB', (cols * w + (cols + 1) * 8, rows * h + (rows + 1) * 8), (60, 60, 60))
        for n, im in enumerate(ims):
            sheet.paste(im, (8 + (n % cols) * (w + 8), 8 + (n // cols) * (h + 8)))
        out = args.out or os.path.join(HERE, 'out', 'sheet_outline.png')
        sheet.save(out)
        print('wrote', out, sheet.size)
    if args.video:
        out = args.out or os.path.join(HERE, 'out', 'outline_buildup.mp4')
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
        A.beats.dump(bj, piece='outline_buildup', size=[W, H], duration_s=n / FPS, frames=n, caption_safe_band_px=[0, int(CAP)],
                     note='taps = a pixel fills with stone, whooshes = a pixel turns to sky (the slice row), then the moves of the zoom-out and the outlines')
        print('wrote', bj)


if __name__ == '__main__':
    main()
