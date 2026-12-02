"""Contact patch (module_contact) as a user: objects on a Poly Haven floor made with the operator, the Contact Patch
operator run headless, renders of POM only | POM + patch | ground truth (the whole floor as a dense mesh displaced by the
material's own height image, harness ground-truth material) | 'ref' (the patch over the whole floor: same shading as the
patch, no seam), same camera and light.

BLENDER_USER_SCRIPTS=TMP blender -b --factory-startup --python dev/contact_test.py -- --set DIR --out OUT
    [--scenes flat,curved] [--views v45,v70,v82] [--engine eevee|cycles] [--res 1280x720] [--scale 0.06]
    [--margin 2] [--spacing 3] [--samples 32] [--no-settle] [--check] [--no-gt] [--no-ref] [--perf]

DIR: a Poly Haven set folder (work/ph/cobblestone_floor_04). Scenes: 'flat' = 1.5 m plane, a cylinder and a sphere
settled on it; 'curved' = a 1 m sphere floor (texture tiled 4 x 2, turned so the contact is on its equator), a cylinder
settled on its top. Views: elevation from the floor normal at the contact.
Writes OUT/contact_<scene>_<object>_<view>_<engine>.png (columns pom | patch | ref | gt; rows: full frames, contact crop
and its object mask (floor = holdout), front and side seam crops (on the patch edge), all crops 100% shown at 200%, then
|variant - pom| x 4) and metric lines (object mask IoU / edge px vs gt in the contact crop, colour MAE of the contact and
seam crops vs gt and vs ref, render times, triangles, operator time) to OUT/metrics_<engine>.txt.
--perf (first scene and view only): steady render times of POM only, of transparent shadows alone, and of the patch at
Spacing 1..4, with the contact mask vs gt.
--check (first scene): the patch's displaced vertices vs the height image sampled in numpy at the same UVs, Depth driver,
re-run idempotence, move + re-run, Generate re-run keeps the patch, remove (render identical to before), save -> reopen.
"""
import argparse
import glob
import math
import os
import subprocess
import sys
import time

import bmesh
import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

DEV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DEV)
import maps_test as M  # noqa: E402  (also pom_harness, compare and the add-on modules on sys.path)
import pom_harness as H  # noqa: E402
import module_contact  # noqa: E402
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402

LOG = []


def log(*items):
    line = ' '.join(str(i) for i in items)
    print('CONTACT', line)
    LOG.append(line)


def solid(name, kind, size, location, color=(0.55, 0.5, 0.45)):
    """Cylinder (radius, height) standing on 'location' or sphere (radius) resting on it, own grey material."""
    bm = bmesh.new()
    if kind == 'cylinder':
        bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=size[0], radius2=size[0], depth=size[1],
                              matrix=Matrix.Translation((0, 0, size[1] / 2)))
    else:
        bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=size[0],
                                  matrix=Matrix.Translation((0, 0, size[0])))
    for face in bm.faces:
        face.smooth = kind == 'sphere' or len(face.verts) == 4
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Roughness'].default_value = 0.45
    mesh.materials.append(mat)
    return obj


def contact_op(ctx, floor, objects, margin, spacing, settle, method='PATCH'):
    scene = bpy.context.scene
    scene.spom.contact_margin, scene.spom.contact_spacing, scene.spom.contact_settle_bool = margin, spacing, settle
    scene.spom.contact_method_enum = method
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objects or o == floor)
    bpy.context.view_layer.objects.active = floor
    with bpy.context.temp_override(**ctx, object=floor, active_object=floor,
                                   selected_objects=list(objects) + [floor]):
        assert bpy.ops.spom.contact_patch.poll()
        t0 = time.perf_counter()
        assert bpy.ops.spom.contact_patch() == {'FINISHED'}
        dt = time.perf_counter() - t0
    patch = module_contact.patch_object(floor)
    tris = sum(len(p.vertices) - 2 for p in patch.data.polygons) if patch else 0
    image = bpy.data.images.get(f'{floor.data.materials[0].name}_pom_objects')
    extra = f', map {image.size[0]} x {image.size[1]}' if method == 'MAP' and image else ''
    log(f'operator {method} {floor.name}: {dt:.3f} s, {tris:,} triangles{extra}, objects at',
        [tuple(round(v, 4) for v in o.location) for o in objects])
    return patch, dt


def remove_op(ctx, floor, objects=()):
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objects or o == floor)
    bpy.context.view_layer.objects.active = floor
    with bpy.context.temp_override(**ctx, object=floor, active_object=floor, selected_objects=list(objects) + [floor]):
        assert bpy.ops.spom.contact_remove() == {'FINISHED'}


def evaluated_co(obj):
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    co = np.empty(len(ev.data.vertices) * 3, np.float32)
    ev.data.vertices.foreach_get('co', co)
    return co.reshape(-1, 3)


def point_attr(mesh, name):
    a = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.attributes[name].data.foreach_get('vector', a)
    return a.reshape(-1, 3)


def height_check(patch, material):
    """Max distance (m) between the evaluated patch and its flat vertices + spom_dir x (h - 1) x Depth, h the height
    image sampled in numpy (Blender's bilinear convention) at the Mapping of the vertex UVs: the geometry the shader
    marches."""
    relief = module_contact.Relief(material)
    mesh = patch.data
    co = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get('co', co)
    expected = co.reshape(-1, 3) + point_attr(mesh, 'spom_dir') * \
        ((relief.height(point_attr(mesh, 'spom_uv')[:, :2]) - 1) * relief.depth)[:, None]
    scale = np.array(patch.matrix_world.to_3x3())
    err = np.linalg.norm((evaluated_co(patch) - expected) @ scale.T, axis=1)
    return err.max(), err.mean()


def holdout(mat):
    """Copy of 'mat' whose surface is a holdout where it is opaque (same alpha): renders an object mask."""
    copy = mat.copy()
    nt = copy.node_tree
    bsdf = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled')
    output = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeOutputMaterial' and n.is_active_output)
    mix = nt.nodes.new('ShaderNodeMixShader')
    alpha = module_pom.upstream(bsdf.inputs['Alpha'])
    if alpha is not None:
        nt.links.new(alpha, mix.inputs['Fac'])
    else:
        mix.inputs['Fac'].default_value = 1.0
    nt.links.new(nt.nodes.new('ShaderNodeBsdfTransparent').outputs[0], mix.inputs[1])
    nt.links.new(nt.nodes.new('ShaderNodeHoldout').outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], output.inputs['Surface'])
    return copy


def look(cam, target, normal, elevation, dist, lens=50):
    """Camera 'elevation' degrees from 'normal' at 'target', on the side of world -y (for a +z normal)."""
    normal = Vector(normal).normalized()
    side = Vector((0, -1, 0)) - normal * normal.dot(Vector((0, -1, 0)))
    if side.length < 1e-6:
        side = Vector((1, 0, 0)) - normal * normal.x
    side.normalize()
    e = math.radians(elevation)
    cam.location = Vector(target) + (normal * math.cos(e) + side * math.sin(e)) * dist
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens
    bpy.context.view_layer.update()  # matrix_world for world_to_camera_view


def pixel(cam, point):
    scene = bpy.context.scene
    p = world_to_camera_view(scene, cam, Vector(point))
    return int(round(p.x * scene.render.resolution_x)), int(round((1 - p.y) * scene.render.resolution_y))


def crop(img, center, size):
    x, y = center
    w, h = size
    x0, y0 = min(max(x - w // 2, 0), img.shape[1] - w), min(max(y - h // 2, 0), img.shape[0] - h)
    return img[y0:y0 + h, x0:x0 + w]


def shot(out, name):
    path = os.path.join(out, 'frames', name + '.png')
    dt = H.render(path)
    return H.read_rgba(path)[::-1], dt  # top row first, alpha kept


def mask_metrics(a, g):
    """IoU and edge error (mismatched pixels per ground-truth outline pixel) of two alpha masks."""
    a, g = a > 0.5, g > 0.5
    iou = (a & g).sum() / max((a | g).sum(), 1)
    inner = g[1:-1, 1:-1] & g[:-2, 1:-1] & g[2:, 1:-1] & g[1:-1, :-2] & g[1:-1, 2:]
    outline = g[1:-1, 1:-1].sum() - inner.sum()
    return iou, (a ^ g).sum() / max(outline, 1)


def diff4(a, b):
    d = np.abs(H.on_black(a) - H.on_black(b)) * 4
    d[..., 3] = 1
    return np.minimum(d, 1)


def mae(a, b):
    return float(np.abs(a[..., :3] - b[..., :3]).mean())


# Scenes besides 'flat' and 'curved': (Poly Haven set, floor size m, Mapping scale, Displacement scale, views)
SCENES = {'pole': (None, 1.5, 1.0, None, 'v70,v82'),
          'suzanne': (None, 8.0, 4.0, None, 'user'),  # the user's case (work/extrude/depth_change.py)
          'gravel': ('ganges_river_pebbles', 2.16, 1.0, 0.12, 'v45')}
USER_CAMERA = ((0.6, -4.2, 0.55), (0.0, -0.8, 0.1))
# Ground truth region (x0, x1, y0, y1) and grid step (m) of the large floors
GT_REGION = {'suzanne': ((-2.2, 2.2, -2.7, 2.0), 0.003), 'gravel': ((-0.75, 0.75, -0.75, 0.75), 0.001)}


def build_scene(args, kind, ctx, files, sun):
    """Floor with the operator's material + objects. Returns floor, material, objects, normal at the contact,
    gt_spec."""
    scene = bpy.context.scene
    H.aim_light(sun, (-0.55, -0.45, 0.7))  # harness default (the suzanne / gravel scenes change it)
    set_name, size, mapping, disp_scale, _ = SCENES.get(kind, (None, 1.5, 1.0, None, None))
    if set_name:
        files = M.set_files(glob.glob(os.path.join(os.path.dirname(args.set), set_name, '*_diff_*'))[0])
    color_img = bpy.data.images.load(files['color'], check_existing=True)
    shape_hw = (color_img.size[1], color_img.size[0])
    values = M.file_values(files['height'], shape_hw)
    scale = disp_scale or args.scale
    if kind == 'curved':
        size, uv_scale, tile, low = (1.5, 1.5), (4.0, 2.0), True, (64, 32)
        H.SHAPES['sphere'] = (True, True, uv_scale, tile)
        floor = H.make_object('floor', 'sphere', *low, size)
        floor.rotation_euler = (-math.pi / 2, 0, 0)  # u 0.75 on the equator (normal -y) -> top (+z)
        spec = ('sphere', 2048 * 2, 1024 * 2, size, uv_scale, tile)
    else:
        size, uv_scale = (size, size), (mapping, mapping)
        tile = kind not in ('flat', 'pole')
        H.SHAPES['plane'] = (False, False, uv_scale, tile)
        floor = H.make_object('floor', 'plane', 1, 1, size)
        spec = ('plane', 2048, 2048, size, uv_scale, tile) if kind not in GT_REGION else \
            ('region', *GT_REGION[kind], size[0], uv_scale, tile)
    _, lo, hi = module_pbr_maps.height_from_file(values, tile)
    if args.depth and kind in ('suzanne', 'gravel'):
        scale = args.depth / (hi - lo)
    scene.spom.tile_bool, scene.spom.depth = tile, scale * (hi - lo)
    mat = M.make_material(f'floor_{kind}', files, 'linked', scale, uv_scale)
    floor.data.materials.append(mat)
    floor.data.materials.append(bpy.data.materials.new('cap'))
    M.generate(ctx, floor, mat)
    depth = mat.node_tree.nodes[module_pom.NODE_NAME].inputs['Depth'].default_value
    log(f'scene {kind}: depth {depth * 1000:.1f} mm')
    normal = (0, 0, 1)
    if kind == 'flat':
        objects = [solid('cylinder', 'cylinder', (0.1, 0.3), (-0.22, 0.12, 0.0)),
                   solid('sphere', 'sphere', (0.15,), (0.26, 0.16, 0.0), (0.45, 0.5, 0.55))]
    elif kind == 'curved':
        objects = [solid('post', 'cylinder', (0.07, 0.25), (0.0, 0.0, 1.0))]
    elif kind == 'pole':
        objects = [solid('pole', 'cylinder', (0.012, 0.6), (0.0, 0.1, 0.0))]
    elif kind == 'suzanne':
        bpy.ops.mesh.primitive_monkey_add(size=2.5, location=(0, 0, -0.3))
        suz = bpy.context.object
        suz.name = 'suzanne'
        suz.rotation_euler = (-1.2, 0, 0)
        for poly in suz.data.polygons:
            poly.use_smooth = True
        suz.modifiers.new('subdivision', 'SUBSURF').levels = 2
        suz.data.materials.append(solid_material('blue', (0.15, 0.3, 0.35)))
        objects = [suz]
        H.aim_light(sun, (-0.4, -0.6, 0.7))
    else:  # gravel: a wooden box pushed into the pebbles, low sun
        bpy.ops.mesh.primitive_cube_add(size=0.3)
        box = bpy.context.object
        box.name = 'box'
        box.rotation_euler = (0.35, 0.25, 0.6)
        bpy.context.view_layer.update()
        low = min((box.matrix_world @ v.co).z for v in box.data.vertices)
        box.location.z = -low - 1.3 * depth
        box.data.materials.append(solid_material('wood', (0.42, 0.2, 0.07)))
        objects = [box]
        H.aim_light(sun, (0.8, 0.25, 0.42))
    bpy.context.view_layer.update()
    return floor, mat, objects, normal, spec


def solid_material(name, color):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.diffuse_color = (*color, 1)
    bsdf = mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*color, 1)
    bsdf.inputs['Roughness'].default_value = 0.5
    return mat


def gt_region(name, spec, height, depth):
    """Dense plane over a world region of a flat floor at z = 0 (UV = floor UV), displaced like the shader marches."""
    _, (x0, x1, y0, y1), step, size, uv_scale, tile = spec
    xs, ys = np.arange(x0, x1 + step / 2, step), np.arange(y0, y1 + step / 2, step)
    X, Y = np.meshgrid(xs, ys)
    U, V = X / size + 0.5, Y / size + 0.5
    Z = -(1 - H.sample(height, U * uv_scale[0], V * uv_scale[1], tile)) * depth
    ny, nx = X.shape
    i, j = np.meshgrid(np.arange(ny - 1), np.arange(nx - 1), indexing='ij')
    base = (i * nx + j).ravel()
    quads = np.stack([base, base + 1, base + nx + 1, base + nx], 1)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(nx * ny)
    mesh.vertices.foreach_set('co', np.stack([X, Y, Z], -1).astype(np.float32).ravel())
    mesh.loops.add(quads.size)
    mesh.loops.foreach_set('vertex_index', quads.astype(np.int32).ravel())
    mesh.polygons.add(len(quads))
    mesh.polygons.foreach_set('loop_start', np.arange(0, quads.size, 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.polygons.foreach_set('use_smooth', np.ones(len(quads), bool))
    uv = np.stack([U, V], -1).reshape(-1, 2)[quads.ravel()]
    mesh.uv_layers.new(name='UVMap').data.foreach_set('uv', uv.astype(np.float32).ravel())
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def gt_floor(floor, mat, spec):
    """The floor (or a region of it) as a dense mesh displaced by the material's height image, harness ground-truth
    material."""
    height = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)
    depth = mat.node_tree.nodes[module_pom.NODE_NAME].inputs['Depth'].default_value
    if spec[0] == 'region':
        gt = gt_region('floor_gt', spec, height, depth)
    else:
        shape, nu, nv, size, uv_scale, tile = spec
        gt = H.make_object('floor_gt', shape, nu, nv, size, height, depth)
    gt.matrix_world = floor.matrix_world
    gt_mat = mat.copy()
    pom = gt_mat.node_tree.nodes[module_pom.NODE_NAME]
    pom.inputs['Depth'].default_value = 0.0
    pom.inputs['Normal Strength'].default_value = 0.0
    pom.inputs['Wall Fix'].default_value = 0.0
    for fc in list(gt_mat.node_tree.animation_data.drivers if gt_mat.node_tree.animation_data else []):
        if 'Depth' in fc.data_path:
            gt_mat.node_tree.animation_data.drivers.remove(fc)
    gt_mat.use_transparent_shadow = False
    gt.data.materials.append(gt_mat)
    gt.data.materials.append(floor.data.materials[1])
    module_pom.bake_surface_attributes(gt.data)
    log(f'gt floor: {sum(len(p.vertices) - 2 for p in gt.data.polygons):,} triangles')
    return gt


def front_contact(obj):
    """Where the object meets the floor plane (z = 0) on the camera side (-y), below its bounding box centre."""
    bvh = module_contact._objects_bvh([obj])[0]
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    p = Vector((sum(c.x for c in corners) / 8, min(c.y for c in corners) - 0.05, 0.0))
    while (bvh.find_nearest(p)[3] or 1.0) > 0.003 and p.y < 10:
        p.y += 0.002
    return p


def views_for(args, kind, objects, normal):
    """(object, view name, elevation, distance, aim point, contact point)."""
    out = []
    names = args.views if kind in ('flat', 'curved') else SCENES[kind][4]
    for obj in objects:
        lo = min((obj.matrix_world @ v.co).z for v in obj.data.vertices)
        radius = max(obj.dimensions.x, obj.dimensions.y) / 2
        base = Vector((obj.location.x, obj.location.y, lo))
        for view in names.split(','):
            if view == 'user':
                out.append((obj, view, None, None, Vector(USER_CAMERA[1]), front_contact(obj)))
                continue
            elevation = float(view[1:])
            dist = {45: 1.1, 70: 1.0, 82: 1.0}.get(int(elevation), 1.0) + radius * 2
            if kind == 'gravel':
                base = front_contact(obj) + Vector((0, 0.1, 0))
                out.append((obj, view, elevation, 1.3, base, front_contact(obj)))
                continue
            if obj.name.startswith('sphere'):  # lowest point of the outline seen from the camera
                e = math.radians(90 - elevation)
                contact = base + Vector((0, 0, radius)) + Vector((0, -math.sin(e), -math.cos(e))) * radius
            else:  # front of the base
                contact = base + Vector((0, -radius, 0))
            out.append((obj, view, elevation, dist, base, contact))
    return out


def place(cam, view, normal):
    """Camera of a views_for entry."""
    obj, name, elevation, dist, base, contact = view
    if name == 'user':
        cam.location = USER_CAMERA[0]
        cam.rotation_euler = (Vector(USER_CAMERA[1]) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        cam.data.lens = 50
        bpy.context.view_layer.update()
    else:
        look(cam, base, normal, elevation, dist)


def seam_points(obj, base, margin):
    """Floor points (z = 0 plane through the base) where the distance to 'obj' reaches 'margin': the patch edge in
    front (-y) and on the side (-x)."""
    bvh = module_contact._objects_bvh([obj])[0]
    points = []
    for direction in (Vector((0, -1, 0)), Vector((-1, 0, 0))):
        p = Vector(base)
        while (bvh.find_nearest(p)[3] or 0) < margin:
            p += direction * 0.002
        points.append(p)
    return points


def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    p = argparse.ArgumentParser()
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--scenes', default='flat,curved')
    p.add_argument('--views', default='v45,v70,v82')
    p.add_argument('--engine', default='eevee')
    p.add_argument('--res', default='1280x720')
    p.add_argument('--scale', type=float, default=0.06)
    p.add_argument('--margin', type=float, default=2.0)
    p.add_argument('--spacing', type=float, default=3.0)
    p.add_argument('--samples', type=int, default=32)
    p.add_argument('--no-settle', action='store_true')
    p.add_argument('--check', action='store_true')
    p.add_argument('--no-gt', action='store_true')
    p.add_argument('--no-ref', action='store_true')
    p.add_argument('--methods', default='patch,map', help='contact variants rendered besides pom and gt')
    p.add_argument('--world', type=float, default=None, help='uniform world strength (sky light), default: harness dark grey')
    p.add_argument('--sun', default=None, help='direction towards the sun "x,y,z", overrides the scene default')

    p.add_argument('--depth', type=float, default=0.0, help='suzanne / gravel scenes: relief Depth (m), 0 = from --scale')
    p.add_argument('--perf', action='store_true', help='first scene, first view: render times and contact mask vs '
                                                      'ground truth for Spacing 1, 2, 3, 4 (no other renders)')
    args = p.parse_args(argv)
    args.out, args.set = os.path.abspath(args.out), os.path.abspath(args.set)
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    M.install()
    color = glob.glob(os.path.join(args.set, '*_diff_*'))[0]
    files = M.set_files(color)
    ctx = M.node_editor()
    res = tuple(int(v) for v in args.res.split('x'))
    sun, cam = H.setup_scene(args.engine, res)
    scene = bpy.context.scene
    scene.spom.light, scene.spom.quality_enum = sun, 'MEDIUM'
    if args.engine == 'eevee':
        scene.eevee.taa_render_samples = args.samples
    log(f'Blender {bpy.app.version_string} {args.engine} {res}')
    results = []

    for kind in args.scenes.split(','):
        floor, mat, objects, normal, spec = build_scene(args, kind, ctx, files, sun)
        if args.world is not None:  # Blender 5 worlds use nodes: world.color alone is ignored
            scene.world.color = (args.world,) * 3
            if scene.world.use_nodes:
                scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (args.world,) * 3 + (1.0,)
        if args.sun:
            H.aim_light(sun, tuple(float(v) for v in args.sun.split(',')))

        settle = not args.no_settle and kind in ('flat', 'curved', 'pole')
        # Settle with the operator, then back to POM only for the 'pom' frames
        if settle:
            contact_op(ctx, floor, objects, args.margin, args.spacing, True)
            remove_op(ctx, floor)
        assert module_contact.patch_object(floor) is None and not mat.use_transparent_shadow
        views = views_for(args, kind, objects, normal)
        frames = {}
        hold = holdout(mat)

        def render_all(variant, meshes=None):
            """Frames of every view, or object masks if 'meshes' (their floor material swapped for a holdout)."""
            saved = [m.data.materials[0] for m in meshes or ()]
            for m in meshes or ():
                m.data.materials[0] = hold if m.data.materials[0] == mat else holdout(m.data.materials[0])
            for v in views:
                place(cam, v, normal)
                tag = variant + ('_mask' if meshes else '')
                frames[v[0].name, v[1], tag] = shot(args.out, f'{kind}_{v[0].name}_{v[1]}_{tag}')
            for m, old in zip(meshes or (), saved):
                m.data.materials[0] = old
        render_all('pom')
        if args.perf:
            perf(args, ctx, floor, mat, objects, views[0], cam, spec, normal)
            break
        render_all('pom', [floor])
        info = dict(pom=(0, 0.0))

        if 'patch' in args.methods:
            patch, op_time = contact_op(ctx, floor, objects, args.margin, args.spacing, False)
            info['patch'] = (sum(len(p.vertices) - 2 for p in patch.data.polygons), op_time)
            err_max, err_mean = height_check(patch, mat)
            log(f'height check {kind}: max {err_max * 1e6:.1f} um, mean {err_mean * 1e6:.2f} um')
            assert err_max < 1e-4, 'patch height does not match the height image'
            if args.check and kind == args.scenes.split(',')[0]:
                check(args, ctx, floor, mat, objects, frames, views, cam)
                patch = module_contact.patch_object(floor)
            render_all('patch')
            render_all('patch', [floor, patch])
            remove_op(ctx, floor)
        if 'map' in args.methods:
            _, op_time = contact_op(ctx, floor, objects, args.margin, args.spacing, False, 'MAP')
            info['map'] = (0, op_time)
            if args.check and kind == args.scenes.split(',')[0]:
                check_map(args, ctx, floor, mat, objects, frames, views, cam, normal)
            render_all('map')
            render_all('map', [floor])

        if not args.no_gt:
            gt = gt_floor(floor, mat, spec)
            floor.hide_render = True
            render_all('gt')
            render_all('gt', [gt])
            gt.hide_render = True
            floor.hide_render = False
        if not args.no_ref:
            # The patch over the whole view (seam-free reference with the patch's shading)
            contact_op(ctx, floor, objects, 10.0, args.spacing, False)
            floor.hide_render = True
            render_all('ref')
            floor.hide_render = False
        report(args, kind, views, frames, cam, info, results, normal)
        remove_op(ctx, floor)
        for o in list(bpy.data.objects):
            if o.type == 'MESH':
                bpy.data.objects.remove(o)

    with open(os.path.join(args.out, f'metrics_{args.engine}.txt'), 'a') as f:
        f.write('\n'.join([f'# Blender {bpy.app.version_string} {args.engine} margin {args.margin} spacing {args.spacing}']
                          + LOG + results) + '\n')
    M.addon_utils.disable(M.NAME)
    print('CONTACT_TEST DONE')


def error_map(a, g):
    """Which surface the camera ray hit, variant vs ground truth: grey both the object, red object only in the variant,
    blue object only in the ground truth, black both the floor (or nothing)."""
    a, g = a > 0.5, g > 0.5
    out = np.zeros((*a.shape, 4), np.float32)
    out[..., 3] = 1
    out[a & g, :3] = 0.45
    out[a & ~g, :3] = (1.0, 0.15, 0.1)
    out[~a & g, :3] = (0.1, 0.5, 1.0)
    return out


def report(args, kind, views, frames, cam, info, results, normal):
    C = M.C
    for v in views:
        obj, view, elevation, dist, base, contact = v
        place(cam, v, normal)
        f = {k[2]: x for k, x in frames.items() if k[:2] == (obj.name, view)}
        contact_px = pixel(cam, contact)
        depth = bpy.data.objects['floor'].data.materials[0].node_tree.nodes[module_pom.NODE_NAME].inputs['Depth'].default_value
        near, side = (pixel(cam, q) for q in seam_points(obj, base, args.margin * depth))
        size = (320, 180)  # 100% crops, shown at 200% (same size as the half frames)
        variants = [x for x in ('pom', 'patch', 'map', 'ref', 'gt') if x in f]
        img = {x: f[x][0] for x in variants}
        line = f'{kind} {obj.name} {view} {args.engine} depth {depth * 1000:.1f}mm:'
        cut = lambda a, c: crop(a, c, size)  # noqa: E731
        if 'gt' in img:
            for x in ('pom', 'patch', 'map'):
                if x not in img:
                    continue
                iou, edge = mask_metrics(cut(f[x + '_mask'][0], contact_px)[..., 3], cut(f['gt_mask'][0], contact_px)[..., 3])
                wrong = int(((f[x + '_mask'][0][..., 3] > 0.5) ^ (f['gt_mask'][0][..., 3] > 0.5)).sum())
                line += f' {x}: IoU {iou:.4f} edge {edge:.2f}px frame {wrong}px MAE contact ' \
                        f'{mae(cut(img[x], contact_px), cut(img["gt"], contact_px)):.4f}' \
                        f' seam near {mae(cut(img[x], near), cut(img["gt"], near)):.4f}' \
                        f' side {mae(cut(img[x], side), cut(img["gt"], side)):.4f} |'
        if 'ref' in img:
            for x in ('pom', 'patch', 'map'):
                if x in img:
                    line += f' {x} vs ref: contact {mae(cut(img[x], contact_px), cut(img["ref"], contact_px)):.4f} |'
        line += ' render ' + ' '.join(f'{x} {f[x][1]:.2f}s' for x in variants) + ' | ' + \
            ', '.join(f'{x} {tris:,} tris op {op:.3f}s' for x, (tris, op) in info.items() if x != 'pom')
        log('METRIC', line)
        results.append(line)
        up = lambda a: np.repeat(np.repeat(H.on_black(a), 2, 0), 2, 1)  # noqa: E731
        blank = np.zeros((2 * size[1], 2 * size[0], 4), np.float32)
        rows = [[C.half(H.on_black(img[x])) for x in variants],
                [up(cut(img[x], contact_px)) for x in variants],
                [up(cut(f[x + '_mask'][0], contact_px)) if x + '_mask' in f else blank for x in variants]]
        if 'gt_mask' in f:
            rows.append([up(error_map(cut(f[x + '_mask'][0], contact_px)[..., 3], cut(f['gt_mask'][0], contact_px)[..., 3]))
                         if x + '_mask' in f else blank for x in variants])
            rows.append([C.half(error_map(f[x + '_mask'][0][..., 3], f['gt_mask'][0][..., 3]))
                         if x + '_mask' in f else np.zeros_like(C.half(img[x])) for x in variants])
        rows += [[up(cut(img[x], near)) for x in variants],
                 [up(cut(img[x], side)) for x in variants],
                 [C.half(diff4(img[x], img['pom'])) for x in variants]]
        C.save(args.out, f'contact_{kind}_{obj.name}_{view}_{args.engine}', rows)
        # Contact crops alone (100 %): variants side by side, error maps below
        crops = [[cut(H.on_black(img[x]), contact_px) for x in variants]]
        if 'gt_mask' in f:
            crops.append([error_map(cut(f[x + '_mask'][0], contact_px)[..., 3], cut(f['gt_mask'][0], contact_px)[..., 3])
                          if x + '_mask' in f else np.zeros_like(crops[0][0]) for x in variants])
        C.save(args.out, f'crop_{kind}_{obj.name}_{view}_{args.engine}', crops)


def perf(args, ctx, floor, mat, objects, view, cam, spec, normal):
    """Steady-state render time (best of 3, after a warm-up render) of POM only, of transparent shadows alone, of the
    patch (Spacing --spacing) and of the object map, with the contact crop object mask vs ground truth and the operator
    time."""
    place(cam, view, normal)
    px = pixel(cam, view[5])
    timed = lambda tag: (shot(args.out, 'perf_' + tag), min(shot(args.out, 'perf_' + tag)[1] for _ in range(3)))[1]  # noqa: E731
    hold = holdout(mat)

    def mask(meshes, tag):
        old = [m.data.materials[0] for m in meshes]
        for m in meshes:
            m.data.materials[0] = hold if m.data.materials[0] == mat else holdout(m.data.materials[0])
        img = shot(args.out, 'perf_mask_' + tag)[0][..., 3]
        for m, o in zip(meshes, old):
            m.data.materials[0] = o
        return crop(img, px, (320, 180))
    gt = gt_floor(floor, mat, spec)
    floor.hide_render = True
    gt_mask = mask([gt], 'gt')
    floor.hide_render = False
    gt.hide_render = True
    metrics = lambda m: '{:.4f} / {:.2f}px'.format(*mask_metrics(m, gt_mask))  # noqa: E731
    log(f'PERF {args.engine} POM only: {timed("pom"):.3f} s, contact mask IoU / edge vs GT {metrics(mask([floor], "pom"))}')
    mat.use_transparent_shadow = True
    log(f'PERF {args.engine} transparent shadows alone: {timed("flag"):.3f} s')
    mat.use_transparent_shadow = False
    if 'patch' in args.methods:
        patch, op = contact_op(ctx, floor, objects, args.margin, args.spacing, False)
        tris = sum(len(q.vertices) - 2 for q in patch.data.polygons)
        log(f'PERF {args.engine} patch spacing {args.spacing:g}: {timed("patch"):.3f} s, {tris:,} tris, op {op:.2f} s, '
            f'contact mask IoU / edge vs GT {metrics(mask([floor, patch], "patch"))}')
        remove_op(ctx, floor)
    if 'map' in args.methods:
        _, op = contact_op(ctx, floor, objects, args.margin, args.spacing, False, 'MAP')
        log(f'PERF {args.engine} object map: {timed("map"):.3f} s, 0 tris, op {op:.3f} s, '
            f'contact mask IoU / edge vs GT {metrics(mask([floor], "map"))}')
        remove_op(ctx, floor)


def check(args, ctx, floor, mat, objects, frames, views, cam):
    """Functional checks on the first scene (see the module docstring)."""
    pom = mat.node_tree.nodes[module_pom.NODE_NAME]
    patch = module_contact.patch_object(floor)
    # Depth driver: half the Depth -> half the offsets
    flat = np.empty(len(patch.data.vertices) * 3, np.float32)
    patch.data.vertices.foreach_get('co', flat)
    flat = flat.reshape(-1, 3)
    full = evaluated_co(patch) - flat
    depth = pom.inputs['Depth'].default_value
    pom.inputs['Depth'].default_value = depth / 2
    bpy.context.view_layer.update()
    half = evaluated_co(patch) - flat
    pom.inputs['Depth'].default_value = depth
    bpy.context.view_layer.update()
    err = np.abs(half - full / 2).max()
    log(f'check Depth driver: max |offset(D/2) - offset(D)/2| = {err * 1e6:.2f} um (offsets up to {np.abs(full).max() * 1000:.1f} mm)')
    assert err < 1e-6 and np.abs(full).max() > depth / 2
    # Mapping drivers: move the texture, the patch follows (still the height image at the new Mapping)
    mapping = module_contact.Relief(mat).mapping_node
    saved = [tuple(mapping.inputs[k].default_value) for k in ('Location', 'Scale')]
    mapping.inputs['Location'].default_value[0] += 0.13
    mapping.inputs['Scale'].default_value[1] *= 1.1
    bpy.context.view_layer.update()
    moved = np.abs(evaluated_co(patch) - flat - full).max()
    err_max, _ = height_check(patch, mat)
    log(f'check Mapping drivers: patch changed by up to {moved * 1000:.1f} mm, height vs image max {err_max * 1e6:.2f} um')
    assert moved > 1e-3 and err_max < 1e-4
    mapping.inputs['Location'].default_value, mapping.inputs['Scale'].default_value = saved  # (exactly: += -= drifts)
    bpy.context.view_layer.update()
    # Re-run: nothing added
    counts = lambda: (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.images), len(bpy.data.node_groups),
                      len(mat.node_tree.nodes))
    before, n_verts = counts(), len(patch.data.vertices)
    contact_op(ctx, floor, objects, args.margin, args.spacing, False)
    patch = module_contact.patch_object(floor)
    assert counts() == before and len(patch.data.vertices) == n_verts, (before, counts())
    log('check re-run: no new data', before)
    # Move one object, re-run with only it selected: the patch follows, the other object is kept
    obj = objects[0]
    obj.location.x += 0.05
    bpy.context.view_layer.update()
    contact_op(ctx, floor, [obj], args.margin, args.spacing, False)
    patch = module_contact.patch_object(floor)
    assert set(module_contact.contacts(floor)) == set(objects), 'contact objects lost'
    obj.location.x -= 0.05
    bpy.context.view_layer.update()
    contact_op(ctx, floor, [obj], args.margin, args.spacing, False)
    assert counts() == before
    log('check move + re-run: contacts kept', [o.name for o in module_contact.contacts(floor)])
    check_common(args, ctx, floor, mat, objects, frames, views, cam, (0, 0, 1), 'PATCH', counts, before)


def check_map(args, ctx, floor, mat, objects, frames, views, cam, normal):
    """Object map: no geometry, re-run idempotent, then the checks shared with the patch."""
    counts = lambda: (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.images), len(bpy.data.node_groups),  # noqa
                      len(mat.node_tree.nodes))
    image = bpy.data.images[f'{mat.name}_pom_objects']
    assert module_contact.patch_object(floor) is None and image.packed_file is not None
    assert set(module_contact.contacts(floor)) == set(objects)
    before = counts()
    contact_op(ctx, floor, objects, args.margin, args.spacing, False, 'MAP')
    assert counts() == before, (before, counts())
    log('check map re-run: no new data', before)
    check_common(args, ctx, floor, mat, objects, frames, views, cam, normal, 'MAP', counts, before)


def check_common(args, ctx, floor, mat, objects, frames, views, cam, normal, method, counts, before):
    """Generate re-run keeps the contact and renders identically, save -> reopen (fresh Blender, no add-on) renders
    identically, Remove renders as POM only; the contact is rebuilt at the end."""
    place(cam, views[0], normal)
    obj0, view = views[0][:2]
    tag = method.lower()
    first, _ = shot(args.out, f'check_{tag}')
    M.generate(ctx, floor, mat)
    assert mat.use_transparent_shadow and counts() == before
    again, _ = shot(args.out, f'check_{tag}_regenerated')
    diff = np.abs(again - first).max()
    log(f'check {tag} Generate re-run: max diff {diff:.5f}')
    assert diff < 1e-3 or (args.engine == 'cycles' and diff < 0.01)
    # Save -> reopen in a fresh Blender (no add-on): same render
    blend = os.path.join(args.out, f'check_{tag}.blend')
    bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
    reopened = os.path.join(args.out, 'frames', f'check_{tag}_reopened.png')
    expr = '\n'.join(['import bpy', 's = bpy.context.scene', f's.render.filepath = {reopened!r}',
                      'if s.render.engine == "CYCLES":',
                      '    p = bpy.context.preferences.addons["cycles"].preferences; p.compute_device_type = "OPTIX"',
                      '    p.get_devices(); [setattr(d, "use", d.type == "OPTIX") for d in p.devices]',
                      'bpy.ops.render.render(write_still=True)'])
    subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', blend, '--python-expr', expr], check=True,
                   capture_output=True)
    diff = np.abs(H.read_rgba(reopened)[::-1] - first).max()
    log(f'check {tag} save -> reopen ({os.path.getsize(blend) / 2**20:.1f} MB): max diff {diff:.5f}')
    assert diff < 1e-3 or (args.engine == 'cycles' and diff < 0.01)
    # Remove: back to POM only, identical render
    images = len(bpy.data.images)
    remove_op(ctx, floor)
    assert module_contact.patch_object(floor) is None and not module_contact.contacts(floor)
    assert not any(k in floor for k in ('spom_contact', 'spom_objects', 'spom_contacts'))
    assert not mat.use_transparent_shadow and len(bpy.data.images) == images - 1
    removed, _ = shot(args.out, f'check_{tag}_removed')
    diff = np.abs(removed - frames[obj0.name, view, 'pom'][0]).max()
    log(f'check {tag} remove: max diff to POM only {diff:.5f}')
    assert diff < 1e-3 or (args.engine == 'cycles' and diff < 0.01)
    contact_op(ctx, floor, objects, args.margin, args.spacing, False, method)


if __name__ == '__main__':
    main()
