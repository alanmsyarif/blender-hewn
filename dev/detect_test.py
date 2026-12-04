"""Map detection cases of the existing-maps mode, on small copies of a Poly Haven set (diff, disp, nor_gl, nor_dx, ao,
arm), operator run headless, one EEVEE frame per case to look at.

BLENDER_USER_SCRIPTS=TMP blender -b --factory-startup --python dev/detect_test.py -- --set SET_DIR --work DIR [--res 1024]

Writes the copies under DIR/<case>/ and the frames as DIR/detect_<case>.png. Cases:
  linked   colour -> Hue/Saturation -> Mix multiply (AO image) -> Base Color, ARM -> Separate Color green -> Roughness,
           height -> Bump -> Normal <- Normal Map <- normal; no file shares the colour's name (links only)
  acg      ambientCG names, only the colour wired: Displacement, NormalDX (converted), Roughness, AmbientOcclusion
  normal   colour + OpenGL normal map only: height integrated from the normal
  mismatch height & normal at half the colour's resolution
  invert   as 'acg' with Invert relief
  lone     a colour image alone (no height, no normal map): clear error, nothing created
"""
import argparse
import os
import sys

import bpy
import numpy as np

DEV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DEV)
sys.path.insert(0, os.path.join(os.path.dirname(DEV), 'tests'))
import maps_test as T  # noqa: E402  (install, node_editor, generate)
import pom_harness as H  # noqa: E402
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402


def write(path, arr):
    """PNG of a C,H,W (3 channels) or H,W float array in [0,1] (16-bit if 'disp' in the name)."""
    img = np.moveaxis(arr[None] if arr.ndim == 2 else arr, 0, -1)
    dtype = np.uint16 if 'disp' in path.lower() or 'height' in path.lower() else np.uint8
    with open(path, 'wb') as f:
        f.write(module_pom._png((np.clip(img, 0, 1) * np.iinfo(dtype).max + 0.5).astype(dtype)))
    return path


def material(name, nodes_spec):
    """Plane with a material built by 'nodes_spec(nt, bsdf, tex)' (tex(path, data) adds an Image Texture). Returns
    the plane, material and colour node (made active)."""
    obj = H.make_object(name, 'plane', 1, 1, (1.5, 1.5))
    mat = bpy.data.materials.new(name)
    obj.data.materials.append(mat)
    nt = mat.node_tree

    def tex(path, data=True):
        node = nt.nodes.new('ShaderNodeTexImage')
        node.image = bpy.data.images.load(path, check_existing=True)
        if data:
            node.image.colorspace_settings.name = 'Non-Color'
        return node
    color = nodes_spec(nt, nt.nodes['Principled BSDF'], tex)
    nt.nodes.active = color
    return obj, mat, color


def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    p = argparse.ArgumentParser()
    p.add_argument('--set', required=True)
    p.add_argument('--work', required=True)
    p.add_argument('--res', type=int, default=1024)
    args = p.parse_args(argv)
    args.set, args.work = os.path.abspath(args.set), os.path.abspath(args.work)
    T.install()

    # Small copies of the set
    files = {role: os.path.join(args.set, name) for role, (name, _) in module_pbr_maps.sibling_maps(
        next(f for f in os.listdir(args.set) if '_diff_' in f), os.listdir(args.set)).items()}
    files['color'] = os.path.join(args.set, next(f for f in os.listdir(args.set) if '_diff_' in f))
    files['normal_dx'] = files['normal'].replace('_nor_gl_', '_nor_dx_')
    src = {}
    for role, path in files.items():
        img = bpy.data.images.load(path)
        img.colorspace_settings.name = 'Non-Color'
        k = img.size[0] // args.res
        arr = module_pom.read_image(img)
        src[role] = np.stack([module_pbr_maps._downsample(c, k, True) for c in arr])
        bpy.data.images.remove(img)
    half = {r: np.stack([module_pbr_maps._downsample(c, 2, True) for c in src[r]]) for r in ('height', 'normal')}

    def folder(case, named):
        d = os.path.join(args.work, case)
        os.makedirs(d, exist_ok=True)
        return {key: write(os.path.join(d, name), arr) for key, (name, arr) in named.items()}

    cases = {
        'linked': folder('linked', {'color': ('linked_col.png', src['color']), 'ao': ('occl_ao.png', src['ao'][0]),
                                    'arm': ('packed_arm.png', src['arm']), 'height': ('hh_height.png', src['height'][0]),
                                    'normal': ('nn_normal.png', src['normal'])}),
        'acg': folder('acg', {'color': ('Rock_1K-PNG_Color.png', src['color']),
                              'height': ('Rock_1K-PNG_Displacement.png', src['height'][0]),
                              'normal': ('Rock_1K-PNG_NormalDX.png', src['normal_dx']),
                              'roughness': ('Rock_1K-PNG_Roughness.png', src['roughness'][0]),
                              'ao': ('Rock_1K-PNG_AmbientOcclusion.png', src['ao'][0])}),
        'normal': folder('normal', {'color': ('rock_diff.png', src['color']), 'normal': ('rock_nor_gl.png', src['normal'])}),
        'mismatch': folder('mismatch', {'color': ('rock_diff.png', src['color']), 'height': ('rock_disp.png', half['height'][0]),
                                        'normal': ('rock_nor_gl.png', half['normal'])}),
        'lone': folder('lone', {'color': ('photo.png', src['color'])}),
    }
    cases['invert'] = cases['acg']

    ctx = T.node_editor()
    sun, cam = H.setup_scene('eevee', (960, 540))
    scene = bpy.context.scene
    scene.spom.light, scene.spom.depth = sun, 0.05
    expect = {
        'linked': {'height': 'Bump node', 'normal': 'linked', 'roughness': 'linked', 'ao': 'multiplied by'},
        'acg': {'height': 'file name', 'normal': 'file name', 'roughness': 'file name', 'ao': 'file name'},
        'normal': {'normal': 'file name'},
        'mismatch': {'height': 'file name', 'normal': 'file name'},
        'lone': {},
    }
    expect['invert'] = expect['acg']
    for case, f in cases.items():
        def spec(nt, bsdf, tex):
            color = tex(f['color'], False)
            if case != 'linked':
                nt.links.new(color.outputs['Color'], bsdf.inputs['Base Color'])
                return color
            hue = nt.nodes.new('ShaderNodeHueSaturation')
            mix = nt.nodes.new('ShaderNodeMix')
            mix.data_type, mix.blend_type = 'RGBA', 'MULTIPLY'
            mix.inputs['Factor'].default_value = 1.0
            nt.links.new(color.outputs['Color'], hue.inputs['Color'])
            by_id = lambda sockets, identifier: next(s for s in sockets if s.identifier == identifier)
            nt.links.new(hue.outputs['Color'], by_id(mix.inputs, 'A_Color'))
            nt.links.new(tex(f['ao']).outputs['Color'], by_id(mix.inputs, 'B_Color'))
            nt.links.new(by_id(mix.outputs, 'Result_Color'), bsdf.inputs['Base Color'])
            sep = nt.nodes.new('ShaderNodeSeparateColor')
            nt.links.new(tex(f['arm']).outputs['Color'], sep.inputs['Color'])
            nt.links.new(sep.outputs['Green'], bsdf.inputs['Roughness'])
            normal_map, bump = nt.nodes.new('ShaderNodeNormalMap'), nt.nodes.new('ShaderNodeBump')
            nt.links.new(tex(f['normal']).outputs['Color'], normal_map.inputs['Color'])
            nt.links.new(normal_map.outputs['Normal'], bump.inputs['Normal'])
            nt.links.new(tex(f['height']).outputs['Color'], bump.inputs['Height'])
            nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
            return color
        obj, mat, color = material(case, spec)
        found, disp, notes = module_pom.find_maps(mat, color)
        got = {role: next(n for n in notes if n.startswith(role + ' =')) for role in found}
        print(f'FOUND {case}:', got)
        assert set(found) == set(expect[case]), (case, set(found))
        for role, how in expect[case].items():
            assert how in got[role], (case, role, got[role])
        if case == 'linked':
            assert found['roughness'][1] == 1 and found['ao'][0] != found['roughness'][0]  # own AO wins over the ARM's
            assert any('bypassed' in n for n in notes), notes
        scene.spom.invert_bool = case == 'invert'
        scene.spom.normal_enum = 'AUTO'
        bpy.context.view_layer.objects.active = obj
        ctx['area'].spaces.active.node_tree = mat.node_tree
        if case == 'lone':
            images = len(bpy.data.images)
            with bpy.context.temp_override(**ctx, material=mat):
                try:
                    bpy.ops.spom.generate()
                    raise AssertionError('a colour image alone must fail')
                except RuntimeError as err:
                    print('LONE', str(err).splitlines()[0][:160])
                    assert 'needs a height (displacement) map or a normal map' in str(err)
            assert module_pom.find_node(mat.node_tree) is None and len(bpy.data.images) == images
            bpy.data.objects.remove(obj)
            continue
        T.generate(ctx, obj, mat)
        pom = mat.node_tree.nodes[module_pom.NODE_NAME]
        bsdf = mat.node_tree.nodes['Principled BSDF']
        rough_from = module_pom.upstream(bsdf.inputs['Roughness'])
        assert (rough_from is not None and rough_from.node == pom) == ('roughness' in found), case
        assert module_pom.upstream(bsdf.inputs['Base Color']).node == pom
        group_images = {n.image.name for n in pom.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image}
        print(f'GROUP {case}:', sorted(group_images))
        if case in ('acg', 'invert'):
            assert f'{mat.name}_pom_normal' in group_images, 'DirectX normal converted'
            n = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_normal'])
            g = src['normal'][1]
            flip = 1 - g if case == 'invert' else g
            assert np.abs(n[1] - flip).max() < 1.5 / 255, 'green back to OpenGL (and inverted)'
        if case == 'invert':
            h = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)
            ref = module_pbr_maps.height_from_file(src['height'][0], False)[0]
            assert np.corrcoef(h.ravel(), ref.ravel())[0, 1] < -0.99, 'inverted height'
        H.place_camera(cam, 'plane', 50, 1.6, (0, 0, 0))
        H.render(os.path.join(args.work, f'detect_{case}.png'))
        bpy.data.objects.remove(obj)
    print('DETECT_TEST PASSED')


if __name__ == '__main__':
    main()
