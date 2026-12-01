"""Contact auto update: an object on a POM floor gets an object map (or a patch), then is scaled 1.6x. The handler must
notice and the (idle) timer must rebuild the contact around the new footprint; moving a light must not rebuild. Also
raises Depth. Object map: an animated object is followed on frame change (handler, timed) and a 3-frame animation
renders. Renders before / stale / rebuilt for a visual check (background Blender runs no timers: the test calls the
timer).

    blender -b --factory-startup --python dev/contact_auto_test.py -- --set work/ph/cobblestone_floor_04 --out ABS_OUT \
        [--method map|patch]
"""
import argparse
import os
import sys
import time
from importlib import import_module

import bpy
import mathutils
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(ROOT))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
addon = import_module(os.path.basename(ROOT))
module_pom, module_pbr_maps, utils, module_contact = (import_module(f'{addon.__name__}.{m}') for m in
                                                      ('module_pom', 'module_pbr_maps', 'utils', 'module_contact'))
import pom_harness as H  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--method', default='map')
    args = p.parse_args(sys.argv[sys.argv.index('--') + 1:])
    folder = os.path.join(ROOT, args.set)
    os.makedirs(args.out, exist_ok=True)
    addon.register()

    def load(role, data=True):
        img = bpy.data.images.load(next(os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f'_{role}_' in f))
        if data:
            img.colorspace_settings.name = 'Non-Color'
        return img

    sun, cam = H.setup_scene('eevee', (1000, 700))
    bpy.context.scene.eevee.taa_render_samples = 16
    H.aim_light(sun, (-0.4, -0.6, 0.7))
    bpy.ops.mesh.primitive_plane_add(size=8.0)
    floor = bpy.context.object
    color = load('diff', False)
    to_np = lambda role: utils.image_to_array(load(role)).astype(np.float32)  # noqa: E731
    height = module_pbr_maps.height_from_file(to_np('disp')[0], True)[0]
    maps = module_pbr_maps.maps_from_height(utils.image_to_array(color), height, 0.09 * 4 / 8, True, normal=False,
                                            ao=False, max_size=2048)
    maps.update(normal=to_np('nor_gl')[:3], ao=to_np('ao')[0], roughness=to_np('rough')[0])
    mat, color_node = H.make_material('floor', color)
    floor.data.materials.append(mat)
    mapping = mat.node_tree.nodes.new('ShaderNodeMapping')
    mapping.inputs['Scale'].default_value = (4, 4, 1)
    mat.node_tree.links.new(mat.node_tree.nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])
    mat.node_tree.links.new(mapping.outputs['Vector'], color_node.inputs['Vector'])
    module_pom.generate(floor, mat, color_node, maps, 0.09, 'MEDIUM', True, sun)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1.5, location=(0, 0, 0.7))
    post = bpy.context.object
    name = 'build_map' if args.method == 'map' else 'build'
    getattr(module_contact, name)(floor, [post])
    cam.location = (0.6, -4.2, 0.55)
    cam.rotation_euler = (mathutils.Vector((0.0, -0.8, 0.1)) - cam.location).to_track_quat('-Z', 'Y').to_euler()

    def shot(tag):
        bpy.context.scene.render.filepath = os.path.join(args.out, f'{args.method}_{tag}.png')
        bpy.ops.render.render(write_still=True)

    def contact_size():
        if args.method == 'map':
            return tuple(round(v * 8, 3) for v in bpy.data.images[f'{mat.name}_pom_objects']['spom_box'][2:])
        return tuple(round(v, 3) for v in module_contact.patch_object(floor).dimensions[:2])

    def settle_timer():
        for key in addon._contact_changed:
            addon._contact_changed[key] = -1e9  # long quiet
        addon._contact_timer()

    builds, times = [], []
    build = getattr(module_contact, name)

    def counted(*a, **k):
        t0 = time.perf_counter()
        result = build(*a, **k)
        builds.append(a[0].name)
        times.append(time.perf_counter() - t0)
        return result
    setattr(module_contact, name, counted)
    bpy.context.view_layer.update()  # first sight
    shot('a_before')
    size0 = contact_size()

    # Light move: no rebuild
    sun.rotation_euler.z += 0.4
    bpy.context.view_layer.update()
    settle_timer()
    assert not builds, f'light move rebuilt the contact: {builds}'

    # Scale the object: stale until the timer, then rebuilt around the new footprint
    post.scale = (1.6, 1.6, 1.0)
    bpy.context.view_layer.update()
    assert floor.name in addon._contact_changed, 'scale not noticed'
    shot('b_scaled_stale')
    settle_timer()
    assert builds == [floor.name], builds
    size1 = contact_size()
    assert size1[0] > size0[0] * 1.3, (size0, size1)
    shot('c_scaled_rebuilt')

    # Depth change: rebuilt too
    pom = mat.node_tree.nodes[module_pom.NODE_NAME]
    pom.inputs['Depth'].default_value = 0.176
    bpy.context.view_layer.update()
    settle_timer()
    assert builds == [floor.name] * 2, builds
    shot('d_depth_rebuilt')

    if args.method == 'map':
        # Animation: the frame change handler re-bakes at once when the object moved, not when nothing changed
        scene = bpy.context.scene
        post.keyframe_insert('location', frame=1)
        post.location.x += 0.6
        post.rotation_euler.y = 0.3
        post.keyframe_insert('location', frame=4)
        post.keyframe_insert('rotation_euler', frame=4)
        post.rotation_euler.y = 0.0
        post.keyframe_insert('rotation_euler', frame=1)
        scene.frame_set(1)
        n = len(builds)
        for frame in (2, 3, 4):
            t0 = time.perf_counter()
            scene.frame_set(frame)
            log_time = time.perf_counter() - t0
            print(f'frame {frame}: frame_set {log_time * 1000:.0f} ms, bake + image {times[-1] * 1000:.0f} ms')
        assert len(builds) == n + 3, builds
        scene.frame_set(4)
        assert len(builds) == n + 3, 'unchanged frame re-baked'
        scene.frame_start, scene.frame_end = 1, 4
        scene.render.filepath = os.path.join(args.out, 'map_anim_')
        t0 = time.perf_counter()
        # Render Animation moves only the render depsgraph's objects: the handler must bake from it. Checked on the map
        # itself (rendered pixels of the sunk band differ between EEVEE 5.0 renders even with the same map): a probe
        # handler after the add-on's records the map in use at each rendered frame; each must equal the map a
        # viewport frame_set bakes for that frame.
        def map_pixels():
            image = bpy.data.images[f'{mat.name}_pom_objects']  # a bake replaces the image: look it up each time
            a = np.empty(len(image.pixels), np.float32)
            image.pixels.foreach_get(a)
            return a
        in_render = {}

        def probe(scene, depsgraph=None):
            if depsgraph is not None and depsgraph.mode == 'RENDER':
                in_render[scene.frame_current] = map_pixels()
        bpy.app.handlers.frame_change_post.append(probe)
        bpy.ops.render.render(animation=True)
        bpy.app.handlers.frame_change_post.remove(probe)
        print(f'animation 4 frames: {time.perf_counter() - t0:.1f} s, builds {len(builds) - n - 3}')
        assert sorted(in_render) == [1, 2, 3, 4], sorted(in_render)
        for frame in (4, 1, 3, 2):
            addon._contact_seen.clear()  # force the viewport bake for this frame
            scene.frame_set(frame)
            diff = np.abs(in_render[frame] - map_pixels()).max()
            print(f'animation frame {frame}: map max diff to the viewport bake {diff:.5f}')
            assert diff == 0, f'the object map did not follow the animation while rendering (frame {frame})'
        post.animation_data_clear()

    # Auto update off: nothing
    scene = bpy.context.scene
    scene.spom.contact_auto_bool = False
    n = len(builds)
    post.location.x += 0.3
    bpy.context.view_layer.update()
    settle_timer()
    scene.frame_set(2)
    assert len(builds) == n, builds
    setattr(module_contact, name, build)

    # Deleting the object (auto update on again): no hole left, the floor renders as POM only
    scene.spom.contact_auto_bool = True
    for collection in list(post.users_collection):  # as Delete in the UI: unlinked, still in bpy.data
        collection.objects.unlink(post)
    bpy.context.view_layer.update()
    settle_timer()
    assert not module_contact.contacts(floor) and module_contact.patch_object(floor) is None, 'contact kept'
    assert not floor.get('spom_objects') and not floor.get('spom_contact'), dict(floor)
    assert not any(img.name.startswith(f'{mat.name}_pom_') and img.name.endswith(('_objects', '_contact'))
                   for img in bpy.data.images), [img.name for img in bpy.data.images]
    print('contact size', size0, '->', size1, f'rebuild times {[round(t * 1000) for t in times]} ms')
    addon.unregister()
    print('CONTACT AUTO TEST PASSED')


main()
