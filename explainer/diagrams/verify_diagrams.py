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

  F. the final clips of the cut in the premium look (hero3_*.mp4, exact rough-cut slot lengths) : specs and frame counts, page durations, beats.json, the
     voice-over sync cues the beats must hit (first line stops at 2.9 s, "Every line stops on stone" at 6.6 s, "Slips past" at 3.87 s, the pixel turns sky at
     5.79 s, the row fill ends by about 3.3 s and the last frame carries no headline), the port's data behind every pixel the clips show, and for the
     vertical versions the safe zones (headlines inside y 380..900, nothing in the top 18 % / bottom 25 %).

  G. the vertical cuts (hero3_busted_vertical.mp4, hero3_fix_vertical.mp4 : 1080x1920, the same slots as the landscape clips) : specs and frame counts, beats.json,
     the same story at the same times as the landscape clips (the same headline, pixel and hit cues, so one voice-over serves both), the safe zones measured on what the
     pages really draw (out/*.layout.json : headlines inside y 380..900, no text in the top 18 % or the bottom 25 %, every text inside the columns TikTok, Instagram Reels
     and YouTube Shorts leave clear), and the stills the openings are cut from (the vertical Hewn still is the repository's, the plain one is its documented crop).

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

# ---- F -------------------------------------------------------------------------------------------------------------------------------
print('F. the final clips of the cut, premium look (hero3_*.mp4, the exact rough-cut slot lengths)')
SYNC = {}          # name -> list of (what, t measured, t wanted, tolerance)


def final_clip(name, page, W_, H_, slot):
    """specs + frame count + page duration + beats.json of one final clip ; returns the beats (or None)"""
    pg = os.path.join(HERE, 'hf2d', page)
    src = open(pg).read() if os.path.exists(pg) else ''
    pd = set(re.findall(r'data-duration="([0-9.]+)"', src))
    check('%s : data-duration %s = the slot (%g s), %dx%d' % (page, sorted(pd), slot, W_, H_), pd == {'%g' % slot} and ('data-width="%d" data-height="%d"' % (W_, H_)) in src)
    mp = os.path.join(OUT, name + '.mp4')
    if not os.path.exists(mp):
        check(name + '.mp4', False, 'missing')
        return None
    s_ = probe(mp)
    num, den = map(int, s_['r_frame_rate'].split('/'))
    fps_, crf_ = num / den, crf_of(mp)
    nf = int(s_['nb_read_frames'])
    check('%s.mp4 : h264 yuv420p %sx%s @ %g fps, %d frames = %.2f s (the slot is %g s = %d frames), CRF %s' % (name, s_['width'], s_['height'], fps_, nf, nf / 30.0, slot, round(slot * 30), crf_),
          s_['codec_name'] == 'h264' and s_['pix_fmt'] == 'yuv420p' and (int(s_['width']), int(s_['height'])) == (W_, H_) and fps_ == 30 and crf_ is not None and crf_ <= 16 and nf == round(slot * 30))
    bj = os.path.join(OUT, name + '.beats.json')
    if not os.path.exists(bj):
        check(name + '.beats.json', False, 'missing (node hf2d/make_beats3.mjs)')
        return None
    b = json.load(open(bj))
    bad = [x for x in b['beats'] if x['frame'] != int(math.floor(x['t'] * b['fps'] + 0.5 + 1e-9)) or not 0 <= x['frame'] < nf]
    check('%s.beats.json : %d beats (%s), frame = round(t * fps), all inside the video, %g s' % (name, len(b['beats']), ', '.join(sorted({x['kind'] for x in b['beats']})), b['duration_s']),
          not bad and b['frames'] == nf and abs(b['duration_s'] - slot) < 1e-9 and tuple(b['size']) == (W_, H_))
    return b


def cue(b, kind, label=None, pixel=None):
    return [x for x in b['beats'] if x['kind'] == kind and (label is None or x['label'] == label) and (pixel is None or x.get('pixel') == pixel)]


def sync(name, what, t, want, tol):
    ok = abs(t - want) <= tol
    check('%s : %s at %.3f s (voice-over cue %.2f s, tolerance %.2f s)' % (name, what, t, want, tol), ok)


# the stills the openings are cut from are the repository's stills, untouched
import hashlib
for still in ('hero_post_plain.jpg', 'hero_post_hewn.jpg'):
    a_ = os.path.join(REPO, 'explainer', 'stills', still)
    c_ = os.path.join(HERE, 'hf2d', 'assets', 'img', still)
    check('hf2d/assets/img/%s is the repository\'s explainer/stills/%s (the opening is cut from the real render)' % (still, still),
          os.path.exists(a_) and os.path.exists(c_) and hashlib.sha1(open(a_, 'rb').read()).hexdigest() == hashlib.sha1(open(c_, 'rb').read()).hexdigest())

# the traced silhouette of the plain render (Busted opening) lies on its stone / sky boundary, like the Hewn one above
ep = load_js(os.path.join(P3, 'edge_plain.js'))
if Image is not None:
    still = Image.open(os.path.join(REPO, ep['src'])).convert('RGB')
    vbr = np.asarray(still).astype(float)
    vbr = vbr[..., 2] - vbr[..., 0]
    onedge = sum(1 for k, x in enumerate(ep['x']) if vbr[ep['y0'] + k * ep['step'], int(math.floor(x)) - 3] <= 18 < vbr[ep['y0'] + k * ep['step'], int(math.floor(x)) + 4])
    check('edge_plain.js : the %d traced points of the Busted opening lie on the stone / sky boundary of the plain render (and it is the smooth outline : spread %.2f px)' % (len(ep['x']), max(ep['x']) - min(ep['x'])),
          still.size == (ep['w'], ep['h']) and onedge == len(ep['x']) and max(ep['x']) - min(ep['x']) < 3.0, '%d/%d' % (onedge, len(ep['x'])))

# -- Busted : the first line stops at 2.9 s, the volley is every pixel ordinary parallax paints (338..348), the last tick is down by 7.6 s, the headline lands at 6.6 s
b = final_clip('hero3_busted', 'hero3_busted.html', 1920, 1080, 9.9)
fnb = s3[s3.index('export async function makeBusted3F'):s3.index('//  Pixel by pixel : the row of the picture at the limb')]
mland = re.search(r'land: \{([^}]*)\}', fnb)
land = [int(k) for k in re.findall(r'(\d+):', mland.group(1))] if mland else []
vol = sorted(land + [HERO])
check('Busted (final) : the volley %s = the first line (%d) + the land table %s, contiguous, and every one is a mesh pixel that ordinary parallax stops and paints (alpha_plain = 1)' % ('%d..%d' % (vol[0], vol[-1]) if vol else '?', HERO, land),
      bool(vol) and vol == list(range(vol[0], vol[-1] + 1)) and 'b: q.in' in fnb and all(p in set(mesh) and a_p[p] == 1 for p in vol) and HERO in vol)
if b:
    hits = sorted(x['t'] for x in b['beats'] if x['kind'] == 'pixel')
    pxs = sorted({x['pixel'] for x in b['beats'] if x['kind'] == 'pixel'})
    check('hero3_busted.beats.json : the pixel beats are the volley %d..%d, each a mesh pixel with alpha_plain = 1, and each lands once' % (pxs[0], pxs[-1]),
          pxs == vol and len(hits) == len(vol) and all(p in set(mesh) and a_p[p] == 1 for p in pxs) and HERO in pxs)
    sync('hero3_busted', 'the first line stops on the skin ("line of sight")', hits[0], 2.9, 0.1)
    check('hero3_busted : the last tick is down at %.2f s, by about 7.6 s' % hits[-1], hits[-1] <= 7.6)
    ev = cue(b, 'word', 'Every line stops on stone')
    sync('hero3_busted', '"Every line stops on stone" lands ("always hits")', ev[0]['t'] + 0.15 if ev else -1, 6.6, 0.15)
    check('hero3_busted : the landing times are increasing, no two lines stop at the same instant (min gap %.2f s)' % min(np.diff(hits)), all(np.diff(hits) > 0.2))

# -- Fix : "Slips past" lands on "slips" (3.87 s), the sky tile flips on "sky" (5.79 s), the port's slipping pixel
b = final_clip('hero3_fix', 'hero3_fix.html', 1920, 1080, 8.8)
if b:
    ev = cue(b, 'word', 'Slips past')
    sync('hero3_fix', '"Slips past" lands ("slips")', ev[0]['t'] if ev else -1, 3.87, 0.03)
    px = cue(b, 'pixel')
    sync('hero3_fix', 'the pixel tile flips to sky ("sky")', px[0]['t'] if px else -1, 5.79, 0.03)
    check('hero3_fix.beats.json : the pixel that turns sky is %s = the hero pixel %d, one of the port\'s slipping pixels' % ([x['pixel'] for x in px], HERO), [x['pixel'] for x in px] == [HERO] and HERO in slips)
    nr = cue(b, 'tap', 'just clears the last stone')
    check('hero3_fix : the line clears the last stone (%.2f s) right with the headline "Slips past" (%.2f s)' % (nr[0]['t'], ev[0]['t']), bool(nr) and bool(ev) and abs(nr[0]['t'] - ev[0]['t']) <= 0.06)
    check('hero3_fix : the answer arrives and the sky is held %.2f s before the end of the slot (at least 2 s)' % (8.8 - px[0]['t']), 8.8 - px[0]['t'] >= 2.0)

# -- Pixels : the seven changed pixels turn sky, the row fill is through by about 3.3 s, the last frame carries no headline
b = final_clip('hero3_pixels', 'hero3_pixels.html', 1920, 1080, 6.2)
if b:
    px = cue(b, 'pixel')
    check('hero3_pixels.beats.json : the pixels that turn sky are exactly the %d the port changes (%d..%d)' % (len(slips), slips[0], slips[-1]), [x['pixel'] for x in px] == slips, '%s' % [x['pixel'] for x in px])
    check('hero3_pixels : the row fill (tiles in, seven pixels turn sky) is through at %.2f s, by about 3.3 s' % (px[-1]['t'] + 0.12), 3.1 <= px[-1]['t'] + 0.12 <= 3.4)
    pgx = open(os.path.join(HERE, 'hf2d', 'hero3_pixels.html')).read()
    hh = [[float(v) for v in m.split(',')] for m in re.findall(r'h\d: \[([0-9., e]+)\]', pgx)]
    check('hero3_pixels : the last headline is gone %.2f s before the end : the final frame is clean (no headline)' % (6.2 - max(h[1] for h in hh)), bool(hh) and 6.2 - max(h[1] for h in hh) >= 0.8)

# ---- G -------------------------------------------------------------------------------------------------------------------------------
print('G. the vertical cuts (1080x1920 : hero3_busted_vertical.mp4, hero3_fix_vertical.mp4)')
VW, VH = 1080, 1920
V_TOP, V_BOT = round(VH * 0.18), round(VH * 0.75)       # no text in the top 18 % (y < 346) nor in the bottom 25 % (y > 1440) : the platforms' buttons and captions live there
V_HEAD = (380, 900)                                      # the headlines sit in the upper-middle band
V_HEAD_X, V_LABEL_X = (120, 888), (120, 780)             # the columns TikTok, Instagram Reels and YouTube Shorts leave clear (HyperFrames' safe areas, intersected) ; the labels sit low (y > 840), where TikTok's band is narrower


def vertical_layout(name):
    """the text a vertical page really draws (out/<name>.layout.json, written by hf2d/make_beats3.mjs which runs the page frame by frame and measures every headline / label while it is visible)"""
    lj = os.path.join(OUT, name + '.layout.json')
    if not os.path.exists(lj):
        check(name + '.layout.json', False, 'missing (node hf2d/make_beats3.mjs)')
        return
    ld = json.load(open(lj))
    tx = ld['text']
    hd, lb = [a for a in tx if a['kind'] == 'headline'], [a for a in tx if a['kind'] == 'label']
    sf = ld['safe']
    check('%s.layout.json : %d headlines and %d labels measured, for a %dx%d frame, with the safe zones this check asserts (top %d, bottom %d, headline band %s, columns %s / %s)' % (name, len(hd), len(lb), *ld['size'], sf['top'], sf['bottom'], sf['headline_band'], sf['headline_x'], sf['label_x']),
          ld['size'] == [VW, VH] and sf['top'] == V_TOP and sf['bottom'] == V_BOT and tuple(sf['headline_band']) == V_HEAD and tuple(sf['headline_x']) == V_HEAD_X and tuple(sf['label_x']) == V_LABEL_X and len(hd) >= 4 and len(lb) >= 2)
    badh = [a['text'] for a in hd if not (a['box'][1] >= V_HEAD[0] and a['box'][3] <= V_HEAD[1])]
    check('%s : every headline sits in the upper-middle band y %d..%d (measured y %.0f..%.0f)' % (name, *V_HEAD, min(a['box'][1] for a in hd), max(a['box'][3] for a in hd)), not badh, str(badh) if badh else '')
    bady = [a['text'] for a in tx if not (a['box'][1] >= V_TOP and a['box'][3] <= V_BOT)]
    check('%s : no text in the top 18 %% (y < %d) nor in the bottom 25 %% (y > %d) : all %d text boxes are inside, y %.0f..%.0f' % (name, V_TOP, V_BOT, len(tx), min(a['box'][1] for a in tx), max(a['box'][3] for a in tx)), not bady, str(bady) if bady else '')
    badx = [a['text'] for a in hd if not (a['box'][0] >= V_HEAD_X[0] - 0.05 and a['box'][2] <= V_HEAD_X[1] + 0.05)] + [a['text'] for a in lb if not (a['box'][0] >= V_LABEL_X[0] - 0.05 and a['box'][2] <= V_LABEL_X[1] + 0.05)]
    check('%s : headlines stay in x %d..%d (measured %.0f..%.0f), labels in x %d..%d (measured %.0f..%.0f) : clear of the side buttons of TikTok / Reels / Shorts' % (name, *V_HEAD_X, min(a['box'][0] for a in hd), max(a['box'][2] for a in hd), *V_LABEL_X, min(a['box'][0] for a in lb), max(a['box'][2] for a in lb)), not badx, str(badx) if badx else '')
    return ld


def same_story(vb, lb_, what):
    """the vertical cut is the landscape clip's story at the landscape clip's times : every sound cue (kind, label, time) is the same, so one voice-over serves both"""
    key = lambda b_: sorted((x['kind'], x['label'], round(x['t'], 3)) for x in b_['beats'] if x['kind'] in ('word', 'pixel', 'tap'))
    kv, kl = key(vb), key(lb_)
    check('%s : the word / pixel / tap cues of the vertical cut are those of the landscape clip (%d cues, same labels, same times)' % (what, len(kv)), kv == kl and len(kv) > 0, '' if kv == kl else 'differ : %s' % sorted(set(kv) ^ set(kl))[:6])


# the stills the openings are cut from
vh = os.path.join(HERE, 'hf2d', 'assets', 'img', 'short_hewn_edge_1080x1920.jpg')
vs = os.path.join(REPO, 'explainer', 'stills', 'short_hewn_edge_1080x1920.jpg')
check('hf2d/assets/img/short_hewn_edge_1080x1920.jpg is the repository\'s explainer/stills/short_hewn_edge_1080x1920.jpg (the vertical Fix opens on the real vertical render)',
      os.path.exists(vh) and os.path.exists(vs) and hashlib.sha1(open(vh, 'rb').read()).hexdigest() == hashlib.sha1(open(vs, 'rb').read()).hexdigest())
if Image is not None:
    # there is no vertical plain render (Blender is not on this machine, the stills take 1.5 h of Cycles) : the vertical Busted opens on a 607x1080 window of the plain landscape still, scaled 1.7778x
    pl = Image.open(os.path.join(REPO, 'explainer', 'stills', 'hero_post_plain.jpg')).convert('RGB')
    cr = np.asarray(pl.crop((1191 - 388, 0, 1191 - 388 + 607, 1080)).resize((VW, VH), Image.LANCZOS)).astype(float)
    pv = Image.open(os.path.join(HERE, 'hf2d', 'assets', 'img', 'hero_post_plain_v.jpg')).convert('RGB')
    dd = np.abs(np.asarray(pv).astype(float) - cr).mean()
    check('hero_post_plain_v.jpg is the documented crop of the plain still (607x1080 window on the right limb, x 1.7778 Lanczos : mean difference %.2f / 255, JPEG only)' % dd, pv.size == (VW, VH) and dd < 2.0)
    for en, why in (('edge_hewn_v.js', 'Hewn'), ('edge_plain_v.js', 'plain, smooth')):
        e_ = load_js(os.path.join(P3, en))
        st = np.asarray(Image.open(os.path.join(REPO, e_['src'])).convert('RGB')).astype(float)
        vb_ = st[..., 2] - st[..., 0]
        on_ = sum(1 for k, x in enumerate(e_['x']) if vb_[e_['y0'] + k * e_['step'], int(math.floor(x)) - 3] <= 18 < vb_[e_['y0'] + k * e_['step'], int(math.floor(x)) + 4])
        sp_ = max(e_['x']) - min(e_['x'])
        check('%s : the %d traced points of the vertical opening (%s outline) lie on the stone / sky boundary of its still (%s)%s' % (en, len(e_['x']), why, os.path.basename(e_['src']), ' ; the smooth outline, spread %.2f px' % sp_ if 'plain' in en else ''),
              (e_['w'], e_['h']) == (VW, VH) and on_ == len(e_['x']) and (sp_ < 3.0 if 'plain' in en else True), '%d/%d' % (on_, len(e_['x'])))

# -- Busted vertical : the same cues as the landscape clip (9.9 s slot)
vb = final_clip('hero3_busted_vertical', 'hero3_busted_vertical.html', VW, VH, 9.9)
lb0 = json.load(open(os.path.join(OUT, 'hero3_busted.beats.json'))) if os.path.exists(os.path.join(OUT, 'hero3_busted.beats.json')) else None
if vb and lb0:
    hits = sorted(x['t'] for x in vb['beats'] if x['kind'] == 'pixel')
    pxs = sorted({x['pixel'] for x in vb['beats'] if x['kind'] == 'pixel'})
    check('hero3_busted_vertical.beats.json : the pixel beats are the volley %d..%d, each a mesh pixel with alpha_plain = 1, and each lands once' % (pxs[0], pxs[-1]),
          pxs == vol and len(hits) == len(vol) and all(p in set(mesh) and a_p[p] == 1 for p in pxs) and HERO in pxs)
    sync('hero3_busted_vertical', 'the first line stops on the skin ("line of sight")', hits[0], 2.9, 0.1)
    check('hero3_busted_vertical : the last tick is down at %.2f s, by about 7.6 s' % hits[-1], hits[-1] <= 7.6)
    ev = cue(vb, 'word', 'Every line stops on stone')
    sync('hero3_busted_vertical', '"Every line stops on stone" lands ("always hits")', ev[0]['t'] + 0.15 if ev else -1, 6.6, 0.15)
    same_story(vb, lb0, 'hero3_busted_vertical')
vertical_layout('hero3_busted_vertical')

# -- Fix vertical : the same cues as the landscape clip (8.8 s slot)
vf = final_clip('hero3_fix_vertical', 'hero3_fix_vertical.html', VW, VH, 8.8)
lf0 = json.load(open(os.path.join(OUT, 'hero3_fix.beats.json'))) if os.path.exists(os.path.join(OUT, 'hero3_fix.beats.json')) else None
if vf and lf0:
    ev = cue(vf, 'word', 'Slips past')
    sync('hero3_fix_vertical', '"Slips past" lands ("slips")', ev[0]['t'] if ev else -1, 3.87, 0.03)
    px = cue(vf, 'pixel')
    sync('hero3_fix_vertical', 'the pixel tile flips to sky ("sky")', px[0]['t'] if px else -1, 5.79, 0.03)
    check('hero3_fix_vertical.beats.json : the pixel that turns sky is %s = the hero pixel %d, one of the port\'s slipping pixels' % ([x['pixel'] for x in px], HERO), [x['pixel'] for x in px] == [HERO] and HERO in slips)
    same_story(vf, lf0, 'hero3_fix_vertical')
    # the timeline of the page (what the line of sight does, when) is the landscape page's ; only the callout holds (layout) and the camera differ
    tl = lambda f_: dict((k, float(v)) for k, v in re.findall(r'(\w+): (-?[0-9.]+)', re.search(r'\bT: \{([^}]*)\}', open(os.path.join(HERE, 'hf2d', f_)).read()).group(1)))
    tv, tl_ = tl('hero3_fix_vertical.html'), tl('hero3_fix.html')
    story = ('launch', 'xin', 'shoulder', 'xout', 'hend', 'wide', 'dim0', 'dim1', 'sw0', 'sw1', 'ret0', 'arr', 'tile', 'flip', 'wipe')
    check('hero3_fix_vertical.html : the line of sight\'s timeline (%s) is the landscape page\'s' % ', '.join(story), all(tv.get(k) == tl_.get(k) is not None for k in story))
vertical_layout('hero3_fix_vertical')

print('\n%s' % ('ALL CHECKS PASSED' if not FAILS else 'FAILED : ' + '; '.join(FAILS)))
sys.exit(1 if FAILS else 0)
