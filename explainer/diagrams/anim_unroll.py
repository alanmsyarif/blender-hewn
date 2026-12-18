"""Follow-up : seen from the surface, the line of sight curves up and out.

The post is unrolled (the circle straightens into a flat surface line, the stones hang below it, the lines of sight bend into
arches). Two ends, both computed :
  * world end   : the straight line of sight against the carved ring (exact 2D geometry, as in anim_world);
  * surface end : the shader's own ray, depth(t) = c t - q t^2 / 2 along the UV path, from hewn_ray.ray_setup (the same c, q and
                  UV velocity the port marches), against the same height map.
In between, the bending map B(kappa) turns the polar frame (arc length x, depth d) into a circle of curvature kappa. The small
difference between the two ends (the shader's first-order model against exact geometry) is blended in with kappa.
The ordinary parallax line is the same ray with q = 0 (hewn_ray.trace(curvature=False)).

    python anim_unroll.py --still 8 [--out F] [--scale 0.5] | --sheet 1,3,... | --video | --verify
"""
import argparse
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hdraw import (C, Gfx, Fonts, Writer, Beats, RGB, mix, lerp, clamp01, seg, IN_OUT, OUT, IN, SOFT_IO, back_out)  # noqa: E402
from scene_world import WorldScene  # noqa: E402
from world_view import lift, BODY  # noqa: E402

FPS = 30
W, H = 3840, 2160
CAP = 0.18 * H
SKY = RGB['sky']
MM_PER_TEX = None  # set from the scene


def bend(x, d, kappa, R):
    """Polar bending map : arc length x and depth d -> plane (mm), the pole at the origin, y up. kappa 1 = the post, 0 = flat."""
    if kappa < 1e-5:
        return np.stack([x, -d], -1)
    rho = R / kappa
    phi = kappa * x / R
    return np.stack([(rho - d) * np.sin(phi), (rho - d) * np.cos(phi) - rho], -1)


class UnrollScene:
    LINES = list(range(340, 347))
    HERO = (341, 343)

    def __init__(self):
        S = self.S = WorldScene()
        D = S.D
        self.R, self.depth = S.R, S.depth
        R = self.R
        self.mm_tex = 2 * math.pi * R / D.uv_scale[0]  # mm per texture unit along the ring (u)
        # ---- the stones, unrolled : x = R (theta + rot) from the pole, d = R - r
        th = S.ring_theta
        phi = (th + S.rot + math.pi) % (2 * math.pi) - math.pi
        o = np.argsort(phi)
        x = R * phi[o]
        keep = np.abs(x) < 240.0
        self.tx, self.td = x[keep], (R - S.ring_r[o])[keep]
        self.tcol = S.ring_col[o][keep]
        # ---- lines of sight
        self.curves = {}
        for i in self.LINES:
            self.curves[i] = self.build_line(i)

    def terrain_d(self, x):
        return np.interp(x, self.tx, self.td)

    def build_line(self, i):
        S, R = self.S, self.R
        k = S.pix_index[i]
        tr = S.tr_hewn
        ray = tr['ray']
        c, q, tmax = float(ray['c'][k]), float(ray['q'][k]), float(ray['t_max'][k])
        vel = np.asarray(ray['vel_tex'][k], float)
        # exact line in the rotated frame, as polar (x, d)
        o = S.rotated(S.cam)
        dv = S.rotated(S.d[i])
        t_in, t_out = float(S.t_in[i]), float(S.t_out[i])
        t_c = -float(o @ dv)
        L = 215.0
        ts = np.unique(np.concatenate([np.linspace(t_c - L, t_in, 160, endpoint=False), np.linspace(t_in, t_out, 480),
                                       np.linspace(t_out, t_c + L, 160)[1:]]))
        p = o + ts[:, None] * dv
        xe = R * np.arctan2(p[:, 0], p[:, 1])
        de = R - np.hypot(p[:, 0], p[:, 1])
        u = (ts - t_in) / (t_out - t_in)  # 0 at the entry, 1 at the exit
        # the shader's ray on the same parameter u in [0, 1] : same entry point, depth(t) = c t - q t^2 / 2
        sm = np.clip(u, 0.0, 1.0)
        x_entry = float(np.interp(t_in, ts, xe))
        xs = x_entry + sm * vel[0] * self.mm_tex
        ds = (c * tmax * sm - 0.5 * q * (tmax * sm) ** 2) * 1000.0
        # outside the post the exact line is kept, shifted by the exit's offset so the curve stays continuous
        xe_in = np.interp(t_in + sm * (t_out - t_in), ts, xe)
        de_in = np.interp(t_in + sm * (t_out - t_in), ts, de)
        delta = np.stack([xs - xe_in, ds - de_in], -1)
        delta[u < 0] = 0.0
        delta[u > 1] = np.array([(x_entry + vel[0] * self.mm_tex) - float(np.interp(t_out, ts, xe)), 0.0])
        hit = bool(S.alpha_hewn[i] > 0.5)
        x_exit_exact = float(np.interp(t_out, ts, xe))
        return dict(i=i, k=k, ts=ts, u=u, xe=xe, de=de, delta=delta, hit=hit, x_exit_exact=x_exit_exact,
                    x_exit_model=x_entry + vel[0] * self.mm_tex, c=c, q=q, tmax=tmax, vel=vel, x_entry=x_entry,
                    s_port=float(tr['s'][k]), found=float(tr['found'][k]))

    def pts(self, i, w):
        """The line of sight at blend weight w (1 = the shader's model, 0 = exact world line) : (n, 2) of (x, d)."""
        cv = self.curves[i]
        return np.stack([cv['xe'], cv['de']], -1) + w * cv['delta']

    def model_pts(self, i, s):
        """The shader's ray at ray fractions s : (x, d)."""
        cv = self.curves[i]
        s = np.asarray(s, float)
        return np.stack([cv['x_entry'] + s * cv['vel'][0] * self.mm_tex, (cv['c'] * cv['tmax'] * s - 0.5 * cv['q'] * (cv['tmax'] * s) ** 2) * 1000.0], -1)

    def crossing(self, pts):
        """First point of a curve inside the stone : (index fraction, x, d) or None."""
        dt = self.terrain_d(pts[:, 0])
        inside = pts[:, 1] >= dt
        # only the part that is under the mesh surface counts
        inside &= pts[:, 1] > 0
        if not inside.any():
            return None
        j = int(np.argmax(inside))
        if j == 0:
            return pts[0]
        f0, f1 = pts[j - 1, 1] - dt[j - 1], pts[j, 1] - dt[j]
        a = f0 / (f0 - f1) if f1 != f0 else 1.0
        return pts[j - 1] * (1 - a) + pts[j] * a

    def plain(self, i):
        """Ordinary parallax in the surface frame : the same ray with q = 0 (hewn_ray.trace(curvature=False)). Returns the
        entry (x, 0), the hit (x, d) and the straight segment's end point."""
        S = self.S
        k = S.pix_index[i]
        tr = S.tr_plain
        ray = tr['ray']
        vel = np.asarray(ray['vel_tex'][k], float)
        s = float(tr['s'][k])
        A = float(ray['A'][k])
        x0 = self.curves[i]['x_entry']
        hit = np.array([x0 + s * vel[0] * self.mm_tex, s * A * self.depth])
        end = np.array([x0 + 1.0 * vel[0] * self.mm_tex, A * self.depth])
        return dict(entry=np.array([x0, 0.0]), hit=hit, end=end, s=s, found=float(tr['found'][k]),
                    colour=S.col_plain[i])

    def verify(self):
        """The surface end against the port (numbers for the report)."""
        S = self.S
        out = {}
        for i in self.LINES:
            cv = self.curves[i]
            s = np.linspace(0, 1, 6001)
            m = self.model_pts(i, s)
            cr_idx = np.where((m[:, 1] >= self.terrain_d(m[:, 0])) & (m[:, 1] > 0))[0]
            s_model = float(s[cr_idx[0]]) if len(cr_idx) else None
            port_hit = cv['found'] > 0.5
            ok = (s_model is not None) == port_hit
            if s_model is not None and port_hit:
                ok = ok and abs(s_model - cv['s_port']) < 4e-3
            out[i] = dict(port_hit=port_hit, model_hit=s_model is not None, s_model=s_model, s_port=cv['s_port'] if port_hit else None, ok=bool(ok))
            # the two ends of the morph against each other
            d_xy = np.abs(cv['delta'][(cv['u'] >= 0) & (cv['u'] <= 1)])
            out[i]['max_end_gap_mm'] = float(np.hypot(d_xy[:, 0], d_xy[:, 1]).max())
        return out


# ------------------------------------------------------------------------ the animation


class UnrollAnim:
    T_LINES = 0.5  # lines of sight come in (world)
    UNROLL = (3.1, 5.9)
    DOTS = 6.15
    ORDINARY = (8.0, 9.2)
    PUSH = (10.4, 12.2)
    END = 14.3
    SC = 25.0

    def __init__(self):
        self.U = U = UnrollScene()
        self.S = U.S
        self.R = U.R
        self.anchor = (1920.0, 700.0)
        self.beats = Beats(FPS)
        self.fd = Fonts.get('display', 72)
        self.fu = Fonts.get('ui', 58)
        ring_c = [C(lift(c)) for c in U.tcol]
        self.ring_top = ring_c
        self.ring_bot = [C(mix(tuple(lift(c)), BODY, 0.9)) for c in U.tcol]
        # which curves are emphasised
        self.ordered = [i for i in U.LINES if i not in U.HERO] + list(U.HERO)
        # schedule : line i enters from the left at t0 + n * 0.1 ; speed in px/s
        self.t_fire = {i: self.T_LINES + 0.11 * n for n, i in enumerate(U.LINES)}
        self.speed = 4200.0
        self.land = {}
        # world end : the head runs along the exact curve; the beat is when it lands (tap) or passes the pole (whoosh)
        pts = {i: U.pts(i, 0.0) for i in U.LINES}
        for i in U.LINES:
            cr = U.crossing(pts[i])
            xs_px = self.px(bend(pts[i][:, 0], pts[i][:, 1], 1.0, self.R), 1.0)
            if cr is not None:
                kind, xl = 'tap', self.px(bend(np.array([cr[0]]), np.array([cr[1]]), 1.0, self.R), 1.0)[0, 0]
            else:
                kind, xl = 'whoosh', self.anchor[0]
            run = xl - (-60.0)
            self.land[i] = (kind, snap(self.t_fire[i] + max(run, 1.0) / self.speed))
            self.beats.add(kind, self.land[i][1], pixel=int(i), wave='world')
        self.t_hit_pop = self.land[341][1]
        for t, name in ((self.UNROLL[0], 'the post unrolls'), (self.DOTS, 'the checks along the line'), (self.ORDINARY[0], 'ordinary parallax line'),
                        (self.PUSH[0], 'push in on the near miss')):
            self.beats.add('cue', snap(t), name=name)
        self.beats.add('tap', snap(self.ORDINARY[1] + 0.25), pixel=341, wave='ordinary')
        self.beats.add('tap', snap(self.ORDINARY[1] + 0.35), pixel=343, wave='ordinary')
        self.beats.add('whoosh', snap(self.UNROLL[1] + 0.2), pixel=343, wave='surface (the line curves out)')
        # focus of the final push : the closest approach of the 342 arch to the stones
        m = U.pts(343, 1.0)
        dt = U.terrain_d(m[:, 0])
        inn = (m[:, 1] > 0)
        gap = np.where(inn, dt - m[:, 1], 1e9)
        j = int(np.argmin(gap))
        self.near = m[j].copy()
        self.gap_mm = float(gap[j])

    # ---- view ------------------------------------------------------------------------------------------------------
    def view(self, t):
        k = seg(t, *self.PUSH, IN_OUT)
        sc = math.exp(lerp(math.log(self.SC), math.log(52.0), k))
        # focus : the pole -> the near miss (in plane mm at kappa = 0)
        fx = lerp(0.0, float(self.near[0]), k)
        fy = lerp(0.0, -float(self.near[1]), k)
        return sc, np.array([fx, fy])

    def kappa(self, t):
        return 1.0 - seg(t, *self.UNROLL, IN_OUT)

    def px(self, xy, kappa, view=None):
        sc, f = view if view is not None else (self.SC, np.zeros(2))
        return np.stack([self.anchor[0] + (xy[..., 0] - f[0]) * sc, self.anchor[1] - (xy[..., 1] - f[1]) * sc], -1)

    # ---- drawing ---------------------------------------------------------------------------------------------------
    def draw(self, g, t):
        U, R = self.U, self.R
        kap = self.kappa(t)
        view = self.view(t)
        sc = view[0]
        g.clear(C('ground'))
        P = lambda x, d: self.px(bend(np.asarray(x, float), np.asarray(d, float), kap, R), kap, view)  # noqa: E731
        # ---- stones : body, skin, outline
        tx, td = U.tx, U.td
        top = P(tx, td)
        deep = P(tx, np.full_like(tx, 75.0))
        g.polygon(np.vstack([top, deep[::-1]]), C(BODY))
        skin = P(tx, td + 6.0)
        g.vertices_strip(top, skin, self.ring_top, self.ring_bot)
        g.polyline(top, C('chalk', 0.6), 2.6 * max(1.0, sc / 25.0) ** 0.3)
        # ---- the smooth surface
        xs = np.linspace(tx[0], tx[-1], 400)
        g.polyline(P(xs, np.zeros_like(xs)), C('muted', 0.55), 2.4, dash=(14, 12))
        # ---- the ordinary parallax line (surface frame only)
        self.draw_ordinary(g, t, kap, P, view)
        # ---- lines of sight
        w = 1.0 - kap  # blend of the two ends
        for i in self.ordered:
            self.draw_line(g, t, i, kap, w, P, view)
        self.draw_labels(g, t, kap, P, view)

    def draw_line(self, g, t, i, kap, w, P, view):
        U = self.U
        hero = i in U.HERO
        cv = U.curves[i]
        if t < self.t_fire[i]:
            return
        kind, t_land = self.land[i]
        pts = U.pts(i, w)
        scr = P(pts[:, 0], pts[:, 1])
        col = 'chalk' if kind == 'tap' else 'oxide_bright'
        width = 5.0 if hero else 3.0
        alpha = 1.0 if hero else 0.55
        cr = U.crossing(pts)
        if kind == 'tap' and cr is not None:
            j_hit = int(np.argmax((pts[:, 1] >= U.terrain_d(pts[:, 0])) & (pts[:, 1] > 0)))
            seg_pts = np.vstack([scr[:j_hit], P(np.array([cr[0]]), np.array([cr[1]]))])
        else:
            seg_pts = scr
        t_head_end = t_land if kind == 'tap' else snap(self.t_fire[i] + (3900.0 + 60.0) / self.speed)
        if t < t_head_end and kap > 0.999:
            head_x = -60.0 + (t - self.t_fire[i]) * self.speed
            seg_pts = seg_pts[seg_pts[:, 0] <= head_x]
            if len(seg_pts) < 2:
                return
            g.polyline(seg_pts, C(col, alpha * 0.9), width)
            h = seg_pts[-1]
            a2 = seg_pts[max(len(seg_pts) - 70, 0)]
            g.linear_gradient_line(a2, h, C(col, 0.0), C(col, 0.95), width * 1.5)
            g.circle(h, 7.0 + (3 if kind == 'whoosh' else 0), C('chalk' if kind == 'tap' else 'oxide_bright'))
            if kind == 'whoosh':
                g.circle(h, 20.0, C(col, 0.3), blur=9.0)
            return
        g.polyline(seg_pts, C(col, alpha * 0.9), width)
        if kind == 'whoosh':
            g.polyline(scr, C('oxide_bright', 0.13 * alpha), width * 3.6, cap='butt')
        if kind == 'tap' and cr is not None:
            age = t - t_land
            c_px = P(np.array([cr[0]]), np.array([cr[1]]))[0]
            if age >= 0:
                g.circle(c_px, (11.0 if hero else 8.0) * back_out(age / 0.2, 3.4), C('chalk'))
                rk = clamp01(age / 0.42)
                if rk < 1:
                    g.ring(c_px, 14.0 + 44.0 * OUT(rk), C('chalk', 0.7 * (1 - rk)), 3.0)
        # where the arch comes back out : sky shows
        if kind == 'whoosh' and hero and i == 343 and kap < 0.999:
            ex = np.array([cv['x_exit_exact'] + w * (cv['x_exit_model'] - cv['x_exit_exact'])])
            ex_px = P(ex, np.array([0.0]))[0]
            a = seg(t, self.UNROLL[1] - 0.6, self.UNROLL[1], OUT) * (1 - seg(t, self.PUSH[0] + 0.8, self.PUSH[1]))
            if a > 0:
                g.circle(ex_px, 19.0 * a, C(SKY, 0.95 * a))
                g.circle(ex_px, 40.0 * a, C(SKY, 0.25 * a), blur=14.0)
        # the checks along the ray (subtle, unlabelled)
        if hero and t >= self.DOTS and w > 0.98:
            s_k = (np.arange(1, 33)) / 32.0
            m = U.model_pts(i, s_k)
            n_on = int(clamp01((t - self.DOTS) / 0.9) * 32)
            stop = 32
            if kind == 'tap':
                inside = (m[:, 1] >= U.terrain_d(m[:, 0])) & (m[:, 1] > 0)
                if inside.any():
                    stop = int(np.argmax(inside)) + 1
            for j in range(min(n_on, stop)):
                age = t - (self.DOTS + 0.9 * (j + 1) / 32.0)
                p = P(m[j:j + 1, 0], m[j:j + 1, 1])[0]
                r = 6.0 * (1.0 if age > 0.25 else back_out(max(age, 0) / 0.25, 3.0))
                g.circle(p, r, C('chalk' if kind == 'tap' else 'oxide_bright', 0.55))

    def draw_ordinary(self, g, t, kap, P, view):
        if kap > 0.001:
            return
        a = seg(t, *self.ORDINARY, OUT)
        if a <= 0:
            return
        U = self.U
        for i, hold in ((341, 0.0), (343, 0.12)):
            pl = U.plain(i)
            k = clamp01((t - self.ORDINARY[0] - hold) / (self.ORDINARY[1] - self.ORDINARY[0]))
            k = IN_OUT(k)
            e, h = pl['entry'], pl['hit']
            p1 = e + (h - e) * k
            g.line(P(np.array([e[0]]), np.array([e[1]]))[0], P(np.array([p1[0]]), np.array([p1[1]]))[0], C('muted', 0.95), 4.0)
            if k >= 1.0:
                age = t - (self.ORDINARY[1] + hold)
                hp = P(np.array([h[0]]), np.array([h[1]]))[0]
                col = lift(pl['colour'])
                g.circle(hp, 13.0 * back_out(age / 0.22, 3.2), C(col))
                g.ring(hp, 13.0 * back_out(age / 0.22, 3.2), C('chalk', 0.9), 3.0)

    def draw_labels(self, g, t, kap, P, view):
        U = self.U
        a_h = seg(t, self.UNROLL[1] + 0.2, self.UNROLL[1] + 0.7, OUT) * (1 - seg(t, self.PUSH[0] + 0.4, self.PUSH[0] + 0.9))
        if a_h > 0.01 and kap < 0.01:
            # the accent arch's right shoulder
            cv = U.curves[343]
            pts = U.pts(343, 1.0)
            j = int(np.argmin(np.abs(pts[:, 0] - 62.0)))
            p = P(pts[j:j + 1, 0], pts[j:j + 1, 1])[0]
            g.text('Hewn', p[0] + 30, p[1] - 70 + (1 - a_h) * 16, self.fd, C('oxide_bright', a_h), 'l')
        a_o = seg(t, self.ORDINARY[0], self.ORDINARY[0] + 0.6, OUT) * (1 - seg(t, self.PUSH[0] + 0.2, self.PUSH[0] + 0.7))
        if a_o > 0.01 and kap < 0.01:
            pl = U.plain(343)
            p = P(np.array([pl['hit'][0]]), np.array([pl['hit'][1]]))[0]
            wt = self.fd.measureText('Ordinary parallax')
            xr, yb = p[0] - 90, p[1] + 110 + (1 - a_o) * 16
            g.rect(xr - wt - 26, yb - 62, wt + 52, 92, C('ground', 0.92 * a_o), radius=16)
            g.text('Ordinary parallax', xr, yb, self.fd, C('chalk', a_o), 'r')
        # the near miss : the sky shows through the gap between the arch and the stone
        a_n = seg(t, self.PUSH[0] + 0.5, self.PUSH[1] + 0.2, OUT)
        if a_n > 0.01 and kap < 0.001:
            pts = U.pts(343, 1.0)
            xs = np.linspace(self.near[0] - 16.0, self.near[0] + 22.0, 90)
            da = np.interp(xs, pts[:, 0], pts[:, 1])
            dtt = U.terrain_d(xs)
            ok = (da < dtt - 0.02) & (dtt - da < 2.6)
            j0 = int(np.argmin(np.where(ok, dtt - da, 1e9)))
            lo = j0
            while lo > 0 and ok[lo - 1]:
                lo -= 1
            hi = j0
            while hi < len(ok) - 1 and ok[hi + 1]:
                hi += 1
            sel = np.arange(lo, hi + 1)
            if len(sel) > 3:
                wgt = np.sin(np.linspace(0.0, math.pi, len(sel))) ** 0.7  # a lens : the gap closes at both ends
                top = P(xs[sel], dtt[sel] - (dtt[sel] - da[sel]) * wgt)
                bot = P(xs[sel], dtt[sel])
                pul = 0.5 + 0.5 * math.sin(2 * math.pi * (t - self.PUSH[1]) / 1.6)
                g.polygon(np.vstack([top, bot[::-1]]), C(SKY, (0.20 + 0.16 * pul) * a_n))
                g.polygon(np.vstack([top, bot[::-1]]), C(SKY, 0.35 * a_n), blur=10.0)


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
    A = UnrollAnim()
    if args.verify:
        v = A.U.verify()
        for i, r in v.items():
            print(i, r)
        print('near miss gap (mm) between the 342 arch and the stones:', round(A.gap_mm, 3), ' at x =', round(float(A.near[0]), 2))
    if args.still is not None:
        g = render_still(A, args.still, args.scale)
        out = args.out or os.path.join(HERE, 'out', f'unroll_{args.still:05.2f}.png')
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
        out = args.out or os.path.join(HERE, 'out', 'sheet_unroll.png')
        sheet.save(out)
        print('wrote', out, sheet.size)
    if args.video:
        out = args.out or os.path.join(HERE, 'out', 'unroll.mp4')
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
        A.beats.dump(bj, piece='unroll', size=[W, H], duration_s=n / FPS, frames=n, caption_safe_band_px=[0, int(CAP)],
                     note='taps = a line of sight lands on stone, whooshes = a line comes back out and the sky shows')
        print('wrote', bj)


if __name__ == '__main__':
    main()
