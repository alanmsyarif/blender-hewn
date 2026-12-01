"""WIP debug helper for the Wall Fix: renders Wall Fix 0 / 1 of one photo at one framing, plus an optional debug view.

blender -b --factory-startup --python dev/wf_debug.py -- MAPS_DIR CASE PHOTO INVERT(0|1) DEPTH ELEV DIST TX,TY SUNX,SUNY,SUNZ OUT
    [--debug mask|fold|base|detail|albedo]

MAPS_DIR holds CASE_normal.png from cli.py. Writes OUT/frames/CASE_0.png, CASE_1.png (+ CASE_<debug>.png).
Debug views (emission, no lighting): mask = Wall Fix mask; fold = fract(fold uv * 140) (red/green: closed
contours or jumps mean the fold goes back and forth); base / detail = that map at the hit / fold uv; albedo =
Base Color output. Example close framing used for cobble: depth 0.03, elev 70, dist 0.5, target 0.12,-0.05,
sun 0.3,-0.7,0.5. Compare crops with any image viewer.
"""
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare as C  # noqa: E402
import pom_harness as H  # noqa: E402
import module_pom  # noqa: E402

a = sys.argv[sys.argv.index('--') + 1:]
maps_dir, case, photo, inv, depth, elev, dist, tgt, sun_dir, out = a[:10]
debug = a[a.index('--debug') + 1] if '--debug' in a else None
depth, elev, dist = float(depth), float(elev), float(dist)
os.makedirs(os.path.join(out, 'frames'), exist_ok=True)
sun, cam = H.setup_scene('eevee', (1280, 720))
scene = bpy.context.scene
scene.eevee.taa_render_samples = 32
scene.render.film_transparent = False
scene.world.color = (0.25, 0.27, 0.3)
sun.data.energy = 4.0
c = C.Case(maps_dir, case, photo, inv == '1')
obj, mat, node, size = C.plane('p', c.color_img, 2.0)
pom = module_pom.generate(obj, mat, node, c.maps(depth / 2.0), depth, 'MEDIUM', False, sun)
C.look(cam, [float(v) for v in tgt.split(',')] + [0], elev, dist)
H.aim_light(sun, [float(v) for v in sun_dir.split(',')])
for wf in (0.0, 1.0):
    pom.inputs['Wall Fix'].default_value = wf
    C.shot(out, f'{case}_{int(wf)}')
if debug:
    nt, g = mat.node_tree, pom.node_tree
    emission = nt.nodes.new('ShaderNodeEmission')
    nt.links.new(pom.outputs['Base Color'], emission.inputs['Color'])
    nt.links.new(emission.outputs[0], next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeOutputMaterial').inputs['Surface'])
    group_out = next(n for n in g.nodes if n.bl_idname == 'NodeGroupOutput')
    tex = lambda key: next(n for n in g.nodes if n.bl_idname == 'ShaderNodeTexImage' and n.image.name.endswith('_pom_' + key))
    if debug == 'mask':
        g.links.new(next(n for n in g.nodes if n.bl_idname == 'ShaderNodeMapRange').outputs['Result'], group_out.inputs['Base Color'])
    elif debug == 'fold':
        t = module_pom._Tree(g)
        fold = tex('detail').inputs['Vector'].links[0].from_socket
        t.set(group_out.inputs['Base Color'], t.vmath('FRACTION', t.scale(fold, 140.0)))
    elif debug in ('base', 'detail'):
        g.links.new(tex(debug).outputs['Color'], group_out.inputs['Base Color'])
    C.shot(out, f'{case}_{debug}')
