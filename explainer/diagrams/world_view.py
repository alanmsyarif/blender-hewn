"""View transform and the post's drawing, shared by the world animations (landscape and portrait)."""
import math

import numpy as np

from hdraw import C, Gfx, clamp01, lerp, mix

BODY = (36, 34, 32)  # stone body below the skin
SKIN_MM = 6.0


def lift(rgb, gain=1.2):
    """Albedo for the diagram : a little brighter so the stone reads on the basalt ground."""
    return np.clip(np.asarray(rgb, float) * gain, 0, 255)


class View:
    """scene mm -> screen px. The scene is turned clockwise by 'rot', then anchored : the rotated point 'focus' lands on
    'anchor_px'. 'portrait' turns the picture a further quarter turn clockwise (lines of sight run top to bottom, the sky on
    the right)."""

    def __init__(self, scale, rot, focus_rot, anchor_px, portrait=False):
        self.s, self.rot, self.f = scale, rot, np.asarray(focus_rot, float)
        self.a = np.asarray(anchor_px, float)
        self.portrait = portrait

    def rotated(self, xy):
        c, s = math.cos(self.rot), math.sin(self.rot)
        xy = np.asarray(xy, float)
        return np.stack([xy[..., 0] * c + xy[..., 1] * s, -xy[..., 0] * s + xy[..., 1] * c], -1)

    def px(self, xy):
        """scene (unrotated) mm -> screen px"""
        r = self.rotated(xy) - self.f
        if self.portrait:
            return np.stack([self.a[0] + r[..., 1] * self.s, self.a[1] + r[..., 0] * self.s], -1)
        return np.stack([self.a[0] + r[..., 0] * self.s, self.a[1] - r[..., 1] * self.s], -1)

    def px_rot(self, xyr):
        """a point already in the rotated frame (mm) -> screen px"""
        r = np.asarray(xyr, float) - self.f
        if self.portrait:
            return np.stack([self.a[0] + r[..., 1] * self.s, self.a[1] + r[..., 0] * self.s], -1)
        return np.stack([self.a[0] + r[..., 0] * self.s, self.a[1] - r[..., 1] * self.s], -1)

    def unit_screen(self, vec_rot):
        """direction of a rotated-frame vector on screen (unit)"""
        v = np.asarray(vec_rot, float)
        return np.array([v[1], v[0]]) if self.portrait else np.array([v[0], -v[1]])


def interp_view(v0, v1, k, portrait):
    """Between two views : log scale, linear angle, the same easing k for the screen anchor and the scene focus, which
    keeps the target of the zoom steady."""
    s = math.exp(lerp(math.log(v0.s), math.log(v1.s), k))
    rot = lerp(v0.rot, v1.rot, k)
    return s, rot


class Post:
    """Pre-computed colours of the ring."""

    def __init__(self, S):
        self.S = S
        th, r = S.ring_theta, S.ring_r
        # close the ring
        self.th = np.concatenate([th, th[:1] + 2 * np.pi])
        self.r = np.concatenate([r, r[:1]])
        col = np.concatenate([S.ring_col, S.ring_col[:1]])
        self.col_top = [C(lift(c)) for c in col]
        body = np.array(BODY, float)
        self.col_bot = [C(mix(tuple(lift(c)), tuple(body), 0.9)) for c in col]
        self.xy = np.stack([self.r * np.sin(self.th), self.r * np.cos(self.th)], -1)
        rs = self.r - SKIN_MM
        self.xy_skin = np.stack([rs * np.sin(self.th), rs * np.cos(self.th)], -1)
        self.mesh = np.stack([S.R * np.sin(self.th), S.R * np.cos(self.th)], -1)
        ri = S.R - S.depth - 40
        self.xy_inner = np.stack([ri * np.sin(self.th), ri * np.cos(self.th)], -1)
        # cheaper copies for the wide view
        self.sub = np.arange(0, len(self.th), 8)

    def draw(self, g, view, edge='profile', mesh_alpha=0.5, mesh_solid=0.0, profile_alpha=0.55, wide=False):
        """body, skin, the stone's surface line and the smooth mesh circle."""
        idx = self.sub if wide else slice(None)
        ring = view.px(self.xy[idx])
        g.polygon(ring, C(BODY))
        skin = view.px(self.xy_skin[idx])
        ct = self.col_top if not wide else [self.col_top[i] for i in self.sub]
        cb = self.col_bot if not wide else [self.col_bot[i] for i in self.sub]
        g.vertices_strip(ring, skin, ct, cb)
        g.polyline(ring, C('chalk', profile_alpha), 2.5 if not wide else 2.0)
        mesh = view.px(self.mesh[idx])
        if mesh_solid > 0:
            g.polyline(mesh, C('chalk', 0.9 * mesh_solid), 3.2)
        if mesh_alpha > 0:
            g.polyline(mesh, C('muted', mesh_alpha), 2.4 if not wide else 1.8, dash=(14, 12) if not wide else (8, 8))
