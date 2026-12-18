"""Storyboard sheet for the tree concept ("This Tree Is Lying to You").
Panels come from the Cycles style frames in explainer/concept_tree/ plus quick style3 2D sketches.
Run from the repo root:  python explainer/storyboard_tree/boards_tree.py"""
import json
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

CT = 'explainer/concept_tree/'
OUT = 'explainer/storyboard_tree/'
FD = 'explainer/diagrams/fonts/'
BASALT, SURF, CHALK, MUTED = (21, 22, 24), (39, 42, 48), (242, 243, 245), (184, 188, 196)
ORANGE, SKY, INK = (234, 133, 93), (143, 198, 232), (8, 9, 10)
PW, PH = 640, 360          # panel
def font(n, s): return ImageFont.truetype(FD + n, s)
HB, HM, HMS = 'BricolageGrotesque-Bold.ttf', 'JetBrainsMono-Regular.ttf', 'JetBrainsMono-SemiBold.ttf'

def img(p): return Image.open(CT + p).convert('RGB')
def mask(k): return np.array(Image.open(CT + f'alpha/alpha_{k}_mask.png').convert('L')) > 127
def limb(m):
    """rightmost trunk pixel per row (the backlit rim is on the right)"""
    xs = np.full(m.shape[0], -1)
    for y in range(m.shape[0]):
        r = np.nonzero(m[y])[0]
        if len(r): xs[y] = r.max()
    return xs

def fit(im, box=None):
    if box: im = im.crop(box)
    return im.resize((PW, PH), Image.LANCZOS)

def caption(im, words, y=300, size=30):
    """style3-ish caption over footage: bottom scrim + chalk text with an accent word"""
    im = im.copy()
    sc = Image.new('L', (PW, PH), 0)
    a = np.zeros((PH, PW), np.float32)
    t = np.clip((np.arange(PH) / PH - .52) / .48, 0, 1); t = t * t * (3 - 2 * t)
    a[:] = (t * .72 * 255)[:, None]
    im = Image.composite(Image.new('RGB', (PW, PH), (11, 12, 14)), im, Image.fromarray(a.astype(np.uint8)))
    d = ImageDraw.Draw(im); f = font(HB, size)
    tw = sum(d.textlength(w, font=f) for w, _ in words); x = (PW - tw) / 2
    sh = Image.new('L', (PW, PH), 0); ds = ImageDraw.Draw(sh); xx = x
    for w, _ in words: ds.text((xx, y + 4), w, font=f, fill=150); xx += d.textlength(w, font=f)
    im = Image.composite(Image.new('RGB', (PW, PH), INK), im, sh.filter(ImageFilter.GaussianBlur(5)))
    d = ImageDraw.Draw(im)
    for w, c in words: d.text((x, y), w, font=f, fill=c or CHALK); x += d.textlength(w, font=f)
    return im

def ground():
    g = Image.new('RGB', (PW, PH), BASALT)
    yy, xx = np.mgrid[0:PH, 0:PW]
    r = np.sqrt(((xx - PW / 2) / (PW * .78)) ** 2 + ((yy - PH * .42) / (PH * .86)) ** 2)
    c0, c1 = np.array((29, 31, 35)), np.array(BASALT)
    t = np.clip(r, 0, 1)[..., None]
    return Image.fromarray((c0 * (1 - t) + c1 * t).astype(np.uint8))

# ---------- source data ----------
hook, plain, hewn, gt = img('renders/hook_hewn.jpg'), img('renders/edge_plain.jpg'), img('renders/edge_hewn.jpg'), img('renders/edge_gt.jpg')
mp, mh, mg = mask('plain'), mask('hewn'), mask('gt')
lp, lh, lg = limb(mp), limb(mh), limb(mg)
met = json.load(open(CT + 'metrics.json'))
SX = PW / 1920

def trace(im, xs, col, w=3, glow=True):
    im = im.copy(); pts = [(x * SX, y * SX) for y, x in enumerate(xs) if x >= 0][::4]
    if glow:
        g = Image.new('RGB', im.size, (0, 0, 0)); ImageDraw.Draw(g).line(pts, fill=col, width=9)
        im = Image.blend(im, Image.composite(g, im, g.convert('L').point(lambda v: 255 if v else 0)), .35)
    ImageDraw.Draw(im).line(pts, fill=col, width=w); return im

def wire(im, xs):
    """sketch of the smooth tube's wireframe: lines parallel to the plain limb + rings"""
    im = im.copy(); d = ImageDraw.Draw(im, 'RGBA')
    ys = [y for y in range(0, 1080, 4) if xs[y] >= 0]
    for k in range(0, 1400, 70):
        d.line([((xs[y] - k) * SX, y * SX) for y in ys if xs[y] - k > 0], fill=(242, 243, 245, 150), width=1)
    for y in range(20, 1080, 70):
        if xs[y] > 0: d.line([(0, y * SX - 40), (xs[y] * SX, y * SX)], fill=(242, 243, 245, 150), width=1)
    d.line([(xs[y] * SX, y * SX) for y in ys], fill=ORANGE + (255,), width=2)
    return im

def badge(im, txt, col=MUTED):
    im = im.copy(); d = ImageDraw.Draw(im); f = font(HMS, 15)
    tw = d.textlength(txt, font=f); d.rounded_rectangle((PW - tw - 30, 12, PW - 12, 40), 8, fill=(11, 12, 14))
    d.text((PW - tw - 21, 17), txt, font=f, fill=col); return im

# ---------- 2D sketches (style3) ----------
def puppet(ridged=False):
    im = ground(); d = ImageDraw.Draw(im, 'RGBA')
    # fog screen
    d.rounded_rectangle((300, 40, 600, 300), 10, fill=(206, 200, 190, 255))
    # light
    d.ellipse((24, 150, 52, 178), fill=CHALK)
    for a in range(-3, 4): d.line([(52, 164), (300, 164 + a * 40)], fill=(242, 243, 245, 40), width=1)
    # the puppet: bark-painted trunk band (texture from the plain render)
    bark = plain.crop((200, 200, 520, 900)).resize((56, 200))
    pm = Image.new('L', (56, 200), 0); ImageDraw.Draw(pm).rounded_rectangle((0, 0, 55, 199), 18, fill=255)
    im.paste(bark, (130, 64), pm); d = ImageDraw.Draw(im, 'RGBA')
    d.rounded_rectangle((130, 64, 185, 263), 18, outline=(242, 243, 245, 110), width=1)
    # its shadow on the fog
    if not ridged:
        d.rounded_rectangle((405, 58, 482, 282), 24, fill=(30, 30, 32, 255))
    else:
        rng = np.random.default_rng(3); ys = np.arange(58, 283, 6)
        lft = 405 + rng.normal(0, 3.5, len(ys)).cumsum() * .3 + rng.normal(0, 3, len(ys))
        rgt = 482 + rng.normal(0, 3.5, len(ys)).cumsum() * .3 + rng.normal(0, 3, len(ys))
        poly = list(zip(lft, ys)) + list(zip(rgt, ys))[::-1]
        d.polygon(poly, fill=(30, 30, 32, 255))
        # sight lines at the edge: one hits bark (stops, orange tick), one slips past (sky, carries on)
        for y0, hit in ((120, True), (200, False)):
            x_end = rgt[(y0 - 58) // 6]
            if hit:
                d.line([(600, y0 - 20), (x_end + 2, y0)], fill=SKY + (255,), width=2)
                d.ellipse((x_end - 4, y0 - 4, x_end + 6, y0 + 6), fill=CHALK)
            else:
                d.line([(600, y0 - 20), (x_end - 10, y0 + 2)], fill=SKY + (255,), width=2)
                d.line([(x_end - 10, y0 + 2), (x_end - 40, y0 + 4)], fill=SKY + (110,), width=2)
        d.line([(rgt[0], 58)] + list(zip(rgt, ys)), fill=SKY + (255,), width=2)
    f = font(HM, 14)
    d.text((130, 274), 'puppet', font=f, fill=MUTED); d.text((420, 304), 'shadow', font=f, fill=MUTED)
    return im

def card(lines, sub=None):
    im = ground(); d = ImageDraw.Draw(im); f = font(HB, 64)
    tw = sum(d.textlength(w, font=f) for w, _ in lines); x = (PW - tw) / 2
    for w, c in lines: d.text((x, 120), w, font=f, fill=c or CHALK); x += d.textlength(w, font=f)
    if sub:
        fs = font(HM, 18); d.text(((PW - d.textlength(sub, font=fs)) / 2, 220), sub, font=fs, fill=MUTED)
    return im

def numbers():
    im = ground(); d = ImageDraw.Draw(im); fb, fm = font(HB, 54), font(HM, 18)
    po, ho = met['plain']['outline_error_px'], met['hewn']['outline_error_px']
    for i, (lab, v, c) in enumerate((('ordinary', po, ORANGE), ('Hewn', ho, SKY))):
        y = 70 + i * 120
        d.text((60, y + 18), lab, font=fm, fill=c)
        bw = 300 * v / po
        d.rounded_rectangle((180, y, 180 + bw, y + 64), 6, fill=c)
        d.text((190 + bw + 8, y + 2), f'{v:.0f} px', font=fb, fill=CHALK)
    d.text((60, 300), 'average distance from the real edge · lower is better', font=fm, fill=MUTED)
    return im

def honest():
    """where real geometry still bites deeper than Hewn: crop around the worst row"""
    diff = np.where((lh >= 0) & (lg >= 0), lh - lg, 0); y = int(np.argmax(diff[190:890])) + 190
    x = int(np.clip(lg[y], 160, 1760)); box = (x - 160, y - 180, x + 160, y + 180)
    a, b = hewn.crop(box).resize((PW // 2, PH)), gt.crop(box).resize((PW // 2, PH))
    im = Image.new('RGB', (PW, PH)); im.paste(a, (0, 0)); im.paste(b, (PW // 2, 0))
    d = ImageDraw.Draw(im); d.rectangle((PW // 2 - 1, 0, PW // 2 + 1, PH), fill=BASALT)
    f = font(HMS, 15)
    for x0, t, c in ((12, 'hewn', SKY), (PW // 2 + 12, 'real', CHALK)):
        d.rounded_rectangle((x0, 12, x0 + d.textlength(t, font=f) + 18, 40), 8, fill=(11, 12, 14)); d.text((x0 + 9, 17), t, font=f, fill=c)
    return im

def todo(txt):
    im = ground(); d = ImageDraw.Draw(im, 'RGBA')
    for i in range(0, PW + PH, 22): d.line([(i, 0), (i - PH, PH)], fill=(52, 56, 64, 90), width=1)
    f = font(HB, 34); d.text(((PW - d.textlength(txt, font=f)) / 2, 150), txt, font=f, fill=MUTED)
    return im

boards = [
 ('0:00', 'Hook', 'This tree is lying to you.', caption(fit(hook), [('This tree is ', None), ('lying', ORANGE), (' to you.', None)])),
 ('0:03', 'Look at the edge', "Don't look at the bark. Look at the edge.", caption(fit(hook, (760, 120, 1240, 390)), [('Look at the ', None), ('edge', SKY), ('.', None)])),
 ('0:07', 'Caught', 'See it? Perfectly smooth. Real bark isn\'t.', caption(trace(fit(plain), lp, ORANGE), [('Perfectly ', None), ('smooth', ORANGE), ('.', None)])),
 ('0:12', 'Stakes: real geometry', 'The real way? Millions of polygons. Your computer will hate you.',
   badge(caption(fit(gt), [('1.9 million', ORANGE), (' polygons', None)]), f"8.6 GB RAM · {met['alpha_renders']['gt']['trunk_quads']:,} quads", ORANGE)),
 ('0:17', 'The cheap way', "It's painted on, and paint can't change a shape.", caption(fit(plain), [('Painted', ORANGE), (' on.', None)])),
 ('0:21', '2D · shadow puppet', 'Your eye reads the outline first. Paint the puppet all you want, the shadow stays the same.', puppet(False)),
 ('0:29', 'Second hook', 'So what if the paint could bend the outline?', caption(fit(hewn), [('What if paint could ', None), ('bend', SKY), (' the edge?', None)], size=27)),
 ('0:33', 'Hewn', "That's Hewn.", caption(trace(fit(hewn), lh, SKY), [('Hewn', SKY)])),
 ('0:36', 'Reveal · wireframe', 'Same smooth tube underneath, but the edge now looks like bark.', badge(wire(fit(hewn), lp), f"{met['alpha_renders']['hewn']['trunk_quads']:,} quads", SKY)),
 ('0:40', '2D · how', 'For each pixel at the edge: does the line of sight hit bark, or slip past into the fog?', puppet(True)),
 ('0:48', 'Proof', 'Next to the real thing...', img('frame3b_same_edge_hewn_vs_real.jpg').resize((PW, PH), Image.LANCZOS)),
 ('0:52', 'Measured', '...about three times closer to the real edge.', numbers()),
 ('0:56', 'Honest limit', 'Up close, real geometry still bites deeper. For everything else, this is free.', honest()),
 ('1:02', 'Payoff', 'A whole forest of honest edges, on a light mesh.', badge(fit(hook), 'TO RENDER: all trunks Hewn + orbit', MUTED)),
 ('1:08', 'One click', 'One button in Blender.', todo('your screen recording')),
 ('1:13', 'CTA', "It's free. Link below.", card([('Free', None), ('.', SKY)], 'amsy3d.gumroad.com/l/hewn  ·  github')),
]

# ---------- sheet ----------
COLS, GAP, M, TXT = 4, 28, 60, 120
rows = (len(boards) + COLS - 1) // COLS
W = M * 2 + COLS * PW + (COLS - 1) * GAP
H = 180 + rows * (PH + TXT + GAP)
sheet = Image.new('RGB', (W, H), BASALT); d = ImageDraw.Draw(sheet)
d.text((M, 50), 'This Tree Is Lying to You', font=font(HB, 64), fill=CHALK)
d.text((M + 900, 76), 'storyboard · ~80 s · Hewn, free Blender add-on', font=font(HM, 24), fill=MUTED)
ft, fb, fv = font(HMS, 20), font(HB, 26), font(HM, 18)
def wrap(t, f, w):
    out, cur = [], ''
    for word in t.split():
        if d.textlength(cur + ' ' + word, font=f) > w and cur: out.append(cur); cur = word
        else: cur = (cur + ' ' + word).strip()
    return out + [cur]
for i, (t, beat, vo, im) in enumerate(boards):
    r, c = divmod(i, COLS); x = M + c * (PW + GAP); y = 160 + r * (PH + TXT + GAP)
    sheet.paste(im, (x, y))
    d.text((x, y + PH + 12), t, font=ft, fill=SKY if 'Hewn' in beat or beat in ('Second hook', 'Proof', 'Payoff') else MUTED)
    d.text((x + 80, y + PH + 8), beat, font=fb, fill=CHALK)
    for j, line in enumerate(wrap('“' + vo + '”', fv, PW)[:3]):
        d.text((x, y + PH + 46 + j * 24), line, font=fv, fill=MUTED)
sheet.save(OUT + 'storyboard_tree.jpg', quality=90)
for i, (t, beat, vo, im) in enumerate(boards):
    im.save(OUT + f'p{i+1:02d}_{t.replace(":", "")}.jpg', quality=90)
print(W, H)
