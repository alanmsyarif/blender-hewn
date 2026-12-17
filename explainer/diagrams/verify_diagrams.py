"""Checks of the 2D explainer pieces (explainer/diagrams/hf2d + out/) against the port.

    python3 explainer/diagrams/verify_diagrams.py            (numpy + pillow + ffprobe only; no Blender, no browser)

What is asserted (exit code 1 when anything fails) :

  A. the diagram data is the port's data : the outline crossing the pictures are built on (Hewn 342.3889, ordinary 349.0) equals the
     value explainer/check_port.py measured for the same camera ('limb_level', scanline_port_x 342.389, which that script compares to
     Cycles with a 0.05 px assertion) within 0.05 px ; the first slipping pixel is 342 ; ordinary parallax never discards a pixel.
  B. the geometry the pictures draw is exact : for every pixel of the slice row the straight line of sight, cut with the REAL carved
     outline (ring_data.js, the port's own height at the slice), gives the same verdict (hit stone / slips past) as the port's alpha,
     and the smooth skin of the drawing is the mesh's circle (the lines of sight enter and leave it where the port says).
  C. the drawn outline (the real ring smoothed over about 1 mm, [1 4 6 4 1] twice, so that a thick line is not hairy) gives the same
     verdicts for pixels 300..352 as the port, i.e. the smoothing does not change what happens.
  D. the deliverables : PNG sizes, MP4 specs (H.264, yuv420p, 30 fps, CRF read from the x264 settings), and every beats.json entry has
     frame == round(t * fps) and lies inside the video.

  E. the premium look (hf2d/STYLE3.md) : its four style PNGs and the Fix motion test (specs, beats), the traced silhouette really lies on the
     stone / sky boundary of the render, the new scenes take their verdicts from the same data (volley 338..348 = pixels ordinary parallax paints,
     the changed tiles 342..348 = the port's slips, the pixel that turns sky = the hero pixel 345), the caption sample is reproducible from
     caption3.py, and the numbers in STYLE3.md are the ones in the code.

The stylisations that are NOT asserted are listed in the report : the colours, Ray / the eye / the pixel tile (story elements), and the
~1 mm smoothing of the outline line (C shows it changes no verdict).
"""
import base64
import glob
import json
import math
import os
import re
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(HERE, 'hf2d', 'assets', 'data')
OUT = os.path.join(HERE, 'out')
HERO, PX = 345, 10.0
FAILS = []


def load_js(path):
    s = open(path).read()
    return json.loads(s[s.index('export default ') + len('export default '):].strip().rstrip(';'))


def check(name, ok, detail=''):
    print('  [%s] %s%s' % ('ok' if ok else 'FAIL', name, ('  ' + detail) if detail else ''))
    if not ok:
        FAILS.append(name)


row = load_js(os.path.join(DATA, 'row_data.js'))
ring = load_js(os.path.join(DATA, 'ring_data.js'))
R, DEPTH = row['radius_mm'], row['depth_mm']
rr = np.frombuffer(base64.b64decode(ring['r_f32']), dtype='<f4').astype(float)
n, th0, dth = ring['n'], ring['theta0'], ring['dtheta']
L = np.array(row['origin_mm'][:2])
dirs = np.array(row['dirs'])
d2 = dirs[:, :2] / np.hypot(dirs[:, 0], dirs[:, 1])[:, None]
t_in, t_out = np.array(row['t_in']), np.array(row['t_out'])
a_h, a_p = np.array(row['alpha_hewn']), np.array(row['alpha_plain'])
t_port = np.array(row['t_port'])
mesh = np.flatnonzero(t_in >= 0)

# ---- A -------------------------------------------------------------------------------------------------------------------------------
print('A. the data the pictures use is the port\'s data')
cp = json.load(open(os.path.join(REPO, 'explainer', 'check_port_results.json')))
lv = [r for r in cp if r['view'] == 'limb_level'][0]
dx = abs(row['crossing_hewn'] - lv['scanline_port_x'][0])
check('Hewn outline crossing = check_port scanline_port_x (limb_level), within 0.05 px', dx <= 0.05,
      'diagram %.4f   check_port %.3f   Cycles %.3f   |dx| = %.4f px' % (row['crossing_hewn'], lv['scanline_port_x'][0], lv['scanline_cycles_x'][0], dx))
first_miss = int(np.flatnonzero(t_in < 0)[np.flatnonzero(t_in < 0) > HERO][0])
check('ordinary parallax outline crossing = the smooth mesh edge (first pixel off the mesh)', abs(row['crossing_plain'] - first_miss) < 1e-9,
      'crossing_plain %.1f   first pixel off the mesh %d' % (row['crossing_plain'], first_miss))
check('ordinary parallax never discards a mesh pixel (alpha_plain = 1 for all %d)' % len(mesh), bool(np.all(a_p[mesh] == 1)))
slips = [int(p) for p in mesh if a_h[p] == 0]
check('first slipping pixel = %d (the Hewn crossing sits inside it)' % row['first_slip'], slips[0] == row['first_slip'] == int(math.floor(row['crossing_hewn'])),
      'slips %s' % (slips if len(slips) < 12 else slips[:5] + ['...']))
check('the changed pixels run from the first slip to the last mesh pixel (%d..%d = %d pixels)' % (slips[0], mesh.max(), len(slips)),
      slips == list(range(slips[0], int(mesh.max()) + 1)))

# ---- B -------------------------------------------------------------------------------------------------------------------------------
print('B. the straight line of sight cut with the real carved outline gives the port\'s verdicts (every pixel of the row)')


def ring_r(P):
    th = np.mod(np.arctan2(P[:, 1], P[:, 0]) - th0, 2 * np.pi) / dth
    i0 = np.floor(th).astype(int)
    f = th - i0
    return rr[i0 % n] * (1 - f) + rr[(i0 + 1) % n] * f


def exact_hit(p, step=0.01):
    ts = np.arange(t_in[p], t_out[p] + step, step)
    P = L[None, :] + ts[:, None] * d2[p][None, :]
    g = np.hypot(P[:, 0], P[:, 1]) - ring_r(P)       # > 0 above the carved outline (sky), <= 0 in the stone
    idx = np.flatnonzero(g <= 0)
    if idx.size == 0:
        return None
    j = idx[0]
    return ts[0] if j == 0 else ts[j - 1] + step * g[j - 1] / (g[j - 1] - g[j])


# the skin : the lines of sight enter and leave the circle of the mesh where the port says
dd = []
for p in mesh:
    b = L @ d2[p]
    disc = b * b - (L @ L - R * R)
    dd.append(max(abs(-b - math.sqrt(disc) - t_in[p]), abs(-b + math.sqrt(disc) - t_out[p])))
check('the smooth skin is the circle of radius %g mm : entry/exit of every line of sight matches the port\'s t_in/t_out' % R, max(dd) < 2e-3,
      'worst %.5f mm' % max(dd))
ex_hit = {int(p): exact_hit(p) for p in mesh}
agree = [p for p in mesh if (ex_hit[int(p)] is not None) == (a_h[p] == 1)]
check('exact verdict (line vs real outline) = port alpha_hewn for all %d mesh pixels' % len(mesh), len(agree) == len(mesh), '%d/%d agree' % (len(agree), len(mesh)))
ex_slips = [int(p) for p in mesh if ex_hit[int(p)] is None]
check('exact first slipping pixel = %d' % row['first_slip'], ex_slips[0] == row['first_slip'], 'exact slips %s' % ex_slips)
dev = np.array([abs(t_port[p] - ex_hit[int(p)]) for p in mesh if ex_hit[int(p)] is not None and t_port[p] >= 0])
exp = np.array(row['t_stone_exact'])
dd2 = np.array([abs(ex_hit[int(p)] - exp[p]) for p in mesh if ex_hit[int(p)] is not None and exp[p] >= 0])
check('this check\'s exact hit = the exporter\'s t_stone_exact', dd2.max() < 0.05, 'worst %.4f mm' % dd2.max())
print('      port hit vs exact hit along the line : median %.3f mm, p95 %.2f mm, max %.2f mm (%d hits; the port marches 32 steps + 3 refines)' %
      (np.median(dev), np.percentile(dev, 95), dev.max(), len(dev)))

# ---- C -------------------------------------------------------------------------------------------------------------------------------
print('C. the outline as it is drawn (smoothed ~1 mm) gives the same verdicts near the limb')
dpl = d2[HERO]
ex_ = dpl
ey_ = np.array([dpl[1], -dpl[0]])
thetaTop = math.atan2(ey_[1], ey_[0]) % (2 * math.pi)
iTop = int(round((thetaTop - th0) / dth))
half = int(math.ceil((2700 / PX / R) / dth)) + 4
ks = np.arange(-half, half + 1)
idx = (iTop + ks) % n
th = th0 + idx * dth
Px, Py = rr[idx] * np.cos(th), rr[idx] * np.sin(th)
wx = (Px * ex_[0] + Py * ex_[1]) * PX
wy = -((Px * ey_[0] + Py * ey_[1]) - R) * PX
K = np.array([1, 4, 6, 4, 1]) / 16.0
for _ in range(2):
    sx, sy = wx.copy(), wy.copy()
    sx[2:-2] = sum(K[k + 2] * wx[2 + k:len(wx) - 2 + k] for k in range(-2, 3))
    sy[2:-2] = sum(K[k + 2] * wy[2 + k:len(wy) - 2 + k] for k in range(-2, 3))
    wx, wy = sx, sy
A, B = np.stack([wx[:-1], wy[:-1]], 1), np.stack([wx[1:], wy[1:]], 1)


def drawn_hit(p):
    """first crossing of the line of sight (world px) with the drawn outline polyline, None if there is none"""
    S0 = np.array([(L @ ex_ + d2[p] @ ex_ * t_in[p]) * PX, -((L @ ey_ + d2[p] @ ey_ * t_in[p]) - R) * PX])
    S1 = np.array([(L @ ex_ + d2[p] @ ex_ * t_out[p]) * PX, -((L @ ey_ + d2[p] @ ey_ * t_out[p]) - R) * PX])
    v = S1 - S0
    e = B - A
    den = v[0] * e[:, 1] - v[1] * e[:, 0]
    ok = np.abs(den) > 1e-12
    w = A - S0
    tt = np.where(ok, (w[:, 0] * e[:, 1] - w[:, 1] * e[:, 0]) / np.where(ok, den, 1), -1)
    uu = np.where(ok, (w[:, 0] * v[1] - w[:, 1] * v[0]) / np.where(ok, den, 1), -1)
    hit = ok & (tt >= 0) & (tt <= 1) & (uu >= 0) & (uu <= 1)
    return float(tt[hit].min() * np.hypot(*v) / PX) if hit.any() else None     # mm along the line from the entry


near = [int(p) for p in mesh if 300 <= p <= 352]
dh = {p: drawn_hit(p) for p in near}
agree = [p for p in near if (dh[p] is not None) == (a_h[p] == 1)]
check('drawn (smoothed) outline verdict = port alpha_hewn for pixels 300..352 (%d mesh pixels)' % len(near), len(agree) == len(near), '%d/%d agree' % (len(agree), len(near)))
dsl = [p for p in near if dh[p] is None]
check('drawn outline : first slipping pixel = %d, slips %d..%d' % (row['first_slip'], dsl[0], dsl[-1]), dsl[0] == row['first_slip'] and dsl == list(range(dsl[0], dsl[-1] + 1)))
clear = []
for p in (341, 342, 345, 348):
    P0 = L + d2[p] * t_in[p]
    clear.append('p%d %s' % (p, 'hit %.1f mm in' % dh[p] if dh[p] is not None else 'slips'))
print('      ' + ',  '.join(clear))

# ---- D -------------------------------------------------------------------------------------------------------------------------------
print('D. deliverables')
try:
    from PIL import Image
except Exception:
    Image = None
for pat, size in (('style2d_busted.png', (1920, 1080)), ('style2d_the_fix.png', (1920, 1080)), ('style2d_pixel_by_pixel.png', (1920, 1080)),
                  ('style2d_busted_vertical.png', (1080, 1920)), ('style2d_the_fix_vertical.png', (1080, 1920)), ('style2d_pixel_by_pixel_vertical.png', (1080, 1920))):
    f = os.path.join(OUT, pat)
    if not os.path.exists(f):
        check(pat, False, 'missing')
    elif Image is not None:
        im = Image.open(f)
        check('%s is %dx%d' % (pat, *size), im.size == size, str(im.size))


def probe(f):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_entries',
                        'stream=codec_name,pix_fmt,width,height,r_frame_rate,nb_read_frames,duration', '-of', 'json', f], capture_output=True, text=True)
    return json.loads(r.stdout)['streams'][0]


def crf_of(f):
    with open(f, 'rb') as fh:
        blob = fh.read(2_000_000)
    m = re.search(rb'crf=([0-9.]+)', blob)
    return float(m.group(1)) if m else None


for mp4 in sorted(glob.glob(os.path.join(OUT, '*2d*.mp4'))):
    s = probe(mp4)
    name = os.path.basename(mp4)
    num, den = map(int, s['r_frame_rate'].split('/'))
    fps = num / den
    crf = crf_of(mp4)
    check('%s : h264 yuv420p %sx%s @ %g fps, %s frames, CRF %s' % (name, s['width'], s['height'], fps, s['nb_read_frames'], crf),
          s['codec_name'] == 'h264' and s['pix_fmt'] == 'yuv420p' and fps == 30 and crf is not None and crf <= 16
          and int(s['nb_read_frames']) == round(float(s['duration']) * 30))
    bj = mp4[:-4] + '.beats.json'
    if os.path.exists(bj):
        b = json.load(open(bj))
        # frame = round(t * fps) with halves rounding UP (JavaScript Math.round, what make_beats.mjs uses); Python's round() would send
        # 16.5 to 16 (banker's rounding), which is not what the page does, so the check uses floor(x + 0.5).  The superseded motion test
        # (older file, ties went the other way) is only required to be the nearest frame (a tie is half a frame, 17 ms, either way).
        strict = name.startswith('hero2d_')
        def on_frame(x):
            f = x['t'] * b['fps']
            return x['frame'] == int(math.floor(f + 0.5 + 1e-9)) if strict else abs(x['frame'] - f) <= 0.5 + 1e-6
        bad = [x for x in b['beats'] if not on_frame(x) or not 0 <= x['frame'] < int(s['nb_read_frames'])]
        kinds = sorted({x['kind'] for x in b['beats']})
        check('%s : %d beats, frame = round(t * fps) and inside the video' % (os.path.basename(bj), len(b['beats'])), not bad and b['frames'] == int(s['nb_read_frames']), 'kinds %s' % kinds)
    else:
        check('%s has a beats.json' % name, False, 'missing ' + os.path.basename(bj))

# the six hero animations : expected files come from the one config (hf2d/assets/beats.js), so a page, a render and a check cannot disagree
cfg = {}
for m in re.finditer(r"(\w+):\s*\{ id: '([^']+)',\s*W: (\d+), H: (\d+), duration: ([0-9.]+)", open(os.path.join(HERE, 'hf2d', 'assets', 'beats.js')).read()):
    cfg[m.group(1)] = (int(m.group(3)), int(m.group(4)), float(m.group(5)))
check('beats.js lists the six animations', len(cfg) == 6, ', '.join(cfg))
for key, (W_, H_, dur) in cfg.items():
    name = 'hero2d_%s' % key
    page = open(os.path.join(HERE, 'hf2d', key + '.html')).read()
    pd = set(re.findall(r'data-duration="([0-9.]+)"', page))
    check('%s.html : data-duration %s = %g s, %dx%d (the config of beats.js)' % (key, sorted(pd), dur, W_, H_),
          pd == {str(dur)} and ('data-width="%d" data-height="%d"' % (W_, H_)) in page)
    f = os.path.join(OUT, name + '.mp4')
    if not os.path.exists(f):
        check(name + '.mp4 exists', False, 'missing')
        continue
    s_ = probe(f)
    check('%s.mp4 is %dx%d and %g s = %d frames' % (name, W_, H_, dur, round(dur * 30)),
          (int(s_['width']), int(s_['height'])) == (W_, H_) and int(s_['nb_read_frames']) == round(dur * 30), '%sx%s, %s frames' % (s_['width'], s_['height'], s_['nb_read_frames']))
    bj = os.path.join(OUT, name + '.beats.json')
    if not os.path.exists(bj):
        continue
    b = json.load(open(bj))
    pxs = sorted({x['pixel'] for x in b['beats'] if x['kind'] == 'pixel' and 'pixel' in x})
    kinds = {k: sum(1 for x in b['beats'] if x['kind'] == k) for k in ('word', 'tap', 'pixel', 'whoosh', 'sparkle')}
    check('%s : beats by kind %s' % (name, kinds), kinds['word'] > 0 and kinds['tap'] + kinds['pixel'] > 0 and kinds['whoosh'] > 0)
    if key.startswith('pixels'):
        check('%s : the pixels that pop to sky are exactly the %d the port changes (%d..%d)' % (name, len(slips), slips[0], slips[-1]), pxs == slips, 'beats %s' % pxs)
    elif key.startswith('busted'):
        check('%s : every volley pixel (%d..%d) is a mesh pixel that ordinary parallax stops and paints (alpha_plain = 1)' % (name, pxs[0], pxs[-1]),
              bool(pxs) and all(p in set(mesh) and a_p[p] == 1 for p in pxs) and 345 in pxs, 'beats %s' % pxs)
    else:
        check('%s : the pixel that turns sky (%d) is one of the port\'s slipping pixels' % (name, HERO), pxs == [HERO] and HERO in slips, 'beats %s' % pxs)


# ---- E -------------------------------------------------------------------------------------------------------------------------------
print('E. the premium look (hf2d/STYLE3.md)')
P3 = os.path.join(HERE, 'hf2d', 'assets', 'p3')
for pat in ('style3_busted.png', 'style3_fix.png', 'style3_pixels.png', 'style3_caption.png'):
    f = os.path.join(OUT, pat)
    if not os.path.exists(f):
        check(pat, False, 'missing')
    elif Image is not None:
        im = Image.open(f)
        check('%s is 1920x1080 RGB' % pat, im.size == (1920, 1080) and im.mode == 'RGB', '%s %s' % (im.size, im.mode))

mp = os.path.join(OUT, 'motion3_fix.mp4')
nfr = None
if not os.path.exists(mp):
    check('motion3_fix.mp4', False, 'missing')
else:
    s_ = probe(mp)
    num, den = map(int, s_['r_frame_rate'].split('/'))
    fps_, dur_, crf_ = num / den, float(s_['duration']), crf_of(mp)
    nfr = int(s_['nb_read_frames'])
    check('motion3_fix.mp4 : h264 yuv420p %sx%s @ %g fps, %d frames = %.2f s (a 6..8 s motion test), CRF %s' % (s_['width'], s_['height'], fps_, nfr, dur_, crf_),
          s_['codec_name'] == 'h264' and s_['pix_fmt'] == 'yuv420p' and (int(s_['width']), int(s_['height'])) == (1920, 1080) and fps_ == 30
          and crf_ is not None and crf_ <= 16 and nfr == round(dur_ * 30) and 6 <= dur_ <= 8.0001)
    pdur = set(re.findall(r'data-duration="([0-9.]+)"', open(os.path.join(HERE, 'hf2d', 'fix3.html')).read()))
    check('fix3.html : data-duration %s = the video (%g s)' % (sorted(pdur), dur_), pdur == {'%g' % dur_})
    bj = os.path.join(OUT, 'motion3_fix.beats.json')
    if not os.path.exists(bj):
        check('motion3_fix.beats.json', False, 'missing (node hf2d/make_beats3.mjs)')
    else:
        b = json.load(open(bj))
        bad = [x for x in b['beats'] if x['frame'] != int(math.floor(x['t'] * b['fps'] + 0.5 + 1e-9)) or not 0 <= x['frame'] < nfr]
        kinds = sorted({x['kind'] for x in b['beats']})
        check('motion3_fix.beats.json : %d beats, frame = round(t * fps) and inside the video' % len(b['beats']), not bad and b['frames'] == nfr, 'kinds %s' % kinds)
        pxs = sorted({x['pixel'] for x in b['beats'] if x['kind'] == 'pixel'})
        check('motion3_fix.beats.json : the pixel that turns sky is %s = the hero pixel %d, one of the port\'s slipping pixels' % (pxs, HERO), pxs == [HERO] and HERO in slips)
        flip = [x for x in b['beats'] if x['kind'] == 'pixel'][0]['t']
        check('the payoff (pixel turns sky, %.2f s) is not the last frame : the label is held %.2f s, at least 1.2 s' % (flip, dur_ - flip), dur_ - flip >= 1.2)

# the new scenes stand on the same data as the old ones
w3 = open(os.path.join(P3, 'world3.js')).read()
s3 = open(os.path.join(P3, 'scenes3.js')).read()
check('world3.js : the line of sight and its crossings come from the port\'s hero line (geo.js), they are not typed in',
      "from '../geo.js'" in w3 and re.search(r'LINE_Y\s*=\s*hero\.in\[1\]', w3) is not None and re.search(r'X_IN\s*=\s*hero\.in\[0\],\s*X_OUT\s*=\s*hero\.out\[0\]', w3) is not None)
m = re.search(r'for \(let p = (\d+), i = 0; p <= (\d+); p\+\+, i\+\+\)', s3)
vol = list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else []
check('Busted (premium) : the volley %s ends at pix(p).in, and every volley pixel is a mesh pixel that ordinary parallax stops and paints (alpha_plain = 1), the hero pixel among them' % ('%d..%d' % (vol[0], vol[-1]) if vol else '?'),
      bool(vol) and 'b: q.in' in s3 and all(p in set(mesh) and a_p[p] == 1 for p in vol) and HERO in vol)
m = re.search(r'changed = p >= (\d+) && p <= (\d+)', s3)
chg = list(range(int(m.group(1)), int(m.group(2)) + 1)) if m else []
check('Pixels (premium) : the changed tiles %s are exactly the pixels the port changes (%d..%d), colours from col_plain / col_hewn' % ('%d..%d' % (chg[0], chg[-1]) if chg else '?', slips[0], slips[-1]),
      chg == slips and 'colPlain' in s3 and 'colHewn' in s3 and 'q.hewnHit' in s3 and 'q.plainHit' in s3)

ed = load_js(os.path.join(P3, 'edge_hewn.js'))
if Image is not None:
    still = Image.open(os.path.join(REPO, ed['src'])).convert('RGB')
    rgb = np.asarray(still).astype(float)
    vbr = rgb[..., 2] - rgb[..., 0]                   # B - R : the sky mask of make_edge.py (> 18 = sky)
    onedge = sum(1 for k, x in enumerate(ed['x']) if vbr[ed['y0'] + k * ed['step'], int(math.floor(x)) - 3] <= 18 < vbr[ed['y0'] + k * ed['step'], int(math.floor(x)) + 4])
    check('edge_hewn.js : the %d traced points of the opening lie on the stone / sky boundary of the real render (stone 3 px inside, sky 4 px outside)' % len(ed['x']),
          still.size == (ed['w'], ed['h']) and onedge == len(ed['x']), '%d/%d' % (onedge, len(ed['x'])))

# the caption sample is reproducible from caption3.py, and STYLE3.md quotes the numbers of the code
import importlib.util
import tempfile
sys.dont_write_bytecode = True                  # do not leave a __pycache__ next to caption3.py
spec = importlib.util.spec_from_file_location('caption3', os.path.join(HERE, 'hf2d', 'caption3.py'))
c3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c3)
if Image is not None and os.path.exists(os.path.join(OUT, 'style3_caption.png')):
    with tempfile.TemporaryDirectory() as td:
        c3.sample(os.path.join(REPO, 'explainer', 'stills', 'hero_post_hewn.jpg'), os.path.join(td, 'c.png'))
        a_ = np.asarray(Image.open(os.path.join(td, 'c.png')).convert('RGB')).astype(int)
    b_ = np.asarray(Image.open(os.path.join(OUT, 'style3_caption.png')).convert('RGB')).astype(int)
    check('style3_caption.png is exactly what caption3.py renders (max pixel difference %d)' % np.abs(a_ - b_).max(), a_.shape == b_.shape and np.abs(a_ - b_).max() == 0)
md = open(os.path.join(HERE, 'hf2d', 'STYLE3.md')).read().replace('\u2212', '-')
look = open(os.path.join(P3, 'look.js')).read()
Kblock = re.search(r'export const K = \{(.*?)\};', look, re.S).group(1)
hexes = sorted(set(re.findall(r"#[0-9a-fA-F]{6}", Kblock)))
miss = [h for h in hexes if h.lower() not in md.lower()]
check('STYLE3.md lists every colour of the palette in look.js (%d)' % len(hexes), not miss, 'missing %s' % miss if miss else '')
need = ['%g px' % c3.SIZE, 'baseline y = %d' % c3.BASELINE, '%g em' % c3.TRACKING, '%d ms' % round(c3.T_IN * 1000), '%d ms' % round(c3.STAGGER * 1000), '%g px' % c3.SLIDE_IN,
       '%d ms' % round(c3.T_OUT * 1000), '%g px' % c3.SLIDE_OUT, '%d %%' % round(c3.SCRIM[0] * 100), '%.2f' % c3.SCRIM[1], 'BricolageGrotesque-Bold.ttf']
need += ['%d px' % int(re.search(r'size = (\d+), t0, t1', look).group(1)), '%d ms' % round(float(re.search(r'stagger = ([0-9.]+)', look).group(1)) * 1000), '%d px' % int(re.search(r'LABEL_PX = (\d+)', look).group(1))]
miss = [n for n in need if n not in md]
check('STYLE3.md quotes the numbers of caption3.py (size, tracking, baseline, timings, scrim) and look.js (headline, label size)', not miss, 'missing %s' % miss if miss else '')

print('\n%s' % ('ALL CHECKS PASSED' if not FAILS else 'FAILED : ' + '; '.join(FAILS)))
sys.exit(1 if FAILS else 0)
