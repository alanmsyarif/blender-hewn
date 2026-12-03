"""Automatic contact: every Silhouette POM floor gets an object map of the meshes that reach into its relief layer, with
no selection. Checks: a drop on a floor with no map builds one; nothing rebuilds again on idle updates (no loop); a
lift-off leaves the floor exactly untouched (no image / properties, transparent shadows off, same node group, render
diff 0) and a later drop gets contact again; scale rebuilds, a light move does not; hide_render, excluded collection,
spom_no_contact and non-mesh objects are ignored; an object above the floor inside its box writes nothing; Remove opts
the object out, Contact brings it back; two floors on one material warn without a loop; an object landing at frame 3
and lifting at frame 6 is followed in Render Animation (map in use per frame vs a viewport bake of that frame); a floor
with a manual map from 0.2.1 (first sight) is trusted; handler time with 200 objects x 3 floors; bake time with and
without the far-vertex cull (same map). Renders lifted / dropped / lifted again (EEVEE) for a visual check. Background
Blender runs no timers: the test calls the timer.

    blender -b --factory-startup --python dev/contact_detect_test.py -- --set work/ph/cobblestone_floor_04 --out ABS_OUT
"""
import argparse
import os
import sys
import time
from importlib import import_module

import bpy
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(ROOT))
sys.path.insert(0, os.path.join(ROOT, 'tests'))
addon = import_module(os.path.basename(ROOT))
module_pom, module_pbr_maps, utils, module_contact = (import_module(f'{addon.__name__}.{m}') for m in
                                                      ('module_pom', 'module_pbr_maps', 'utils', 'module_contact'))
import pom_harness as H  # noqa: E402


def node_editor():
    """Context override of a Node Editor (the Generate operator polls for it)."""
    window = bpy.context.window_manager.windows[0]
    area = max(window.screen.areas, key=lambda a: a.width * a.height)
    area.type = 'NODE_EDITOR'
    area.ui_type = 'ShaderNodeTree'
    return dict(window=window, area=area, region=next(r for r in area.regions if r.type == 'WINDOW'))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    args = p.parse_args(sys.argv[sys.argv.index('--') + 1:])
    folder = os.path.join(ROOT, args.set)
    os.makedirs(args.out, exist_ok=True)
    addon.register()
    scene = bpy.context.scene

    def load(role, data=True):
        img = bpy.data.images.load(next(os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f'_{role}_' in f))
        if data:
            img.colorspace_settings.name = 'Non-Color'
        return img

    sun, cam = H.setup_scene('eevee', (640, 400))
    scene.eevee.taa_render_samples = 8
    H.aim_light(sun, (-0.4, -0.6, 0.7))
    bpy.ops.mesh.primitive_plane_add(size=8.0)
    floor = bpy.context.object
    color = load('diff', False)
    to_np = lambda role: utils.image_to_array(load(role)).astype(np.float32)  # noqa: E731
    height = module_pbr_maps.height_from_file(to_np('disp')[0], True)[0]
    has_ao = any('_ao_' in f for f in os.listdir(folder))
    maps = module_pbr_maps.maps_from_height(utils.image_to_array(color), height, 0.09 * 4 / 8, True, normal=False,
                                            ao=not has_ao, max_size=2048)  # no AO file: computed
    maps.update(normal=to_np('nor_gl')[:3], roughness=to_np('rough')[0])
    if has_ao:
        maps['ao'] = to_np('ao')[0]
    mat, color_node = H.make_material('floor', color)
    floor.data.materials.append(mat)
    mapping = mat.node_tree.nodes.new('ShaderNodeMapping')
    mapping.inputs['Scale'].default_value = (4, 4, 1)
    mat.node_tree.links.new(mat.node_tree.nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])
    mat.node_tree.links.new(mapping.outputs['Vector'], color_node.inputs['Vector'])
    module_pom.generate(floor, mat, color_node, maps, 0.09, 'MEDIUM', True, sun)
    group = mat.node_tree.nodes[module_pom.NODE_NAME].node_tree
    cam.location = (0.6, -4.2, 0.55)
    import mathutils
    cam.rotation_euler = (mathutils.Vector((0.0, -0.8, 0.1)) - cam.location).to_track_quat('-Z', 'Y').to_euler()

    def state():
        """Everything a contact writes on the floor side: floor properties, images, material flag, node group."""
        nodes = []
        for node in group.nodes:
            values = [getattr(node, 'image', None) and node.image.name]
            for socket in node.inputs:
                value = getattr(socket, 'default_value', None)
                values.append(tuple(value) if hasattr(value, '__len__') and not isinstance(value, str) else value)
            nodes.append((node.name, tuple(values)))
        links = sorted((lk.from_node.name, lk.from_socket.identifier, lk.to_node.name, lk.to_socket.identifier)
                       for lk in group.links)
        return (sorted(k for k in floor.keys() if k.startswith('spom')), mat.use_transparent_shadow,
                mat.use_backface_culling, sorted(i.name for i in bpy.data.images if '_pom_objects' in i.name), tuple(nodes), tuple(links))

    def shot(tag):
        scene.render.filepath = os.path.join(args.out, f'{tag}.png')
        bpy.ops.render.render(write_still=True)
        return H.read_rgba(scene.render.filepath)

    def timer():
        for key in addon._contact_changed:
            addon._contact_changed[key] = -1e9  # long quiet
        addon._contact_timer()

    def update(n=1):
        for _ in range(n):
            bpy.context.view_layer.update()
            timer()

    calls = []
    build_map = module_contact.build_map

    def counted(*a, **k):
        calls.append((a[0].name, 'failed'))
        result = build_map(*a, **k)
        calls[-1] = (a[0].name, [o.name for o in result.get('touching', [])])
        return result
    module_contact.build_map = counted

    def has_map(f=floor):
        return bool(f.get('spom_objects')) and f'{module_contact.pom_material(f).name}_pom_objects' in bpy.data.images

    def contacts(f=floor):
        return sorted(o.name for o in module_contact.contacts(f))

    def cube(name, location, size=0.3, link=True):
        mesh = bpy.data.meshes.new(name)
        import bmesh
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=size)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        if link:
            scene.collection.objects.link(obj)
        obj.location = location
        return obj

    results = []

    def ok(name, cond, detail=''):
        results.append(f'{"PASS" if cond else "FAIL"} {name} {detail}')
        print(results[-1], flush=True)
        assert cond, f'{name} {detail}'

    # 1. Lifted cylinder (out of the floor box) and a cube hovering inside the box above the surface: no contact
    bpy.ops.mesh.primitive_cylinder_add(radius=0.5, depth=1.5, location=(0, 0, 1.0))
    post = bpy.context.object
    hover = cube('hover', (1.5, 0.0, 0.03 + 0.15))  # bottom 3 cm above the floor, inside the box grown by Depth
    update(3)
    ok('no contact before the drop', not has_map() and contacts() == [], f'calls {calls}')
    ok('hovering cube: bake, nothing written', all(c[1] == [] for c in calls), f'calls {calls}')
    untouched = state()
    lifted0 = shot('a_lifted_before')

    # 2. Drop: a map without selection, then no rebuild loop on idle updates
    n = len(calls)
    post.location.z = 0.7  # bottom 5 cm into the 9 cm layer
    update()
    ok('drop builds a map', has_map() and contacts() == ['Cylinder'], f'calls {calls[n:]}')
    n = len(calls)
    update(5)
    addon._refresh_viewport(floor)
    update(3)
    ok('no rebuild loop', len(calls) == n, f'{calls[n:]}')
    shot('b_dropped')

    # 2b. The map lost with the objects unchanged (undo, revert): rebuilt once
    module_contact.remove(floor)
    update(3)
    ok('lost map rebuilt once', has_map() and len(calls) == n + 1, f'{calls[n:]}')
    n = len(calls)

    # 3. Light move: nothing; scale: rebuilt
    sun_rotation = tuple(sun.rotation_euler)
    sun.rotation_euler.z += 0.4
    update()
    ok('light move: no rebuild', len(calls) == n, f'{calls[n:]}')
    sun.rotation_euler = sun_rotation
    box0 = tuple(bpy.data.images[f'{mat.name}_pom_objects']['spom_box'])
    post.scale = (1.6, 1.6, 1.0)
    update()
    box1 = tuple(bpy.data.images[f'{mat.name}_pom_objects']['spom_box'])
    ok('scale rebuilds', len(calls) == n + 1 and box1[2] > box0[2] * 1.3, f'{box0[2]:.4f} -> {box1[2]:.4f}')
    post.scale = (1, 1, 1)
    update()
    n = len(calls)

    # 4. Ignored: render-hidden, excluded collection, opted out, non-mesh (all touching the floor)
    hidden = cube('hidden', (-1.5, 0.0, 0.1))
    hidden.hide_render = True
    excluded_coll = bpy.data.collections.new('excluded')
    scene.collection.children.link(excluded_coll)
    excluded = cube('excluded', (-1.5, 1.0, 0.1), link=False)
    excluded_coll.objects.link(excluded)
    bpy.context.view_layer.layer_collection.children['excluded'].exclude = True
    opted = cube('opted', (-1.5, -1.0, 0.1))
    opted['spom_no_contact'] = True
    norender_coll = bpy.data.collections.new('norender')  # 'Disable in Renders' on the collection, and a child of it
    scene.collection.children.link(norender_coll)
    norender_coll.hide_render = True
    norender = cube('norender', (-0.6, 1.2, 0.1), link=False)
    norender_coll.objects.link(norender)
    child_coll = bpy.data.collections.new('norender_child')
    norender_coll.children.link(child_coll)
    norender_child = cube('norender_child', (0.6, 1.2, 0.1), link=False)
    child_coll.objects.link(norender_child)
    bpy.ops.curve.primitive_bezier_circle_add(radius=0.3, location=(1.5, 1.0, 0.0))
    update()
    ok('ignored objects', contacts() == ['Cylinder'] and len(calls) == n, f'{contacts()} {calls[n:]}')
    shot('d_ignored')  # render-disabled / excluded / opted-out cubes: no cut around them
    norender_coll.hide_render = False  # positive control: the collection renders again, both cubes join
    update()
    ok('render-enabled collection joins', contacts() == ['Cylinder', 'norender', 'norender_child'], f'{contacts()}')
    shot('e_collection_on')
    norender_coll.hide_render = True
    update()
    ok('render-disabled collection again: leaves', contacts() == ['Cylinder'], f'{contacts()}')
    hidden.hide_render = False  # positive control: a visible one joins
    update()
    ok('render-visible cube joins', contacts() == ['Cylinder', 'hidden'], f'{contacts()}')
    hidden.hide_render = True
    update()
    ok('render-hidden again: leaves', contacts() == ['Cylinder'], f'{contacts()}')
    for o in (hidden, excluded, opted, next(o for o in bpy.data.objects if o.type == 'CURVE')):
        bpy.data.objects.remove(o)
    # (norender, norender_child stay, touching the floor, for the animation step: still ignored at render time)

    # 5. Remove operator: opted out, stays out; Contact operator: back in
    with bpy.context.temp_override(object=floor, active_object=floor, selected_objects=[post, floor]):
        bpy.ops.spom.contact_remove()
    update(3)
    ok('remove: opted out and stays out', post.get('spom_no_contact') and not has_map() and state() == untouched,
       f'{contacts()}')
    with bpy.context.temp_override(object=floor, active_object=floor, selected_objects=[post, floor]):
        bpy.ops.spom.contact()
    update()
    ok('contact operator: back in', 'spom_no_contact' not in post and contacts() == ['Cylinder'], f'{contacts()}')

    # 6. Lift-off: exactly an untouched floor; drop again: contact again
    n = len(calls)
    post.location.z = 1.0
    update()
    ok('lift-off removes the map', not has_map() and state() == untouched, f'{calls[n:]}')
    lifted1 = shot('c_lifted_after')
    diff = float(np.abs(lifted1 - lifted0).max())
    ok('lift-off render = never touched', diff == 0, f'max diff {diff}')
    post.location.z = 0.7
    update()
    ok('drop again: contact again', has_map() and contacts() == ['Cylinder'])

    # 6b. F12 right after a change, the idle timer not run yet (it never runs in background Blender): the render applies it
    post.location.z = 1.0
    bpy.context.view_layer.update()
    shot('c2_lifted_f12')
    ok('F12 before the timer: lift-off applied', not has_map() and state() == untouched)
    post.location.z = 0.7
    bpy.context.view_layer.update()
    shot('c3_dropped_f12')
    ok('F12 before the timer: drop applied', has_map() and contacts() == ['Cylinder'] and not addon._contact_changed)

    # 7. Two floors on one material: a warning, no loop, the first floor's map kept
    bpy.ops.mesh.primitive_plane_add(size=2.0, location=(10, 0, 0))
    floor2 = bpy.context.object
    floor2.data.materials.append(mat)
    module_pom.bake_surface_attributes(floor2.data)
    on2 = cube('on_floor2', (10, 0, 0.1))
    n = len(calls)
    update(4)
    warn = addon._contact_warning.get(floor2.name, '')
    ok('shared material: warning, no loop', 'Generate on the copy' in warn and len(calls) - n <= 1 and has_map()
       and contacts() == ['Cylinder'], f'"{warn}" calls {calls[n:]}')
    # The route the warning gives: a copy of the material on floor2 (Blender's 'floor.001'), then Generate on the copy
    copy = mat.copy()
    floor2.material_slots[0].material = copy
    update(2)
    warn = addon._contact_warning.get(floor2.name, '')
    ok('copy before Generate: told to Generate', 'Generate on this material' in warn and has_map(), f'"{warn}"')
    copy_color = next(nd for nd in copy.node_tree.nodes if nd.bl_idname == 'ShaderNodeTexImage' and nd.image == color)
    copy.node_tree.nodes.active = copy_color
    ctx = node_editor()
    bpy.context.view_layer.objects.active = floor2
    ctx['area'].spaces.active.node_tree = copy.node_tree
    with bpy.context.temp_override(**ctx, material=copy):
        assert bpy.ops.spom.generate() == {'FINISHED'}
    update(2)
    floor_map = bpy.data.images[f'{mat.name}_pom_objects']
    ok('copy after Generate: own map, first floor kept', has_map(floor2) and has_map() and contacts(floor2) == ['on_floor2']
       and contacts() == ['Cylinder'] and not addon._contact_warning.get(floor2.name)
       and copy.node_tree.nodes[module_pom.NODE_NAME].node_tree != group
       and any(getattr(nd, 'image', None) == floor_map for nd in group.nodes),
       f'images {sorted(i.name for i in bpy.data.images if "_pom_objects" in i.name)}')
    for o in (on2, floor2):
        bpy.data.objects.remove(o)
    for i in [i for i in bpy.data.images if i.name.startswith(f'{copy.name}_pom_')]:  # the copy's data goes with it
        bpy.data.images.remove(i)
    bpy.data.node_groups.remove(copy.node_tree.nodes[module_pom.NODE_NAME].node_tree)
    bpy.data.materials.remove(copy)
    update()

    # 8. 0.2.1 file: a floor with a manual map, first sight (new session): trusted, then followed
    addon._contact_seen.clear()
    addon._contact_changed.clear()
    n = len(calls)
    update(2)
    ok('first sight of a built map: trusted', len(calls) == n, f'{calls[n:]}')
    addon._contact_seen.clear()
    post.location.z = 1.0  # a file saved with the object lifted but the map still there
    update()
    ok('first sight of a stale map: removed', not has_map() and state() == untouched)
    addon._contact_seen.clear()
    post.location.z = 0.7  # a file with a touching object and no map
    update()
    ok('first sight, no map, touching: built', has_map() and contacts() == ['Cylinder'])

    # 9. Animation: a cube lands at frame 3, lifts at frame 6 (the cylinder lifted: the map exists only for it)
    post.location.z = 1.0
    update()
    anim = cube('anim', (1.0, -1.0, 0.6))
    for frame, z in ((1, 0.6), (3, 0.1), (5, 0.1), (6, 0.6)):
        anim.location.z = z
        anim.keyframe_insert('location', index=2, frame=frame)
    scene.frame_set(1)
    update()

    def map_pixels():
        image = bpy.data.images.get(f'{mat.name}_pom_objects')
        if image is None or not floor.get('spom_objects'):
            return None
        a = np.empty(len(image.pixels), np.float32)
        image.pixels.foreach_get(a)
        return a
    in_render = {}

    def probe(scene, depsgraph=None):
        if depsgraph is not None and depsgraph.mode == 'RENDER':
            in_render[scene.frame_current] = map_pixels()
    scene.frame_start, scene.frame_end = 1, 7
    scene.render.resolution_percentage = 25
    scene.eevee.taa_render_samples = 1
    scene.render.filepath = os.path.join(args.out, 'anim_')
    bpy.app.handlers.frame_change_post.append(probe)
    bpy.ops.render.render(animation=True)
    bpy.app.handlers.frame_change_post.remove(probe)
    ok('animation: every frame probed', sorted(in_render) == list(range(1, 8)), f'{sorted(in_render)}')
    present = {f: in_render[f] is not None for f in in_render}
    ok('animation: map from frame 3 to 5 only', present == {f: 3 <= f <= 5 for f in range(1, 8)}, f'{present}')
    for frame in (5, 1, 3, 7, 4, 6, 2):
        addon._contact_seen.clear()
        scene.frame_set(frame)
        viewport = map_pixels()
        same = (viewport is None and in_render[frame] is None) or (
            viewport is not None and in_render[frame] is not None and np.abs(viewport - in_render[frame]).max() == 0)
        ok(f'animation frame {frame}: map in render = viewport bake', same)
    anim.animation_data_clear()
    bpy.data.objects.remove(anim)
    scene.frame_set(1)
    scene.render.resolution_percentage = 100
    scene.eevee.taa_render_samples = 8
    update()
    ok('after the animation: untouched', not has_map() and state() == untouched)

    # 9b. Curved floor (sphere, its own material) end to end: drop a post into its top, lift it off
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=1.5, location=(0, 30, -1.5))
    ball = bpy.context.object
    ball.rotation_euler = (-np.pi / 2, 0, 0)  # an equator point on top: away from the poles' UV pinch
    for poly in ball.data.polygons:
        poly.use_smooth = True
    ball_mat, ball_color = H.make_material('ball', color)
    ball.data.materials.append(ball_mat)
    ball_mapping = ball_mat.node_tree.nodes.new('ShaderNodeMapping')
    ball_mapping.inputs['Scale'].default_value = (8, 4, 1)
    ball_mat.node_tree.links.new(ball_mat.node_tree.nodes.new('ShaderNodeTexCoord').outputs['UV'], ball_mapping.inputs['Vector'])
    ball_mat.node_tree.links.new(ball_mapping.outputs['Vector'], ball_color.inputs['Vector'])
    module_pom.generate(ball, ball_mat, ball_color, maps, 0.05, 'MEDIUM', True, sun)
    bpy.ops.mesh.primitive_cylinder_add(radius=0.12, depth=0.6, location=(0.15, 30, 0.6))
    peg = bpy.context.object
    update(2)
    ok('curved: lifted, no contact', not has_map(ball) and not [k for k in ball.keys() if k.startswith('spom')],
       f'{list(ball.keys())}')
    cam_saved = cam.matrix_world.copy()
    cam.location = (0.55, 30 - 0.75, 0.22)
    cam.rotation_euler = (mathutils.Vector((0.12, 30, -0.02)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    lifted_ball = shot('f_curved_lifted')
    peg.location.z = 0.3 - 0.03  # bottom 3 cm into the 5 cm layer
    update()
    ok('curved: drop builds a map', has_map(ball) and contacts(ball) == ['Cylinder.001'] and ball_mat.use_transparent_shadow,
       f'{contacts(ball)}')
    dropped_ball = shot('f_curved_dropped')
    n = len(calls)
    update(4)
    ok('curved: no rebuild loop', len(calls) == n, f'{calls[n:]}')
    peg.location.z = 0.6
    update()
    lifted_ball2 = shot('f_curved_lifted_again')
    diff = float(np.abs(lifted_ball2 - lifted_ball).max())
    ok('curved: lift-off untouched', not has_map(ball) and not [k for k in ball.keys() if k.startswith('spom')]
       and not ball_mat.use_transparent_shadow and f'{ball_mat.name}_pom_objects' not in bpy.data.images and diff == 0,
       f'max diff {diff}')
    H.save_rgba(os.path.join(args.out, 'curved_composite.png'), np.concatenate([lifted_ball, dropped_ball, lifted_ball2], 1))
    cam.matrix_world = cam_saved
    for o in (peg, ball):
        bpy.data.objects.remove(o)
    update()

    # 10. Bake cost with / without the far-vertex cull (same map): a dense sphere half sunk, on the flat floor
    post.location.z = 0.7
    bpy.ops.mesh.primitive_uv_sphere_add(segments=512, ring_count=256, radius=1.2, location=(-2.0, 1.5, 1.15))  # 5 cm into the layer
    big = bpy.context.object
    # and on a curved floor (sphere of radius 4, top at z = 0, far away)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=4.0, location=(50, 0, -4))
    ball = bpy.context.object
    ball.data.materials.append(mat)
    module_pom.bake_surface_attributes(ball.data)
    big2 = big.copy()
    big2['spom_no_contact'] = True  # (auto would warn: shared material)
    scene.collection.objects.link(big2)
    big2.location = (50, 0, 1.15)
    big['spom_no_contact'] = True
    update()
    relief = module_contact.Relief(mat)
    for kind, f, objs in (('flat', floor, [big]), ('curved', ball, [big2])):
        surface = module_contact._Surface(f, mat)
        timings = {}
        for cull in (False, True):
            module_contact.CULL = cull
            best = []
            for _ in range(2):
                t0 = time.perf_counter()
                data, box, info = module_contact._bake(surface, relief, objs)
                best.append(time.perf_counter() - t0)
            timings[cull] = (min(best), data, box)
        module_contact.CULL = True
        a, b = timings[False][1], timings[True][1]
        same = a.shape == b.shape and np.abs(a - b).max() <= (0 if kind == 'flat' else 1e-4)
        ok(f'cull {kind}: same map', same and np.allclose(timings[False][2], timings[True][2]),
           f'bake {timings[False][0] * 1000:.0f} ms -> {timings[True][0] * 1000:.0f} ms ({len(big.data.vertices):,} '
           f'verts, {info["slab_triangles"]:,} slab triangles, diff {np.abs(a - b).max() if a.shape == b.shape else a.shape}')
    for o in (big, big2, ball):
        bpy.data.objects.remove(o)

    # 11. Handler time: 200 objects x 3 floors (20 objects per floor inside its box above the surface: candidates)
    for f in range(3):
        bpy.ops.mesh.primitive_plane_add(size=4.0, location=(30 + 6 * f, 0, 0))
        extra = bpy.context.object
        extra_mat = mat.copy()
        extra.data.materials.append(extra_mat)
        module_pom.bake_surface_attributes(extra.data)
    rng = np.random.default_rng(1)
    for k in range(200):
        x = 30 + 6 * (k % 3) + rng.uniform(-1.8, 1.8)
        z = 0.15 + 0.03 if k < 60 else rng.uniform(1, 3)  # first 60: in the box, not in the layer
        cube(f'many_{k}', (x, rng.uniform(-1.8, 1.8), z))
    update(2)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    n = len(calls)
    t0 = time.perf_counter()
    for _ in range(50):
        addon._refresh_meshes(scene, depsgraph)
    handler_ms = (time.perf_counter() - t0) / 50 * 1000
    t0 = time.perf_counter()
    for _ in range(50):
        addon._watch_contacts(scene, bpy.context.view_layer)
    watch_ms = (time.perf_counter() - t0) / 50 * 1000
    floors = len(addon._floors(addon._boxes(bpy.context.view_layer)))
    ok('handler timing', len(calls) == n, f'{len(bpy.context.view_layer.objects)} objects, {floors} floors: '
       f'_refresh_meshes {handler_ms:.2f} ms/call, _watch_contacts {watch_ms:.2f} ms/call')

    module_contact.build_map = build_map
    with open(os.path.join(args.out, 'results.txt'), 'w') as f:
        f.write(f'Blender {bpy.app.version_string}\n' + '\n'.join(results) + '\n')
    addon.unregister()
    print('CONTACT DETECT TEST PASSED')


main()
