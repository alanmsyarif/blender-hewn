"""Hero shots of the stone post (Hewn explainer): plain parallax, Hewn and true displacement of the SAME post,
photographed by one locked camera on a beach, lit by the CC0 HDRI Spiaggia di Mondello.

    python explainer/scene_post.py --shot hero --version hewn --res 1920x1080 --samples 256 --out OUT.exr
    (a Python with the 'bpy' module, e.g. pip install bpy==5.3.1; Cycles on the CPU)

Shots (cameras, all with the same world, light, ground, seed and colour management) :
  hero      the locked-camera triptych : one post in the centre slot, three versions (--version plain|hewn|gt)
  wide      three posts side by side in one frame (--slots plain,hewn,gt = version of the left, centre, right post)
  vertical  1080 x 1920, the limb of the Hewn post against the sky (YouTube Short)
Modes (--mode) : beauty (lit, with the world and the ground), alpha (the post alone, film transparent : silhouette
metrics, as tests/pom_harness.py compare() reads them).

The three versions (see the brief in the repo's explainer notes) :
  hewn   the add-on's own path : module_pom.find_maps -> hewn_addon.existing_maps -> module_pom.generate
  plain  the same object with the 'pom_II' attribute removed from its mesh (tests/pom_harness.py --flat) : this
         add-on's shader with the curvature term removed, i.e. standard parallax occlusion mapping
  gt     ground truth : a dense mesh pushed inward along the normal by (1 - h) x depth, h = bilinear sample of the
         generated '<material>_pom_height' image, with the same material at Depth 0 (as tests/pom_harness.py)
Nothing downstream of the post differs between versions : the ground, the pebbles, the world, the camera, the seed.
"""
import argparse
import importlib.util
import json
import math
import os
import sys
import time
import types

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
WORK = os.path.join(REPO, 'work')

# ------------------------------------------------------------------------
#    Scene constants
# ------------------------------------------------------------------------

HDRI = os.path.join(WORK, 'hdri', 'spiaggia_di_mondello_4k.hdr')
STONE_SET = os.path.join(WORK, 'ph', 'rustic_stone_wall_02')
TILE = 1.5              # m, the scan is 1.5 x 1.5 m (Poly Haven)
DEPTH = 0.054           # m, relief
RADIUS = 0.24           # m, post radius at the foot (0.48 m across)
Z_BOT, Z_TOP = -0.30, 2.05   # post extent, ground at z = 0 (the foot is buried, the top is out of every frame)
TAPER, LEAN = 0.035, 0.8     # radius shrinks by 3.5 % over the height, axis leans 0.8 deg
HDRI_VIEW_U = 0.226     # HDRI longitude (0..1) seen at the centre of the frame when the camera looks along +Y

# Slots (x, y of the post's foot, texture shift du in turns / dv in tiles, phase of the radial wobble, lean in deg
# towards +x / +y) : the three posts of a wide frame share one shape, they differ by which stones face the camera
SLOTS = {
    'L': dict(x=-1.15, y=0.0, du=0.37, dv=0.21, phase=1.7, lean=(-0.35, 0.10)),
    'C': dict(x=0.0, y=0.0, du=0.0, dv=0.0, phase=0.0, lean=(0.60, -0.15)),
    'R': dict(x=1.15, y=0.0, du=0.71, dv=0.58, phase=3.9, lean=(0.15, 0.25)),
}

# Cameras : location, lens (mm), horizon (fraction of the frame height above its bottom edge : the camera is level,
# so verticals stay vertical, and the horizon is placed with the lens shift), res, f-stop
CAMERAS = {
    'hero': dict(loc=(0.0, -2.9, 0.36), lens=50.0, horizon=0.40, res=(1920, 1080), fstop=11.0, sensor_fit='AUTO'),
    'wide': dict(loc=(0.0, -3.9, 0.45), lens=35.0, horizon=0.42, res=(1920, 1080), fstop=11.0, sensor_fit='AUTO'),
    'vertical': dict(loc=(0.0, -2.3, 0.45), lens=50.0, horizon=0.40, res=(1080, 1920), fstop=11.0,
                     sensor_fit='VERTICAL'),
}


def log(*a):
    print('[scene_post]', *a, flush=True)


# ------------------------------------------------------------------------
#    The add-on as a package (as explainer/check_port.py)
# ------------------------------------------------------------------------


def load_addon():
    if 'hewn_addon' not in sys.modules:
        spec = importlib.util.spec_from_file_location('hewn_addon', os.path.join(REPO, '__init__.py'),
                                                      submodule_search_locations=[REPO])
        addon = importlib.util.module_from_spec(spec)
        sys.modules['hewn_addon'] = addon
        spec.loader.exec_module(addon)
    from hewn_addon import module_pom, utils  # noqa: E402
    return sys.modules['hewn_addon'], module_pom, utils


# ------------------------------------------------------------------------
#    World : the HDRI, rotated so that the camera looks at HDRI_VIEW_U
# ------------------------------------------------------------------------


def hdri_array(path=HDRI):
    import OpenImageIO as oiio
    inp = oiio.ImageInput.open(path)
    spec = inp.spec()
    data = inp.read_image(0, 0, 0, 3, 'float').reshape(spec.height, spec.width, 3)
    inp.close()
    return data


def hdri_sun(data):
    """Centre of the HDRI's sun (u, v) : centroid of the pixels above half the maximum."""
    lum = data @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    ys, xs = np.nonzero(lum > 0.5 * lum.max())
    w = lum[ys, xs]
    h, wid = lum.shape
    return float(((xs + 0.5) / wid * w).sum() / w.sum()), float(((ys + 0.5) / h * w).sum() / w.sum())


def hdri_photometry(data, view_u, cam_height, h_cap, d0=6.0, d1=40.0, half_u=0.06):
    """Mean radiance (linear RGB) of the real beach seen between d0 and d1 metres ahead (ground projected from the
    capture height h_cap, longitudes view_u +- half_u), and the irradiance E (RGB) of a horizontal plane (sun + sky).
    A diffuse plane of albedo a then reads a E / pi : a = pi L / E matches the HDRI's own sand (the sun is warm, the
    sky blue : per channel)."""
    h, w, _ = data.shape
    el = (0.5 - (np.arange(h) + 0.5) / h) * np.pi
    az = (np.arange(w) + 0.5) / w
    d_omega = (np.pi / h) * (2 * np.pi / w) * np.cos(el)[:, None]
    up = (el > 0)[:, None]
    E = (data * (np.maximum(np.sin(el), 0)[:, None] * d_omega * up)[..., None]).reshape(-1, 3).sum(0)  # per channel
    rows = (np.arctan(h_cap / d1) <= -el) & (-el <= np.arctan(h_cap / d0))
    cols = (np.abs(az - view_u) <= half_u)
    sel = data[rows][:, cols].reshape(-1, 3)
    return sel.mean(0), E


def make_world(view_u=HDRI_VIEW_U, cam_height=0.45, h_cap=1.6, strength=1.0, project=True):
    """HDRI world whose Mapping rotation puts longitude 'view_u' straight ahead (+Y). Camera rays below the horizon
    see the HDRI's beach projected on the ground plane (as seen from the capture height h_cap above the camera's
    position), so a camera at cam_height sees the real beach and the sea in true perspective; all other rays see
    the HDRI as it is (lighting is unchanged). Returns the unit vector towards the sun in world coordinates.
    (Cycles : u = 0.5 - atan2(y, x) / 2 pi of the rotated direction, checked with a shadow test.)"""
    scene = bpy.context.scene
    world = bpy.data.worlds.new('World')
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    img = bpy.data.images.load(HDRI)
    rot = math.radians((0.5 - view_u) * 360.0 - 90.0)

    def new(kind, **kw):
        n = nt.nodes.new(kind)
        for k, v in kw.items():
            setattr(n, k, v)
        return n

    def link(a, b):
        nt.links.new(a, b)

    def env_branch(vec_socket):
        mapping = new('ShaderNodeMapping')
        mapping.inputs['Rotation'].default_value = (0.0, 0.0, rot)
        link(vec_socket, mapping.inputs['Vector'])
        env = new('ShaderNodeTexEnvironment', image=img, interpolation='Linear')
        link(mapping.outputs['Vector'], env.inputs['Vector'])
        bg = new('ShaderNodeBackground')
        bg.inputs['Strength'].default_value = strength
        link(env.outputs['Color'], bg.inputs['Color'])
        return bg.outputs['Background']

    d = new('ShaderNodeTexCoord').outputs['Generated']
    light_out = env_branch(d)
    if project:
        sep = new('ShaderNodeSeparateXYZ')
        link(d, sep.inputs['Vector'])
        neg = new('ShaderNodeMath', operation='MULTIPLY')
        link(sep.outputs['Z'], neg.inputs[0])
        neg.inputs[1].default_value = -1.0
        den = new('ShaderNodeMath', operation='MAXIMUM')
        link(neg.outputs[0], den.inputs[0])
        den.inputs[1].default_value = 1e-4
        t = new('ShaderNodeMath', operation='DIVIDE')
        t.inputs[0].default_value = cam_height
        link(den.outputs[0], t.inputs[1])
        gx = new('ShaderNodeMath', operation='MULTIPLY')
        link(sep.outputs['X'], gx.inputs[0])
        link(t.outputs[0], gx.inputs[1])
        gy = new('ShaderNodeMath', operation='MULTIPLY')
        link(sep.outputs['Y'], gy.inputs[0])
        link(t.outputs[0], gy.inputs[1])
        comb = new('ShaderNodeCombineXYZ')
        link(gx.outputs[0], comb.inputs['X'])
        link(gy.outputs[0], comb.inputs['Y'])
        comb.inputs['Z'].default_value = -h_cap
        norm = new('ShaderNodeVectorMath', operation='NORMALIZE')
        link(comb.outputs[0], norm.inputs[0])
        below = new('ShaderNodeMath', operation='LESS_THAN')
        link(sep.outputs['Z'], below.inputs[0])
        below.inputs[1].default_value = 0.0
        inv = new('ShaderNodeMath', operation='SUBTRACT')
        inv.inputs[0].default_value = 1.0
        link(below.outputs[0], inv.inputs[1])
        a = new('ShaderNodeVectorMath', operation='SCALE')
        link(d, a.inputs[0])
        link(inv.outputs[0], a.inputs['Scale'])
        b = new('ShaderNodeVectorMath', operation='SCALE')
        link(norm.outputs[0], b.inputs[0])
        link(below.outputs[0], b.inputs['Scale'])
        add = new('ShaderNodeVectorMath', operation='ADD')
        link(a.outputs[0], add.inputs[0])
        link(b.outputs[0], add.inputs[1])
        cam_out = env_branch(add.outputs[0])
    else:
        cam_out = light_out
    path = new('ShaderNodeLightPath')
    mix = new('ShaderNodeMixShader')
    link(path.outputs['Is Camera Ray'], mix.inputs['Fac'])
    link(light_out, mix.inputs[1])
    link(cam_out, mix.inputs[2])
    out = new('ShaderNodeOutputWorld')
    link(mix.outputs['Shader'], out.inputs['Surface'])
    # The sun is a few HDRI pixels of 10^4..10^5 : a fine importance map keeps its shadows noise free
    world.cycles.sampling_method = 'MANUAL'
    world.cycles.sample_map_resolution = 4096
    data = hdri_array()
    u_s, v_s = hdri_sun(data)
    az_hdri = (0.5 - u_s) * 2 * math.pi
    el = (0.5 - v_s) * math.pi
    az_world = az_hdri - rot
    sun = Vector((math.cos(az_world) * math.cos(el), math.sin(az_world) * math.cos(el), math.sin(el)))
    log(f'HDRI sun u {u_s:.4f} v {v_s:.4f}: elevation {math.degrees(el):.2f} deg, world azimuth '
        f'{math.degrees(az_world):.1f} deg (camera looks at 90)')
    return sun


# ------------------------------------------------------------------------
#    Camera
# ------------------------------------------------------------------------


def make_camera(shot, focus_point=None, dof=True):
    scene = bpy.context.scene
    c = CAMERAS[shot]
    cam_data = bpy.data.cameras.new('Camera')
    cam = bpy.data.objects.new('Camera', cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam_data.lens = c['lens']
    cam_data.sensor_fit = c['sensor_fit']
    cam_data.sensor_width = 36.0
    cam_data.sensor_height = 36.0 if c['sensor_fit'] == 'VERTICAL' else 24.0
    w, h = c['res']
    cam_data.shift_y = (0.5 - c['horizon']) * (1.0 if c['sensor_fit'] == 'VERTICAL' else h / w)
    cam_data.clip_start, cam_data.clip_end = 0.05, 20000.0
    cam.location = Vector(c['loc'])
    cam.rotation_euler = (math.pi / 2, 0.0, 0.0)  # looks along +Y, level (verticals stay vertical)
    scene.render.resolution_x, scene.render.resolution_y = c['res']
    scene.render.resolution_percentage = 100
    bpy.context.view_layer.update()
    if dof and focus_point is not None:
        cam_data.dof.use_dof = True
        cam_data.dof.focus_distance = (cam.matrix_world.translation - Vector(focus_point)).length
        cam_data.dof.aperture_fstop = c['fstop']
    else:
        cam_data.dof.use_dof = False
    return cam


def camera_json(cam, path, extra=None):
    scene = bpy.context.scene
    d = cam.data
    bpy.context.view_layer.update()
    out = {
        'matrix_world': [list(map(float, row)) for row in cam.matrix_world],
        'location': list(map(float, cam.matrix_world.translation)),
        'lens_mm': d.lens, 'sensor_width_mm': d.sensor_width, 'sensor_height_mm': d.sensor_height,
        'sensor_fit': d.sensor_fit, 'shift_x': d.shift_x, 'shift_y': d.shift_y,
        'clip_start': d.clip_start, 'clip_end': d.clip_end,
        'resolution': [scene.render.resolution_x, scene.render.resolution_y],
        'resolution_percentage': scene.render.resolution_percentage,
        'projection': 'perspective', 'convention': 'Blender, Z up, camera looks along its local -Z, +Y up',
        'dof': {'use_dof': d.dof.use_dof, 'focus_distance_m': d.dof.focus_distance, 'fstop': d.dof.aperture_fstop},
    }
    if extra:
        out.update(extra)
    with open(path, 'w') as f:
        json.dump(out, f, indent=1)
    return out


# ------------------------------------------------------------------------
#    The post : a smooth analytic surface (hand-built, not a perfect cylinder) ...
# ------------------------------------------------------------------------

L_POST = Z_TOP - Z_BOT
TEXEL_M = 1.508          # m per texture tile along u (the post's circumference) and v (square texels)
# Radial wobble (relative amplitude, harmonics around the post, phase, change with height per m) : low frequencies,
# a few mm to 1 cm, like a post laid up by hand. Harmonics are whole numbers so the surface closes on itself
WOBBLE = ((0.020, 2, 0.9, 1.1), (0.012, 3, 2.3, -2.3), (0.008, 5, 0.4, 3.1), (0.004, 8, 1.9, -5.3))


def surface(slot, theta, z):
    """The post's smooth surface (without relief), analytically : position P, outward unit normal N, and the
    derivatives Pth = dP/dtheta, Pz = dP/dz, all (..., 3). theta in rad about the (leaning) axis, z in m."""
    sl = SLOTS[slot]
    theta, z = np.broadcast_arrays(np.asarray(theta, np.float64), np.asarray(z, np.float64))
    t = (z - Z_BOT) / L_POST
    r0 = RADIUS * (1.0 - TAPER * t)
    dr0 = -RADIUS * TAPER / L_POST
    w, dw_t, dw_z = np.zeros_like(theta), np.zeros_like(theta), np.zeros_like(theta)
    for amp, k, p0, c in WOBBLE:
        arg = k * theta + p0 + 0.37 * k * sl['phase'] + c * z
        w += amp * np.sin(arg)
        dw_t += amp * k * np.cos(arg)
        dw_z += amp * c * np.cos(arg)
    r = r0 * (1.0 + w)
    r_t = r0 * dw_t
    r_z = dr0 * (1.0 + w) + r0 * dw_z
    lx, ly = (math.tan(math.radians(a)) for a in sl['lean'])
    c, s = np.cos(theta), np.sin(theta)
    P = np.stack([sl['x'] + lx * z + r * c, sl['y'] + ly * z + r * s, z], -1)
    Pth = np.stack([r_t * c - r * s, r_t * s + r * c, np.zeros_like(r)], -1)
    Pz = np.stack([lx + r_z * c, ly + r_z * s, np.ones_like(r)], -1)
    N = np.cross(Pth, Pz)
    N /= np.linalg.norm(N, axis=-1, keepdims=True)
    return P, N, Pth, Pz


def spacing_nodes(start, stop, zones, grow=0.05):
    """Increasing nodes from 'start' to 'stop' (both included) whose spacing is that of the finest of the 'zones'
    [(lo, hi, step), ...] at the node, widening by 'grow' (spacing per distance) away from them : a fine mesh where
    the camera looks, graded to a coarse one elsewhere. Stretched very slightly so the last node is 'stop'."""
    lo, hi, st = (np.array(v, np.float64) for v in zip(*zones))
    xs = [start]
    while xs[-1] < stop - 1e-12:
        x = xs[-1]
        dist = np.maximum(np.maximum(lo - x, x - hi), 0.0)
        xs.append(x + float(np.min(st + grow * dist)))
    xs = np.array(xs)
    return start + (xs - start) * (stop - start) / (xs[-1] - start)


def grid_mesh(name, P, uv_u, uv_v, normals=None):
    """Open tube mesh from a node grid. P (nz, nth, 3) positions (periodic in theta : the last column connects to the
    first), uv_u (nth + 1,) and uv_v (nz,) texture coordinates (u unwrapped, one more node than P : the seam).
    Smooth shaded, outward normals. Built with array writes (millions of faces)."""
    nz, nth = P.shape[:2]
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(nz * nth)
    mesh.vertices.foreach_set('co', P.reshape(-1).astype(np.float32))
    nf = (nz - 1) * nth
    it = np.arange(nth)
    iz = np.arange(nz - 1)
    v00 = (iz[:, None] * nth + it[None, :])
    v01 = (iz[:, None] * nth + (it[None, :] + 1) % nth)
    v11 = ((iz[:, None] + 1) * nth + (it[None, :] + 1) % nth)
    v10 = ((iz[:, None] + 1) * nth + it[None, :])
    loops = np.stack([v00, v01, v11, v10], -1).reshape(-1).astype(np.int32)
    mesh.loops.add(4 * nf)
    mesh.loops.foreach_set('vertex_index', loops)
    mesh.polygons.add(nf)
    mesh.polygons.foreach_set('loop_start', (np.arange(nf, dtype=np.int32) * 4))
    mesh.polygons.foreach_set('use_smooth', np.ones(nf, np.bool_))
    mesh.update(calc_edges=True)
    uv = np.empty((nz - 1, nth, 4, 2), np.float32)
    uv[..., 0, 0], uv[..., 0, 1] = uv_u[None, :-1], uv_v[:-1, None]
    uv[..., 1, 0], uv[..., 1, 1] = uv_u[None, 1:], uv_v[:-1, None]
    uv[..., 2, 0], uv[..., 2, 1] = uv_u[None, 1:], uv_v[1:, None]
    uv[..., 3, 0], uv[..., 3, 1] = uv_u[None, :-1], uv_v[1:, None]
    layer = mesh.uv_layers.new(name='UVMap')
    layer.data.foreach_set('uv', uv.reshape(-1))
    mesh.uv_layers.active = layer
    layer.active_render = True
    return mesh, loops


def post_nodes(coarse=True, fine=None):
    """theta (n + 1,) unwrapped, the last one closing the circle (theta[-1] = theta[0] + 2 pi : the seam's UV), and
    z (nz,). coarse : the Hewn / plain mesh, 256 x 160 quads. Else the dense mesh of the true-displacement version
    : 'fine' = dict(theta=(lo deg, hi deg), z=(lo, hi), step_mm=) is meshed at that step, graded to a coarse mesh
    elsewhere (what the camera does not see only has to cast shadows and bounce light)."""
    if coarse:
        return (-math.pi + 2 * math.pi * np.arange(257) / 256), np.linspace(Z_BOT, Z_TOP, 161)
    step = fine['step_mm'] * 1e-3
    a0, a1 = (math.radians(a) for a in fine['theta'])
    th = spacing_nodes(a1, a1 + 2 * math.pi, [(a0, a1, step / RADIUS), (a0 + 2 * math.pi, a1 + 2 * math.pi, step / RADIUS)],
                       grow=0.06)
    return th, spacing_nodes(Z_BOT, Z_TOP, [(fine['z'][0], fine['z'][1], step)], grow=0.06)


def sample_height(height, u, v, tile=True):
    """Bilinear sample of a top-row-first array at UV, like Blender (texel centres at (i + .5) / W) : the harness'
    tests/pom_harness.sample, which the true-displacement ground truth of the paper uses."""
    h, w = height.shape
    x, y = u * w - 0.5, (1 - v) * h - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = (x - x0).astype(np.float32), (y - y0).astype(np.float32)

    def at(yy, xx):
        return height[yy % h, xx % w] if tile else height[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)]
    return (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + \
           (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy


# ------------------------------------------------------------------------
#    ... in its three versions
# ------------------------------------------------------------------------


def stone_material():
    """The typical setup the add-on's panel starts from : the scan's colour image on a Principled BSDF, UVs from the
    mesh (1 UV unit = one 1.508 m tile of the 1.5 m scan, so stones keep their real size)."""
    name = os.path.basename(os.path.normpath(STONE_SET))
    img = bpy.data.images.load(os.path.join(STONE_SET, f'{name}_diff_4k.jpg'))
    mat = bpy.data.materials.new('stone_post')
    mat.use_nodes = True
    nt = mat.node_tree
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = img
    nt.links.new(nt.nodes.new('ShaderNodeTexCoord').outputs['UV'], tex.inputs['Vector'])
    nt.links.new(tex.outputs['Color'], nt.nodes['Principled BSDF'].inputs['Base Color'])
    return mat, tex


def coarse_post(slot, name):
    """The Hewn / plain mesh of a slot : 256 x 160 quads of the analytic surface (corner attributes not yet baked)."""
    sl = SLOTS[slot]
    th, z = post_nodes(True)
    P, _, _, _ = surface(slot, th[:-1][None, :], z[:, None])
    mesh, _ = grid_mesh(name, P, th / (2 * math.pi) + sl['du'], (z - Z_BOT) / TEXEL_M + sl['dv'])
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def generate_hewn(obj, mat, color_node, sun, relief_shadows, steps):
    """The Generate button's path (operator _generate) with the panel's settings as a plain namespace : find the maps
    next to the colour image, derive the missing ones, build the node group, bake the corner attributes."""
    addon, module_pom, utils = load_addon()
    props = types.SimpleNamespace(depth=DEPTH, quality_enum='HIGH', tile_bool=True, invert_bool=False,
                                  normal_enum='AUTO', light=sun, relief_shadows_bool=relief_shadows)
    bpy.context.view_layer.objects.active = obj
    found, disp, notes = module_pom.find_maps(mat, color_node)
    color_pixels = utils.image_to_array(color_node.image)
    size = module_pom.texture_size(obj, color_node)
    maps, depth = addon.existing_maps(mat, color_pixels, size, found, disp, notes, props)
    pom = module_pom.generate(obj, mat, color_node, maps, depth=depth, quality='HIGH', tile=True, light=sun,
                              relief_shadows=relief_shadows)
    pom.inputs['Steps'].default_value = steps  # Cycles marches at most 64 steps (5.3)
    log('Hewn maps :', '; '.join(notes), f'| depth {depth} | texture size {size:.4f} m')
    return pom, depth


def gt_material(mat, ao_off=True):
    """Copy of a Hewn material that shades a truly displaced mesh : Depth 0, no normal map, no Wall Fix (dev/
    contact_test.gt_material), and no baked AO, the geometry makes its own (dev/paper_figures.fig_post)."""
    _, module_pom, _ = load_addon()
    g = mat.copy()
    g.name = 'stone_post_gt'
    pom = g.node_tree.nodes[module_pom.NODE_NAME]
    pom.inputs['Depth'].default_value = 0.0
    pom.inputs['Normal Strength'].default_value = 0.0
    pom.inputs['Wall Fix'].default_value = 0.0
    if ao_off:
        pom.inputs['AO Strength'].default_value = 0.0
    anim = g.node_tree.animation_data
    for fc in list(anim.drivers if anim else []):
        if 'Depth' in fc.data_path:
            anim.drivers.remove(fc)
    g.use_transparent_shadow = False
    return g


def dense_post(slot, name, height, depth, gt_mat, fine):
    """True displacement : the same smooth surface, meshed densely where the camera looks, every node pushed inward
    along the surface normal by (1 - h) x depth, h = the generated height image sampled bilinearly at the node's UV.
    The corner attributes the Hewn group reads are the surface's own derivatives (analytic : the add-on's
    bake_surface_attributes needs minutes and gigabytes for this many corners); pom_II stays 0, as Depth is 0."""
    sl = SLOTS[slot]
    th, z = post_nodes(False, fine)
    u = th / (2 * math.pi) + sl['du']
    v = (z - Z_BOT) / TEXEL_M + sl['dv']
    P, N, Pth, Pz = surface(slot, th[:-1][None, :], z[:, None])
    h = sample_height(height, np.broadcast_to(u[:-1][None, :], P.shape[:2]), np.broadcast_to(v[:, None], P.shape[:2]))
    P -= N * ((1.0 - h) * depth)[..., None]
    mesh, loops = grid_mesh(name, P, u, v)
    nz, nth = P.shape[:2]
    for key, vec in (('pom_dPdu', Pth * (2 * math.pi)), ('pom_dPdv', Pz * TEXEL_M), ('pom_II', None)):
        attr = mesh.attributes.new(key, 'FLOAT_VECTOR', 'CORNER')
        val = np.zeros(len(loops) * 3, np.float32) if vec is None else \
            vec.reshape(-1, 3)[loops].astype(np.float32).reshape(-1)
        attr.data.foreach_set('vector', val)
    mesh.materials.append(gt_mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    log(f'GT {name}: {nz} x {nth} nodes, {(nz - 1) * nth:,} quads, depth {depth * 1000:.1f} mm')
    return obj


# ------------------------------------------------------------------------
#    Shader node graphs written as expressions
# ------------------------------------------------------------------------


class Graph:
    """Tiny helper : every method adds a node and returns its output socket; arguments are sockets or constants."""

    def __init__(self, nt):
        self.nt = nt

    def node(self, kind, **props):
        n = self.nt.nodes.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        return n

    def feed(self, node, key, v):
        if v is None:
            return
        if isinstance(v, bpy.types.NodeSocket):
            self.nt.links.new(v, node.inputs[key])
        else:
            node.inputs[key].default_value = v

    def math(self, op, a, b=None, c=None, clamp=False):
        n = self.node('ShaderNodeMath', operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b, c)):
            self.feed(n, i, v)
        return n.outputs[0]

    def vmath(self, op, a, b=None, scale=None):
        n = self.node('ShaderNodeVectorMath', operation=op)
        self.feed(n, 0, a)
        self.feed(n, 1, b)
        if scale is not None:
            self.feed(n, 'Scale', scale)
        return n.outputs['Vector'] if op not in ('LENGTH', 'DOT_PRODUCT', 'DISTANCE') else n.outputs['Value']

    def split(self, vec):
        n = self.node('ShaderNodeSeparateXYZ')
        self.feed(n, 0, vec)
        return n.outputs['X'], n.outputs['Y'], n.outputs['Z']

    def join(self, x, y, z):
        n = self.node('ShaderNodeCombineXYZ')
        for k, v in zip('XYZ', (x, y, z)):
            self.feed(n, k, v)
        return n.outputs[0]

    def smooth(self, x, lo, hi, out_lo=0.0, out_hi=1.0):
        n = self.node('ShaderNodeMapRange', data_type='FLOAT', interpolation_type='SMOOTHSTEP', clamp=True)
        for k, v in (('Value', x), ('From Min', lo), ('From Max', hi), ('To Min', out_lo), ('To Max', out_hi)):
            self.feed(n, k, v)
        return n.outputs['Result']

    def noise(self, vec, scale, detail=2.0, rough=0.5, offset=None):
        n = self.node('ShaderNodeTexNoise', noise_dimensions='3D')
        self.feed(n, 'Vector', self.vmath('ADD', vec, offset) if offset is not None else vec)
        self.feed(n, 'Scale', scale)
        self.feed(n, 'Detail', detail)
        self.feed(n, 'Roughness', rough)
        return n.outputs['Fac']

    def mix(self, fac, a, b, color=False):
        n = self.node('ShaderNodeMix', data_type='RGBA' if color else 'FLOAT')
        i = (6, 7) if color else (2, 3)
        self.feed(n, 0, fac)
        self.feed(n, i[0], a)
        self.feed(n, i[1], b)
        return n.outputs[2 if color else 0]

    def image(self, img, vec, linear=True, cubic=False):
        n = self.node('ShaderNodeTexImage', image=img, interpolation='Cubic' if cubic else 'Linear')
        self.feed(n, 'Vector', vec)
        return n.outputs['Color']

    def mapping(self, vec, scale=1.0, rot=0.0, loc=(0.0, 0.0, 0.0)):
        n = self.node('ShaderNodeMapping')
        n.inputs['Scale'].default_value = (scale, scale, scale) if np.isscalar(scale) else scale
        n.inputs['Rotation'].default_value = (0.0, 0.0, rot)
        n.inputs['Location'].default_value = loc
        self.feed(n, 'Vector', vec)
        return n.outputs['Vector']


# ------------------------------------------------------------------------
#    The beach : sand ground (displaced at pixel scale), a sand berm round each post, pebbles
# ------------------------------------------------------------------------

SAND = os.path.join(WORK, 'ph', 'dense_sand')       # 1.8 m tile, fine grain
AERIAL = os.path.join(WORK, 'ph', 'aerial_sand')    # 15 m tile, ripples, foot and tyre ruts
MODELS = os.path.join(WORK, 'models')


def linear_mean(path, size=512):
    """Mean linear-light RGB of an sRGB image file (to calibrate a texture's albedo)."""
    import OpenImageIO as oiio
    buf = oiio.ImageBuf(path)
    buf = oiio.ImageBufAlgo.resize(buf, roi=oiio.ROI(0, size, 0, size, 0, 1, 0, 3))
    a = buf.get_pixels(oiio.FLOAT)[..., :3].astype(np.float64)
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    return lin.reshape(-1, 3).mean(0)


def data_mean(path, size=512):
    import OpenImageIO as oiio
    buf = oiio.ImageBuf(path)
    buf = oiio.ImageBufAlgo.resize(buf, roi=oiio.ROI(0, size, 0, size, 0, 1, 0, 1))
    return float(buf.get_pixels(oiio.FLOAT)[..., 0].mean())


def load_data(path):
    img = bpy.data.images.load(path)
    img.colorspace_settings.name = 'Non-Color'
    return img


def make_ground(slot_names, cam_xy, albedo, size=44.0, fade=(10.0, 17.0)):
    """Sand plane, displaced at pixel scale by Cycles' adaptive subdivision. Height (m) = fine sand grain (dense_sand,
    anti-tiled) + ripples and ruts (aerial_sand, 15 m tile) + low undulations + a sand berm round the foot of each
    post of 'slot_names' (ragged, 3..6 cm high). Colour = dense_sand scaled to the mean albedo 'albedo' (RGB, linear)
    with the ruts' shading and large patches of lighter / darker sand. Opaque to fade[0] m from the camera, then
    transparent so that the HDRI's own beach shows (see make_world). Identical for the three versions."""
    scene = bpy.context.scene
    n = int(size / 0.5)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=n, y_subdivisions=n, size=size)
    g = bpy.context.object
    g.name = 'ground'
    for p in g.data.polygons:
        p.use_smooth = True
    mod = g.modifiers.new('adaptive', 'SUBSURF')
    mod.subdivision_type = 'SIMPLE'
    mod.use_adaptive_subdivision = True
    mod.adaptive_pixel_size = 1.0
    scene.cycles.dicing_rate = 1.0
    scene.cycles.max_subdivisions = 12

    mat = bpy.data.materials.new('sand')
    mat.use_nodes = True
    mat.displacement_method = 'DISPLACEMENT'
    nt = mat.node_tree
    nt.nodes.clear()
    G = Graph(nt)
    img_col = bpy.data.images.load(os.path.join(SAND, 'dense_sand_diff_4k.jpg'))
    img_h = load_data(os.path.join(SAND, 'dense_sand_disp_4k.png'))
    img_r = load_data(os.path.join(SAND, 'dense_sand_rough_4k.jpg'))
    a_h = load_data(os.path.join(AERIAL, 'aerial_sand_disp_4k.png'))
    mean_col = linear_mean(os.path.join(SAND, 'dense_sand_diff_4k.jpg'))
    mean_h = data_mean(os.path.join(SAND, 'dense_sand_disp_4k.png'))
    mean_ah = data_mean(os.path.join(AERIAL, 'aerial_sand_disp_4k.png'))
    P = G.node('ShaderNodeTexCoord').outputs['Object']

    # Two scales / orientations of the 1.8 m tile, blended by a slow noise : no visible repetition
    pa = G.mapping(P, 1 / 1.8)
    pb = G.mapping(P, 1 / 1.8 * 1.31, 0.64, (0.37, 0.11, 0.0))
    w = G.smooth(G.noise(P, 0.45, 1.0), 0.40, 0.60)
    col = G.mix(w, G.image(img_col, pa), G.image(img_col, pb), color=True)
    h_fine = G.mix(w, G.image(img_h, pa, cubic=True), G.image(img_h, pb, cubic=True))
    pc = G.mapping(P, 1 / 15.0, 0.3, (0.21, 0.34, 0.0))
    ruts_h = G.image(a_h, pc, cubic=True)

    # Heights (m) : grain and crust, ripples and ruts, undulations, grain, berms
    grain = G.math('ADD', G.noise(P, 700.0, 0.0), G.noise(P, 2600.0, 0.0, offset=(5.3, 1.7, 0.4)))   # 0..2, ~1
    height = G.math('MULTIPLY', G.math('SUBTRACT', h_fine, mean_h), 0.016)
    height = G.math('ADD', height, G.math('MULTIPLY', G.math('SUBTRACT', G.split(ruts_h)[0], mean_ah), 0.040))
    height = G.math('ADD', height, G.math('MULTIPLY', G.math('SUBTRACT', G.noise(P, 1.4, 3.0, 0.55), 0.5), 0.030))
    height = G.math('ADD', height, G.math('MULTIPLY', G.math('SUBTRACT', grain, 1.0), 0.0035))
    px, py, _ = G.split(P)
    for k, name in enumerate(slot_names):
        sl = SLOTS[name]
        dx, dy = G.math('SUBTRACT', px, sl['x']), G.math('SUBTRACT', py, sl['y'])
        r = G.math('SQRT', G.math('ADD', G.math('MULTIPLY', dx, dx), G.math('MULTIPLY', dy, dy)))
        phi = G.math('ARCTAN2', dy, dx)
        ring = G.join(G.math('COSINE', phi), G.math('SINE', phi), 0.37 * (k + 1))
        rag = G.noise(ring, 1.7, 2.0, 0.5)
        rag2 = G.noise(ring, 2.6, 1.0, 0.5, offset=(3.1, 0.0, 0.0))
        edge = G.math('ADD', 0.30, G.math('MULTIPLY', G.math('SUBTRACT', rag, 0.3), 0.55))   # outer radius, m
        top = G.math('ADD', 0.040, G.math('MULTIPLY', G.math('SUBTRACT', rag2, 0.4), 0.06))   # berm height, m
        t = G.math('SUBTRACT', 1.0, G.smooth(r, 0.20, edge))
        height = G.math('ADD', height, G.math('MULTIPLY', G.math('POWER', t, 1.4), top))
    disp = G.node('ShaderNodeDisplacement', space='OBJECT')
    disp.inputs['Midlevel'].default_value = 0.0
    disp.inputs['Scale'].default_value = 1.0
    G.feed(disp, 'Height', height)

    # Colour : the sand, scaled to the beach's mean albedo, grain speckle, large patches of lighter / darker sand
    patch = G.math('ADD', 0.93, G.math('MULTIPLY', G.noise(P, 0.30, 2.0, 0.5), 0.14))
    speck = G.math('ADD', 1.0, G.math('MULTIPLY', G.math('SUBTRACT', grain, 1.0), 1.3))
    shade = G.math('MULTIPLY', speck, patch)
    scale = tuple(float(a / m) for a, m in zip(albedo, mean_col))
    base = G.vmath('MULTIPLY', col, scale)
    base = G.vmath('SCALE', base, None, scale=shade)
    bsdf = G.node('ShaderNodeBsdfPrincipled')
    G.feed(bsdf, 'Base Color', base)
    G.feed(bsdf, 'Roughness', G.math('MULTIPLY', G.split(G.image(img_r, pa))[0], 1.0, clamp=True))
    bsdf.inputs['Specular IOR Level'].default_value = 0.25
    d = G.vmath('DISTANCE', G.join(px, py, 0.0), (cam_xy[0], cam_xy[1], 0.0))
    transp = G.node('ShaderNodeBsdfTransparent')
    mix = G.node('ShaderNodeMixShader')
    G.feed(mix, 0, G.smooth(d, fade[0], fade[1]))
    nt.links.new(bsdf.outputs['BSDF'], mix.inputs[1])
    nt.links.new(transp.outputs['BSDF'], mix.inputs[2])
    out = G.node('ShaderNodeOutputMaterial')
    nt.links.new(mix.outputs['Shader'], out.inputs['Surface'])
    nt.links.new(disp.outputs['Displacement'], out.inputs['Displacement'])
    g.data.materials.append(mat)
    return g
