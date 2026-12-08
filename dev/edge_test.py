"""Sharp edges (module_pom.bake_edges): a Hewn cube's outline against ground truth, the intersection of its six
inward-carved slabs ray-marched in numpy from the same camera and height map.

    BLENDER_USER_SCRIPTS=<temp dir with an addons folder> blender -b --factory-startup --python dev/edge_test.py -- SET_DIR OUT_DIR [DISPLACEMENT_SCALE] [cycles]

Fails if the outline differs from ground truth by more than EDGE_KEEP of what a straight-edged cube gets wrong."""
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
def hsample(uv):
    uv = uv * 2.0
    x = np.floor((uv[:, 0] % 1.0) * hp.shape[1]).astype(int) % hp.shape[1]
    y = np.floor((uv[:, 1] % 1.0) * hp.shape[0]).astype(int) % hp.shape[0]
    return hp[y, x]
for k in range(3000):
    act = np.where(~done)[0]
    if not len(act): break
    p = o + d[act] * (t[act] + 1e-5)[:, None]
    solid = np.ones(len(act), bool); deep = np.ones(len(act), bool)
    for n, P0, UV0, A in faces:
        df = -(p - P0) @ n  # depth below the face
        near = df < DEPTH
        deep &= ~near
        if near.any():
            q = p[near]
            uv = UV0 + (q - P0) @ A.T
            solid[near] &= df[near] >= (1.0 - hsample(uv)) * DEPTH
    hit[act[solid]] = True; done[act[solid]] = True
    t[act] += step
    out = t[act] > tout[act]
    done[act[out & ~solid]] = True
gt = hit.reshape(Hh, W)
box = hitbox.reshape(Hh, W)
shot = bpy.data.images.load(sc.render.filepath)
alpha = np.array(shot.pixels[:], np.float32).reshape(Hh, W, 4)[::-1, :, 3] > 0.5
wrong, straight = int((alpha ^ gt).sum()), int((box & ~gt).sum())
print(f'EDGE TEST depth {DEPTH * 1000:.0f} mm: outline differs from ground truth on {wrong} px, a straight-edged cube on {straight} px')
assert wrong <= EDGE_KEEP * straight, 'outline not broken as ground truth'
print('EDGE TEST DONE')
