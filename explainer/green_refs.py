"""Reference stills for the green-forest look development : real 360 photographs (Poly Haven HDRIs, CC0) seen through a
perspective camera placed INSIDE the HDRI, background only (no geometry), rendered to linear EXR. They go through the
same finish (green_post.py) and the same AgX view transform as the CG, so they are the 'real' half of every comparison.

    python explainer/green_refs.py --hdri work/hdri/ref/niederwihl_forest_8k.hdr --id niederwihl_forest \
        --views sun30,sun85,a90,a180 --out explainer/concept_tree/work/green/refs_exr

A view is  <name>:<yaw_deg_from_sun>:<pitch>:<lens>  or one of the presets  sun30 (30 mm toward the brightest sky
direction), sun85, aN (30 mm, N degrees to the side of it), all with pitch 4 deg.  Resolution default 1920x1080.
Never use the HDRI that is the scene's own backdrop as a reference.
Print-only mode  --sun-only  prints the brightest direction.
"""
import argparse
import json
import math
import os
import sys

import bpy
import numpy as np
import OpenImageIO as oiio


def sun_uv(path, max_w=1024):
    b = oiio.ImageBuf(path)
    spec = b.spec()
    stride = max(1, spec.width // max_w)
    a = b.get_pixels(oiio.FLOAT).reshape(spec.height, spec.width, -1)[::stride, ::stride, :3]
    L = a @ np.array([.2126, .7152, .0722])
    h, w = L.shape
    # brightest 3 % of the upper hemisphere, blurred a little by block averaging : the bright sky / sun direction
    up = L[: int(h * 0.55)]
    k = 8
    uh, uw = up.shape[0] // k * k, up.shape[1] // k * k
    blk = up[:uh, :uw].reshape(uh // k, k, uw // k, k).mean((1, 3))
    i = np.unravel_index(blk.argmax(), blk.shape)
    u = (i[1] + .5) / blk.shape[1]
    v = 1 - ((i[0] + .5) * k) / h
    return (u - 0.5) * 360.0, (v - 0.5) * 180.0


def render_view(hdri, out, yaw_deg, pitch_deg, lens, res, samples=8, exposure_ev=0.0):
    """yaw 0 = looking at HDRI centre column (-X in Blender's mapping) ; + yaw turns to the right."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = 'CYCLES'
    sc.cycles.device = 'CPU'
    sc.cycles.samples = samples
    sc.cycles.use_denoising = False
    sc.render.resolution_x, sc.render.resolution_y = res
    sc.render.resolution_percentage = 100
    sc.cycles.pixel_filter_type, sc.cycles.filter_width = 'BLACKMAN_HARRIS', 1.5
    w = bpy.data.worlds.new('W')
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()
    env = nt.nodes.new('ShaderNodeTexEnvironment')
    env.image = bpy.data.images.load(hdri)
    env.interpolation = 'Cubic'
    bg = nt.nodes.new('ShaderNodeBackground')
    o = nt.nodes.new('ShaderNodeOutputWorld')
    nt.links.new(env.outputs['Color'], bg.inputs['Color'])
    nt.links.new(bg.outputs['Background'], o.inputs['Surface'])
    cd = bpy.data.cameras.new('c')
    cd.lens, cd.sensor_width, cd.sensor_fit = lens, 36.0, 'AUTO'
    cam = bpy.data.objects.new('c', cd)
    sc.collection.objects.link(cam)
    sc.camera = cam
    # centre column u = 0.5 looks along -X ; yaw to the right = clockwise seen from above
    yaw = math.radians(180.0 - yaw_deg)
    cam.rotation_euler = (math.radians(90 + pitch_deg), 0.0, yaw - math.pi / 2)
    cam.location = (0, 0, 0)
    vs = sc.view_settings
    vs.view_transform, vs.look, vs.exposure = 'AgX', 'AgX - Medium High Contrast', exposure_ev
    sc.display_settings.display_device = 'sRGB'
    s = sc.render.image_settings
    s.file_format, s.color_mode, s.color_depth, s.exr_codec = 'OPEN_EXR', 'RGB', '32', 'ZIP'
    sc.render.filepath = out
    bpy.ops.render.render(write_still=True)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--hdri', required=True)
    ap.add_argument('--id', required=True)
    ap.add_argument('--views', default='sun30,sun85,a90,a180,a270')
    ap.add_argument('--res', default='1920x1080')
    ap.add_argument('--out', required=True)
    ap.add_argument('--pitch', type=float, default=4.0)
    ap.add_argument('--sun-only', action='store_true')
    a = ap.parse_args(argv)
    saz, sel = sun_uv(a.hdri)
    print(f'{a.id}: brightest sky direction az {saz:.1f} deg (u-0.5)*360, el {sel:.1f} deg', flush=True)
    if a.sun_only:
        return
    res = tuple(int(v) for v in a.res.split('x'))
    os.makedirs(a.out, exist_ok=True)
    meta = {}
    for v in a.views.split(','):
        if v == 'sun30':
            name, yaw, pitch, lens = v, saz, a.pitch, 30.0
        elif v == 'sun85':
            name, yaw, pitch, lens = v, saz, a.pitch, 85.0
        elif v.startswith('a') and v[1:].lstrip('-').isdigit():
            name, yaw, pitch, lens = v, saz + float(v[1:]), a.pitch, 30.0
        else:
            name, yaw, pitch, lens = v.split(':')[0], float(v.split(':')[1]), float(v.split(':')[2]), float(v.split(':')[3])
        p = os.path.join(a.out, f'{a.id}_{name}.exr')
        render_view(a.hdri, p, yaw, pitch, lens, res)
        meta[name] = dict(yaw=yaw, pitch=pitch, lens=lens, hdri=os.path.basename(a.hdri))
        print('wrote', p, flush=True)
    with open(os.path.join(a.out, f'{a.id}.json'), 'w') as f:
        json.dump(meta, f, indent=1)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
