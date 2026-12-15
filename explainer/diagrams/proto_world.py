import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import skia
from hdraw import *
import scene_world as sw

W, H = 3840, 2160
S = sw.WorldScene()
g = Gfx(W, H)

def lift(rgb, gain=1.18):
    a = np.asarray(rgb, float) / 255.0
    a = np.clip(a * gain, 0, 1)
    return a * 255.0

class View:
    def __init__(self, scale, focus_rot, centre_px):
        self.s, self.f, self.c = scale, np.asarray(focus_rot, float), np.asarray(centre_px, float)
    def px(self, xy_rot):
        xy_rot = np.asarray(xy_rot, float)
        return np.stack([self.c[0] + (xy_rot[..., 0] - self.f[0]) * self.s, self.c[1] - (xy_rot[..., 1] - self.f[1]) * self.s], -1)

# circle top (0,240) -> screen (1700, 700)
scale = 19.0
view = View(scale, (0.0, 240.0), (1700.0, 700.0))

g.clear(C('ground'))
# ---- stone
ring = view.px(S.rotated(S.ring_xy))
inner_r = S.R - S.depth - 40
th = S.ring_theta
inner = view.px(S.rotated(np.stack([inner_r * np.sin(th), inner_r * np.cos(th)], -1)))
g.polygon(np.vstack([ring, inner[::-1]]), C((38, 35, 32)))
# skin : strip between the profile and the profile shifted toward the centre
skin_mm = 6.0
rr = S.ring_r - skin_mm
skin_xy = np.stack([rr * np.sin(th), rr * np.cos(th)], -1)
skin = view.px(S.rotated(skin_xy))
cols_top = [C(lift(c)) for c in S.ring_col]
cols_bot = [C(mix(tuple(lift(c)), (38, 35, 32), 0.85)) for c in S.ring_col]
g.vertices_strip(ring, skin, cols_top, cols_bot)
g.polyline(ring, C('chalk', 0.55), 2.5)
# mesh circle
mesh = view.px(S.rotated(S.mesh_xy))
g.polyline(mesh, C('muted', 0.5), 2.5, dash=(14, 12))
# lines
for p in range(300, 360):
    if not (p >= 316): continue
    d = S.d[p]
    # start at left edge
    o = S.cam
    hit = np.isfinite(S.t_stone[p])
    t0 = S.t_in[p] - 400 if np.isfinite(S.t_in[p]) else 1500
    t_end = S.t_stone[p] if hit else (S.t_in[p] + 700 if np.isfinite(S.t_in[p]) else 2300)
    a = view.px(S.rotated(S.point_on_line(p, np.array([1750.0, t_end])))) # from X' ~ -150
    col = C('chalk', 0.8) if hit else C('oxide_bright', 0.9)
    g.line(a[0], a[1], col, 3.0)
    if hit:
        g.circle(a[1], 9, C('chalk'))
g.save_png('/tmp/claude-0/s/113507982874/scratchpad/proto_world1.png')
print('ok')
