"""Contact on the 2020 Pixel Depth Offset sample (patch D9198, pom-sample.blend saved in 2.91): its Camera-1 scene, a
0.7 m cube ('Small-2') sitting in gravel on a bumpy 4 x 4 m floor ('Plane', material 'Rock': rocks-color / rocks-height,
POM Scale 0.04, Midlevel 0.7, texture = world XY x 0.2). Its POM / Depth Offset nodes do not exist in 5.x: the floor
gets Silhouette POM (module_pom.generate on the raw height, Depth 0.04), the cube a plain material with pom-color.png.

Convention: Midlevel 0.7 puts 30 % of his relief above the mesh; Silhouette POM only carves inward, so the floor mesh is
raised by 0.3 x 0.04 = 12 mm along its vertex normals: same relief surface (h = 1 at the raised mesh).

Renders Camera-1 (EEVEE 1920 x 1080 as in the file, or Cycles): POM only | object map | patch | true displacement (the
raised floor as a dense mesh, every triangle split 'gt_split' times per edge, displaced by the same height along its
interpolated normal) plus floor-holdout masks of the cube. Writes OUT/sample_<engine>.png (full frames, then 100 % crops
at the cube's base with 'which object did the camera ray hit' error maps) and metric lines to OUT/metrics_sample.txt.
The sample file is opened, never saved over.

    blender -b --factory-startup --python dev/contact_sample.py -- --blend work/pom-sample.blend --out ABS_OUT \
        [--engine eevee|cycles] [--samples 64] [--gt-split 256] [--variants pom,map,patch,gt]
"""
import argparse
import os
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

DEV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DEV)
import contact_test as T  # noqa: E402
import module_contact  # noqa: E402
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402
import utils  # noqa: E402

H, C = T.H, T.M.C
DEPTH, MIDLEVEL, TEX_SCALE = 0.04, 0.7, 0.2


def setup(args):
    bpy.ops.wm.open_mainfile(filepath=args.blend, load_ui=False)
    scene = bpy.data.scenes['Scene']
    scene.camera = bpy.data.objects['Camera-1']
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1920, 1080, 100
    scene.render.film_transparent = False
    if args.engine == 'eevee':
        scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [
            e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
        scene.eevee.taa_render_samples = args.samples
    else:
        scene.render.engine = 'CYCLES'
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        for device in prefs.devices:
            device.use = device.type == 'OPTIX'
        scene.cycles.device, scene.cycles.samples, scene.cycles.use_denoising = 'GPU', args.samples, True
    for obj in list(scene.objects):  # only the Camera-1 set
        if obj.name not in ('Plane', 'Small-2', 'Ground', 'Light', 'Camera-1'):
            bpy.data.objects.remove(obj)
    floor, cube = bpy.data.objects['Plane'], bpy.data.objects['Small-2']
    # Cube: plain material with its colour image
    plain = bpy.data.materials.new('cube')
    plain.use_nodes = True
    tex = plain.node_tree.nodes.new('ShaderNodeTexImage')
    tex.image = bpy.data.images['pom-color.png']
    plain.node_tree.links.new(tex.outputs['Color'], plain.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    cube.data.materials[0] = plain
    # Floor: own mesh copy raised by (1 - Midlevel) x Depth along the vertex normals
    floor.data = floor.data.copy()
    mesh = floor.data
    co = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get('co', co)
    nrm = np.empty_like(co)
    mesh.vertices.foreach_get('normal', nrm)
    mesh.vertices.foreach_set('co', co + nrm * (1 - MIDLEVEL) * DEPTH)
    mesh.update()
    # Texture UV = world XY x 0.2 as his Vector Math, as a Mapping of the mesh UV (affine fit, checked)
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    mesh.uv_layers.active.data.foreach_get('uv', uv)
    uv = uv.reshape(-1, 2)
    verts = np.empty(len(mesh.loops), np.int32)
    mesh.loops.foreach_get('vertex_index', verts)
    world = (co.reshape(-1, 3) @ np.array(floor.matrix_world)[:3, :3].T + np.array(floor.matrix_world)[:3, 3])[verts]
    X = np.column_stack([uv, np.ones(len(uv))])
    fit = np.linalg.lstsq(X, world[:, :2] * TEX_SCALE, rcond=None)[0]
    assert np.abs(X @ fit - world[:, :2] * TEX_SCALE).max() < 1e-4 and abs(fit[0, 1]) < 1e-6 and abs(fit[1, 0]) < 1e-6
    mat = bpy.data.materials.new('rock_spom')
    mat.use_nodes = True
    nt = mat.node_tree
    color = nt.nodes.new('ShaderNodeTexImage')
    color.image = bpy.data.images['rocks-color.jpg']
    mapping = nt.nodes.new('ShaderNodeMapping')
    mapping.inputs['Scale'].default_value = (fit[0, 0], fit[1, 1], 1.0)
    mapping.inputs['Location'].default_value = (fit[2, 0], fit[2, 1], 0.0)
    nt.links.new(nt.nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])
    nt.links.new(mapping.outputs['Vector'], color.inputs['Vector'])
    nt.links.new(color.outputs['Color'], nt.nodes['Principled BSDF'].inputs['Base Color'])
    floor.data.materials[0] = mat
    # Maps: his raw height (1 = top), normal from it
    height_img = bpy.data.images['rocks-height.png']
    height_img.colorspace_settings.name = 'Non-Color'
    height = utils.image_to_array(height_img).astype(np.float32)[0]
    maps = module_pbr_maps.maps_from_height(utils.image_to_array(color.image), height, DEPTH * TEX_SCALE, True,
                                            normal=True, ao=False, max_size=1024)
    sun = bpy.data.objects['Light']
    t0 = time.perf_counter()
    module_pom.generate(floor, mat, color, maps, DEPTH, 'MEDIUM', True, sun)
    T.log(f'sample: uv -> texture scale {fit[0, 0]:.4f} {fit[1, 1]:.4f} location {fit[2, 0]:.4f} {fit[2, 1]:.4f}; '
          f'height {height.min():.3f}..{height.max():.3f}; generate {time.perf_counter() - t0:.1f} s')
    return scene, floor, cube, mat


def gt_mesh(floor, mat, split):
    """The raised floor as a dense mesh: each loop triangle split 'split' times per edge, displaced by
    (h - 1) x Depth along the interpolated normal, h = the material's height image at the mapped UV."""
    mesh = floor.data
    tri, loop_vert, co, uv, nrm = module_pom._mesh_arrays(mesh)
    relief = module_contact.Relief(mat)
    a, b = np.meshgrid(np.arange(split + 1), np.arange(split + 1), indexing='ij')
    keep = a + b <= split
    a, b = a[keep] / split, b[keep] / split
    bary = np.stack([1 - a - b, a, b], 1)  # (K, 3)
    index = -np.ones((split + 1, split + 1), np.int64)
    ia, ib = np.nonzero(keep)
    index[ia, ib] = np.arange(len(ia))
    small = []
    for i in range(split):
        for j in range(split - i):
            small.append((index[i, j], index[i + 1, j], index[i, j + 1]))
            if i + j < split - 1:
                small.append((index[i + 1, j], index[i + 1, j + 1], index[i, j + 1]))
    small = np.array(small)
    P = np.einsum('kc,tcd->tkd', bary, co[loop_vert[tri]]).reshape(-1, 3)
    N = np.einsum('kc,tcd->tkd', bary, nrm[tri]).reshape(-1, 3)
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    UV = np.einsum('kc,tcd->tkd', bary, uv[tri]).reshape(-1, 2)
    P = P + N * ((relief.height(UV) - 1) * relief.depth)[:, None]
    faces = (small[None] + (np.arange(len(tri)) * len(bary))[:, None, None]).reshape(-1, 3)
    gt = bpy.data.meshes.new('floor_gt')
    gt.vertices.add(len(P))
    gt.vertices.foreach_set('co', P.astype(np.float32).ravel())
    gt.loops.add(faces.size)
    gt.loops.foreach_set('vertex_index', faces.astype(np.int32).ravel())
    gt.polygons.add(len(faces))
    gt.polygons.foreach_set('loop_start', np.arange(0, faces.size, 3, dtype=np.int32))
    gt.update(calc_edges=True)
    gt.polygons.foreach_set('use_smooth', np.ones(len(faces), bool))
    gt.uv_layers.new(name='UVMap').data.foreach_set('uv', UV[faces.ravel()].astype(np.float32).ravel())
    gt.update()
    obj = bpy.data.objects.new('floor_gt', gt)
    bpy.context.scene.collection.objects.link(obj)
    obj.matrix_world = floor.matrix_world
    gt_mat = mat.copy()
    pom = gt_mat.node_tree.nodes[module_pom.NODE_NAME]
    pom.inputs['Depth'].default_value = 0.0
    pom.inputs['Normal Strength'].default_value = 0.0
    pom.inputs['Wall Fix'].default_value = 0.0
    gt_mat.use_transparent_shadow = False
    gt.materials.append(gt_mat)
    module_pom.bake_surface_attributes(gt)
    T.log(f'gt floor: {len(faces):,} triangles')
    return obj


def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    p = argparse.ArgumentParser()
    p.add_argument('--blend', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--engine', default='eevee')
    p.add_argument('--samples', type=int, default=64)
    p.add_argument('--gt-split', type=int, default=256)
    p.add_argument('--variants', default='pom,map,patch,gt')
    args = p.parse_args(argv)
    args.out, args.blend = os.path.abspath(args.out), os.path.abspath(args.blend)
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    scene, floor, cube, mat = setup(args)
    cam = scene.camera
    T.log(f'Blender {bpy.app.version_string} {args.engine} sample Camera-1')
    variants = args.variants.split(',')
    frames, info = {}, {}
    hold = T.holdout(mat)

    def render(tag, meshes):
        frames[tag] = T.shot(args.out, f'sample_{args.engine}_{tag}')
        saved = [m.data.materials[0] for m in meshes]
        for m in meshes:
            m.data.materials[0] = hold if m.data.materials[0] == mat else T.holdout(m.data.materials[0])
        frames[tag + '_mask'] = T.shot(args.out, f'sample_{args.engine}_{tag}_mask')
        for m, old in zip(meshes, saved):
            m.data.materials[0] = old
    if 'pom' in variants:
        render('pom', [floor])
    if 'map' in variants:
        t0 = time.perf_counter()
        r = module_contact.build_map(floor, [cube])
        info['map'] = f'0 tris, bake {r["bake"] * 1000:.0f} ms, total {(time.perf_counter() - t0) * 1000:.0f} ms, map {r["shape"]}'
        render('map', [floor])
        module_contact.remove(floor)
    if 'patch' in variants:
        t0 = time.perf_counter()
        r = module_contact.build(floor, [cube])
        info['patch'] = f'{r["triangles"]:,} tris, build {time.perf_counter() - t0:.2f} s'
        render('patch', [floor, module_contact.patch_object(floor)])
        module_contact.remove(floor)
    if 'gt' in variants:
        gt = gt_mesh(floor, mat, args.gt_split)
        floor.hide_render = True
        render('gt', [gt])
        floor.hide_render = False
        gt.hide_render = True
    for k, v in info.items():
        T.log(f'{k}: {v}')

    # Crops on the cube's lower outline (ground truth mask, else POM): the middle of its visible base and its left end
    bpy.context.view_layer.update()
    px = [T.pixel(cam, cube.matrix_world @ v.co) for v in cube.data.vertices]
    x0, x1 = min(p[0] for p in px), max(p[0] for p in px)
    ref = frames['gt_mask' if 'gt_mask' in frames else 'pom_mask'][0][..., 3] > 0.5
    y_top = max(min(p[1] for p in px), 0)

    def base(x):  # lowest cube pixel of column x (the run of mask pixels from the cube's top down)
        col = ref[y_top:, x]
        y0 = int(np.argmax(col))  # cube top in this column
        y = y0 + int(np.argmin(col[y0:])) if not col[y0:].all() else len(col)
        return x, y_top + y
    centres = {'base': base((x0 + x1) // 2), 'end': base(x0 + (x1 - x0) // 8)}
    size = (480, 270)
    names = [v for v in ('pom', 'map', 'patch', 'gt') if v in frames]
    up = lambda a: np.repeat(np.repeat(a, 2, 0), 2, 1)  # noqa: E731  (100 % crops shown at 200 %)
    rows = [[C.half(H.on_black(frames[v][0])) for v in names]]
    for where, c in centres.items():
        rows.append([up(T.crop(H.on_black(frames[v][0]), c, size)) for v in names])
        if 'gt' in frames:
            rows.append([up(T.crop(T.error_map(frames[v + '_mask'][0][..., 3], frames['gt_mask'][0][..., 3]), c, size))
                         for v in names])
        for v in names:
            if v == 'gt' or 'gt' not in frames:
                continue
            a, g = (T.crop(frames[k][0][..., 3], c, size) for k in (v + '_mask', 'gt_mask'))
            iou, edge = T.mask_metrics(a, g)
            T.log('METRIC', f'sample {args.engine} {where} {c} {v}: cube mask IoU {iou:.4f} edge {edge:.2f}px, MAE '
                            f'{T.mae(T.crop(frames[v][0], c, size), T.crop(frames["gt"][0], c, size)):.4f}, '
                            f'render {frames[v][1]:.2f}s (gt {frames["gt"][1]:.2f}s)')
    C.save(args.out, f'sample_{args.engine}', rows)
    with open(os.path.join(args.out, 'metrics_sample.txt'), 'a') as f:
        f.write('\n'.join(T.LOG) + '\n')
    print('SAMPLE DONE')


if __name__ == '__main__':
    main()
