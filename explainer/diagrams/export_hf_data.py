"""Data of the 3D explainer world (the HyperFrames / Three.js projects in hf/), exported from the same pipeline as the 2D diagrams.

Everything the 3D world shows about the slice comes from the port (explainer/hewn_ray.py, called through hgeom / scene_world on the
real processed height map of rustic_stone_wall_02): which line of sight hits stone and which slips past, where it hits, the
colour it lands on, and the carved ring at the slice. Nothing here is drawn by hand.

    venv_d/bin/python explainer/diagrams/export_hf_data.py      (numpy / pillow only, no bpy; reads cache/ written by hewn_data.py)

Writes hf/assets/data/ :
    row_data.js      per pixel of the slice row (640): direction, where the line meets the smooth mesh, the port's hit, verdicts, colours
    ring_data.js     the carved ring at the slice (8192 samples, radius mm + albedo)
    height_data.js   the processed height, 512 x 512 (8 x 8 box average of the 4096 x 4096 the shader samples), uint16 base64
    stone_diff_2k.jpg, stone_nor_1k.png   the real colour and normal map of the texture set (down-sized)
    height_vis_1k.png   the height map as the grey picture (white = surface, dark = deep), stretched to its own range
    verify.json      the numbers the report quotes
"""
import base64
import json
import os

import numpy as np
from PIL import Image

import hgeom
import scene_world

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SET = os.path.join(REPO, 'work', 'ph', 'rustic_stone_wall_02')
OUT = os.path.join(HERE, 'hf', 'assets', 'data')


def b64(a):
    return base64.b64encode(np.ascontiguousarray(a).tobytes()).decode('ascii')


def main():
    os.makedirs(OUT, exist_ok=True)
    D = hgeom.Data()
    S = scene_world.WorldScene(D)
    n = S.n_pix
    # ---- per pixel -----------------------------------------------------------------------------------------------------------
    cen = D.centre
    dirs = np.asarray(cen['dirs'], float)  # blender world, unit
    origin_mm = np.asarray(cen['origin'], float) * 1000.0
    pix = np.asarray(cen['pixel'])
    t_in = np.where(np.isfinite(S.t_in), S.t_in, -1.0)
    t_out = np.where(np.isfinite(S.t_out), S.t_out, -1.0)
    tr = S.tr_hewn
    trp = S.tr_plain
    k_of = S.pix_index
    t_port = np.full(n, -1.0)
    t_plain = np.full(n, -1.0)
    for p in pix:
        k = k_of[int(p)]
        if S.alpha_hewn[p] > 0.5:
            t_port[p] = S.t_in[p] + tr['s'][k] * tr['ray']['t_max'][k] * 1000.0
        t_plain[p] = S.t_in[p] + trp['s'][k] * trp['ray']['t_max'][k] * 1000.0
    t_stone = np.where(np.isfinite(S.t_stone), S.t_stone, -1.0)
    sky = [196, 214, 232]

    def col(a):
        a = np.nan_to_num(np.asarray(a, float), nan=-1)
        return np.clip(np.round(a), -1, 255).astype(int).tolist()

    rowd = dict(
        radius_mm=D.R, depth_mm=D.depth_mm, uv_scale=list(D.uv_scale), v_row=D.v_row, height_mm=1200.0,
        origin_mm=origin_mm.tolist(),  # blender world (x, y, z), mm
        n_pix=int(n), mesh_pixels=pix.tolist(),
        dirs=np.round(dirs, 7).tolist(),  # blender world, unit
        t_in=np.round(t_in, 4).tolist(), t_out=np.round(t_out, 4).tolist(),  # mm along the line (2D, z dropped), -1 = misses the smooth mesh
        alpha_hewn=(S.alpha_hewn > 0.5).astype(int).tolist(), alpha_plain=(S.alpha_plain > 0.5).astype(int).tolist(),
        t_port=np.round(t_port, 4).tolist(),  # the port's hit along the line (Hewn), -1 = slips past
        t_plain=np.round(t_plain, 4).tolist(),  # plain parallax's march end, along the line
        t_stone_exact=np.round(t_stone, 4).tolist(),  # exact first contact of the straight line with the carved ring
        col_hewn=col(S.col_hewn), col_plain=col(S.col_plain), sky=sky,
        first_slip=S.LIMB_PIXEL, crossing_hewn=D.meta['crossing_hewn'][0], crossing_plain=D.meta['crossing_plain'][0],
    )
    with open(os.path.join(OUT, 'row_data.js'), 'w') as f:
        f.write('// exported by export_hf_data.py from the port : do not edit\nexport default ' + json.dumps(rowd, separators=(',', ':')) + ';\n')
    # ---- ring -----------------------------------------------------------------------------------------------------------------
    th, r, colr, u, h = D.profile()
    ring = dict(n=int(len(th)), theta0=float(th[0]), dtheta=float(th[1] - th[0]), r_f32=b64(r.astype(np.float32)),
                col_u8=b64(np.clip(np.round(colr), 0, 255).astype(np.uint8)), h_f32=b64(h.astype(np.float32)))
    with open(os.path.join(OUT, 'ring_data.js'), 'w') as f:
        f.write('// the carved ring at the slice (blender world azimuth theta from +x, counter-clockwise), exported from the port data\nexport default ' +
                json.dumps(ring, separators=(',', ':')) + ';\n')
    # ---- height field ------------------------------------------------------------------------------------------------------
    H = D.height  # (4096, 4096), row 0 = lowest v
    f = 8
    small = H.reshape(H.shape[0] // f, f, H.shape[1] // f, f).mean((1, 3))
    u16 = np.clip(np.round(small * 65535), 0, 65535).astype('<u2')
    hd = dict(w=int(small.shape[1]), h=int(small.shape[0]), u16=b64(u16), lo=float(H.min()), hi=float(H.max()))
    with open(os.path.join(OUT, 'height_data.js'), 'w') as fo:
        fo.write('// processed height (what the shader samples), 8 x 8 box average, row 0 = lowest v\nexport default ' + json.dumps(hd, separators=(',', ':')) + ';\n')
    # the grey picture for the height-map intro (white = surface, dark = deep), stretched to its own range
    lo, hi = float(np.percentile(H, 0.2)), float(np.percentile(H, 99.8))
    grey = np.clip((H - lo) / (hi - lo), 0, 1)
    gimg = Image.fromarray((grey[::-1] * 255 + 0.5).astype(np.uint8)).resize((1024, 1024), Image.LANCZOS)  # image row 0 = top = highest v
    gimg.save(os.path.join(OUT, 'height_vis_1k.png'))
    # ---- textures -------------------------------------------------------------------------------------------------------------
    Image.open(os.path.join(SET, 'rustic_stone_wall_02_diff_4k.jpg')).convert('RGB').resize((2048, 2048), Image.LANCZOS).save(
        os.path.join(OUT, 'stone_diff_2k.jpg'), quality=90)
    Image.open(os.path.join(SET, 'rustic_stone_wall_02_nor_gl_4k.png')).convert('RGB').resize((1024, 1024), Image.LANCZOS).save(
        os.path.join(OUT, 'stone_nor_1k.png'))
    # ---- numbers for the report -------------------------------------------------------------------------------------------
    ok = (t_port >= 0) & (t_stone >= 0)
    dev = np.abs(t_port[ok] - t_stone[ok])
    v = dict(first_slip_pixel=int(S.LIMB_PIXEL), crossing_hewn=D.meta['crossing_hewn'][0], crossing_plain=D.meta['crossing_plain'][0],
             hits=int((t_port >= 0).sum()), slips=int(((S.alpha_hewn < 0.5) & S.mesh_hit).sum()), mesh_pixels=int(len(pix)),
             port_vs_exact_mm=dict(median=float(np.median(dev)), p95=float(np.percentile(dev, 95)), max=float(dev.max()), n=int(ok.sum())),
             height_range=[float(H.min()), float(H.max())], world_scale='1 unit = 100 mm')
    json.dump(v, open(os.path.join(OUT, 'verify.json'), 'w'), indent=1)
    print(json.dumps(v, indent=1))
    for fn in sorted(os.listdir(OUT)):
        print('  %-22s %8.1f KB' % (fn, os.path.getsize(os.path.join(OUT, fn)) / 1024))


if __name__ == '__main__':
    main()
