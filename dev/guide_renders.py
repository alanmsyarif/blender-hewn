"""Headless before / after renders for docs/user-guide.md: the same sphere as dev/guide_shots.py (UV sphere, the set wired
as the Poly Haven add-on does, Blender's default Bump displacement), EEVEE, whole sphere and a close-up of its outline,
before and after Generate.

BLENDER_USER_SCRIPTS=TMP blender -b --factory-startup --python dev/guide_renders.py -- \
    --set work/ph/cobblestone_floor_04 --out OUT [--scale 0.06] [--res 1280x720]

TMP: temp folder with an empty 'addons' folder, created before Blender starts. Writes {whole,limb}_{before,after}.png.
"""
import argparse
import glob
import math
import os
import sys

import bpy
from mathutils import Euler, Vector

DEV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DEV)
import maps_test as M  # noqa: E402  (install, make_material, set_files, node_editor, generate)

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument('--set', required=True, help='Folder of a PBR set (colour file named *_diff_*)')
p.add_argument('--out', required=True)
p.add_argument('--scale', type=float, default=0.06, help='Displacement node Scale')
p.add_argument('--res', default='1280x720')
args = p.parse_args(argv)
out = os.path.abspath(args.out)
os.makedirs(out, exist_ok=True)

M.install()
scene = bpy.context.scene
for ob in list(scene.objects):
    if ob.type in ('MESH', 'LIGHT'):
        bpy.data.objects.remove(ob)
bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.0)
sphere = bpy.context.object
bpy.ops.object.shade_smooth()
files = M.set_files(glob.glob(os.path.join(os.path.abspath(args.set), '*_diff_*'))[0])
mat = M.make_material('Cobblestone', files, 'linked', args.scale, (4, 2))  # tile ~1.5 m on a 1 m radius
mat.displacement_method = 'BUMP'  # Blender's default
sphere.data.materials.append(mat)
sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN'))
sun.data.energy, sun.data.angle = 3.0, math.radians(2)
scene.collection.objects.link(sun)
scene.world.node_tree.nodes['Background'].inputs['Color'].default_value = (0.05, 0.05, 0.05, 1)
scene.spom.tile_bool, scene.spom.light = True, sun

w, h = map(int, args.res.split('x'))
scene.render.engine = 'BLENDER_EEVEE'
scene.render.resolution_x, scene.render.resolution_y = w, h
scene.eevee.taa_render_samples = 64
scene.view_settings.view_transform = 'AgX'
cam = scene.camera
rot = Euler((math.radians(72), 0, math.radians(40))).to_quaternion()
cam.rotation_euler = rot.to_euler()
# Sun from the camera's upper right: the close-up limb (right) is lit
sun.rotation_euler = (rot @ Vector((1.0, 0.7, 0.8))).to_track_quat('Z', 'Y').to_euler()
views = {'whole': (Vector((0, 0, 0)), 6.5), 'limb': (rot @ Vector((0.9, 0.25, 0)), 1.3)}


def render(tag):
    for name, (target, dist) in views.items():
        cam.location = target + rot @ Vector((0, 0, dist))
        scene.render.filepath = os.path.join(out, f'{name}_{tag}.png')
        bpy.ops.render.render(write_still=True)
        print('RENDER', scene.render.filepath)


render('before')
M.generate(M.node_editor(), sphere, mat)
render('after')
