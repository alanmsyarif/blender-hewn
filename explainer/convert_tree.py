"""One-off : Poly Haven tree glTFs hold 3 variants of 0.5-7 M polys each (7 GB RAM to import). Import once, keep ONE variant,
move its origin to the trunk foot (z = 0 at the root, x/y at the trunk axis), save it as work/models/_cache/<id>_<v>.blend,
so scenes can append it in a few seconds.   python explainer/convert_tree.py pine_tree_01 b c
"""
import os, sys
import bpy, numpy as np
from mathutils import Vector, Matrix

M = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'work', 'models')
args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:]
id_, variants = args[0], args[1:]
for v in variants:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    d = os.path.join(M, id_)
    f = [x for x in os.listdir(d) if x.endswith('.gltf')][0]
    bpy.ops.import_scene.gltf(filepath=os.path.join(d, f))
    keep = None
    for o in list(bpy.data.objects):
        if o.type == 'MESH' and f'_{v}_LOD0' in o.name:
            keep = o
    for o in list(bpy.data.objects):
        if o is not keep:
            bpy.data.objects.remove(o)
    o = keep
    bpy.context.view_layer.update()
    o.parent = None
    o.data.transform(o.matrix_world)
    o.matrix_world = Matrix.Identity(4)
    co = np.empty(len(o.data.vertices) * 3)
    o.data.vertices.foreach_get('co', co)
    co = co.reshape(-1, 3)
    zmin = co[:, 2].min()
    foot = co[co[:, 2] < zmin + 0.5][:, :2].mean(0)
    o.data.transform(Matrix.Translation(Vector((-foot[0], -foot[1], -zmin))))
    # trunk radius at 1.3 m, for the placement code
    co2 = co - np.array([foot[0], foot[1], zmin])
    sl = co2[(co2[:, 2] > 1.2) & (co2[:, 2] < 1.4)]
    r = np.hypot(sl[:, 0], sl[:, 1])
    o['trunk_r'] = float(np.percentile(r[r < 1.0], 60)) if (r < 1.0).any() else 0.3
    o['height'] = float(co2[:, 2].max())
    o.name = f'{id_}_{v}'
    os.makedirs(os.path.join(M, '_cache'), exist_ok=True)
    out = os.path.join(M, '_cache', f'{id_}_{v}.blend')
    bpy.data.libraries.write(out, {o}, path_remap='ABSOLUTE')
    print('saved', out, len(o.data.polygons), 'polys', 'trunk_r', o['trunk_r'], 'height', o['height'], flush=True)
