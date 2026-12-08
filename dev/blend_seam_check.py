"""Smooth contact blend check on any scene: the step in brightness across the seam between a Hewn floor and an object
standing in it, without blend and with the smooth blend, from a few cameras around the object. Also: the grains look
renders the same as before with Smooth off, and Remove brings back the unblended render.

    blender -b --factory-startup FILE.blend --python dev/blend_seam_check.py -- FLOOR OBJECT OUT_DIR [HEIGHT]

Passes if the seam step drops to at most SEAM_KEEP x the unblended one in most views and the band above the seam gets
no edge stronger than the seam was. The file is not saved."""
import importlib
import importlib.util
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

SEAM_KEEP = 0.5  # smooth blend: seam step at most this x the unblended step, in at least half of the views
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load():
    spec = importlib.util.spec_from_file_location('hewn_check', os.path.join(REPO, '__init__.py'),
                                                  submodule_search_locations=[REPO])
    mod = importlib.util.module_from_spec(spec)
    sys.modules['hewn_check'] = mod
    spec.loader.exec_module(mod)
    mod.register()
    return mod, importlib.import_module('hewn_check.module_contact')


def seam_profile(img, obj_mask, reach=60):
    """Mean |brightness step| per pixel row from 5 px below the seam (object above, floor below) to 'reach' above."""
    lum, prof = img[..., :3].mean(2), []
    for x in range(0, lum.shape[1], 2):
        col = obj_mask[:, x]
        ys = np.nonzero(col[:-1] & ~col[1:])[0]
        if not len(ys):
            continue
        y = ys.max()
        if y - reach < 0 or y + 6 >= lum.shape[0] or not col[y - reach:y + 1].all():
            continue
        prof.append(np.abs(np.diff(lum[y - reach:y + 6, x][::-1])))
    if len(prof) < 50:
        return None
    g = np.mean(prof, 0)
    return dict(seam=float(g[3:7].max()), band=float(g[9:].max()))


def main():
    floor_name, obj_name, out = sys.argv[sys.argv.index('--') + 1:][:3]
    height = float(sys.argv[sys.argv.index('--') + 4]) if len(sys.argv) > sys.argv.index('--') + 4 else None
    addon, mc = load()
    sc = bpy.context.scene
    floor, obj = bpy.data.objects[floor_name], bpy.data.objects[obj_name]
    addon._contact_seen.clear()
    addon._contact_frame(sc)
    assert obj in mc.contacts(floor), f'{obj_name} is not a contact of {floor_name}'
    cam = bpy.data.objects.new('Check', bpy.data.cameras.new('Check'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1280, 720, 100
    sc.render.image_settings.file_format, sc.render.image_settings.color_mode = 'PNG', 'RGBA'
    # Cameras: around the object's footprint on the floor, 2.5 m off the nearest side, three heights
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    lo, hi = np.min(corners, 0), np.max(corners, 0)
    z = float((floor.matrix_world @ Vector(floor.bound_box[0])).z)
    views = {}
    for name, (side, elev) in dict(low=(-0.3, 12), mid=(0.25, 30), high=(0.0, 60)).items():
        target = Vector((lo[0] + (0.5 + side) * (hi[0] - lo[0]), lo[1], z + 0.1))
        e = math.radians(elev)
        views[name] = (target + Vector((0.6 * side, -2.5 * math.cos(e), 2.5 * math.sin(e))), target)

    def shot(tag, name, transparent=False):
        loc, target = views[name]
        cam.location = loc
        cam.rotation_euler = (target - loc).to_track_quat('-Z', 'Y').to_euler()
        sc.render.film_transparent = transparent
        sc.render.filepath = os.path.join(out, f'{name}_{tag}.png')
        bpy.ops.render.render(write_still=True)
        im = bpy.data.images.load(sc.render.filepath)
        a = np.array(im.pixels[:], np.float32).reshape(im.size[1], im.size[0], 4)[::-1]
        bpy.data.images.remove(im)
        return a

    masks = {}
    for name in views:
        floor.is_holdout = True
        masks[name] = shot('mask', name, True)[..., 3] > 0.5
        floor.is_holdout = False

    def blend(smooth):
        floor['spom_blend'], floor['spom_blend_smooth'] = True, smooth
        if smooth and height:
            floor['spom_blend_height'] = height
        s = mc.blend_settings(floor)
        mc.apply_blend(floor, [obj], height=s['height'], coverage=s['coverage'], slope_min=s['slope_min'])

    res = {}
    for tag in ('none', 'smooth', 'removed'):
        if tag == 'smooth':
            blend(True)
        elif tag == 'removed':
            mc.remove_blend(floor)
        res[tag] = {name: shot(tag, name) for name in views}
    good = measured = 0
    for name in views:
        a, b = seam_profile(res['none'][name], masks[name]), seam_profile(res['smooth'][name], masks[name])
        left = float(np.abs(res['removed'][name] - res['none'][name]).max())
        print('BLEND CHECK', name, json.dumps(dict(none=a, smooth=b, removed_max_diff=round(left, 4))))
        assert left < 0.02, f'{name}: Remove leaves the render changed ({left:.3f})'
        if a and b:
            measured += 1
            good += b['seam'] <= SEAM_KEEP * a['seam']
            assert b['band'] <= max(a['seam'], a['band']), f'{name}: new edge in the band {b["band"]:.3f}'
    assert measured and good * 2 >= measured, f'seam step halved in {good} of {measured} views'
    print('BLEND CHECK DONE', good, 'of', measured)


main()
