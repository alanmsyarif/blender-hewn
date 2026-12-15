"""Storyboard sketches for scenes 3-5, drawn from explainer/hewn_ray.py on the real processed height map.
Smooth analytic post (radius 0.24 m, rustic_stone_wall_02, Depth 54 mm, Tile, Steps 32 + 3, Dither 0)."""
import math
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO = '/home/user/blender-hewn'
sys.path.insert(0, REPO + '/explainer')
import hewn_ray  # noqa: E402

OUT = sys.argv[1]
R, H, D = 0.24, 1.2, 0.054
UV = (2.0, H * 2.0 / (2 * math.pi * R))
height = np.load(REPO + '/explainer/diagrams/cache/explore_height.npy').astype(np.float64)
CAM = np.array([0.0, -1.9, 0.0])
F = REPO + '/explainer/diagrams/fonts/'
BG, INK, MUTED, RULE, ACC, ACC2 = '#151618', '#F2F3F5', '#B8BCC4', '#343840', '#EA855D', '#A83E1A'
STONE, CARVE = '#8d8a82', '#2a2c31'
W, Hh, SS = 1600, 900, 2


def font(name, size):
    return ImageFont.truetype(F + name, size * SS)


def canvas():
    im = Image.new('RGB', (W * SS, Hh * SS), BG)
    return im, ImageDraw.Draw(im)


def save(im, name):
    im.resize((W, Hh), Image.LANCZOS).save(f'{OUT}/{name}.jpg', quality=90)


def rays_at(xs):
    """Camera rays through world points (x, 0, 0) on the plane y = 0, entry on the smooth cylinder, port trace."""
    d = np.stack([xs, np.full_like(xs, 1.9), np.zeros_like(xs)], -1)
    d /= np.linalg.norm(d, axis=-1, keepdims=True)
    b = np.sum(CAM * d, -1)
    c = np.sum(CAM * CAM, -1) - R * R
    disc = b * b - c
    ok = disc > 0
    t = -b - np.sqrt(np.maximum(disc, 0))
    P = CAM + d * t[:, None]
    th = np.arctan2(P[:, 1], P[:, 0])
    n = np.stack([np.cos(th), np.sin(th), 0 * th], -1)
    dpdu = 2 * np.pi * R * np.stack([-np.sin(th), np.cos(th), 0 * th], -1)
    dpdv = np.tile([0.0, 0.0, H], (len(xs), 1))
    ii = np.tile([4 * np.pi ** 2 * R, 0.0, 0.0], (len(xs), 1))
    uv = np.stack([(th / (2 * np.pi)) % 1.0, np.full_like(th, 0.5)], -1)
    kw = dict(steps=32, refines=3, uv_scale=UV, tile=1.0, record=True)
    hewn = hewn_ray.trace(height, P, -d, n, uv, dpdu, dpdv, ii, np.eye(3), D, **kw)
    plain = hewn_ray.trace(height, P, -d, n, uv, dpdu, dpdv, ii, np.eye(3), D, curvature=False, **kw)
    return ok, P, d, th, hewn, plain


def profile(th):
    """True carved radius of the slice at angle th (same row v = 0.5 of the mesh)."""
    uv = np.stack([(th / (2 * np.pi)) % 1.0 * UV[0], np.full_like(th, 0.5 * UV[1])], -1)
    return R - (1 - hewn_ray.sample_linear(height, uv)) * D


# ---------------------------------------------------------------- board 3 : world slice, plain parallax
def board_world(name, mode):
    im, dr = canvas()
    x0, x1, y0 = 0.035, 0.300, -0.165  # world window (metres)
    sc = (W * SS * 0.86) / (x1 - x0)
    ox, oy = W * SS * 0.07, Hh * SS * 0.97

    def px(p):
        return (ox + (p[0] - x0) * sc, oy - (p[1] - y0) * sc)

    th = np.linspace(-1.75, 0.6, 6000)
    r = profile(th)
    outer = [px((R * math.cos(a), R * math.sin(a))) for a in th]
    carved = [px((ri * math.cos(a), ri * math.sin(a))) for a, ri in zip(th, r)]
    dr.polygon(carved + [px((0, 0))], fill=STONE)
    dr.line(outer, fill=MUTED, width=2 * SS)
    xs = np.linspace(0.16, 0.2398, 22)
    ok, P, d, th_e, hewn, plain = rays_at(xs)
    for i in range(len(xs)):
        if not ok[i]:
            continue
        start = CAM + d[i] * 1.6
        out = hewn if mode == 'hewn' else plain
        a = out['alpha'][i] > 0.5
        if a:
            end = out['hit_position'][i]
            dr.line([px(start), px(P[i]), px(end)], fill=INK if mode == 'plain' else ACC, width=3 * SS)
            e = px(end)
            dr.ellipse([e[0] - 7 * SS, e[1] - 7 * SS, e[0] + 7 * SS, e[1] + 7 * SS], fill=INK if mode == 'plain' else ACC)
        else:
            far = P[i] + d[i] * 0.5
            dr.line([px(start), px(far)], fill='#6fb6d9', width=3 * SS)
    lab = font('SourceSans3-SemiBold.ttf', 28)
    if mode == 'hewn':
        dr.text((W * SS * 0.60, Hh * SS * 0.80), 'sky shows through', font=lab, fill='#6fb6d9')
        dr.text((W * SS * 0.60, Hh * SS * 0.85), 'hits stone', font=lab, fill=ACC)
    else:
        dr.text((W * SS * 0.60, Hh * SS * 0.80), 'every line stops on stone, so the edge stays smooth', font=lab, fill=INK)
    t = font('SourceSans3-SemiBold.ttf', 30)
    title = 'Ordinary parallax: every line of sight stops on stone' if mode == 'plain' else \
        'Hewn: at the edge, lines of sight slip past the stones'
    dr.text((60 * SS, 44 * SS), title, font=font('BricolageGrotesque-Bold.ttf', 40), fill=INK)
    dr.text((60 * SS, 100 * SS), 'Looking down on a slice of the post', font=font('SourceSans3-Regular.ttf', 24), fill=MUTED)
    m = px((R * math.cos(0.35), R * math.sin(0.35)))
    dr.text((m[0] + 14 * SS, m[1]), 'mesh surface', font=t, fill=MUTED)
    dr.text(px((0.10, -0.115)), 'stone', font=t, fill=BG)
    save(im, name)
    return hewn, plain, xs


# ---------------------------------------------------------------- board 4 : the surface's own frame
def board_unrolled(name):
    im, dr = canvas()
    xs = np.linspace(0.2300, 0.2395, 200)
    ok, P, d, th, hewn, plain = rays_at(xs)
    k = int(np.argmax((hewn['alpha'] < 0.5) & (plain['alpha'] > 0.5) & ok))  # first ray Hewn discards, plain keeps
    ray, ray_p = hewn['ray'], plain['ray']
    per_m = 2 * np.pi * R  # mesh u -> metres along the surface
    tmax_h, tmax_p = ray['t_max'][k], ray_p['t_max'][k]
    a, c, q = ray['a'][k], ray['c'][k], ray['q'][k]
    L = max(abs(a) * tmax_h, abs(a) * tmax_p) * per_m * 1.15
    sx = W * SS * 0.84 / L
    sy = Hh * SS * 0.50 / D
    ox, oy = W * SS * 0.08, Hh * SS * 0.30

    def px(x, depth):
        return (ox + x * sx, oy + depth * sy)

    # Height field along the ray's path (texture UV = vector + vel_tex s)
    vec = hewn_ray.map_vec(np.array([[(th[k] / (2 * np.pi)) % 1.0, 0.5]]), UV)[0]
    vdir = ray['vel_tex'][k] / tmax_h  # texture UV per world unit of ray
    xm = np.linspace(0, L, 1500)
    tt = xm / (abs(a) * per_m)
    hs = hewn_ray.sample_linear(height, vec[None] + vdir[None] * tt[:, None])
    ground = [px(x, (1 - h) * D) for x, h in zip(xm, hs)]
    dr.polygon(ground + [px(L, D * 1.08), px(0, D * 1.08)], fill=STONE)
    dr.line([px(0, 0), px(L, 0)], fill=MUTED, width=2 * SS)
    dr.line([px(0, D), px(L, D)], fill=RULE, width=2 * SS)
    # Plain : straight, d = c t ; Hewn : d = c t - q t^2 / 2 (back to 0 at t_exit)
    tp = np.linspace(0, tmax_p, 300)
    dr.line([px(abs(a) * t * per_m, c * t) for t in tp], fill=INK, width=4 * SS)
    th_ = np.linspace(0, min(2 * c / q, L / (abs(a) * per_m)), 400)
    dr.line([px(abs(a) * t * per_m, c * t - 0.5 * q * t * t) for t in th_], fill=ACC, width=5 * SS)
    for kind, s, f in hewn['samples']:
        t = s[k] * tmax_h
        p = px(abs(a) * t * per_m, c * t - 0.5 * q * t * t)
        r_ = 6 * SS
        if kind != 'linear':
            continue
        dr.ellipse([p[0] - r_, p[1] - r_, p[0] + r_, p[1] + r_], fill=ACC,
                   outline=BG, width=SS)
    big = font('BricolageGrotesque-Bold.ttf', 40)
    dr.text((60 * SS, 44 * SS), 'Flatten the post: the line of sight curves up and out', font=big, fill=INK)
    dr.text((60 * SS, 100 * SS), 'The same line of sight, seen from the surface of the post', font=font('SourceSans3-Regular.ttf', 24), fill=MUTED)
    lab = font('SourceSans3-SemiBold.ttf', 28)
    dr.text((ox, oy - 44 * SS), 'top of the stones', font=lab, fill=MUTED)
    dr.text((ox, px(0, D)[1] + 10 * SS), 'deepest gap', font=lab, fill=MUTED)
    e = px(abs(a) * tmax_p * per_m, c * tmax_p)
    dr.text((e[0] - 260 * SS, e[1] + 14 * SS), 'ordinary parallax: hits the bottom', font=lab, fill=INK)
    x_exit = abs(a) * (2 * c / q) * per_m
    if x_exit < L:
        g = px(x_exit, 0)
        dr.text((g[0] - 120 * SS, g[1] - 50 * SS), 'Hewn: back out into the air', font=lab, fill=ACC)
    save(im, name)
    return k


# ---------------------------------------------------------------- board 5 : the outline, pixel by pixel
def board_row(name):
    z = np.load(REPO + '/explainer/diagrams/cache/explore_row.npz')
    hewn, plain = z['alpha'], z['plain']
    i1 = int(np.max(np.nonzero(plain > 0.5))) + 6
    i0 = i1 - 40
    im, dr = canvas()
    cell = (W * SS * 0.86) / (i1 - i0)
    ox = W * SS * 0.07
    for row, (vals, lab, col) in enumerate(((plain, 'ordinary parallax', INK), (hewn, 'Hewn', ACC))):
        y = Hh * SS * (0.36 + 0.28 * row)
        for j, i in enumerate(range(i0, i1)):
            v = float(np.clip(vals[i], 0, 1))
            g = int(round(0x2a + v * (0x8d - 0x2a)))
            x = ox + j * cell
            dr.rectangle([x + SS, y, x + cell - SS, y + 120 * SS], fill=(g, g - 3 if g > 3 else g, max(g - 11, 0)))
        dr.text((ox, y - 46 * SS), lab, font=font('SourceSans3-SemiBold.ttf', 30), fill=col)
    dr.text((60 * SS, 44 * SS), 'Pixel by pixel, the edge follows the stones', font=font('BricolageGrotesque-Bold.ttf', 40),
            fill=INK)
    dr.text((60 * SS, 100 * SS), 'One row of pixels at the edge of the post', font=font('SourceSans3-Regular.ttf', 24), fill=MUTED)
    save(im, name)


if __name__ == '__main__':
    board_world('s3_plain_slice', 'plain')
    board_world('s4b_hewn_slice', 'hewn')
    print('limb ray index', board_unrolled('s4_unrolled'))
    board_row('s5_row')


def board_heightmap(name):
    """What a height map is : the real processed height, a crop, and one row of it as a profile."""
    im, dr = canvas()
    crop = height[1400:2200, 600:2000]
    g = Image.fromarray((np.clip(crop[::-1], 0, 1) * 255).astype(np.uint8)).resize((620 * SS, 354 * SS), Image.LANCZOS)
    im.paste(g.convert('RGB'), (60 * SS, 200 * SS))
    row = crop.shape[0] // 2
    yy = 200 * SS + int((crop.shape[0] - 1 - row) / crop.shape[0] * 354 * SS)
    dr.line([(60 * SS, yy), (680 * SS, yy)], fill=ACC, width=3 * SS)
    prof = crop[row]
    x0, x1, base, amp = 760 * SS, 1540 * SS, 560 * SS, 260 * SS
    pts = [(x0 + (x1 - x0) * i / (len(prof) - 1), base - amp * v) for i, v in enumerate(prof)]
    dr.polygon(pts + [(x1, base + 30 * SS), (x0, base + 30 * SS)], fill=STONE)
    dr.line(pts, fill=ACC, width=3 * SS)
    lab = font('SourceSans3-SemiBold.ttf', 30)
    dr.text((60 * SS, 44 * SS), 'A height map: a grey picture of how deep each spot is', font=font('BricolageGrotesque-Bold.ttf', 40), fill=INK)
    dr.text((60 * SS, 100 * SS), 'White is the top of a stone, black is a deep gap', font=font('SourceSans3-Regular.ttf', 24), fill=MUTED)
    dr.text((60 * SS, 580 * SS), 'the grey picture', font=lab, fill=MUTED)
    dr.text((x0, 620 * SS), 'one line of it, as shape', font=lab, fill=MUTED)
    save(im, name)


board_heightmap('s2_heightmap')
