"""GPU cost and accuracy evidence for Hewn (EEVEE / Cycles), with the free 'Parallax Node' extension as a
competitor. Blender renders, a plain Python (venv with flip-evaluator, numpy, Pillow) parses and scores.

Blender part (headless; TMP = temp dir with an empty 'addons' folder made before Blender starts, RES = temp user
resources dir so the competitor extension is not installed into your real profile):

  GPU timing (EEVEE): OpenGL backend + --profile-gpu, run from the output dir (profile.json lands in the CWD):
    cd OUT && BLENDER_USER_SCRIPTS=TMP BLENDER_USER_RESOURCES=RES blender -b --factory-startup --gpu-backend opengl \
        --profile-gpu --python REPO/dev/perf.py -- --mode time --set SET --out OUT [--shapes plane,sphere]
        [--res 1920x1080] [--samples 64] [--runs 5] [--competitor ZIP] [--engine cycles]
  Without --profile-gpu (e.g. the default Vulkan backend, or Cycles) only wall clock is recorded; the EEVEE estimate
  is then (t(S samples) - t(1 sample)) / (S - 1).
  Variants: plain (same maps, no POM), s8..s512 (fixed Steps; Refine 2, Shadow Steps 6, Step Texels 0), a<K> (EEVEE
  per-pixel steps: Step Texels K, at least Steps = 16 (_min8: 8), optional _m<M> Max Steps), s16_noshadow (Shadow Steps 0), s16_nowall (group rebuilt
  without the Wall Fix images), s16_closest (height sampled Closest), comp16 / comp25 (Parallax Node iterations).
  Suffixes: _cull / _nocull (material.use_backface_culling, else as Generate sets it), _old (texture mapping matrix
  back in every image lookup + no culling: the add-on before Step 2), _bclosest (per-pixel march height Closest).
  Writes OUT/schedule_<engine>.json and OUT/time_<variant>_<shape>.png.

  Accuracy vs true displacement (dense mesh displaced by the set's scanned height, as dev/maps_test.py):
    blender -b --factory-startup --python dev/perf.py -- --mode quality --set SET --scale 0.06 [--size 1.5] --out OUT
        [--engine eevee|cycles] [--shapes plane,sphere,cylinder] [--angles 45,70,82] [--steps 8,16,32,64,256]
        [--competitor ZIP] [--res 1280x720] [--samples 64]
  Kinds per view: gt, s<N> (Wall Fix 0, as the ground truth), s16_wf1 (default Wall Fix 1), s16_d0 (Dither 0),
  s16_closest, flat (plain material), comp16 / comp25; or --kinds (any variant above, Wall Fix 0). Writes
  OUT/frames/*.png and OUT/manifest_<mode>_<engine>_<set>.json (with the samples of each render: run with OpenGL +
  --profile-gpu from OUT and --parse-quality gives the GPU ms of every frame). The frames, then --repeat R (default 2)
  timing rounds over the kinds, each an untimed render then a timed one (the first render after a material change
  times up to 1.7x too fast on the RTX 5050). --old-module: an older module_pom.py for the _orig kinds.

  Temporal flicker (24 frames; plane: camera orbit at the grazing view, sphere: object turning, limb view):
    blender -b ... dev/perf.py -- --mode flicker --set SET --scale 0.06 --out OUT [--angle 82] [--frames 24]

Python part (venv python, no Blender):
    python dev/perf.py --parse OUT [--profile OUT/profile.json]     # GPU ms/sample per variant (+ wall clock)
    python dev/perf.py --score OUT [--ref s256]                     # FLIP, edge px, flicker, composites in OUT/score
    python dev/perf.py --parse-quality OUT                          # GPU ms per quality frame (profile.json in OUT)
    python dev/perf.py --curves OUT [--ref gt]                      # per view (GPU ms, error) table + plots

SET = folder of one Poly Haven set (work/ph/<name>, *_diff_*, *_disp_*, ...). Pass absolute OUT paths.
"""
import argparse
import glob
import json
import math
import os
import statistics
import sys
import time

DEV = os.path.dirname(os.path.abspath(__file__))
SHADOW = dict(Refine=2, Shadow=6)
TIME_VARIANTS = ['plain', 's8', 's16', 's32', 's128', 's512', 's16_noshadow', 's16_nowall', 's16_closest',
                 'comp16', 'comp25']


# ----------------------------------------------------------------------------------------------------------------
#    Blender side
# ----------------------------------------------------------------------------------------------------------------


def blender_main(argv):
    import bpy
    sys.path.insert(0, DEV)
    import maps_test as M
    import pom_harness as H
    import module_pbr_maps
    import module_pom
    import numpy as np
    from mathutils import Quaternion, Vector

    p = argparse.ArgumentParser()
    p.add_argument('--mode', required=True, choices=('time', 'quality', 'flicker', 'seeds'))
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--scale', type=float, default=0.06)
    p.add_argument('--size', type=float, default=1.5, help='real width (m) of the texture')
    p.add_argument('--engine', default='eevee')
    p.add_argument('--shapes')
    p.add_argument('--res')
    p.add_argument('--samples', type=int, default=64)
    p.add_argument('--runs', type=int, default=5)
    p.add_argument('--angles', default='45,70,82')
    p.add_argument('--angle', type=float, default=82)
    p.add_argument('--steps', default='8,16,32,64,256')
    p.add_argument('--frames', type=int, default=24)
    p.add_argument('--variants', default=','.join(TIME_VARIANTS))
    p.add_argument('--kinds', help='quality / flicker kinds (default: the Step 1 list)')
    p.add_argument('--repeat', type=int, default=2)
    p.add_argument('--old-module', help='an older module_pom.py: kind suffix _orig = its group (and no culling)')
    p.add_argument('--competitor', help='Parallax Node extension zip (installed into BLENDER_USER_RESOURCES)')
    args = p.parse_args(argv)
    args.out, args.set = os.path.abspath(args.out), os.path.abspath(args.set)
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    set_name = os.path.basename(args.set.rstrip('/\\'))
    res = args.res or {'time': '1920x1080'}.get(args.mode, '1280x720')

    M.install()
    if args.competitor:
        assert os.environ.get('BLENDER_USER_RESOURCES'), 'set BLENDER_USER_RESOURCES to a temp dir'
        assert bpy.ops.extensions.package_install_files(filepath=os.path.abspath(args.competitor),
                                                        repo='user_default', enable_on_install=True) == {'FINISHED'}
        assert any(k.endswith('parallax_node') for k in bpy.context.preferences.addons.keys()), 'not enabled'
    ctx = M.node_editor()
    sun, cam = H.setup_scene(args.engine, tuple(int(v) for v in res.split('x')))
    scene = bpy.context.scene
    scene.spom.light, scene.spom.quality_enum = sun, 'MEDIUM'
    eevee = scene.render.engine != 'CYCLES'
    if eevee:
        scene.eevee.taa_render_samples = args.samples
    else:
        scene.cycles.samples = args.samples
        if args.mode == 'time':
            scene.cycles.use_denoising = False
            scene.cycles.use_adaptive_sampling = False
    print('BLENDER', bpy.app.version_string, scene.render.engine, res, 'samples', args.samples)

    color = glob.glob(os.path.join(args.set, '*_diff_*'))[0]
    files = M.set_files(color)
    color_img = bpy.data.images.load(color, check_existing=True)
    shape_hw = (color_img.size[1], color_img.size[0])
    values = M.file_values(files['height'], shape_hw)
    tex_size = args.size  # real width of the texture (m), as maps_test

    def build(shape, plane_size=None, uv_scale=None, tile=None, gt=True):
        """POM object (+ ground truth), and the extra materials of the variants."""
        plane_size = plane_size or (tex_size, tex_size)
        if uv_scale is None:
            world = {'plane': plane_size, 'sphere': (2 * math.pi, math.pi), 'cylinder': (2 * math.pi * 0.6, 2.0)}[shape]
            uv_scale = (1.0, 1.0) if shape == 'plane' else tuple(max(1, round(w / tex_size)) for w in world)
        tile = shape != 'plane' if tile is None else tile
        H.SHAPES[shape] = (*H.SHAPES[shape][:2], uv_scale, tile)
        _, lo, hi = module_pbr_maps.height_from_file(values, tile)
        scene.spom.tile_bool, scene.spom.depth = tile, args.scale * (hi - lo)
        low = {'plane': (1, 1), 'sphere': (64, 32), 'cylinder': (64, 1)}[shape]
        obj = H.make_object(f'{shape}_pom', shape, *low, plane_size)
        mat = M.make_material(f'{set_name}_{shape}', files, 'linked', args.scale, uv_scale)
        obj.data.materials.append(mat)
        obj.data.materials.append(bpy.data.materials.new('cap'))
        M.generate(ctx, obj, mat)
        pom = mat.node_tree.nodes[module_pom.NODE_NAME]
        depth = pom.inputs['Depth'].default_value
        print(f'DEPTH {shape}: {depth * 1000:.2f} mm, uv scale {uv_scale}, tile {tile}')
        mats = {'pom': mat, 'cull': mat.use_backface_culling}
        bpy.context.view_layer.update()  # drivers evaluated (Light Direction)
        def same_inputs(m):
            """Inputs of the POM node of 'm' (group swapped: sockets rebuilt at group defaults) as on the material's
            (evaluated: the driven Light Direction too), by name."""
            node = m.node_tree.nodes[module_pom.NODE_NAME]
            for s in pom.inputs:
                if s.name in node.inputs and hasattr(s, 'default_value'):
                    node.inputs[s.name].default_value = s.default_value
            for link in mat.node_tree.links:  # output links (sockets are matched by identifier: may be dropped)
                if link.from_node == pom:
                    m.node_tree.links.new(node.outputs[link.from_socket.name],
                                          m.node_tree.nodes[link.to_node.name].inputs[link.to_socket.identifier])
            if m.node_tree.animation_data:  # drivers address sockets by index
                for fc in list(m.node_tree.animation_data.drivers):
                    m.node_tree.animation_data.drivers.remove(fc)

        # Plain: the same Poly Haven style material without the displacement link
        flat = M.make_material(f'{set_name}_{shape}_flat', files, 'linked', args.scale, uv_scale)
        for link in list(flat.node_tree.nodes['Material Output'].inputs['Displacement'].links):
            flat.node_tree.links.remove(link)
        mats['flat'] = flat
        # Wall Fix removed for real: the group rebuilt without the wall images
        group = pom.node_tree
        images = {}
        for n in group.nodes:  # generated maps are named <mat>_pom_<key>, the user's own by file name
            if n.bl_idname == 'ShaderNodeTexImage' and n.image is not None and n.image != color_img:
                key = n.image.name.split('_pom_')[1] if '_pom_' in n.image.name else                     module_pbr_maps.map_role(n.image.filepath)[0]
                if key in ('height', 'normal', 'ao', 'roughness'):
                    images[key] = n.image
        print('nowall images', {k: v.name for k, v in images.items()})
        nowall = mat.copy()
        nowall.name = mat.name + '_nowall'
        nowall.node_tree.nodes[module_pom.NODE_NAME].node_tree = module_pom.build_group(
            f'SPOM nowall {mat.name}', color_img, images, shadow=True)
        same_inputs(nowall)
        mats['nowall'] = nowall
        # Height sampled Closest (no mip, no filtering) everywhere in the group
        closest = mat.copy()
        closest.name = mat.name + '_closest'
        g2 = group.copy()
        n_closest = 0
        for n in g2.nodes:
            if n.bl_idname == 'ShaderNodeTexImage' and n.image == images['height']:
                n.interpolation = 'Closest'
                n_closest += 1
        closest.node_tree.nodes[module_pom.NODE_NAME].node_tree = g2
        same_inputs(closest)
        mats['closest'] = closest
        print(f'closest: {n_closest} height samplers')
        if args.competitor:
            # Same relief: file value hi at the surface (Bias), Depth*0.01 texture units per unit of file value
            # = scale / (metres per texture unit); anisotropic UV scale (cylinder): geometric mean
            world = {'plane': plane_size, 'sphere': (2 * math.pi, math.pi), 'cylinder': (2 * math.pi * 0.6, 2.0)}[shape]
            metres = math.sqrt(world[0] / uv_scale[0] * world[1] / uv_scale[1])
            comp = M.make_material(f'{set_name}_{shape}_comp', files, 'linked', args.scale, uv_scale)
            nt = comp.node_tree
            for link in list(nt.nodes['Material Output'].inputs['Displacement'].links):
                nt.links.remove(link)
            px = nt.nodes.new('ShaderNodeParallaxImage')
            height_img = bpy.data.images.load(files['height'], check_existing=True)
            height_img.colorspace_settings.name = 'Non-Color'
            px.elevation_image = height_img
            px.uv_map = 'UVMap'
            px.inputs['Texture Scale'].default_value = uv_scale[:2]
            px.inputs['Depth'].default_value = 100 * args.scale / metres
            px.inputs['Bias'].default_value = hi
            for n in list(nt.nodes):
                if n.bl_idname == 'ShaderNodeTexImage':
                    nt.links.new(px.outputs['Vector'], n.inputs['Vector'])
            mats['comp'] = comp
            print(f'COMP {shape}: Depth {100 * args.scale / metres:.3f} Bias {hi:.4f}')
        def variant(key, edit):
            """Copy of the POM material with its own copy of the group, changed by edit(group)."""
            m = mat.copy()
            m.name = f'{mat.name}_{key}'
            g = group.copy()
            edit(g)
            m.node_tree.nodes[module_pom.NODE_NAME].node_tree = g
            same_inputs(m)
            mats[key] = m

        def old(g):  # a non identity texture mapping (z scale: no effect on 2D lookups) = a matrix per lookup again
            for n in g.nodes:
                if n.bl_idname == 'ShaderNodeTexImage':
                    n.texture_mapping.scale = (1.0, 1.0, 1.0001)

        def interpolation(label, value):
            def edit(g):
                for n in g.nodes:
                    if n.label == label:
                        n.interpolation = value
            return edit
        variant('old', old)
        variant('blinear', interpolation('SPOM Per Pixel March', 'Linear'))
        variant('mclosest', interpolation('SPOM March', 'Closest'))
        if args.old_module:  # the group as an older module_pom builds it (same images)
            import importlib.util
            spec = importlib.util.spec_from_file_location('module_pom_old', args.old_module)
            old_pom = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(old_pom)
            every = {}
            for n in group.nodes:
                if n.bl_idname == 'ShaderNodeTexImage' and n.image is not None and n.image != color_img                         and '_pom_' in n.image.name:
                    every[n.image.name.split('_pom_')[1]] = n.image
            every.update(images)
            print('orig images', sorted(every))
            orig = mat.copy()
            orig.name = mat.name + '_orig'
            orig.node_tree.nodes[module_pom.NODE_NAME].node_tree = old_pom.build_group(
                f'SPOM orig {mat.name}', color_img, every, shadow=True)
            same_inputs(orig)
            mats['orig'] = orig
        gt_obj = None
        if gt:
            nu, nv = M.GT_RES[shape]
            k = int(max(1, min(shape_hw[1] * uv_scale[0] // nu, shape_hw[0] * uv_scale[1] // nv)))
            gt_height = module_pbr_maps._downsample((values - lo) / (hi - lo), k, tile)
            gt_obj = H.make_object(f'{shape}_gt', shape, nu, nv, plane_size, gt_height, depth)
            # _kblur: the POM reads the ground truth's own block-averaged height (is a GT vs POM gap the GT's low pass?)
            low = module_pom.new_image(f'{mat.name}_kblur', np.asarray(gt_height, np.float32), is_float=True)
            variant('kblur', lambda g: [setattr(n, 'image', low) for n in g.nodes
                                        if n.bl_idname == 'ShaderNodeTexImage' and n.image == images['height']])
            gt_mat = mat.copy()
            gt_mat.use_backface_culling = False  # as in Step 1
            gp = gt_mat.node_tree.nodes[module_pom.NODE_NAME]
            gp.inputs['Depth'].default_value = 0.0
            gp.inputs['Normal Strength'].default_value = 0.0
            gp.inputs['Wall Fix'].default_value = 0.0
            gt_obj.data.materials.append(gt_mat)
            gt_obj.data.materials.append(obj.data.materials[1])
            module_pom.bake_surface_attributes(gt_obj.data)
            print(f'GT {shape}: {nu}x{nv} quads, height block {k}')
        return obj, gt_obj, mats

    def apply(obj, mats, kind):
        """Material and group inputs of a variant on the POM object."""
        steps, wall, dither, shadow, mat = 16, 1.0, 1.0, SHADOW['Shadow'], mats['pom']
        texels, max_steps, cull = 0.0, 128, mats['cull']
        if kind in ('plain', 'flat'):
            mat = mats['flat']
        elif kind.startswith('comp'):
            mat = mats['comp']
            mat.node_tree.nodes['Parallax: Image Texture'].inputs['Iterations'].default_value = int(kind[4:])
        else:
            parts = kind.split('_')
            if parts[0][0] == 'a':
                texels = float(parts[0][1:])
            else:
                steps = int(parts[0][1:])
            if args.mode != 'time':
                wall = 0.0  # as the ground truth
            for extra in parts[1:]:
                if extra == 'noshadow':
                    shadow = 0
                elif extra == 'nowall':
                    mat = mats['nowall']
                elif extra == 'closest':
                    mat = mats['closest']
                elif extra == 'wf1':
                    wall = 1.0
                elif extra == 'd0':
                    dither = 0.0
                elif extra in ('cull', 'nocull'):
                    cull = extra == 'cull'
                elif extra in ('min8', 'min16'):  # a<K>: fewest steps of a ray (= Steps, default 16)
                    steps = int(extra[3:])
                elif extra in ('old', 'blinear', 'mclosest', 'orig', 'kblur'):
                    mat = mats[extra]
                    cull = cull and extra not in ('old', 'orig')  # the add-on before Step 2 did not cull
                elif extra[0] == 'm':
                    max_steps = int(extra[1:])
            node = mat.node_tree.nodes[module_pom.NODE_NAME]
            for name, value in (('Steps', steps), ('Refine Steps', SHADOW['Refine']), ('Shadow Steps', shadow),
                                ('Wall Fix', wall), ('Dither', dither), ('Step Texels', texels),
                                ('Max Steps', max_steps)):
                if name in node.inputs:
                    node.inputs[name].default_value = value
        mat.use_backface_culling = cull  # camera rays skip back faces (EEVEE)
        obj.material_slots[0].material = mat

    def solo(*objs):
        for o in list(scene.collection.objects):
            if o.type == 'MESH':
                scene.collection.objects.unlink(o)
        for o in objs:
            scene.collection.objects.link(o)

    def shot(path):
        scene.render.filepath = path
        t0 = time.perf_counter()
        bpy.ops.render.render(write_still=True)
        return time.perf_counter() - t0

    def look(loc, target):
        cam.location = Vector(loc)
        cam.rotation_euler = (Vector(target) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()

    def view(shape, angle, dist=1.0, spin=0.0):
        """Camera at 'angle' (deg) between the view ray and the surface normal at the frame centre."""
        a = math.radians(angle)
        if shape == 'plane':
            target = Vector((0, tex_size / 2 - 0.3, 0))  # far edge in the upper part of the frame
            offset = Vector((0, -math.sin(a), math.cos(a))) * dist
            offset.rotate(Quaternion((0, 0, 1), math.radians(spin)))
            look(target + offset, target)
        else:
            r = 1.0 if shape == 'sphere' else 0.6
            target = Vector((-math.sin(a) * r, -math.cos(a) * r, 0))
            look(target + Vector((0, -dist, 0)), target)

    if args.mode == 'time':
        schedule = []
        for shape in (args.shapes or 'plane,sphere').split(','):
            if shape == 'plane':  # full frame, tiled 24 m floor, 1.5 m per tile, frame spans ~64..87 deg
                obj, _, mats = build('plane', (24.0, 24.0), (16.0, 16.0), True, gt=False)
                H.place_camera(cam, 'plane', 75, 0.5 / math.cos(math.radians(75)), (0, 0, 0))
            else:
                obj, _, mats = build(shape, gt=False)
                H.place_camera(cam, shape, 20, 3.0, (0, 0, 0))
            solo(obj)
            for variant in args.variants.split(','):
                if variant.startswith('comp') and 'comp' not in mats:
                    continue
                apply(obj, mats, variant)
                png = os.path.join(args.out, f'time_{variant}_{shape}.png')
                if eevee:
                    scene.eevee.taa_render_samples = args.samples
                else:
                    scene.cycles.samples = args.samples
                t_first = shot(png)
                schedule.append(dict(shape=shape, variant=variant, samples=args.samples, wall=t_first, first=True))
                for _ in range(args.runs if eevee else max(1, args.runs // 2)):
                    for n in ((args.samples, 1) if eevee else (args.samples,)):
                        if eevee:
                            scene.eevee.taa_render_samples = n
                        else:
                            scene.cycles.samples = n
                        t = shot(os.path.join(args.out, 'frames', 'scratch.png'))
                        schedule.append(dict(shape=shape, variant=variant, samples=n, wall=t, first=False))
                runs = [e['wall'] for e in schedule if e['variant'] == variant and e['shape'] == shape
                        and not e['first'] and e['samples'] == args.samples]
                print(f'WALL {shape} {variant}: first {t_first:.3f}s, median {statistics.median(runs):.3f}s '
                      f'(min {min(runs):.3f} max {max(runs):.3f}) at {args.samples} samples')
            bpy.data.objects.remove(obj)
        with open(os.path.join(args.out, f'schedule_{args.engine}.json'), 'w') as f:
            json.dump(dict(engine=args.engine, res=res, samples=args.samples, backend=_backend(),
                           blender=bpy.app.version_string, schedule=schedule), f, indent=1)
        print('PERF TIME DONE')
        return

    manifest = []
    manifest_path = os.path.join(args.out, f'manifest_{args.mode}_{args.engine}_{set_name}.json')

    def record(path, **kw):
        manifest.append(dict(path=path, set=set_name, engine=args.engine, **kw))
        with open(manifest_path, 'w') as f:
            json.dump(manifest, f, indent=1)

    if args.mode == 'quality':
        steps = [int(s) for s in args.steps.split(',')]
        kinds = args.kinds.split(',') if args.kinds else \
            [f's{n}' for n in steps] + ['s16_wf1', 's16_d0', 's16_closest', 'flat', 'comp16', 'comp25']
        samples = scene.eevee.taa_render_samples if eevee else scene.cycles.samples
        for shape in (args.shapes or 'plane,sphere,cylinder').split(','):
            obj, gt, mats = build(shape)
            for angle in (int(a) for a in args.angles.split(',')):
                view(shape, angle)
                tag = f'{set_name}_{shape}_v{angle}_{args.engine}'
                solo(gt)
                path = os.path.join(args.out, 'frames', f'{tag}_gt.png')
                record(path, shape=shape, view=angle, kind='gt', time=shot(path), samples=samples)
                solo(obj)
                todo = [k for k in kinds if not (k.startswith('comp') and 'comp' not in mats)]
                # Rounds, kinds in turn (reversed every other round: drift cancels); per kind an untimed render
                # first (the first render after a material change times up to 1.7x too fast on the RTX 5050)
                for rnd in range(1 + args.repeat):
                    for kind in (todo if rnd % 2 == 0 else todo[::-1]):
                        apply(obj, mats, kind)
                        for timed in (False, True) if rnd else (False,):
                            path = os.path.join(args.out, 'frames', f'{tag}_{kind}.png' if not rnd else 'scratch.png')
                            record(path, shape=shape, view=angle, kind=kind, time=shot(path), samples=samples,
                                   rep=int(timed))
                print(f'QUALITY {tag} done')
            for o in (obj, gt):
                bpy.data.objects.remove(o)
    elif args.mode == 'seeds':
        # 1-sample frames, camera shifted by sub-pixel amounts (as EEVEE's own sample offsets: the jitter noise reads
        # the shading position, so each shift is another jitter draw): does the hit (alpha, colour) jump between samples
        kinds = args.kinds.split(',') if args.kinds else ['s16', 's16_d0', 's64', 'a16']
        scene.eevee.taa_render_samples = 1
        scene.render.filter_size = 0.0
        width = scene.render.resolution_x
        for shape in (args.shapes or 'sphere').split(','):
            obj, gt, mats = build(shape)
            view(shape, args.angle)
            solo(obj)
            for kind in kinds:
                apply(obj, mats, kind)
                for seed in range(args.frames):
                    cam.data.shift_x = (seed * 0.618034 % 1 - 0.5) / width
                    cam.data.shift_y = (seed * 0.754878 % 1 - 0.5) / width
                    tag = f'{set_name}_{shape}_seeds_v{args.angle:g}_{args.engine}_s{seed:02d}'
                    path = os.path.join(args.out, 'frames', f'{tag}_{kind}.png')
                    record(path, shape=shape, view=args.angle, kind=kind, frame=seed, time=shot(path))
            cam.data.shift_x = cam.data.shift_y = 0.0
            for o in (obj, gt):
                bpy.data.objects.remove(o)
    else:  # flicker
        kinds = args.kinds.split(',') if args.kinds else ['s16', 's16_d0', 's64', 'comp25']
        for shape in (args.shapes or 'plane,sphere').split(','):
            obj, gt, mats = build(shape)
            for frame in range(args.frames):
                spin = 0.5 * frame
                if shape == 'plane':
                    view(shape, args.angle, spin=spin)
                else:
                    view(shape, args.angle)
                    obj.rotation_euler.z = gt.rotation_euler.z = math.radians(spin)
                tag = f'{set_name}_{shape}_flicker_v{args.angle:g}_{args.engine}_f{frame:02d}'
                solo(gt)
                path = os.path.join(args.out, 'frames', f'{tag}_gt.png')
                record(path, shape=shape, view=args.angle, kind='gt', frame=frame, time=shot(path))
                solo(obj)
                for kind in kinds:
                    if kind.startswith('comp') and 'comp' not in mats:
                        continue
                    apply(obj, mats, kind)
                    path = os.path.join(args.out, 'frames', f'{tag}_{kind}.png')
                    record(path, shape=shape, view=args.angle, kind=kind, frame=frame, time=shot(path))
            for o in (obj, gt):
                bpy.data.objects.remove(o)
    print(f'PERF {args.mode.upper()} DONE {manifest_path}')


def _backend():
    try:
        import gpu
        return f'{gpu.platform.backend_type_get()} {gpu.platform.renderer_get()}'
    except Exception as e:  # noqa: BLE001  (no GPU context, e.g. Cycles only)
        return f'unknown ({e})'


# ----------------------------------------------------------------------------------------------------------------
#    Plain Python side (venv)
# ----------------------------------------------------------------------------------------------------------------


# EEVEE GPU debug groups: negZ_view = one whole sample; the material runs in Prepass (depth prepass: dithered alpha
# needs the march) and again in Shading (G-buffer pass); Shadow = shadow maps; EvalLights = deferred lighting
PASSES = ('negZ_view', 'Prepass', 'Shading', 'Deferred.Opaque', 'Shadow', 'EvalLights', 'Transparent', 'Film.Accumulate')


def parse(out, profile, engine):
    """GPU ms per sample per variant: the EEVEE 'negZ_view' GPU events (one per sample) assigned to the renders of
    schedule_<engine>.json in order; sub-passes summed inside each sample's time window."""
    sched = json.load(open(os.path.join(out, f'schedule_{engine}.json')))
    entries = sched['schedule']
    rows = {}
    gpu = None
    if profile and os.path.exists(profile):
        events = [e for e in json.load(open(profile)) if e.get('pid') == 1 and e.get('ph') == 'X']
        views = sorted((e for e in events if e['name'] == 'negZ_view'), key=lambda e: e['ts'])
        expected = sum(e['samples'] for e in entries)
        print(f'profile: {len(events)} GPU events, {len(views)} negZ_view, schedule expects {expected}')
        if len(views) != expected:
            # Renders before the schedule (none expected) would shift everything: refuse rather than guess
            raise SystemExit(f'negZ_view count {len(views)} != scheduled samples {expected}: cannot attribute')
        by_name = {}
        for e in events:
            if e['name'] in PASSES[1:]:
                by_name.setdefault(e['name'], []).append(e)
        for lst in by_name.values():
            lst.sort(key=lambda e: e['ts'])
        gpu, i = [], 0
        import bisect
        starts = {k: [e['ts'] for e in v] for k, v in by_name.items()}
        for entry in entries:
            chunk = views[i:i + entry['samples']]
            i += entry['samples']
            sums = {'negZ_view': sum(e['dur'] for e in chunk)}
            for name, lst in by_name.items():
                total = 0
                for v in chunk:
                    a = bisect.bisect_left(starts[name], v['ts'])
                    b = bisect.bisect_right(starts[name], v['ts'] + v['dur'])
                    total += sum(e['dur'] for e in lst[a:b])
                sums[name] = total
            gpu.append({k: s / 1000 / entry['samples'] for k, s in sums.items()})  # ms per sample
    for n, entry in enumerate(entries):
        key = (entry['shape'], entry['variant'])
        row = rows.setdefault(key, dict(first=None, wall_s=[], wall_1=[], gpu=[]))
        if entry['first']:
            row['first'] = entry['wall']
            continue
        if entry['samples'] == sched['samples']:
            row['wall_s'].append(entry['wall'])
            if gpu:
                row['gpu'].append(gpu[n])
        else:
            row['wall_1'].append(entry['wall'])
    s = sched['samples']
    result = []
    for (shape, variant), row in rows.items():
        r = dict(shape=shape, variant=variant, first_s=row['first'])
        ws = row['wall_s']
        r['wall_median_s'], r['wall_min_s'], r['wall_max_s'] = statistics.median(ws), min(ws), max(ws)
        if row['wall_1']:
            slope = [(a - b) / (s - 1) * 1000 for a, b in zip(row['wall_s'], row['wall_1'])]
            r['wall_ms_per_sample'] = statistics.median(slope)
            r['wall_ms_min'], r['wall_ms_max'] = min(slope), max(slope)
        else:
            r['wall_ms_per_sample'] = statistics.median(ws) / s * 1000
        if row['gpu']:
            for name in row['gpu'][0]:
                vals = [g[name] for g in row['gpu']]
                r[f'gpu_{name}'] = statistics.median(vals)
                r[f'gpu_{name}_min'], r[f'gpu_{name}_max'] = min(vals), max(vals)
        r['compile_s'] = row['first'] - statistics.median(ws)
        result.append(r)
    try:  # image check: does the frame change with Steps, covered fraction
        import numpy as np
        from PIL import Image
        for r in result:
            img = np.asarray(Image.open(os.path.join(out, f"time_{r['variant']}_{r['shape']}.png")).convert('RGBA'),
                             np.float32) / 255
            r['coverage'] = float((img[..., 3] > 0.5).mean())
            ref = os.path.join(out, f"time_s512_{r['shape']}.png")
            if os.path.exists(ref):
                r['mean_abs_diff_vs_s512'] = float(np.abs(img - np.asarray(Image.open(ref).convert('RGBA'),
                                                                           np.float32) / 255).mean())
    except ImportError:
        pass
    with open(os.path.join(out, f'parsed_{engine}.json'), 'w') as f:
        json.dump(dict(meta={k: v for k, v in sched.items() if k != 'schedule'}, rows=result), f, indent=1)
    print(json.dumps({k: v for k, v in sched.items() if k != 'schedule'}))
    cols = ['gpu_negZ_view', 'gpu_Prepass', 'gpu_Shading', 'gpu_Shadow', 'wall_ms_per_sample', 'compile_s',
            'coverage', 'mean_abs_diff_vs_s512']
    print('shape variant ' + ' '.join(cols))
    for r in result:
        print(r['shape'], r['variant'], ' '.join(f"{r[c]:.3f}" if isinstance(r.get(c), float) else '-' for c in cols),
              f"[negZ min/max {r.get('gpu_negZ_view_min', 0):.2f}/{r.get('gpu_negZ_view_max', 0):.2f}]")


def score(out, ref='gt'):
    """FLIP (NVIDIA flip-evaluator, LDR sRGB) of every kind against 'gt' of the same view, frames composited on mid
    grey; mean over the whole frame and over the union of both alpha masks; silhouette edge px (as
    tests/pom_harness.compare); flicker; heatmaps and composites in OUT/score. ref: the kind used as reference (e.g. s256:
    converged march, isolates step error from GT shading mismatch; written to OUT/score_vs_<ref>)."""
    import numpy as np
    from PIL import Image
    import flip_evaluator as flip
    dst = os.path.join(out, 'score' if ref == 'gt' else f'score_vs_{ref}')
    os.makedirs(dst, exist_ok=True)
    bg = 0.5

    def load(path):
        a = np.asarray(Image.open(path).convert('RGBA'), np.float32) / 255
        return a[..., :3] * a[..., 3:] + bg * (1 - a[..., 3:]), a[..., 3] > 0.5

    def edge(a, g):
        inner = g[1:-1, 1:-1] & g[:-2, 1:-1] & g[2:, 1:-1] & g[1:-1, :-2] & g[1:-1, 2:]
        outline = g[1:-1, 1:-1].sum() - inner.sum()
        return float((a ^ g).sum() / max(outline, 1)), float((a & g).sum() / max((a | g).sum(), 1))

    def save(path, rgb):
        Image.fromarray((np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8)).save(path)

    rows, flick = [], {}
    for mpath in sorted(glob.glob(os.path.join(out, 'manifest_*.json'))):
        entries = json.load(open(mpath))
        groups = {}
        for e in entries:
            if not e.get('rep') and not e['path'].endswith('scratch.png'):
                groups.setdefault((e['set'], e['engine'], e['shape'], e['view'], e.get('frame')), {})[e['kind']] = e['path']
        for (set_name, engine, shape, view, frame), kinds in sorted(groups.items(), key=lambda x: str(x[0])):
            if ref not in kinds:
                continue
            gt_rgb, gt_a = load(kinds[ref])
            heat = {}
            for kind, path in kinds.items():
                if kind == ref:
                    continue
                rgb, a = load(path)
                fmap, fmean, _ = flip.evaluate(gt_rgb, rgb, 'LDR', inputsRGB=True, applyMagma=False)
                fmap = np.squeeze(fmap)
                union = a | gt_a
                e_px, iou = edge(a, gt_a)
                row = dict(set=set_name, engine=engine, shape=shape, view=view, frame=frame, kind=kind,
                           flip=float(fmean), flip_union=float(fmap[union].mean()) if union.any() else 0.0,
                           edge_px=e_px, iou=iou)
                rows.append(row)
                heat[kind] = fmap
                if frame is not None:
                    flick.setdefault((set_name, engine, shape, view, kind), {})[frame] = (rgb, gt_rgb, row)
            if frame is None:
                tag = f'{set_name}_{shape}_v{view}_{engine}'
                for kind, fmap in heat.items():
                    if kind in ('s16', 'comp25', 's64', 's256'):
                        save(os.path.join(dst, f'flip_{tag}_{kind}.png'), _magma(fmap))
                # POM s16 | GT | competitor | FLIP s16 | FLIP competitor
                tiles = [load(kinds[k])[0] for k in ('s16', 'gt', 'comp25') if k in kinds]
                tiles += [_magma(heat[k]) for k in ('s16', 'comp25') if k in heat]
                save(os.path.join(dst, f'cmp_{tag}.png'), _grid(tiles))
    # Flicker: temporal difference of each kind minus that of the ground truth
    frows = []
    for (set_name, engine, shape, view, kind), frames in sorted(flick.items()):
        keys = sorted(frames)
        d_k, d_g, d_x = [], [], []
        for f0, f1 in zip(keys, keys[1:]):
            (a0, g0, _), (a1, g1, _) = frames[f0], frames[f1]
            d_k.append(np.abs(a1 - a0).mean())
            d_g.append(np.abs(g1 - g0).mean())
            d_x.append(np.abs((a1 - a0) - (g1 - g0)).mean())
        frows.append(dict(set=set_name, engine=engine, shape=shape, view=view, kind=kind,
                          temporal_diff=float(np.mean(d_k)), gt_temporal_diff=float(np.mean(d_g)),
                          excess=float(np.mean(d_k) - np.mean(d_g)), temporal_err=float(np.mean(d_x)),
                          flip_mean=float(np.mean([frames[f][2]['flip_union'] for f in keys])),
                          flip_max=float(np.max([frames[f][2]['flip_union'] for f in keys]))))
    with open(os.path.join(dst, 'scores.json'), 'w') as f:
        json.dump(dict(still=[r for r in rows if r['frame'] is None], flicker=frows), f, indent=1)
    for r in rows:
        if r['frame'] is None:
            print(f"{r['set']} {r['engine']} {r['shape']} v{r['view']} {r['kind']}: FLIP {r['flip']:.4f} "
                  f"union {r['flip_union']:.4f} edge {r['edge_px']:.2f} IoU {r['iou']:.4f}")
    for r in frows:
        print(f"FLICKER {r['set']} {r['engine']} {r['shape']} v{r['view']} {r['kind']}: dT {r['temporal_diff']:.5f} "
              f"gt {r['gt_temporal_diff']:.5f} excess {r['excess']:+.5f} temporal err {r['temporal_err']:.5f} "
              f"FLIP mean {r['flip_mean']:.4f} max {r['flip_max']:.4f}")


def parse_quality(out):
    """GPU ms per sample of every quality frame: the EEVEE 'negZ_view' GPU events (one per sample, profile.json of the
    session in OUT) assigned in order to the renders of the manifests (one session per OUT). Median over the samples of
    a render (a driver stall on the first samples of a new material does not count), median over --repeat passes."""
    entries = []
    for mpath in sorted(glob.glob(os.path.join(out, 'manifest_quality_*.json'))):
        entries += json.load(open(mpath))
    events = [e for e in json.load(open(os.path.join(out, 'profile.json'))) if e.get('pid') == 1 and e.get('ph') == 'X']
    views = sorted((e for e in events if e['name'] == 'negZ_view'), key=lambda e: e['ts'])
    expected = sum(e['samples'] for e in entries)
    if len(views) != expected:
        raise SystemExit(f'negZ_view count {len(views)} != scheduled samples {expected}: cannot attribute')
    times, i = {}, 0
    for e in entries:
        chunk = views[i:i + e['samples']]
        i += e['samples']
        key = (e['set'], e['engine'], e['shape'], e['view'], e['kind'])
        if e.get('rep', 1):  # rep 0 (first render after a material change, GPU not in steady state) not timed
            times.setdefault(key, []).append(statistics.median(v['dur'] for v in chunk) / 1000)
    rows = [dict(set=k[0], engine=k[1], shape=k[2], view=k[3], kind=k[4], gpu_ms=statistics.median(v),
                 gpu_ms_passes=v) for k, v in times.items()]
    json.dump(rows, open(os.path.join(out, 'gpu_quality.json'), 'w'), indent=1)
    for r in rows:
        print(r['set'][:8], r['shape'], r['view'], r['kind'], f"{r['gpu_ms']:.3f}",
              ' '.join(f'{x:.3f}' for x in r['gpu_ms_passes']))


def curves(out, ref='gt', kinds=None):
    """Per view: (GPU ms per sample, FLIP / edge px vs 'ref') of every kind, as a table (curves_<ref>.txt) and plots
    (curves_<ref>_<shape>_v<view>.png, x = ms, y = error, fixed Steps joined by a line)."""
    gpu = {(r['set'], r['shape'], r['view'], r['kind']): r['gpu_ms'] for r in json.load(open(os.path.join(out, 'gpu_quality.json')))}
    sdir = os.path.join(out, 'score' if ref == 'gt' else f'score_vs_{ref}')
    rows = json.load(open(os.path.join(sdir, 'scores.json')))['still']
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    views = sorted({(r['shape'], r['view']) for r in rows})
    lines = []
    for shape, view in views:
        sel = [r for r in rows if r['shape'] == shape and r['view'] == view and (r['set'], shape, view, r['kind']) in gpu]
        sets = sorted({r['set'] for r in sel})
        names = sorted({r['kind'] for r in sel}, key=lambda k: (k[0] != 's', k))
        fig, axes = plt.subplots(2, len(sets), figsize=(5 * len(sets), 8), squeeze=False)
        for j, set_name in enumerate(sets):
            by = {r['kind']: r for r in sel if r['set'] == set_name}
            for row, metric in enumerate(('flip', 'edge_px')):
                ax = axes[row][j]
                fixed = sorted((int(k[1:]), k) for k in by if k[0] == 's' and k[1:].isdigit())
                ax.plot([gpu[(set_name, shape, view, k)] for _, k in fixed], [by[k][metric] for _, k in fixed], 'o-',
                        color='0.4', label='fixed Steps')
                for _, k in fixed:
                    ax.annotate(k, (gpu[(set_name, shape, view, k)], by[k][metric]), fontsize=7)
                for k in by:
                    if not (k[0] == 's' and k[1:].isdigit()) and k not in ('flat', 'plain'):
                        ax.plot(gpu[(set_name, shape, view, k)], by[k][metric], 's', label=k)
                ax.set_title(f'{set_name} {shape} v{view}: {metric} vs {ref}', fontsize=9)
                ax.set_xlabel('GPU ms per sample (frame)')
                ax.grid(alpha=0.3)
                if row == 0 and j == 0:
                    ax.legend(fontsize=7)
            for k in names:
                if k in by:
                    lines.append(f"{set_name[:8]:8} {shape:8} v{view} {k:14} ms {gpu[(set_name, shape, view, k)]:7.3f} "
                                 f"FLIP {by[k]['flip']:.4f} edge {by[k]['edge_px']:.3f}")
        fig.tight_layout()
        fig.savefig(os.path.join(out, f'curves_{ref}_{shape}_v{view}.png'), dpi=80)
        plt.close(fig)
    open(os.path.join(out, f'curves_{ref}.txt'), 'w').write('\n'.join(lines) + '\n')
    print('\n'.join(lines))


def _magma(x):
    """Error map in [0,1] -> RGB (magma-like ramp)."""
    import numpy as np
    stops = np.array([[0, 0, 4], [81, 18, 124], [183, 55, 121], [252, 137, 97], [252, 253, 191]], np.float32) / 255
    t = np.clip(x, 0, 1) * (len(stops) - 1)
    i = np.minimum(t.astype(int), len(stops) - 2)
    f = (t - i)[..., None]
    return stops[i] * (1 - f) + stops[i + 1] * f


def _grid(tiles):
    import numpy as np
    return np.concatenate(tiles, 1)


def main():
    if '--' in sys.argv:  # inside Blender
        return blender_main(sys.argv[sys.argv.index('--') + 1:])
    p = argparse.ArgumentParser()
    p.add_argument('--parse')
    p.add_argument('--profile')
    p.add_argument('--engine', default='eevee')
    p.add_argument('--score')
    p.add_argument('--ref', default='gt', help='reference kind for --score / --curves')
    p.add_argument('--parse-quality')
    p.add_argument('--curves')
    args = p.parse_args()
    if args.parse_quality:
        parse_quality(os.path.abspath(args.parse_quality))
    if args.curves:
        curves(os.path.abspath(args.curves), args.ref)
    if args.parse:
        parse(os.path.abspath(args.parse), args.profile or os.path.join(args.parse, 'profile.json'), args.engine)
    if args.score:
        score(os.path.abspath(args.score), args.ref)


if __name__ == '__main__':
    main()
