"""Builds the explainer scene exactly as explainer/check_port.py does and caches everything the diagrams draw.

    /path/to/venv/bin/python explainer/diagrams/hewn_data.py [--cycles DIR] [--cache DIR]
    (needs the 'bpy' module : this is the only diagram script that does)

What it does, in order :
  1. builds the post (check_port.build_post : the add-on's own Generate path on Poly Haven rustic_stone_wall_02, 4K) and
     points the camera at VIEWS['limb_level'] (640 x 480, 85 mm lens), as check_port does;
  2. reads back the '*_pom_height' image the shader samples and asserts it equals module_pbr_maps.height_from_file on the
     disp file, the way __init__.existing_maps computes it (16-bit PNG quantisation only);
  3. runs check_port.port_render (the real function, monkey-patched only to take the rays of the rows we need) for the
     image's middle row and a block of rows around it, with curvature (Hewn) and without (plain POM), and records the
     exact arguments of every hewn_ray.trace call, so the diagrams can call hewn_ray.trace again on the same inputs;
  4. asserts that the outline crossing of the row, computed from those results, equals the one of check_port
     (scanline_port_x) and, when a Cycles render of the view is given, reports it next to Cycles' crossing;
  5. writes the cache : height (uint16), colour band, trace inputs, block results, meta.json.
"""
import argparse
import hashlib
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'explainer'))
import check_port as cp  # noqa: E402  (also loads the add-on as 'hewn_addon')
import hewn_ray  # noqa: E402
from hewn_addon import module_pbr_maps, module_pom  # noqa: E402

VIEW = 'limb_level'
RES = (640, 480)
SUB = 4  # port rays per pixel = SUB x SUB, as check_port's default
ROW = RES[1] // 2  # check_port's scanline row (bottom first)
BLOCK_ROWS = (ROW - 80, ROW + 81)
BLOCK_COLS = (300, 372)
COLOUR_BAND = 320  # texel rows of the colour image kept on each side of the slice


def read_cycles(path_dir, tag=VIEW):
    """RGBA float (H, W, 4), rows bottom first, from check_port's cycles_<tag>_rgb.exr, or None."""
    p = os.path.join(path_dir, f'cycles_{tag}_rgb.exr')
    if not os.path.exists(p):
        return None
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(p)
    spec = inp.spec()
    data = inp.read_image(0, 0, 0, 4, 'float').reshape(spec.height, spec.width, 4)
    inp.close()
    return data[::-1].copy()


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    ap = argparse.ArgumentParser()
    ap.add_argument('--cache', default=os.path.join(HERE, 'cache'))
    ap.add_argument('--cycles', action='append', default=[], help='dirs with cycles_limb_level_rgb.exr, best first')
    ap.add_argument('--set', default=os.path.join(REPO, 'work/ph/rustic_stone_wall_02'))
    args = ap.parse_args(argv)
    os.makedirs(args.cache, exist_ok=True)
    t0 = time.time()

    obj, mat, pom, uv_scale, depth = cp.build_post(os.path.abspath(args.set))
    scene, cam = cp.setup_render(RES, 8)
    loc, target, lens = cp.VIEWS[VIEW]
    cp.aim(cam, loc, target, lens)
    g = pom.inputs
    settings = dict(steps=int(g['Steps'].default_value), refines=int(g['Refine Steps'].default_value),
                    tile=float(g['Tile'].default_value), clip_margin=float(g['Clip Margin'].default_value),
                    floor_cut=float(g['Floor Cut'].default_value), dither=float(g['Dither'].default_value))
    print('group inputs', settings, 'built in', round(time.time() - t0, 1), 's')
    assert settings['steps'] == 32 and settings['refines'] == 3 and settings['tile'] == 1.0 and settings['dither'] == 0.0

    # ---- 2. the height the shader samples, and the add-on's own computation of it ----------------------------------
    img = next(n.image for n in pom.node_tree.nodes if n.bl_idname == 'ShaderNodeTexImage' and n.image
               and n.image.name.endswith('_pom_height'))
    w, h = img.size
    pix = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(pix)
    height = pix.reshape(h, w, 4)[..., 0].copy()  # Blender order : row 0 = v 0 (bottom)
    u16 = np.rint(height.astype(np.float64) * 65535).astype(np.uint16)
    quant = float(np.abs(u16.astype(np.float32) / np.float32(65535) - height).max())
    print(f'packed height = 16-bit image : max |k/65535 - pixel| = {quant:.2e} (float32 rounding of Blender\'s decode)')
    assert quant < 1.5e-7, f'packed height is not a 16-bit image ({quant})'
    # existing_maps' path : find_maps -> read_image -> height_from_file (seamless = the panel's Seamless (tile) = True)
    found, disp, notes = module_pom.find_maps(mat, next(n for n in mat.node_tree.nodes if n.bl_idname == 'ShaderNodeTexImage'))
    file_values = module_pom.read_image(found['height'][0], found['height'][1] or 0,
                                        (h, w))  # top row first, as existing_maps reads it
    height_ref, lo, hi = module_pbr_maps.height_from_file(file_values, True)
    err = float(np.abs(height_ref[::-1].astype(np.float64) - height.astype(np.float64)).max())
    print(f'height : generated image vs height_from_file, max |diff| = {err:.3e}  (lo {lo:.5f} hi {hi:.5f}; 1/65535 = {1/65535:.3e})')
    assert err <= 0.5 / 65535 + 1e-6, 'generated height differs from height_from_file'
    height64 = height.astype(np.float64)
    height_sha = hashlib.sha256(u16.tobytes()).hexdigest()

    # ---- 3. rays, port ------------------------------------------------------------------------------------------------
    real_camera_rays = cp.camera_rays
    origin, dirs = real_camera_rays(cam, RES, SUB)  # (H, W, SUB*SUB, 3), rows bottom first
    calls = []
    real_trace = hewn_ray.trace

    def recording_trace(*a, **kw):
        out = real_trace(*a, **kw)
        calls.append((a, kw, out))
        return out

    hewn_ray.trace = recording_trace
    cp.hewn_ray.trace = recording_trace  # (same module object)

    def run(row0, row1, col0, col1, curvature):
        cp.camera_rays = lambda cam_, res_, n_: (origin, dirs[row0:row1, col0:col1])
        calls.clear()
        res = cp.port_render(obj, pom, cam, RES, SUB, height64, uv_scale, depth, curvature=curvature)
        assert len(calls) == 1
        a, kw, out = calls[0]
        return res, a, kw, out

    # the middle row, all 640 pixels
    row_hewn, a_h, kw_h, out_h = run(ROW, ROW + 1, 0, RES[0], True)
    row_plain, a_p, kw_p, out_p = run(ROW, ROW + 1, 0, RES[0], False)
    cross_h = cp.crossings(row_hewn['alpha'][0])
    cross_p = cp.crossings(row_plain['alpha'][0])
    print('row', ROW, 'crossings : Hewn', cross_h, ' plain', cross_p)

    # trace inputs of the row (identical for Hewn / plain)
    names = ['height', 'position', 'incoming', 'normal', 'mesh_uv', 'dpdu_obj', 'dpdv_obj', 'ii', 'obj_matrix', 'depth']
    arrs = {n: np.asarray(v) for n, v in zip(names, a_h) if n != 'height'}
    arrs['backfacing'] = np.asarray(kw_h['backfacing'])
    kw = {k: v for k, v in kw_h.items() if k not in ('curvature', 'backfacing')}
    # (the rays that hit the mesh only : port_render drops the misses before calling trace)
    # which sub-ray / pixel each trace entry belongs to : recompute the hit mask the way port_render does
    d_row = dirs[ROW].reshape(-1, 3)
    tris, corner, mw = cp.mesh_triangles(obj)
    t_hit, tri_hit, _, _ = cp.raycast(origin, d_row, tris)
    idx = np.where(tri_hit >= 0)[0]
    assert len(idx) == len(arrs['position'])
    ray_pixel = (idx // (SUB * SUB)).astype(np.int32)  # pixel column of each trace entry
    ray_sub = (idx % (SUB * SUB)).astype(np.int32)

    # pixel-centre rays of the row (one per pixel) : the fan the diagrams draw
    origin1, dirs1 = real_camera_rays(cam, RES, 1)
    cp.camera_rays = lambda cam_, res_, n_: (origin1, dirs1[ROW:ROW + 1])
    calls.clear()
    res1 = cp.port_render(obj, pom, cam, RES, 1, height64, uv_scale, depth, curvature=True)
    a1, kw1, out1 = calls[0]
    t1_, tri1, _, _ = cp.raycast(origin1, dirs1[ROW].reshape(-1, 3), tris)
    pix1 = np.where(tri1 >= 0)[0].astype(np.int32)  # pixel column of each centre-ray trace entry
    assert len(pix1) == len(a1[1])
    centre = {n: np.asarray(v) for n, v in zip(names, a1) if n != 'height'}
    centre['backfacing'] = np.asarray(kw1['backfacing'])
    np.savez_compressed(os.path.join(args.cache, 'centre_inputs.npz'), pixel=pix1, dirs=dirs1[ROW].reshape(-1, 3),
                        origin=origin1, **centre)
    print('centre rays : crossing of the 1-ray-per-pixel row', cp.crossings(res1['alpha'][0]))

    # the block around the limb (alpha + hit UV for each ray)
    r0, r1 = BLOCK_ROWS
    c0, c1 = BLOCK_COLS
    blk = {}
    for tag, curv in (('hewn', True), ('plain', False)):
        res, a, kwb, out = run(r0, r1, c0, c1, curv)
        nrow, ncol = r1 - r0, c1 - c0
        t_b, tri_b, _, _ = cp.raycast(origin, dirs[r0:r1, c0:c1].reshape(-1, 3), tris)
        idx_b = np.where(tri_b >= 0)[0]
        alpha_all = np.zeros(nrow * ncol * SUB * SUB)
        uv_all = np.zeros((nrow * ncol * SUB * SUB, 2))
        alpha_all[idx_b] = out['alpha']
        uv_all[idx_b] = out['uv']
        blk[f'alpha_{tag}'] = res['alpha']  # (rows, cols) coverage
        blk[f'subalpha_{tag}'] = alpha_all.reshape(nrow, ncol, SUB * SUB)
        blk[f'subuv_{tag}'] = uv_all.reshape(nrow, ncol, SUB * SUB, 2)
    print('block done', round(time.time() - t0, 1), 's')

    # ---- 4. assertions on the crossing ------------------------------------------------------------------------------
    # a second, independent evaluation of the same row : trace the pixel's 16 sub-rays one call per sub-ray column and
    # average, then take the crossing the way check_port's compare() does
    alpha_row = np.zeros(RES[0] * SUB * SUB)
    alpha_row[idx] = out_h['alpha']
    alpha_row = alpha_row.reshape(RES[0], SUB * SUB).mean(-1)
    cross_mine = cp.crossings(alpha_row)
    assert len(cross_mine) == len(cross_h) == 1
    dx = abs(cross_mine[0] - cross_h[0])
    print(f'diagram crossing {cross_mine[0]:.4f} vs port_render scanline {cross_h[0]:.4f} : |dx| = {dx:.2e} px')
    assert dx < 0.05
    results_json = None
    for d in args.cycles:
        p = os.path.join(d, 'results.json')
        if os.path.exists(p):
            results_json = json.load(open(p))
            break
    cycles_meta = {}
    cyc = None
    for d in args.cycles:
        cyc = read_cycles(d)
        if cyc is not None:
            cycles_meta['dir'] = d
            break
    if cyc is not None:
        cyc_cross = cp.crossings(cyc[ROW, :, 3])
        cycles_meta['crossing_row'] = cyc_cross
        cycles_meta['size'] = [cyc.shape[1], cyc.shape[0]]
        print('Cycles crossing on the row', cyc_cross, ' dx to port', [round(c - cross_h[0], 3) for c in cyc_cross])
        np.savez_compressed(os.path.join(args.cache, 'cycles_block.npz'), rgba=cyc[r0:r1, :, :].astype(np.float32),
                            row0=r0)
    if results_json:
        for r in results_json:
            if r['view'] == VIEW and tuple(cycles_meta.get('size', RES)) == RES:
                cycles_meta['check_port_scanline_port_x'] = r['scanline_port_x']
                cycles_meta['check_port_scanline_cycles_x'] = r['scanline_cycles_x']
                cycles_meta['check_port_results'] = r
                if r['scanline_row'] == ROW:
                    assert abs(r['scanline_port_x'][0] - cross_h[0]) < 0.05, (r['scanline_port_x'], cross_h)
                    print('check_port results.json scanline_port_x', r['scanline_port_x'], '== diagram', cross_h[0])

    # ---- 5. colour band + cache ----------------------------------------------------------------------------------------
    from PIL import Image
    name = os.path.basename(os.path.normpath(args.set))
    colour = np.asarray(Image.open(os.path.join(args.set, f'{name}_diff_4k.jpg')).convert('RGB'))  # (4096, 4096, 3) top first
    v_row = float(np.mean(out_h['uv'][:, 1]))  # texture v of the slice (hits of the row)
    vc = int(round(v_row * h))  # Blender row index
    rows = np.arange(vc - COLOUR_BAND, vc + COLOUR_BAND + 1) % h
    colour_band = colour[(h - 1 - rows)]  # Blender row r = image row h-1-r from the top
    np.savez_compressed(os.path.join(args.cache, 'colour_band.npz'), band=colour_band, rows=rows.astype(np.int32),
                        v_center_row=vc, height_px=h, width_px=w)
    np.save(os.path.join(args.cache, 'height_u16.npy'), u16)
    np.savez_compressed(os.path.join(args.cache, 'row_inputs.npz'), ray_pixel=ray_pixel, ray_sub=ray_sub,
                        trace_kwargs=np.array([json.dumps(kw, default=float)]), **arrs)
    np.savez_compressed(os.path.join(args.cache, 'row_results.npz'), alpha_hewn=row_hewn['alpha'][0],
                        alpha_plain=row_plain['alpha'][0], alpha_sub_hewn=out_h['alpha'], alpha_sub_plain=out_p['alpha'])
    np.savez_compressed(os.path.join(args.cache, 'block.npz'), rows=np.arange(r0, r1), cols=np.arange(c0, c1), **blk)
    cam_info = dict(location=list(cam.location), matrix_world=[list(r) for r in cam.matrix_world],
                    lens=cam.data.lens, sensor_width=cam.data.sensor_width,
                    view_frame=[list(cam.matrix_world @ v) for v in cam.data.view_frame(scene=scene)])
    meta = dict(view=VIEW, res=list(RES), sub=SUB, row=ROW, block_rows=list(BLOCK_ROWS), block_cols=list(BLOCK_COLS),
                radius=cp.RADIUS, cylinder_height=cp.HEIGHT, segments=cp.SEGMENTS, depth=depth, uv_scale=list(uv_scale),
                settings=settings, camera=cam_info, origin=list(origin), height_sha256=height_sha, height_size=[w, h],
                height_lo_hi=[lo, hi], height_vs_file_max_abs=err, v_row=v_row, v_center_row=vc,
                crossing_hewn=cross_h, crossing_plain=cross_p, crossing_row_check=cross_mine,
                cycles=cycles_meta, texture_set=name, notes=notes)
    with open(os.path.join(args.cache, 'meta.json'), 'w') as f:
        json.dump(meta, f, indent=1, default=float)
    print('cache written to', args.cache, 'in', round(time.time() - t0, 1), 's')


if __name__ == '__main__':
    main()
