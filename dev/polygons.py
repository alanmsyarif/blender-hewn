"""Polygon comparison figure: the same relief as Silhouette POM on a light mesh, as true displacement on that
same light mesh, and as true displacement on a dense mesh. Shaded renders over wireframes of the actual meshes.

blender -b --factory-startup --python dev/polygons.py -- --set DIR --out OUT_DIR
    [--depth 0.07] [--tiles 2x1] [--res 900] [--samples 64] [--dense 1024x512] [--elev 12] [--dist 3.3]
    [--hdri FILE.hdr [--sun-azimuth -140] [--strength 1.0]]

--hdri: lights the scene with the HDRI alone (plain backdrop for the camera). Its sun is found as the brightest
pixel and turned to --sun-azimuth (degrees, direction towards the sun in the XY plane; the camera is on -Y); the
sun lamp, at zero energy, only feeds that direction to the material's self-shadow.

DIR: a Poly Haven texture set (dev/fetch_polyhaven.py): *_diff_*, *_disp_*, *_nor_gl_*, *_ao_*, *_rough_*.
Writes OUT_DIR/polygons_<set>.png (POM | displaced light mesh | displaced dense mesh, wireframes below) and
prints 'POLYGONS' lines with triangle counts and render times.
"""
import argparse
import glob
import math
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare as C  # noqa: E402  (puts tests/ and the add-on modules on sys.path)
import pom_harness as H  # noqa: E402
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402
import utils  # noqa: E402

LIGHT = (64, 32)  # UV sphere segments x rings of the mesh the POM material sits on


def load(folder, role, data=True):
    path, = glob.glob(os.path.join(os.path.abspath(folder), f'*_{role}_*'))
    img = bpy.data.images.load(path)
    if data:
        img.colorspace_settings.name = 'Non-Color'
    return img


def wire_material():
    """Dark surface with its mesh edges drawn one pixel wide."""
    mat = bpy.data.materials.new('wire')
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    wire = nodes.new('ShaderNodeWireframe')
    wire.use_pixel_size = True
    wire.inputs['Size'].default_value = 1.0
    bsdf = nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (0.05, 0.055, 0.06, 1)
    bsdf.inputs['Emission Color'].default_value = (1, 1, 1, 1)
    links.new(wire.outputs['Fac'], bsdf.inputs['Emission Strength'])
    return mat


def hdri_world(path, strength, azimuth, backdrop):
    """World lit by an equirectangular HDRI rotated so its brightest pixel sits at 'azimuth' (radians), 'backdrop'
    colour for camera rays. Returns the direction towards that brightest pixel."""
    img = bpy.data.images.load(os.path.abspath(path))
    px = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(px)
    lum = px.reshape(img.size[1], img.size[0], 4)[..., :3].sum(-1)
    row, col = np.unravel_index(lum.argmax(), lum.shape)  # bottom row first
    lon, lat = (0.5 - (col + 0.5) / img.size[0]) * 2 * math.pi, ((row + 0.5) / img.size[1] - 0.5) * math.pi
    world = bpy.context.scene.world
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()
    mapping = nodes.new('ShaderNodeMapping')
    mapping.inputs['Rotation'].default_value = (0, 0, lon - azimuth)
    env = nodes.new('ShaderNodeTexEnvironment')
    env.image = img
    light, plain = nodes.new('ShaderNodeBackground'), nodes.new('ShaderNodeBackground')
    light.inputs['Strength'].default_value = strength
    plain.inputs['Color'].default_value = (*backdrop, 1)
    mix, output = nodes.new('ShaderNodeMixShader'), nodes.new('ShaderNodeOutputWorld')
    links.new(nodes.new('ShaderNodeTexCoord').outputs['Generated'], mapping.inputs['Vector'])
    links.new(mapping.outputs['Vector'], env.inputs['Vector'])
    links.new(env.outputs['Color'], light.inputs['Color'])
    links.new(nodes.new('ShaderNodeLightPath').outputs['Is Camera Ray'], mix.inputs['Fac'])
    links.new(light.outputs['Background'], mix.inputs[1])
    links.new(plain.outputs['Background'], mix.inputs[2])
    links.new(mix.outputs['Shader'], output.inputs['Surface'])
    return (math.cos(lat) * math.cos(azimuth), math.cos(lat) * math.sin(azimuth), math.sin(lat))


def triangles(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--depth', type=float, default=0.07)
    p.add_argument('--tiles', default='2x1', help='texture repeats around x along the sphere')
    p.add_argument('--hdri')
    p.add_argument('--sun-azimuth', type=float, default=-140)
    p.add_argument('--strength', type=float, default=1.0)
    p.add_argument('--res', type=int, default=900)
    p.add_argument('--samples', type=int, default=64)
    p.add_argument('--dense', default='1024x512')
    p.add_argument('--elev', type=float, default=12)
    p.add_argument('--dist', type=float, default=3.3)
    args = p.parse_args(argv)
    args.out = os.path.abspath(args.out)
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    name = os.path.basename(os.path.normpath(args.set))
    sun, cam = H.setup_scene('eevee', (args.res, args.res))
    scene = bpy.context.scene
    scene.eevee.taa_render_samples = args.samples
    scene.render.film_transparent = False
    scene.world.color = (0.25, 0.27, 0.3)
    sun.data.energy = 4.0
    if args.hdri:
        H.aim_light(sun, hdri_world(args.hdri, args.strength, math.radians(args.sun_azimuth), (0.25, 0.27, 0.3)))
        sun.data.energy = 0.0
        scene.view_settings.view_transform = 'AgX'
    H.SHAPES['sphere'] = (True, True, tuple(float(v) for v in args.tiles.split('x')), True)
    H.place_camera(cam, 'sphere', args.elev, args.dist, (0, 0, 0))

    # Maps from the set, as the operator builds them from an existing height
    uv_scale, tile = H.SHAPES['sphere'][2], H.SHAPES['sphere'][3]
    color_img = load(args.set, 'diff', data=False)
    to_np = lambda role: utils.image_to_array(load(args.set, role)).astype(np.float32)
    height = module_pbr_maps.height_from_file(to_np('disp')[0], tile)[0]
    depth_fraction = args.depth * uv_scale[0] / (2 * math.pi)  # the unit sphere's equator shows the image uv_scale[0] times
    maps = module_pbr_maps.maps_from_height(utils.image_to_array(color_img), height, depth_fraction, tile,
                                            normal=False, ao=False)
    maps.update(normal=to_np('nor_gl')[:3], ao=to_np('ao')[0], roughness=to_np('rough')[0])

    pom = H.make_object('pom', 'sphere', *LIGHT, None)
    mat, color_node = H.make_material('pom', color_img)
    pom.data.materials.append(mat)
    mapping = mat.node_tree.nodes.new('ShaderNodeMapping')
    mapping.inputs['Scale'].default_value = (*uv_scale, 1.0)
    mat.node_tree.links.new(mat.node_tree.nodes.new('ShaderNodeTexCoord').outputs['UV'], mapping.inputs['Vector'])
    mat.node_tree.links.new(mapping.outputs['Vector'], color_node.inputs['Vector'])
    module_pom.generate(pom, mat, color_node, maps, args.depth, 'MEDIUM', tile, sun)

    # True displacement: same maps and shading, relief in the geometry instead (as tests/pom_harness.py)
    flat_mat = mat.copy()
    node = flat_mat.node_tree.nodes[module_pom.NODE_NAME]
    for socket in ('Depth', 'Normal Strength', 'Wall Fix'):
        node.inputs[socket].default_value = 0.0
    objects = [pom]
    for label, (nu, nv) in (('light', LIGHT), ('dense', tuple(int(v) for v in args.dense.split('x')))):
        obj = H.make_object(f'displaced_{label}', 'sphere', nu, nv, None, height, args.depth)
        obj.data.materials.append(flat_mat)
        module_pom.bake_surface_attributes(obj.data)
        objects.append(obj)

    wire = wire_material()
    shaded, wires = [], []
    for obj in objects:
        for other in objects:
            other.hide_render = other is not obj
        C.shot(args.out, f'polygons_{name}_{obj.name}_warmup')  # shader compile and texture upload
        seconds = H.render(os.path.join(args.out, 'frames', f'polygons_{name}_{obj.name}.png'))
        shaded.append(C.shot(args.out, f'polygons_{name}_{obj.name}'))
        material = obj.data.materials[0]
        obj.data.materials[0] = wire
        wires.append(C.shot(args.out, f'polygons_{name}_{obj.name}_wire'))
        obj.data.materials[0] = material
        print(f'POLYGONS {name} {obj.name}: {triangles(obj)} triangles, {seconds:.2f} s '
              f'({args.res}x{args.res}, {args.samples} samples, EEVEE, Blender {bpy.app.version_string})')
    C.save(args.out, f'polygons_{name}', [shaded, wires])


if __name__ == '__main__':
    main()
