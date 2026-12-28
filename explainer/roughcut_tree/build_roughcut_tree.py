"""Rough cut of "This Tree Is Lying to You" (green forest look, camera-simulated 3D, style3 captions).

Inputs (prepared by camera_sim.py; git-ignored work dir):
    explainer/concept_tree/work/roughcut/{hook_cam,plain_cam,hewn_cam,payoff_cam}/f_####.png   1920x1080, 24 fps
    explainer/roughcut_tree/audio/vo_tree.mp3 (+ words.json, ElevenLabs Scribe word timings)
The one beat not built yet (the Blender screen recording) is a placeholder card, marked in edl.json.

    python explainer/roughcut_tree/build_roughcut_tree.py  -> explainer/roughcut_tree/out/tree_roughcut.mp4
"""
import json, math, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
EX = ROOT / 'explainer'
RT = EX / 'roughcut_tree'; OUT = RT / 'out'; OUT.mkdir(exist_ok=True)
WK = EX / 'concept_tree' / 'work' / 'roughcut2'      # v2 edge look: plain cylinder, bark_willow_02, raking light
SB = EX / 'storyboard_tree'
CT = EX / 'concept_tree'
FONTS = EX / 'diagrams' / 'fonts'
sys.path.insert(0, str(EX)); sys.path.insert(0, str(EX / 'diagrams' / 'hf2d'))
from caption3 import draw_caption3, ACCENT_ORDINARY as ORANGE, ACCENT_HEWN as SKY  # noqa: E402
from green_post import add_grain  # noqa: E402
from motion_grade import grade  # noqa: E402

W, H, FPS = 1920, 1080, 24
VO_OFF = 0.5
TOTAL = 56.0
CHALK, MUTED, BASALT = (242, 243, 245), (184, 188, 196), (21, 22, 24)


def font(n, s): return ImageFont.truetype(str(FONTS / n), s)


def clamp(x): return min(max(x, 0.0), 1.0)
def p3(x): return 1 - (1 - clamp(x)) ** 3


_cache = {}
def load(p):
    p = str(p)
    if p not in _cache:
        if len(_cache) > 40:
            _cache.clear()
        _cache[p] = Image.open(p).convert('RGB')
    return _cache[p]


def seq_frame(d, pos):
    """frame at fractional 1-based index pos of a sequence dir, blending the two neighbours (smooth slow motion)"""
    i0 = int(math.floor(pos)); f = pos - i0
    a = load(WK / d / f'f_{max(i0, 1):04d}.png')
    if f < 0.02:
        return a
    b = load(WK / d / f'f_{i0 + 1:04d}.png')
    return Image.blend(a, b, f)


def push(im, u, z0=1.0, z1=1.045, dx=0.0):
    """slow zoom (Ken Burns) on a still, u in 0..1"""
    z = z0 + (z1 - z0) * u
    w, h = im.width / z, im.height / z
    x0 = (im.width - w) / 2 + dx * u; y0 = (im.height - h) / 2
    return im.resize((W, H), Image.LANCZOS, box=(x0, y0, x0 + w, y0 + h))


def grain(im, seed, s=1.1):
    d = add_grain(np.asarray(im, np.float32), seed, sigma=s)
    return Image.fromarray(np.clip(d + 0.5, 0, 255).astype(np.uint8))


# ---------------------------------------------------------------- trunk edge trace (from the pixels themselves)
def limb_line(im, y0=40, y1=1040, step=6, k=0.3, smooth=False):
    """the trunk's free edge per row. The bark is in focus and the forest behind it is blurred by the lens, so the
    edge is the first column, scanning from the bark, with no fine detail (|image - its blur|) in the 40 px after it.
    Returns [(x, y)] from bottom to top."""
    g = np.asarray(im.convert('L'), np.float32) / 255
    lo = np.asarray(im.convert('L').filter(ImageFilter.GaussianBlur(5)), np.float32) / 255
    det = np.abs(g - lo)
    det = np.asarray(Image.fromarray(np.clip(det * 2000, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(4)), np.float32)
    fog = np.percentile(det, 8)
    thr = fog + k * (np.median(det[:, :300]) - fog)
    W = 40
    cs = np.cumsum(np.pad(det, ((0, 0), (1, W))), axis=1)
    ahead = (cs[:, W:] - cs[:, :-W])[:, :det.shape[1]] / W          # mean detail over the next W px
    ys = np.arange(y1, y0, -step).astype(np.float64)

    def scan(start):
        out = []
        for y, s0 in zip(ys.astype(int), start):
            hit = np.nonzero(ahead[y, s0:] < thr)[0]                # first column with only blur to its right
            out.append(float(hit[0] + s0 + 4) if len(hit) else float(det.shape[1] - 1))
        return np.array(out)

    xs = scan(np.full(len(ys), 200, int))
    ok = np.ones(len(ys), bool)                                     # robust line: smooth dark cracks give early hits
    for _ in range(4):
        c = np.polyfit(ys[ok], xs[ok], 1)
        r = xs - np.polyval(c, ys)
        ok = np.abs(r - np.median(r[ok])) < max(30.0, 3 * np.median(np.abs(r[ok] - np.median(r[ok]))))
    xs = scan(np.clip(np.polyval(c, ys) - 70, 200, det.shape[1] - 2).astype(int))
    if smooth:   # the ordinary trunk's outline is a smooth tube: a robust quadratic through it
        c = np.polyfit(ys, xs, 2)
        ok = np.abs(np.polyval(c, ys) - xs) < 12
        if ok.sum() > 10:
            c = np.polyfit(ys[ok], xs[ok], 2)
        xs = np.polyval(c, ys)
    return [(float(x), float(y)) for x, y in zip(xs, ys)]


def draw_trace(im, pts, frac, colour, width=5):
    if frac <= 0 or len(pts) < 2:
        return im
    n = max(2, int(len(pts) * clamp(frac)))
    lay = Image.new('RGBA', im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.line(pts[:n], fill=colour + (110,), width=width * 4, joint='curve')
    lay = lay.filter(ImageFilter.GaussianBlur(7))
    d = ImageDraw.Draw(lay)
    d.line(pts[:n], fill=colour + (255,), width=width, joint='curve')
    out = im.convert('RGBA'); out.alpha_composite(lay)
    return out.convert('RGB')


def badge(im, text, colour, a=1.0):
    if a <= 0:
        return im
    f = font('JetBrainsMono-SemiBold.ttf', 30)
    lay = Image.new('RGBA', im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    tw = d.textlength(text, font=f)
    x1, y0 = W - 64, 60
    d.rounded_rectangle((x1 - tw - 40, y0, x1, y0 + 60), 12, fill=(11, 12, 14, int(200 * a)))
    d.text((x1 - tw - 20, y0 + 12), text, font=f, fill=colour + (int(255 * a),))
    out = im.convert('RGBA'); out.alpha_composite(lay)
    return out.convert('RGB')


def card(t, big, sub, accent=SKY):
    im = Image.new('RGB', (W, H), BASALT)
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W * .78)) ** 2 + ((yy - H * .42) / (H * .86)) ** 2)
    g = np.clip(r, 0, 1)[..., None]
    im = Image.fromarray((np.array((29, 31, 35)) * (1 - g) + np.array(BASALT) * g).astype(np.uint8))
    d = ImageDraw.Draw(im)
    a = p3(t / 0.5)
    fb = font('BricolageGrotesque-Bold.ttf', 190); fm = font('JetBrainsMono-Regular.ttf', 44)
    tw = d.textlength(big, font=fb) + d.textlength('.', font=fb)
    x = (W - tw) / 2; y = 380 + 20 * (1 - a)
    c = tuple(int(v * a + b * (1 - a)) for v, b in zip(CHALK, BASALT))
    d.text((x, y), big, font=fb, fill=c)
    d.text((x + d.textlength(big, font=fb), y), '.', font=fb, fill=tuple(int(v * a + b * (1 - a)) for v, b in zip(accent, BASALT)))
    a2 = p3((t - 0.4) / 0.5)
    sw = d.textlength(sub, font=fm)
    d.text(((W - sw) / 2, 660), sub, font=fm, fill=tuple(int(v * a2 + b * (1 - a2)) for v, b in zip(MUTED, BASALT)))
    return im


def bars(t):
    im = card(99, '', '') if False else Image.new('RGB', (W, H), BASALT)
    d = ImageDraw.Draw(im)
    fl = font('JetBrainsMono-Regular.ttf', 44); fn = font('BricolageGrotesque-Bold.ttf', 150); fs = font('JetBrainsMono-Regular.ttf', 36)
    met = json.load(open(CT / 'metrics.json'))
    vals = [('ordinary', 51, ORANGE, 0.0), ('Hewn', 3, SKY, 0.35)]   # work/v2alpha/metrics.json : 51.2 and 3.0 px
    for i, (lab, v, c, d0) in enumerate(vals):
        y = 300 + i * 300
        a = p3((t - d0) / 0.7)
        d.text((180, y + 40), lab, font=fl, fill=c)
        L = v * 16.0 * a
        if L > 2:
            d.rounded_rectangle((540, y, 540 + L, y + 150), 16, fill=c)
        if a > 0.05:
            d.text((540 + L + 40, y - 10), f'{round(v * a)} px', font=fn, fill=CHALK)
    a = p3((t - 0.9) / 0.6)
    d.text((180, 900), 'average distance from the real edge  ·  lower is better', font=fs,
           fill=tuple(int(m * a + b * (1 - a)) for m, b in zip(MUTED, BASALT)))
    return im


def placeholder_tag(im, text):
    f = font('JetBrainsMono-Regular.ttf', 24)
    d = ImageDraw.Draw(im)
    d.text((40, H - 54), text, font=f, fill=(120, 124, 132))
    return im


def board(name):
    return load(SB / name).resize((W, H), Image.LANCZOS)


# ---------------------------------------------------------------- the cut
C = []  # captions: (t0, dur, parts)
def caption(t0, dur, parts): C.append((t0, dur, parts))

caption(4.15, 1.7, [('Look at the', None), ('edge', SKY), ('.', None)])
caption(6.10, 1.9, [('Perfectly', None), ('smooth', ORANGE), ('.', None)])
caption(9.60, 3.4, [('A million', ORANGE), ('polygons', None)])
caption(14.1, 2.8, [('Painted', ORANGE), ('on.', None)])
caption(23.2, 2.2, [('What if paint could', None), ('bend', SKY), ('the edge?', None)])
caption(25.65, 2.4, [("That's", None), ('Hewn', SKY), ('.', None)])
caption(29.2, 1.6, [('Like', None), ('real bark', SKY), ('.', None)])
caption(43.2, 2.5, [('Up close,', None), ('real geometry', SKY), ('still wins.', None)])
caption(47.5, 2.5, [('A forest of', None), ('honest edges', SKY), ('.', None)])

_trace = {}
def trace_of(key, im, smooth=False):
    if key not in _trace:
        _trace[key] = limb_line(im, smooth=smooth)
    return _trace[key]

GT = load(EX / 'concept_tree' / 'work' / 'v2stills' / 'edge_gt.jpg')

SEGS = [  # (start, end, name, fn(t_local, u, frame_index) -> PIL, placeholder?)
    (0.00, 4.00, 'hook', lambda t, u, i: seq_frame('hook_cam', 1 + 67.9 * u), False),
    (4.00, 6.00, 'caught_orbit', lambda t, u, i: seq_frame('plain_cam', 1 + 57 * u), False),
    (6.00, 8.40, 'caught_freeze', lambda t, u, i: draw_trace(grain(push(seq_frame('plain_cam', 58), u, 1.0, 1.02), i),
                                                            trace_of('p58', seq_frame('plain_cam', 58), True), (t - 0.1) / 0.7, ORANGE), False),
    (8.40, 13.20, 'stakes', lambda t, u, i: badge(grain(push(GT, u, 1.02, 1.07), i), '1,049,000 quads  ·  13 GB RAM', ORANGE, p3((t - 0.3) / 0.4)), False),
    (13.20, 17.10, 'painted', lambda t, u, i: seq_frame('plain_cam', 84 - 83 * u), False),
    (17.10, 23.10, 'puppet_2D', lambda t, u, i: seq_frame('puppet2d', 1 + 151 * u), False),
    (23.10, 25.55, 'bend', lambda t, u, i: draw_trace(grain(push(seq_frame('plain_cam', 1), u, 1.0, 1.02), i),
                                                     trace_of('p1', seq_frame('plain_cam', 1), True), 1.0, ORANGE), False),
    (25.55, 30.95, 'hewn_orbit', lambda t, u, i: hewn_frame(t, u), False),
    (30.95, 37.75, 'how_2D', lambda t, u, i: seq_frame('how2d', 1 + 171 * u), False),
    (37.75, 39.60, 'proof', lambda t, u, i: split_labels(grain(push(load(WK / 'proof.png'), u, 1.0, 1.03), i)), False),
    (39.60, 41.50, 'measured', lambda t, u, i: bars(t), False),
    (41.50, 47.35, 'honest_limit', lambda t, u, i: honest_frame(t, u), False),
    (47.35, 50.15, 'payoff', lambda t, u, i: seq_frame('payoff_cam', 1 + 71 * u), False),
    (50.15, 51.50, 'one_button', lambda t, u, i: placeholder_tag(card(t, 'One click', 'your Blender screen recording goes here', SKY), 'placeholder'), True),
    (51.50, TOTAL, 'cta', lambda t, u, i: card(t, 'Free', 'amsy3d.gumroad.com/l/hewn   ·   github', SKY), False),
]


def split_labels(im, a=1.0):
    """divider + 'Hewn' / 'real geometry' tags for a left|right comparison"""
    d = ImageDraw.Draw(im)
    d.rectangle((W // 2 - 2, 0, W // 2 + 1, H), fill=BASALT)
    f = font('JetBrainsMono-SemiBold.ttf', 30)
    for x0, txt, c in ((40, 'Hewn', SKY), (W // 2 + 40, 'real geometry', CHALK)):
        tw = d.textlength(txt, font=f)
        d.rounded_rectangle((x0, 40, x0 + tw + 36, 98), 12, fill=(11, 12, 14))
        d.text((x0 + 18, 52), txt, font=f, fill=c)
    return im


def honest_frame(t, u):
    return split_labels(seq_frame('honest_cam', 1 + 142.5 * u).copy())


def hewn_frame(t, u):
    pos = 1 + 83 * u
    im = seq_frame('hewn_cam', pos)
    tt = t - (29.05 - 25.55)                    # "the edge breaks up"
    if 0 < tt < 1.9:                            # draws on, holds, then gets out of the way of the bark it outlines
        im2 = draw_trace(im, limb_line(im), tt / 0.6, SKY, width=3)
        im = Image.blend(im, im2, clamp((1.9 - tt) / 0.4))
    return im


def render_video():
    edl = []
    cmd = ['ffmpeg', '-loglevel', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS),
           '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-pix_fmt', 'yuv420p', str(OUT / 'video_only.mp4')]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nf = int(round(TOTAL * FPS))
    for s0, s1, name, fn, ph in SEGS:
        edl.append(dict(start=s0, end=s1, name=name, placeholder=ph))
    for i in range(nf):
        t = i / FPS
        s0, s1, name, fn, ph = next(s for s in SEGS if s[0] <= t < s[1] or s is SEGS[-1])
        u = (t - s0) / (s1 - s0)
        fr = fn(t - s0, u, i).convert('RGB')
        if fr.size != (W, H):
            fr = fr.resize((W, H), Image.LANCZOS)
        for c0, dur, parts in C:
            if c0 - 0.01 <= t <= c0 + dur + 0.3:
                fr = draw_caption3(fr, parts, t - c0, dur=dur)
        pr.stdin.write(fr.tobytes())
        if i % 120 == 0:
            print(f'[cut] {t:5.1f}s {name}', flush=True)
    pr.stdin.close(); pr.wait()
    json.dump(dict(fps=FPS, total=TOTAL, vo_offset=VO_OFF, segments=edl,
                   captions=[dict(t=c0, dur=d, text=''.join(p for p, _ in parts)) for c0, d, parts in C]),
              open(OUT / 'edl.json', 'w'), indent=1)


def render_audio():
    A = RT / 'audio'; OA = EX / 'roughcut' / 'audio'
    cuts = [s[0] for s in SEGS[1:]]
    whoosh = [c for c in cuts if c not in (6.00, 51.50)]
    inputs = ['-i', str(A / 'vo_tree.mp3'), '-i', str(OA / 'music_bed.mp3')]
    if (A / 'amb_forest.mp3').exists():
        inputs += ['-stream_loop', '-1', '-i', str(A / 'amb_forest.mp3')]
    sfx = [(c - 0.25, 'sfx_whoosh.mp3', 0.30) for c in whoosh] + [(6.15, 'sfx_tick.mp3', 0.6), (8.40, 'sfx_boom.mp3', 0.35),
           (29.1, 'sfx_shimmer.mp3', 0.45), (39.7, 'sfx_tick.mp3', 0.5), (40.05, 'sfx_tick.mp3', 0.5), (51.5, 'sfx_shimmer.mp3', 0.5)]
    for clip, s0, k in (('tree3_puppet', 17.10, 6.0 / 6.333), ('tree3_how', 30.95, 6.8 / 7.167)):
        for bt in json.load(open(EX / 'diagrams' / 'out' / f'{clip}.beats.json'))['beats']:
            t = s0 + bt['t'] * k
            if bt['kind'] == 'whoosh' and min(abs(t - c) for c in cuts) > 0.5:
                sfx.append((t, 'sfx_whoosh.mp3', 0.15))
            elif bt['kind'] == 'tap':
                sfx.append((t, 'sfx_shimmer.mp3' if 'sky' in bt.get('label', '') else 'sfx_tick.mp3', 0.28))
            elif bt['kind'] == 'word':
                sfx.append((t, 'sfx_tick.mp3', 0.2))
    k0 = 3 if (A / 'amb_forest.mp3').exists() else 2
    for _, f, _ in sfx:
        inputs += ['-i', str(OA / f)]
    fl = [f'[0]adelay={int(VO_OFF*1000)}|{int(VO_OFF*1000)},aresample=48000,apad,atrim=0:{TOTAL},asplit=2[vo][vok]',
          f'[1]atrim=0:{TOTAL},afade=t=in:d=1.5,afade=t=out:st={TOTAL-3}:d=3,volume=0.22,aresample=48000[mu0]',
          '[mu0][vok]sidechaincompress=threshold=0.03:ratio=6:attack=40:release=400[mu]']
    mix = ['[vo]', '[mu]']
    if k0 == 3:
        fl.append(f'[2]atrim=0:{TOTAL},volume=6.0,afade=t=in:d=1,afade=t=out:st={TOTAL-2.5}:d=2.5,aresample=48000[amb]')
        mix.append('[amb]')
    for j, (t, f, v) in enumerate(sfx):
        fl.append(f'[{k0 + j}]adelay={int(t*1000)}|{int(t*1000)},volume={v},aresample=48000[s{j}]'); mix.append(f'[s{j}]')
    fl.append(''.join(mix) + f'amix=inputs={len(mix)}:normalize=0,atrim=0:{TOTAL},loudnorm=I=-14:TP=-1.5:LRA=11[out]')
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', *inputs, '-filter_complex', ';'.join(fl), '-map', '[out]',
                    '-ar', '48000', '-ac', '2', str(OUT / 'mix.wav')], check=True)


if __name__ == '__main__':
    if 'audio' not in sys.argv[1:]:
        render_video()
    render_audio()
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-i', str(OUT / 'video_only.mp4'), '-i', str(OUT / 'mix.wav'),
                    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', '-shortest', str(OUT / 'tree_roughcut.mp4')], check=True)
    print('done', OUT / 'tree_roughcut.mp4')
