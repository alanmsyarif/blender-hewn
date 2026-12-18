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

The three versions :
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
HDRI_VIEW_U = 0.205     # HDRI longitude (0..1) seen at the centre of the frame when the camera looks along +Y

# Slots (x, y of the post's foot, texture shift du in turns / dv in tiles, phase of the radial wobble, lean in deg
# towards +x / +y) : the three posts of a wide frame are ONE base mesh (same shape, wobble and lean : their smooth
# outline is identical, so what differs between them is the method alone), placed apart ; the stone texture is
# shifted on the left and right ones so the same stones do not face the camera at the same height on all three
SLOTS = {
    'L': dict(x=-1.15, y=0.0, du=0.37, dv=0.21, phase=0.0, lean=(0.60, -0.15)),
    'C': dict(x=0.0, y=0.0, du=0.0, dv=0.0, phase=0.0, lean=(0.60, -0.15)),
    'R': dict(x=1.15, y=0.0, du=0.71, dv=0.58, phase=0.0, lean=(0.60, -0.15)),
}

# Cameras : location, lens (mm), horizon (fraction of the frame height above its bottom edge : the camera is level,
# so verticals stay vertical, and the horizon is placed with the lens shift), res, f-stop
CAMERAS = {
    'hero': dict(loc=(0.0, -2.9, 0.36), lens=50.0, horizon=0.40, res=(1920, 1080), fstop=11.0, sensor_fit='AUTO'),
    'wide': dict(loc=(0.0, -3.9, 0.45), lens=35.0, horizon=0.42, res=(1920, 1080), fstop=11.0, sensor_fit='AUTO'),
    'vertical': dict(loc=(0.11, -2.3, 0.45), lens=50.0, horizon=0.40, res=(1080, 1920), fstop=11.0,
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


def make_camera(shot, res=None, focus_point=None, dof=True):
    scene = bpy.context.scene
    c = CAMERAS[shot]
    res = tuple(res or c['res'])
    cam_data = bpy.data.cameras.new('Camera')
    cam = bpy.data.objects.new('Camera', cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    cam_data.lens = c['lens']
    cam_data.sensor_fit = c['sensor_fit']
    cam_data.sensor_width = 36.0
    cam_data.sensor_height = 36.0 if c['sensor_fit'] == 'VERTICAL' else 24.0
    w, h = res
    cam_data.shift_y = (0.5 - c['horizon']) * (1.0 if c['sensor_fit'] == 'VERTICAL' else h / w)
    cam_data.clip_start, cam_data.clip_end = 0.05, 20000.0
    cam.location = Vector(c['loc'])
    cam.rotation_euler = (math.pi / 2, 0.0, 0.0)  # looks along +Y, level (verticals stay vertical)
    scene.render.resolution_x, scene.render.resolution_y = res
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
    # What the Blender fields mean in pixels and degrees (for matching the camera in another renderer)
    w, h = scene.render.resolution_x, scene.render.resolution_y
    if d.sensor_fit == 'VERTICAL':
        sh = d.sensor_height
        sw, ref = sh * w / h, h
    elif d.sensor_fit == 'HORIZONTAL' or (d.sensor_fit == 'AUTO' and w >= h):
        sw = d.sensor_width
        sh, ref = sw * h / w, w
    else:
        sh = d.sensor_width
        sw, ref = sh * w / h, h
    cx, cy = w / 2 - d.shift_x * ref, h / 2 + d.shift_y * ref
    out['effective'] = {
        'sensor_mm': [sw, sh], 'focal_px': d.lens * w / sw,
        'hfov_deg': math.degrees(2 * math.atan(sw / 2 / d.lens)), 'vfov_deg': math.degrees(2 * math.atan(sh / 2 / d.lens)),
        'principal_point_px_from_top_left': [cx, cy],
        'horizon_row_px_from_top': cy, 'horizon_fraction_from_bottom': 1 - cy / h,
        'note': 'the camera is level (rotation 90 0 0 deg) so the horizon is the row of the principal point; '
                'Blender shift is in units of the longer image side (the height for a vertical frame)',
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
HEWN_MESH = (256, 160)    # quads (around, along) of the Hewn / plain mesh : 40,960 quads ; --mesh 128x32 = 8,192 triangles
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
        n_th, n_z = HEWN_MESH
        return (-math.pi + 2 * math.pi * np.arange(n_th + 1) / n_th), np.linspace(Z_BOT, Z_TOP, n_z + 1)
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


def dense_post(slot, name, height, depth, gt_mat, fine, attrs=False):
    """True displacement : the same smooth surface, meshed densely where the camera looks, every node pushed inward
    along the surface normal by (1 - h) x depth, h = the generated height image sampled bilinearly at the node's UV.
    No pom_* corner attributes by default : at Depth 0 the group does not read them (renders with and without the
    surface's own analytic derivatives, attrs=True, are bit identical), and they would cost ~1 GB per 2 M quads."""
    sl = SLOTS[slot]
    th, z = post_nodes(False, fine)
    u = th / (2 * math.pi) + sl['du']
    v = (z - Z_BOT) / TEXEL_M + sl['dv']
    P, N, Pth, Pz = surface(slot, th[:-1][None, :], z[:, None])
    h = sample_height(height, np.broadcast_to(u[:-1][None, :], P.shape[:2]), np.broadcast_to(v[:, None], P.shape[:2]))
    P -= N * ((1.0 - h) * depth)[..., None]
    mesh, loops = grid_mesh(name, P, u, v)
    nz, nth = P.shape[:2]
    for key, vec in ((('pom_dPdu', Pth * (2 * math.pi)), ('pom_dPdv', Pz * TEXEL_M), ('pom_II', None)) if attrs else ()):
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


TERRAIN = dict(x0=-7.5, x1=7.5, y0=-4.5, y1=12.5, res=0.005)     # m : where the ground has macro relief
RIPPLE = dict(amp=0.0045, wavelength=0.09, angle=55.0)            # wind ripples (m, m, deg of the wave vector)


class Terrain:
    """The ground's macro relief (undulations, wind ripples, footprints, a berm round the foot of each post), as a
    height image over TERRAIN : the ground shader displaces by it, and the pebbles are placed on it (the same numbers,
    so nothing floats or sinks by accident). R = height (m), G = damp / compacted sand (0..1, darker)."""

    def __init__(self, slot_names, seed=11):
        t = TERRAIN
        rng = np.random.default_rng(seed)
        self.nx, self.ny = int((t['x1'] - t['x0']) / t['res']), int((t['y1'] - t['y0']) / t['res'])
        xs = t['x0'] + (np.arange(self.nx) + 0.5) * t['res']
        ys = t['y0'] + (np.arange(self.ny) + 0.5) * t['res']
        X, Y = np.meshgrid(xs.astype(np.float32), ys.astype(np.float32))      # (ny, nx), rows = y up
        h = np.zeros_like(X)
        damp = np.zeros_like(X)

        def waves(n, lam_lo, lam_hi, amp, along=None):
            out = np.zeros_like(X)
            for _ in range(n):
                lam = math.exp(rng.uniform(math.log(lam_lo), math.log(lam_hi)))
                ang = rng.uniform(0, math.pi) if along is None else along + rng.normal(0, 0.25)
                out += (amp * math.sqrt(lam) / math.sqrt(n)) * np.sin(
                    2 * math.pi * (X * math.cos(ang) + Y * math.sin(ang)) / lam + rng.uniform(0, 2 * math.pi))
            return out
        # Undulations of the whole beach (std ~ 7 mm), a little steeper where it is shorter
        h += waves(16, 0.45, 6.0, 0.0085)
        # Wind ripples : crests ~20 deg off the view axis, wavy, strongest in patches (they flatten under footprints)
        ang = math.radians(RIPPLE['angle'])
        lam_r = RIPPLE['wavelength']
        warp = waves(5, 0.5, 2.0, 0.06) * 2 * math.pi / lam_r
        phase = 2 * math.pi * (X * math.cos(ang) + Y * math.sin(ang)) / lam_r + warp
        patch = 0.5 + 0.5 * np.sin(waves(6, 0.8, 4.0, 1.0) * 2.4)
        h += (RIPPLE['amp'] * patch * (np.sin(phase) + 0.28 * np.sin(2 * phase + 0.9))).astype(np.float32)
        self.ripple_patch = patch
        # Footprints (a barefoot trail crossing the view, one old and half blown away) : 27 x 10 cm
        self.feet = []
        x, y, heading = 4.6, 3.6, math.radians(188.0)        # walking towards -x, slightly towards the camera
        for k in range(14):
            side = 1 if k % 2 else -1
            x += 0.62 * math.cos(heading) - 0.0 * math.sin(heading)
            y += 0.62 * math.sin(heading) + 0.0
            heading += rng.normal(0, 0.03)
            fx, fy = x - side * 0.09 * math.sin(heading), y + side * 0.09 * math.cos(heading)
            self.feet.append((fx, fy, heading + rng.normal(0, 0.12), rng.uniform(0.6, 1.0) * (1 - 0.04 * k)))
        for fx, fy, fh, depth in self.feet:
            dx, dy = X - fx, Y - fy
            u = dx * math.cos(fh) + dy * math.sin(fh)
            v = -dx * math.sin(fh) + dy * math.cos(fh)
            toe = (u / 0.135) ** 2 + (v / (0.050 + 0.012 * np.clip(u / 0.135, -1, 1))) ** 2
            sdist = np.sqrt(toe)
            pit = depth * 0.013 * (1 - smoothstep(0.55, 1.0, sdist)) * (0.75 + 0.25 * np.clip(u / 0.135 + 0.5, 0, 1))
            rim = depth * 0.0045 * np.exp(-((sdist - 1.12) / 0.17) ** 2)
            h += (rim - pit).astype(np.float32)
            damp = np.maximum(damp, (1 - smoothstep(0.7, 1.2, sdist)) * 0.7 * depth)
        # A berm round the foot of each post : ragged edge (outer radius 0.18..0.42 m from the post), 2..6 cm high
        for k, name in enumerate(slot_names):
            sl = SLOTS[name]
            dx, dy = X - sl['x'], Y - sl['y']
            r = np.sqrt(dx * dx + dy * dy)
            phi = np.arctan2(dy, dx)
            rag = sum(a * np.sin(m * phi + p) for a, m, p in zip((0.5, 0.35, 0.25, 0.15), (2, 3, 5, 8), rng.uniform(0, 6.28, 4)))
            rag2 = sum(a * np.sin(m * phi + p) for a, m, p in zip((0.5, 0.3, 0.2), (1, 3, 6), rng.uniform(0, 6.28, 3)))
            edge = np.clip(0.31 + 0.12 * rag, 0.26, 0.45)       # (never inside the smoothstep's start : a wedge)
            top = 0.040 + 0.020 * rag2
            t_ = 1 - smoothstep(0.20, edge, r)
            h += (np.power(np.clip(t_, 0, 1), 1.4) * top).astype(np.float32)
            damp = np.maximum(damp, 0.25 * (1 - smoothstep(0.2, 0.5, r)))
        self.h = h
        self.damp = damp.astype(np.float32)

    def height(self, x, y):
        t = TERRAIN
        fx = (np.asarray(x) - t['x0']) / t['res'] - 0.5
        fy = (np.asarray(y) - t['y0']) / t['res'] - 0.5
        i0 = np.clip(np.floor(fx).astype(int), 0, self.nx - 2)
        j0 = np.clip(np.floor(fy).astype(int), 0, self.ny - 2)
        ax, ay = np.clip(fx - i0, 0, 1), np.clip(fy - j0, 0, 1)
        h = self.h
        return (h[j0, i0] * (1 - ax) + h[j0, i0 + 1] * ax) * (1 - ay) + (h[j0 + 1, i0] * (1 - ax) + h[j0 + 1, i0 + 1] * ax) * ay

    def image(self):
        img = bpy.data.images.new('terrain', self.nx, self.ny, alpha=False, float_buffer=True, is_data=True)
        px = np.zeros((self.ny, self.nx, 4), np.float32)
        px[..., 0] = self.h
        px[..., 1] = self.damp
        px[..., 3] = 1.0
        img.pixels.foreach_set(px.reshape(-1))
        # (is_data = Non-Color from the start : changing the colour space of a generated image would blank it, and
        # packing it would write 8 bit)
        return img


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def make_ground(terrain, cam_xy, albedo, size=30.0, fade=(9.0, 14.0), dicing=2.5):
    """Sand plane, displaced at pixel scale by Cycles' adaptive subdivision. Height (m) = the terrain image + fine
    sand grain (dense_sand, anti-tiled, a few mm). Colour = dense_sand scaled to the mean albedo 'albedo' (RGB,
    linear) with grain speckle, large patches of lighter / darker sand and damp footprints. Opaque to fade[0] m from
    the camera, then transparent so that the HDRI's own beach shows (see make_world). Identical for all versions."""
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
    scene.cycles.dicing_rate = dicing           # px per micropolygon (memory goes as 1 / dicing^2 : 1.5 px = 12 GB at 1080p)
    scene.cycles.max_subdivisions = 12

    mat = bpy.data.materials.new('sand')
    mat.use_nodes = True
    mat.displacement_method = 'DISPLACEMENT'
    nt = mat.node_tree
    nt.nodes.clear()
    G = Graph(nt)
    img_col = bpy.data.images.load(os.path.join(SAND, 'dense_sand_diff_4k.jpg'))
    img_col.scale(2048, 2048)                # 0.9 mm per texel : below what a pixel resolves here, 4x less memory
    img_h = load_data(os.path.join(SAND, 'dense_sand_disp_4k.png'))
    img_h.scale(1024, 1024)                  # geometry : the crust and clumps (the grain comes from the normal map)
    img_r = load_data(os.path.join(SAND, 'dense_sand_rough_4k.jpg'))
    img_r.scale(1024, 1024)
    img_n = load_data(os.path.join(SAND, 'dense_sand_nor_gl_4k.png'))
    img_n.scale(2048, 2048)
    mean_col = linear_mean(os.path.join(SAND, 'dense_sand_diff_4k.jpg'))
    mean_h = data_mean(os.path.join(SAND, 'dense_sand_disp_4k.png'))
    P = G.node('ShaderNodeTexCoord').outputs['Object']

    # Two scales / orientations of the 1.8 m tile, blended by a slow noise : no visible repetition
    rot_b = 0.64
    pa = G.mapping(P, 1 / 1.8)
    pb = G.mapping(P, 1 / 1.8 * 1.31, rot_b, (0.37, 0.11, 0.0))
    w = G.smooth(G.noise(P, 0.45, 1.0), 0.40, 0.60)
    col = G.mix(w, G.image(img_col, pa), G.image(img_col, pb), color=True)
    h_fine = G.mix(w, G.image(img_h, pa, cubic=True), G.image(img_h, pb, cubic=True))
    # Normal map (grain) : layer B is rotated, so its tangent-space normal is rotated the same way about z
    nrm_a = G.vmath('SUBTRACT', G.vmath('SCALE', G.image(img_n, pa), None, scale=2.0), (1.0, 1.0, 1.0))
    nrm_b = G.vmath('SUBTRACT', G.vmath('SCALE', G.image(img_n, pb), None, scale=2.0), (1.0, 1.0, 1.0))
    rot = G.node('ShaderNodeVectorRotate', rotation_type='Z_AXIS')
    G.feed(rot, 'Vector', nrm_b)
    G.feed(rot, 'Angle', -rot_b)
    nrm = G.vmath('NORMALIZE', G.mix(w, nrm_a, rot.outputs['Vector'], color=True))
    enc = G.vmath('ADD', G.vmath('SCALE', nrm, None, scale=0.5), (0.5, 0.5, 0.5))
    nmap = G.node('ShaderNodeNormalMap', space='TANGENT', uv_map='UVMap')
    nmap.inputs['Strength'].default_value = 1.0
    G.feed(nmap, 'Color', enc)
    # The terrain image
    t = TERRAIN
    tmap = G.mapping(P, (1 / (t['x1'] - t['x0']), 1 / (t['y1'] - t['y0']), 1.0),
                     loc=(-t['x0'] / (t['x1'] - t['x0']), -t['y0'] / (t['y1'] - t['y0']), 0.0))
    tn = G.node('ShaderNodeTexImage', image=terrain.image(), interpolation='Cubic', extension='EXTEND')
    G.feed(tn, 'Vector', tmap)
    th, tdamp = G.split(tn.outputs['Color'])[0], G.split(tn.outputs['Color'])[1]

    grain = G.math('ADD', G.noise(P, 900.0, 0.0), G.noise(P, 2600.0, 0.0, offset=(5.3, 1.7, 0.4)))   # 0..2, ~1
    height = G.math('ADD', th, G.math('MULTIPLY', G.math('SUBTRACT', h_fine, mean_h), 0.006))
    disp = G.node('ShaderNodeDisplacement', space='OBJECT')
    disp.inputs['Midlevel'].default_value = 0.0
    disp.inputs['Scale'].default_value = 1.0
    G.feed(disp, 'Height', height)

    patch = G.math('ADD', 0.93, G.math('MULTIPLY', G.noise(P, 0.30, 2.0, 0.5), 0.14))
    speck = G.math('ADD', 1.0, G.math('MULTIPLY', G.math('SUBTRACT', grain, 1.0), 0.8))
    wet = G.math('SUBTRACT', 1.0, G.math('MULTIPLY', tdamp, 0.35))                       # damp sand is darker
    shade = G.math('MULTIPLY', G.math('MULTIPLY', speck, patch), wet)
    scale = tuple(float(a / m) for a, m in zip(albedo, mean_col))
    base = G.vmath('MULTIPLY', col, scale)
    base = G.vmath('SCALE', base, None, scale=shade)
    bsdf = G.node('ShaderNodeBsdfPrincipled')
    G.feed(bsdf, 'Base Color', base)
    G.feed(bsdf, 'Normal', nmap.outputs['Normal'])
    G.feed(bsdf, 'Roughness', G.math('MULTIPLY', G.split(G.image(img_r, pa))[0], 1.0, clamp=True))
    bsdf.inputs['Specular IOR Level'].default_value = 0.25
    d = G.vmath('DISTANCE', G.join(G.split(P)[0], G.split(P)[1], 0.0), (cam_xy[0], cam_xy[1], 0.0))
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


# Pebbles : Poly Haven stone_01 (quartz, 14.7 cm) and rock_09 (rust, 14.5 cm), copies of 3 sizes that mostly keep real
# size (2..18 cm) : the scale cue of the frame. Placed on the terrain with the same numbers the ground is displaced by.
PEBBLES = (  # (model, count, scale lo, scale hi, LODs by class)
    ('big', 8, 0.75, 1.25),
    ('medium', 36, 0.38, 0.72),
    ('small', 170, 0.12, 0.34),
)


def load_pebble_models():
    models = {}
    for name in ('stone_01', 'rock_09'):
        path = os.path.join(MODELS, name, f'{name}_4k.blend')
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = list(src.objects)
        models[name] = {o.name.split('_')[-1]: o for o in dst.objects if o is not None}
    seen = set()
    for name, lods in models.items():
        for o in lods.values():              # 1K textures : a 15 cm pebble is ~0.15 mm per texel, 16x less memory
            for m in o.data.materials:
                nt = m.node_tree
                for n in nt.nodes:
                    if n.bl_idname == 'ShaderNodeTexImage' and n.image is not None and n.image.name not in seen:
                        seen.add(n.image.name)
                        n.image.scale(1024, 1024)
                if name == 'rock_09' and 'tone' not in nt.nodes:       # the rust scan is a little too orange here
                    tone = nt.nodes.new('ShaderNodeHueSaturation')
                    tone.name = 'tone'
                    tone.inputs['Saturation'].default_value = 0.72
                    tone.inputs['Value'].default_value = 0.86
                    bsdf = nt.nodes['Principled BSDF']
                    src = bsdf.inputs['Base Color'].links[0].from_socket
                    nt.links.new(src, tone.inputs['Color'])
                    nt.links.new(tone.outputs['Color'], bsdf.inputs['Base Color'])
    return models


def rot_matrix(yaw, pitch, roll):
    return Matrix.Rotation(yaw, 3, 'Z') @ Matrix.Rotation(pitch, 3, 'Y') @ Matrix.Rotation(roll, 3, 'X')


def scatter_pebbles(terrain, keep_clear, seed=5, region=(-3.6, 3.6, -1.6, 7.5), camera_y=-2.9):
    """Pebbles on the sand, partly buried, none within 0.58 m of the posts' slots 'keep_clear' (all three, whichever
    are in the frame) : the same set in every render. Clustered (a drift line, a few nests) over a thin uniform
    scatter, plus a handful of larger stones placed by hand for the foreground. Returns the objects."""
    rng = np.random.default_rng(seed)
    models = load_pebble_models()
    lods = {'big': ('LOD1', 'LOD0'), 'medium': ('LOD2', 'LOD1'), 'small': ('LOD3', 'LOD3')}
    x0, x1, y0, y1 = region
    clusters = [(rng.uniform(x0, x1), rng.uniform(y0 + 0.4, y1 - 2.0), rng.uniform(0.35, 0.9)) for _ in range(6)]
    placed, objs = [], []

    def put(x, y, scale, name, cls, yaw=None):
        lod = models[name][lods[cls][0] if name == 'stone_01' or cls != 'big' else lods[cls][1]]
        tilt = 0.14 if name == 'stone_01' else 0.07
        R = rot_matrix(rng.uniform(0, 2 * math.pi) if yaw is None else yaw, rng.normal(0, tilt), rng.normal(0, tilt))
        co = np.empty(len(lod.data.vertices) * 3, np.float32)
        lod.data.vertices.foreach_get('co', co)
        v = (np.array(R) @ (co.reshape(-1, 3).T * scale)).T
        z_lo, z_hi = float(v[:, 2].min()), float(v[:, 2].max())
        r = 0.4 * max(float(np.ptp(v[:, 0])), float(np.ptp(v[:, 1])))
        ground = float(np.mean([terrain.height(x + r * math.cos(a), y + r * math.sin(a))
                                for a in np.linspace(0, 2 * math.pi, 6, endpoint=False)] + [terrain.height(x, y)]))
        sink = rng.uniform(0.25, 0.50)
        o = bpy.data.objects.new(f'pebble_{len(objs)}', lod.data)
        o.rotation_mode = 'XYZ'
        o.rotation_euler = R.to_euler()
        o.scale = (scale, scale, scale)
        o.location = (x, y, ground - sink * (z_hi - z_lo) - z_lo)
        bpy.context.scene.collection.objects.link(o)
        objs.append(o)
        placed.append((x, y, scale))

    # by hand : a few larger stones in the foreground (depth, and the scale of a hand)
    for x, y, scale, name in ((-0.62, -0.40, 0.95, 'stone_01'), (0.70, -0.45, 0.62, 'rock_09'), (-0.62, 0.78, 0.55, 'stone_01'),
                              (0.58, 1.30, 0.8, 'rock_09')):
        put(x, y, scale, name, 'big' if scale > 0.7 else 'medium')
    for cls, count, lo, hi in PEBBLES:
        n_ok, tries = 0, 0
        while n_ok < count and tries < 80 * count:
            tries += 1
            if rng.uniform() < 0.6:
                cx, cy, sd = clusters[rng.integers(len(clusters))]
                x, y = cx + rng.normal(0, sd), cy + rng.normal(0, sd * 0.8)
            else:
                x, y = rng.uniform(x0, x1), rng.uniform(y0, y1)
            if not (x0 < x < x1 and y0 < y < y1):
                continue
            # fewer far away (they would only be noise)
            if rng.uniform() > min(1.0, 3.4 / (y - camera_y)) ** 1.1:
                continue
            if any(math.hypot(x - SLOTS[k]['x'], y - SLOTS[k]['y']) < 0.58 for k in keep_clear):
                continue
            scale = math.exp(rng.uniform(math.log(lo), math.log(hi)))
            if any(math.hypot(x - px, y - py) < 0.8 * (scale + ps) * 0.12 + 0.01 for px, py, ps in placed):
                continue
            put(x, y, scale, 'stone_01' if rng.uniform() < 0.55 else 'rock_09', cls)
            n_ok += 1
    log(f'{len(objs)} pebbles')
    return objs


# ------------------------------------------------------------------------
#    Render settings, scene assembly, outputs
# ------------------------------------------------------------------------

SEED = 3


def setup_render(res, samples, denoise, threshold, mode):
    scene = bpy.context.scene
    r, c = scene.render, scene.cycles
    r.engine = 'CYCLES'
    c.device = 'CPU'
    c.samples = samples
    c.use_adaptive_sampling = threshold > 0
    c.adaptive_threshold = threshold
    c.adaptive_min_samples = 32
    c.use_denoising = denoise != 'none'
    if denoise != 'none':
        c.denoiser = 'OPENIMAGEDENOISE'
        c.denoising_input_passes = {'oidn': 'RGB_ALBEDO_NORMAL', 'oidn_rgb': 'RGB'}[denoise]
        c.denoising_prefilter = 'ACCURATE'
    c.seed, c.use_animated_seed = SEED, False
    c.max_bounces, c.diffuse_bounces, c.glossy_bounces, c.transmission_bounces, c.volume_bounces = 6, 4, 3, 2, 0
    c.transparent_max_bounces = 32          # the relief's alpha (back faces culled for the camera, not for light)
    c.caustics_reflective = c.caustics_refractive = False
    c.sample_clamp_indirect = 8.0
    c.pixel_filter_type, c.filter_width = 'BLACKMAN_HARRIS', 1.5
    r.resolution_x, r.resolution_y = res
    r.resolution_percentage = 100
    r.film_transparent = mode == 'alpha'
    r.threads_mode = 'AUTO'
    vs = scene.view_settings
    vs.view_transform, vs.look, vs.exposure, vs.gamma = 'AgX', 'None', 0.0, 1.0
    scene.display_settings.display_device = 'sRGB'
    scene.sequencer_colorspace_settings.name = 'sRGB'


def facing(slot, cam_loc):
    """Direction (deg) from the post's axis to the camera, and the half angle of what the camera sees of it."""
    sl = SLOTS[slot]
    dx, dy = cam_loc[0] - sl['x'], cam_loc[1] - sl['y']
    return math.degrees(math.atan2(dy, dx)), math.degrees(math.acos(RADIUS / math.hypot(dx, dy)))


def fine_region(slot, shot, step_mm):
    """What the dense true-displacement mesh must cover finely : the arc the camera sees (+ margin) and the height
    up to the top of the frame (+ margin)."""
    c = CAMERAS[shot]
    face, half = facing(slot, c['loc'])
    w, h = c['res']
    sensor_h = 36.0 if c['sensor_fit'] == 'VERTICAL' else 36.0 * h / w
    sensor_w = 36.0 * w / h if c['sensor_fit'] == 'VERTICAL' else 36.0
    top = (1.0 - c['horizon']) * sensor_h / c['lens']                     # tan of the angle above the horizon
    d = math.hypot(c['loc'][0] - SLOTS[slot]['x'], c['loc'][1] - SLOTS[slot]['y'])
    return dict(theta=(face - half - 10.0, face + half + 10.0), z=(-0.06, c['loc'][2] + d * top + 0.10),
                step_mm=step_mm)


def build_scene(args):
    """Posts (each slot its version), ground, pebbles, world, camera, sun lamp. Returns a dict of what was made."""
    scene = bpy.context.scene
    _, module_pom, _ = load_addon()
    cam_cfg = CAMERAS[args.shot]
    res = args.res or cam_cfg['res']
    setup_render(res, args.samples, args.denoise, args.threshold, args.mode)
    sundir = make_world(args.view_u, cam_height=cam_cfg['loc'][2], strength=args.world)
    cam = make_camera(args.shot, res, focus_point=None, dof=False)
    out = dict(cam=cam, sun_dir=sundir)
    # The (zero energy) sun lamp that only feeds the HDRI sun's direction to the material's self-shadow march
    sun = bpy.data.objects.new('sun_dir', bpy.data.lights.new('sun_dir', 'SUN'))
    sun.data.energy = 0.0
    sun.rotation_euler = sundir.to_track_quat('Z', 'Y').to_euler()
    scene.collection.objects.link(sun)
    bpy.context.view_layer.update()

    # slot -> version
    if args.shot == 'wide':
        versions = dict(zip('LCR', args.slots.split(',')))
    else:
        versions = {'C': args.version}
    out['versions'] = versions

    # The Hewn material, always generated on slot C's coarse mesh (plain and true displacement derive from it)
    mat, tex = stone_material()
    proto = coarse_post('C', 'post_proto')
    proto.data.materials.append(mat)
    t0 = time.time()
    pom, depth = generate_hewn(proto, mat, tex, sun, not args.no_relief_shadows, args.steps)
    log(f'Hewn generated in {time.time() - t0:.1f} s')
    bpy.context.view_layer.update()
    ld = tuple(round(v, 4) for v in pom.inputs['Light Direction'].default_value)
    log(f'Hewn Light Direction (driven by the sun lamp) {ld}, HDRI sun direction {tuple(round(v, 4) for v in sundir)},'
        f' Steps {pom.inputs["Steps"].default_value}, Refine {pom.inputs["Refine Steps"].default_value},'
        f' Shadow Steps {pom.inputs["Shadow Steps"].default_value}, Depth {pom.inputs["Depth"].default_value}')
    out.update(mat=mat, pom=pom, depth=depth)
    height = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)
    gt_mat = None
    posts = {}
    for slot, version in versions.items():
        if version in ('hewn', 'plain'):
            obj = proto if slot == 'C' else coarse_post(slot, f'post_{slot}')
            if obj is not proto:
                obj.data.materials.append(mat)
                module_pom.bake_surface_attributes(obj.data)
            if version == 'plain':
                if obj is proto:
                    obj = coarse_post('C', 'post_plain')
                    obj.data.materials.append(mat)
                    module_pom.bake_surface_attributes(obj.data)
                obj.data.attributes.remove(obj.data.attributes['pom_II'])
            obj.name = f'post_{slot}_{version}'
            posts[slot] = obj
        elif version == 'gt':
            gt_mat = gt_mat or gt_material(mat)
            posts[slot] = dense_post(slot, f'post_{slot}_gt', height, depth, gt_mat,
                                     fine_region(slot, args.shot, args.fine_step))
        else:
            raise ValueError(version)
    if proto not in posts.values():
        bpy.data.objects.remove(proto)
    out['posts'] = posts
    for slot, o in posts.items():
        log(f'slot {slot}: {versions[slot]}, {len(o.data.polygons):,} faces')

    # Ground : calibrated to the HDRI's own beach (the same sand shows beyond the CG ground)
    data = hdri_array()
    Lb, E = hdri_photometry(data, args.view_u, cam_cfg['loc'][2], 1.6, d0=8.0, d1=17.0)
    albedo = np.clip(math.pi * Lb / E * args.gain, 0.02, 0.98)
    log('sand albedo (linear rgb)', np.round(albedo, 3))
    if args.mode == 'beauty':
        terrain = Terrain(['L', 'C', 'R'] if args.shot == 'wide' else ['C'], seed=11)
        out['terrain'] = terrain
        ground = make_ground(terrain, cam_cfg['loc'][:2], albedo, dicing=args.dicing)
        out['ground'] = ground
        out['pebbles'] = scatter_pebbles(terrain, ['L', 'C', 'R'], camera_y=cam_cfg['loc'][1]) if not args.no_pebbles else []
    # Focus on the limb of the centre post (DOF only when asked : f/stop from the shot)
    if args.dof:
        c = CAMERAS[args.shot]
        d = math.hypot(c['loc'][0], c['loc'][1]) - 0.10
        cam.data.dof.use_dof = True
        cam.data.dof.focus_distance = d
        cam.data.dof.aperture_fstop = c['fstop']
    return out


def write_exr(path):
    scene = bpy.context.scene
    s = scene.render.image_settings
    s.media_type = 'IMAGE'
    s.file_format = 'OPEN_EXR'
    s.color_mode = 'RGBA'
    s.color_depth = '32'
    s.exr_codec = 'ZIP'
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)


def export_display(exr_path, out_path, quality=92):
    """The scene's colour management (AgX, display sRGB) applied to a linear EXR : one function for every version, so no
    frame is graded differently. JPEG at 'quality', or PNG."""
    scene = bpy.context.scene
    img = bpy.data.images.load(exr_path)
    s = scene.render.image_settings
    s.media_type = 'IMAGE'
    jpg = out_path.lower().endswith(('.jpg', '.jpeg'))
    s.file_format = 'JPEG' if jpg else 'PNG'
    s.color_mode = 'RGB'
    if jpg:
        s.quality = quality
    else:
        s.color_depth = '8'
    img.save_render(out_path, scene=scene)
    bpy.data.images.remove(img)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--shot', default='hero', choices=sorted(CAMERAS))
    ap.add_argument('--version', default='hewn', choices=('plain', 'hewn', 'gt'), help='version of the centre post')
    ap.add_argument('--slots', default='plain,hewn,gt', help='wide shot : versions of the left, centre, right post')
    ap.add_argument('--mode', default='beauty', choices=('beauty', 'alpha'))
    ap.add_argument('--res', type=lambda v: tuple(int(x) for x in v.lower().split('x')), default=None)
    ap.add_argument('--samples', type=int, default=256)
    ap.add_argument('--threshold', type=float, default=0.01, help='adaptive sampling noise threshold (0 = off)')
    ap.add_argument('--denoise', default='oidn', choices=('none', 'oidn', 'oidn_rgb'))
    ap.add_argument('--view-u', type=float, default=HDRI_VIEW_U)
    ap.add_argument('--world', type=float, default=1.0, help='HDRI strength')
    ap.add_argument('--gain', type=float, default=0.88, help='sand albedo relative to the HDRI beach (1 = matches)')
    ap.add_argument('--steps', type=int, default=64)
    ap.add_argument('--fine-step', type=float, default=0.6, help='mm, node spacing of the dense true-displacement mesh')
    ap.add_argument('--dicing', type=float, default=2.5, help='px per micropolygon of the ground (adaptive subdivision)')
    ap.add_argument('--mesh', type=lambda v: tuple(int(x) for x in v.lower().split('x')), default=None,
                    help='quads around x along of the Hewn / plain mesh (default 256x160)')
    ap.add_argument('--no-relief-shadows', action='store_true')
    ap.add_argument('--no-pebbles', action='store_true')
    ap.add_argument('--dof', action='store_true', help='f-stop of the shot, focused on the limb')
    ap.add_argument('--exposure', type=float, default=-0.5, help='EV (display exposure, AgX)')
    ap.add_argument('--look', default='AgX - Medium High Contrast', help='AgX look of the display transform '
                    '(same on every frame ; the EXRs are linear and untouched)')
    ap.add_argument('--border', default=None, help='x0,y0,x1,y1 (0..1, y from the bottom) : render only this part')
    ap.add_argument('--out', required=True, help='linear EXR (RGBA, float32) ; a display JPG/PNG is written beside it')
    ap.add_argument('--display', default=None, help='display file (jpg/png) ; default OUT.jpg')
    ap.add_argument('--cam-json', default=None)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    global HEWN_MESH
    if args.mesh:
        HEWN_MESH = args.mesh
    bpy.ops.wm.read_factory_settings(use_empty=True)
    t0 = time.time()
    out = build_scene(args)
    scene = bpy.context.scene
    scene.view_settings.exposure = args.exposure
    scene.view_settings.look = args.look
    if args.border:
        scene.render.use_border = True
        scene.render.use_crop_to_border = True
        (scene.render.border_min_x, scene.render.border_min_y, scene.render.border_max_x, scene.render.border_max_y) = \
            (float(v) for v in args.border.split(','))
    if args.mode == 'alpha':
        scene.cycles.max_bounces = 0
    log(f'scene built in {time.time() - t0:.1f} s : {scene.render.resolution_x}x{scene.render.resolution_y}, '
        f'{args.samples} spp, denoise {args.denoise}')
    t1 = time.time()
    write_exr(args.out)
    dt = time.time() - t1
    log(f'render {dt:.1f} s')
    if args.mode == 'beauty':
        export_display(args.out, args.display or os.path.splitext(args.out)[0] + '.jpg')
    if args.cam_json:
        camera_json(out['cam'], args.cam_json, {'shot': args.shot, 'versions': out['versions']})
    faces = {f'{slot}_{out["versions"][slot]}': len(o.data.polygons) for slot, o in out['posts'].items()}
    with open(os.path.splitext(args.out)[0] + '.json', 'w') as f:
        json.dump({'args': {k: (list(v) if isinstance(v, tuple) else v) for k, v in vars(args).items()},
                   'render_seconds': dt, 'build_seconds': t1 - t0, 'post_quads': faces,
                   'post_triangles': {k: 2 * v for k, v in faces.items()},
                   'blender': bpy.app.version_string}, f, indent=1)
    import resource
    log(f'peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6:.1f} GB')


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
