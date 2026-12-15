"""Geometry and data layer of the explainer diagrams. numpy only (no bpy): everything that needs Blender was cached by
hewn_data.py. The shader's verdicts come from explainer/hewn_ray.py, called here on the cached inputs.

Frames
  world  : check_port's world, metres. The slice is the plane z = 0 of the post (axis z), camera at (0, -1.9).
  scene  : millimetres, X = world y, Y = world x. The camera sits at the left, the lines of sight run to the right and the
           post's edge is at the top of the circle: sky above, stone below. (A reflection of the plan view : the picture
           is the plan view seen from below.)
  surface: x = distance along the surface in the direction the line of sight travels (mm), d = depth below the mesh (mm).
"""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'explainer'))
import hewn_ray  # noqa: E402

CACHE = os.path.join(HERE, 'cache')


class Data:
    def __init__(self, cache=CACHE):
        self.meta = json.load(open(os.path.join(cache, 'meta.json')))
        m = self.meta
        self.R = m['radius'] * 1000.0  # mm
        self.depth = m['depth']  # m
        self.depth_mm = self.depth * 1000.0
        self.uv_scale = tuple(m['uv_scale'])
        self.row = m['row']
        self.res = tuple(m['res'])
        # the height the shader samples : 16-bit image packed in the .blend, decoded as Blender does (float32)
        u16 = np.load(os.path.join(cache, 'height_u16.npy'))
        self.height = (u16.astype(np.float32) / np.float32(65535)).astype(np.float64)
        self.H, self.W = self.height.shape
        band = np.load(os.path.join(cache, 'colour_band.npz'))
        self.colour_band = band['band']  # (rows, W, 3) uint8 sRGB, Blender row order (row 0 = lowest v)
        self.colour_rows = band['rows']  # Blender row index of each band row
        self.centre = dict(np.load(os.path.join(cache, 'centre_inputs.npz')))
        self.row_in = dict(np.load(os.path.join(cache, 'row_inputs.npz')))
        self.row_kw = json.loads(str(self.row_in['trace_kwargs'][0]))
        self.row_res = dict(np.load(os.path.join(cache, 'row_results.npz')))
        self.block = dict(np.load(os.path.join(cache, 'block.npz')))
        cyc = os.path.join(cache, 'cycles_block.npz')
        self.cycles = dict(np.load(cyc)) if os.path.exists(cyc) else None
        self.v_row = m['v_row']

    # -- the shader, on cached inputs --------------------------------------------------------------------------------
    def trace(self, which='centre', curvature=True, record=False):
        src = self.centre if which == 'centre' else self.row_in
        kw = dict(self.row_kw)
        kw['uv_scale'] = tuple(kw['uv_scale'])
        return hewn_ray.trace(self.height, src['position'], src['incoming'], src['normal'], src['mesh_uv'],
                              src['dpdu_obj'], src['dpdv_obj'], src['ii'], src['obj_matrix'], float(src['depth']),
                              backfacing=src['backfacing'], curvature=curvature, record=record, **kw)

    def colour_at(self, uv):
        """Albedo (sRGB 0..255, float) at texture uv (N, 2), bilinear, Repeat, from the cached band around the slice."""
        uv = np.atleast_2d(uv)
        x = uv[:, 0] * self.W - 0.5
        y = uv[:, 1] * self.H - 0.5
        y0 = np.floor(y)
        fy = (y - y0)[:, None]
        x0 = np.floor(x)
        fx = (x - x0)[:, None]
        base = int(self.colour_rows[0])
        h = self.H

        def at(xi, yi):
            xi = xi.astype(np.int64) % self.W
            r = (yi.astype(np.int64) - base) % h
            if np.any(r >= self.colour_band.shape[0]):
                raise ValueError('colour band too narrow for this sample')
            return self.colour_band[r, xi].astype(np.float64)

        c = (at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy
        return c

    # -- the post as drawn --------------------------------------------------------------------------------------------
    def profile(self, n=None, v=None):
        """Carved relief along the whole ring at the slice (z = 0): angle (scene polar, from +Y clockwise, radians),
        radius mm (R - (1-h) Depth), albedo (N, 3) 0..255, texture u. One sample per texel of the 2 x 4096 around."""
        n = n or 2 * self.W
        v = self.v_row if v is None else v
        theta = (np.arange(n) + 0.5) / n * 2 * np.pi  # scene angle from +Y, clockwise (= world theta)
        u_tex = self.uv_scale[0] * theta / (2 * np.pi)
        uv = np.stack([u_tex, np.full(n, v)], -1)
        h = hewn_ray.sample_linear(self.height, uv)
        r = self.R - (1.0 - h) * self.depth_mm
        return theta, r, self.colour_at(uv), u_tex, h

    def height_at(self, theta, v=None):
        """h at scene angle theta (from +Y clockwise = world polar angle), the slice's v."""
        v = self.v_row if v is None else v
        u_tex = self.uv_scale[0] * (np.asarray(theta) / (2 * np.pi))
        uv = np.stack([u_tex, np.full(np.shape(u_tex), v)], -1)
        return hewn_ray.sample_linear(self.height, uv)

    # -- lines of sight in the scene frame ----------------------------------------------------------------------------
    def lines(self):
        """Pixel-centre line of sight of every pixel of the row, scene frame (mm): origin, unit direction (2D, z dropped)
        and the number of the pixel."""
        c = self.centre
        o_w = np.asarray(c['origin'], np.float64) * 1000.0
        d_w = np.asarray(c['dirs'], np.float64)  # (W, 3) unit, world
        pix = np.arange(len(d_w))
        d2 = np.stack([d_w[:, 1], d_w[:, 0]], -1)  # scene (X, Y) = (world y, world x)
        d2 /= np.linalg.norm(d2, axis=-1, keepdims=True)
        o2 = np.array([o_w[1], o_w[0]])
        return dict(o=o2, d=d2, pix=pix)

    def entry_exit(self, o, d):
        """Where each straight line meets the mesh circle (radius R) : t_in, t_out (mm along the line), nan if it misses."""
        # |o + t d|^2 = R^2
        b = np.sum(o * d, -1)
        cc = np.sum(o * o, -1) - self.R ** 2
        disc = b * b - cc
        ok = disc > 0
        s = np.sqrt(np.where(ok, disc, np.nan))
        return -b - s, -b + s

    def first_hit(self, o, d, t0, t1, dt=0.05):
        """Exact 2D first intersection of the straight lines with the carved ring (stone), marching t from t0 to t1 at 'dt' mm
        and refining by bisection. Returns t (mm, nan if the line passes over the stone) and the point."""
        n = len(t0)
        t_hit = np.full(n, np.nan)
        for i in range(n):
            if not np.isfinite(t0[i]):
                continue
            ts = np.arange(t0[i], t1[i], dt)
            p = o[i] + ts[:, None] * d[i]
            r = np.linalg.norm(p, axis=-1)
            theta = np.arctan2(p[:, 0], p[:, 1]) % (2 * np.pi)
            h = self.height_at(theta)
            inside = r <= self.R - (1.0 - h) * self.depth_mm
            if inside.any():
                k = int(np.argmax(inside))
                lo, hi = ts[max(k - 1, 0)], ts[k]
                for _ in range(40):
                    mid = 0.5 * (lo + hi)
                    pm = o[i] + mid * d[i]
                    th = np.arctan2(pm[0], pm[1]) % (2 * np.pi)
                    if np.linalg.norm(pm) <= self.R - (1.0 - self.height_at(np.array([th]))[0]) * self.depth_mm:
                        hi = mid
                    else:
                        lo = mid
                t_hit[i] = hi
        return t_hit
