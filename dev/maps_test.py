"""The add-on as a user: a material built from a folder of PBR maps, the operator run headless from a Node Editor,
POM rendered next to the ground truth = a dense mesh truly displaced by the set's own scanned displacement map (same
camera, light and material with Depth 0), metrics as tests/pom_harness.py.

BLENDER_USER_SCRIPTS=TMP blender -b --factory-startup --python dev/maps_test.py -- --color COLOR --out OUT
    [--setup linked|color] [--size 1.5] [--scale 0.06] [--disp FILE] [--normal FILE] [--gt-disp FILE]
    [--shapes plane,sphere,cylinder] [--views v00,limb] [--engine eevee|cycles] [--res 960x540] [--tag NAME]
    [--tile] [--raw-height] [--wallfix] [--check-mute] [--save FILE] [--steps N] [--zip ZIP | --installed]

COLOR is the set's colour map; its other maps are the files named like it (module_pbr_maps.sibling_maps).
--setup linked (default): Poly Haven style material: Mapping -> colour, roughness, normal (Normal Map node) and
    height (Displacement node, Scale --scale, Midlevel 0.5) wired to the Principled BSDF / Material Output.
--setup color: only the colour image wired; the operator finds the maps by file name. Its Depth is set to --scale x
    the height range the operator uses, so it renders like the linked setup.
--disp / --normal: other height / normal files for the linked setup (8-bit copy, DirectX or neutrally named normal).
--gt-disp: displacement of the ground truth (default: the height used, e.g. the 16-bit original of an 8-bit --disp),
    mapped with the operator's height range, not clipped nor smoothed.
--size: real width (m) of the texture: plane size, and the sphere / cylinder tile it close to that.
--raw-height: replace the add-on's height (and derived normal) by the file's levels, no 8-bit de-terracing (proof).
--wallfix: plane at 68 and 75 degrees, Wall Fix 0 | 1, full frames over 100% crops (wallfix_<tag>_<angle>.png); head-on,
    how much Wall Fix changes the tops (printed, with the noise floor).
--check-mute: renders the plane with the muted Displacement link and with it removed (must be identical).
--zip: install the add-on from ZIP (Preferences > Install; ZIP is built from the add-on's files in this repo if it
    does not exist) instead of copying it. --installed: only enable the add-on already installed in TMP (restart check).
TMP: temp folder with an empty 'addons' folder, created before Blender starts.
Checks, on the first shape: panel poll & draw; re-run idempotent (no new nodes / groups / images, tweaked input kept,
same depth, displacement link muted); a second material on the same colour image (other Depth & Tile) leaves the
first one's render unchanged; save -> reopen in a fresh Blender renders identically (generated maps packed). At the
end: the add-on disables cleanly.
"""
import argparse
import math
import os
import shutil
import subprocess
import sys
import time
import zipfile

import addon_utils
import bpy
import numpy as np

DEV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DEV)
sys.path.insert(0, os.path.join(os.path.dirname(DEV), 'tests'))
import pom_harness as H  # noqa: E402  (also puts the add-on modules on sys.path)
import compare as C  # noqa: E402
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402

# Ground truth mesh resolution (quads along u, v) and how many texture repeats each shape shows
GT_RES = {'plane': (2048, 2048), 'sphere': (2048, 1024), 'cylinder': (2048, 1024)}
REPO = os.path.dirname(DEV)
NAME = 'SilhouettePOM'  # add-on folder (module) name: kept for 0.4.0 Hewn, so a new zip replaces the old add-on


def addon_files():
    """The add-on: the Python modules at the repo root, its licence and readme."""
    return sorted(f for f in os.listdir(REPO) if f.endswith('.py')) + ['LICENSE', 'readme.md']


def install(zip_path=None, installed=False):
    """Add-on into BLENDER_USER_SCRIPTS: from a zip (built if missing), copied from the repo, or already there."""
    scripts = os.environ.get('BLENDER_USER_SCRIPTS')
    assert scripts and os.path.isdir(os.path.join(scripts, 'addons')), 'set BLENDER_USER_SCRIPTS to a temp dir with an addons folder'
    if zip_path:
        if not os.path.exists(zip_path):
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as z:
                for f in addon_files():
                    z.write(os.path.join(REPO, f), f'{NAME}/{f}')
        print(f'ZIP {zip_path}: {os.path.getsize(zip_path) / 2**20:.3f} MB')
        bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True)
    elif not installed:
        dst = os.path.join(scripts, 'addons', NAME)
        os.makedirs(dst, exist_ok=True)
        for f in addon_files():
            shutil.copy2(os.path.join(REPO, f), dst)
    addon_utils.modules_refresh()
    mod = addon_utils.enable(NAME, default_set=True)
    assert mod is not None and all(hasattr(bpy.types, c) for c in ('SPOM_OT_generate', 'SPOM_PT_Panel')), 'add-on not enabled'
    print('ADDON', mod.__file__)
    return mod


def node_editor():
    """Context override of a Node Editor (the operator polls for it)."""
    window = bpy.context.window_manager.windows[0]
    area = max(window.screen.areas, key=lambda a: a.width * a.height)
    area.type = 'NODE_EDITOR'
    area.ui_type = 'ShaderNodeTree'
    return dict(window=window, area=area, region=next(r for r in area.regions if r.type == 'WINDOW'))


def generate(ctx, obj, mat):
    bpy.context.view_layer.objects.active = obj
    ctx['area'].spaces.active.node_tree = mat.node_tree
    with bpy.context.temp_override(**ctx, material=mat):
        assert bpy.ops.spom.generate.poll()
        t0 = time.perf_counter()
        assert bpy.ops.spom.generate() == {'FINISHED'}
        print(f'generate {obj.name}: {time.perf_counter() - t0:.1f}s')


def counts(mat):
    return len(mat.node_tree.nodes), len(bpy.data.node_groups), len(bpy.data.images)


class Layout:
    """Stand-in UI layout (no UI in background mode): checks the drawn properties and operator exist."""
    def row(self):
        return self

    def label(self, **kw):
        pass

    def prop(self, data, name, **kw):
        assert name in data.bl_rna.properties, name

    def operator(self, idname, **kw):
        assert getattr(bpy.ops.spom, idname.split('.')[1]).get_rna_type(), idname


def check_panel(ctx):
    with bpy.context.temp_override(**ctx):
        assert bpy.types.SPOM_PT_Panel.poll(bpy.context)
        bpy.types.SPOM_PT_Panel.draw(type('Panel', (), {'layout': Layout()})(), bpy.context)


def set_files(color, disp=None, normal=None):
    folder = os.path.dirname(color)
    files = {role: os.path.join(folder, name) for role, (name, _) in
             module_pbr_maps.sibling_maps(os.path.basename(color), os.listdir(folder)).items()}
    files['color'] = color
    files.update({k: v for k, v in (('height', disp), ('normal', normal)) if v})
    return files


def make_material(name, files, setup, scale, uv_scale):
    """Colour image -> Principled; 'linked' also roughness, Normal Map and Displacement as the Poly Haven add-on."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.displacement_method = 'BOTH'  # (a link left active would show, as bump or displacement)
    nt = mat.node_tree
    nodes, bsdf = nt.nodes, nt.nodes['Principled BSDF']
    mapping = nodes.new('ShaderNodeMapping')
    mapping.inputs['Scale'].default_value = (*uv_scale, 1.0)
    nt.links.new(nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])

    def tex(path, data):
        node = nodes.new('ShaderNodeTexImage')
        node.image = bpy.data.images.load(path, check_existing=True)
        if data:
            node.image.colorspace_settings.name = 'Non-Color'
        nt.links.new(mapping.outputs['Vector'], node.inputs['Vector'])
        return node
    color = tex(files['color'], False)
    nt.links.new(color.outputs['Color'], bsdf.inputs['Base Color'])
    if setup == 'linked':
        nt.links.new(tex(files['roughness'], True).outputs['Color'], bsdf.inputs['Roughness'])
        normal_map = nodes.new('ShaderNodeNormalMap')
        nt.links.new(tex(files['normal'], True).outputs['Color'], normal_map.inputs['Color'])
        nt.links.new(normal_map.outputs['Normal'], bsdf.inputs['Normal'])
        disp = nodes.new('ShaderNodeDisplacement')
        disp.inputs['Scale'].default_value, disp.inputs['Midlevel'].default_value = scale, 0.5
        nt.links.new(tex(files['height'], True).outputs['Color'], disp.inputs['Height'])
        nt.links.new(disp.outputs['Displacement'], nodes['Material Output'].inputs['Displacement'])
    nodes.active = color
    return mat


def file_values(path, shape):
    img = bpy.data.images.load(path, check_existing=True)
    img.colorspace_settings.name = 'Non-Color'
    return module_pom.read_image(img, 0, shape)


def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    p = argparse.ArgumentParser()
    p.add_argument('--color', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--setup', default='linked', choices=('linked', 'color'))
    p.add_argument('--size', type=float, default=1.5)
    p.add_argument('--scale', type=float, default=0.06)
    p.add_argument('--disp')
    p.add_argument('--normal')
    p.add_argument('--gt-disp')
    p.add_argument('--shapes', default='plane,sphere,cylinder')
    p.add_argument('--views', default='')
    p.add_argument('--engine', default='eevee')
    p.add_argument('--res', default='960x540')
    p.add_argument('--tag')
    p.add_argument('--tile', action='store_true', help='Tile on the plane too (sphere / cylinder always tile)')
    p.add_argument('--raw-height', action='store_true')
    p.add_argument('--wallfix', action='store_true')
    p.add_argument('--check-mute', action='store_true')
    p.add_argument('--save')
    p.add_argument('--steps', type=int, help='Steps input after generating (quality comparisons)')
    p.add_argument('--zip')
    p.add_argument('--installed', action='store_true')
    args = p.parse_args(argv)
    for name in ('color', 'out', 'disp', 'normal', 'gt_disp', 'save', 'zip'):
        if getattr(args, name):
            setattr(args, name, os.path.abspath(getattr(args, name)))
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    tag = args.tag or os.path.basename(args.color).split('.')[0]

    install(args.zip, args.installed)
    files = set_files(args.color, args.disp, args.normal)
    print('FILES', {k: os.path.basename(v) for k, v in files.items()})
    ctx = node_editor()
    sun, cam = H.setup_scene(args.engine, tuple(int(v) for v in args.res.split('x')))
    scene = bpy.context.scene
    scene.spom.light, scene.spom.quality_enum = sun, 'MEDIUM'
    color_img = bpy.data.images.load(args.color, check_existing=True)
    shape_hw = (color_img.size[1], color_img.size[0])
    # The height range the operator will use (same file, same function): ground truth mapping & colour-only Depth
    values = file_values(files['height'], shape_hw)
    gt_values = file_values(args.gt_disp, shape_hw) if args.gt_disp else values
    plane_size = (args.size, args.size * shape_hw[0] / shape_hw[1])
    world_tile = {'sphere': (2 * math.pi, math.pi), 'cylinder': (2 * math.pi * 0.6, 2.0)}
    results, checked = [], False

    for shape in args.shapes.split(','):
        tile = shape != 'plane' or args.tile
        uv_scale = (1.0, 1.0) if shape == 'plane' else \
            tuple(max(1, round(w / args.size)) for w in world_tile[shape])
        H.SHAPES[shape] = (*H.SHAPES[shape][:2], uv_scale, tile)
        _, lo, hi = module_pbr_maps.height_from_file(values, tile)
        scene.spom.tile_bool, scene.spom.depth = tile, args.scale * (hi - lo)
        low = {'plane': (1, 1), 'sphere': (64, 32), 'cylinder': (64, 1)}[shape]
        obj = H.make_object(f'{shape}_pom', shape, *low, plane_size)
        mat = make_material(f'{tag}_{shape}', files, args.setup, args.scale, uv_scale)
        obj.data.materials.append(mat)
        obj.data.materials.append(bpy.data.materials.new('cap'))
        generate(ctx, obj, mat)
        pom = mat.node_tree.nodes[module_pom.NODE_NAME]
        depth = pom.inputs['Depth'].default_value
        print(f'DEPTH {shape}: {depth * 1000:.2f} mm (height range {lo:.4f}..{hi:.4f})')

        if not checked:
            check_panel(ctx)
            # Re-run: nothing added, tweaked inputs kept, same depth & sources
            before = counts(mat)
            pom.inputs['Normal Strength'].default_value = 0.6
            pom.inputs['Floor Cut'].default_value = 0.3
            generate(ctx, obj, mat)
            assert counts(mat) == before, (before, counts(mat))
            assert abs(pom.inputs['Normal Strength'].default_value - 0.6) < 1e-6, 'tweaked input lost'
            assert abs(pom.inputs['Floor Cut'].default_value - 0.3) < 1e-6, 'tweaked Floor Cut lost'
            assert abs(pom.inputs['Depth'].default_value - depth) < 1e-9, 'depth changed on re-run'
            pom.inputs['Normal Strength'].default_value = 1.0
            pom.inputs['Floor Cut'].default_value = 0.0
            links = mat.node_tree.nodes['Material Output'].inputs['Displacement'].links
            assert all(link.is_muted for link in links), 'displacement link left active'
            print('RERUN OK', before)

            # A second material on the same colour image (other Depth & Tile) leaves this one unchanged
            H.place_camera(cam, shape, 45, 3.0, (0, 0, 0))
            first = C.shot(args.out, f'{tag}_check_first')
            other = H.make_object('other', shape, *low, plane_size)
            other_mat = make_material(f'{tag}_other', files, args.setup, args.scale * 0.5, uv_scale)
            other.data.materials.append(other_mat)
            scene.spom.tile_bool, scene.spom.depth = not tile, scene.spom.depth * 0.5
            generate(ctx, other, other_mat)
            scene.spom.tile_bool, scene.spom.depth = tile, args.scale * (hi - lo)
            other.hide_render = True
            diff = np.abs(C.shot(args.out, f'{tag}_check_after_other') - first).max()
            print(f'OTHER MATERIAL: max diff {diff:.5f}')
            assert diff < 1e-3 or (args.engine == 'cycles' and diff < 0.01), 'another material on the same image changed this one'
            bpy.data.objects.remove(other)

            # Save -> reopen in a fresh Blender (no add-on): same render (maps packed, attributes & drivers kept)
            blend = os.path.join(args.out, f'{tag}_check.blend')
            bpy.ops.wm.save_as_mainfile(filepath=blend, copy=True)
            reopened = os.path.join(args.out, 'frames', f'{tag}_check_reopened.png')
            # (Cycles devices are preferences, not saved in the file: same OptiX setup as pom_harness.setup_scene)
            expr = '\n'.join([
                'import bpy', 's = bpy.context.scene', f's.render.filepath = {reopened!r}',
                'if s.render.engine == "CYCLES":',
                '    p = bpy.context.preferences.addons["cycles"].preferences; p.compute_device_type = "OPTIX"',
                '    p.get_devices(); [setattr(d, "use", d.type == "OPTIX") for d in p.devices]',
                'bpy.ops.render.render(write_still=True)'])
            subprocess.run([bpy.app.binary_path, '-b', '--factory-startup', blend, '--python-expr', expr],
                           check=True, capture_output=True)
            diff = np.abs(H.on_black(H.read_rgba(reopened))[::-1] - first).max()
            print(f'REOPEN ({os.path.getsize(blend) / 2**20:.1f} MB): max diff {diff:.5f}')
            assert diff < 1e-3 or (args.engine == 'cycles' and diff < 0.01), 'render changed after save / reopen'
            checked = True

        if args.steps:
            pom.inputs['Steps'].default_value = args.steps
        if args.raw_height:
            raw = np.clip((values - lo) / (hi - lo), 0, 1)
            module_pom.new_image(f'{mat.name}_pom_height', raw, is_float=True)
            if f'{mat.name}_pom_normal' in bpy.data.images:
                module_pom.new_image(f'{mat.name}_pom_normal', module_pbr_maps.height_normal(
                    raw, depth / module_pom.texture_size(obj, mat.node_tree.nodes.active) * max(raw.shape), tile), False)

        objects = {'pom': obj}
        if args.views != 'none':
            # Ground truth: the scanned file, the operator's mapping, block averaged to the mesh's vertex spacing
            nu, nv = GT_RES[shape]
            k = int(max(1, min(shape_hw[1] * uv_scale[0] // nu, shape_hw[0] * uv_scale[1] // nv)))
            gt_height = module_pbr_maps._downsample((gt_values - lo) / (hi - lo), k, tile)
            gt = H.make_object(f'{shape}_gt', shape, nu, nv, plane_size, gt_height, depth)
            gt_mat = mat.copy()
            gt_pom = gt_mat.node_tree.nodes[module_pom.NODE_NAME]
            gt_pom.inputs['Depth'].default_value = 0.0
            gt_pom.inputs['Normal Strength'].default_value = 0.0
            gt_pom.inputs['Wall Fix'].default_value = 0.0
            gt.data.materials.append(gt_mat)
            gt.data.materials.append(obj.data.materials[1])
            module_pom.bake_surface_attributes(gt.data)
            objects['gt'] = gt
            views = [v for v in H.shape_views(plane_size)[shape] if not args.views or v[0] in args.views.split(',')]
            results += H.render_compare(objects, cam, shape, views, args.out, tag, args.engine)

        if shape == 'plane' and args.check_mute:
            for o in objects.values():
                if o.name in scene.collection.objects:
                    scene.collection.objects.unlink(o)
            scene.collection.objects.link(obj)
            C.look(cam, (0, 0, 0), 60, 1.2)
            muted = C.shot(args.out, f'{tag}_mute_muted')
            output = mat.node_tree.nodes['Material Output']
            for link in output.inputs['Displacement'].links:
                link.is_muted = False
            active = C.shot(args.out, f'{tag}_mute_active')  # positive control: the link left active shows
            for link in list(output.inputs['Displacement'].links):
                mat.node_tree.links.remove(link)
            removed = C.shot(args.out, f'{tag}_mute_removed')
            diff = np.abs(muted - removed).max()
            print(f'MUTE {args.engine}: max |muted - removed| = {diff:.5f}, |active - removed| max '
                  f'{np.abs(active - removed).max():.4f} mean {np.abs(active - removed)[..., :3].mean():.5f}')
            assert diff < 0.01, 'muted displacement link still changes the render'  # (Cycles denoiser: ~1/255)

        if shape == 'plane' and args.wallfix:
            for o in objects.values():
                if o.name in scene.collection.objects:
                    scene.collection.objects.unlink(o)
            scene.collection.objects.link(obj)
            for elevation, dist in ((68, 0.7), (75, 0.6)):
                C.look(cam, (0.1, 0.05, 0), elevation, dist)
                imgs = []
                for wf in (0.0, 1.0):
                    pom.inputs['Wall Fix'].default_value = wf
                    imgs.append(C.shot(args.out, f'wallfix_{tag}_{elevation}_{wf:g}'))
                pom.inputs['Wall Fix'].default_value = 1.0
                h, w = imgs[0].shape[0] // 2, imgs[0].shape[1] // 2
                C.save(args.out, f'wallfix_{tag}_{elevation}', [[C.half(i) for i in imgs], [C.crop(i, h, w) for i in imgs]])
            # Head-on: the tops must not change (a second Wall Fix 0 render gives the noise floor)
            C.look(cam, (0, 0, 0), 0, 1.2)
            top = {}
            for name, wf in (('0', 0.0), ('1', 1.0), ('0b', 0.0)):
                pom.inputs['Wall Fix'].default_value = wf
                top[name] = C.shot(args.out, f'wallfix_{tag}_top_{name}')
            pom.inputs['Wall Fix'].default_value = 1.0
            diff = lambda x, y: np.abs(x[..., :3] - y[..., :3]).max(-1)
            d, floor = diff(top['0'], top['1']), diff(top['0'], top['0b'])
            print(f'WALLFIX_TOP {tag}: mean |WF1-WF0| {d.mean():.5f}, pixels > 2/255: {(d > 2 / 255).mean():.2%} '
                  f'(noise floor: mean {floor.mean():.5f}, > 2/255: {(floor > 2 / 255).mean():.2%})')

        if args.save:
            bpy.ops.wm.save_as_mainfile(filepath=args.save)
            print(f'SAVED {args.save}: {os.path.getsize(args.save) / 2**20:.1f} MB')
        for o in objects.values():
            bpy.data.objects.remove(o)

    if results:
        with open(os.path.join(args.out, f'metrics_{tag}_{args.engine}.txt'), 'a') as f:
            f.write('\n'.join([f'# Blender {bpy.app.version_string} {args.setup}'] + results) + '\n')
    addon_utils.disable(NAME)
    assert not hasattr(bpy.types.Scene, 'spom') and not hasattr(bpy.types, 'SPOM_OT_generate'), 'add-on not unregistered'
    print('MAPS_TEST DONE')


if __name__ == '__main__':
    main()
