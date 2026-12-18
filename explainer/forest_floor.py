"""Forest floor v2 for the tree concept (scene_tree.py --floor v2).

v1 read as sand in the wide shot: forrest_ground_03 is a fine, even tan needle carpet, brightened (gamma 1.7, value 1.5)
and with nothing standing on it. v2:
  * the litter is Poly Haven forest_leaves_04 (needles, leaves, twigs, darker humus) with forrest_ground_03 only in patches,
    graded darker and kept saturated,
  * the broad relief is real mesh geometry from one numpy height field (height()), so scattered objects sit on it,
  * real 3D debris from Poly Haven's pine_forest collection, instanced: pine roots at the trunk foot, a fallen dead
    trunk, dry branches, ferns, grass tufts, moss patches, mossy rocks and small pine saplings.
Assets (CC0, glTF 2k) live in work/models/<id>/, textures in work/ph/.
"""
import math
import os

import bpy
import numpy as np
from mathutils import Vector

WORK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work')
MODELS = os.path.join(WORK, 'models')
PH = os.path.join(WORK, 'ph')

GROUND_CENTER = (0.0, 20.0)
GROUND_SIZE = 120.0
GROUND_SUBDIV = 480


# ------------------------------------------------------------------------
#    Relief : one height field for the mesh and for the scatter
# ------------------------------------------------------------------------

_rng = np.random.default_rng(11)
_WAVES = []
for lam, amp, n in ((9.0, 0.10, 4), (3.6, 0.03, 5)):  # no sub-2 m waves : they read as sand ripples
    for _ in range(n):
        a = _rng.uniform(0, math.pi)
        k = 2 * math.pi / (lam * _rng.uniform(0.75, 1.3))
        _WAVES.append((k * math.cos(a), k * math.sin(a), _rng.uniform(0, 2 * math.pi), amp / math.sqrt(n)))


def height(x, y, trunk_xy=(0.0, 0.0)):
    x, y = np.asarray(x, np.float64), np.asarray(y, np.float64)
    h = np.zeros(np.broadcast(x, y).shape)
    for kx, ky, ph, a in _WAVES:
        h += a * np.sin(kx * x + ky * y + ph)
    # the ground swells a little round the trunk foot (roots and litter piled against it)
    r = np.hypot(x - trunk_xy[0], y - trunk_xy[1])
    h += 0.07 * np.exp(-(r / 1.1) ** 2)
    return h


def make_ground_mesh():
    n = GROUND_SUBDIV + 1
    xs = GROUND_CENTER[0] + np.linspace(-GROUND_SIZE / 2, GROUND_SIZE / 2, n)
    ys = GROUND_CENTER[1] + np.linspace(-GROUND_SIZE / 2, GROUND_SIZE / 2, n)
    X, Y = np.meshgrid(xs, ys)
    Z = height(X, Y)
    verts = np.c_[X.ravel(), Y.ravel(), Z.ravel()]
    i = np.arange(n * n).reshape(n, n)
    quads = np.stack([i[:-1, :-1], i[:-1, 1:], i[1:, 1:], i[1:, :-1]], -1).reshape(-1, 4)
    me = bpy.data.meshes.new('ground_v2')
    me.vertices.add(len(verts))
    me.vertices.foreach_set('co', verts.astype(np.float32).ravel())
    me.loops.add(quads.size)
    me.loops.foreach_set('vertex_index', quads.astype(np.int32).ravel())
    me.polygons.add(len(quads))
    me.polygons.foreach_set('loop_start', (np.arange(len(quads)) * 4).astype(np.int32))
    me.polygons.foreach_set('loop_total', np.full(len(quads), 4, np.int32))
    me.update()
    me.validate()
    me.polygons.foreach_set('use_smooth', np.ones(len(quads), bool))
    o = bpy.data.objects.new('ground', me)
    bpy.context.scene.collection.objects.link(o)
    return o


# ------------------------------------------------------------------------
#    Material
# ------------------------------------------------------------------------

def ground_material(sp):
    mat = bpy.data.materials.new('forest_floor_v2')
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    G = sp.Graph(nt)

    def tex(name, scale_px=2048):
        d = os.path.join(PH, name)
        c = bpy.data.images.load(os.path.join(d, f'{name}_diff_4k.jpg'))
        h = sp.load_data(os.path.join(d, f'{name}_disp_4k.png'))
        h.scale(scale_px, scale_px)
        r = sp.load_data(os.path.join(d, f'{name}_rough_4k.jpg'))
        r.scale(scale_px, scale_px)
        return c, h, r

    lc, lh, lr = tex('forest_leaves_04')
    nc, nh, nr = tex('forrest_ground_03')
    P = G.node('ShaderNodeTexCoord').outputs['Object']
    # two scales / offsets of each texture, blended by noise, so no tile repeats in the wide shot
    la, lb = G.mapping(P, 1 / 2.0), G.mapping(P, 1 / 2.7, 0.9, (0.37, 0.21, 0.0))
    na = G.mapping(P, 1 / 2.0, 0.4, (0.11, 0.53, 0.0))
    w = G.smooth(G.noise(P, 0.3, 1.0), 0.40, 0.60)
    lcol = G.mix(w, G.image(lc, la), G.image(lc, lb), color=True)
    lhg = G.mix(w, G.image(lh, la, cubic=True), G.image(lh, lb, cubic=True))
    lrg = G.mix(w, G.split(G.image(lr, la))[0], G.split(G.image(lr, lb))[0])
    # needle patches (the old carpet) in drifts, ~30 % of the area
    nw = G.smooth(G.noise(P, 0.22, 3.0, 0.55, offset=(5.5, 1.7, 0.0)), 0.56, 0.68)
    col = G.mix(nw, lcol, G.image(nc, na), color=True)
    hgt = G.mix(nw, lhg, G.image(nh, na, cubic=True))
    rgh = G.mix(nw, lrg, G.split(G.image(nr, na))[0])
    # grade : a touch darker and more saturated than the scan (dawn, damp), humus-dark patches, moss green in hollows
    hs = G.node('ShaderNodeHueSaturation')
    hs.inputs['Saturation'].default_value = 0.9
    hs.inputs['Value'].default_value = 0.55
    G.feed(hs, 'Color', col)
    col = hs.outputs['Color']
    dark = G.smooth(G.noise(P, 0.5, 3.0, 0.55), 0.35, 0.65, 1.0, 0.45)
    col = G.vmath('SCALE', col, None, scale=dark)
    moss_w = G.smooth(G.noise(P, 0.35, 2.0, 0.5, offset=(3.3, 9.1, 0.0)), 0.58, 0.70)
    moss_col = G.vmath('MULTIPLY', col, (0.45, 0.62, 0.22))
    col = G.mix(G.math('MULTIPLY', moss_w, 0.7), col, moss_col, color=True)
    ao = G.node('ShaderNodeAmbientOcclusion', samples=8, only_local=False)
    ao.inputs['Distance'].default_value = 0.5
    G.feed(ao, 'Color', col)
    col = ao.outputs['Color']
    # micro relief only (the broad relief is in the mesh) : litter thickness, true displacement near the camera
    disp = G.node('ShaderNodeDisplacement', space='OBJECT')
    disp.inputs['Midlevel'].default_value = 0.5
    disp.inputs['Scale'].default_value = 0.05
    G.feed(disp, 'Height', hgt)
    bump = G.node('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 1.0
    bump.inputs['Distance'].default_value = 0.02
    G.feed(bump, 'Height', hgt)
    bsdf = G.node('ShaderNodeBsdfPrincipled')
    G.feed(bsdf, 'Base Color', col)
    G.feed(bsdf, 'Roughness', G.math('ADD', G.math('MULTIPLY', rgh, 0.8), 0.15, clamp=True))
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    out = G.node('ShaderNodeOutputMaterial')
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    nt.links.new(disp.outputs['Displacement'], out.inputs['Displacement'])
    mat.displacement_method = 'DISPLACEMENT'
    return mat


def make_ground(sp):
    g = make_ground_mesh()
    mod = g.modifiers.new('adaptive', 'SUBSURF')
    mod.subdivision_type = 'SIMPLE'
    mod.use_adaptive_subdivision = True
    mod.adaptive_pixel_size = 1.0
    bpy.context.scene.cycles.dicing_rate = 2.0
    bpy.context.scene.cycles.max_subdivisions = 10
    g.data.materials.append(ground_material(sp))
    return g


# ------------------------------------------------------------------------
#    Scatter (Poly Haven pine_forest collection, instanced)
# ------------------------------------------------------------------------

def load_asset(id_):
    """import a glTF into its own hidden collections : one collection per mesh variant, origin at its base centre."""
    d = os.path.join(MODELS, id_)
    f = [x for x in os.listdir(d) if x.endswith('.gltf')][0]
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(d, f))
    new = [o for o in bpy.data.objects if o not in before]
    variants = []
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
    for o in new:
        if o.type != 'MESH':
            continue
        o.matrix_world = o.matrix_world.copy()  # bake parent transforms
        o.parent = None
        bpy.context.view_layer.update()
        o.data.transform(o.matrix_world)
        o.matrix_world = o.matrix_world.Identity(4)
        co = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get('co', co)
        co = co.reshape(-1, 3)
        lo, hi = co.min(0), co.max(0)
        shift = Vector((-(lo[0] + hi[0]) / 2, -(lo[1] + hi[1]) / 2, -lo[2]))
        o.data.transform(__import__('mathutils').Matrix.Translation(shift))
        col = bpy.data.collections.new(f'{id_}:{o.name}')
        col.objects.link(o)
        variants.append((col, hi - lo))
    for o in new:  # glTF empties / parents
        if o.type != 'MESH':
            bpy.data.objects.remove(o)
    return variants


def instance(col, x, y, z, yaw, s, tilt=(0.0, 0.0), name='inst'):
    e = bpy.data.objects.new(name, None)
    e.instance_type = 'COLLECTION'
    e.instance_collection = col
    e.location = (x, y, z)
    e.rotation_euler = (tilt[0], tilt[1], yaw)
    e.scale = (s, s, s)
    bpy.context.scene.collection.objects.link(e)
    return e


def _clusters(rng, n, rmin, rmax, cam_xy, view_dir, spread):
    """cluster centres in the camera's view cone (cos half-angle 0.55), between rmin and rmax from the camera"""
    out = []
    while len(out) < n:
        r = rng.uniform(rmin, rmax)
        a = math.atan2(view_dir[1], view_dir[0]) + rng.uniform(-spread, spread)
        out.append((cam_xy[0] + r * math.cos(a), cam_xy[1] + r * math.sin(a)))
    return out


def scatter(cam_xy, target_xy, rng, avoid):
    """avoid : list of (x, y, radius) kept clear (the hero trunk foot, background trunks)."""
    vd = np.array(target_xy) - np.array(cam_xy)
    vd = vd / np.linalg.norm(vd)

    def free(x, y, extra=0.0):
        for ax, ay, ar in avoid:
            if math.hypot(x - ax, y - ay) < ar + extra:
                return False
        return True

    def ground_z(x, y, sink=0.0):
        return float(height(x, y)) - sink

    placed = {}
    roots = load_asset('pine_roots')
    # roots : radiate from the hero trunk foot ; the asset's long axis is x
    tx, ty, tr = avoid[0]
    for k, a in enumerate((0.35, 2.6, 4.4)):
        col, dims = roots[k % len(roots)]
        x, y = tx + math.cos(a) * (dims[0] / 2 + 0.12), ty + math.sin(a) * (dims[0] / 2 + 0.12)
        instance(col, x, y, ground_z(x, y, 0.06), a, 1.0, name=f'roots_{k}')
    placed['roots'] = 3

    trunk = load_asset('dead_tree_trunk')
    for k, (x, y, yaw) in enumerate(((-2.4, 1.6, 0.5), (3.6, 7.5, 2.2))):
        instance(trunk[0][0], x, y, ground_z(x, y, 0.08), yaw, 1.0 if k == 0 else 1.25, name=f'deadtrunk_{k}')
    avoid = avoid + [(-2.4, 1.6, 1.6), (3.6, 7.5, 2.0)]
    placed['dead_trunk'] = 2

    def scatter_asset(id_, n_clusters, per, rmin, rmax, spread, jitter, smin, smax, sink=0.01, extra=0.0, tilt=0.0,
                      near_ok=True):
        vars_ = load_asset(id_)
        n = 0
        for cx, cy in _clusters(rng, n_clusters, rmin, rmax, cam_xy, vd, spread):
            for _ in range(per):
                x, y = cx + rng.normal(0, jitter), cy + rng.normal(0, jitter)
                if not free(x, y, extra):
                    continue
                # keep the lane between camera and hero trunk foot low (nothing tall blocks the foot)
                if not near_ok:
                    t = np.dot(np.array((x, y)) - cam_xy, vd)
                    d_ = np.array((x, y)) - cam_xy
                    off = abs(vd[0] * d_[1] - vd[1] * d_[0])
                    if 0 < t < math.hypot(*(np.array(target_xy) - cam_xy)) + 0.5 and off < 1.0:
                        continue
                col, _ = vars_[rng.integers(len(vars_))]
                instance(col, x, y, ground_z(x, y, sink), rng.uniform(0, 2 * math.pi), rng.uniform(smin, smax),
                         (rng.normal(0, tilt), rng.normal(0, tilt)), name=id_)
                n += 1
        placed[id_] = n

    scatter_asset('dry_branches_medium_01', 30, 2, 1.0, 26, 0.75, 1.2, 0.6, 1.2, sink=0.02, tilt=0.04)
    scatter_asset('fern_02', 12, 3, 3.5, 24, 0.7, 0.9, 0.7, 1.2, extra=0.2, near_ok=False)
    scatter_asset('grass_medium_01', 22, 26, 1.2, 22, 0.75, 0.8, 0.8, 1.6, tilt=0.06, near_ok=False)
    scatter_asset('rock_moss_set_01', 4, 1, 6.0, 18, 0.6, 0.5, 0.18, 0.32, sink=0.12, extra=0.8)
    scatter_asset('pine_sapling_small', 2, 1, 12.0, 24, 0.65, 0.5, 0.8, 1.3, extra=0.6, near_ok=False)
    # moss hugging the hero trunk foot
    mvars = [c for c, _ in load_asset('moss_01')]
    for _ in range(1500):
        a, r = rng.uniform(0, 2 * math.pi), tr - 0.1 + abs(rng.normal(0, 0.22))
        x, y = tx + r * math.cos(a), ty + r * math.sin(a)
        instance(mvars[rng.integers(len(mvars))], x, y, ground_z(x, y, 0.004), rng.uniform(0, 6.28), rng.uniform(0.9, 1.6),
                 name='moss_foot')
    placed['moss_foot'] = 1500
    return placed


def build(sp, cam_xy, target_xy, avoid, seed=7):
    g = make_ground(sp)
    placed = scatter(np.array(cam_xy, float), np.array(target_xy, float), np.random.default_rng(seed), avoid)
    return g, placed
