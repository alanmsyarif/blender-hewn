"""Mesh refresh check: a floor with Silhouette POM, one edge extruded into a wall and unwrapped in Edit mode.
Leaving Edit mode must re-bake the pom_* attributes (no Generate re-run). Renders the wall with the stale
attributes (refresh handler off) and after the refresh, asserts the refreshed attributes equal a fresh bake.

    blender -b --factory-startup --python dev/refresh_test.py -- --set work/ph/cobblestone_floor_04 --out ABS_OUT
"""
import argparse
import os
import sys

import bmesh
import bpy
import mathutils
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(ROOT))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
addon = __import__(os.path.basename(ROOT))

from importlib import import_module  # noqa: E402
module_pom = import_module(addon.__name__ + '.module_pom')
module_pbr_maps = import_module(addon.__name__ + '.module_pbr_maps')
utils = import_module(addon.__name__ + '.utils')
import pom_harness as H  # noqa: E402

NAMES = ('pom_dPdu', 'pom_dPdv', 'pom_II')


def attributes(mesh):
    out = []
    for name in NAMES:
        a = np.empty(len(mesh.loops) * 3, np.float32)
        mesh.attributes[name].data.foreach_get('vector', a)
        out.append(a.reshape(-1, 3))
    return np.concatenate(out, 1)


def load(folder, role, data=True):
    path = next(os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f'_{role}_' in f)
    img = bpy.data.images.load(path)
    if data:
        img.colorspace_settings.name = 'Non-Color'
    return img


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--depth', type=float, default=0.05)
    args = p.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
    args.set = os.path.join(ROOT, args.set)  # relative to the repo (Blender changes the working directory)
    os.makedirs(args.out, exist_ok=True)
    addon.register()

    sun, cam = H.setup_scene('eevee', (960, 640))
    bpy.ops.mesh.primitive_plane_add(size=2.0)
    floor = bpy.context.object
    color_img = load(args.set, 'diff', data=False)
    to_np = lambda role: utils.image_to_array(load(args.set, role)).astype(np.float32)  # noqa: E731
    height = module_pbr_maps.height_from_file(to_np('disp')[0], True)[0]
    has_ao = any('_ao_' in f for f in os.listdir(args.set))
    maps = module_pbr_maps.maps_from_height(utils.image_to_array(color_img), height, args.depth / 2.0, True,
                                            normal=False, ao=not has_ao, max_size=2048)  # no AO file: computed
    maps.update(normal=to_np('nor_gl')[:3], roughness=to_np('rough')[0])
    if has_ao:
        maps['ao'] = to_np('ao')[0]
    mat, color_node = H.make_material('floor', color_img)
    floor.data.materials.append(mat)
    module_pom.generate(floor, mat, color_node, maps, args.depth, 'MEDIUM', True, sun)

    # Extrude the back edge into a 1 m wall and unwrap it (u along x, v up) with the refresh handler off
    bpy.app.handlers.depsgraph_update_post.remove(addon._refresh_meshes)
    bpy.ops.object.mode_set(mode='EDIT')
    bm = bmesh.from_edit_mesh(floor.data)
    edge = next(e for e in bm.edges if all(v.co.y > 0.5 for v in e.verts))
    ret = bmesh.ops.extrude_edge_only(bm, edges=[edge])
    for v in (e for e in ret['geom'] if isinstance(e, bmesh.types.BMVert)):
        v.co.z += 1.0
    uv = bm.loops.layers.uv.active
    for face in bm.faces:
        if abs(face.normal.z) < 0.5:
            for loop in face.loops:
                loop[uv].uv = ((loop.vert.co.x + 1) / 2, loop.vert.co.z / 2)
    bmesh.update_edit_mesh(floor.data)
    bpy.ops.object.mode_set(mode='OBJECT')
    stale = attributes(floor.data)

    # Grazing view along the wall (about 70 deg from its normal), its top edge against the sky
    cam.location = (1.9, 0.05, 0.75)
    cam.rotation_euler = (mathutils.Vector((-0.2, 1.0, 0.6)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    H.aim_light(sun, (-0.5, -0.8, 0.6))
    H.render(os.path.join(args.out, 'wall_stale.png'))

    # Handler on, Tab in and out: the attributes must be re-baked
    bpy.app.handlers.depsgraph_update_post.append(addon._refresh_meshes)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.object.mode_set(mode='OBJECT')
    refreshed = attributes(floor.data)
    check = floor.data.copy()
    module_pom.bake_surface_attributes(check)
    fresh = attributes(check)
    assert not np.allclose(stale, fresh, atol=1e-4), 'test setup: extrude left no stale attributes'
    assert np.allclose(refreshed, fresh, atol=1e-5), f'not refreshed: max diff {np.abs(refreshed - fresh).max()}'
    H.render(os.path.join(args.out, 'wall_refreshed.png'))

    # No re-bake when nothing changed (moving the light)
    bake, bakes = module_pom.bake_surface_attributes, []
    module_pom.bake_surface_attributes = lambda mesh: (bakes.append(mesh.name), bake(mesh))
    sun.rotation_euler.z += 0.3
    floor.location.x += 0.1
    bpy.context.view_layer.update()
    module_pom.bake_surface_attributes = bake
    assert not bakes, f'unneeded re-bake: {bakes}'
    addon.unregister()
    print('REFRESH TEST PASSED')


main()
