"""Contact (module_contact object map) as a user: objects on a Poly Haven floor made with the operator, the Contact
operator run headless, renders of POM only | object map | ground truth (the whole floor as a dense mesh displaced by the
material's own height image, harness ground-truth material), same camera and light.

BLENDER_USER_SCRIPTS=TMP blender -b --factory-startup --python dev/contact_test.py -- --set DIR --out OUT
    [--scenes flat,curved] [--views v45,v70,v82] [--engine eevee|cycles] [--res 1280x720] [--scale 0.06]
    [--methods map|none] [--samples 32] [--no-settle] [--check] [--no-gt] [--perf]

DIR: a Poly Haven set folder (work/ph/cobblestone_floor_04). Scenes: 'flat' = 1.5 m plane, a cylinder and a sphere
settled on it; 'curved' = a 1 m sphere floor (texture tiled 4 x 2, turned so the contact is on its equator), a cylinder
settled on its top. Views: elevation from the floor normal at the contact.
Writes OUT/contact_<scene>_<object>_<view>_<engine>.png (columns pom | map | gt; rows: full frames, contact crop and its
object mask (floor = holdout), error maps, all crops 100% shown at 200%, then |variant - pom| x 4) and metric lines
(object mask IoU / edge px vs gt in the contact crop, colour MAE of the contact crop vs gt, render times, operator time)
to OUT/metrics_<engine>.txt.
--perf (first scene and view only): steady render times of POM only, of transparent shadows alone, of the object map
(operator and automatic), with the contact mask vs gt.
--check (first scene): object map re-run idempotence, Generate re-run keeps the map, save -> reopen, remove (render
identical to POM only).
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
    if kind == 'cube':  # (edge), standing on 'location'
        bmesh.ops.create_cube(bm, size=size[0], matrix=Matrix.Translation((0, 0, size[0] / 2)))
    elif kind == 'cylinder':
        bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=size[0], radius2=size[0], depth=size[1],
                              matrix=Matrix.Translation((0, 0, size[1] / 2)))
    else:
        bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=size[0],
                                  matrix=Matrix.Translation((0, 0, size[0])))
    for face in bm.faces:
        face.smooth = kind == 'sphere' or (kind == 'cylinder' and len(face.verts) == 4)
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


def contact_op(ctx, floor, objects, settle):
    bpy.context.scene.spom.contact_settle_bool = settle
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objects or o == floor)
    bpy.context.view_layer.objects.active = floor
    with bpy.context.temp_override(**ctx, object=floor, active_object=floor,
                                   selected_objects=list(objects) + [floor]):
        assert bpy.ops.spom.contact.poll()
        t0 = time.perf_counter()
        assert bpy.ops.spom.contact() == {'FINISHED'}
        dt = time.perf_counter() - t0
    image = bpy.data.images.get(f'{floor.data.materials[0].name}_pom_objects')
    log(f'operator {floor.name}: {dt:.3f} s, map {image.size[0]} x {image.size[1]}, objects at',
        [tuple(round(v, 4) for v in o.location) for o in objects])
    return dt


def remove_op(ctx, floor, objects=()):
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objects or o == floor)
    bpy.context.view_layer.objects.active = floor
    with bpy.context.temp_override(**ctx, object=floor, active_object=floor, selected_objects=list(objects) + [floor]):
        assert bpy.ops.spom.contact_remove() == {'FINISHED'}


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
          'gravel': ('ganges_river_pebbles', 2.16, 1.0, 0.12, 'v45'),
          # 1 m box sunk 3 cm in a 4 m floor, close low view of its face over the stones (dark fringe, 2026-12-03)
          'box': ('cobblestone_floor_08', 4.0, 2.0, 0.06, 'v78'),
          # A sphere with its own Hewn material (rustic_stone_wall_02) sunk in the floor: map baked from its
          # relief ('map') vs from its flat mesh ('flat', module_contact.RELIEF off); ground truth = both displaced
          'spom': ('cobblestone_floor_08', 4.0, 2.0, 0.06, 'v45,v70,v82,c80'),
          # An upright sheet with its own deep Hewn relief (a cliff face) standing in the floor. Its relief is carved
          # behind its mesh, so the floor must show in that gap: 'flat' = the floor's map only (straight cut where the
          # two meshes cross), 'map' = each maps the other (demos/cliff-demos.blend, 2026-12-08)
          'wall': ('cobblestone_floor_08', 4.0, 2.0, 0.06, 'v45,v70,v82')}
SPOM_BLACK = 150  # spom scene (5.3): black px (ground truth lit) of the map at most POM only's + this. Map baked from the
# rock's flat mesh: 1339-11129 px more at v70 / v82 / c80 (floor transparent where the rock's shader carves: a hole)
SPOM_ROCK = ('rustic_stone_wall_02', 0.3, 0.035, 0.06, (2.0, 1.0))  # set, radius m, sunk m, Displacement scale, Mapping
SPOM_WALL = ('rustic_stone_wall_02', 1.2, 0.35, (1.0, 1.0), 0.1)  # set, edge m, Displacement scale, Mapping, y
WALL_WRONG = 0.5  # wall scene (5.3): pixels showing the wall where the ground truth shows the floor (the gap behind
# the wall's mesh), mutual at most this x one way
USER_CAMERA = ((0.6, -4.2, 0.55), (0.0, -0.8, 0.1))
# Ground truth region (x0, x1, y0, y1) and grid step (m) of the large floors
GT_REGION = {'suzanne': ((-2.2, 2.2, -2.7, 2.0), 0.003), 'gravel': ((-0.75, 0.75, -0.75, 0.75), 0.001),
             'box': ((-0.8, 0.8, -1.3, -0.3), 0.0025), 'spom': ((-0.6, 0.6, -0.75, 0.45), 0.0025),
             'wall': ((-0.9, 0.9, -1.0, 0.5), 0.0025)}
FRINGE_MAX = 1000  # box scene, map: object pixels > 0.25 darker than ground truth (dark fringe of the floor's shadow on
# the object's sunk face); Blender 5.3: 4396 before the outline-entry bisection (module_pom._object_march), 142 after.
# Not asserted on 5.0-5.2: EEVEE 5.0 shades the whole sunk band of the face grey (known quirk, 2172 px with the fix)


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
    elif kind == 'spom':
        objects = [spom_rock(args, ctx)]
        floor['spom_no_contact'] = True  # the rock (a Hewn floor too) takes no map of this floor
    elif kind == 'wall':
        objects = [spom_wall(args, ctx)]
        floor['spom_no_contact'] = True  # one way first; the Contact operator on the wall brings the floor in
    elif kind == 'box':
        objects = [solid('box', 'cube', (1.0,), (0.0, 0.0, -0.03), (0.8, 0.8, 0.8))]
        H.aim_light(sun, (-0.35, -0.75, 0.6))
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


def spom_rock(args, ctx):
    """UV sphere (harness mesh, texture tiled SPOM_ROCK Mapping) with its own Hewn material, sunk in the
    floor."""
    set_name, radius, sunk, scale, uv_scale = SPOM_ROCK
    files = M.set_files(glob.glob(os.path.join(os.path.dirname(args.set), set_name, '*_diff_*'))[0])
    H.SHAPES['sphere'] = (True, True, uv_scale, True)
    rock = H.make_object('sphere_rock', 'sphere', 128, 64, (1.0, 1.0))
    rock.data.transform(Matrix.Scale(radius, 4))
    rock.location = (0.0, 0.0, radius - sunk)
    color_img = bpy.data.images.load(files['color'], check_existing=True)
    values = M.file_values(files['height'], (color_img.size[1], color_img.size[0]))
    _, lo, hi = module_pbr_maps.height_from_file(values, True)
    scene = bpy.context.scene
    scene.spom.tile_bool, scene.spom.depth = True, scale * (hi - lo)
    mat = M.make_material('rock', files, 'linked', scale, uv_scale)
    rock.data.materials.append(mat)
    M.generate(ctx, rock, mat)
    log(f'spom rock: radius {radius} m, sunk {sunk} m, depth '
        f'{mat.node_tree.nodes[module_pom.NODE_NAME].inputs["Depth"].default_value * 1000:.1f} mm')
    return rock


def spom_wall(args, ctx):
    """Upright harness plane facing the camera (-y) with its own Hewn material, sunk in the floor up to its most
    deeply carved course (lowest mean height of a texture row in its lower part): the widest gap behind its mesh."""
    set_name, size, scale, uv_scale, y = SPOM_WALL
    files = M.set_files(glob.glob(os.path.join(os.path.dirname(args.set), set_name, '*_diff_*'))[0])
    saved = H.SHAPES['plane']
    H.SHAPES['plane'] = (False, False, uv_scale, True)
    wall = H.make_object('wall', 'plane', 1, 1, (size, size))
    H.SHAPES['plane'] = saved
    wall.rotation_euler = (math.pi / 2, 0, 0)
    color_img = bpy.data.images.load(files['color'], check_existing=True)
    values = M.file_values(files['height'], (color_img.size[1], color_img.size[0]))
    _, lo, hi = module_pbr_maps.height_from_file(values, True)
    scene = bpy.context.scene
    scene.spom.tile_bool, scene.spom.depth = True, scale * (hi - lo)
    mat = M.make_material('wall', files, 'linked', scale, uv_scale)
    wall.data.materials.append(mat)
    M.generate(ctx, wall, mat)
    rows = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0).mean(1)[::-1]  # bottom row first
    k = np.arange(len(rows))
    sunk = (np.argmin(np.where((k > 0.05 * len(rows)) & (k < 0.4 * len(rows)), rows, 2.0)) + 0.5) / len(rows) * size
    wall.location = (0.0, y, size / 2 - sunk)
    log(f'spom wall: {size} m, sunk {sunk:.3f} m, depth '
        f'{mat.node_tree.nodes[module_pom.NODE_NAME].inputs["Depth"].default_value * 1000:.1f} mm')
    return wall


def gt_wall(wall):
    """The wall as a dense harness plane displaced inward by its own height image and Depth."""
    mat = wall.data.materials[0]
    _, size, _, uv_scale, _ = SPOM_WALL
    height = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)
    depth = mat.node_tree.nodes[module_pom.NODE_NAME].inputs['Depth'].default_value
    saved = H.SHAPES['plane']
    H.SHAPES['plane'] = (False, False, uv_scale, True)
    gt = H.make_object('wall_gt', 'plane', 1024, 1024, (size, size), height, depth)
    H.SHAPES['plane'] = saved
    gt.matrix_world = wall.matrix_world
    gt.data.materials.append(gt_material(mat))
    module_pom.bake_surface_attributes(gt.data)
    return gt


def gt_rock(rock):
    """The rock as a dense harness sphere displaced inward by its own height image and Depth, ground-truth material."""
    mat = rock.data.materials[0]
    _, radius, _, _, uv_scale = SPOM_ROCK
    height = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)
    depth = mat.node_tree.nodes[module_pom.NODE_NAME].inputs['Depth'].default_value
    H.SHAPES['sphere'] = (True, True, uv_scale, True)
    gt = H.make_object('rock_gt', 'sphere', 1536, 768, (1.0, 1.0), height, depth / radius)
    gt.data.transform(Matrix.Scale(radius, 4))
    gt.matrix_world = rock.matrix_world
    gt.data.materials.append(gt_material(mat))
    module_pom.bake_surface_attributes(gt.data)
    return gt


def gt_material(mat):
    """Copy of a Hewn material that shades a truly displaced mesh: Depth 0, no normal map, no Wall Fix."""
    gt_mat = mat.copy()
    pom = gt_mat.node_tree.nodes[module_pom.NODE_NAME]
    pom.inputs['Depth'].default_value = 0.0
    pom.inputs['Normal Strength'].default_value = 0.0
    pom.inputs['Wall Fix'].default_value = 0.0
    for fc in list(gt_mat.node_tree.animation_data.drivers if gt_mat.node_tree.animation_data else []):
        if 'Depth' in fc.data_path:
            gt_mat.node_tree.animation_data.drivers.remove(fc)
    gt_mat.use_transparent_shadow = False
    return gt_mat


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
    gt.data.materials.append(gt_material(mat))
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
            if view[0] == 'c':  # close low view at the contact
                dist = 0.35 + radius
            if kind == 'box':
                out.append((obj, view, elevation, 0.6, front_contact(obj), front_contact(obj)))
                continue
            if kind == 'wall':  # where the wall's mesh crosses the floor plane
                seam = Vector((obj.location.x, obj.location.y, 0.0))
                out.append((obj, view, elevation, 1.2, seam, seam))
                continue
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
    p.add_argument('--samples', type=int, default=32)
    p.add_argument('--no-settle', action='store_true')
    p.add_argument('--check', action='store_true')
    p.add_argument('--no-gt', action='store_true')
    p.add_argument('--methods', default='map', help="'map' or 'none': object map rendered besides pom and gt")
    p.add_argument('--world', type=float, default=None, help='uniform world strength (sky light), default: harness dark grey')
    p.add_argument('--sun', default=None, help='direction towards the sun "x,y,z", overrides the scene default')

    p.add_argument('--depth', type=float, default=0.0, help='suzanne / gravel scenes: relief Depth (m), 0 = from --scale')
    p.add_argument('--perf', action='store_true', help='first scene, first view: render times and contact mask vs '
                                                      'ground truth (no other renders)')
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
            contact_op(ctx, floor, objects, True)
            remove_op(ctx, floor)
        assert not module_contact.contacts(floor) and not mat.use_transparent_shadow
        views = views_for(args, kind, objects, normal)
        frames = {}
        hold = holdout(mat)
        for o in objects:  # POM only baselines: no automatic contact (the Contact operator clears this on its selection)
            o['spom_no_contact'] = True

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
            log(f'PERF first render (shader compile included): {frames[views[0][0].name, views[0][1], "pom"][1]:.2f} s')
            perf(args, ctx, floor, mat, objects, views[0], cam, spec, normal)
            break
        render_all('pom', [floor])
        info = dict(pom=(0, 0.0))

        if kind == 'spom':  # before: the map baked from the rock's flat mesh
            addon = sys.modules[M.NAME + '.module_contact']
            addon.RELIEF = False
            info['flat'] = (0, contact_op(ctx, floor, objects, False))
            render_all('flat')
            render_all('flat', [floor])
            addon.RELIEF = True
        if kind == 'wall':  # before: the floor's map of the wall only
            # The mask renders swap the floor's material for a holdout copy without maps of its own: an automatic
            # rebuild would bake the wall's map from the floor's flat mesh. Keep the maps the operator built
            scene.spom.contact_auto_bool = False
            info['flat'] = (0, contact_op(ctx, floor, objects, False))
            render_all('flat')
            render_all('flat', [floor])
        if 'map' in args.methods:
            info['map'] = (0, contact_op(ctx, floor, objects, False))
            if kind == 'wall':  # and the wall's map of the floor
                contact_op(ctx, objects[0], [floor], False)
                assert module_contact.contacts(objects[0]) == [floor] and module_contact.contacts(floor) == objects
            if args.check and kind == args.scenes.split(',')[0]:
                check_map(args, ctx, floor, mat, objects, frames, views, cam, normal)
            render_all('map')
            render_all('map', [floor])

        if not args.no_gt:
            gt = gt_floor(floor, mat, spec)
            rocks = [(o, gt_rock(o) if kind == 'spom' else gt_wall(o)) for o in objects if kind in ('spom', 'wall')]
            for o, g in rocks:
                o.hide_render = True
            floor.hide_render = True
            render_all('gt')
            render_all('gt', [gt])
            gt.hide_render = True
            floor.hide_render = False
            for o, g in rocks:
                o.hide_render, g.hide_render = False, True
        report(args, kind, views, frames, cam, info, results, normal)
        scene.spom.contact_auto_bool = True
        if module_contact.contacts(floor):
            remove_op(ctx, floor)
        for o in list(bpy.data.objects):
            if o.type == 'MESH':
                bpy.data.objects.remove(o)

    with open(os.path.join(args.out, f'metrics_{args.engine}.txt'), 'a') as f:
        f.write('\n'.join([f'# Blender {bpy.app.version_string} {args.engine}']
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
        size = (320, 180)  # 100% crops, shown at 200% (same size as the half frames)
        variants = [x for x in ('pom', 'flat', 'map', 'gt') if x in f]
        img = {x: f[x][0] for x in variants}
        line = f'{kind} {obj.name} {view} {args.engine} depth {depth * 1000:.1f}mm:'
        cut = lambda a, c: crop(a, c, size)  # noqa: E731
        if 'gt' in img:
            edges, wrongs = {}, {}
            lum = lambda a: H.on_black(a)[..., :3].mean(-1)  # noqa: E731
            for x in ('pom', 'flat', 'map'):
                if x not in img:
                    continue
                iou, edge = mask_metrics(cut(f[x + '_mask'][0], contact_px)[..., 3], cut(f['gt_mask'][0], contact_px)[..., 3])
                # Black where the ground truth is lit: nothing (or an unlit sunk face) drawn behind a transparent floor
                black = int(((lum(img[x]) < 0.03) & (lum(img['gt']) > 0.1)).sum())
                edges[x] = black
                wrong = int(((f[x + '_mask'][0][..., 3] > 0.5) ^ (f['gt_mask'][0][..., 3] > 0.5)).sum())
                wrongs[x] = int(((f[x + '_mask'][0][..., 3] > 0.5) & ~(f['gt_mask'][0][..., 3] > 0.5)).sum())
                # Object seen in both, much darker than in the ground truth: its sunk part wrongly shadowed by the floor
                dark = int(((f[x + '_mask'][0][..., 3] > 0.5) & (f['gt_mask'][0][..., 3] > 0.5)
                            & (lum(img['gt']) - lum(img[x]) > 0.25)).sum())
                line += f' {x}: IoU {iou:.4f} edge {edge:.2f}px frame {wrong}px MAE contact ' \
                        f'{mae(cut(img[x], contact_px), cut(img["gt"], contact_px)):.4f} dark on object {dark}px black {black}px |'
                if kind == 'box' and x == 'map' and bpy.app.version >= (5, 3, 0):
                    assert dark < FRINGE_MAX, f'box: dark fringe on the object, {dark} px'
            if kind == 'spom' and bpy.app.version >= (5, 3, 0):  # the rock's relief baked: no hole at its carved base
                assert edges['map'] <= edges['pom'] + SPOM_BLACK, f'spom {view}: black {edges["map"]} px (pom {edges["pom"]})'
            if kind == 'wall' and bpy.app.version >= (5, 3, 0):  # mutual maps: floor in the wall's carved gap, no hole
                assert edges['map'] <= edges['flat'] + SPOM_BLACK, f'wall {view}: black {edges["map"]} px (one way {edges["flat"]})'
                # (seen from above: grazing rays do not reach down into the gap, there the two must only not differ)
                assert wrongs['map'] <= (WALL_WRONG if view == 'v45' else 1.0) * wrongs['flat'], f'wall {view}: wall over the floor {wrongs["map"]} px (one way {wrongs["flat"]})'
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
        rows.append([C.half(diff4(img[x], img['pom'])) for x in variants])
        C.save(args.out, f'contact_{kind}_{obj.name}_{view}_{args.engine}', rows)
        # Contact crops alone (100 %): variants side by side, error maps below
        crops = [[cut(H.on_black(img[x]), contact_px) for x in variants]]
        if 'gt_mask' in f:
            crops.append([error_map(cut(f[x + '_mask'][0], contact_px)[..., 3], cut(f['gt_mask'][0], contact_px)[..., 3])
                          if x + '_mask' in f else np.zeros_like(crops[0][0]) for x in variants])
        C.save(args.out, f'crop_{kind}_{obj.name}_{view}_{args.engine}', crops)


def perf(args, ctx, floor, mat, objects, view, cam, spec, normal):
    """Steady-state render time (best of 3, after a warm-up render) of POM only, of transparent shadows alone and of the
    object map (operator, then automatic), with the contact crop object mask vs ground truth and the operator time."""
    place(cam, view, normal)
    px = pixel(cam, view[5])
    timed = lambda tag: (log(f'PERF warm-up {tag}: {shot(args.out, "perf_" + tag)[1]:.2f} s'), min(shot(args.out, 'perf_' + tag)[1] for _ in range(3)))[1]  # noqa: E731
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
    if 'map' in args.methods:
        op = contact_op(ctx, floor, objects, False)
        log(f'PERF {args.engine} object map: {timed("map"):.3f} s, 0 tris, op {op:.3f} s, '
            f'contact mask IoU / edge vs GT {metrics(mask([floor], "map"))}')
        remove_op(ctx, floor)
    for o in objects:  # automatic contact: no operator, the frame handler bakes the map at the first render
        if 'spom_no_contact' in o:
            del o['spom_no_contact']
    log(f'PERF {args.engine} auto map: {timed("auto"):.3f} s, contacts '
        f'{sorted(o.name for o in module_contact.contacts(floor))}, contact mask IoU / edge vs GT {metrics(mask([floor], "auto"))}')
    remove_op(ctx, floor)


def check_map(args, ctx, floor, mat, objects, frames, views, cam, normal):
    """Object map: re-run idempotent; Generate re-run keeps the map and renders identically, save -> reopen (fresh
    Blender, no add-on) renders identically, Remove renders as POM only; the map is rebuilt at the end."""
    counts = lambda: (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.images), len(bpy.data.node_groups),  # noqa
                      len(mat.node_tree.nodes))
    image = bpy.data.images[f'{mat.name}_pom_objects']
    assert image.packed_file is not None and set(module_contact.contacts(floor)) == set(objects)
    before = counts()
    contact_op(ctx, floor, objects, False)
    assert counts() == before, (before, counts())
    log('check map re-run: no new data', before)
    place(cam, views[0], normal)
    obj0, view = views[0][:2]
    tag = 'map'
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
    assert not module_contact.contacts(floor)
    assert not any(k in floor for k in ('spom_objects', 'spom_contacts'))
    assert not mat.use_transparent_shadow and len(bpy.data.images) == images - 1
    removed, _ = shot(args.out, f'check_{tag}_removed')
    diff = np.abs(removed - frames[obj0.name, view, 'pom'][0]).max()
    log(f'check {tag} remove: max diff to POM only {diff:.5f}')
    assert diff < 1e-3 or (args.engine == 'cycles' and diff < 0.01)
    contact_op(ctx, floor, objects, False)


if __name__ == '__main__':
    main()
