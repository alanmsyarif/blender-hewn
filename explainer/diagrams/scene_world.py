"""The slice of the post as the world animation draws it : everything is computed from the cache (hgeom) and from
hewn_ray (through hgeom.Data.trace). No drawing here.

Scene frame (mm) : X to the right, Y up, post centre at the origin, camera at the left, 'sky' above. It is the plan view of
check_port's world seen from below : (X, Y) = (world y, world x). 'rot' turns the whole scene clockwise so the lines of sight
at the edge run level.
"""
import numpy as np

import hgeom


class WorldScene:
    LIMB_PIXEL = 342  # first pixel whose line of sight slips past the stones (centre rays), see assert in verify()

    def __init__(self, D=None):
        self.D = D = D or hgeom.Data()
        self.R, self.depth = D.R, D.depth_mm
        L = D.lines()
        self.cam = L['o']  # (2,)
        self.d = L['d']  # (640, 2) unit directions
        self.n_pix = len(self.d)
        pix = D.centre['pixel']
        oh = D.trace('centre', True)
        op = D.trace('centre', False)
        n = self.n_pix
        self.mesh_hit = np.zeros(n, bool)
        self.mesh_hit[pix] = True
        self.alpha_hewn = np.zeros(n)
        self.alpha_hewn[pix] = oh['alpha']
        self.alpha_plain = np.zeros(n)
        self.alpha_plain[pix] = op['alpha']
        self.tr_hewn, self.tr_plain = oh, op
        self.pix_index = {int(p): k for k, p in enumerate(pix)}
        # where each line meets the mesh circle
        self.t_in, self.t_out = D.entry_exit(np.broadcast_to(self.cam, self.d.shape), self.d)
        ok = np.isfinite(self.t_in) & self.mesh_hit
        # exact first contact with the stone (the straight line against the carved ring)
        self.t_stone = np.full(n, np.nan)
        idx = np.where(ok)[0]
        th = D.first_hit(np.broadcast_to(self.cam, (len(idx), 2)), self.d[idx], self.t_in[idx], self.t_out[idx], dt=0.05)
        self.t_stone[idx] = th
        # verdicts agree : the port says hit exactly where the straight line meets stone
        port_hit = self.alpha_hewn > 0.5
        self.exact_hit = np.isfinite(self.t_stone)
        # colours of the screen pixels : albedo at the UV the march ended on (Hewn / ordinary), sRGB 0..255
        self.col_hewn = np.full((n, 3), np.nan)
        self.col_plain = np.full((n, 3), np.nan)
        hit_h = np.array([self.alpha_hewn[p] > 0.5 for p in pix])
        self.col_hewn[pix[hit_h]] = D.colour_at(oh['uv'][hit_h])
        self.col_plain[pix] = D.colour_at(op['uv'])
        # rotation : level at the edge
        d = self.d[self.LIMB_PIXEL]
        self.rot = float(np.arctan2(d[1], d[0]))  # radians; the scene is turned clockwise by this
        self.sin_rot, self.cos_rot = np.sin(self.rot), np.cos(self.rot)
        # the ring
        th, r, col, u, h = D.profile()
        self.ring_theta, self.ring_r, self.ring_col, self.ring_h = th, r, col, h
        self.ring_xy = np.stack([r * np.sin(th), r * np.cos(th)], -1)  # unrotated scene mm
        self.mesh_xy = np.stack([self.R * np.sin(th), self.R * np.cos(th)], -1)

    # ---- frame helpers -------------------------------------------------------------------------------------------------
    def rotated(self, xy, angle=None):
        """Scene points turned clockwise by 'angle' (default : the full rot)."""
        a = self.rot if angle is None else angle
        c, s = np.cos(a), np.sin(a)
        xy = np.asarray(xy, float)
        return np.stack([xy[..., 0] * c + xy[..., 1] * s, -xy[..., 0] * s + xy[..., 1] * c], -1)

    def point_on_line(self, i, t):
        return self.cam + np.asarray(t)[..., None] * self.d[i]

    def verify(self):
        """Checks of the scene against the port. Returns a dict of numbers for the report."""
        D = self.D
        pix = np.where(self.mesh_hit)[0]
        agree = self.exact_hit[pix] == (self.alpha_hewn[pix] > 0.5)
        assert agree.all(), f'exact geometry and the port disagree on pixels {pix[~agree]}'
        first_slip = int(pix[np.where(self.alpha_hewn[pix] < 0.5)[0][0]])
        assert first_slip == self.LIMB_PIXEL, first_slip
        # the port's hit point against the exact contact, along the line
        k = np.array([self.pix_index[int(p)] for p in pix[self.exact_hit[pix]]])
        t_port = self.t_in[pix[self.exact_hit[pix]]] + self.tr_hewn['s'][k] * self.tr_hewn['ray']['t_max'][k] * 1000.0
        dt = t_port - self.t_stone[pix[self.exact_hit[pix]]]
        # plain parallax never discards
        assert (self.alpha_plain[pix] > 0.5).all()
        return dict(pixels_with_mesh_hit=int(len(pix)), verdict_agreement=f'{int(agree.sum())}/{len(agree)}',
                    first_slip_pixel=first_slip, last_mesh_pixel=int(pix.max()),
                    hit_dt_median_mm=float(np.median(dt)), hit_dt_p95_mm=float(np.percentile(np.abs(dt), 95)),
                    hit_dt_max_mm=float(np.abs(dt).max()))
