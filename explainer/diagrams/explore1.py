"""scratch exploration: build the post, run the port on the limb_level row, print numbers"""
import os, sys, time, json
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'explainer'))
t0 = time.time()
import check_port as cp
import hewn_ray
print('imported', time.time() - t0)
obj, mat, pom, uv_scale, depth = cp.build_post(os.path.join(REPO, 'work/ph/rustic_stone_wall_02'))
print('built', time.time() - t0, uv_scale, depth)
res = (640, 480)
scene, cam = cp.setup_render(res, 8)
loc, target, lens = cp.VIEWS['limb_level']
cp.aim(cam, loc, target, lens)
img = next(n.image for n in pom.node_tree.nodes if n.bl_idname == 'ShaderNodeTexImage' and n.image and n.image.name.endswith('_pom_height'))
w, h = img.size
pix = np.empty(w * h * 4, np.float32)
img.pixels.foreach_get(pix)
height = pix.reshape(h, w, 4)[..., 0].astype(np.float64)
print('height', img.name, (w, h), height.min(), height.max(), 'is_float', img.is_float, img.colorspace_settings.name)
# row rays
origin, dirs = cp.camera_rays(cam, res, 4)
row = 240
print('dirs', dirs.shape)
np.save(os.path.join(HERE, 'cache', 'explore_height.npy'), height.astype(np.float32))
d_row = dirs[row]   # (W, 16, 3)
print('row dirs z range', d_row[..., 2].min(), d_row[..., 2].max())
# monkeypatch camera_rays to the row only
def row_rays(cam_, res_, n_):
    return origin, dirs[row:row + 1]
cp.camera_rays = row_rays
t1 = time.time()
port = cp.port_render(obj, pom, cam, res, 4, height, uv_scale, depth)
plain = cp.port_render(obj, pom, cam, res, 4, height, uv_scale, depth, curvature=False)
print('port row', time.time() - t1)
a = port['alpha'][0]
ap = plain['alpha'][0]
print('crossings hewn', cp.crossings(a), 'plain', cp.crossings(ap))
np.savez(os.path.join(HERE, 'cache', 'explore_row.npz'), alpha=a, plain=ap, origin=origin, d_row=d_row)
# print around the limb
x0 = int(cp.crossings(a)[0])
for i in range(x0 - 60, x0 + 20):
    print(i, round(float(a[i]), 3), round(float(ap[i]), 3))
