"""The outline builds up, pixel by pixel : one row of the picture (ordinary parallax against Hewn), then the whole picture,
then the real render. Every pixel is a 4 x 4 grid of lines of sight run through the port (hewn_ray) on the real height map,
coloured with the albedo they land on and the sky where they slip past; the third panel is the Cycles render of the same
scene (alpha and colour, exposure lifted), read from the cache written by hewn_data.py. The drawn outlines are the places
where the coverage of a row crosses one half, found the way check_port finds them (scanline_port_x).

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
from hdraw import (C, Gfx, Fonts, Writer, Beats, RGB, lerp, clamp01, seg, IN_OUT, OUT)  # noqa: E402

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


def crossings(row):
    """check_port.crossings, verbatim : sub-pixel x where a coverage row crosses 0.5 (pixel centres at i + 0.5)."""
    out = []
    for i in range(len(row) - 1):
        a, b = row[i] - 0.5, row[i + 1] - 0.5
        if (a < 0) != (b < 0):
            out.append(float(i + 0.5 + a / (a - b)))
    return out


def outline_x(row, x0=0):
    """The outline of a row : its last crossing from stone (coverage above one half) to sky, in pixel columns."""
    xs = []
    for i in range(len(row) - 1):
        a, b = row[i] - 0.5, row[i + 1] - 0.5
        if a >= 0 > b:
            xs.append(x0 + i + 0.5 + a / (a - b))
    return xs[-1] if xs else float('nan')


def snap(t):
    return math.ceil(t * FPS - 1e-6) / FPS


class OutlineAnim:
    C0, C1 = 300, 372  # block columns (cache)
    R0, R1 = 160, 321  # block rows
    VC0, VC1 = 326, 358  # columns shown
    VR0, VR1 = 210, 271  # rows shown (240 is the slice)
    S1 = (334, 356)  # columns of the single row at the start (the pictures at the end show VC0..VC1)
    PS1, PS2 = 160.0, 24.0  # a pixel, in screen pixels : one row / the whole picture
    SWEEP0 = 0.9
    BAND = 3.2
    MOVE = (5.0, 6.1)
    RIPPLE = (6.0, 7.1)
    RENDER = (7.4, 8.4)
    EDGE = (9.0, 10.8)
    WIN = (11.1, 12.3)
    END = 13.0
    SLOW = (338, 352)  # the columns where the verdicts differ or the line of sight leaves the post

    def __init__(self):
        D = self.D = hgeom.Data()
        b = D.block
        self.rows, self.cols = b['rows'], b['cols']
        assert self.rows[0] == self.R0 and self.cols[0] == self.C0
        self.nC, self.nR = self.VC1 - self.VC0, self.VR1 - self.VR0
        # ---- pixel colours of the two port panels : mean of the 16 sub-rays, albedo where a sub-ray lands, sky where it slips
        self.col_o, self.cov_o = self.pixel_colours(b['subalpha_plain'], b['subuv_plain'])
        self.col_h, self.cov_h = self.pixel_colours(b['subalpha_hewn'], b['subuv_hewn'])
        # ---- the Cycles panel (premultiplied linear RGBA, exposure lifted to the same mean brightness as the Hewn panel)
        cy = D.cycles['rgba'][:, self.C0:self.C1, :].astype(np.float64)
        self.cov_c = cy[..., 3]
        sky_lin = srgb_dec(SKY / 255.0)
        m = self.cov_c > 0.98
        rs = slice(self.VR0 - self.R0, self.VR1 - self.R0)
        mv = np.zeros_like(m)
        mv[rs] = m[rs]
        target = (self.col_h[rs][(self.cov_h[rs] > 0.98)] / 255.0).mean()
        lo, hi = 1.0, 400.0
        for _ in range(50):
            gmid = math.sqrt(lo * hi)
            enc = srgb_enc(gmid * cy[..., :3][mv]).mean()
            lo, hi = (gmid, hi) if enc < target else (lo, gmid)
        self.exposure = math.sqrt(lo * hi)
        lin = self.exposure * cy[..., :3] + (1.0 - cy[..., 3:4]) * sky_lin
        self.col_c = srgb_enc(lin) * 255.0
        # ---- outlines : the 0.5 crossing of each row's coverage (check_port's definition), pixel columns
        self.edge = {k: np.array([outline_x(cov[i], self.C0) for i in range(cov.shape[0])])
                     for k, cov in (('o', self.cov_o), ('h', self.cov_h), ('c', self.cov_c))}
        # ---- layout : slot of every panel at the start (two rows, one above the other) and at the end (three pictures)
        n_pic = 3
        pw = self.nC * self.PS2
        gap = 330.0
        left = (W - n_pic * pw - (n_pic - 1) * gap) / 2
        self.X0 = [left + (pw + gap) * p for p in range(n_pic)]
        self.A2 = [x + (340 - self.VC0) * self.PS2 for x in self.X0]
        self.TOP2 = 560.0  # top of the pictures (the caption band, 389 px, stays clear)
        self.B2 = [self.TOP2 + (self.VR1 - 1 - 240 + 0.5) * self.PS2] * n_pic
        n1 = self.S1[1] - self.S1[0]
        self.A1 = [(W - n1 * self.PS1) / 2 + (340 - self.S1[0]) * self.PS1] * n_pic
        self.B1 = [1050.0, 1480.0, 1480.0]
        self.fd = Fonts.get('display', 72)
        # ---- when each column of the slice row is revealed by the sweep (a quick start, slow where it matters, a quick end)
        dur = [0.11 if self.SLOW[0] <= c <= self.SLOW[1] else 0.035 for c in range(*self.S1)]
        starts = self.SWEEP0 + np.concatenate([[0.0], np.cumsum(dur)[:-1]])
        self.t_cols = np.array([snap(x) for x in starts])
        self.SWEEP_END = float(self.t_cols[-1])
        self.beats = Beats(FPS)
        self.schedule_beats()
        # tile colours as plain ints for the drawing loop
        self.px = {p: np.clip(a + 0.5, 0, 255).astype(np.int32) for p, a in ((0, self.col_o), (1, self.col_h), (2, self.col_c))}

    def pixel_colours(self, subalpha, subuv):
        """Per pixel : the mean of its 16 sub-rays, each the albedo it lands on (cached band around the slice) or the sky where
        it slips past (or leaves the post). Only the rows that are shown are coloured; the rest of the block keeps its coverage."""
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
        return float(self.t_cols[c - self.S1[0]])

    def in_s1(self, c):
        return self.S1[0] <= c < self.S1[1]

    def col_extra(self, c):
        """How many columns outside the single row : the pictures are wider than the row, the extra columns come in last."""
        return 0 if self.in_s1(c) else (self.S1[0] - c if c < self.S1[0] else c - self.S1[1] + 1)

    def schedule_beats(self):
        r = 240 - self.R0
        for tag, cov in (('ordinary', self.cov_o), ('hewn', self.cov_h)):
            for c in range(self.SLOW[0], self.SLOW[1] + 1):
                kind = 'tap' if cov[r, c - self.C0] > 0.5 else 'whoosh'
                self.beats.add(kind, self.t_rev(c), pixel=int(c), row='one row', panel=tag)
        self.beats.add('cue', snap(self.BAND), name='the seven pixels that differ')
        self.beats.add('cue', snap(self.MOVE[0]), name='zoom out')
        self.beats.add('whoosh', snap(self.MOVE[0]), name='the rows slide into the pictures')
        self.beats.add('tap', snap(self.RIPPLE[0]), name='the pictures ripple in')
        self.beats.add('tap', snap(self.RENDER[0]), name='the real render appears')
        self.beats.add('whoosh', snap(self.EDGE[0]), name='the outlines draw on')

    # ------------------------------------------------------------------------------------------------------------------
    def geo(self, p, t):
        """(zoom progress, pixel size, x of column 340's left edge, y of the slice row's centre) of panel p at time t."""
        if p == 2:
            return 1.0, self.PS2, self.A2[2], self.B2[2]
        k = seg(t, *self.MOVE, IN_OUT)
        ps = math.exp(lerp(math.log(self.PS1), math.log(self.PS2), k))
        return k, ps, lerp(self.A1[p], self.A2[p], k), lerp(self.B1[p], self.B2[p], k)

    def row_state(self, p, r, c, t):
        """(alpha, scale) of the tile of row r, column c of panel p : the picture comes in from the slice row outward."""
        d = abs(r - 240) + self.col_extra(c)
        if p == 2:
            t0 = self.RENDER[0] + (0.0 if d == 0 else 0.22 + 0.016 * d)
        else:
            if d == 0:
                return 1.0, 1.0
            t0 = self.RIPPLE[0] + 0.016 * d
        x = clamp01((t - t0) / 0.34)
        if x <= 0:
            return 0.0, 1.0
        e = OUT(x)
        return e, 0.55 + 0.45 * e

    # ------------------------------------------------------------------------------------------------------------------
    def draw(self, g, t):
        c = g.c
        g.clear(C('ground'))
        a_in = seg(t, 0.15, 0.7, OUT)
        paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kFill_Style)
        t_fix = self.t_cols
        panels = (0, 1, 2) if t >= self.RENDER[0] else (0, 1)
        sweeping = t < self.RIPPLE[0]
        # ---- the scan bar that reads the row left to right
        if self.SWEEP0 - 0.1 <= t <= self.SWEEP_END + 0.45:
            ps1 = self.PS1
            cx = np.array([self.A1[0] + (cc - 340 + 0.5) * ps1 for cc in range(*self.S1)])
            xh = float(np.interp(t, t_fix, cx))
            a = seg(t, self.SWEEP0 - 0.1, self.SWEEP0 + 0.1, OUT) * (1.0 - seg(t, self.SWEEP_END + 0.05, self.SWEEP_END + 0.45, IN_OUT))
            y0 = self.B1[0] - ps1 / 2 - 34
            y1 = self.B1[1] + ps1 / 2 + 34
            g.line((xh, y0), (xh, y1), C('chalk', 0.22 * a), 22, blur=12.0)
            g.line((xh, y0), (xh, y1), C('chalk', 0.6 * a), 3.0, cap='butt')
        for p in panels:
            k, ps, A, B = self.geo(p, t)
            gap = max(2.0, 0.07 * ps)
            rad = min(12.0, 0.09 * ps) * clamp01((ps - 26.0) / 30.0)
            a_p = a_in if p < 2 else 1.0
            for r in range(self.VR1 - 1, self.VR0 - 1, -1):
                yc = B - (r - 240) * ps
                rr = r - self.R0
                for cc in range(self.VC0, self.VC1):
                    al, sc = self.row_state(p, r, cc, t)
                    if al <= 0:
                        continue
                    xc = A + (cc - 340 + 0.5) * ps
                    s = ps - gap
                    alpha = al * a_p
                    ci = cc - self.C0
                    if r == 240 and p < 2 and self.in_s1(cc):
                        age = t - self.t_rev(cc)
                        if age < 0:  # not read yet : a placeholder tile
                            paint.setColor(C('surface', 0.9 * a_p))
                            c.drawRoundRect(skia.Rect.MakeXYWH(xc - s / 2, yc - s / 2, s, s), rad, rad, paint)
                            continue
                        if age < 0.22:
                            amp = 0.18 if self.SLOW[0] <= cc <= self.SLOW[1] else 0.07
                            s *= 1.0 + amp * math.sin(math.pi * age / 0.22)
                    elif r == 240 and p == 2 and self.in_s1(cc):
                        age = t - self.RENDER[0]
                        if 0 <= age < 0.28:
                            s *= 1.0 + 0.10 * math.sin(math.pi * age / 0.28)
                    s *= sc
                    rgb = self.px[p][rr, ci]
                    paint.setColor(skia.ColorSetARGB(int(alpha * 255 + 0.5), int(rgb[0]), int(rgb[1]), int(rgb[2])))
                    c.drawRoundRect(skia.Rect.MakeXYWH(xc - s / 2, yc - s / 2, s, s), rad, rad, paint)
            # the slice row, flagged where the line of sight slips past : a ring and a streak that flies out
            if sweeping and p < 2:
                cov = self.cov_o if p == 0 else self.cov_h
                for cc in range(self.SLOW[0], self.SLOW[1] + 1):
                    age = t - self.t_rev(cc)
                    if 0 <= age < 0.34 and cov[240 - self.R0, cc - self.C0] < 0.5:
                        xc = A + (cc - 340 + 0.5) * ps
                        yc = B
                        u = age / 0.34
                        sq = ps - gap
                        if age < 0.22:
                            sq = sq * (1.0 + 0.18 * math.sin(math.pi * age / 0.22)) + 6
                            g.rect_stroke(xc - sq / 2, yc - sq / 2, sq, sq, C('oxide_bright', 0.7 * (1 - u)), 3.0, radius=rad + 3)
                        head = xc + 0.35 * ps + 640.0 * OUT(u)
                        tail = xc + 0.35 * ps + 640.0 * OUT(max(0.0, u - 0.55))
                        g.linear_gradient_line((tail, yc), (head, yc), C('chalk', 0.0), C('chalk', 0.7 * (1 - u) ** 1.5), 5.0)
        # ---- the band : the seven pixels that turn to sky
        a_b = seg(t, self.BAND, self.BAND + 0.3, OUT) * (1 - seg(t, self.MOVE[0] - 0.35, self.MOVE[0], IN_OUT))
        if a_b > 0:
            ps = self.PS1
            xa = self.A1[0] + (342 - 340) * ps
            xb = self.A1[0] + (349 - 340) * ps
            y_top = self.B1[0] - ps / 2 - 22
            y_bot = self.B1[1] + ps / 2 + 22
            pul = 0.5 + 0.5 * math.sin(2 * math.pi * (t - self.BAND) / 1.5 - math.pi / 2)
            g.rect_stroke(xa - 4, y_top, xb - xa + 8, y_bot - y_top, C('oxide_bright', (0.22 + 0.2 * pul) * a_b), 20.0, radius=26)
            g.rect_stroke(xa - 4, y_top, xb - xa + 8, y_bot - y_top, C('oxide_bright', 0.95 * a_b), 4.0, radius=26)
        # ---- the outlines draw on, over the pictures, from the top down
        e_k = seg(t, *self.EDGE, IN_OUT)
        if e_k > 0:
            rows = np.arange(self.VR1 - 1, self.VR0 - 1, -1)
            n_show = int(round(e_k * len(rows)))
            if n_show >= 2:
                r = rows[:n_show]
                a_r = seg(t, self.EDGE[0], self.EDGE[0] + 0.25, OUT)
                for p, keys in ((0, ('o',)), (1, ('h',)), (2, ('c', 'h'))):
                    k, ps, A, B = self.geo(p, t)
                    for key in keys:
                        colr = 'chalk' if key in ('o', 'c') else 'oxide_bright'
                        e = np.array([self.edge[key][rr - self.R0] for rr in r])
                        x = A + (e - 340) * ps
                        yy = B - (r - 240) * ps
                        pts = np.stack([x, yy], -1)
                        if key == keys[0]:
                            g.polyline(pts, C('ground', 0.5 * a_r), 10.0)
                        g.polyline(pts, C(colr, 0.96 * a_r), 5.0)
                        if key == keys[-1]:
                            g.circle((x[-1], yy[-1]), 7.0, C(colr, a_r))
        # ---- a bright window runs down the two outlines that agree (Hewn, and the real render)
        a_w = seg(t, self.WIN[0], self.WIN[1], IN_OUT)
        if 0 < a_w < 1:
            rows = np.arange(self.VR1 - 1, self.VR0 - 1, -1)
            n = len(rows)
            cen = a_w * (n + 16) - 8
            i0, i1 = int(max(0, math.floor(cen - 8))), int(min(n, math.ceil(cen + 8)))
            fade = math.sin(math.pi * a_w) ** 0.5
            if i1 - i0 >= 2:
                r = rows[i0:i1]
                for p in (1, 2):
                    k, ps, A, B = self.geo(p, t)
                    e = np.array([self.edge['h'][rr - self.R0] for rr in r])
                    pts = np.stack([A + (e - 340) * ps, B - (r - 240) * ps], -1)
                    g.polyline(pts, C('oxide_bright', 0.35 * fade), 26, blur=10.0)
                    g.polyline(pts, C('chalk', 0.95 * fade), 6.0)
        # ---- reference : where the smooth edge is, through the other pictures
        a_ref = seg(t, self.EDGE[1] - 0.1, self.EDGE[1] + 0.5, OUT)
        if a_ref > 0:
            for p in (1, 2):
                k, ps, A, B = self.geo(p, t)
                xr = A + (349 - 340) * ps
                y0 = B - (self.VR1 - 1 - 240 + 0.5) * ps
                g.polyline(np.array([[xr, y0 - 16], [xr, y0 + self.nR * ps + 16]]), C('chalk', 0.5 * a_ref), 2.4, dash=(10, 10))
        # ---- labels : each sits above its row, then rises with the top edge of its picture as the rows ripple in
        lab = (('Ordinary parallax', 'chalk'), ('Hewn', 'oxide_bright'), ('Real render', 'chalk'))
        for p in (0, 1, 2):
            if p == 2 and t < self.RENDER[0]:
                continue
            k, ps, A, B = self.geo(p, t)
            a = seg(t, 0.25 + 0.2 * p, 0.7 + 0.2 * p, OUT) if p < 2 else seg(t, self.RENDER[0], self.RENDER[0] + 0.45, OUT)
            t_r0 = self.RIPPLE[0] if p < 2 else self.RENDER[0] + 0.22
            x0 = A + (lerp(self.S1[0], self.VC0, seg(t, t_r0, t_r0 + 0.5, IN_OUT)) - 340) * ps
            n_up = max(0.0, min(float(self.VR1 - 1 - 240), (t - t_r0) / 0.016 + 1.0))
            yl = B - (n_up + 0.5) * ps - 36
            g.text(lab[p][0], x0, yl + (1 - a) * 16, self.fd, C(lab[p][1], a), 'l')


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
        print('row 240, outline crossing (check_port definition, pixel columns): ordinary %.4f  hewn %.4f  render (Cycles alpha) %.4f' % (
            A.edge['o'][r], A.edge['h'][r], A.edge['c'][r]))
        meta = A.D.meta
        print('   check_port on the full row : plain %.4f  hewn %.4f   (cache/meta.json; Cycles %.4f)' % (
            meta['crossing_plain'][0], meta['crossing_hewn'][0], meta['cycles']['crossing_row'][0]))
        assert abs(A.edge['h'][r] - meta['crossing_hewn'][0]) < 0.05, 'outline panel crossing differs from check_port'
        assert abs(A.edge['c'][r] - meta['cycles']['crossing_row'][0]) < 0.05
        assert abs(A.edge['o'][r] - meta['crossing_plain'][0]) < 0.05
        rs = slice(A.VR0 - A.R0, A.VR1 - A.R0)
        d = np.abs(A.edge['h'][rs] - A.edge['c'][rs])
        print('over the %d rows shown : |hewn - render| outline  median %.3f  p95 %.3f  max %.3f px;  hewn outline from %.1f to %.1f;  '
              'ordinary %.1f..%.1f' % (len(d), np.median(d), np.percentile(d, 95), d.max(), A.edge['h'][rs].min(), A.edge['h'][rs].max(),
                                       A.edge['o'][rs].min(), A.edge['o'][rs].max()))
        print('coverage MAE port vs Cycles over the block: %.5f ; exposure lift of the render panel x%.1f' % (np.abs(A.cov_h - A.cov_c).mean(), A.exposure))
        print('first slip on the row (hewn): pixel %d ; ordinary : pixel %d' % (
            A.C0 + int(np.argmax(A.cov_h[r] < 0.5)), A.C0 + int(np.argmax(A.cov_o[r] < 0.5))))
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
                     note='taps = a pixel of the slice row fills with stone, whooshes = a pixel turns to sky (columns where the two '
                          'panels differ or the line leaves the post), then the cues of the zoom-out and of the outlines')
        print('wrote', bj)


if __name__ == '__main__':
    main()
