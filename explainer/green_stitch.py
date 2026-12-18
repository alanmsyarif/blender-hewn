"""Stitch two border-rendered halves (memory workaround for the 1080p edge shot) with a linear blend over the overlap.
python explainer/green_stitch.py L.exr R.exr OUT.exr x_left_of_R_in_full_frame (default 864 = 0.45 * 1920)"""
import sys
import numpy as np
import OpenImageIO as oiio

def rd(p):
    i = oiio.ImageInput.open(p); s = i.spec(); a = i.read_image('float'); i.close()
    return np.asarray(a).reshape(s.height, s.width, s.nchannels)

L, R = rd(sys.argv[1]), rd(sys.argv[2])
x0 = int(sys.argv[4]) if len(sys.argv) > 4 else 864
H, W = L.shape[0], x0 + R.shape[1]
out = np.zeros((H, W, L.shape[2]), np.float32)
ov = L.shape[1] - x0
w = np.linspace(0, 1, ov)[None, :, None]
out[:, :x0] = L[:, :x0]
out[:, x0:x0 + ov] = L[:, x0:] * (1 - w) + R[:, :ov] * w
out[:, x0 + ov:] = R[:, ov:]
o = oiio.ImageOutput.create(sys.argv[3]); sp = oiio.ImageSpec(W, H, out.shape[2], 'float'); o.open(sys.argv[3], sp); o.write_image(out); o.close()
print('stitched', out.shape, 'overlap', ov)
