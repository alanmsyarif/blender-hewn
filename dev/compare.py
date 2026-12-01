"""WIP: only the wallfix section exists (hero, limb, reference, quality, engines sections not written yet).
Documentation comparisons (EEVEE unless stated), from photos and their cli.py normal maps.

blender -b --factory-startup --python dev/compare.py -- --maps MAPS_DIR --out OUT_DIR
    --case cobble=PHOTO [--case stonewall=PHOTO:invert ...] [--only wallfix]
    [--samples 64] [--depth 0.03] [--width 2.0] [--elev 68] [--dist 0.9]

MAPS_DIR holds <case>_normal.png from `python cli.py PHOTO MAPS_DIR/<case>` (run without --invert: inverting
is done here). The other maps are recomputed with module_pbr_maps (no onnxruntime needed), as the operator does.
Writes OUT_DIR/<section>_<case>.png composites (left to right as listed in each section's docstring).
"""
import argparse
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests'))
import pom_harness as H  # noqa: E402  (also puts the add-on modules on sys.path)
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402
import utils  # noqa: E402


class Case:
    """A photo, its cli.py normal map, and the other maps computed as the operator does (cached)."""

    def __init__(self, maps_dir, name, photo, invert):
        self.name, self.invert = name, invert
        self.color_img = bpy.data.images.load(photo, check_existing=True)
        normal_img = bpy.data.images.load(os.path.join(maps_dir, f'{name}_normal.png'))
        normal_img.colorspace_settings.name = 'Non-Color'
        self.normal = utils.image_to_array(normal_img).astype(np.float32)
        bpy.data.images.remove(normal_img)
        self.cache = {}

    def maps(self, depth_fraction, seamless=False):
        """'depth_fraction' = depth / world size of the image, as the operator computes it."""
        key = (round(depth_fraction, 6), seamless)
        if key not in self.cache:
            self.cache[key] = module_pbr_maps.apply(utils.image_to_array(self.color_img), seamless,
                                                    normal=self.normal, depth=depth_fraction, invert=self.invert)
        return self.cache[key]


def plane(name, color_img, width, scale=1.0):
    """Plane showing the photo once (or 'scale' x 'scale' times through a Mapping node)."""
    size = (width, width * color_img.size[1] / color_img.size[0])
    obj = H.make_object(name, 'plane', 1, 1, size)
    mat, color_node = H.make_material(name, color_img)
    obj.data.materials.append(mat)
    if scale != 1.0:
        nt = mat.node_tree
        mapping = nt.nodes.new('ShaderNodeMapping')
        mapping.inputs['Scale'].default_value = (scale, scale, 1.0)
        nt.links.new(nt.nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])
        nt.links.new(mapping.outputs['Vector'], color_node.inputs['Vector'])
    return obj, mat, color_node, size


def look(cam, target, elevation, dist, azimuth=0.0, lens=50):
    """Camera 'elevation' degrees from the plane normal, on the -y side (rotated by 'azimuth')."""
    e, a = math.radians(elevation), math.radians(azimuth)
    cam.location = Vector(target) + Vector((math.sin(a) * math.sin(e), -math.cos(a) * math.sin(e), math.cos(e))) * dist
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens


def shot(out, name):
    path = os.path.join(out, 'frames', name + '.png')
    H.render(path)
    return H.on_black(H.read_rgba(path))[::-1]  # top row first


def half(img):
    h, w = img.shape[0] // 2 * 2, img.shape[1] // 2 * 2
    return img[:h, :w].reshape(h // 2, 2, w // 2, 2, 4).mean((1, 3))


def crop(img, h, w):
    """Centre crop at 100%."""
    y, x = (img.shape[0] - h) // 2, (img.shape[1] - w) // 2
    return img[y:y + h, x:x + w]


def save(out, name, rows):
    """Rows of images (same total width), separated by 4 px gaps."""
    gap = lambda h: np.full((h, 4, 4), (1, 1, 1, 1), np.float32)
    lines = []
    for row in rows:
        line = [row[0]]
        for img in row[1:]:
            line += [gap(img.shape[0]), img]
        lines.append(np.concatenate(line, 1))
        lines.append(np.ones((4, lines[-1].shape[1], 4), np.float32))
    path = os.path.join(out, name + '.png')
    H.save_rgba(path, np.concatenate(lines[:-1], 0)[::-1])  # Blender images are bottom row first
    print('WROTE', path)


def wallfix(args, case, sun, cam):
    """Wall Fix 0 | 1, EEVEE, default settings (MEDIUM, Clip), front light, plane showing the photo once:
    wallfix_<case>: 68 deg close-up, full frames (half size) over 100% centre crops
    wallfix_<case>_close: closer (a stone ~1/3 of the frame), depth --depth then 2x, 100% crops
    wallfix_<case>_modes: Tile, Mapping scale 2 + Tile, Mapping scale 2 + Clip, 100% crops
    wallfix_<case>_live: Depth input changed after generating to 0.5x then 2x, 100% crops
    wallfix_<case>_top: head-on, Wall Fix 0 | 1 | 10x difference (prints the difference stats)"""
    H.aim_light(sun, (0.3, -0.7, 0.5))
    close = (70, 0.5, (0.12, -0.05, 0))

    def pair(depth=args.depth, scale=1.0, tile=False, live=1.0, view=(args.elev, args.dist, (0.15, 0, 0)), n=2):
        obj, mat, node, size = plane(f'wf_{case.name}', case.color_img, args.width, scale)
        maps = case.maps(depth * scale / args.width, tile)
        pom = module_pom.generate(obj, mat, node, maps, depth, 'MEDIUM', tile, sun)
        pom.inputs['Depth'].default_value = depth * live
        look(cam, view[2], view[0], view[1])
        imgs = []
        for k, wf in enumerate((0.0, 1.0, 0.0)[:n]):
            pom.inputs['Wall Fix'].default_value = wf
            imgs.append(shot(args.out, f'wallfix_{case.name}_{k}'))
        bpy.data.objects.remove(obj)
        return imgs

    imgs = pair()
    h, w = imgs[0].shape[0] // 2, imgs[0].shape[1] // 2
    cropped = lambda imgs: [crop(i, h, w) for i in imgs]
    save(args.out, f'wallfix_{case.name}', [[half(i) for i in imgs], cropped(imgs)])
    save(args.out, f'wallfix_{case.name}_close', [cropped(pair(view=close)), cropped(pair(2 * args.depth, view=close))])
    save(args.out, f'wallfix_{case.name}_modes', [cropped(pair(tile=True)), cropped(pair(scale=2.0, tile=True)),
                                                  cropped(pair(scale=2.0))])
    save(args.out, f'wallfix_{case.name}_live', [cropped(pair(live=0.5)), cropped(pair(live=2.0))])
    # Head-on: tops must not change (a second Wall Fix 0 render gives the noise floor)
    a, b, c = pair(view=(0, 1.2, (0, 0, 0)), n=3)
    diff = lambda x, y: np.abs(x[..., :3] - y[..., :3]).max(-1)
    d, floor = diff(a, b), diff(a, c)
    print(f'WALLFIX_TOP {case.name}: mean |WF1-WF0| {d.mean():.5f}, pixels > 2/255: {(d > 2 / 255).mean():.2%} '
          f'(noise floor WF0-WF0: mean {floor.mean():.5f}, > 2/255: {(floor > 2 / 255).mean():.2%})')
    diff_img = np.dstack([np.repeat(np.minimum(d * 10, 1)[..., None], 3, 2), np.ones(d.shape)])
    save(args.out, f'wallfix_{case.name}_top', [[half(a), half(b), half(diff_img)]])


SECTIONS = {'wallfix': wallfix}


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument('--maps', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--case', action='append', required=True, help='name=PHOTO[:invert]')
    p.add_argument('--only', default=','.join(SECTIONS))
    p.add_argument('--samples', type=int, default=64)
    p.add_argument('--depth', type=float, default=0.03)
    p.add_argument('--width', type=float, default=2.0, help='plane width (m) showing the photo once')
    p.add_argument('--elev', type=float, default=68)
    p.add_argument('--dist', type=float, default=0.9)
    p.add_argument('--res', default='1280x720')
    args = p.parse_args(argv)
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    sun, cam = H.setup_scene('eevee', tuple(int(v) for v in args.res.split('x')))
    scene = bpy.context.scene
    scene.eevee.taa_render_samples = args.samples
    scene.render.film_transparent = False
    scene.world.color = (0.25, 0.27, 0.3)
    sun.data.energy = 4.0
    for spec in args.case:
        case, photo = spec.split('=', 1)
        invert = photo.endswith(':invert')
        photo = photo[:-len(':invert')] if invert else photo
        case = Case(args.maps, case, photo, invert)
        for section in args.only.split(','):
            SECTIONS[section](args, case, sun, cam)


if __name__ == "__main__":
    main()
