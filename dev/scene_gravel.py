"""Hero scene for the product page: a patch of river pebbles bedded in rippled beach sand, a granite boulder resting on
it, late-afternoon sun. Renders the same camera and light four ways, all from the same masked height and maps:
- plain: what plain parallax gives (the marketing "before"): no floor cut, the patch mask (> 0.5) as alpha at the mesh
  UV, relief shadows off (a flat cast shadow with the mask outline);
- entry: the metric baseline, identical to pom except that the Floor Cut test samples the height at the entry (mesh)
  UV instead of the ray-hit UV (interior parallax kept, outline and holes decided where the ray enters the mesh);
- pom: Silhouette POM, floor cut at the hit UV, relief shadows;
- gt: the ground truth (dense mesh truly displaced by the masked height, same floor cut).
The defaults are the hero composition.

blender -b --factory-startup --python dev/scene_gravel.py -- --assets DIR --out DIR
    [--engines eevee,cycles] [--variants plain,entry,pom,gt] [--res 1920x1080] [--samples 256] [--cycles-samples 128]
    [--metrics] [--wire] [--final] [--blend PATH] [--cache DIR]
    [--steps 64] [--refine 4] [--shadow-steps 16] [--wallfix 1] [--sand-fraction 0.2 | --cut H] [--gt-step 0.002]
    [--sun-azimuth 0] [--cam-azimuth 150] [--cam-elev 45] [--cam-dist 5] [--lens 50] [--exposure 0] ... (see main)

DIR (from dev/fetch_polyhaven.py, all Poly Haven CC0):
    python dev/fetch_polyhaven.py DIR ganges_river_pebbles aerial_beach_01 dense_sand --res 4k
    python dev/fetch_polyhaven.py DIR namaqualand_boulder_06 --res 4k --kind models
    python dev/fetch_polyhaven.py DIR spiaggia_di_mondello --res 4k --kind hdris

Scene (metres; sizes from the Poly Haven API 'dimensions', depths from the Displacement Scale of Poly Haven's own
.blend): the pebble scan covers 2.16 m, relief (hi - lo) x 0.12 m; its undulation wider than 15 cm is removed
(--flatten: a pebble bed on flat sand, ~9.9 cm relief kept). The patch mesh is a 3 m square plane (2 triangles)
carrying a 3 m image set tiled from the seamless scan; the patch (< 2.16 m across, nothing repeats inside it) is baked
into the height (masked_height) and the floor cut is set so 20% of the patch interior shows sand between stones.
The boulder (1.21 x 0.68 x 0.65 m scan) is settled by gravity on the stones (settle). The sand is environment, truly
displaced geometry identical in all variants: ripples of aerial_beach_01 (a 30 m aerial scan, shrunk to 13 m: ~24 cm
wavelength) plus the crust relief of dense_sand (1.8 m, its real size and scale), flattened to the floor level where
stones are. Sun: the HDRI's sun is removed from the image and replaced by a sun lamp of the same direction,
irradiance, colour and 0.53 degree disc; the HDRI stays as sky and fill.

Uses the add-on's Floor Cut input (patch outline decided where the ray lands) and relief shadows
(module_pom.generate(relief_shadows=True): the relief, not the mesh, casts the shadows).

Writes OUT/frames/<engine>_<variant>.png; --final: OUT/final/ composites (hero_before_after = plain / pom,
hero_three = plain | pom | gt, hero_isolated = entry | pom | gt, 100% crops pom | gt at the near edge, far edge,
object contact and the object's shadow, crop_near_plain = plain | pom, crop_near_entry = entry | pom, hero_polygons
with --wire), reusing frames already in OUT/frames for engines / variants not rendered in this run; --metrics:
silhouette IoU / edge error / colour MAE of the patch alone vs gt for pom, entry, plain (tests/pom_harness.compare);
SCENE lines (triangle counts, settle, render times).
"""
import argparse
import glob
import math
import os
import sys
import time

import bpy
import numpy as np
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compare as C  # noqa: E402  (puts tests/ and the add-on modules on sys.path)
import pom_harness as H  # noqa: E402
import polygons as PG  # noqa: E402
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402

# Relief sets: (real size m from the API 'dimensions', Displacement Scale of Poly Haven's own .blend)
RELIEFS = {'dry_river_pebbles': (2.0, 0.2125), 'ganges_river_pebbles': (2.16, 0.12)}
SAND, SAND_SIZE, SAND_DISP_SCALE = 'aerial_beach_01', 13.0, 0.1  # API: 30 m, PH .blend scale 0.1 m (shrunk 30 -> 13)
SAND_SURFACE, SAND_SURFACE_SIZE, SAND_SURFACE_DISP_SCALE = 'dense_sand', 1.8, 0.04  # API 1800 mm; PH .blend scale
HDRI = 'spiaggia_di_mondello'
SUN_DISC = math.radians(0.53)


def log(*items):
    print('SCENE', *items, flush=True)


# ------------------------------------------------------------------------
#    Maps
# ------------------------------------------------------------------------


def load_np(folder, role, data=True):
    path, = glob.glob(os.path.join(folder, f'*_{role}_*'))
    img = bpy.data.images.load(path, check_existing=True)
    if data:
        img.colorspace_settings.name = 'Non-Color'
    return img


def tile_to(arr, n):
    """C,H,W or H,W seamless array tiled (wrapped) to n x n texels, the source's top-left corner at the canvas centre
    minus half a source (patch centred on the source tile: nothing repeats within one source period)."""
    size = arr.shape[-1]
    off = (n - size) // 2
    idx = (np.arange(n) - off) % size
    return arr[..., idx[:, None], idx[None, :]]


def fractal_noise(shape, seed, sigmas):
    """Sum of blurred white noises (one per sigma in texels), unit std."""
    rng = np.random.default_rng(seed)
    out = np.zeros(shape, np.float32)
    for k, s in enumerate(sigmas):
        n = module_pbr_maps.blur(rng.standard_normal(shape).astype(np.float32), s, True)
        out += n / max(n.std(), 1e-9) / (k + 1)
    return out / out.std()


def patch_mask(n, size, center, radius, band, seed, noise=0.6):
    """Patch coverage m (n x n, top row first, 1 inside, 0 outside) on a 'size' metre square: an organic outline
    (radius perturbed by angular harmonics up to the 11th and by 2-12 cm noise: an irregular spill, no straight runs) and a falloff 'band' metres wide."""
    rng = np.random.default_rng(seed)
    k = 4  # computed at 1/4 resolution then upsampled (it is smooth)
    m = -(-n // k)
    v, u = np.meshgrid(1 - (np.arange(m) + 0.5) / m, (np.arange(m) + 0.5) / m, indexing='ij')
    x, y = (u - 0.5) * size - center[0], (v - 0.5) * size - center[1]
    theta, rho = np.arctan2(y, x), np.hypot(x, y)
    r = np.ones_like(rho)
    for harmonic, amp in ((2, 0.12), (3, 0.09), (4, 0.05), (5, 0.05), (7, 0.03), (11, 0.02)):
        r += amp * np.cos(harmonic * theta + rng.uniform(0, 2 * np.pi))
    texel = size / m
    edge = fractal_noise((m, m), seed + 1, (0.12 / texel, 0.05 / texel, 0.02 / texel))
    d = (rho - radius * r) / band + noise * edge  # band units, 0 = middle of the band
    t = np.clip(0.5 - d, 0, 1)
    small = t * t * (3 - 2 * t)
    return np.clip(np.kron(small, np.ones((k, k), np.float32))[:n, :n], 0, 1).astype(np.float32)


def masked_height(height, mask):
    """Height lowered outside the patch: h' = clip(h - (1 - m), 0, 1). Subtracting keeps the stone shapes (the scanned
    normal & AO stay valid): across the falloff the gravel thins out, only the tallest stones still reach above the
    floor cut, then none."""
    return np.clip(height - (1.0 - mask), 0.0, 1.0).astype(np.float32)


def relief_maps(folder, canvas_m, mask_args, cache_dir, flatten):
    """relief_maps_uncached, cached in 'cache_dir' (the wall maps take minutes at 6K): one file per texture set,
    height as uint16, other maps as uint8 (the precision of the images module_pom packs)."""
    name = os.path.basename(folder)
    key = f'{name}_{canvas_m}_{mask_args["radius"]}_{mask_args["band"]}_'           f'{mask_args["center"][0]}_{mask_args["center"][1]}_{mask_args["seed"]}_{flatten}_v3'
    path = os.path.join(cache_dir, f'maps_{key}.npz')
    if os.path.exists(path):
        data = np.load(path)
        f32 = lambda a: a.astype(np.float32) / np.iinfo(a.dtype).max
        maps = {k.split('/', 1)[1]: f32(data[k]) for k in data.files if k.startswith('pom/')}
        log('maps from cache', path)
        return f32(data['color']), maps, f32(data['mask']), float(data['depth'])
    color, maps, mask, depth = relief_maps_uncached(folder, canvas_m, mask_args, flatten)
    os.makedirs(cache_dir, exist_ok=True)
    for old in glob.glob(os.path.join(cache_dir, f'maps_{name}_*.npz')):
        os.remove(old)
    q = lambda a, t: (np.clip(a, 0, 1) * np.iinfo(t).max + 0.5).astype(t)
    arrays = {f'pom/{k}': q(a, np.uint16 if k == 'height' else np.uint8) for k, a in maps.items()}
    np.savez(path, color=q(color, np.uint8), mask=q(mask, np.uint8), depth=depth, **arrays)
    return color, maps, mask, depth


def relief_maps_uncached(folder, canvas_m, mask_args, flatten):
    """Masked maps of the patch canvas (canvas_m metres) from the relief set, plus the relief depth."""
    t0 = time.perf_counter()
    disp = module_pom.read_image(load_np(folder, 'disp'), 0)
    height, lo, hi = module_pbr_maps.height_from_file(disp, True)
    size, disp_scale = RELIEFS[os.path.basename(folder)]
    depth = (hi - lo) * disp_scale
    n = int(round(disp.shape[0] * canvas_m / size))
    if flatten:
        # A pebble bed on flat sand: remove the scan's undulation wider than 'flatten' metres (pebble relief kept,
        # in metres), re-spread to 0..1 like height_from_file
        bumps = height - module_pbr_maps.blur(height, flatten / size * disp.shape[0], True)
        lo2, hi2 = np.percentile(bumps[::2, ::2], module_pbr_maps.HEIGHT_PERCENTILES)
        height = np.clip((bumps - lo2) / (hi2 - lo2), 0, 1).astype(np.float32)
        depth *= hi2 - lo2
    color_img = load_np(folder, 'diff', data=False)
    color = tile_to(module_pom.read_image(color_img), n)  # sRGB values
    common = dict(normal=tile_to(module_pom.read_image(load_np(folder, 'nor_gl')), n),
                  ao=tile_to(module_pom.read_image(load_np(folder, 'ao'), 0), n),
                  roughness=tile_to(module_pom.read_image(load_np(folder, 'rough'), 0), n))
    height = tile_to(height, n)
    mask = patch_mask(n, canvas_m, **mask_args)
    # Top surface = the tallest stone of the patch (the scan's top may lie outside it): same geometry, the mesh plane
    # moved down onto the stones (both variants, same scale)
    top = float(masked_height(height, mask).max())
    height = np.clip(height / top, 0, 1)
    depth *= top
    fraction = depth / canvas_m
    out = module_pbr_maps.maps_from_height(color, masked_height(height, mask), fraction, False, normal=False, ao=False)
    out.update(common)
    log(f'maps {n}x{n} ({canvas_m} m), relief depth {depth:.4f} m (lo {lo:.3f} hi {hi:.3f}, patch top {top:.3f}), '
          f'{time.perf_counter() - t0:.1f} s')
    return color, out, mask, depth


# ------------------------------------------------------------------------
#    Meshes
# ------------------------------------------------------------------------


def grid_object(name, xs, ys, z, uv=None):
    """Smooth grid mesh (len(ys) rows x len(xs) columns, z per vertex, row 0 = min y), built with foreach_set."""
    nx, ny = len(xs), len(ys)
    X, Y = np.meshgrid(xs, ys)
    co = np.stack([X, Y, z], -1).reshape(-1, 3).astype(np.float32)
    i = np.arange(nx * ny).reshape(ny, nx)
    quads = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(co))
    mesh.vertices.foreach_set('co', co.ravel())
    mesh.loops.add(quads.size)
    mesh.loops.foreach_set('vertex_index', quads.ravel().astype(np.int32))
    mesh.polygons.add(len(quads))
    mesh.polygons.foreach_set('loop_start', np.arange(0, quads.size, 4, dtype=np.int32))
    if uv is not None:
        layer = mesh.uv_layers.new(name='UVMap')
        layer.data.foreach_set('uv', uv.reshape(-1, 2)[quads.ravel()].astype(np.float32).ravel())
    mesh.update()
    mesh.shade_smooth()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def sample_world(arr, x, y, size, tile):
    """Bilinear sample of a top-row-first array covering a 'size' square centred on the origin."""
    return H.sample(arr, x / size + 0.5, y / size + 0.5, tile)


# ------------------------------------------------------------------------
#    Scene parts
# ------------------------------------------------------------------------


def axis(lo, hi, fine_lo, fine_hi, fine, coarse):
    """Grid coordinates from lo to hi: 'fine' spacing within [fine_lo, fine_hi], 'coarse' outside."""
    parts = [np.arange(lo, fine_lo, coarse), np.arange(fine_lo, fine_hi, fine), np.arange(fine_hi, hi + coarse / 2, coarse)]
    return np.concatenate(parts)


def sand(args, sand_level, occupied, center):
    """Truly displaced sand (environment), identical in all variants: wind ripples (aerial_beach_01, shrunk to
    SAND_SIZE) plus the crust relief of the close-range sand scan at its real size and Poly Haven's displacement
    scale. 3 mm grid within 1.8 m of the patch, 12 mm beyond. Ripples are flattened to 'sand_level' where stones are
    ('occupied': canvas array, 1 where the masked height is above the floor cut) and ~3 cm around, back over ~12 cm;
    near stones the sand never drops below the sand level (fringe stones would hover). Returns the object."""
    folder = os.path.join(args.assets, SAND)
    surface = os.path.join(args.assets, SAND_SURFACE)
    disp = module_pom.read_image(load_np(folder, 'disp'), 0)
    crust = module_pom.read_image(load_np(surface, 'disp'), 0)
    half, gx, gy = args.ground / 2, args.ground_center[0], args.ground_center[1]
    xs = axis(gx - half, gx + half, center[0] - 1.8, center[0] + 1.8, args.sand_step, 0.012)
    ys = axis(gy - half, gy + half, center[1] - 1.8, center[1] + 1.8, args.sand_step, 0.012)
    X, Y = np.meshgrid(xs, ys)
    scale = SAND_DISP_SCALE * SAND_SIZE / 30.0 * args.ripple
    a = math.radians(args.ripple_angle)
    ripple = (sample_world(disp, X * math.cos(a) - Y * math.sin(a), X * math.sin(a) + Y * math.cos(a), SAND_SIZE, True)
              - 0.5) * scale
    ox, oy = args.sand_offset
    relief = (sample_world(crust, X + ox, Y + oy, SAND_SURFACE_SIZE, True) - 0.5) * SAND_SURFACE_DISP_SCALE
    k = 8  # 4 mm cells
    n = occupied.shape[0] // k * k
    cells = occupied[:n, :n].reshape(n // k, k, n // k, k).max((1, 3))
    texel = args.canvas / cells.shape[0]
    bed = module_pbr_maps.blur(cells, 0.03 / texel, False) > 0.02  # stones + ~3 cm
    near = np.clip(2 * module_pbr_maps.blur(bed.astype(np.float32), 0.06 / texel, False), 0, 1)
    inside = (np.abs(X) < args.canvas / 2) & (np.abs(Y) < args.canvas / 2)
    w = 1 - np.where(inside, sample_world(near, X, Y, args.canvas, False), 0.0)
    z = sand_level + w * ripple + relief
    z = np.where(w < 0.98, np.maximum(z, sand_level), z)
    del ripple, relief, near
    obj = grid_object('sand', xs, ys, z, np.stack([X + ox, Y + oy], -1))  # UV in metres (crust scan offset)
    # Surface: a close-range sand scan at its real size; the ripple scan's colour (at the ripple scale) only as a
    # gentle large-scale variation that hides the 1.8 m repeat
    mat = bpy.data.materials.new('sand')
    nt = mat.node_tree
    bsdf = nt.nodes['Principled BSDF']
    uvn = nt.nodes.new('ShaderNodeTexCoord').outputs['UV']
    def tex(folder, role, size, data=True):
        mapping = nt.nodes.new('ShaderNodeMapping')
        mapping.inputs['Scale'].default_value = (1 / size, 1 / size, 1)
        nt.links.new(uvn, mapping.inputs['Vector'])
        node = nt.nodes.new('ShaderNodeTexImage')
        node.image = load_np(folder, role, data)
        nt.links.new(mapping.outputs['Vector'], node.inputs['Vector'])
        return node.outputs['Color']
    t = module_pom._Tree(nt)
    variation = t.math('DIVIDE', t.node('ShaderNodeRGBToBW', tex(folder, 'diff', SAND_SIZE, False)).outputs[0], 0.28)
    color = t.node('ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY')
    t.set(color.inputs['Factor'], args.sand_variation)
    t.set(color.inputs[6], tex(surface, 'diff', SAND_SURFACE_SIZE, False))  # A (colour)
    t.set(color.inputs[7], t.node('ShaderNodeCombineXYZ', variation, variation, variation).outputs[0])  # B (colour)
    nt.links.new(color.outputs[2], bsdf.inputs['Base Color'])
    nt.links.new(tex(surface, 'rough', SAND_SURFACE_SIZE), bsdf.inputs['Roughness'])
    nmap = nt.nodes.new('ShaderNodeNormalMap')
    nmap.inputs['Strength'].default_value = 0.6  # the geometry already carries the crust relief down to 3 mm
    nt.links.new(tex(surface, 'nor_gl', SAND_SURFACE_SIZE), nmap.inputs['Color'])
    nt.links.new(nmap.outputs['Normal'], bsdf.inputs['Normal'])
    obj.data.materials.append(mat)
    return obj


def load_object(path, location, yaw, rest_z):
    """Appends the mesh objects of a model .blend under an empty, bottom at rest_z."""
    with bpy.data.libraries.load(path) as (src, dst):
        dst.objects = src.objects
    root = bpy.data.objects.new('object', None)
    bpy.context.scene.collection.objects.link(root)
    meshes = []
    lod0 = any(o.name.endswith('_LOD0') for o in dst.objects)
    for o in dst.objects:
        if lod0 and '_LOD' in o.name and not o.name.endswith('_LOD0'):
            continue
        if o.type in ('MESH', 'EMPTY'):
            bpy.context.scene.collection.objects.link(o)
            if o.parent is None:
                o.parent = root
            if o.type == 'MESH':
                meshes.append(o)
    bpy.context.view_layer.update()
    lo = min((o.matrix_world @ Vector(c)).z for o in meshes for c in o.bound_box)
    root.location = (location[0], location[1], rest_z - lo)
    root.rotation_euler = (0, 0, math.radians(yaw))
    bpy.context.view_layer.update()
    return root, meshes


def settle(root, meshes, surface, tilt=6.0, step=0.5):
    """Rests the object as gravity would on 'surface' (f(x, y) -> world z of stone tops / sand): among tilts about its
    centre of mass (vertex mean) within +-'tilt' degrees, the pose with the lowest centre of mass that does not
    penetrate the surface (a stable rest on its supporting stones). Returns (tilt x, tilt y, contacts within 2 mm,
    lowest point z)."""
    co = np.concatenate([np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices]) for o in meshes])
    vol, moment = 0.0, np.zeros(3)
    for o in meshes:  # solid centroid from signed tetrahedra (the scan's vertex density is uneven)
        o.data.calc_loop_triangles()
        tri = np.empty(len(o.data.loop_triangles) * 3, np.int32)
        o.data.loop_triangles.foreach_get('vertices', tri)
        p = np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices])[tri.reshape(-1, 3)]
        v = np.einsum('ij,ij->i', p[:, 0], np.cross(p[:, 1], p[:, 2])) / 6
        vol += v.sum()
        moment += (v[:, None] * p.sum(1) / 4).sum(0)
    com = moment / vol
    every = co[co[:, 2] < co[:, 2].min() + 0.25] - com
    low = every[np.random.default_rng(0).permutation(len(every))[:6000]]  # search on a subsample
    best = None
    for ax in np.arange(-tilt, tilt + 1e-6, step):
        for ay in np.arange(-tilt, tilt + 1e-6, step):
            R = np.array(Matrix.Rotation(math.radians(ax), 3, 'X') @ Matrix.Rotation(math.radians(ay), 3, 'Y'))
            p = low @ R.T + com
            dz = np.max(surface(p[:, 0], p[:, 1]) - p[:, 2])
            if best is None or dz < best[0]:
                best = (dz, ax, ay, R)
    dz, ax, ay, R = best
    p = every @ R.T + com  # drop height from all vertices of the lower 25 cm
    dz = np.max(surface(p[:, 0], p[:, 1]) - p[:, 2])
    M = Matrix.Translation(Vector(com) + Vector((0, 0, dz))) @ Matrix(R).to_4x4() @ Matrix.Translation(-Vector(com))
    root.matrix_world = M @ root.matrix_world
    bpy.context.view_layer.update()
    co = np.concatenate([np.array([(o.matrix_world @ v.co)[:] for v in o.data.vertices]) for o in meshes])
    gap = co[:, 2] - surface(co[:, 0], co[:, 1])
    return ax, ay, int((gap < 0.002).sum()), float(co[:, 2].min()), float(gap.min())


def light(args):
    """HDRI world (sun turned to --sun-azimuth, removed from the image) + sun lamp replacing it. Returns the lamp."""
    path, = glob.glob(os.path.join(args.assets, f'{HDRI}_*.hdr'))
    direction = PG.hdri_world(path, 1.0, math.radians(args.sun_azimuth), (0.5, 0.5, 0.5))
    world = bpy.context.scene.world
    # Camera rays see the HDRI too (no plain backdrop)
    mix = next(n for n in world.node_tree.nodes if n.bl_idname == 'ShaderNodeMixShader')
    mix.inputs['Fac'].default_value = 0.0
    for link in list(mix.inputs['Fac'].links):
        world.node_tree.links.remove(link)
    env = next(n for n in world.node_tree.nodes if n.bl_idname == 'ShaderNodeTexEnvironment')
    img = env.image
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    lum = px[..., :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    r0, c0 = np.unravel_index(lum.argmax(), lum.shape)
    rows, cols = np.mgrid[0:h, 0:w]
    dist = np.hypot(rows - r0, (cols - c0 + w / 2) % w - w / 2)
    disc = dist < max(3, w / 360 * 2.0)  # 2 degrees around the sun
    ring = (dist >= w / 360 * 2.0) & (dist < w / 360 * 4.0)
    bg = px[ring][:, :3].mean(0)
    lat = ((rows + 0.5) / h - 0.5) * math.pi
    omega = np.cos(lat) * (2 * math.pi / w) * (math.pi / h)
    sun_rgb = ((px[..., :3] - bg) * disc[..., None] * omega[..., None]).sum((0, 1))
    px[disc, :3] = bg
    img.pixels.foreach_set(px.ravel())
    img.update()
    lamp = bpy.data.objects['Sun']
    strength = float(sun_rgb @ np.array([0.2126, 0.7152, 0.0722]))
    lamp.data.energy = strength
    lamp.data.color = tuple(np.clip(sun_rgb / max(sun_rgb.max(), 1e-9), 0, 1))
    lamp.data.angle = SUN_DISC
    lamp.data.shadow_maximum_resolution = 0.0005  # EEVEE: sharp, 0.53 deg penumbra from jittered shadows
    lamp.data.use_shadow_jitter = True
    world.sun_threshold = 1e4  # EEVEE: the sun is the lamp, extract nothing from the (sun-free) image
    H.aim_light(lamp, direction)
    log(f'sun elevation {math.degrees(math.asin(direction[2])):.1f} deg, irradiance {strength:.1f}, '
          f'colour {np.round(lamp.data.color[:], 3)}, sky behind sun {np.round(bg, 3)}')
    return lamp, direction


def set_shadow_mode(obj, mat, mode):
    """POM layer shadows: 'opaque' (as generate sets), 'none' (casts none), 'march' (transparent shadows marched along
    the light, generate(relief_shadows=True))."""
    obj.visible_shadow = mode != 'none'
    mat.use_transparent_shadow = mode == 'march'


# ------------------------------------------------------------------------
#    Rendering
# ------------------------------------------------------------------------


def set_engine(engine, args):
    scene = bpy.context.scene
    if engine == 'eevee':
        engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items]
        scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in engines else 'BLENDER_EEVEE'
        scene.eevee.taa_render_samples = args.samples
        # Contact occlusion / bounce: ray traced reflections, horizon scan GI over 1 m at full resolution
        for prop, value in (('use_raytracing', True), ('use_shadows', True), ('shadow_ray_count', 2),
                            ('shadow_step_count', 12), ('use_fast_gi', True), ('fast_gi_distance', 1.0),
                            ('fast_gi_quality', 1.0), ('fast_gi_step_count', 16), ('fast_gi_ray_count', 4),
                            ('fast_gi_resolution', '1'), ('fast_gi_method', 'GLOBAL_ILLUMINATION')):
            if hasattr(scene.eevee, prop):
                setattr(scene.eevee, prop, value)
    else:
        scene.render.engine = 'CYCLES'
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        for device in prefs.devices:
            device.use = device.type == 'OPTIX'
        scene.cycles.device = 'GPU'
        scene.cycles.samples = args.cycles_samples
        scene.cycles.use_denoising = True
        scene.cycles.max_bounces = 6
        scene.cycles.transparent_max_bounces = 16


def show(objects, visible):
    for o in objects:
        o.hide_render = o not in visible


def project(cam, point):
    scene = bpy.context.scene
    p = world_to_camera_view(scene, cam, Vector(point))
    return int(p.x * scene.render.resolution_x), int((1 - p.y) * scene.render.resolution_y)  # top-row-first pixels


def read(path):
    """Top-row-first RGBA, alpha composited on black."""
    return H.on_black(H.read_rgba(path))[::-1]


def write(path, img):
    H.save_rgba(path, img[::-1])
    print('WROTE', path)


def stack(images, axis, gap=6):
    """Images joined along 'axis' (0 = vertical, 1 = horizontal) with a dark gap."""
    parts = []
    for k, img in enumerate(images):
        if k:
            shape = list(img.shape)
            shape[axis] = gap
            parts.append(np.full(shape, (0.04, 0.04, 0.04, 1.0), np.float32))
        parts.append(img)
    return np.concatenate(parts, axis)


def crop(img, center, size):
    x, y = center
    h, w = img.shape[:2]
    x0 = int(np.clip(x - size[0] // 2, 0, w - size[0]))
    y0 = int(np.clip(y - size[1] // 2, 0, h - size[1]))
    return img[y0:y0 + size[1], x0:x0 + size[0]]


def metrics(args, engine, objects, everything):
    """Silhouette IoU / edge error (tests/pom_harness.compare) of the patch alone (sand and object hidden, transparent
    film) against the ground truth, for 'pom', 'entry' and 'plain'."""
    scene = bpy.context.scene
    scene.render.film_transparent = True
    alpha = {}
    for variant in ('pom', 'entry', 'plain', 'gt'):
        show(everything, [objects[variant]])
        path = os.path.join(args.out, 'frames', f'{engine}_{variant}_alpha{args.tag}.png')
        H.render(path)
        alpha[variant] = H.read_rgba(path)
    scene.render.film_transparent = False
    lines = []
    for variant in ('pom', 'entry', 'plain'):
        iou, edge, mae = H.compare(alpha[variant], alpha['gt'])
        lines.append(f'METRIC {engine} {variant} vs gt (patch alpha): IoU={iou:.4f} edge_px={edge:.2f} '
                     f'colour MAE={mae:.4f} ({scene.render.resolution_x}x{scene.render.resolution_y})')
        print(lines[-1], flush=True)
    with open(os.path.join(args.out, f'metrics{args.tag}.txt'), 'a') as f:
        f.write('\n'.join(lines) + '\n')


def sweep(args, engine, objects, everything):
    name, values = args.sweep.split('=')
    scene = bpy.context.scene
    scene.render.film_transparent = True
    show(everything, [objects['gt']])
    path = os.path.join(args.out, 'frames', f'{engine}_gt_patch.png')
    H.render(path)
    gt = H.read_rgba(path)
    node = objects['pom'].data.materials[0].node_tree.nodes[module_pom.NODE_NAME]
    old = node.inputs[name].default_value
    show(everything, [objects['pom']])
    for value in values.split(','):
        node.inputs[name].default_value = float(value)
        path = os.path.join(args.out, 'frames', f'{engine}_pom_patch_{name}_{value}.png')
        H.render(path)
        img = H.read_rgba(path)
        both = (img[..., 3] > 0.5) & (gt[..., 3] > 0.5)
        mean = lambda a: a[..., :3][both].mean(0).round(4)
        print(f'SWEEP {engine} {name}={value}: colour MAE {H.compare(img, gt)[2]:.4f} mean rgb pom {mean(img)} gt {mean(gt)}',
              flush=True)
    node.inputs[name].default_value = old
    scene.render.film_transparent = False


def wire_materials():
    """Patch edges bright, everything else (identical in both scenes) dim."""
    bright = PG.wire_material()
    dim = PG.wire_material()
    dim.name = 'wire_dim'
    dim.node_tree.nodes['Principled BSDF'].inputs['Emission Color'].default_value = (0.06, 0.06, 0.06, 1)
    return bright, dim


def triangles(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def main():
    argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument('--assets', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--engines', default='eevee')
    p.add_argument('--variants', default='plain,entry,pom,gt')
    p.add_argument('--res', default='1920x1080')
    p.add_argument('--samples', type=int, default=256)
    p.add_argument('--cycles-samples', type=int, default=128)
    p.add_argument('--steps', type=int, default=64)
    p.add_argument('--refine', type=int, default=4)
    p.add_argument('--shadow-steps', type=int, default=16)
    p.add_argument('--wallfix', type=float, default=1.0)
    p.add_argument('--cut', type=float, default=0.4, help='floor cut = sand level, in relief height units')
    p.add_argument('--sand-fraction', type=float, default=0.2,
                   help='if > 0: floor cut set so this fraction of the patch interior shows sand between stones')
    p.add_argument('--flatten', type=float, default=0.15, help='remove relief undulation wider than this (m), 0 = off')
    p.add_argument('--canvas', type=float, default=3.0, help='patch mesh / image set size (m)')
    p.add_argument('--radius', type=float, default=0.85)
    p.add_argument('--band', type=float, default=0.16)
    p.add_argument('--patch-center', default='-0.05,-0.13')
    p.add_argument('--seed', type=int, default=3)
    p.add_argument('--gt-step', type=float, default=0.002, help='ground truth grid spacing (m)')
    p.add_argument('--ground', type=float, default=10.0)
    p.add_argument('--ground-center', default='0.3,-0.6')
    p.add_argument('--sand-step', type=float, default=0.003)
    p.add_argument('--sand-variation', type=float, default=0.5)
    p.add_argument('--ripple-angle', type=float, default=90.0, help='ripple scan rotation (degrees)')
    p.add_argument('--sand-offset', default='0.7,0.5', help='crust scan offset x,y (m)')
    p.add_argument('--ripple', type=float, default=1.0, help='ripple height factor (1 = scan, shrunk with its size)')
    p.add_argument('--relief', default='ganges_river_pebbles', choices=sorted(RELIEFS))
    p.add_argument('--object', default='namaqualand_boulder_06', help='Poly Haven model folder in --assets')
    p.add_argument('--object-pos', default='-0.15,-0.3')
    p.add_argument('--object-yaw', type=float, default=20)
    p.add_argument('--no-object', action='store_true')
    p.add_argument('--sun-azimuth', type=float, default=0)
    p.add_argument('--cam-azimuth', type=float, default=150)
    p.add_argument('--cam-elev', type=float, default=45)
    p.add_argument('--cam-dist', type=float, default=5.0)
    p.add_argument('--cam-target', default='-0.08,-0.18,0.1')
    p.add_argument('--lens', type=float, default=50)
    p.add_argument('--exposure', type=float, default=0.0)
    p.add_argument('--look', default='AgX - Base Contrast')
    p.add_argument('--shadow-mode', default='march', help='opaque | none | march (POM layer shadows)')
    p.add_argument('--tag', default='')
    p.add_argument('--settle-tilt', type=float, default=6.0, help='settle: tilt search range (degrees)')
    p.add_argument('--far-angle', type=float, default=35, help='far edge crop: degrees beside the view axis')
    p.add_argument('--cache', help='folder for the computed patch maps (default OUT/cache)')
    p.add_argument('--metrics', action='store_true')
    p.add_argument('--sweep', help="NAME=v1,v2,..: renders the patch alone per value of a POM input, colour MAE vs GT")
    p.add_argument('--shadow-strength', type=float, default=1.0)
    p.add_argument('--ao-strength', type=float, default=1.0)
    p.add_argument('--white-balance', type=float, help='white balance temperature (K)')
    p.add_argument('--wire', action='store_true')
    p.add_argument('--final', action='store_true')
    p.add_argument('--blend')
    args = p.parse_args(argv)
    args.out = os.path.abspath(args.out)
    args.assets = os.path.abspath(args.assets)
    args.ground_center = [float(v) for v in args.ground_center.split(',')]
    args.sand_offset = [float(v) for v in args.sand_offset.split(',')]
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    res = tuple(int(v) for v in args.res.split('x'))
    sun, cam = H.setup_scene('eevee', res)
    scene = bpy.context.scene
    scene.render.film_transparent = False
    scene.view_settings.view_transform = 'AgX'
    try:
        scene.view_settings.look = args.look
    except TypeError:
        pass
    scene.view_settings.exposure = args.exposure
    if args.white_balance:
        scene.view_settings.use_white_balance = True
        scene.view_settings.white_balance_temperature = args.white_balance
    sun, sun_dir = light(args)

    # Relief maps (masked height)
    center = [float(v) for v in args.patch_center.split(',')]
    color, maps, mask, depth = relief_maps(os.path.join(args.assets, args.relief), args.canvas,
                                           dict(center=center, radius=args.radius, band=args.band, seed=args.seed),
                                           args.cache or os.path.join(args.out, 'cache'), args.flatten)
    if args.sand_fraction > 0:
        args.cut = float(np.percentile(maps['height'][mask > 0.99], 100 * args.sand_fraction))
    log(f'floor cut {args.cut:.3f} = sand level {(1 - args.cut) * depth * 1000:.1f} mm below the stone tops, '
        f'sand between stones over {(maps["height"][mask > 0.99] < args.cut).mean():.0%} of the patch interior')
    color_img = module_pom.new_image('gravel_color', color, is_float=False)
    color_img.colorspace_settings.name = 'sRGB'
    sand_level = (args.cut - 1.0) * depth  # stone tops at z = 0
    objects, images = {}, None
    for variant in ('pom', 'entry', 'plain'):
        obj = H.make_object(f'gravel_{variant}', 'plane', 1, 1, (args.canvas, args.canvas))
        mat, color_node = H.make_material(f'gravel_{variant}', color_img)
        obj.data.materials.append(mat)
        pom = module_pom.generate(obj, mat, color_node, images or maps, depth, 'HIGH', False, sun,
                                  relief_shadows=args.shadow_mode == 'march' and variant != 'plain')
        if images is None:  # entry and plain sample the very same images as pom
            images = {k: bpy.data.images[f'{mat.name}_pom_{k}'] for k in maps if f'{mat.name}_pom_{k}' in bpy.data.images}
        for name, value in (('Steps', args.steps), ('Refine Steps', args.refine), ('Shadow Steps', args.shadow_steps),
                            ('Wall Fix', args.wallfix), ('Shadow Strength', args.shadow_strength),
                            ('AO Strength', args.ao_strength)):
            pom.inputs[name].default_value = value
        # Same floor cut (same sand between stones inside the patch); plain parallax has none
        pom.inputs['Floor Cut'].default_value = 0.0 if variant == 'plain' else args.cut
        if variant == 'entry':
            # Floor Cut test at the entry (mesh) UV: its height sample reads the group's undisplaced 'Vector'
            g = pom.node_tree
            gin = next(n for n in g.nodes if n.bl_idname == 'NodeGroupInput')
            cuts = [link.to_node for link in gin.outputs['Floor Cut'].links
                    if link.to_node.bl_idname == 'ShaderNodeMath' and link.to_node.operation == 'LESS_THAN']
            assert len(cuts) == 1, cuts
            tex = cuts[0].inputs[0].links[0].from_node
            assert tex.bl_idname == 'ShaderNodeTexImage' and tex.image == images['height'], tex
            g.links.new(gin.outputs['Vector'], tex.inputs['Vector'])
        if variant == 'plain':
            # Plain parallax: the patch mask masked_height used, > 0.5, as alpha at the mesh UV (the group's alpha is
            # 1 on this plane without floor cut), transparent shadows: a flat cast shadow with the mask outline (an
            # opaque mesh shadow would darken the whole 3 m square)
            nt = mat.node_tree
            tex = nt.nodes.new('ShaderNodeTexImage')
            tex.image = module_pom.new_image('patch_mask', mask, is_float=False)
            nt.links.new(nt.nodes.new('ShaderNodeTexCoord').outputs['UV'], tex.inputs['Vector'])
            t = module_pom._Tree(nt)
            t.set(nt.nodes['Principled BSDF'].inputs['Alpha'], t.math('GREATER_THAN', tex.outputs['Color'], 0.5))
        set_shadow_mode(obj, mat, args.shadow_mode)
        mat.use_transparent_shadow |= variant == 'plain'
        objects[variant] = obj
        log('material', variant)

    # Ground truth: dense mesh displaced by the masked height, same material at Depth 0 (same floor cut)
    hmap = maps['height']
    rows = np.nonzero((hmap > args.cut).any(1))[0]
    cols = np.nonzero((hmap > args.cut).any(0))[0]
    n = hmap.shape[0]
    u0, u1 = cols[0] / n - 0.002, (cols[-1] + 1) / n + 0.002
    v0, v1 = 1 - (rows[-1] + 1) / n - 0.002, 1 - rows[0] / n + 0.002
    us = np.linspace(u0, u1, int((u1 - u0) * args.canvas / args.gt_step) + 1)
    vs = np.linspace(v0, v1, int((v1 - v0) * args.canvas / args.gt_step) + 1)
    U, V = np.meshgrid(us, vs)
    z = (H.sample(hmap, U, V, False) - 1.0) * depth
    gt = grid_object('gravel_gt', (us - 0.5) * args.canvas, (vs - 0.5) * args.canvas, z, np.stack([U, V], -1))
    gt_mat = objects['pom'].data.materials[0].copy()
    node = gt_mat.node_tree.nodes[module_pom.NODE_NAME]
    for socket in ('Depth', 'Normal Strength', 'Wall Fix'):
        node.inputs[socket].default_value = 0.0
    gt_mat.use_transparent_shadow = True
    gt.data.materials.append(gt_mat)
    module_pom.bake_surface_attributes(gt.data)
    objects['gt'] = gt
    log(f'ground truth grid {len(us)}x{len(vs)} ({args.gt_step * 1000:.1f} mm)')

    sand_obj = sand(args, sand_level, (maps['height'] > args.cut).astype(np.float32), center)
    shared = [sand_obj]
    log('sand', len(sand_obj.data.vertices), 'vertices')
    if not args.no_object:
        ox, oy = (float(v) for v in args.object_pos.split(','))
        path, = glob.glob(os.path.join(args.assets, args.object, '*.blend'))
        root, meshes = load_object(path, (ox, oy), args.object_yaw, 0.0)
        shared += meshes
        def surface(x, y):
            h = H.sample(hmap, x / args.canvas + 0.5, y / args.canvas + 0.5, False)
            return np.maximum((h - 1.0) * depth, sand_level)
        ax, ay, contacts, lowest, gap = settle(root, meshes, surface, args.settle_tilt)
        log('object', [m.name for m in meshes], f'settled: tilt {ax:+.0f}/{ay:+.0f} deg, {contacts} vertices within 2 mm '
            f'of the stones, lowest point {-lowest * 1000:.1f} mm below the mesh plane (stone tops), smallest gap over '
            f'all vertices {gap * 1000:+.2f} mm (negative = penetration){" - ON THE TILT BOUND" if max(abs(ax), abs(ay)) >= args.settle_tilt - 1e-6 else ""}')

    # Camera
    target = Vector([float(v) for v in args.cam_target.split(',')])
    e, a = math.radians(args.cam_elev), math.radians(args.cam_azimuth)
    cam.location = target + Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))) * args.cam_dist
    cam.rotation_euler = (target - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = args.lens

    everything = list(objects.values()) + shared
    log('triangles: patch POM', triangles(objects['pom']), '| patch ground truth', triangles(objects['gt']),
        '| sand', triangles(sand_obj), '| object', sum(triangles(m) for m in shared[1:]))
    frames = {}
    for engine in args.engines.split(','):
        set_engine(engine, args)
        for variant in args.variants.split(','):
            show(everything, [objects[variant]] + shared)
            path = os.path.join(args.out, 'frames', f'{engine}_{variant}{args.tag}.png')
            seconds = H.render(path)
            frames[engine, variant] = path
            log(f'render {engine} {variant}: {seconds:.1f} s (first render of the variant: includes shader compile)')
        if args.metrics:
            metrics(args, engine, objects, everything)
        if args.sweep:
            sweep(args, engine, objects, everything)
    if args.wire:
        bright, dim = wire_materials()
        set_engine('eevee', args)
        bpy.context.scene.eevee.taa_render_samples = 16
        saved = {o: list(o.data.materials) for o in everything}
        for o in everything:
            for k in range(len(o.data.materials)):
                o.data.materials[k] = bright if o in objects.values() else dim
        for variant in ('pom', 'gt'):
            show(everything, [objects[variant]] + shared)
            frames['wire', variant] = os.path.join(args.out, 'frames', f'wire_{variant}{args.tag}.png')
            H.render(frames['wire', variant])
        for o, mats in saved.items():
            for k, m in enumerate(mats):
                o.data.materials[k] = m
    if args.final:
        final(args, frames, cam, crop_points(args, cam, shared, sun_dir), objects['gt'])
    if args.blend:
        # Variants as collections (Silhouette POM visible), the sun-free HDRI written next to the .blend (the
        # original file would bring the sun back on top of the lamp), relative paths
        path = os.path.abspath(args.blend)
        for variant, obj in objects.items():
            coll = bpy.data.collections.new(f'patch_{variant}')
            bpy.context.scene.collection.children.link(coll)
            bpy.context.scene.collection.objects.unlink(obj)
            coll.objects.link(obj)
            obj.hide_render = obj.hide_viewport = variant != 'pom'
        env = next(n for n in bpy.context.scene.world.node_tree.nodes if n.bl_idname == 'ShaderNodeTexEnvironment')
        env.image.filepath_raw = os.path.join(os.path.dirname(path), f'{HDRI}_nosun.exr')
        env.image.file_format = 'OPEN_EXR'
        env.image.save()
        bpy.ops.wm.save_as_mainfile(filepath=path, relative_remap=True)
        log('saved', path)
    log('done')


def crop_points(args, cam, shared, sun_dir):
    """World points of the 100% crops: nearest and farthest patch edge (on the camera's horizontal axis through the
    patch centre), object contact (the base corner nearest the camera), and 'shadow': where the object's shadow
    crosses the stones just beyond its base."""
    cx, cy = (float(v) for v in args.patch_center.split(','))
    reach = args.radius * 1.05 + args.band * 0.25
    view = Vector((cx, cy, 0)) - cam.location
    view.z = 0
    view.normalize()
    side = Matrix.Rotation(math.radians(args.far_angle), 3, 'Z') @ view  # beside the object, which hides the far edge
    points = {'near': (cx - view.x * reach, cy - view.y * reach, 0.0), 'far': (cx + side.x * reach, cy + side.y * reach, 0.0)}
    if len(shared) > 1:
        co = np.concatenate([np.array([(m.matrix_world @ Vector(c))[:] for c in m.bound_box]) for m in shared[1:]])
        lo = co[:, 2].min()
        corners = [Vector((x, y, lo)) for x in (co[:, 0].min(), co[:, 0].max()) for y in (co[:, 1].min(), co[:, 1].max())]
        points['contact'] = tuple(min(corners, key=lambda c: (c - cam.location).length))
        away = -Vector((sun_dir[0], sun_dir[1], 0)).normalized()
        centre = Vector((co[:, 0].mean(), co[:, 1].mean(), 0))
        reach = max((Vector((x, y, 0)) - centre).dot(away) for x in co[:, 0] for y in co[:, 1])
        points['shadow'] = tuple(centre + away * (reach + 0.1))
    return points


def final(args, frames, cam, points, gt):
    """Deliverables in OUT/final, from this run's frames or, for variants / engines not rendered in this run, from the
    frames already in OUT/frames (same composition assumed). Prints the mean |POM - GT| over the patch box."""
    out = os.path.join(args.out, 'final')
    os.makedirs(out, exist_ok=True)
    def frame(key):
        path = frames.get(key) or os.path.join(args.out, 'frames', f'{key[0]}_{key[1]}{args.tag}.png')
        return path if os.path.exists(path) else None
    engines = [e for e in ('eevee', 'cycles') if frame((e, 'pom'))]
    box = np.array([project(cam, gt.matrix_world @ Vector(c)) for c in gt.bound_box])
    (x0, y0), (x1, y1) = box.min(0).clip(0), box.max(0)
    for engine in engines:
        img = {v: read(frame((engine, v))) for v in ('plain', 'entry', 'pom', 'gt') if frame((engine, v))}
        if 'gt' in img:
            d = np.abs(img['pom'][y0:y1, x0:x1, :3] - img['gt'][y0:y1, x0:x1, :3]).mean(-1)
            print(f'METRIC {engine} POM vs GT beauty, patch box ({x1 - x0}x{y1 - y0} px, incl. the object): mean '
                  f'|diff| {d.mean() * 255:.1f}/255, pixels > 16/255: {(d > 16 / 255).mean():.1%}', flush=True)
        suffix = '' if engine == 'eevee' else '_cycles'
        for v, a in img.items():
            write(os.path.join(out, f'{engine}_{v}.png'), a)
        for name, keys, axis in (('hero_before_after', ('plain', 'pom'), 0), ('hero_three', ('plain', 'pom', 'gt'), 1),
                                 ('hero_isolated', ('entry', 'pom', 'gt'), 1)):
            if all(k in img for k in keys):
                write(os.path.join(out, f'{name}{suffix}.png'), stack([img[k] for k in keys], axis))
        size = (512, 512)
        for name, point in points.items():
            xy = project(cam, point)
            if 'gt' in img:
                write(os.path.join(out, f'crop_{name}{suffix}.png'),
                      stack([crop(img['pom'], xy, size), crop(img['gt'], xy, size)], 1))
            for base in ('plain', 'entry'):
                if name == 'near' and base in img:
                    write(os.path.join(out, f'crop_{name}_{base}{suffix}.png'),
                          stack([crop(img[base], xy, size), crop(img['pom'], xy, size)], 1))
    if frame(('wire', 'pom')) and frame(('eevee', 'pom')):
        write(os.path.join(out, 'hero_polygons.png'),
              stack([stack([read(frame(('eevee', 'pom'))), read(frame(('eevee', 'gt')))], 1),
                     stack([read(frame(('wire', 'pom'))), read(frame(('wire', 'gt')))], 1)], 0))


if __name__ == '__main__':
    main()
