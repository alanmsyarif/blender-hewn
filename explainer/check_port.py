"""Cross-check of explainer/hewn_ray.py against the real Hewn node group rendered by Cycles.

    python explainer/check_port.py --set work/ph/rustic_stone_wall_02 --out OUT [--res 640x480] [--samples 256]
    (run with a Python that has the 'bpy' module, e.g. pip install bpy==5.3.1, or blender -b --python ... -- ...)

Scene : the stone post of the readme hero (rustic_stone_wall_02, 54 mm relief, open cylinder 0.48 m across, tiled),
material generated through the add-on's own map pipeline (find_maps -> existing_maps -> generate, as the Generate
button does). Dither 0, so the march is deterministic. Per view, Cycles renders the Alpha and an AOV of the group's
'Hit Position' output (box filter, 1 px). The port then raycasts the same triangles itself (Moller-Trumbore,
barycentric corner attributes as Cycles interpolates them), runs hewn_ray.trace on n x n rays per pixel and box-filters
them the same way. Reports per view :

  - outline error, px : pixels whose coverage differs by > 0.5 per outline pixel (harness metric)
  - coverage MAE over the outline band, and the share of pixels that agree
  - hit position error, mm (median / 95th percentile) on pixels fully covered in both, away from depth discontinuities
  - scanline : the sub-pixel x where coverage crosses 0.5 on the middle row, Cycles vs port

and writes cycles_*.png, port_*.png and diff_*.png. The check fails (exit 1) if the outline error exceeds 0.5 px or
the median hit error exceeds 0.5 mm.
"""
import argparse
import json
import math
import os
import sys
import types

import bpy
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import hewn_ray  # noqa: E402

# The repo is the add-on package : import it under a package name so its relative imports resolve
if 'hewn_addon' not in sys.modules:
    import importlib.util
    spec = importlib.util.spec_from_file_location('hewn_addon', os.path.join(REPO, '__init__.py'),
                                                  submodule_search_locations=[REPO])
    hewn_addon = importlib.util.module_from_spec(spec)
    sys.modules['hewn_addon'] = hewn_addon
    spec.loader.exec_module(hewn_addon)
from hewn_addon import module_pom, utils  # noqa: E402

RADIUS, HEIGHT, SEGMENTS, DEPTH = 0.24, 1.2, 128, 0.054


def build_post(texture_dir):
    for block in (bpy.data.objects, bpy.data.meshes, bpy.data.materials):
        for item in list(block):
            block.remove(item)
    # Open cylinder, u around (counter-clockwise seen from +Z, so the texture is not mirrored), v up
    co, faces, uvs = [], [], []
    for j in range(2):
        for i in range(SEGMENTS):
            a = 2 * math.pi * i / SEGMENTS
            co.append((RADIUS * math.cos(a), RADIUS * math.sin(a), (j - 0.5) * HEIGHT))
    for i in range(SEGMENTS):
        k = (i + 1) % SEGMENTS
        faces.append((i, k, SEGMENTS + k, SEGMENTS + i))
        uvs += [(i / SEGMENTS, 0), ((i + 1) / SEGMENTS, 0), ((i + 1) / SEGMENTS, 1), (i / SEGMENTS, 1)]
    mesh = bpy.data.meshes.new('post')
    mesh.from_pydata(co, [], faces)
    mesh.uv_layers.new(name='UVMap').data.foreach_set('uv', np.array(uvs, np.float32).ravel())
    mesh.polygons.foreach_set('use_smooth', [True] * len(faces))
    mesh.update()
    obj = bpy.data.objects.new('post', mesh)
    bpy.context.scene.collection.objects.link(obj)

    name = os.path.basename(os.path.normpath(texture_dir))
    color_img = bpy.data.images.load(os.path.join(texture_dir, f'{name}_diff_4k.jpg'))
    mat = bpy.data.materials.new('post')
    mat.use_nodes = True
    nt = mat.node_tree
    color_node = nt.nodes.new('ShaderNodeTexImage')
    color_node.image = color_img
    mapping = nt.nodes.new('ShaderNodeMapping')
    # One texture tile = 1.0 m (Poly Haven rustic_stone_wall_02 is a 2 x 2 m scan; 1 m keeps the stones readable at
    # this post size) : u covers the 1.508 m circumference, v the 1.2 m height
    uv_scale = (2.0, 1.2 * 2.0 / (2 * math.pi * RADIUS))  # square texels : v scale = u scale * height / circumference
    mapping.inputs['Scale'].default_value = (*uv_scale, 1.0)
    nt.links.new(nt.nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])
    nt.links.new(mapping.outputs['Vector'], color_node.inputs['Vector'])
    nt.links.new(color_node.outputs['Color'], nt.nodes['Principled BSDF'].inputs['Base Color'])
    obj.data.materials.append(mat)

    # The Generate button's path (operator _generate), with the panel's settings as a plain namespace
    props = types.SimpleNamespace(depth=DEPTH, quality_enum='HIGH', tile_bool=True, invert_bool=False,
                                  normal_enum='AUTO', light=None, relief_shadows_bool=False)
    bpy.context.view_layer.objects.active = obj
    found, disp, notes = module_pom.find_maps(mat, color_node)
    color_pixels = utils.image_to_array(color_img)
    size = module_pom.texture_size(obj, color_node)
    maps, depth = hewn_addon.existing_maps(mat, color_pixels, size, found, disp, notes, props)
    pom = module_pom.generate(obj, mat, color_node, maps, depth=depth, quality='HIGH', tile=True, light=None)
    pom.inputs['Dither'].default_value = 0.0
    print('maps :', '; '.join(notes), '| depth', depth, '| uv scale', uv_scale)
    return obj, mat, pom, uv_scale, depth


HIT_OFFSET = 10.0  # emitted hit position + offset (all positive)


def add_hit_output(mat, pom):
    """A second Material Output : emission of the group's 'Hit Position' (+ HIT_OFFSET), transparent where the
    group's Alpha is 0. Rendered with no bounces it gives the hit point per pixel (this bpy build writes no AOV or
    other passes to its EXR files, so the hit point is rendered as colour)."""
    nt = mat.node_tree
    normal_out = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeOutputMaterial' and n.is_active_output)
    add = nt.nodes.new('ShaderNodeVectorMath')
    add.operation = 'ADD'
    add.inputs[1].default_value = (HIT_OFFSET,) * 3
    nt.links.new(pom.outputs['Hit Position'], add.inputs[0])
    emit = nt.nodes.new('ShaderNodeEmission')
    emit.inputs['Strength'].default_value = 1.0
    nt.links.new(add.outputs['Vector'], emit.inputs['Color'])
    mix = nt.nodes.new('ShaderNodeMixShader')
    nt.links.new(pom.outputs['Alpha'], mix.inputs['Fac'])
    nt.links.new(nt.nodes.new('ShaderNodeBsdfTransparent').outputs[0], mix.inputs[1])
    nt.links.new(emit.outputs[0], mix.inputs[2])
    hit_out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(mix.outputs[0], hit_out.inputs['Surface'])
    return normal_out, hit_out


def setup_render(res, samples):
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.cycles.transparent_max_bounces = 16
    scene.cycles.pixel_filter_type = 'BOX'
    scene.cycles.filter_width = 1.0
    scene.cycles.seed = 1
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.view_settings.view_transform = 'Standard'
    scene.world = scene.world or bpy.data.worlds.new('World')
    scene.world.color = (0.5, 0.5, 0.5)
    cam = scene.camera or bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    if cam.name not in scene.collection.objects:
        scene.collection.objects.link(cam)
    scene.camera = cam
    return scene, cam


def aim(cam, location, target, lens):
    cam.location = Vector(location)
    cam.rotation_euler = (Vector(target) - Vector(location)).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens
    cam.data.sensor_fit = 'HORIZONTAL'
    cam.data.sensor_width = 36.0
    bpy.context.view_layer.update()


def render_exr(path):
    """Renders to a float EXR, returns RGBA (H, W, 4), rows bottom first."""
    scene = bpy.context.scene
    settings = scene.render.image_settings
    if hasattr(settings, 'media_type'):  # Blender 5.x
        settings.media_type = 'IMAGE'
    settings.file_format = 'OPEN_EXR'
    settings.color_mode = 'RGBA'
    settings.color_depth = '32'
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    spec = inp.spec()
    data = inp.read_image(0, 0, 0, 4, 'float').reshape(spec.height, spec.width, 4)
    inp.close()
    return data[::-1].copy()  # EXR is top row first


def render_passes(path, outputs):
    """(alpha (H, W), hit position (H, W, 3), rgb (H, W, 3)) : the material as generated, then its hit output."""
    normal_out, hit_out = outputs
    scene = bpy.context.scene
    scene.cycles.max_bounces = 2  # lit by the world, for the colour image only
    rgba = render_exr(path.replace('.exr', '_rgb.exr'))
    scene.cycles.max_bounces = 0  # emission only : the hit position as colour
    hit_out.is_active_output = True
    hit = render_exr(path.replace('.exr', '_hit.exr'))
    normal_out.is_active_output = True
    alpha = rgba[..., 3]
    hit_pos = hit[..., :3] / np.maximum(hit[..., 3:], 1e-6) - HIT_OFFSET
    return alpha, hit_pos, rgba[..., :3]


# ------------------------------------------------------------------------
#    Port side : camera rays, raycast, attributes
# ------------------------------------------------------------------------


def camera_rays(cam, res, n):
    """World origins and unit directions of n x n rays per pixel (stratified centres), shape (H, W, n*n, 3),
    rows bottom first, as Cycles samples a perspective camera with a box filter of 1 px."""
    w, h = res
    frame = [cam.matrix_world @ v for v in cam.data.view_frame(scene=bpy.context.scene)]  # tr, br, bl, tl
    tr, br, bl, tl = (np.array(v) for v in frame)
    origin = np.array(cam.matrix_world.translation)
    off = (np.arange(n) + 0.5) / n
    xs = (np.arange(w)[:, None] + off[None]).ravel() / w  # (W n)
    ys = (np.arange(h)[:, None] + off[None]).ravel() / h  # (H n)
    X, Y = np.meshgrid(xs, ys)  # (H n, W n)
    p = bl + (br - bl) * X[..., None] + (tl - bl) * Y[..., None]
    d = p - origin
    d /= np.linalg.norm(d, axis=-1, keepdims=True)
    d = d.reshape(h, n, w, n, 3).transpose(0, 2, 1, 3, 4).reshape(h, w, n * n, 3)
    return origin, d


def mesh_triangles(obj):
    mesh = obj.data
    mesh.calc_loop_triangles()
    tri_loops = np.array([t.loops[:] for t in mesh.loop_triangles])
    loop_vert = np.array([l.vertex_index for l in mesh.loops])
    co = np.array([v.co[:] for v in mesh.vertices])
    mw = np.array(obj.matrix_world)
    co_w = co @ mw[:3, :3].T + mw[:3, 3]
    corner = {}
    corner['uv'] = np.array([d.uv[:] for d in mesh.uv_layers.active.data])
    corner['normal'] = np.array([n.vector[:] for n in mesh.corner_normals])
    for name in ('pom_dPdu', 'pom_dPdv', 'pom_II'):
        corner[name] = np.array([d.vector[:] for d in mesh.attributes[name].data])
    return co_w[loop_vert[tri_loops]], {k: v[tri_loops] for k, v in corner.items()}, mw


def raycast(origin, dirs, tris):
    """Nearest hit of each ray : (t, tri index, u, v) with -1 for misses. Moller-Trumbore, chunked."""
    v0, e1, e2 = tris[:, 0], tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    n = len(dirs)
    best_t, best_i = np.full(n, np.inf), np.full(n, -1)
    best_u, best_v = np.zeros(n), np.zeros(n)
    tvec = origin - v0  # (T, 3)
    for start in range(0, n, 20000):
        d = dirs[start:start + 20000]  # (R, 3)
        pvec = np.cross(d[:, None], e2[None])  # (R, T, 3)
        det = np.sum(e1[None] * pvec, -1)
        inv = np.where(np.abs(det) > 1e-14, 1.0 / np.where(det == 0, 1, det), 0.0)
        u = np.sum(tvec[None] * pvec, -1) * inv
        qvec = np.cross(tvec, e1)  # (T, 3)
        v = np.sum(d[:, None] * qvec[None], -1) * inv
        t = np.sum(e2 * qvec, -1)[None] * inv
        ok = (inv != 0) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > 1e-6)
        t = np.where(ok, t, np.inf)
        i = np.argmin(t, axis=1)
        r = np.arange(len(d))
        tt = t[r, i]
        hit = np.isfinite(tt)
        sl = slice(start, start + len(d))
        best_t[sl] = np.where(hit, tt, np.inf)
        best_i[sl] = np.where(hit, i, -1)
        best_u[sl], best_v[sl] = u[r, i], v[r, i]
    return best_t, best_i, best_u, best_v


def port_render(obj, pom, cam, res, n, height, uv_scale, depth, curvature=True):
    origin, dirs = camera_rays(cam, res, n)
    shape = dirs.shape[:3]
    dirs = dirs.reshape(-1, 3)
    tris, corner, mw = mesh_triangles(obj)
    t, tri, bu, bv = raycast(origin, dirs, tris)
    hit = tri >= 0
    idx = np.where(hit)[0]
    tri_h = tri[idx]
    bary = np.stack([1 - bu[idx] - bv[idx], bu[idx], bv[idx]], -1)[..., None]
    interp = lambda k: np.sum(corner[k][tri_h] * bary, axis=1)  # noqa: E731
    position = origin + dirs[idx] * t[idx, None]
    m3 = mw[:3, :3]
    normal = interp('normal') @ np.linalg.inv(m3)  # normal matrix = inverse transpose (row vectors)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    incoming = -dirs[idx]
    # Backfacing in Cycles uses the geometric normal; the open cylinder's inside is seen only through the far side
    geo_n = np.cross(tris[tri_h, 1] - tris[tri_h, 0], tris[tri_h, 2] - tris[tri_h, 0])
    back = (np.sum(geo_n * incoming, -1) < 0).astype(np.float64)
    shading_n = np.where(back[:, None] > 0, -normal, normal)  # Blender flips the shading normal on back faces
    g = pom.inputs
    out = hewn_ray.trace(height, position, incoming, shading_n, interp('uv'), interp('pom_dPdu'), interp('pom_dPdv'),
                         interp('pom_II'), m3, depth, steps=g['Steps'].default_value,
                         refines=g['Refine Steps'].default_value, uv_scale=uv_scale, tile=g['Tile'].default_value,
                         clip_margin=g['Clip Margin'].default_value, floor_cut=g['Floor Cut'].default_value,
                         backfacing=back, curvature=curvature)
    alpha = np.zeros(len(dirs))
    alpha[idx] = out['alpha']
    hitpos = np.zeros((len(dirs), 3))
    hitpos[idx] = out['hit_position']
    alpha = alpha.reshape(shape)
    hitpos = hitpos.reshape(*shape, 3)
    full = alpha.min(-1) > 0.5  # every sub-ray of the pixel hit
    spread = np.ptp(np.where(alpha[..., None] > 0.5, hitpos, np.nan), axis=2)
    return dict(alpha=alpha.mean(-1), hit=np.nanmean(np.where(alpha[..., None] > 0.5, hitpos, np.nan), axis=2),
                full=full, spread=np.nan_to_num(np.nanmax(spread, -1), nan=1.0))


# ------------------------------------------------------------------------
#    Metrics & images
# ------------------------------------------------------------------------


def crossings(row):
    """Sub-pixel x where a coverage row crosses 0.5 (pixel centres at i + 0.5)."""
    out = []
    for i in range(len(row) - 1):
        a, b = row[i] - 0.5, row[i + 1] - 0.5
        if (a < 0) != (b < 0):
            out.append(float(i + 0.5 + a / (a - b)))
    return out


def save_png(path, arr):
    from PIL import Image
    Image.fromarray((np.clip(arr[::-1], 0, 1) * 255 + 0.5).astype(np.uint8)).save(path)


def compare(tag, cyc_a, cyc_hit, port, out_dir):
    a, g = port['alpha'] > 0.5, cyc_a > 0.5
    inner = g[1:-1, 1:-1] & g[:-2, 1:-1] & g[2:, 1:-1] & g[1:-1, :-2] & g[1:-1, 2:]
    outline = g[1:-1, 1:-1].sum() - inner.sum()
    edge_px = (a ^ g).sum() / max(outline, 1)
    band = (cyc_a > 0.02) & (cyc_a < 0.98) | (port['alpha'] > 0.02) & (port['alpha'] < 0.98)
    cov_mae = np.abs(port['alpha'] - cyc_a)[band].mean() if band.any() else 0.0
    ok = port['full'] & (cyc_a > 0.999) & (port['spread'] < 0.004)  # interior, no depth step inside the pixel
    err_mm = np.linalg.norm(port['hit'] - cyc_hit, axis=-1)[ok] * 1000
    mid = cyc_a.shape[0] // 2
    xs_c, xs_p = crossings(cyc_a[mid]), crossings(port['alpha'][mid])
    scan = [round(p - c, 3) for c, p in zip(xs_c, xs_p)] if len(xs_c) == len(xs_p) else None
    res = dict(view=tag, outline_px=round(float(edge_px), 3), coverage_mae_band=round(float(cov_mae), 4),
               pixels_agree=round(float((a == g).mean()), 5), hit_mm_median=round(float(np.median(err_mm)), 4),
               hit_mm_p95=round(float(np.percentile(err_mm, 95)), 4), hit_pixels=int(ok.sum()),
               scanline_row=mid, scanline_cycles_x=[round(x, 3) for x in xs_c],
               scanline_port_x=[round(x, 3) for x in xs_p], scanline_dx=scan)
    save_png(os.path.join(out_dir, f'port_{tag}_alpha.png'), port['alpha'])
    save_png(os.path.join(out_dir, f'cycles_{tag}_alpha.png'), cyc_a)
    diff = np.stack([np.clip(cyc_a - port['alpha'], 0, 1), np.clip(port['alpha'] - cyc_a, 0, 1),
                     np.zeros_like(cyc_a)], -1) * 4 + np.stack([cyc_a * 0.25] * 3, -1)
    save_png(os.path.join(out_dir, f'diff_{tag}.png'), diff)
    return res


VIEWS = {
    # name : (camera location, target, lens mm). Limb views : the outline of the post against the sky
    'limb_level': ((0.0, -1.9, 0.0), (0.205, 0.0, 0.0), 85.0),
    'limb_high': ((0.35, -1.6, 0.55), (0.215, 0.05, 0.1), 105.0),
    'front_grazing': ((-1.2, -0.9, 0.08), (0.05, 0.0, 0.0), 70.0),
}


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
    p = argparse.ArgumentParser()
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--res', default='640x480')
    p.add_argument('--samples', type=int, default=256)
    p.add_argument('--sub', type=int, default=4, help='port rays per pixel = sub x sub')
    p.add_argument('--views', default=','.join(VIEWS))
    args = p.parse_args(argv)
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    res = tuple(int(x) for x in args.res.split('x'))

    obj, mat, pom, uv_scale, depth = build_post(os.path.abspath(args.set))
    scene, cam = setup_render(res, args.samples)
    outputs = add_hit_output(mat, pom)
    img = next(n.image for n in pom.node_tree.nodes if n.bl_idname == 'ShaderNodeTexImage' and n.image
               and n.image.name.endswith('_pom_height'))
    w, h = img.size
    pix = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(pix)
    height = pix.reshape(h, w, 4)[..., 0].astype(np.float64)
    print('height image', img.name, (w, h), 'range', height.min(), height.max())

    results = []
    for tag in args.views.split(','):
        loc, target, lens = VIEWS[tag]
        aim(cam, loc, target, lens)
        cyc_a, cyc_hit, cyc_rgb = render_passes(os.path.join(out_dir, f'cycles_{tag}.exr'), outputs)
        save_png(os.path.join(out_dir, f'cycles_{tag}_rgb.png'), np.concatenate(
            [cyc_rgb * cyc_a[..., None] + 0.5 * (1 - cyc_a[..., None])], -1))
        port = port_render(obj, pom, cam, res, args.sub, height, uv_scale, depth)
        r = compare(tag, cyc_a, cyc_hit, port, out_dir)
        print(json.dumps(r))
        results.append(r)
    with open(os.path.join(out_dir, 'results.json'), 'w') as f:
        json.dump(results, f, indent=1)
    bad = [r for r in results if r['outline_px'] > 0.5 or r['hit_mm_median'] > 0.5]
    print('PASS' if not bad else f'FAIL {[r["view"] for r in bad]}')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
