"""'The tree that gives itself away' : an old pine trunk, backlit by a low dawn sun in mist, in three versions of the SAME
trunk seen by one locked camera : plain parallax, Hewn, and true displacement (ground truth).

    python explainer/scene_tree.py --shot hook --version hewn --res 1920x1080 --samples 256 --out OUT.exr
    python explainer/scene_tree.py --shot edge --version gt --mode alpha --out ALPHA.exr
    (a Python with the 'bpy' module, e.g. pip install bpy==5.3.1; Cycles on the CPU)

Shots : hook  wide establishing shot (the Hewn trunk, backlit, in the mist)
        edge  close, locked camera on the trunk's lit limb against the fog (rolled, so the limb crosses the frame
              diagonally and one vertical wipe line gives each side a stretch of the SAME limb)
Versions / modes follow explainer/scene_post.py (hewn = the add-on's own path, plain = 'pom_II' attribute removed,
gt = dense mesh pushed inward along the normal by (1 - h) x depth ; alpha = trunk only, film transparent, for masks).
Assets (Poly Haven, CC0) : pine_bark, forrest_ground_03, misty_pines (HDRI).
"""
import argparse
import json
import math
import os
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Matrix, Vector, Quaternion  # noqa: E402

import scene_post as sp  # noqa: E402  (helpers only : load_addon, grid_mesh, spacing_nodes, sample_height, gt_material, ...)

WORK = sp.WORK
BARK = os.path.join(WORK, 'ph', 'pine_bark')
GROUND = os.path.join(WORK, 'ph', 'forrest_ground_03')
HDRI = os.path.join(WORK, 'hdri', 'misty_pines_4k.hdr')
HDRI_BRIGHT_U = 0.43          # longitude (0..1) of the brightest mist in misty_pines : put behind the trunk
HERO = os.environ.get('TREE_BARK', 'pine_bark')   # hero trunk bark (Poly Haven id) ; the background trunks keep pine_bark
HERO_DIR = os.path.join(WORK, 'ph', HERO)
DEPTH = float(os.environ.get('TREE_DEPTH', '0.065'))                 # m, bark relief (the plates of pine_bark are ~4-6 cm deep)
TEXEL_M = 2.0                 # m per tile (pine_bark is 2 m) ; one tile goes round the trunk at breast height
Z_BOT, Z_TOP = -0.45, 14.0

SUN_AZ, SUN_EL = 64.0, 9.0    # deg : the sun is ahead of the camera (+Y = 90 deg), low, a little to the right
SUN_COLOR = (1.0, 0.80, 0.58)


def log(*a):
    print('[scene_tree]', *a, flush=True)


# ------------------------------------------------------------------------
#    The trunk : a smooth analytic surface (tapered, leaning and bending, lobed, root flare)
# ------------------------------------------------------------------------

LOBES = ((0.030, 2, 0.7, 0.35), (0.012, 3, 2.1, -0.5), (0.004, 5, 4.0, 0.9))


FLARE = 'soft'
SIMPLE = bool(int(os.environ.get('TREE_SIMPLE', '0')))     # diagnostics : a plain tapered cylinder


def trunk_P(theta, z):
    if SIMPLE:
        theta, z = np.broadcast_arrays(np.asarray(theta, np.float64), np.asarray(z, np.float64))
        r = 0.332 - 0.0105 * np.maximum(z, 0)
        return np.stack([r * np.cos(theta), r * np.sin(theta), z], -1)
    theta, z = np.broadcast_arrays(np.asarray(theta, np.float64), np.asarray(z, np.float64))
    w = np.zeros_like(theta)
    for amp, k, p0, c in LOBES[:int(os.environ.get('TREE_NLOBES', '3'))]:
        w += amp * np.sin(k * theta + p0 + c * z)
    zc = np.maximum(z, 0.0)
    r0 = 0.332 - 0.0105 * zc
    # buttress roots : five lobes that fade out within ~1.2 m of the ground (and bury themselves below it)
    f = 0.5 + 0.5 * np.cos(5.0 * (theta - (0.4 if FLARE == 'sharp' else 0.62)) + 0.9 * np.sin(2.0 * theta + 1.0))
    if FLARE == 'sharp':        # v1 (edge frames : at z ~ 2 m it adds < 3 mm) ; at the foot it makes thin fins at grazing views
        flare = 0.26 * f ** 2.2 * np.exp(-zc / 0.42) + 0.05 * np.exp(-zc / 0.35)
    else:
        flare = 0.11 * f ** 1.0 * np.exp(-zc / 0.55) + 0.04 * np.exp(-zc / 0.4)
    r = r0 * (1.0 + w) + flare
    cx = 0.020 * z + 0.0050 * z * z
    cy = -0.012 * z + 0.0028 * z * z
    return np.stack([cx + r * np.cos(theta), cy + r * np.sin(theta), z], -1)


def trunk_PN(theta, z, eps=2e-4):
    P = trunk_P(theta, z)
    Pt = (trunk_P(theta + eps, z) - trunk_P(theta - eps, z)) / (2 * eps)
    Pz = (trunk_P(theta, z + eps) - trunk_P(theta, z - eps)) / (2 * eps)
    N = np.cross(Pt, Pz)
    N /= np.linalg.norm(N, axis=-1, keepdims=True)
    return P, N


def trunk_nodes(coarse=True, fine=None):
    if coarse:
        n_th = 384
        th = -math.pi + 2 * math.pi * np.arange(n_th + 1) / n_th
        z = sp.spacing_nodes(Z_BOT, Z_TOP, [(Z_BOT, 3.2, 0.02)], grow=0.045)
        return th, z
    step = fine['step_mm'] * 1e-3
    a0, a1 = fine['theta']
    th = sp.spacing_nodes(a1, a1 + 2 * math.pi, [(a0, a1, step / 0.33), (a0 + 2 * math.pi, a1 + 2 * math.pi, step / 0.33)],
                          grow=0.05)
    z = sp.spacing_nodes(Z_BOT, Z_TOP, [(fine['z'][0], fine['z'][1], step)], grow=0.05)
    return th, z


def coarse_trunk(name, nodes=None):
    th, z = nodes or trunk_nodes(True)
    P = trunk_P(th[:-1][None, :], z[:, None])
    mesh, _ = sp.grid_mesh(name, P, th / (2 * math.pi), (z - Z_BOT) / TEXEL_M)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def dense_trunk(name, height, depth, gt_mat, fine):
    th, z = trunk_nodes(False, fine)
    u = th / (2 * math.pi)
    v = (z - Z_BOT) / TEXEL_M
    P, N = trunk_PN(th[:-1][None, :], z[:, None])
    h = sp.sample_height(height, np.broadcast_to(u[:-1][None, :], P.shape[:2]), np.broadcast_to(v[:, None], P.shape[:2]))
    P = P - N * ((1.0 - h) * depth)[..., None]
    mesh, _ = sp.grid_mesh(name, P, u, v)
    mesh.materials.append(gt_mat)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    log(f'GT {name}: {P.shape[0]} x {P.shape[1]} nodes, {(P.shape[0] - 1) * P.shape[1]:,} quads, depth {depth * 1000:.1f} mm')
    return obj


# ------------------------------------------------------------------------
#    Materials
# ------------------------------------------------------------------------


def bark_material():
    img = bpy.data.images.load(os.path.join(HERO_DIR, f'{HERO}_diff_4k.jpg'))
    mat = bpy.data.materials.new('pine_bark')
    mat.use_nodes = True
    nt = mat.node_tree
    tex = nt.nodes.new('ShaderNodeTexImage')
    tex.image = img
    nt.links.new(nt.nodes.new('ShaderNodeTexCoord').outputs['UV'], tex.inputs['Vector'])
    nt.links.new(tex.outputs['Color'], nt.nodes['Principled BSDF'].inputs['Base Color'])
    return mat, tex


def generate_hewn(obj, mat, color_node, sun, steps=64):
    addon, module_pom, utils = sp.load_addon()
    props = types.SimpleNamespace(depth=DEPTH, quality_enum='HIGH', tile_bool=True, invert_bool=False,
                                  normal_enum='AUTO', light=sun, relief_shadows_bool=True)
    bpy.context.view_layer.objects.active = obj
    found, disp, notes = module_pom.find_maps(mat, color_node)
    color_pixels = utils.image_to_array(color_node.image)
    size = module_pom.texture_size(obj, color_node)
    maps, depth = addon.existing_maps(mat, color_pixels, size, found, disp, notes, props)
    pom = module_pom.generate(obj, mat, color_node, maps, depth=depth, quality='HIGH', tile=True, light=sun,
                              relief_shadows=True)
    pom.inputs['Steps'].default_value = steps
    log('Hewn maps :', '; '.join(notes), f'| depth {depth} | texture size {size:.4f} m')
    return pom, depth


def plain_bark_material(base_mat_img):
    """Cheap bark for the background trunks : colour + bump from the height map (no Hewn)."""
    mat = bpy.data.materials.new('bark_bg')
    mat.use_nodes = True
    nt = mat.node_tree
    G = sp.Graph(nt)
    uv = G.node('ShaderNodeTexCoord').outputs['UV']
    col = G.image(base_mat_img, uv)
    himg = sp.load_data(os.path.join(BARK, 'pine_bark_disp_4k.png'))
    himg.scale(2048, 2048)
    hh = G.image(himg, uv)
    bump = G.node('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 1.0
    bump.inputs['Distance'].default_value = 0.05
    G.feed(bump, 'Height', hh)
    bsdf = nt.nodes['Principled BSDF']
    nt.links.new(col, bsdf.inputs['Base Color'])
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    bsdf.inputs['Roughness'].default_value = 0.85
    return mat


def ground_material(cam_xy):
    mat = bpy.data.materials.new('forest_floor')
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    G = sp.Graph(nt)
    name = 'forrest_ground_03'
    img_c = bpy.data.images.load(os.path.join(GROUND, f'{name}_diff_4k.jpg'))
    img_h = sp.load_data(os.path.join(GROUND, f'{name}_disp_4k.png'))
    img_h.scale(2048, 2048)
    img_r = sp.load_data(os.path.join(GROUND, f'{name}_rough_4k.jpg'))
    img_r.scale(2048, 2048)
    P = G.node('ShaderNodeTexCoord').outputs['Object']
    pa = G.mapping(P, 1 / 2.0)
    pb = G.mapping(P, 1 / 2.6, 0.7, (0.31, 0.17, 0.0))
    w = G.smooth(G.noise(P, 0.35, 1.0), 0.40, 0.60)
    col = G.mix(w, G.image(img_c, pa), G.image(img_c, pb), color=True)
    hgt = G.mix(w, G.image(img_h, pa, cubic=True), G.image(img_h, pb, cubic=True))
    rgh = G.mix(w, G.split(G.image(img_r, pa))[0], G.split(G.image(img_r, pb))[0])
    # macro variation : humus-dark patches, a little moss, damp ; and darker where occluded (trunk feet, roots)
    n1 = G.noise(P, 0.45, 3.0, 0.55)
    n2 = G.noise(P, 1.3, 4.0, 0.6, offset=(7.1, 2.3, 0.0))
    dark = G.smooth(n1, 0.35, 0.65, 1.0, 0.45)
    moss_w = G.smooth(G.noise(P, 0.30, 2.0, 0.5, offset=(3.3, 9.1, 0.0)), 0.50, 0.66)
    gam = G.node('ShaderNodeGamma')
    G.feed(gam, 'Color', col)
    gam.inputs['Gamma'].default_value = 1.7
    hs = G.node('ShaderNodeHueSaturation')
    hs.inputs['Saturation'].default_value = 0.55
    hs.inputs['Value'].default_value = 1.5
    nt.links.new(gam.outputs['Color'], hs.inputs['Color'])
    col = hs.outputs['Color']
    tinted = G.vmath('MULTIPLY', col, (0.66, 0.63, 0.60))
    tinted = G.vmath('SCALE', tinted, None, scale=dark)
    moss_col = G.vmath('MULTIPLY', col, (0.30, 0.42, 0.14))
    base = G.mix(G.math('MULTIPLY', moss_w, 0.8), tinted, moss_col, color=True)
    ao = G.node('ShaderNodeAmbientOcclusion', samples=8, only_local=False)
    ao.inputs['Distance'].default_value = 0.8
    G.feed(ao, 'Color', base)
    base = ao.outputs['Color']
    # the forest floor's relief : broad undulations, mounds of litter, hollows (true displacement, adaptive)
    undul = G.math('MULTIPLY', G.math('SUBTRACT', G.noise(P, 0.35, 2.0, 0.5, offset=(1.9, 4.4, 0.0)), 0.5), 0.34)
    mounds = G.math('MULTIPLY', G.math('SUBTRACT', G.noise(P, 1.6, 5.0, 0.6, offset=(8.0, 1.0, 0.0)), 0.5), 0.12)
    needles = G.math('MULTIPLY', G.math('SUBTRACT', hgt, 0.5), 0.012)
    height_m = G.math('ADD', G.math('ADD', undul, mounds), needles)
    disp = G.node('ShaderNodeDisplacement', space='OBJECT')
    disp.inputs['Midlevel'].default_value = 0.0
    disp.inputs['Scale'].default_value = 1.0
    G.feed(disp, 'Height', height_m)
    hgt = G.math('MULTIPLY', hgt, 1.0)
    bump = G.node('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 1.0
    bump.inputs['Distance'].default_value = 0.035
    G.feed(bump, 'Height', hgt)
    bsdf = G.node('ShaderNodeBsdfPrincipled')
    G.feed(bsdf, 'Base Color', base)
    G.feed(bsdf, 'Roughness', G.math('MULTIPLY', rgh, 1.0, clamp=True))
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    out = G.node('ShaderNodeOutputMaterial')
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    nt.links.new(disp.outputs['Displacement'], out.inputs['Displacement'])
    mat.displacement_method = 'DISPLACEMENT'
    return mat


def make_ground(cam_xy):
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=200, y_subdivisions=200, size=120.0)
    g = bpy.context.object
    g.name = 'ground'
    g.location = (0, 20, 0)
    for p in g.data.polygons:
        p.use_smooth = True
    mod = g.modifiers.new('adaptive', 'SUBSURF')
    mod.subdivision_type = 'SIMPLE'
    mod.use_adaptive_subdivision = True
    mod.adaptive_pixel_size = 1.0
    bpy.context.scene.cycles.dicing_rate = 2.5
    bpy.context.scene.cycles.max_subdivisions = 12
    g.data.materials.append(ground_material(cam_xy))
    return g


# ------------------------------------------------------------------------
#    World, fog, sun
# ------------------------------------------------------------------------


def sun_direction():
    az, el = math.radians(SUN_AZ), math.radians(SUN_EL)
    return Vector((math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)))


GREEN_HDRI = os.path.join(WORK, 'hdri', 'ref', 'sunset_forest_4k.hdr')
GREEN_U0 = 0.70               # longitude of sunset_forest's pine slope with blueberry shrubs (its 'a60' view) : put ahead of the hook camera
HOOK_AZ = 72.0                # deg, azimuth of the hook camera's view direction


CANOPY_T = (0.55, 1.0, 0.35)    # visible-band transmittance of a leaf canopy, relative (peaks in green ; chlorophyll absorbs red and blue)


def make_world(sundir, strength=1.0, glow=14.0, backdrop='green', green_gain=3.0, disc=0.0, canopy=0.0):
    """backdrop 'misty' : misty_pines only (the v2 look). 'green' : sunset_forest (a real pine forest with a green shrub layer)
    blended in away from the sun, misty_pines kept round the sun so the haze behind the trunk is as bright as before.
    disc : radiance of a camera-only sun disc (so the sun is visible in the payoff shot; lighting comes from the lamp)."""
    scene = bpy.context.scene
    world = bpy.data.worlds.new('World')
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    G = sp.Graph(nt)
    img = bpy.data.images.load(HDRI)
    rot = (0.5 - HDRI_BRIGHT_U) * 2 * math.pi - math.radians(SUN_AZ)
    d = G.node('ShaderNodeTexCoord').outputs['Generated']
    env = G.node('ShaderNodeTexEnvironment', image=img, interpolation='Linear')
    G.feed(env, 'Vector', G.mapping(d, 1.0, rot))
    nd = G.vmath('NORMALIZE', d)
    zdir = G.split(nd)[2]
    top = G.smooth(zdir, 0.12, 0.65, 1.0, 0.10)     # the canopy hides most of the sky : the HDRI is dimmed overhead
    misty = G.vmath('SCALE', env.outputs['Color'], None, scale=G.math('MULTIPLY', top, strength))
    hdr = misty
    if backdrop == 'green':
        gimg = bpy.data.images.load(GREEN_HDRI)
        grot = -(GREEN_U0 - 0.5) * 2 * math.pi - math.radians(HOOK_AZ)
        genv = G.node('ShaderNodeTexEnvironment', image=gimg, interpolation='Linear')
        G.feed(genv, 'Vector', G.mapping(d, 1.0, grot))
        green = G.vmath('SCALE', genv.outputs['Color'], None, scale=G.math('MULTIPLY', top, strength * green_gain))
        cs = G.vmath('DOT_PRODUCT', nd, tuple(sundir))
        wm = G.smooth(cs, math.cos(math.radians(78)), math.cos(math.radians(42)))
        hdr = G.mix(wm, green, misty, color=True)
    if canopy > 0:
        # sky light that reaches the forest has been through leaves : green-filtered overhead, so shadows and the fog's ambient get
        # green bounce from the light itself (no colour grade). Weight = elevation of the sky direction.
        wc = G.smooth(zdir, 0.08, 0.6, 0.0, canopy)
        lpc = G.node('ShaderNodeLightPath')
        wc = G.math('MULTIPLY', wc, G.math('SUBTRACT', 1.0, lpc.outputs['Is Camera Ray']))   # the visible sky is not green-filtered
        ct = G.vmath('ADD', (1.0, 1.0, 1.0), G.vmath('SCALE', (CANOPY_T[0] - 1, CANOPY_T[1] - 1, CANOPY_T[2] - 1), None, scale=wc))
        hdr = G.vmath('MULTIPLY', hdr, ct)
    # a soft hazy sun : forward-peaked glow round the sun direction (the mist's own scattering is added by the volume)
    dot = G.vmath('DOT_PRODUCT', nd, tuple(sundir))
    g1 = G.math('POWER', G.math('MAXIMUM', dot, 0.0), 220.0)
    g2 = G.math('POWER', G.math('MAXIMUM', dot, 0.0), 18.0)
    gl = G.math('ADD', G.math('MULTIPLY', g1, glow), G.math('MULTIPLY', g2, glow * 0.045))
    glow_c = G.vmath('SCALE', SUN_COLOR, None, scale=gl)
    col = G.vmath('ADD', hdr, glow_c)
    if disc > 0:
        # camera-only sun disc (angular radius ~0.6 deg) : does not light anything, the sun lamp does
        g0 = G.math('POWER', G.math('MAXIMUM', dot, 0.0), 14000.0)
        lp = G.node('ShaderNodeLightPath')
        dsc = G.vmath('SCALE', SUN_COLOR, None, scale=G.math('MULTIPLY', G.math('MULTIPLY', g0, lp.outputs['Is Camera Ray']), disc))
        col = G.vmath('ADD', col, dsc)
    bg = G.node('ShaderNodeBackground')
    G.feed(bg, 'Color', col)
    out = G.node('ShaderNodeOutputWorld')
    nt.links.new(bg.outputs['Background'], out.inputs['Surface'])
    world.cycles.sampling_method = 'MANUAL'
    world.cycles.sample_map_resolution = 2048
    return world


def make_fog(density, center_xy, scale_len, height_len, aniso, patchy=0.0, ground=0.0):
    """Fog : a big box with a procedural scattering volume : dense round 'center_xy', thinning out with the horizontal
    distance (scale_len) and the height (height_len), with a slow noise for the streakiness of mist."""
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    box = bpy.context.object
    box.name = 'fog'
    box.scale = (260.0, 260.0, 60.0)
    box.location = (center_xy[0], center_xy[1], 28.0)
    mat = bpy.data.materials.new('fog')
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    G = sp.Graph(nt)
    P = G.node('ShaderNodeTexCoord').outputs['Object']
    x, y, z = G.split(P)
    # object coords : box is 1 unit, so go through world space instead
    nw = G.node('ShaderNodeNewGeometry')
    x, y, z = G.split(nw.outputs['Position'])
    dx = G.math('SUBTRACT', x, center_xy[0])
    dy = G.math('SUBTRACT', y, center_xy[1])
    d2 = G.math('ADD', G.math('MULTIPLY', dx, dx), G.math('MULTIPLY', dy, dy))
    fall = G.math('EXPONENT', G.math('MULTIPLY', d2, -1.0 / (scale_len * scale_len)))
    zc = G.math('MAXIMUM', z, 0.0)
    hfall = G.math('EXPONENT', G.math('MULTIPLY', zc, -1.0 / height_len))
    # several scales of noise : big banks, mid streaks, fine wisps ; and thin horizontal layers (z stretched)
    nz = G.noise(nw.outputs['Position'], 0.12, 2.0, 0.55)
    cxyz = G.node('ShaderNodeCombineXYZ')
    G.feed(cxyz, 'X', G.math('MULTIPLY', x, 0.07))
    G.feed(cxyz, 'Y', G.math('MULTIPLY', y, 0.07))
    G.feed(cxyz, 'Z', G.math('MULTIPLY', z, 0.9))
    nzl = G.noise(cxyz.outputs['Vector'], 1.0, 2.0, 0.5, offset=(3.0, 8.0, 1.0))
    streak = G.math('ADD', 0.30, G.math('ADD', G.math('MULTIPLY', nz, 0.85), (G.math('MULTIPLY', nzl, 0.7) if not os.environ.get('FOG_NOLAYER') else 0.35)))
    base = G.math('MULTIPLY', G.math('MULTIPLY', fall, hfall), G.math('MULTIPLY', streak, density * 0.95))
    if patchy > 0:
        # patchy mist : banks and clear pockets (large-scale noise, contrast pushed) + a ground-hugging layer
        n2 = G.noise(nw.outputs['Position'], 0.045, 3.0, 0.55, offset=(11.0, 3.0, 0.0))
        bank = G.smooth(n2, 0.30, 0.70, 1.0 - patchy, 1.0 + 1.6 * patchy)
        base = G.math('MULTIPLY', base, bank)
    if ground > 0:
        gl = G.math('MULTIPLY', G.math('EXPONENT', G.math('MULTIPLY', zc, -1.0 / 0.9)), G.math('MULTIPLY', fall, ground))
        n3 = G.noise(nw.outputs['Position'], 0.25, 2.0, 0.5, offset=(4.0, 9.0, 1.0))
        gl = G.math('MULTIPLY', gl, G.math('ADD', 0.35, G.math('MULTIPLY', n3, 1.0)))
        base = G.math('ADD', base, gl)
    dens = base
    vs = G.node('ShaderNodeVolumeScatter')
    G.feed(vs, 'Density', dens)
    vs.inputs['Anisotropy'].default_value = aniso
    # distance colour shift : warm (slightly golden) haze near the lens, cooler / bluer far away
    lp = G.node('ShaderNodeLightPath')
    fdist = G.smooth(lp.outputs['Ray Length'], 4.0, 70.0)
    # NOTE : a camera-distance warm->cool colour shift (Ray Length) was tried : +30 % render time, so it is off by default (FOG_COL=1)
    if not os.environ.get('FOG_COL'):
        vs.inputs['Color'].default_value = (0.91, 0.945, 1.0, 1.0)
    else:
        G.feed(vs, 'Color', G.mix(fdist, (1.0, 0.95, 0.86, 1.0), (0.80, 0.90, 1.0, 1.0), color=True))
    out = G.node('ShaderNodeOutputMaterial')
    nt.links.new(vs.outputs['Volume'], out.inputs['Volume'])
    box.data.materials.append(mat)
    box.visible_shadow = False
    return box


# ------------------------------------------------------------------------
#    Cameras
# ------------------------------------------------------------------------

CAMERAS = {
    # loc, target (None = computed), lens (mm), roll (deg, + = clockwise on screen), f-stop, shift (x, y)
    'hook': dict(loc=(-1.5, -5.0, 0.85), target=(0.1, 0.0, 1.5), lens=30.0, roll=0.0, fstop=3.2, res=(1920, 1080),
                 shift=(0.0, 0.0)),
    # the limb of the trunk at height z_look, seen from 1.65 m ; rolled so that it crosses the frame diagonally
    'edge': dict(loc=(0.85, -1.55, 1.75), z_look=1.95, lens=85.0, roll=-24.0, fstop=9.0, res=(1920, 1080),
                 shift=(0.0, 0.0)),
    # wide payoff : the hero trunk right of centre, the low sun just left of it, shafts through the mist, canopy overhead
    'payoff': dict(loc=(3.1, -8.5, 1.4), target=(3.1, 1.5, 2.45), lens=24.0, roll=0.0, fstop=5.6, res=(1920, 1080),
                   shift=(0.0, 0.0), focus=(0.0, 0.0, 1.5), disc=200.0),
}


def limb_point(cam_loc, z, side=+1):
    """Point of the trunk's silhouette at height z as seen from cam_loc (horizontal tangent) : side +1 = right limb."""
    th = np.linspace(-math.pi, math.pi, 4001)
    P, N = trunk_PN(th, np.full_like(th, z))
    to_cam = np.array(cam_loc) - P
    to_cam[:, 2] = 0
    s = np.einsum('ij,ij->i', N[:, :2], to_cam[:, :2]) / np.linalg.norm(to_cam[:, :2], axis=1)
    # the silhouette : s crosses zero ; the right limb is where the crossing goes from visible (s>0) to hidden clockwise
    idx = np.nonzero(np.sign(s[:-1]) != np.sign(s[1:]))[0]
    best = None
    for i in idx:
        p = P[i]
        # a limb is "right" when the visible side (s>0) lies to its left in the image : s goes + -> - as theta grows
        # (ccw seen from above) at the right limb for a camera looking towards +y
        if side > 0 and s[i] > 0 and s[i + 1] <= 0:
            best = P[i]
        if side < 0 and s[i] <= 0 and s[i + 1] > 0:
            best = P[i]
    return best


def make_camera(shot, res=None):
    scene = bpy.context.scene
    c = CAMERAS[shot]
    res = tuple(res or c['res'])
    data = bpy.data.cameras.new('Camera')
    cam = bpy.data.objects.new('Camera', data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    loc = Vector(c['loc'])
    target = Vector(c['target']) if c.get('target') else Vector(limb_point(c['loc'], c['z_look']))
    data.lens = c['lens']
    data.sensor_fit = 'AUTO'
    data.sensor_width = 36.0
    data.shift_x, data.shift_y = c['shift']
    data.clip_start, data.clip_end = 0.05, 20000.0
    q = (target - loc).to_track_quat('-Z', 'Y')
    q = q @ Quaternion((0, 0, 1), math.radians(-c['roll']))
    cam.rotation_mode = 'QUATERNION'
    cam.rotation_quaternion = q
    cam.location = loc
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    bpy.context.view_layer.update()
    data.dof.use_dof = False
    cam['target'] = list(target)
    return cam, c


def project(cam, pts):
    """(n, 3) world points -> (n, 2) pixel coordinates (x right, y down) and depth, for the current render size."""
    scene = bpy.context.scene
    w, h = scene.render.resolution_x, scene.render.resolution_y
    M = np.array(cam.matrix_world.inverted())
    p = np.c_[pts, np.ones(len(pts))] @ M.T
    d = cam.data
    sw = d.sensor_width
    f = d.lens / sw * w
    x = f * p[:, 0] / -p[:, 2] + w / 2 - d.shift_x * w
    y = -f * p[:, 1] / -p[:, 2] + h / 2 + d.shift_y * w
    return np.c_[x, y], -p[:, 2]


# ------------------------------------------------------------------------
#    Scene
# ------------------------------------------------------------------------


def setup_render(res, samples, denoise, threshold, mode):
    scene = bpy.context.scene
    sp.setup_render(res, samples, denoise, threshold, mode)
    c = scene.cycles
    c.volume_bounces = 1
    c.volume_step_rate = 1.0
    c.volume_max_steps = 512
    c.sample_clamp_indirect = 6.0
    # profiling knob (look-dev only) : GREEN_PROF="transparent_max_bounces=8,volume_step_rate=2" overrides cycles settings
    import os
    for kv in filter(None, os.environ.get('GREEN_PROF', '').split(',')):
        k, v = kv.split('=')
        setattr(c, k, type(getattr(c, k))(float(v)) if not isinstance(getattr(c, k), bool) else bool(int(v)))
        print('[scene_tree] GREEN_PROF', k, getattr(c, k))


# (x, y, radius at 1.3 m, lean deg x, lean deg y) : kept off the direct backdrop of the main trunk's right limb
BG_SPEC = [(-3.4, 6.0, 0.17, 1.0, -0.4), (-6.2, 12.0, 0.22, -0.8, 0.5), (4.6, 9.0, 0.19, 0.5, 0.8), (8.3, 15.0, 0.25, -1.1, 0.3),
           (-1.4, 21.0, 0.2, 0.4, 0.2), (-9.5, 19.0, 0.18, 1.4, -0.6), (2.9, 27.0, 0.21, -0.3, 0.4), (-4.2, 31.0, 0.23, 0.9, 0.0),
           (10.5, 25.0, 0.2, 0.2, -0.5), (-12.5, 8.0, 0.2, 0.7, 0.9), (13.0, 7.0, 0.21, -0.6, 0.2), (-6.8, 40.0, 0.24, 0.3, 0.5),
           (6.0, 38.0, 0.22, -0.5, -0.2), (0.0, 46.0, 0.25, 0.0, 0.0)]


def background_trunks(bark_img, rng):
    mat = plain_bark_material(bark_img)
    spec = BG_SPEC
    objs = []
    n_th, zs = 96, np.concatenate([np.linspace(-0.3, 3, 24), np.linspace(3.4, 24, 22)])
    th = -math.pi + 2 * math.pi * np.arange(n_th + 1) / n_th
    for i, (x, y, r, lx, ly) in enumerate(spec):
        ph = rng.uniform(0, 6.28, 3)
        zz = zs[None, :]
        t = th[:-1][:, None]
        rr = r * (1 - 0.014 * np.maximum(zz, 0)) * (1 + 0.03 * np.sin(2 * t + ph[0]) + 0.02 * np.sin(3 * t + ph[1] + 0.3 * zz))
        rr = rr + 0.5 * r * np.exp(-np.maximum(zz, 0) / 0.5) * (0.5 + 0.5 * np.cos(4 * t + ph[2])) ** 2
        P = np.stack([x + math.tan(math.radians(lx)) * zz + rr * np.cos(t), y + math.tan(math.radians(ly)) * zz + rr * np.sin(t),
                      zz + 0 * t], -1).transpose(1, 0, 2)
        rotu = rng.uniform(0, 1)
        mesh, _ = sp.grid_mesh(f'bg_{i}', P, th / (2 * math.pi) * (2 * math.pi * r / TEXEL_M * 1.0) / (0.33 * 2 * math.pi / TEXEL_M) + rotu,
                               (zs - Z_BOT) / TEXEL_M * 1.0 + rng.uniform(0, 1))
        mesh.materials.append(mat)
        o = bpy.data.objects.new(f'bg_{i}', mesh)
        bpy.context.scene.collection.objects.link(o)
        objs.append(o)
    return objs


def fallen_logs(bark_img):
    mat = plain_bark_material(bark_img)
    objs = []
    # (x0, y0, yaw deg, length, radius, tilt deg) : branches that came down, half sunk in the litter
    for i, (x, y, yaw, L, r, tilt) in enumerate(((-1.7, -2.6, 28, 3.4, 0.055, 3), (1.6, -3.1, 160, 2.6, 0.04, 2), (-0.2, 2.8, 70, 4.2, 0.07, 4),
                                                 (2.8, 1.2, 12, 2.1, 0.035, 1), (-2.6, 0.9, 110, 3.0, 0.05, 3))):
        t = np.linspace(0, 1, 40)
        th = -math.pi + 2 * math.pi * np.arange(17) / 16
        rr = r * (1 - 0.35 * t) * np.sqrt(np.clip(1 - (2 * t - 1) ** 10, 0.0, 1.0)) * (1 + 0.08 * np.sin(11 * t + i))
        yw, tl = math.radians(yaw), math.radians(tilt)
        c = np.stack([x + L * t * math.cos(yw), y + L * t * math.sin(yw), r * 0.15 + L * t * math.tan(tl) * 0.1 + 0.03 * np.sin(5 * t + i)], -1)
        P = np.stack([c[:, 0][None, :] - rr[None, :] * np.sin(th[:-1])[:, None] * math.sin(yw),
                      c[:, 1][None, :] + rr[None, :] * np.sin(th[:-1])[:, None] * math.cos(yw),
                      c[:, 2][None, :] + rr[None, :] * np.cos(th[:-1])[:, None]], -1).transpose(1, 0, 2)
        mesh, _ = sp.grid_mesh(f'log_{i}', P, th / (2 * math.pi) * 0.12 * 1.0, t * L / TEXEL_M)
        mesh.materials.append(mat)
        o = bpy.data.objects.new(f'log_{i}', mesh)
        bpy.context.scene.collection.objects.link(o)
        objs.append(o)
    return objs


def fine_region_for(cam, margin_px=140, step_mm=0.6):
    """theta / z box of the trunk that falls inside the camera frame (+ margin) : where the dense GT mesh is fine."""
    scene = bpy.context.scene
    w, h = scene.render.resolution_x, scene.render.resolution_y
    th = np.linspace(-math.pi, math.pi, 1440)
    z = np.linspace(Z_BOT, 12.0, 1500)
    TH, ZZ = np.meshgrid(th, z)
    P, N = trunk_PN(TH.ravel(), ZZ.ravel())
    xy, depth = project(cam, P)
    facing = np.einsum('ij,ij->i', N, np.array(cam.location)[None, :] - P) > -0.35 * np.linalg.norm(
        np.array(cam.location)[None, :] - P, axis=1)
    ok = (xy[:, 0] > -margin_px) & (xy[:, 0] < w + margin_px) & (xy[:, 1] > -margin_px) & (xy[:, 1] < h + margin_px) & facing & (depth > 0)
    tt, zz = TH.ravel()[ok], ZZ.ravel()[ok]
    # theta box on the circle : take the arc around the mean direction
    mean = math.atan2(np.sin(tt).mean(), np.cos(tt).mean())
    dth = np.angle(np.exp(1j * (tt - mean)))
    return dict(theta=(mean + float(dth.min()) - 0.03, mean + float(dth.max()) + 0.03),
                z=(float(zz.min()) - 0.03, float(zz.max()) + 0.03), step_mm=step_mm)


def build_scene(args):
    scene = bpy.context.scene
    _, module_pom, _ = sp.load_addon()
    cam_cfg = CAMERAS[args.shot]
    res = args.res or cam_cfg['res']
    setup_render(res, args.samples, args.denoise, args.threshold, args.mode)
    sundir = sun_direction()
    cam, c = make_camera(args.shot, res)
    out = dict(cam=cam, sun_dir=sundir)
    beauty = args.mode == 'beauty'
    # the sun : a real lamp (energy), whose direction also drives Hewn's relief shadows
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy = args.sun if beauty else 0.0
    sun.data.color = SUN_COLOR
    sun.data.angle = math.radians(0.9)
    if beauty and args.rake > 0 and args.shot == 'edge':
        # a soft raking light across the bark face near the limb (a gap in the canopy on the camera's right) :
        # near-normal on the limb, grazing on the bark that faces the camera, so the relief reads as shape
        lp_ = Vector(limb_point(c['loc'], c['z_look'], +1))
        _, n_ = trunk_PN(np.array([math.atan2(lp_.y - 0, lp_.x - 0)]), np.array([c['z_look']]))
        n_ = Vector(n_[0]); view_ = (lp_ - Vector(c['loc'])).normalized()
        L_ = (0.9 * n_ - 0.25 * view_ + Vector((0, 0, 0.35))).normalized()
        rk = bpy.data.objects.new('rake', bpy.data.lights.new('rake', 'SUN'))
        rk.data.energy = args.rake; rk.data.color = (0.92, 0.97, 1.0); rk.data.angle = math.radians(12)
        rk.rotation_euler = L_.to_track_quat('Z', 'Y').to_euler()
        scene.collection.objects.link(rk)
        log('rake light from', tuple(round(v, 3) for v in L_), 'energy', args.rake)
    sun.rotation_euler = sundir.to_track_quat('Z', 'Y').to_euler()
    scene.collection.objects.link(sun)
    bpy.context.view_layer.update()
    if beauty:
        make_world(sundir, strength=args.world, glow=args.glow, backdrop=args.backdrop, green_gain=args.green_gain, disc=args.disc or c.get('disc', 0.0), canopy=args.canopy)
    else:
        w = bpy.data.worlds.new('World')
        scene.world = w
    mat, tex = bark_material()
    proto = coarse_trunk('trunk_proto')
    proto.data.materials.append(mat)
    t0 = time.time()
    pom, depth = generate_hewn(proto, mat, tex, sun, args.steps)
    log(f'Hewn generated in {time.time() - t0:.1f} s ; trunk {len(proto.data.polygons):,} quads')
    bpy.context.view_layer.update()
    out.update(mat=mat, pom=pom, depth=depth)
    if args.version == 'hewn':
        trunk = proto
    elif args.version == 'plain':
        trunk = coarse_trunk('trunk_plain')
        trunk.data.materials.append(mat)
        module_pom.bake_surface_attributes(trunk.data)
        trunk.data.attributes.remove(trunk.data.attributes['pom_II'])
        bpy.data.objects.remove(proto)
    elif args.version == 'gt':
        height = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)
        gt_mat = sp.gt_material(mat)
        fine = fine_region_for(cam, step_mm=args.fine_step)
        log('GT fine region theta (deg)', [round(math.degrees(a), 1) for a in fine['theta']], 'z', [round(a, 2) for a in fine['z']])
        trunk = dense_trunk('trunk_gt', height, depth, gt_mat, fine)
        bpy.data.objects.remove(proto)
    trunk.name = f'trunk_{args.version}'
    out['trunk'] = trunk
    if beauty:
        rng = np.random.default_rng(4)
        if args.floor == 'v3' and args.trees == 'real':
            import forest_floor, forest_life
            out['bg'] = []
        else:
            out['bg'] = background_trunks(tex.image, rng)
        if args.floor == 'v3':
            import forest_floor, forest_life
            t0 = time.time()
            trunks = [(0.0, 0.0, 0.5)]
            if args.trees == 'real':
                foot_avoid = []
                out['trees'] = forest_life.real_trees(BG_SPEC, rng, foot_avoid)
                cams0 = {}
                for name, cc in CAMERAS.items():
                    if name == 'edge':
                        cams0[name] = (cc['loc'][0], cc['loc'][1], 107.0, 24.0, 22.0)
                    else:
                        tg = np.array(cc['target'][:2]) - np.array(cc['loc'][:2])
                        cams0[name] = (cc['loc'][0], cc['loc'][1], math.degrees(math.atan2(tg[1], tg[0])),
                                       math.degrees(math.atan(18.0 / cc['lens'])) + 8.0, 38.0)
                out['trees'] += forest_life.extra_trees(args.extra_trees, rng, foot_avoid, cams0)
                trunks += [(a[0], a[1], max(0.2, a[2] - 0.3)) for a in foot_avoid]
            else:
                foot_avoid = []
                for o in out['bg']:
                    co = np.empty(len(o.data.vertices) * 3)
                    o.data.vertices.foreach_get('co', co)
                    co = co.reshape(-1, 3)
                    foot = co[co[:, 2] < 0.3]
                    ctr = foot[:, :2].mean(0)
                    rr = float(np.linalg.norm(foot[:, :2] - ctr, axis=1).max())
                    foot_avoid.append((float(ctr[0]), float(ctr[1]), rr + 0.15))
                    trunks.append((float(ctr[0]), float(ctr[1]), rr))
            eco = forest_life.Eco(trunks, SUN_AZ, SUN_EL)
            mask_path = eco.save_masks(os.path.join(WORK, 'green_masks', 'ground_masks.png'))
            out['ground'] = forest_life.make_ground(sp, mask_path)
            cams = {}
            for name, cc in CAMERAS.items():
                if name == 'edge':
                    yaw, hf, rr = 107.0, 24.0, 22.0
                    cams[name] = (cc['loc'][0], cc['loc'][1], yaw, hf, rr)
                    continue
                tgt = np.array(cc['target'][:2]) - np.array(cc['loc'][:2])
                yaw = math.degrees(math.atan2(tgt[1], tgt[0]))
                hf = math.degrees(math.atan(18.0 / cc['lens'])) + 8.0
                cams[name] = (cc['loc'][0], cc['loc'][1], yaw, hf, 38.0)
            placed = forest_life.populate(sp, eco, cams, (0.0, 0.0), foot_avoid, budget=args.budget)
            out['eco'] = eco
            log(f'forest floor v3 in {time.time() - t0:.1f} s : {placed}')
        elif args.floor == 'v2':
            import forest_floor
            avoid = [(0.0, 0.0, 0.55)]
            for o in out['bg']:
                co = np.empty(len(o.data.vertices) * 3)
                o.data.vertices.foreach_get('co', co)
                co = co.reshape(-1, 3)
                foot = co[co[:, 2] < 0.3]
                ctr = foot[:, :2].mean(0)
                avoid.append((float(ctr[0]), float(ctr[1]), float(np.linalg.norm(foot[:, :2] - ctr, axis=1).max()) + 0.15))
            t0 = time.time()
            out['ground'], placed = forest_floor.build(sp, c['loc'][:2], (0.1, 0.0), avoid)
            log(f'forest floor v2 in {time.time() - t0:.1f} s : {placed}')
        else:
            out['ground'] = make_ground((c['loc'][0], c['loc'][1]))
            out['logs'] = fallen_logs(tex.image)
        make_fog(args.fog, (0.0, -2.0), args.fog_scale, args.fog_height, args.aniso, args.patchy, args.ground_mist)
    if args.dof:
        cam.data.dof.use_dof = True
        cam.data.dof.aperture_fstop = c['fstop']
        fp = Vector(cam['target']) if args.shot == 'edge' else Vector(c.get('focus', (0.0, -0.3, 1.5)))
        cam.data.dof.focus_distance = (cam.matrix_world.translation - fp).length
    return out


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--shot', default='hook', choices=sorted(CAMERAS))
    ap.add_argument('--version', default='hewn', choices=('plain', 'hewn', 'gt'))
    ap.add_argument('--mode', default='beauty', choices=('beauty', 'alpha'))
    ap.add_argument('--res', type=lambda v: tuple(int(x) for x in v.lower().split('x')), default=None)
    ap.add_argument('--samples', type=int, default=256)
    ap.add_argument('--threshold', type=float, default=0.01)
    ap.add_argument('--denoise', default='oidn', choices=('none', 'oidn', 'oidn_rgb'))
    ap.add_argument('--world', type=float, default=0.5)
    ap.add_argument('--glow', type=float, default=10.0)
    ap.add_argument('--sun', type=float, default=8.0)
    ap.add_argument('--fog', type=float, default=0.006)
    ap.add_argument('--fog-scale', type=float, default=40.0)
    ap.add_argument('--fog-height', type=float, default=7.0)
    ap.add_argument('--aniso', type=float, default=0.55)
    ap.add_argument('--flare', default='soft', choices=('soft', 'sharp'))
    ap.add_argument('--floor', default='v3', choices=('v1', 'v2', 'v3'))
    ap.add_argument('--backdrop', default='green', choices=('misty', 'green'))
    ap.add_argument('--green-gain', type=float, default=4.0)
    ap.add_argument('--disc', type=float, default=0.0, help='camera-only sun disc radiance (payoff shot)')
    ap.add_argument('--trees', default='real', choices=('real', 'tubes'))
    ap.add_argument('--budget', type=float, default=0.7, help='scales the number of plants (0.3 = quick previews)')
    ap.add_argument('--patchy', type=float, default=0.5)
    ap.add_argument('--extra-trees', type=int, default=10)
    ap.add_argument('--canopy', type=float, default=1.0, help='green filtering of the overhead sky light (0..1)')
    ap.add_argument('--ground-mist', type=float, default=0.01)
    ap.add_argument('--rake', type=float, default=0.0, help='edge shot : strength of a soft side light raking the bark')
    ap.add_argument('--steps', type=int, default=64)
    ap.add_argument('--fine-step', type=float, default=0.6)
    ap.add_argument('--dof', action='store_true', default=True)
    ap.add_argument('--no-dof', dest='dof', action='store_false')
    ap.add_argument('--exposure', type=float, default=0.2)
    ap.add_argument('--look', default='AgX - Medium High Contrast')
    ap.add_argument('--border', default=None)
    ap.add_argument('--out', required=True)
    ap.add_argument('--display', default=None)
    ap.add_argument('--cam-json', default=None)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    global FLARE
    FLARE = args.flare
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
    log(f'scene built in {time.time() - t0:.1f} s : {scene.render.resolution_x}x{scene.render.resolution_y}, {args.samples} spp')
    t1 = time.time()
    sp.write_exr(args.out)
    dt = time.time() - t1
    log(f'render {dt:.1f} s')
    if args.mode == 'beauty':
        sp.export_display(args.out, args.display or os.path.splitext(args.out)[0] + '.jpg')
    if args.cam_json:
        sp.camera_json(out['cam'], args.cam_json, {
            'shot': args.shot, 'version': args.version, 'roll_deg': CAMERAS[args.shot]['roll'],
            'look_at': list(out['cam']['target']),
            'note': 'effective.horizon_* assume a level camera : this camera may be rolled (roll_deg), use matrix_world'})
    with open(os.path.splitext(args.out)[0] + '.json', 'w') as f:
        json.dump({'args': {k: (list(v) if isinstance(v, tuple) else v) for k, v in vars(args).items()},
                   'render_seconds': dt, 'build_seconds': t1 - t0, 'trunk_quads': len(out['trunk'].data.polygons),
                   'blender': bpy.app.version_string}, f, indent=1)
    import resource
    log(f'peak RSS {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6:.1f} GB')


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
