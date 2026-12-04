"""Paper figures: Hewn next to true displacement of the SAME height image the add-on packed (<mat>_pom_height), same
camera, light and grade in every panel. Cycles (EEVEE only for the engine comparison), HDRI with its own sun, AgX,
exposure and white balance from an 18 % grey card, no burned-in labels.

Render (Blender 5.3, headless; BLENDER_USER_SCRIPTS = a temp dir whose 'addons' folder exists):
  blender -b --factory-startup --python dev/paper_figures.py -- --fig 2 --out DIR --set SET_DIR --hdri HDRI --ground SAND_DIR
      [--steps 64] [--panel 528x704] [--mid 528x528] ...
  --fig 2, 3 or 5: dry-stone post (rustic_stone_wall_02), one run writes all three. Figs. 2 and 3 also print outline
      IoU / edge px against the dense mesh (NUM lines), Fig. 5 triangle counts and wire passes (mid_*_wire.png).
  --fig 6 or 7: barrel (--barrel BLEND, Poly Haven wine_barrel_01) on cobbles (cobblestone_floor_08, --tile-size 2),
      Contact off / on / true displacement and Wall Fix 0 / 1 / true displacement at 3 and 6 cm (--fig 7 writes both;
      --fig 6 writes Fig. 6 plus one Wall Fix check panel). --under-ground 1 (default) puts a camera-invisible plane
      with the floor's mean albedo at -(Depth + 3 mm) under the Hewn floor in every panel: without it Cycles lights the
      sunk band of a Contact object from below with the HDRI's lower half.
  --limbtest (fig 2): outline softness of the Hewn limb per group-input variant (Dither, Steps, Refine, Closest/Cubic,
      pixel filter).
  Prints TEXEL (texels per screen pixel at the target and along the bottom edge, >= 1 = no magnified texture),
  CLIP (% px at 0 / 255), TIME per frame. Frames in DIR/frames.
Compose (plain Python with Pillow, outside Blender):
  python dev/paper_figures.py fig OUT FRAME.png ... [--rows N]       panels side by side, 8 px white gaps
  python dev/paper_figures.py over OUT.png FRAME.png WIRE.png         wire pass over the shaded frame
  python dev/paper_figures.py web SRC.png OUTDIR NAME                  NAME.jpg (half size) and NAME@2x.jpg, q88
Test sets come from dev/fetch_polyhaven.py (8K: rustic_stone_wall_02, cobblestone_floor_08, dense_sand).
"""
import argparse
import glob
import math
import os
import sys
import time

try:
    import bpy
except ImportError:
    bpy = None


def compose(argv):
    from PIL import Image
    gap = 8

    def strip(ims):
        h = max(i.height for i in ims)
        out = Image.new('RGB', (sum(i.width for i in ims) + gap * (len(ims) - 1), h), 'white')
        x = 0
        for i in ims:
            out.paste(i, (x, 0))
            x += i.width + gap
        return out

    mode, out, *paths = argv
    if mode == 'over':
        base = Image.open(paths[0]).convert('RGBA')
        Image.alpha_composite(base, Image.open(paths[1]).convert('RGBA')).convert('RGB').save(out)
    elif mode == 'fig':
        rows = int(paths.pop(paths.index('--rows') + 1)) if '--rows' in paths else 1
        paths = [p for p in paths if p != '--rows']
        n = len(paths) // rows
        strips = [strip([Image.open(p).convert('RGB') for p in paths[r * n:(r + 1) * n]]) for r in range(rows)]
        width = max(i.width for i in strips)
        img = Image.new('RGB', (width, sum(i.height for i in strips) + gap * (rows - 1)), 'white')
        y = 0
        for i in strips:
            img.paste(i, (0, y))
            y += i.height + gap
        img.save(out, quality=92)
    elif mode == 'web':
        src, name = out, paths[1]
        img = Image.open(src).convert('RGB')
        os.makedirs(paths[0], exist_ok=True)
        for tag, im in (('@2x', img), ('', img.resize((img.width // 2, img.height // 2), Image.LANCZOS))):
            p = os.path.join(paths[0], f'{name}{tag}.jpg')
            im.save(p, quality=88, optimize=True)
            print(f'{p} {im.width}x{im.height} {os.path.getsize(p) // 1024} KB')
    else:
        raise SystemExit(f'unknown mode {mode}')
    print('WROTE', out)


if bpy is None:
    compose(sys.argv[1:])
    raise SystemExit

import numpy as np  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'dev'))
import maps_test as M  # noqa: E402
import contact_test as CT  # noqa: E402
import polygons as P  # noqa: E402
import pom_harness as H  # noqa: E402
import module_pbr_maps  # noqa: E402
import module_pom  # noqa: E402

GREY = 0.18


def aim(cam, target, elevation, dist, azimuth=0.0, lens=50):
    """Camera 'elevation' degrees from the plane normal, on the -y side (rotated by 'azimuth')."""
    e, a = math.radians(elevation), math.radians(azimuth)
    cam.location = Vector(target) + Vector((math.sin(a) * math.sin(e), -math.cos(a) * math.sin(e), math.cos(e))) * dist
    cam.rotation_euler = (Vector(target) - cam.location).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = lens


def frame(out, name):
    path = os.path.join(out, 'frames', name + '.png')
    H.render(path)
    return H.on_black(H.read_rgba(path))[::-1]  # top row first



def look(args, sun, engine='CYCLES'):
    """HDRI alone (its own unclipped sun, also seen by the camera); the sun lamp has zero energy and only feeds the
    HDRI sun's direction to the material's self-shadow (as dev/polygons.py --hdri). AgX."""
    scene = bpy.context.scene
    scene.render.film_transparent = False
    scene.view_settings.view_transform = 'AgX'
    try:
        scene.view_settings.look = args.agx_look
    except TypeError:
        print('LOOKS', [i.identifier for i in scene.view_settings.bl_rna.properties['look'].enum_items])
        raise
    direction = P.hdri_world(args.hdri, 1.0, math.radians(args.sun_az), (GREY,) * 3)
    nt = scene.world.node_tree
    mix = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeMixShader')
    nt.links.remove(mix.inputs['Fac'].links[0])
    mix.inputs['Fac'].default_value = 0.0  # camera sees the HDRI too
    sun.data.energy = 0.0
    H.aim_light(sun, direction)
    print(f'SUN from HDRI: elevation {math.degrees(math.asin(direction[2])):.1f} deg, azimuth {args.sun_az} deg')
    set_engine(engine, args)


def set_engine(engine, args):
    scene = bpy.context.scene
    if engine == 'CYCLES':
        scene.render.engine = 'CYCLES'
        prefs = bpy.context.preferences.addons['cycles'].preferences
        prefs.compute_device_type = 'OPTIX'
        prefs.get_devices()
        for d in prefs.devices:
            d.use = d.type == 'OPTIX'
        scene.cycles.device, scene.cycles.samples = 'GPU', args.cycles_samples
        scene.cycles.use_denoising = args.denoise
        scene.cycles.max_bounces = 8
    else:
        scene.render.engine = 'BLENDER_EEVEE_NEXT' if 'BLENDER_EEVEE_NEXT' in [
            e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items] else 'BLENDER_EEVEE'
        scene.eevee.taa_render_samples = args.samples


def ground(args, size, z, grid=900, depth=0.012):
    """Real ground: dense_sand (Poly Haven, 1.8 m) as a truly displaced grid, its own maps, no AO in the albedo."""
    files = M.set_files(glob.glob(os.path.join(args.ground, '*_diff_*'))[0])
    reps = size / 1.8
    mat = M.make_material('ground', files, 'linked', 0.0, (reps, reps))
    out = mat.node_tree.nodes['Material Output']
    for link in list(out.inputs['Displacement'].links):
        mat.node_tree.links.remove(link)
    img = bpy.data.images.load(files['height'], check_existing=True)
    img.colorspace_settings.name = 'Non-Color'
    height = module_pom.read_image(img, 0)
    height = (height - height.min()) / (height.max() - height.min() + 1e-9)
    H.SHAPES['plane'] = (False, False, (reps, reps), True)
    obj = H.make_object('ground', 'plane', grid, grid, (size, size), height, depth)  # make_object sinks (1 - h) x depth
    obj.location.z = z
    for p in obj.data.polygons:
        p.use_smooth = True
    obj.data.materials.append(mat)
    obj['spom_no_contact'] = True
    return obj


def calibrate(args, cam, normal):
    """Exposure so that an 18 % grey card with this normal reads 0.18 scene linear. Sets the backdrop so it displays
    as that same mid grey."""
    scene = bpy.context.scene
    hidden = {o: o.hide_render for o in scene.objects if o.type == 'MESH'}
    for o in hidden:
        o.hide_render = True
    bpy.ops.mesh.primitive_plane_add(size=0.2, location=(0, 0, 50))
    card = bpy.context.object
    card.rotation_euler = Vector(normal).to_track_quat('Z', 'Y').to_euler()
    mat = bpy.data.materials.new('card')
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (GREY, GREY, GREY, 1)
    bsdf.inputs['Roughness'].default_value = 1.0
    bsdf.inputs['Specular IOR Level'].default_value = 0.0
    card.data.materials.append(mat)
    saved = (cam.matrix_world.copy(), cam.data.lens, scene.render.resolution_x, scene.render.resolution_y,
             scene.view_settings.view_transform, scene.view_settings.exposure, scene.render.image_settings.file_format)
    cam.location = card.location + Vector(normal) * 0.5
    cam.rotation_euler = (-Vector(normal)).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = 100
    scene.render.resolution_x = scene.render.resolution_y = 32
    scene.view_settings.view_transform, scene.view_settings.exposure = 'Standard', 0.0
    scene.render.image_settings.file_format = 'OPEN_EXR'
    path = os.path.join(args.out, 'frames', 'card.exr')
    H.render(path)
    img = bpy.data.images.load(path)
    px = np.empty(32 * 32 * 4, np.float32)
    img.pixels.foreach_get(px)
    rgb = px.reshape(32, 32, 4)[12:20, 12:20, :3].reshape(-1, 3).mean(0)
    level = rgb.mean()
    bpy.data.images.remove(img)
    bpy.data.objects.remove(card)
    (cam.matrix_world, cam.data.lens, scene.render.resolution_x, scene.render.resolution_y,
     scene.view_settings.view_transform, _, scene.render.image_settings.file_format) = saved
    scene.view_settings.exposure = math.log2(GREY / level)
    # backdrop: a camera-ray colour that lands on 0.18 after the exposure
    scene.world.node_tree.nodes['Background.001'].inputs['Color'].default_value = (GREY / 2 ** scene.view_settings.exposure,) * 3 + (1,)
    for o, h in hidden.items():
        o.hide_render = h
    print(f'CARD normal {tuple(round(v, 2) for v in normal)}: linear {level:.4f} rgb {np.round(rgb, 4)} -> exposure '
          f'{scene.view_settings.exposure:+.2f} EV')
    if args.white_balance:  # grey card neutral, as a photographer would set it
        vs = scene.view_settings
        if hasattr(vs, 'white_balance_whitepoint'):
            vs.use_white_balance = True
            vs.white_balance_whitepoint = tuple(rgb / level)
            print(f'WHITE BALANCE whitepoint {np.round(rgb / level, 3)} -> {vs.white_balance_temperature:.0f} K, tint {vs.white_balance_tint:.1f}')
        else:
            print('WHITE BALANCE not available:', [p.identifier for p in vs.bl_rna.properties if 'white' in p.identifier])


def focus(cam, point, fstop):
    """Real-lens depth of field focused on 'point' (the compared edge); fstop 0 = off."""
    cam.data.dof.use_dof = fstop > 0
    if fstop > 0:
        bpy.context.view_layer.update()
        cam.data.dof.focus_distance = (cam.matrix_world.translation - Vector(point)).length
        cam.data.dof.aperture_fstop = fstop
        print(f'DOF f/{fstop} focused at {cam.data.dof.focus_distance:.3f} m')


def texel_ratio(cam, point, texel):
    """Texels per screen pixel at 'point' and at the nearest surface hit along the frame's bottom edge (sensor fit
    auto: the 36 mm sensor spans the larger image side)."""
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    px = cam.data.sensor_width / cam.data.lens / max(scene.render.resolution_x, scene.render.resolution_y)
    d = (cam.matrix_world.translation - Vector(point)).length
    frame = [cam.matrix_world @ v for v in cam.data.view_frame(scene=scene)]
    o = cam.matrix_world.translation
    near = d
    for t in (0.1, 0.5, 0.9):  # bottom edge (view_frame corners 1, 2)
        p = frame[1].lerp(frame[2], t)
        hit, loc, *_ = scene.ray_cast(bpy.context.evaluated_depsgraph_get(), o, (p - o).normalized())
        if hit:
            near = min(near, (loc - o).length)
    print(f'TEXEL centre {d * px * 1000:.3f} mm/px -> {d * px / texel:.2f} texels/px; nearest {near * px * 1000:.3f} '
          f'mm/px -> {near * px / texel:.2f} (texel {texel * 1000:.3f} mm)')
    return near * px / texel


def clip_report(name, img):
    rgb = img[..., :3]
    lo = (rgb.max(-1) <= 0.5 / 255).mean() * 100
    hi = (rgb.max(-1) >= 254.5 / 255).mean() * 100
    print(f'CLIP {name}: {lo:.3f} % at 0, {hi:.3f} % at 255')


def shot(args, name):
    t = time.perf_counter()
    img = frame(args.out, name)
    print(f'TIME {name}: {time.perf_counter() - t:.1f} s')
    return img


def floor_material(args, ctx, obj, files, uv_scale, tile, depth=None):
    scene = bpy.context.scene
    color_img = bpy.data.images.load(files['color'], check_existing=True)
    values = M.file_values(files['height'], (color_img.size[1], color_img.size[0]))
    _, lo, hi = module_pbr_maps.height_from_file(values, tile)
    scale = depth / (hi - lo) if depth else args.scale
    scene.spom.tile_bool, scene.spom.depth = tile, scale * (hi - lo)
    mat = M.make_material(f'{obj.name}_mat', files, 'linked', scale, uv_scale)
    obj.data.materials.append(mat)
    obj.data.materials.append(bpy.data.materials.new('cap'))
    t = time.perf_counter()
    M.generate(ctx, obj, mat)
    print(f'GENERATE {time.perf_counter() - t:.1f} s, texture {color_img.size[0]} px')
    node = mat.node_tree.nodes[module_pom.NODE_NAME]
    height = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)
    print(f'DEPTH {node.inputs["Depth"].default_value * 1000:.1f} mm, height image {height.shape}')
    return mat, node, height, color_img.size[0]


def solo(objects, keep):
    for o in objects:
        o.hide_render = o not in keep


def unhook():
    """Drop the add-on's depsgraph handlers: they re-bake pom_* on any new mesh (the plain-POM copy, the GT)."""
    for h in list(bpy.app.handlers.depsgraph_update_post):
        if 'SilhouettePOM' in getattr(h, '__module__', ''):
            bpy.app.handlers.depsgraph_update_post.remove(h)


def scaled(obj, s, sz=None):
    obj.data.transform(Matrix.Diagonal((s, s, sz or s, 1.0)))
    obj.data.update()
    return obj


S, SZ = 0.4, 0.8  # pillar: harness cylinder (r 0.6, h 2) -> r 0.24 m, 1.6 m tall; stone wall tile 1.51 x 1.5 m


def post_shape(obj, taper=0.04, lean=1.0):
    """Irregular post: radius shrinks by 'taper' from foot to top, axis leans 'lean' degrees towards +x. The same
    transform goes on the Hewn mesh and on the true-displacement meshes (before their pom_* bake)."""
    co = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    t = (co[:, 2] + SZ) / (2 * SZ)
    co[:, :2] *= (1 - taper * t)[:, None]
    co[:, 0] += math.tan(math.radians(lean)) * (co[:, 2] + SZ)
    obj.data.vertices.foreach_set('co', co.ravel())
    obj.data.update()
    return obj


def gt_post(name, res, height, depth, taper=0.04, lean=1.0):
    """True-displacement post with the SAME base shape as the Hewn mesh: shape the undisplaced cylinder first
    (post_shape), then push each vertex inward along the shaped surface's normal by its own displacement."""
    base = scaled(H.make_object(name, 'cylinder', *res, None), S, SZ)
    disp = scaled(H.make_object(name + '_d', 'cylinder', *res, None, height, depth / S), S, SZ)
    n = len(base.data.vertices)
    b, d = np.empty(n * 3, np.float32), np.empty(n * 3, np.float32)
    base.data.vertices.foreach_get('co', b)
    disp.data.vertices.foreach_get('co', d)
    b, d = b.reshape(-1, 3), d.reshape(-1, 3)
    amount = np.hypot(b[:, 0], b[:, 1]) - np.hypot(d[:, 0], d[:, 1])  # inward, along the unshaped radial normal
    bpy.data.objects.remove(disp)
    post_shape(base, taper, lean)
    b = np.empty(n * 3, np.float32)
    base.data.vertices.foreach_get('co', b)
    b = b.reshape(-1, 3)
    radial = np.hypot(d[:, 0], d[:, 1]).clip(1e-9)
    dx, dy = d[:, 0] / radial, d[:, 1] / radial
    nz = 0.6 * S * taper / (2 * SZ) - dx * math.tan(math.radians(lean))
    nrm = np.stack([dx, dy, np.full_like(dx, 0) + nz], 1)
    nrm /= np.linalg.norm(nrm, axis=1, keepdims=True)
    side = np.abs(b[:, 2]) < SZ - 1e-6  # caps keep their shape
    b[side] -= amount[side, None] * nrm[side]
    base.data.vertices.foreach_set('co', b.ravel())
    base.data.update()
    return base


def sand(args, size, z, foot=None, grid=1600, depth=0.012):
    """dense_sand (CC0, 1.8 m) as a displaced grid, dense near the origin (1.5 mm) and coarse far out (27 mm),
    large-scale tone variation in the material, and a ragged berm of sand against the post foot ('foot' = radius)."""
    files = M.set_files(glob.glob(os.path.join(args.ground, '*_diff_*'))[0])
    mat = M.make_material('ground', files, 'linked', 0.0, (1.0, 1.0))
    nt = mat.node_tree
    for link in list(nt.nodes['Material Output'].inputs['Displacement'].links):
        nt.links.remove(link)
    # tone variation over metres (wet / dry, compacted / loose)
    bsdf = nt.nodes['Principled BSDF']
    color = bsdf.inputs['Base Color'].links[0].from_socket
    noise = nt.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = 0.35
    noise.inputs['Detail'].default_value = 4
    nt.links.new(nt.nodes['Texture Coordinate'].outputs['Object'], noise.inputs['Vector'])
    ramp = nt.nodes.new('ShaderNodeMapRange')
    ramp.inputs['From Min'].default_value, ramp.inputs['From Max'].default_value = 0.35, 0.65
    ramp.inputs['To Min'].default_value, ramp.inputs['To Max'].default_value = 0.78, 1.1
    nt.links.new(noise.outputs['Fac'], ramp.inputs['Value'])
    mul = nt.nodes.new('ShaderNodeMix')
    mul.data_type, mul.blend_type = 'RGBA', 'MULTIPLY'
    mul.inputs['Factor'].default_value = 1.0
    nt.links.new(color, mul.inputs['A'])
    nt.links.new(ramp.outputs['Result'], mul.inputs['B'])
    nt.links.new(mul.outputs['Result'], bsdf.inputs['Base Color'])
    img = bpy.data.images.load(files['height'], check_existing=True)
    img.colorspace_settings.name = 'Non-Color'
    height = module_pom.read_image(img, 0)
    height = (height - height.min()) / (height.max() - height.min() + 1e-9)
    t = np.linspace(-1, 1, grid + 1)
    xs = size / 2 * (0.15 * t + 0.85 * t ** 3)
    X, Y = np.meshgrid(xs, xs)
    Z = -(1 - H.sample(height, X / 1.8, Y / 1.8, True)) * depth
    if foot:
        r, ang = np.hypot(X, Y), np.arctan2(Y, X)
        ragged = 1 + 0.35 * np.sin(3 * ang + 1.0) + 0.25 * np.sin(7 * ang + 2.0) + 0.15 * np.sin(13 * ang)
        Z = Z + 0.028 * ragged * np.exp(-np.maximum(r - foot, 0) / (0.05 * ragged))
    ny, nx = X.shape
    i, j = np.meshgrid(np.arange(ny - 1), np.arange(nx - 1), indexing='ij')
    base = (i * nx + j).ravel()
    quads = np.stack([base, base + 1, base + nx + 1, base + nx], 1)
    mesh = bpy.data.meshes.new('ground')
    mesh.vertices.add(nx * ny)
    mesh.vertices.foreach_set('co', np.stack([X, Y, Z + z], -1).astype(np.float32).ravel())
    mesh.loops.add(quads.size)
    mesh.loops.foreach_set('vertex_index', quads.astype(np.int32).ravel())
    mesh.polygons.add(len(quads))
    mesh.polygons.foreach_set('loop_start', np.arange(0, quads.size, 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.polygons.foreach_set('use_smooth', np.ones(len(quads), bool))
    uv = mesh.uv_layers.new(name='UVMap')
    loops = quads.ravel()
    uv.data.foreach_set('uv', np.stack([X.ravel()[loops], Y.ravel()[loops]], -1).astype(np.float32).ravel() / 1.8)
    mesh.update()
    obj = bpy.data.objects.new('ground', mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.data.materials.append(mat)
    obj['spom_no_contact'] = True
    return obj


def masks(args, objs, show, hide=(), samples=64):
    """Alpha of 'show' alone (film transparent, no DOF): {name: HxW alpha}."""
    scene, cam = bpy.context.scene, bpy.context.scene.camera
    saved = (scene.render.film_transparent, cam.data.dof.use_dof, scene.render.engine,
             scene.cycles.samples, {o: o.hide_render for o in hide})
    scene.render.film_transparent, cam.data.dof.use_dof = True, False
    scene.cycles.samples = samples
    for o in hide:
        o.hide_render = True
    out = {}
    for name, o in show.items():
        solo(objs, [o])
        out[name] = shot_alpha(args, f'mask_{name}')
    scene.render.film_transparent, cam.data.dof.use_dof, scene.render.engine, scene.cycles.samples, hidden = saved
    for o, h in hidden.items():
        o.hide_render = h
    return out


def shot_alpha(args, name):
    path = os.path.join(args.out, 'frames', name + '.png')
    H.render(path)
    return H.read_rgba(path)[::-1][..., 3]


def soft_width(a):
    """Partly covered pixels per fully-inside outline pixel: how wide the outline's blur is (0 = hard edge)."""
    g = a > 0.5
    inner = g[1:-1, 1:-1] & g[:-2, 1:-1] & g[2:, 1:-1] & g[1:-1, :-2] & g[1:-1, 2:]
    outline = max(g[1:-1, 1:-1].sum() - inner.sum(), 1)
    return ((a > 0.04) & (a < 0.96)).sum() / outline


def holdout():
    hold = bpy.data.materials.get('hold_all') or bpy.data.materials.new('hold_all')
    if not hold.node_tree or 'Holdout' not in hold.node_tree.nodes:
        hold.use_nodes = True
        hold.node_tree.nodes.clear()
        hold.node_tree.links.new(hold.node_tree.nodes.new('ShaderNodeHoldout').outputs[0],
                                 hold.node_tree.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])
    return hold


def base_mask(args, obj, name, samples=64):
    """Where 'obj' is seen (1 - alpha with obj as holdout, film transparent, no DOF), everything else unchanged."""
    scene, cam = bpy.context.scene, bpy.context.scene.camera
    saved = [s.material for s in obj.material_slots]
    for s in obj.material_slots:
        s.material = holdout()
    old = (scene.render.film_transparent, cam.data.dof.use_dof, scene.cycles.samples)
    scene.render.film_transparent, cam.data.dof.use_dof, scene.cycles.samples = True, False, samples
    a = 1 - shot_alpha(args, name)
    scene.render.film_transparent, cam.data.dof.use_dof, scene.cycles.samples = old
    for s, m in zip(obj.material_slots, saved):
        s.material = m
    return a


def base_line(a, b):
    """Mean |row difference| of the lowest covered pixel per column, over columns covered in both (px)."""
    def low(m):
        m = m > 0.5
        rows = np.where(m.any(0), m.shape[0] - 1 - np.argmax(m[::-1], 0), -1)
        return rows
    la, lb = low(a), low(b)
    ok = (la >= 0) & (lb >= 0)
    return float(np.abs(la[ok] - lb[ok]).mean()), int(ok.sum())


def wire_pass(args, obj, others, name):
    """Mesh edges of 'obj' only, 1 px, occluded by itself and the scene: RGBA with alpha on the edges."""
    scene = bpy.context.scene
    wire = bpy.data.materials.get('wire_over') or bpy.data.materials.new('wire_over')
    if not wire.node_tree or 'Wireframe' not in wire.node_tree.nodes:
        wire.use_nodes = True
        nt = wire.node_tree
        nt.nodes.clear()
        w = nt.nodes.new('ShaderNodeWireframe')
        w.use_pixel_size = True
        w.inputs['Size'].default_value = args.wire_px
        mix = nt.nodes.new('ShaderNodeMixShader')
        em = nt.nodes.new('ShaderNodeEmission')
        em.inputs['Strength'].default_value = 1.0
        em.inputs['Color'].default_value = (1.0, 0.45, 0.05, 1)
        nt.links.new(w.outputs['Fac'], mix.inputs['Fac'])
        nt.links.new(nt.nodes.new('ShaderNodeHoldout').outputs[0], mix.inputs[1])
        nt.links.new(em.outputs[0], mix.inputs[2])
        nt.links.new(mix.outputs[0], nt.nodes.new('ShaderNodeOutputMaterial').inputs['Surface'])
    hold = holdout()
    saved = {o: list(o.data.materials) for o in [obj] + others}
    for o in [obj] + others:
        for k in range(len(o.data.materials)):
            o.data.materials[k] = wire if o is obj else hold
    old = (scene.render.film_transparent, scene.cycles.samples, scene.camera.data.dof.use_dof, scene.view_settings.exposure)
    scene.render.film_transparent, scene.cycles.samples, scene.camera.data.dof.use_dof = True, 32, False
    path = os.path.join(args.out, 'frames', name + '.png')
    H.render(path)
    scene.render.film_transparent, scene.cycles.samples, scene.camera.data.dof.use_dof, scene.view_settings.exposure = old
    for o, mats in saved.items():
        for k, m in enumerate(mats):
            o.data.materials[k] = m
    return path


VARIANTS = {  # limb softness test: Hewn group inputs / height interpolation / pixel filter
    'default': {}, 'dither0': {'Dither': 0.0}, 'refine8': {'Refine Steps': 8}, 'steps64': {'Steps': 64},
    'steps64_refine8': {'Steps': 64, 'Refine Steps': 8}, 'closest': {'interp': 'Closest'},
    'cubic': {'interp': 'Cubic'}, 'filter0': {'filter': 0.01}}


def set_variant(mat, node, v, saved=None):
    group = node.node_tree
    for k, val in v.items():
        if k == 'interp':
            for n in group.nodes:
                if n.bl_idname == 'ShaderNodeTexImage' and n.image and n.image.name.endswith('_pom_height'):
                    n.interpolation = val
        elif k == 'filter':
            bpy.context.scene.cycles.filter_width = val
        else:
            node.inputs[k].default_value = val


def fig_post(args, ctx, files, sun, cam):
    """Figs. 2, 3, 5 on an irregular dry-stone post (0.48 m wide at the foot, 4 % taper, 1 deg lean, 1.6 m)
    standing in a sand berm. --limbtest: only the limb softness variants (masks + frames)."""
    uv_scale = (1.0, 2 * SZ / 1.5)
    H.SHAPES['cylinder'] = (True, False, uv_scale, True)
    coarse = tuple(int(v) for v in args.coarse.split('x'))
    pom = post_shape(scaled(H.make_object('pillar', 'cylinder', *coarse, None), S, SZ))
    mat, node, height, tex = floor_material(args, ctx, pom, files, uv_scale, True)
    unhook()
    if args.steps:
        node.inputs['Steps'].default_value = args.steps
    cap = pom.data.materials[1]
    cap.use_nodes = True
    cap.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (0.35, 0.3, 0.25, 1)
    depth = node.inputs['Depth'].default_value
    gt_mat = CT.gt_material(mat)
    gt_mat.node_tree.nodes[module_pom.NODE_NAME].inputs['AO Strength'].default_value = 0.0
    plain = pom.copy()
    plain.data = pom.data.copy()
    plain.data.attributes.remove(plain.data.attributes['pom_II'])
    bpy.context.scene.collection.objects.link(plain)
    meshes = {}
    for name, res in (('displaced_light', coarse), ('displaced_dense', (4096, 2560))):
        if args.limbtest and name == 'displaced_light':
            continue
        o = gt_post(name, res, height, depth)
        o.data.materials.append(gt_mat)
        o.data.materials.append(cap)
        module_pom.bake_surface_attributes(o.data)
        meshes[name] = o
    dense, light = meshes['displaced_dense'], meshes.get('displaced_light')
    gnd = sand(args, 16.0, -SZ + args.sink, foot=0.6 * S)
    look(args, sun)
    calibrate(args, cam, (0, 0, 1))
    posts = [o for o in (pom, plain, light, dense) if o]
    for o in posts:
        print(f'TRIANGLES {o.name}: {P.triangles(o):,}')
    out = {}
    texel = 2 * math.pi * 0.6 * S / uv_scale[0] / tex
    target = Vector((-0.2, -0.1, -SZ + args.limb_z))
    aim(cam, target, 90 - args.limb_elev, args.dist, azimuth=args.limb_az, lens=args.lens)
    ratio = texel_ratio(cam, target, texel)
    limb_point = Vector((-0.6 * S * (1 - 0.04 * args.limb_z / (2 * SZ)) + math.tan(math.radians(1)) * args.limb_z, 0,
                         target.z))
    focus(cam, limb_point, args.fstop_limb)

    if args.limbtest:
        m = masks(args, posts, {'gt': dense}, hide=[gnd])
        g = m['gt']
        print(f'LIMB gt: soft width {soft_width(g):.2f}')
        for vname, v in VARIANTS.items():
            saved = {k: node.inputs[k].default_value for k in v if k in node.inputs}
            set_variant(mat, node, v)
            mv = masks(args, posts, {f'hewn_{vname}': pom}, hide=[gnd])[f'hewn_{vname}']
            if 'filter' in v:
                gf = masks(args, posts, {'gt_filter0': dense}, hide=[gnd])['gt_filter0']
                print(f'LIMB gt filter0: soft width {soft_width(gf):.2f}')
            iou, edge = CT.mask_metrics(mv, g if 'filter' not in v else gf)
            print(f'LIMB {vname}: soft width {soft_width(mv):.2f}, IoU {iou:.4f}, edge {edge:.2f} px')
            solo(posts, [pom])
            shot(args, f'limbtest_{vname}')
            for k, val in saved.items():
                node.inputs[k].default_value = val
            if 'interp' in v:
                set_variant(mat, node, {'interp': 'Linear'})
            bpy.context.scene.cycles.filter_width = 1.5
        solo(posts, [dense])
        shot(args, 'limbtest_gt')
        return {}

    if args.masksonly:
        m = masks(args, posts, {'plain': plain, 'hewn': pom, 'gt': dense}, hide=[gnd])
        for k in ('plain', 'hewn'):
            iou, edge = CT.mask_metrics(m[k], m['gt'])
            print(f'NUM fig2 {k} vs gt (limb, Cycles): IoU {iou:.4f}, edge {edge:.2f} px')
        bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = args.mid
        aim(cam, Vector((0, 0, -SZ + args.mid_z)), 90 - args.mid_elev, args.mid_dist, azimuth=0, lens=args.mid_lens)
        mc = masks(args, posts, {'mid_hewn_cycles': pom, 'mid_gt': dense}, hide=[gnd])
        iou, edge = CT.mask_metrics(mc['mid_hewn_cycles'], mc['mid_gt'])
        print(f'NUM fig3 hewn cycles vs gt: IoU {iou:.4f}, edge {edge:.2f} px')
        return {}
    row = []
    for name, o in (('plain', plain), ('hewn', pom), ('gt', dense)):
        if args.gtonly and o is not dense:
            continue
        solo(posts, [o])
        row.append(shot(args, f'limb_{name}'))
    out['fig2_limb'] = [row]
    m = masks(args, posts, {'plain': plain, 'hewn': pom, 'gt': dense}, hide=[gnd])
    for k in ('plain', 'hewn'):
        iou, edge = CT.mask_metrics(m[k], m['gt'])
        print(f'NUM fig2 {k} vs gt (limb, Cycles): IoU {iou:.4f}, edge {edge:.2f} px, soft {soft_width(m[k]):.2f} '
              f'(gt {soft_width(m["gt"]):.2f})')

    bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = args.mid
    aim(cam, Vector((0, 0, -SZ + args.mid_z)), 90 - args.mid_elev, args.mid_dist, azimuth=0, lens=args.mid_lens)
    texel_ratio(cam, (0, -0.6 * S, 0), texel)
    focus(cam, Vector((0, -0.6 * S, -SZ + args.mid_z)), args.fstop_mid)
    shaded, wires = {}, {}
    for o in (pom, light, dense):
        if args.gtonly and o is pom:
            continue
        solo(posts, [o])
        t = time.perf_counter()
        shaded[o.name] = shot(args, f'mid_{o.name}_cycles')
        print(f'FRAMETIME {o.name} Cycles {args.cycles_samples} spp: {time.perf_counter() - t:.1f} s')
    for o in (pom, light):
        solo(posts, [o])
        wires[o.name] = wire_pass(args, o, [gnd], f'mid_{o.name}_wire')
    mc = masks(args, posts, {'mid_hewn_cycles': pom, 'mid_gt': dense}, hide=[gnd])
    if args.gtonly:  # Hewn / plain frames kept from the earlier run; only the true-displacement meshes changed
        iou, edge = CT.mask_metrics(mc['mid_hewn_cycles'], mc['mid_gt'])
        print(f'NUM fig3 hewn cycles vs gt (Cycles): IoU {iou:.4f}, edge {edge:.2f} px')
        print('WIRES ' + ' '.join(wires.values()))
        return {}
    solo(posts, [pom])
    set_engine('EEVEE', args)
    eevee = shot(args, 'mid_pillar_eevee')
    me = masks(args, posts, {'mid_hewn_eevee': pom}, hide=[gnd])
    for k, a in (('cycles', mc['mid_hewn_cycles']), ('eevee', me['mid_hewn_eevee'])):
        iou, edge = CT.mask_metrics(a, mc['mid_gt'])
        print(f'NUM fig3 hewn {k} vs gt (Cycles): IoU {iou:.4f}, edge {edge:.2f} px')
    out['fig3_engines'] = [[eevee, shaded['pillar'], shaded['displaced_dense']]]
    out['fig5_polygons'] = [[shaded['pillar'], shaded['displaced_light'], shaded['displaced_dense']]]
    print('WIRES ' + ' '.join(wires.values()))
    return out


def floor_scene(args, ctx, files, size=3.0):
    reps = size / args.tile_size
    H.SHAPES['plane'] = (False, False, (reps, reps), True)
    floor = H.make_object('floor', 'plane', 1, 1, (size, size))
    mat, node, height, tex = floor_material(args, ctx, floor, files, (reps, reps), True, args.depth)
    return floor, mat, node, height, tex, size, reps


def gt_region(floor, mat, node, height, region, step, size, reps):
    spec = ('region', region, step, size, (reps, reps), True)
    gt = CT.gt_region('floor_gt', spec, height, node.inputs['Depth'].default_value)
    gt_mat = CT.gt_material(mat)
    gt_mat.node_tree.nodes[module_pom.NODE_NAME].inputs['AO Strength'].default_value = 0.0
    gt.data.materials.append(gt_mat)
    gt.data.materials.append(floor.data.materials[1])
    module_pom.bake_surface_attributes(gt.data)
    print(f'GT region {region} step {step * 1000:.2f} mm: {len(gt.data.polygons):,} quads')
    return gt


def barrel(args):
    """Poly Haven wine_barrel_01 (CC0 scan), its parts joined into one mesh, standing on the floor's top plane."""
    with bpy.data.libraries.load(args.barrel, link=False) as (src, dst):
        dst.objects = list(src.objects)
    meshes = [o for o in dst.objects if o.type == 'MESH']
    for o in meshes:
        bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.update()
    for o in meshes:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
    body = max(meshes, key=lambda o: len(o.data.vertices))
    with bpy.context.temp_override(active_object=body, selected_editable_objects=meshes, selected_objects=meshes):
        bpy.ops.object.join()
    obj = body
    bpy.context.view_layer.update()
    co = np.array([obj.matrix_world @ v.co for v in obj.data.vertices])
    obj.location += Vector((-0.3 - (co[:, 0].min() + co[:, 0].max()) / 2, 0.25 - (co[:, 1].min() + co[:, 1].max()) / 2,
                            -co[:, 2].min()))
    bpy.context.view_layer.update()
    print(f'BARREL {obj.name} ({len(meshes)} parts): {tuple(round(v, 3) for v in obj.dimensions)} m')
    for m in {s.material for s in obj.material_slots if s.material}:
        dust(m)
    return obj


def dust(mat, top=0.22, colour=(0.42, 0.37, 0.30, 1)):
    """Dust on the lower part of an object: base colour towards dry dust and rougher, fading out by 'top' m (world z),
    broken up by noise. Same material in every panel."""
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled')
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(geo.outputs['Position'], sep.inputs['Vector'])
    fade = nt.nodes.new('ShaderNodeMapRange')
    fade.interpolation_type = 'SMOOTHSTEP'
    fade.inputs['From Min'].default_value, fade.inputs['From Max'].default_value = top, 0.0
    fade.inputs['To Min'].default_value, fade.inputs['To Max'].default_value = 0.0, 0.75
    nt.links.new(sep.outputs['Z'], fade.inputs['Value'])
    noise = nt.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value, noise.inputs['Detail'].default_value = 18.0, 8.0
    nt.links.new(geo.outputs['Position'], noise.inputs['Vector'])
    blot = nt.nodes.new('ShaderNodeMapRange')
    blot.inputs['From Min'].default_value, blot.inputs['From Max'].default_value = 0.35, 0.7
    nt.links.new(noise.outputs['Fac'], blot.inputs['Value'])
    fac = nt.nodes.new('ShaderNodeMath')
    fac.operation = 'MULTIPLY'
    nt.links.new(fade.outputs['Result'], fac.inputs[0])
    nt.links.new(blot.outputs['Result'], fac.inputs[1])
    for name, value in (('Base Color', colour), ('Roughness', 0.95)):
        sock = bsdf.inputs[name]
        mix = nt.nodes.new('ShaderNodeMix')
        mix.data_type = 'RGBA' if name == 'Base Color' else 'FLOAT'
        a, b = (mix.inputs['A'], mix.inputs['B']) if name == 'Base Color' else (mix.inputs[2], mix.inputs[3])
        if sock.links:
            nt.links.new(sock.links[0].from_socket, a)
        else:
            a.default_value = sock.default_value
        b.default_value = value
        nt.links.new(fac.outputs[0], mix.inputs['Factor'])
        nt.links.new(mix.outputs['Result'], sock)


def under_ground(floor, depth, files, gap=0.003):
    """Camera-invisible plane at -(Depth + gap) under the Hewn floor, the floor's mean albedo, rough diffuse.
    Without it, Cycles rays leaving the sunk band of a Contact object downward / sideways never meet the floor mesh
    and pick up the HDRI's lower half (orange band). True displacement is unaffected (the plane is below its relief)."""
    img = bpy.data.images.load(files['color'], check_existing=True).copy()
    img.scale(64, 64)
    px = np.empty(64 * 64 * 4, np.float32)
    img.pixels.foreach_get(px)
    bpy.data.images.remove(img)
    albedo = px.reshape(-1, 4)[:, :3].mean(0)  # linear (scene-referred float buffer)
    size = floor.dimensions.x * 1.5
    plane = H.make_object('under_ground', 'plane', 1, 1, (size, size))
    plane.location = floor.location.x, floor.location.y, floor.location.z - depth - gap
    plane.visible_camera = False
    plane['spom_no_contact'] = True
    mat = bpy.data.materials.new('under_ground')
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes['Principled BSDF']
    bsdf.inputs['Base Color'].default_value = (*albedo, 1)
    bsdf.inputs['Roughness'].default_value = 1.0
    plane.data.materials.append(mat)
    print(f'UNDER GROUND at z {plane.location.z:.4f} m, albedo {np.round(albedo, 3)}')
    return plane


def fig_floor(args, ctx, files, sun, cam):
    """Fig. 6: barrel foot on the cobbles, parallax only | Contact (object map) | true displacement.
    Fig. 7: one stone at a steep view, Wall Fix 0 | 1 | true displacement."""
    floor, mat, node, height, tex, size, reps = floor_scene(args, ctx, files)
    texel = size / reps / tex
    if args.under_ground:
        under_ground(floor, node.inputs['Depth'].default_value, files)
    obj = barrel(args)
    CT.contact_op(ctx, floor, [obj], True)  # settle on the relief (as dev/contact_test.py)
    CT.remove_op(ctx, floor)
    obj['spom_no_contact'] = True
    look(args, sun)
    calibrate(args, cam, (0, 0, 1))
    out = {}
    foot = Vector((obj.location.x, obj.location.y - obj.dimensions.y / 2, 0.02))
    aim(cam, foot, args.contact_elev, args.contact_dist, azimuth=0, lens=args.lens)
    bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = args.wide
    texel_ratio(cam, foot, texel)
    focus(cam, foot, args.fstop_contact)
    row = [shot(args, 'contact_pom')]
    bm = {'pom': base_mask(args, obj, 'mask_contact_pom')}
    CT.contact_op(ctx, floor, [obj], False)
    row.append(shot(args, 'contact_map'))
    bm['map'] = base_mask(args, obj, 'mask_contact_map')
    x, y = foot.x, foot.y
    gt = gt_region(floor, mat, node, height, (x - 0.75, x + 0.75, y - 1.0, y + 1.4), 0.0008, size, reps)
    floor.hide_render = True
    row.append(shot(args, 'contact_gt'))
    backdrop = H.make_object('backdrop', 'plane', 1, 1, (6.0, 6.0))  # alpha 1 outside the GT region, as the floor
    backdrop.location.z = -0.3
    bm['gt'] = base_mask(args, obj, 'mask_contact_gt')
    bpy.data.objects.remove(backdrop)
    for k in ('pom', 'map'):
        err, cols = base_line(bm[k], bm['gt'])
        iou, edge = CT.mask_metrics(bm[k], bm['gt'])
        print(f'NUM fig6 {k} vs gt: base line {err:.2f} px over {cols} columns, object IoU {iou:.4f}, edge {edge:.2f} px')
    out['fig6_contact'] = [row]
    bpy.data.objects.remove(gt)
    obj.hide_render = True
    floor.hide_render = False
    if args.fig == '6':  # Fig. 7 check only: one Wall Fix panel at the generated depth, to diff against a Fig. 7 run
        bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = args.panel
        target = Vector(tuple(float(v) for v in args.target.split(',')))
        aim(cam, target, args.elev, args.dist, azimuth=0, lens=args.lens)
        focus(cam, target, 0)
        node.inputs['Wall Fix'].default_value = 0.0
        shot(args, 'check_wallfix_6cm_0')
        return out

    bpy.context.scene.render.resolution_x, bpy.context.scene.render.resolution_y = args.panel
    target = Vector(tuple(float(v) for v in args.target.split(',')))
    aim(cam, target, args.elev, args.dist, azimuth=0, lens=args.lens)
    texel_ratio(cam, target, texel)
    focus(cam, target, 0)
    rows = []
    disp = next(n for n in mat.node_tree.nodes if n.bl_idname == 'ShaderNodeDisplacement')
    for depth in (0.03, args.depth):
        d0 = node.inputs['Depth'].default_value
        if abs(d0 - depth) > 1e-4:  # re-Generate: AO / walls / derived maps follow the depth
            disp.inputs['Scale'].default_value *= depth / d0
            bpy.context.scene.spom.depth = depth
            t = time.perf_counter()
            M.generate(ctx, floor, mat)
            node = mat.node_tree.nodes[module_pom.NODE_NAME]
            print(f'REGENERATE {time.perf_counter() - t:.1f} s, DEPTH {node.inputs["Depth"].default_value * 1000:.1f} mm')
        tag = f'{round(node.inputs["Depth"].default_value * 100)}cm'
        floor.hide_render = False
        row = []
        for wf in (0.0, 1.0):
            node.inputs['Wall Fix'].default_value = wf
            row.append(shot(args, f'wallfix_{tag}_{int(wf)}'))
        gt = gt_region(floor, mat, node, height, (target.x - 0.4, target.x + 0.4, target.y - 0.55, target.y + 1.8),
                       0.0006, size, reps)
        floor.hide_render = True
        row.append(shot(args, f'wallfix_{tag}_gt'))
        bpy.data.objects.remove(gt)
        rows.append(row)
    out['fig7_wallfix'] = rows
    return out


def main():
    argv = sys.argv[sys.argv.index('--') + 1:]
    p = argparse.ArgumentParser()
    p.add_argument('--fig', required=True, choices=['2', '3', '5', '6', '7'])
    p.add_argument('--set', required=True)
    p.add_argument('--out', required=True)
    p.add_argument('--hdri', required=True)
    p.add_argument('--tile-size', type=float, default=1.5, help='real width (m) of the floor set')
    p.add_argument('--sun-az', type=float, default=205)
    p.add_argument('--scale', type=float, default=0.06)
    p.add_argument('--depth', type=float, default=0.06)
    p.add_argument('--samples', type=int, default=64)
    p.add_argument('--cycles-samples', type=int, default=768)
    p.add_argument('--panel', default='528x704')
    p.add_argument('--lens', type=float, default=85)
    p.add_argument('--dist', type=float, default=0.7)
    p.add_argument('--elev', type=float, default=68)
    p.add_argument('--target', default='0.35,-0.4,0.0')
    p.add_argument('--ground', required=True, help='dense_sand set folder')
    p.add_argument('--barrel', help='wine_barrel_01 .blend (figs 6, 7)')
    p.add_argument('--agx-look', default='AgX - Medium High Contrast')
    p.add_argument('--denoise', action='store_true')
    p.add_argument('--limb-elev', type=float, default=36)
    p.add_argument('--limb-az', type=float, default=0)
    p.add_argument('--limb-z', type=float, default=0.6)
    p.add_argument('--sink', type=float, default=0.015)
    p.add_argument('--white-balance', action='store_true')
    p.add_argument('--under-ground', type=int, default=1, help='figs 6/7: camera-invisible plane under the Hewn floor (1/0)')
    p.add_argument('--coarse', default='64x64', help='post: segments x rings of the light mesh')
    p.add_argument('--limbtest', action='store_true')
    p.add_argument('--gtonly', action='store_true', help='fig 2: re-render only the true-displacement panels, wires and masks')
    p.add_argument('--wire-px', type=float, default=1.0)
    p.add_argument('--masksonly', action='store_true', help='fig 2: outline numbers only (limb + mid view)')
    p.add_argument('--steps', type=int, default=0, help='pillar: Steps input after Generate (0 = as generated)')
    p.add_argument('--fstop-limb', type=float, default=0)
    p.add_argument('--fstop-mid', type=float, default=0)
    p.add_argument('--fstop-contact', type=float, default=0)
    p.add_argument('--mid-z', type=float, default=0.55, help='pillar: aim height above its foot')
    p.add_argument('--mid', default='528x528')
    p.add_argument('--mid-elev', type=float, default=28)
    p.add_argument('--mid-dist', type=float, default=3.4)
    p.add_argument('--mid-lens', type=float, default=70)
    p.add_argument('--wide', default='800x480')
    p.add_argument('--contact-elev', type=float, default=72)
    p.add_argument('--contact-dist', type=float, default=1.4)
    args = p.parse_args(argv)
    args.out, args.set = os.path.abspath(args.out), os.path.abspath(args.set)
    args.hdri, args.ground = os.path.abspath(args.hdri), os.path.abspath(args.ground)
    args.barrel = args.barrel and os.path.abspath(args.barrel)
    args.panel, args.mid, args.wide = [tuple(int(v) for v in s.split('x')) for s in (args.panel, args.mid, args.wide)]
    os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
    M.install()
    files = M.set_files(glob.glob(os.path.join(args.set, '*_diff_*'))[0])
    ctx = M.node_editor()
    sun, cam = H.setup_scene('eevee', args.panel)
    scene = bpy.context.scene
    scene.eevee.taa_render_samples = args.samples
    scene.spom.light, scene.spom.quality_enum = sun, 'MEDIUM'
    print(f'Blender {bpy.app.version_string}, set {os.path.basename(args.set)}, HDRI {os.path.basename(args.hdri)}')
    t0 = time.perf_counter()
    figs = (fig_post if args.fig in '235' else fig_floor)(args, ctx, files, sun, cam)
    for name, rows in figs.items():
        for r, row in enumerate(rows):
            for c, img in enumerate(row):
                clip_report(f'{name} r{r}c{c}', img)
    print(f'TOTAL {time.perf_counter() - t0:.0f} s')
    M.addon_utils.disable(M.NAME)


if __name__ == '__main__':
    main()
