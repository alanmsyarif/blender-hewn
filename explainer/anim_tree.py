"""Moving shots for the tree concept: builds the scene_tree scene, keyframes the camera, renders a PNG sequence.

  blender -b -P explainer/anim_tree.py -- --move orbit --version hewn --res 1280x720 --samples 48 \
      --frames 1-96 --outdir explainer/concept_tree/work/anim/edge_orbit_hewn

Moves:
  orbit : the 'edge' camera swings round the trunk axis (deg-from..deg-to), re-aimed at the moving limb every frame,
          so the backlit rim stays on screen while the bark under it changes. The key Hewn shot.
  push  : the 'hook' camera dollies in toward the trunk (metres) with a slight rise.
"""
import os, sys, math, time, json
import bpy
from mathutils import Vector, Quaternion
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scene_tree as st


def ease(t):
    return t * t * (3 - 2 * t)


def aim(cam, loc, target, roll):
    q = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y')
    q = q @ Quaternion((0, 0, 1), math.radians(-roll))
    cam.location = loc
    cam.rotation_quaternion = q


def key_orbit(cam, f0, f1, a0, a1, z_look, roll):
    c = st.CAMERAS['edge']
    x, y, z = c['loc']
    r, base = math.hypot(x, y), math.atan2(y, x)
    for f in range(f0, f1 + 1):
        t = ease((f - f0) / max(1, f1 - f0))
        a = base + math.radians(a0 + (a1 - a0) * t)
        loc = (r * math.cos(a), r * math.sin(a), z)
        tgt = st.limb_point(loc, z_look)
        aim(cam, loc, tgt, roll)
        cam.keyframe_insert('location', frame=f)
        cam.keyframe_insert('rotation_quaternion', frame=f)


def key_push(cam, f0, f1, dist, rise):
    c = st.CAMERAS['hook']
    loc0, tgt = Vector(c['loc']), Vector(c['target'])
    d = (tgt - loc0).normalized()
    for f in range(f0, f1 + 1):
        t = ease((f - f0) / max(1, f1 - f0))
        loc = loc0 + d * dist * t + Vector((0, 0, rise * t))
        aim(cam, loc, tgt + Vector((0, 0, rise * t * .5)), 0.0)
        cam.keyframe_insert('location', frame=f)
        cam.keyframe_insert('rotation_quaternion', frame=f)


def main(argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--move', choices=('orbit', 'push'), required=True)
    ap.add_argument('--frames', default='1-96')
    ap.add_argument('--fps', type=int, default=24)
    ap.add_argument('--angles', default='-7,7', help='orbit: degrees from,to')
    ap.add_argument('--dist', type=float, default=1.2, help='push: metres')
    ap.add_argument('--rise', type=float, default=0.15)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--only', default=None, help='render just these frames, e.g. 1,48,96 (timing / checks)')
    a, rest = ap.parse_known_args(argv)
    shot = 'edge' if a.move == 'orbit' else 'hook'
    sargs = st.parse_args(['--shot', shot, '--out', '/dev/null'] + rest)
    st.FLARE = sargs.flare
    bpy.ops.wm.read_factory_settings(use_empty=True)
    t0 = time.time()
    out = st.build_scene(sargs)
    scene = bpy.context.scene
    scene.view_settings.exposure = sargs.exposure
    scene.view_settings.look = sargs.look
    cam = out['cam']
    f0, f1 = (int(v) for v in a.frames.split('-'))
    scene.frame_start, scene.frame_end = f0, f1
    scene.render.fps = a.fps
    if a.move == 'orbit':
        x0, x1 = (float(v) for v in a.angles.split(','))
        key_orbit(cam, f0, f1, x0, x1, st.CAMERAS['edge']['z_look'], st.CAMERAS['edge']['roll'])
    else:
        key_push(cam, f0, f1, a.dist, a.rise)
    # the fog box and ground were placed for the start camera; they are big enough for these small moves
    scene.render.use_persistent_data = True  # keep BVH / images between frames: only the camera moves
    s = scene.render.image_settings
    s.media_type = 'IMAGE'; s.file_format = 'PNG'; s.color_mode = 'RGB'; s.color_depth = '8'
    os.makedirs(a.outdir, exist_ok=True)
    scene.render.filepath = os.path.join(os.path.abspath(a.outdir), 'f_')
    st.log(f'built in {time.time() - t0:.1f} s ; frames {f0}-{f1} ; {scene.render.resolution_x}x{scene.render.resolution_y} {sargs.samples} spp')
    frames = [int(v) for v in a.only.split(',')] if a.only else list(range(f0, f1 + 1))
    times = {}
    for f in frames:
        p = os.path.join(a.outdir, f'f_{f:04d}.png')
        if os.path.exists(p) and not a.only:
            continue  # resumable
        scene.frame_set(f)
        scene.render.filepath = os.path.abspath(p)
        t1 = time.time()
        bpy.ops.render.render(write_still=True)
        times[f] = round(time.time() - t1, 1)
        st.log(f'frame {f} {times[f]} s')
    with open(os.path.join(a.outdir, 'render.json'), 'a') as fh:
        fh.write(json.dumps({'move': vars(a), 'scene': {k: (list(v) if isinstance(v, tuple) else v) for k, v in vars(sargs).items()},
                             'frame_seconds': times, 'trunk_quads': len(out['trunk'].data.polygons)}) + '\n')


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
