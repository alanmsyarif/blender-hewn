"""Sharp edges (module_pom.bake_edges): a Hewn cube's outline and interior sharp-edge 3D hit positions against ground
truth, the intersection of its six inward-carved slabs ray-marched in numpy from the same camera and height map.

    BLENDER_USER_SCRIPTS=<temp dir with an addons folder> blender -b --factory-startup --python dev/edge_test.py -- SET_DIR OUT_DIR [DISPLACEMENT_SCALE] [cycles]

Fails if the outline differs from ground truth by more than EDGE_KEEP of what a straight-edged cube gets wrong, or if
interior sharp-edge hits past the entry face's depth deviate from ground truth (1D edge stretching)."""
import glob, math, os, sys
import bpy, numpy as np
from mathutils import Vector
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maps_test as M
import pom_harness as H
import module_pom
argv = sys.argv[sys.argv.index('--') + 1:]
SET, OUT = argv[0], argv[1]
DEPTH = float(argv[2]) if len(argv) > 2 else 0.03
TAG = argv[3] if len(argv) > 3 else 'eevee'
EDGE_KEEP = 0.1
M.install()
ctx = M.node_editor()
RES = (960, 720)
sun, cam = H.setup_scene('eevee', RES)
bpy.ops.mesh.primitive_cube_add(size=2)
cube = bpy.context.active_object
files = M.set_files(glob.glob(os.path.join(SET, '*_diff_*'))[0])
sc = bpy.context.scene
sc.spom.tile_bool, sc.spom.depth = False, DEPTH
mat = M.make_material('cube', files, 'linked', DEPTH, (2.0, 2.0))
cube.data.materials.append(mat)
M.generate(ctx, cube, mat)
pom = mat.node_tree.nodes[module_pom.NODE_NAME]
DEPTH = float(pom.inputs['Depth'].default_value)
print('EDGE node depth', pom.inputs['Depth'].default_value, 'uv scale', tuple(pom.inputs['UV Scale'].default_value), 'attrs', [a.name for a in cube.data.attributes if a.name.startswith('pom')])
cam.location = (3.6, -4.4, 3.4)
cam.rotation_euler = (Vector((0, 0, 0.1)) - cam.location).to_track_quat('-Z', 'Y').to_euler()
cam.data.lens = 50
sc.render.film_transparent = True
sc.world.use_nodes = True
bg = sc.world.node_tree.nodes.get('Background')
if bg: bg.inputs['Strength'].default_value = 0.6
H.aim_light(sun, (-0.5, -0.6, 0.8)) if hasattr(H, 'aim_light') else None
if TAG.startswith('cyc'):
    sc.render.engine = 'CYCLES'; sc.cycles.samples = 16; sc.cycles.device = 'CPU'
sc.render.filepath = os.path.join(OUT, f'edge_{TAG}.png')
bpy.ops.render.render(write_still=True)
# ---- ground truth
height = module_pom.read_image(bpy.data.images[f'{mat.name}_pom_height'], 0)  # rows as stored (bottom first?)
img = bpy.data.images[f'{mat.name}_pom_height']
hp = np.array(img.pixels[:], np.float32).reshape(img.size[1], img.size[0], img.channels)[..., 0]  # row 0 = v 0
me = cube.data
faces = []
uvl = me.uv_layers.active.data
for p in me.polygons:
    li = list(p.loop_indices)[:3]
    P = np.array([me.vertices[me.loops[l].vertex_index].co for l in li])
    UV = np.array([uvl[l].uv for l in li])
    n = np.array(p.normal)
    # uv = UV0 + A @ (p - P0), A 2x3 from two edges (least squares in plane)
    E = np.stack([P[1] - P[0], P[2] - P[0], n])
    dUV = np.stack([UV[1] - UV[0], UV[2] - UV[0], np.zeros(2)])
    A = np.linalg.solve(E, dUV).T
    faces.append((n, P[0], UV[0], A))
def trace_gt(cam_loc, target):
    cam.location = cam_loc
    cam.rotation_euler = (target - cam_loc).to_track_quat('-Z', 'Y').to_euler()
    cam.data.lens = 50
    sc.frame_set(sc.frame_current)
    W, Hh = RES
    frame = [cam.matrix_world @ v for v in cam.data.view_frame(scene=sc)]  # tr, br, bl, tl
    tr, br, bl, tl = [np.array(v) for v in frame]
    o = np.array(cam.matrix_world.translation)
    xs, ys = (np.arange(W) + 0.5) / W, (np.arange(Hh) + 0.5) / Hh
    gx, gy = np.meshgrid(xs, ys)
    pts = tl + (tr - tl) * gx[..., None] + (bl - tl) * gy[..., None]
    d = pts - o; d /= np.linalg.norm(d, axis=-1, keepdims=True)
    d = d.reshape(-1, 3)
    with np.errstate(divide='ignore'):
        t1, t2 = (-1 - o) / d, (1 - o) / d
    tin, tout = np.minimum(t1, t2).max(1), np.maximum(t1, t2).min(1)
    hitbox = tout > tin
    step = DEPTH / 8
    t = tin.copy(); done = ~hitbox; hit = np.zeros(len(d), bool)
    for k in range(3000):
        act = np.where(~done)[0]
        if not len(act): break
        p = o + d[act] * (t[act] + 1e-5)[:, None]
        solid = np.ones(len(act), bool)
        for n, P0, UV0, A in faces:
            df = -(p - P0) @ n  # depth below the face
            near = df < DEPTH
            if near.any():
                q = p[near]
                uv = UV0 + (q - P0) @ A.T
                solid[near] &= df[near] >= (1.0 - hsample(uv)) * DEPTH
        hit[act[solid]] = True; done[act[solid]] = True
        t[act] += step
        out = t[act] > tout[act]
        done[act[out & ~solid]] = True
    p_in = o + d * tin[:, None]
    entry = np.argmin(np.stack([np.abs(-(p_in - P0) @ n) for n, P0, _, _ in faces], 1), 1)
    c_entry = np.zeros(len(d))
    for fi, (n, _, _, _) in enumerate(faces):
        m = hitbox & (entry == fi)
        c_entry[m] = np.maximum(-(d[m] @ n), 0.05)
    t_base = DEPTH / np.maximum(c_entry, 0.05)
    hit_pos = (o + d * t[:, None]).reshape(Hh, W, 3)
    return hit.reshape(Hh, W), hitbox.reshape(Hh, W), hit_pos, ((t - tin) > t_base + 0.1 * DEPTH).reshape(Hh, W)

W, Hh = RES
def hsample(uv):
    uv = uv * 2.0
    x = np.floor((uv[:, 0] % 1.0) * hp.shape[1]).astype(int) % hp.shape[1]
    y = np.floor((uv[:, 1] % 1.0) * hp.shape[0]).astype(int) % hp.shape[0]
    return hp[y, x]

gt, box, _, _ = trace_gt(Vector((3.6, -4.4, 3.4)), Vector((0, 0, 0.1)))
shot = bpy.data.images.load(sc.render.filepath)
alpha = np.array(shot.pixels[:], np.float32).reshape(Hh, W, 4)[::-1, :, 3] > 0.5
wrong, straight = int((alpha ^ gt).sum()), int((box & ~gt).sum())
print(f'EDGE TEST depth {DEPTH * 1000:.0f} mm: outline differs from ground truth on {wrong} px, a straight-edged cube on {straight} px')
assert wrong <= EDGE_KEEP * straight, 'outline not broken as ground truth'

# ---- interior sharp-edge stretch check (front-dominant view where front-facing neighbours need march > t_base)
asym_loc, asym_tgt = Vector((-1.65, -3.25, 1.55)), Vector((0, 0, 0.05))
gt_a, box_a, gt_pos, past_mask = trace_gt(asym_loc, asym_tgt)
sc.render.filepath = os.path.join(OUT, f'edge_{TAG}_interior.png')
bpy.ops.render.render(write_still=True)
shot_a = bpy.data.images.load(sc.render.filepath)
alpha_a = np.array(shot_a.pixels[:], np.float32).reshape(Hh, W, 4)[::-1, :, 3] > 0.5
wrong_a, straight_a = int((alpha_a ^ gt_a).sum()), int((box_a & ~gt_a).sum())
# Render Hit Position + (2,2,2) as linear float EXR (Emission clamps < 0) to verify rays march into neighbour relief
nt = mat.node_tree
mat_out = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeOutputMaterial')
add2 = nt.nodes.new('ShaderNodeVectorMath')
add2.operation = 'ADD'
add2.inputs[1].default_value = (2.0, 2.0, 2.0)
nt.links.new(pom.outputs['Hit Position'], add2.inputs[0])
em = nt.nodes.new('ShaderNodeEmission')
nt.links.new(add2.outputs['Vector'], em.inputs['Color'])
mix_s = nt.nodes.new('ShaderNodeMixShader')
tr_s = nt.nodes.new('ShaderNodeBsdfTransparent')
nt.links.new(pom.outputs['Alpha'], mix_s.inputs['Fac'])
nt.links.new(tr_s.outputs['BSDF'], mix_s.inputs[1])
nt.links.new(em.outputs['Emission'], mix_s.inputs[2])
nt.links.new(mix_s.outputs['Shader'], mat_out.inputs['Surface'])
sc.render.image_settings.file_format = 'OPEN_EXR'
sc.render.image_settings.color_depth = '32'
sc.render.filepath = os.path.join(OUT, f'edge_{TAG}_hitpos.exr')
bpy.ops.render.render(write_still=True)
hp_img = bpy.data.images.load(sc.render.filepath)
hewn_pos = np.array(hp_img.pixels[:], np.float32).reshape(Hh, W, 4)[::-1, :, :3] - 2.0
band = gt_a & alpha_a & past_mask
err = np.linalg.norm(hewn_pos[band] - gt_pos[band], axis=-1) if band.any() else np.zeros(1)
mean_err = float(err.mean())
print(f'EDGE INTERIOR depth {DEPTH * 1000:.0f} mm: outline {wrong_a}/{straight_a} px, past-t_base band ({int(band.sum())} px) 3D hit MAE {mean_err * 1000:.1f} mm ({mean_err / DEPTH:.3f} Depth)')
assert wrong_a <= EDGE_KEEP * straight_a, 'asymmetric outline not broken as ground truth'
assert not band.any() or mean_err <= 0.25 * DEPTH, f'interior sharp-edge stretch: hit MAE {mean_err / DEPTH:.3f} Depth'
print('EDGE TEST DONE')
