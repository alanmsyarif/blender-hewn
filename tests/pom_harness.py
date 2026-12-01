"""Silhouette POM verification harness.

blender -b --factory-startup --python tests/pom_harness.py -- --out DIR [--maps DIR --name cobble --color IMG]
    [--synthetic] [--shapes plane,sphere,cylinder] [--engine eevee|cycles] [--quality MEDIUM]
    [--depth 0.04] [--res 960x540] [--no-gt] [--timing] [--relief-shadows off|on|flag] [--ground GAP] [--sun X,Y,Z]

Builds POM materials with module_pom.generate (same path as the operator), renders them next to a
ground truth (dense mesh truly displaced by the same height map, same material with Depth = 0),
writes PNGs + side by side composites, and prints silhouette IoU / edge error / color MAE.
"""
import argparse
import math
import os
import random
import sys
import time

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import module_pom  # noqa: E402
import utils  # noqa: E402


# ------------------------------------------------------------------------
#    Inputs
# ------------------------------------------------------------------------


def synthetic_maps(depth, plane_width, h=512, w=768):
    """Height (top-row first) with a dome, a pit, a ramp and a raised 'F' (shows any mirroring),
    a normal map consistent with it on a plane of 'plane_width' meters, and an asymmetric color."""
    v, u = np.meshgrid((np.arange(h) + 0.5) / h, (np.arange(w) + 0.5) / w, indexing='ij')  # v up
    ax = w / h  # u-units to v-units
    height = np.full((h, w), 0.5)
    for cu, cv, sign in ((0.22, 0.72, 1), (0.55, 0.72, -1)):
        d2 = ((u - cu) * ax) ** 2 + (v - cv) ** 2
        cap = np.sqrt(np.clip(1 - d2 / 0.16 ** 2, 0, 1))
        height = np.where(d2 < 0.16 ** 2, 0.5 + 0.5 * sign * cap, height)
    ramp = (u > 0.62) & (u < 0.92) & (v > 0.1) & (v < 0.45)
    height = np.where(ramp, 0.5 + 0.5 * (u - 0.62) / 0.3, height)
    f_shape = ((u > 0.12) & (u < 0.17) & (v > 0.08) & (v < 0.45)) | \
              ((u > 0.12) & (u < 0.36) & (v > 0.40) & (v < 0.45)) | \
              ((u > 0.12) & (u < 0.29) & (v > 0.23) & (v < 0.28))
    height = np.where(f_shape, 1.0, height)
    # Normal map (OpenGL : green = +v) from height gradients in meters
    texel = plane_width / w
    dh_dv, dh_du = np.gradient(height * depth, texel)
    n = np.stack([-dh_du, -dh_dv, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=0)
    checker = ((np.floor(u * 24) + np.floor(v * 16)) % 2) * 0.25 + 0.45
    color = np.stack([checker * (0.6 + 0.4 * u), checker * 0.8, checker * (0.6 + 0.4 * v)])
    flip = lambda a: np.flip(a, axis=-2).copy()  # v-up -> top-row first (image convention)
    return flip(color), {'height': flip(height), 'normal': flip(n * 0.5 + 0.5)}


def load_maps(folder, name):
    """Loads <name>_{height,normal,ao,roughness}.png as top-row-first float arrays."""
    maps = {}
    for key in ('height', 'normal', 'ao', 'roughness', 'wall'):
        path = os.path.join(folder, f'{name}_{key}.png')
        if not os.path.exists(path):
            continue
        img = bpy.data.images.load(path)
        img.colorspace_settings.name = 'Non-Color'
        arr = utils.image_to_array(img).astype(np.float32)
        maps[key] = arr if key in ('normal', 'wall') else arr[0]
        levels = len(np.unique(maps[key])) if key == 'height' else ''
        print(f'loaded {key} {img.size[:]} float={img.is_float} {levels and f"distinct height levels={levels}"}')
        bpy.data.images.remove(img)
    return maps


# ------------------------------------------------------------------------
#    Meshes : plane / UV sphere / open cylinder, exact parametric P(u,v), N(u,v)
# ------------------------------------------------------------------------


SHAPES = {
    # name : (closed in u, pole rows, uv scale, tile)
    'plane': (False, False, (1.0, 1.0), False),
    'sphere': (True, True, (4.0, 2.0), True),
    'cylinder': (True, False, (3.0, 1.0), True),
}


def shape_eval(shape, u, v, plane_size):
    if shape == 'plane':
        p = np.stack([(u - 0.5) * plane_size[0], (v - 0.5) * plane_size[1], np.zeros_like(u)], -1)
        return p, np.broadcast_to([0.0, 0.0, 1.0], p.shape)
    theta = 2 * np.pi * u
    if shape == 'sphere':
        lat = np.pi * (v - 0.5)
        n = np.stack([np.cos(lat) * np.cos(theta), np.cos(lat) * np.sin(theta), np.sin(lat)], -1)
        return n.copy(), n
    n = np.stack([np.cos(theta), np.sin(theta), np.zeros_like(u)], -1)
    return np.stack([0.6 * n[..., 0], 0.6 * n[..., 1], (v - 0.5) * 2.0], -1), n


def sample(height, u, v, tile):
    """Bilinear sample of a top-row-first array at UV, like Blender (texel centers at (i+.5)/W)."""
    h, w = height.shape
    x, y = u * w - 0.5, (1 - v) * h - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = x - x0, y - y0
    def at(yy, xx):
        if tile:
            return height[yy % h, xx % w]
        return height[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)]
    return (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + \
           (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy


def make_object(name, shape, nu, nv, plane_size, height=None, depth=0.0):
    closed, poles, uv_scale, tile = SHAPES[shape]
    i, j = np.meshgrid(np.arange(nu + 1), np.arange(nv + 1), indexing='ij')
    vid = (i % nu if closed else i) * (nv + 1) + j
    if poles:
        vid = np.where(j == 0, -1, np.where(j == nv, -2, vid))
    used, vid = np.unique(vid, return_inverse=True)
    vid = vid.reshape(i.shape)
    # Vertex parameters (first occurrence)
    first = np.full(len(used), -1)
    first[vid.ravel()[::-1]] = np.arange(vid.size)[::-1]
    pu, pv = (i.ravel() / nu)[first], (j.ravel() / nv)[first]
    co, nrm = shape_eval(shape, pu, pv, plane_size)
    if height is not None:
        disp = (1 - sample(height, pu * uv_scale[0], pv * uv_scale[1], tile)) * depth
        co = co - nrm * disp[:, None]
    # Quads (a, b) -> corners (0,0) (1,0) (1,1) (0,1); pole rows become triangles
    a, b = np.meshgrid(np.arange(nu), np.arange(nv), indexing='ij')
    a, b = a.ravel(), b.ravel()
    corners = np.array([(0, 0), (1, 0), (1, 1), (0, 1)])
    ci, cj = a[:, None] + corners[:, 0], b[:, None] + corners[:, 1]
    quad_v, quad_uv = vid[ci, cj], np.stack([ci / nu, cj / nv], -1)
    groups = [(np.ones(len(a), bool), [0, 1, 2, 3])]
    if poles:
        groups = [((b > 0) & (b < nv - 1), [0, 1, 2, 3]), (b == 0, [0, 2, 3]), (b == nv - 1, [0, 1, 2])]
    faces, uvs = [], []
    for mask, keep in groups:
        faces += quad_v[mask][:, keep].tolist()
        uvs.append(quad_uv[mask][:, keep].reshape(-1, 2))
    smooth = [True] * len(faces)
    if shape == 'cylinder':
        # Flat caps (2nd material) : a single sided displaced GT shell would show its inside.
        # Own vertices : Cycles 4.4 would otherwise average the side normals with the caps
        rims = np.concatenate([vid[:nu, 0], vid[:nu, nv]])
        caps = [(len(co) + np.arange(nu)[::-1]).tolist(), (len(co) + nu + np.arange(nu)).tolist()]
        co = np.concatenate([co, co[rims]])
        faces += caps
        uvs.append(np.zeros((2 * nu, 2)))
        smooth += [False, False]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(co.tolist(), [], faces)
    uv_layer = mesh.uv_layers.new(name='UVMap')
    uv_layer.data.foreach_set('uv', np.concatenate(uvs).astype(np.float32).ravel())
    mesh.polygons.foreach_set('use_smooth', smooth)
    if shape == 'cylinder':
        mesh.polygons.foreach_set('material_index', [0] * (len(faces) - 2) + [1, 1])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def make_material(name, color_img):
    """Typical user setup : color Image Texture -> Principled BSDF."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    color_node = nodes.new('ShaderNodeTexImage')
    color_node.image = color_img
    color_node.location = (-500, 300)
    mat.node_tree.links.new(color_node.outputs['Color'], nodes['Principled BSDF'].inputs['Base Color'])
    return mat, color_node


def make_reference_material(color_img, pom_material, uv_scale, depth_uv, margin=0.0, passes=9):
    """Re-creation of the popular 'parallax with silhouette clipping' node setup, for comparison only :
    'passes' chained offsets uv += (h * s + s * bias) * view_ts.xy (no occlusion march, refinement,
    shadow or curvature), alpha 0 when the displaced UV leaves [m, 1 - m]."""
    base = pom_material.name  # its maps
    mat = bpy.data.materials.new('reference')
    mat.use_nodes = True
    mat.surface_render_method = 'DITHERED'
    t = module_pom._Tree(mat.node_tree)
    geo = t.node('ShaderNodeNewGeometry').outputs
    tangent = t.node('ShaderNodeTangent', direction_type='UV_MAP').outputs['Tangent']
    bitangent = t.vmath('NORMALIZE', t.vmath('CROSS_PRODUCT', geo['Normal'], tangent))
    view_ts = t.node('ShaderNodeCombineXYZ', t.vmath('DOT_PRODUCT', geo['Incoming'], tangent),
                     t.vmath('DOT_PRODUCT', geo['Incoming'], bitangent), 0.0).outputs[0]
    uv = t.vmath('MULTIPLY', t.node('ShaderNodeTexCoord').outputs['UV'], (*uv_scale, 1.0))
    s = depth_uv / passes
    for _ in range(passes):
        h = t.tex(bpy.data.images[f'{base}_pom_height'], uv)
        uv = t.vmath('MULTIPLY_ADD', view_ts, t.math('MULTIPLY_ADD', h, s, -s), uv)  # bias = -1 : h = 1 at the surface
    centered = t.node('ShaderNodeSeparateXYZ', t.vmath('ABSOLUTE', t.vmath('SUBTRACT', uv, (0.5, 0.5, 0.0)))).outputs
    alpha = t.math('LESS_THAN', t.math('MAXIMUM', centered[0], centered[1]), 0.5 - margin)
    bsdf = mat.node_tree.nodes['Principled BSDF']
    t.set(bsdf.inputs['Base Color'], t.tex(color_img, uv))
    t.set(bsdf.inputs['Roughness'], t.tex(bpy.data.images[f'{base}_pom_roughness'], uv)
          if f'{base}_pom_roughness' in bpy.data.images else 0.5)
    t.set(bsdf.inputs['Normal'], t.named('ShaderNodeNormalMap', {'Color': t.tex(bpy.data.images[f'{base}_pom_normal'], uv)})
          .outputs['Normal'])
    t.set(bsdf.inputs['Alpha'], alpha if uv_scale == (1.0, 1.0) else 1.0)
    return mat


# ------------------------------------------------------------------------
#    Scene, render & metrics
# ------------------------------------------------------------------------


def setup_scene(engine, res):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    scene = bpy.context.scene
    engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
    if engine == 'eevee':
        scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
        scene.eevee.taa_render_samples = 16
    else:
        scene.render.engine = 'CYCLES'
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        for device in prefs.devices:
            device.use = device.type == 'OPTIX'
        scene.cycles.device = 'GPU'
        scene.cycles.samples = 64
        scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.film_transparent = True
    scene.view_settings.view_transform = 'Standard'
    scene.world = bpy.data.worlds.new('World')
    scene.world.color = (0.12, 0.12, 0.13)
    sun_data = bpy.data.lights.new('Sun', 'SUN')
    sun_data.energy = 3.0
    sun_data.angle = math.radians(2)
    sun = bpy.data.objects.new('Sun', sun_data)
    scene.collection.objects.link(sun)
    aim_light(sun, (-0.55, -0.45, 0.7))
    cam = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
    scene.collection.objects.link(cam)
    scene.camera = cam
    return sun, cam


def aim_light(sun, direction):
    sun.rotation_euler = Vector(direction).normalized().to_track_quat('Z', 'Y').to_euler()


def place_camera(cam, shape, elevation, dist, target):
    e = math.radians(elevation)
    if shape == 'plane':  # elevation = angle from the plane normal
        offset = Vector((0, -math.sin(e), math.cos(e)))
    else:  # elevation above the equator
        offset = Vector((0, -math.cos(e), math.sin(e)))
    cam.location = Vector(target) + offset * dist
    cam.rotation_euler = (-offset).to_track_quat('-Z', 'Y').to_euler()


def render(path):
    t0 = time.perf_counter()
    bpy.context.scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    return time.perf_counter() - t0


def read_rgba(path):
    img = bpy.data.images.load(path)
    arr = np.array(img.pixels[:], np.float32).reshape(img.size[1], img.size[0], 4)
    bpy.data.images.remove(img)
    return arr


def save_rgba(path, arr):
    img = bpy.data.images.new('composite', arr.shape[1], arr.shape[0], alpha=True)
    img.pixels.foreach_set(arr.astype(np.float32).ravel())
    img.filepath_raw = path
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


def compare(pom, gt):
    a, g = pom[..., 3] > 0.5, gt[..., 3] > 0.5
    iou = (a & g).sum() / max((a | g).sum(), 1)
    # Silhouette edge error : mismatched pixels per ground truth outline pixel (~ mean offset in px)
    inner = g[1:-1, 1:-1] & g[:-2, 1:-1] & g[2:, 1:-1] & g[1:-1, :-2] & g[1:-1, 2:]
    outline = g[1:-1, 1:-1].sum() - inner.sum()
    edge = (a ^ g).sum() / max(outline, 1)
    both = a & g
    mae = np.abs(pom[..., :3] - gt[..., :3])[both].mean() if both.any() else float('nan')
    return iou, edge, mae


def on_black(arr):
    out = arr.copy()
    out[..., :3] *= out[..., 3:4]
    out[..., 3] = 1
    return out


def shape_views(plane_size):
    """{shape: [(view name, elevation, distance, target)]} (see place_camera)."""
    return {
        'plane': [('v00', 0, 3.0, (0, 0, 0)), ('v45', 45, 3.0, (0, 0, 0)), ('v80', 80, 3.0, (0, 0, 0)),
                  ('edge80', 80, 1.0, (0, plane_size[1] / 2 - 0.1, 0))],
        'sphere': [('v00', 0, 4.0, (0, 0, 0)), ('v45', 45, 4.0, (0, 0, 0)), ('v80', 80, 4.0, (0, 0, 0)),
                   ('limb', 10, 1.0, (-0.95, 0, 0)), ('wide', 40, 9.0, (0.6, 0, -0.5))],
        'cylinder': [('v00', 0, 4.0, (0, 0, 0)), ('v45', 45, 4.0, (0, 0, 0)), ('v80', 80, 4.0, (0, 0, 0)),
                     ('limb', 5, 1.0, (-0.58, 0, 0)), ('wide', 40, 9.0, (0.6, 0, -0.5))],
    }


def render_compare(objects, cam, shape, views, out, tag, engine):
    """Renders each of 'objects' ({'pom', optionally 'flat', 'ref', 'gt': object}) alone from each view, writes
    the frames and cmp_<tag>_<shape>_<view>_<engine>.png (objects | 3x difference to 'gt'). Returns metric lines."""
    results = []
    for view, elevation, dist, target in views:
        place_camera(cam, shape, elevation, dist, target)
        imgs = {}
        for kind, o in objects.items():
            # Only the rendered object in the scene
            for other in objects.values():
                if other.name in bpy.context.scene.collection.objects:
                    bpy.context.scene.collection.objects.unlink(other)
            bpy.context.scene.collection.objects.link(o)
            path = os.path.join(out, f'{tag}_{shape}_{view}_{kind}_{engine}.png')
            dt = render(path)
            imgs[kind] = read_rgba(path)
            print(f'render {shape} {view} {kind}: {dt:.2f}s')
        if 'gt' in imgs:
            iou, edge, mae = compare(imgs['pom'], imgs['gt'])
            line = f'{tag} {shape} {view} {engine}: IoU={iou:.4f} edge_px={edge:.2f} MAE={mae:.4f}'
            if 'flat' in imgs:
                iou_f, edge_f, mae_f = compare(imgs['flat'], imgs['gt'])
                line += f' | plain POM: IoU={iou_f:.4f} edge_px={edge_f:.2f} MAE={mae_f:.4f}'
            if 'ref' in imgs:
                iou_r, edge_r, mae_r = compare(imgs['ref'], imgs['gt'])
                line += f' | reference: IoU={iou_r:.4f} edge_px={edge_r:.2f} MAE={mae_r:.4f}'
            print('METRIC', line)
            results.append(line)
            diff = np.abs(on_black(imgs['pom']) - on_black(imgs['gt'])) * 3
            diff[..., 3] = 1
            row = [on_black(imgs[k]) for k in ('pom', 'flat', 'ref', 'gt') if k in imgs] + [diff]
            save_rgba(os.path.join(out, f'cmp_{tag}_{shape}_{view}_{engine}.png'), np.concatenate(row, 1))
    return results


# ------------------------------------------------------------------------
#    Main
# ------------------------------------------------------------------------


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument('--out', required=True)
    p.add_argument('--maps')
    p.add_argument('--name', default='cobble')
    p.add_argument('--color')
    p.add_argument('--synthetic', action='store_true')
    p.add_argument('--shapes', default='plane,sphere,cylinder')
    p.add_argument('--views', default='')
    p.add_argument('--engine', default='eevee')
    p.add_argument('--quality', default='MEDIUM')
    p.add_argument('--depth', type=float, default=0.04)
    p.add_argument('--res', default='960x540')
    p.add_argument('--no-gt', action='store_true')
    p.add_argument('--no-light', action='store_true')
    p.add_argument('--flat', action='store_true', help='also render without curvature (plain POM)')
    p.add_argument('--timing', action='store_true')
    p.add_argument('--reference', action='store_true', help='also render the 9-pass offset parallax reference')
    p.add_argument('--sun', help='x,y,z towards the sun, set after the materials (tests light drivers)')
    p.add_argument('--relief-shadows', default='off', choices=('off', 'on', 'flag'),
                   help="generate(relief_shadows=); 'flag': only material.use_transparent_shadow (control)")
    p.add_argument('--ground', type=float, help='add a ground plane this far below each object (the plane: 0.3 m '
                                                'more; cast shadows, alpha metrics are then meaningless)')
    args = p.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    res = tuple(int(x) for x in args.res.split('x'))
    sun, cam = setup_scene(args.engine, res)
    print('Blender', bpy.app.version_string, bpy.context.scene.render.engine)

    if args.synthetic:
        color, maps = synthetic_maps(args.depth, 2.0)
        color_img = module_pom.new_image('synthetic_color', color, is_float=False)
        tag = 'synth'
        plane_size = (2.0, 2.0 * color.shape[1] / color.shape[2])
    else:
        maps = load_maps(args.maps, args.name)
        color_img = bpy.data.images.load(args.color)
        tag = args.name
        plane_size = (2.0, 2.0 * color_img.size[1] / color_img.size[0])
    height = maps['height']
    light = None if args.no_light else sun

    if args.timing:
        return timing(args, maps, color_img, plane_size, light)

    views = shape_views(plane_size)
    results = []
    for shape in args.shapes.split(','):
        uv_scale, tile = SHAPES[shape][2], SHAPES[shape][3]
        low = {'plane': (1, 1), 'sphere': (64, 32), 'cylinder': (64, 1)}[shape]
        obj = make_object(f'{shape}_pom', shape, *low, plane_size)
        mat, color_node = make_material(f'{shape}_pom', color_img)
        cap_mat = bpy.data.materials.new('cap')
        obj.data.materials.append(mat)
        obj.data.materials.append(cap_mat)
        mapping = mat.node_tree.nodes.new('ShaderNodeMapping')
        mapping.inputs['Scale'].default_value = (*uv_scale, 1.0)
        mat.node_tree.links.new(mat.node_tree.nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])
        mat.node_tree.links.new(mapping.outputs['Vector'], color_node.inputs['Vector'])
        module_pom.generate(obj, mat, color_node, maps, args.depth, args.quality, tile, light,
                            relief_shadows=args.relief_shadows == 'on')
        mat.use_transparent_shadow = args.relief_shadows != 'off'
        objects = {'pom': obj}
        ground = None
        if args.ground is not None:
            ground = make_object('ground', 'plane', 1, 1, (20.0, 20.0))
            ground.location.z = min(v.co.z for v in obj.data.vertices) - args.ground - (0.3 if shape == 'plane' else 0)
        if args.flat:
            flat = obj.copy()
            flat.data = obj.data.copy()
            flat.data.attributes.remove(flat.data.attributes['pom_II'])
            bpy.context.scene.collection.objects.link(flat)
            objects['flat'] = flat
        if args.reference:
            ref = obj.copy()
            ref.data = obj.data.copy()
            world_per_u = {'plane': plane_size[0], 'sphere': 2 * math.pi, 'cylinder': 2 * math.pi * 0.6}[shape]
            ref.data.materials[0] = make_reference_material(color_img, mat, uv_scale, args.depth * uv_scale[0] / world_per_u)
            bpy.context.scene.collection.objects.link(ref)
            objects['ref'] = ref
        if not args.no_gt:
            hi = {'plane': (height.shape[1], height.shape[0]), 'sphere': (1024, 512), 'cylinder': (1024, 512)}[shape]
            gt = make_object(f'{shape}_gt', shape, *hi, plane_size, height, args.depth)
            gt_mat = mat.copy()
            pom_node = gt_mat.node_tree.nodes[module_pom.NODE_NAME]
            pom_node.inputs['Depth'].default_value = 0.0
            pom_node.inputs['Normal Strength'].default_value = 0.0
            pom_node.inputs['Wall Fix'].default_value = 0.0
            gt.data.materials.append(gt_mat)
            gt.data.materials.append(cap_mat)
            module_pom.bake_surface_attributes(gt.data)
            objects['gt'] = gt
        if args.sun:
            aim_light(sun, [float(x) for x in args.sun.split(',')])
        selected = [v for v in views[shape] if not args.views or v[0] in args.views.split(',')]
        results += render_compare(objects, cam, shape, selected, args.out, tag, args.engine)
        for o in list(objects.values()) + ([ground] if ground else []):
            bpy.data.objects.remove(o)
    with open(os.path.join(args.out, f'metrics_{tag}_{args.engine}.txt'), 'a') as f:
        f.write('\n'.join([f'# Blender {bpy.app.version_string} {args.quality}'] + results) + '\n')


def timing(args, maps, color_img, plane_size, light):
    """Shader compile vs steady-state frame time per quality preset (1 plane + 1 sphere in view).
    'NONE' = same scene with the plain color material (baseline)."""
    scene = bpy.context.scene
    is_eevee = scene.render.engine != 'CYCLES'
    cam = scene.camera
    place_camera(cam, 'sphere', 20, 5.0, (0, 0, 0))
    for quality in ('NONE', 'LOW', 'MEDIUM', 'HIGH'):
        objs = []
        for shape, offset in (('plane', (-1.2, 0, 0)), ('sphere', (1.2, 0, 0))):
            obj = make_object(f'{shape}_{quality}', shape, *{'plane': (1, 1), 'sphere': (64, 32)}[shape], plane_size)
            obj.location = offset
            obj.rotation_euler = (math.radians(70), 0, 0) if shape == 'plane' else (0, 0, 0)
            mat, color_node = make_material(f'{shape}_{quality}', color_img)
            # Random dummy chain : unique shader source so no disk shader cache can hide compile time
            nt = mat.node_tree
            value = nt.nodes.new('ShaderNodeNewGeometry').outputs['Pointiness']
            for _ in range(8):
                m = nt.nodes.new('ShaderNodeMath')
                m.operation = random.choice(['ADD', 'MULTIPLY', 'SUBTRACT', 'MAXIMUM', 'MINIMUM', 'SINE'])
                nt.links.new(value, m.inputs[0])
                m.inputs[1].default_value = random.random()
                value = m.outputs[0]
            obj.data.materials.append(mat)
            m = nt.nodes.new('ShaderNodeMath')
            m.operation = 'MULTIPLY_ADD'
            nt.links.new(value, m.inputs[0])
            m.inputs[1].default_value = 1e-6
            if quality != 'NONE':
                pom = module_pom.generate(obj, mat, color_node, maps, args.depth, quality, shape != 'plane', light)
                nt.links.new(pom.outputs['Specular'], m.inputs[2])
            bsdf = nt.nodes['Principled BSDF']
            nt.links.new(m.outputs[0], bsdf.inputs['Specular IOR Level'])
            objs.append(obj)
        path = os.path.join(args.out, f'timing_{quality}_{args.engine}.png')
        if is_eevee:
            scene.eevee.taa_render_samples = 1
        else:
            scene.cycles.samples = 16
            scene.cycles.use_denoising = False
        first = render(path)
        second = min(render(path) for _ in range(2))
        if is_eevee:
            scene.eevee.taa_render_samples = 129
            frame = (min(render(path) for _ in range(2)) - second) / 128
            print(f'TIMING {bpy.app.version_string} {quality}: first={first:.2f}s second={second:.3f}s '
                  f'compile~{first - second:.2f}s frame={frame * 1000:.1f}ms/sample '
                  f'({scene.render.resolution_x}x{scene.render.resolution_y})')
        else:
            print(f'TIMING {bpy.app.version_string} {quality} cycles: first={first:.2f}s second={second:.2f}s (16spp)')
        for obj in objs:
            bpy.data.objects.remove(obj)


if __name__ == '__main__':
    main()
