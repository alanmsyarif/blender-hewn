"""The hero animation : lines of sight reach the post, ordinary parallax stops every one on stone, Hewn lets the ones at the edge
slip past. Landscape 3840x2160 and a recomposed portrait 1080x1920 (YouTube Short). Every line, every verdict and every stone
colour comes from the port (scene_world -> hewn_ray) on the real height map; see scene_world.WorldScene.verify().

    python anim_world.py --still 15.0 [--portrait] [--out FILE] [--scale 0.5]
    python anim_world.py --sheet 0,3,6,9,12,15 [--portrait] [--out FILE]      contact sheet of stills
    python anim_world.py --video [--portrait] [--scale 0.5] [--out FILE]      MP4 + beats.json
"""
import argparse
import math
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from hdraw import (C, Gfx, Fonts, Writer, Beats, PAL, RGB, mix, lerp, clamp01, seg, IN_OUT, OUT, IN, SOFT_IO, back_out, pulse)  # noqa: E402
from scene_world import WorldScene  # noqa: E402
from world_view import View, Post, lift, BODY  # noqa: E402

FPS = 30
SKY = RGB['sky']
SPEED_PX = 6200.0  # head speed on screen, px/s at 4K


def snap_up(t):
    """The first frame time at or after t (so beats and pictures agree to the frame)."""
    return math.ceil(t * FPS - 1e-6) / FPS


# ------------------------------------------------------------------------ layouts


class Layout:
    def __init__(self, portrait, S):
        self.portrait = portrait
        self.S = S
        if not portrait:
            self.W, self.H = 3840, 2160
            self.k = 1.0  # size factor of strokes and type against the 4K landscape frame
            self.fk = 1.0
            self.cap = 0.18 * self.H
            self.wide = View(1.45, 0.0, (-1900.0, 0.0), (190.0, 1275.0))
            self.zoom_scale = 25.0
            self.zoom_anchor = (3300.0, 900.0)
            self.col_ord, self.col_hewn = 100.0, 780.0  # along-axis position (x) of the columns' left edge
            self.col_w, self.col_gap = 72.0, 2.5
            self.lines = (332, 356)
        else:
            self.W, self.H = 1080, 1920
            self.k = 0.52
            self.fk = 0.78
            self.cap = 0.18 * self.H
            self.wide = View(0.62, 0.0, (-760.0, 0.0), (540.0, 1105.0), portrait=True)
            self.zoom_scale = 14.0
            self.zoom_anchor = (880.0, 1735.0)
            self.col_ord, self.col_hewn = 392.0, 514.0  # y of the rows' top edge
            self.col_w, self.col_gap = 34.0, 1.2
            self.lines = (338, 356)
        rot = S.rot
        self.zoom = View(self.zoom_scale, rot, (0.0, S.R), self.zoom_anchor, portrait=portrait)
        c, s = math.cos(rot), math.sin(rot)
        self.target = np.array([-S.R * s, S.R * c])  # the scene point that the rotation puts at (0, R) : the edge of the post
        self.wide_target_px = self.wide.px(self.target)
        self.zoom_target_px = np.array(self.zoom_anchor, float)
        self.ax = 1 if portrait else 0  # screen axis the lines run along
        self.far = (self.H if portrait else self.W) + 420.0


def view_at(L, k):
    """Camera push-in : k 0 (wide) -> 1 (zoomed on the edge). Log scale, linear angle, the target of the dive held steady."""
    w, z = L.wide, L.zoom
    s = math.exp(lerp(math.log(w.s), math.log(z.s), k))
    rot = lerp(w.rot, z.rot, k)
    tgt_px = np.array(L.wide_target_px) * (1 - k) + np.array(L.zoom_target_px) * k
    v = View(s, rot, (0, 0), (0, 0), portrait=L.portrait)
    v.f = v.rotated(L.target)
    v.a = tgt_px
    return v


def line_param_at_along(S, view, i, along_px):
    """Parameter t (mm from the camera) at which line i reaches the screen coordinate 'along_px' on the lines' main axis."""
    o = view.rotated(S.cam)
    d = view.rotated(S.d[i])
    x_target = view.f[0] + ((along_px - view.a[1]) if view.portrait else (along_px - view.a[0])) / view.s
    return (x_target - o[0]) / d[0]


def cross_at_along(S, view, i, along_px):
    """Screen coordinate across the main axis (y in landscape, x in portrait) of line i where it meets 'along_px'."""
    t = line_param_at_along(S, view, i, along_px)
    p = view.px(S.point_on_line(i, t))
    return (p[0] if view.portrait else p[1]), t


class Event:
    __slots__ = ('i', 'wave', 'kind', 't_fire', 't_land', 't_verdict', 'start_mm', 'end_mm', 'speed', 'flavour', 'colour', 'view')

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class WorldAnim:
    T_CAMERA = 0.35
    W0 = 0.9  # first lines of sight
    PUSH = (3.55, 5.75)
    ORD0 = 6.15
    HEWN0 = 10.0
    LAUNCH_GAP = 16.0  # px between a column and the start of its lines

    def __init__(self, portrait=False):
        self.S = S = WorldScene()
        self.L = L = Layout(portrait, S)
        self.post = Post(S)
        self.fw = lambda name, size: Fonts.get(name, size * L.fk)
        self.events = []
        self.beats = Beats(FPS)
        self.build_events()

    # ---- schedule -----------------------------------------------------------------------------------------------------
    def launch_along(self, wave):
        L = self.L
        return (L.col_ord if wave == 1 else L.col_hewn) + L.col_w + self.LAUNCH_GAP

    def build_events(self):
        S, L = self.S, self.L
        zoom, wide = L.zoom, L.wide
        ev = self.events
        tgt_wide = L.wide_target_px[L.ax]
        tgt_zoom = L.zoom_target_px[L.ax]
        # ---- wave 0 : wide, a few lines from the camera
        w0 = [70, 130, 190, 250, 296, 322, 334, 341, 344, 347, 352, 360] if not L.portrait else [90, 190, 280, 322, 338, 341, 345, 348, 353, 360]
        t = self.W0
        spd = SPEED_PX * L.k / wide.s
        for i in w0:
            if np.isfinite(S.t_stone[i]):
                kind, end = 'tap', float(S.t_stone[i])
            else:
                kind, end = 'whoosh', line_param_at_along(S, wide, i, L.far)
            t_land = snap_up(t + end / spd)
            t_ver = t_land if kind == 'tap' else snap_up(t + line_param_at_along(S, wide, i, tgt_wide) / spd)
            flav = 'edge' if 342 <= i <= 348 else ('sky' if i >= 349 else 'stone')
            ev.append(Event(i=i, wave=0, kind=kind, t_fire=t, t_land=t_land, t_verdict=t_ver, start_mm=0.0, end_mm=end, speed=spd,
                            flavour=flav, colour=None, view=wide))
            t += 0.115
        # ---- waves 1 (ordinary parallax) and 2 (Hewn) in the zoomed view
        spd = SPEED_PX * L.k / zoom.s
        for wave, t0 in ((1, self.ORD0), (2, self.HEWN0)):
            along = self.launch_along(wave)
            for n, i in enumerate(range(*L.lines)):
                t_edge = line_param_at_along(S, zoom, i, along)
                tf = t0 + n * (2.0 / FPS)
                if wave == 1:
                    if S.mesh_hit[i]:
                        kind, end, flav = 'tap', float(S.t_in[i]), 'smooth'
                    else:
                        kind, flav, end = 'whoosh', 'sky', line_param_at_along(S, zoom, i, L.far)
                else:
                    if np.isfinite(S.t_stone[i]):
                        kind, end, flav = 'tap', float(S.t_stone[i]), 'stone'
                    else:
                        kind, end = 'whoosh', line_param_at_along(S, zoom, i, L.far)
                        flav = 'edge' if i <= 348 else 'sky'
                col = S.col_plain[i] if wave == 1 else S.col_hewn[i]
                t_land = snap_up(tf + (end - t_edge) / spd)
                t_ver = t_land if kind == 'tap' else snap_up(tf + (line_param_at_along(S, zoom, i, tgt_zoom) - t_edge) / spd)
                ev.append(Event(i=i, wave=wave, kind=kind, t_fire=tf, t_land=t_land, t_verdict=t_ver, start_mm=t_edge, end_mm=end,
                                speed=spd, flavour=flav, colour=col, view=zoom))
        # ---- beats : a tap when a line lands on stone, a whoosh when one slips past the edge of the post
        names = ['intro', 'ordinary', 'hewn']
        for e in ev:
            self.beats.add('tap' if e.kind == 'tap' else 'whoosh', e.t_verdict, pixel=int(e.i), wave=names[e.wave],
                           edge=bool(e.flavour == 'edge'))
        self.t_payoff = max(e.t_verdict for e in ev if e.wave == 2 and e.flavour == 'edge') + 0.12
        self.t_last = max(e.t_land for e in ev if e.wave == 2)
        self.T_BAND = snap_up(self.t_payoff)
        self.END = snap_up(self.T_BAND + 2.9)
        for t_c, name in ((self.T_CAMERA, 'camera in'), (self.PUSH[0], 'push in to the edge'), (self.ORD0 - 0.25, 'label: Ordinary parallax'),
                          (self.HEWN0 - 0.25, 'label: Hewn'), (self.T_BAND, 'the edge breaks : seven pixels turn to sky')):
            self.beats.add('cue', snap_up(t_c), name=name)

    # ---- drawing ------------------------------------------------------------------------------------------------------
    def view(self, t):
        return view_at(self.L, seg(t, *self.PUSH, IN_OUT))

    def head_state(self, e, t):
        """(param of the head, state) : 'before' | 'flying' | 'landed'"""
        if t < e.t_fire:
            return None, 'before'
        p = e.start_mm + (t - e.t_fire) * e.speed
        if p >= e.end_mm or (e.kind == 'tap' and t >= e.t_land):
            return e.end_mm, 'landed'
        return p, 'flying'

    def draw(self, g, t):
        L, S = self.L, self.S
        P = L.portrait
        g.clear(C('ground'))
        v = self.view(t)
        zoomed = seg(t, *self.PUSH, IN_OUT)
        self.draw_base_lines(g, v, t, zoomed)
        appear = seg(t, 0.0, 0.7, OUT)
        ordinary_phase = seg(t, self.ORD0 - 0.1, self.ORD0 + 0.3, OUT) * (1 - seg(t, self.HEWN0 - 0.1, self.HEWN0 + 0.4, IN_OUT))
        self.post.draw(g, v, mesh_alpha=0.55 * (1 - 0.6 * seg(t, self.HEWN0, self.HEWN0 + 0.6)) * appear,
                       mesh_solid=ordinary_phase, profile_alpha=0.6 * appear, wide=(v.s < 4.0))
        if appear < 1:
            g.polygon(np.array([[0, 0], [L.W, 0], [L.W, L.H], [0, L.H]]), C('ground', 1 - appear))
        cam_px = v.px(S.cam)
        cam_a = seg(t, self.T_CAMERA, self.T_CAMERA + 0.5, OUT) * (1 - zoomed)
        if cam_a > 0.01 and -200 < cam_px[L.ax] < (L.H if P else L.W):
            self.draw_camera(g, cam_px, cam_a, v)
        for e in self.events:
            self.draw_event(g, v, e, t)
        self.draw_band(g, v, t, fill=True)
        self.draw_columns(g, v, t)
        self.draw_band(g, v, t, fill=False)
        self.draw_labels(g, v, t)

    # ----
    def draw_camera(self, g, p, alpha, v):
        import skia
        k = self.L.k
        x, y = p
        w, h = 118 * k, 74 * k
        g.c.save()
        g.c.translate(float(x), float(y))
        if self.L.portrait:
            g.c.rotate(90.0)
        col = C('chalk', alpha)
        body = skia.Rect.MakeXYWH(-w * 0.55, -h / 2, w, h)
        g.c.drawRoundRect(body, 8 * k, 8 * k, Gfx.fill(C('elevated', alpha)))
        g.c.drawRoundRect(body, 8 * k, 8 * k, Gfx.stroke(col, 3.2 * k))
        g.c.drawPath(Gfx.path([(w * 0.45, -h * 0.28), (w * 0.95, -h * 0.5), (w * 0.95, h * 0.5), (w * 0.45, h * 0.28)], True), Gfx.stroke(col, 3.2 * k, join='round'))
        g.c.drawRoundRect(skia.Rect.MakeXYWH(-w * 0.35, -h / 2 - 12 * k, w * 0.3, 12 * k), 4 * k, 4 * k, Gfx.stroke(col, 3.2 * k))
        g.c.restore()

    def fired_at(self, t):
        """Lines that have been sent past the smooth surface by now (the intro wave or Hewn's wave)."""
        key = round(t * FPS)
        if getattr(self, '_fired_key', None) != key:
            self._fired_key = key
            self._fired = {e.i for e in self.events if e.wave in (0, 2) and t >= e.t_fire}
        return self._fired

    def draw_base_lines(self, g, v, t, zoomed):
        """The camera's whole fan as hairlines, under the post. Zoomed in, only the lines of the pixel columns remain and they
        start at the column that is about to fire them."""
        S, L = self.S, self.L
        P = L.portrait
        pitch_px = 1.25 * v.s
        near = clamp01((pitch_px - 5.0 * L.k) / (9.0 * L.k))
        appear = seg(t, self.T_CAMERA + 0.1, self.T_CAMERA + 0.9, OUT)
        ord_in = seg(t, self.ORD0 - 0.35, self.ORD0 + 0.1, OUT)
        hewn_in = seg(t, self.HEWN0 - 0.35, self.HEWN0 + 0.1, OUT)
        x_ord, x_hewn = self.launch_along(1), self.launch_along(2)
        fired = self.fired_at(t)
        lo, hi = L.lines
        for i in range(0, 470):
            in_range = lo - 4 <= i <= hi + 4
            a_fan = (0.12 + 0.04 * (1 - zoomed)) * (1 - zoomed) if i % 10 == 0 else 0.0
            a_near = 0.22 * near if in_range else 0.0
            a = max(a_fan, a_near) * appear
            if a < 0.01:
                continue
            t_end = line_param_at_along(S, v, i, L.far)
            if S.mesh_hit[i] and i not in fired:
                t_end = float(S.t_in[i])
            col = C('muted', 1.0)
            if in_range and near > 0.5:
                # three stretches : camera -> ordinary column -> Hewn column -> the rest
                stops = [0.0, line_param_at_along(S, v, i, x_ord), line_param_at_along(S, v, i, x_hewn), t_end]
                alphas = [a * (1 - ord_in), a * (1 - hewn_in), a]
                for (ta, tb), aa in zip(zip(stops[:-1], stops[1:]), alphas):
                    ta, tb = min(ta, t_end), min(tb, t_end)
                    if aa > 0.01 and tb > ta:
                        g.line(v.px(S.point_on_line(i, ta)), v.px(S.point_on_line(i, tb)), C('muted', aa), 1.8 * L.k + 0.4)
            else:
                g.line(v.px(S.point_on_line(i, 0.0)), v.px(S.point_on_line(i, t_end)), C('muted', a), 1.8 * L.k + 0.4)

    def draw_event(self, g, v, e, t):
        S, L = self.S, self.L
        if t < e.t_fire:
            return
        k = L.k
        wave_vis = 1.0
        if e.wave == 0:
            wave_vis = 1.0 - 0.8 * seg(t, self.PUSH[0], self.PUSH[1] - 0.8)
            if seg(t, self.PUSH[0], self.PUSH[1], IN_OUT) > 0.97:
                return
        if e.wave == 1:
            wave_vis = 1.0 - seg(t, self.HEWN0 - 0.1, self.HEWN0 + 0.5, IN_OUT)
        if wave_vis < 0.01:
            return
        p_head, state = self.head_state(e, t)
        flav = e.flavour
        col_main = {'smooth': 'chalk', 'stone': 'chalk', 'edge': 'oxide_bright', 'sky': 'slate'}[flav]
        width = (3.0 if e.wave else 2.4) * k + (0.4 if e.wave else 0)
        a_pt = v.px(S.point_on_line(e.i, e.start_mm))
        h_pt = v.px(S.point_on_line(e.i, p_head))
        base_a = (0.78 if flav != 'sky' else 0.55) * wave_vis
        if state == 'landed':
            g.line(a_pt, h_pt, C(col_main, base_a), width)
        else:
            trail_px = 560.0 * k
            dirv = h_pt - a_pt
            dist = float(np.linalg.norm(dirv))
            if dist > 1:
                u = dirv / dist
                tail = h_pt - u * min(trail_px, dist)
                g.linear_gradient_line(tail, h_pt, C(col_main, 0.0), C(col_main, 0.95 * wave_vis), width * 1.5)
                g.line(a_pt, tail, C(col_main, 0.25 * wave_vis), width * 0.8)
            g.circle(h_pt, 6.0 * k + (2 if e.kind == 'whoosh' else 0), C('chalk' if flav != 'edge' else 'oxide_bright', wave_vis))
            if e.kind == 'whoosh':
                g.circle(h_pt, 18.0 * k, C(col_main, 0.35 * wave_vis), blur=9 * k)
        if e.kind == 'tap' and t >= e.t_land:
            age = t - e.t_land
            end_px = v.px(S.point_on_line(e.i, e.end_mm))
            g.circle(end_px, (10.0 * k) * back_out(age / 0.2, 3.4), C('chalk', wave_vis))
            ring_k = clamp01(age / 0.42)
            if ring_k < 1:
                g.ring(end_px, 12.0 * k + 40.0 * k * OUT(ring_k), C('chalk', 0.7 * (1 - ring_k) * wave_vis), 3.0 * k)
        if e.kind == 'whoosh' and state == 'landed' and flav == 'edge' and e.wave >= 1:
            g.line(a_pt, h_pt, C('oxide_bright', 0.16 * wave_vis), width * 3.4, cap='butt')

    # ---- pixel columns ------------------------------------------------------------------------------------------------
    def squares(self, v, wave):
        """cross coordinate and local pitch of each pixel square, taken from the lines in the current view"""
        L, S = self.L, self.S
        along0 = L.col_ord if wave == 1 else L.col_hewn
        idx = list(range(*L.lines))
        cr = np.array([cross_at_along(S, v, i, along0 + L.col_w * 0.5)[0] for i in idx])
        pitch = np.abs(np.gradient(cr))
        return {i: (c, p) for i, c, p in zip(idx, cr, pitch)}

    def draw_columns(self, g, v, t):
        L, S = self.L, self.S
        P = L.portrait
        for wave, along0 in ((1, L.col_ord), (2, L.col_hewn)):
            t0 = (self.ORD0 - 0.35) if wave == 1 else (self.HEWN0 - 0.35)
            appear = seg(t, t0, t0 + 0.45, OUT)
            if appear <= 0:
                continue
            geo = self.squares(v, wave)
            for e in self.events:
                if e.wave != wave:
                    continue
                cross, pitch = geo[e.i]
                sq = pitch - L.col_gap * 2
                age = t - e.t_verdict
                lit = t >= e.t_verdict
                if lit and e.kind == 'tap':
                    col, flash, gcol = C(lift(e.colour), appear), max(0.0, 1.0 - age / 0.25), 'chalk'
                elif lit:
                    col, flash, gcol = C(SKY, appear), max(0.0, 1.0 - age / 0.45), 'oxide_bright'
                else:
                    col, flash, gcol = C('surface', appear), 0.0, 'chalk'
                shift = (1 - appear) * (-26 * L.k)
                rect = (cross - sq / 2, along0 + shift, sq, L.col_w) if P else (along0 + shift, cross - sq / 2, L.col_w, sq)
                if flash > 0.02:
                    g.rect(rect[0] - 4, rect[1] - 4, rect[2] + 8, rect[3] + 8, C(gcol, 0.55 * flash * appear), radius=5.0 * L.k)
                g.rect(*rect, col, radius=3.0 * L.k)

    def draw_band(self, g, v, t, fill=True):
        """The payoff : a band across both columns on the seven rows that turned from stone to sky."""
        L = self.L
        a = seg(t, self.T_BAND, self.T_BAND + 0.35, OUT)
        if a <= 0:
            return
        P = L.portrait
        geo = self.squares(v, 2)
        lo_i, hi_i = 342, 348
        c0, p0 = geo[lo_i]
        c1, p1 = geo[hi_i]
        c_lo, c_hi = min(c0 - p0 / 2, c1 - p1 / 2), max(c0 + p0 / 2, c1 + p1 / 2)
        pad = 7 * L.k
        a0, a1 = L.col_ord - pad, L.col_hewn + L.col_w + pad
        pul = 0.5 + 0.5 * math.sin(2 * math.pi * (t - self.T_BAND) / 1.4 - math.pi / 2)
        rect = (c_lo - pad, a0, (c_hi - c_lo) + 2 * pad, a1 - a0) if P else (a0, c_lo - pad, a1 - a0, (c_hi - c_lo) + 2 * pad)
        if fill:
            g.rect(*rect, C('oxide_bright', (0.10 + 0.07 * pul) * a), radius=10 * L.k)
        else:
            g.rect_stroke(*rect, C('oxide_bright', 0.95 * a), 3.4 * L.k, radius=10 * L.k)

    def draw_labels(self, g, v, t):
        L = self.L
        P = L.portrait
        k = L.k
        a = seg(t, self.T_CAMERA + 0.15, self.T_CAMERA + 0.6, OUT) * (1 - seg(t, self.PUSH[0], self.PUSH[0] + 0.5, IN))
        if a > 0.01:
            cam = v.px(self.S.cam)
            if P:
                g.text('Camera', cam[0] + 70 * k, cam[1] + 16 * k, self.fw('ui', 64), C('chalk', a), 'l')
            else:
                g.text('Camera', cam[0], cam[1] + 96 * k, self.fw('ui', 64), C('chalk', a), 'c')
        for wave, along0, text, colr in ((1, L.col_ord, 'Ordinary parallax', 'chalk'), (2, L.col_hewn, 'Hewn', 'oxide_bright')):
            t0 = (self.ORD0 - 0.35) if wave == 1 else (self.HEWN0 - 0.35)
            a = seg(t, t0, t0 + 0.4, OUT)
            if a <= 0:
                continue
            geo = self.squares(v, wave)
            if P:
                x_right = min(c - p / 2 for c, p in geo.values()) - 30 * k
                fnt = self.fw('display', 72)
                wtxt = fnt.measureText(text)
                cy = along0 + L.col_w / 2
                g.rect(x_right - wtxt - 24, cy - 0.60 * 72 * L.fk, wtxt + 24 + 16, 1.2 * 72 * L.fk, C('ground', 0.9 * a), radius=14 * L.k)
                g.text(text, x_right - (1 - a) * 14, cy + 0.34 * 72 * L.fk, fnt, C(colr, a), 'r')
            else:
                top = min(c - p / 2 for c, p in geo.values())
                g.text(text, along0, top - 34 * k + (1 - a) * 18, self.fw('display', 72), C(colr, a), 'l')


# ------------------------------------------------------------------------ cli


def render_still(A, t, scale=1.0):
    g = Gfx(A.L.W, A.L.H, scale)
    A.draw(g, t)
    return g


def render_video(A, path, scale=1.0, crf=15, preset='slow'):
    L = A.L
    n = int(round(A.END * FPS))
    g = Gfx(L.W, L.H, scale)
    w = Writer(path, int(round(L.W * scale)), int(round(L.H * scale)), FPS, crf=crf, preset=preset)
    t0 = time.time()
    for f in range(n):
        A.draw(g, f / FPS)
        w.write(g)
        if f % 60 == 0:
            print(f'  frame {f}/{n}  {time.time() - t0:.0f}s', flush=True)
    w.close()
    print(f'wrote {path}  ({n} frames, {n / FPS:.2f}s, {os.path.getsize(path) / 1e6:.1f} MB)')
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--still', type=float, default=None)
    ap.add_argument('--sheet', default=None, help='comma-separated times for a contact sheet')
    ap.add_argument('--video', action='store_true')
    ap.add_argument('--portrait', action='store_true')
    ap.add_argument('--out', default=None)
    ap.add_argument('--scale', type=float, default=1.0, help='render size factor for previews')
    ap.add_argument('--crf', type=int, default=15)
    ap.add_argument('--preset', default='slow')
    args = ap.parse_args()
    A = WorldAnim(portrait=args.portrait)
    L = A.L
    tag = 'portrait' if args.portrait else 'landscape'
    if args.still is not None:
        g = render_still(A, args.still, args.scale)
        out = args.out or os.path.join(HERE, 'out', f'hero_world_{tag}_{args.still:05.2f}.png')
        g.save_png(out)
        print('wrote', out)
    if args.sheet:
        from PIL import Image
        ts = [float(x) for x in args.sheet.split(',')]
        sc = args.scale
        ims = []
        for t in ts:
            g = render_still(A, t, sc)
            ims.append(Image.fromarray(g.bgra()[:, :, [2, 1, 0]]))
        cols = 3 if not args.portrait else 4
        rows = (len(ims) + cols - 1) // cols
        w, h = ims[0].size
        sheet = Image.new('RGB', (cols * w + (cols + 1) * 8, rows * h + (rows + 1) * 8), (60, 60, 60))
        for n, im in enumerate(ims):
            sheet.paste(im, (8 + (n % cols) * (w + 8), 8 + (n // cols) * (h + 8)))
        out = args.out or os.path.join(HERE, 'out', f'sheet_{tag}.png')
        sheet.save(out)
        print('wrote', out, sheet.size)
    if args.video:
        out = args.out or os.path.join(HERE, 'out', f'hero_world_{tag}.mp4')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        n = render_video(A, out, args.scale, args.crf, args.preset)
        bj = os.path.splitext(out)[0] + '.beats.json'
        A.beats.dump(bj, piece=f'hero_world_{tag}', size=[L.W, L.H], duration_s=n / FPS, frames=n,
                     caption_safe_band_px=[0, int(L.cap)],
                     note='taps = a line of sight lands on stone, whooshes = a line slips past the edge of the post (the sky pixel lights up)')
        print('wrote', bj)


if __name__ == '__main__':
    main()
