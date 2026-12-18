#!/usr/bin/env python3
"""Caption treatment of the new look ("precise and cinematic"), PIL reference implementation.

The same treatment as the headlines of the diagram pages (hf2d/STYLE3.md) : Bricolage Grotesque Bold, sentence case, chalk, one accent word, no outline,
a soft two-layer shadow only, an entrance of fade + a short slide up with ease-out (power3), no overshoot, no shake.

    from caption3 import Caption3
    cap = Caption3(1920, 1080)
    cap.set([("One is ", None), ("a tube", ACCENT_ORDINARY), (".", None)], t0=12.4, t1=15.0)       # words : (text, colour or None = chalk)
    frame = cap.draw(frame_rgb_image, t)                                                              # returns the frame with the caption composed on it

    # or, as a drop-in for the rough cut builder's draw_caption (t_rel = seconds since the caption appeared) :
    from caption3 import draw_caption3, ACCENT_ORDINARY
    frame = draw_caption3(frame, [("One is", None), ("a tube", ACCENT_ORDINARY), (".", None)], t_rel, dur=2.4, centre_y=905)

usage as a script : python3 caption3.py [base.jpg out.png]   ->  the style sample (default : explainer/stills/hero_post_hewn.jpg -> out/style3_caption.png)

All sizes are given for a frame whose short side is 1080 px (1920x1080 or 1080x1920) and scale with the short side (3840x2160 doubles everything).  A vertical gets
the same type size ; its default baseline is at 76 % of the height instead of 86.7 %.  Caption3(w, h, size=..., baseline=...) overrides both.
"""
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_BOLD = os.path.join(HERE, '..', 'fonts', 'BricolageGrotesque-Bold.ttf')

# palette (DESIGN.md "Stone Archive" + the brief)
CHALK = (0xF2, 0xF3, 0xF5)
ACCENT_ORDINARY = (0xEA, 0x85, 0x5D)     # iron-oxide bright : the fake / ordinary accent
ACCENT_HEWN = (0x8F, 0xC6, 0xE8)         # cool sky : the Hewn / real accent
BASALT_DEEP = (0x0B, 0x0C, 0x0E)         # scrim colour
SHADOW_RGB = (0x08, 0x09, 0x0A)

# ---- the spec (1080p values) -------------------------------------------------------------------------------------------------------------------------------
SIZE = 84                                 # px, headline / caption size
TRACKING = -0.025                         # em (DESIGN.md display tracking)
LINE_HEIGHT = 1.1                         # x size, when a caption has two lines
BASELINE = 936                            # px from the top, 1920x1080 : baseline of the (last) line, i.e. 86.7 % of the frame height
BASELINE_PORTRAIT = 0.76                  # 1080x1920 : 76 % of the frame height
SHADOWS = [                               # (dy px, sigma px, alpha)   CSS equivalent : text-shadow 0 2px 4px rgba(8,9,10,.55), 0 6px 28px rgba(8,9,10,.5)
    (2.0, 2.0, 0.55),
    (6.0, 14.0, 0.50),
]
SCRIM = (0.52, 0.72)                      # bottom scrim for bright footage : from 52 % of the height (alpha 0) to the bottom (alpha 0.72), smoothstep, colour #0B0C0E
T_IN = 0.32                               # s, entrance of one word : fade + slide, power3.out
SLIDE_IN = 14.0                           # px (from below)
STAGGER = 0.07                            # s between words
T_OUT = 0.24                              # s, exit : fade, power2.inOut, drifting up
SLIDE_OUT = 6.0                           # px (upwards)


def power3_out(u):
    u = min(1.0, max(0.0, u))
    return 1.0 - (1.0 - u) ** 3


def power2_in_out(u):
    u = min(1.0, max(0.0, u))
    return 2 * u * u if u < 0.5 else 1 - 2 * (1 - u) ** 2


def smoothstep(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


class Caption3:
    def __init__(self, width=1920, height=1080, size=None, baseline=None, scrim=None, font_path=FONT_BOLD):
        self.W, self.H = width, height
        k = min(width, height) / 1080.0                       # the spec is for the short side = 1080 px : 1920x1080 and 1080x1920 both get k = 1, 3840x2160 gets 2
        self.k = k
        self.size = size if size is not None else SIZE * k
        # landscape : baseline at 86.7 % of the height (936 px of 1080) ; portrait : 76 % (clear of the platforms' bottom UI)
        self.baseline = baseline if baseline is not None else (BASELINE / 1080.0 if width >= height else BASELINE_PORTRAIT) * height
        self.scrim = scrim                          # None = off ; True = default scrim ; or (y0_frac, alpha)
        self.font = ImageFont.truetype(font_path, int(round(self.size)), layout_engine=ImageFont.Layout.RAQM)
        self.words = []
        self.t0 = 0.0
        self.t1 = 1e9

    # ---- layout : glyph by glyph with the font's kerning and the tracking (CSS letter-spacing equivalent) ------------------------------------------------
    def _advance(self, a, b=None):
        f = self.font
        adv = f.getlength(a)
        if b is not None:
            adv += f.getlength(a + b) - f.getlength(a) - f.getlength(b)      # kerning of the pair
        return adv + TRACKING * self.size

    def _layout(self, text):
        xs, x = [], 0.0
        for i, ch in enumerate(text):
            xs.append(x)
            x += self._advance(ch, text[i + 1] if i + 1 < len(text) else None)
        return xs, x

    def set(self, words, t0=0.0, t1=1e9, lines=None):
        """words : [(text, colour|None), ...] on one line, or lines=[[...], [...]] for two lines. Entrance of word i at t0 + i * STAGGER (spaces are not words)."""
        self.t0, self.t1 = t0, t1
        rows = lines if lines is not None else [words]
        self.words = []
        n_rows = len(rows)
        wi = 0
        for r, row in enumerate(rows):
            full = ''.join(w[0] for w in row)
            xs, total = self._layout(full)
            total -= TRACKING * self.size                   # no trailing tracking
            x0 = (self.W - total) / 2.0
            y = self.baseline - (n_rows - 1 - r) * LINE_HEIGHT * self.size
            pos = 0
            for text, col in row:
                for tok in _split_keep(text):
                    if tok.strip():
                        self.words.append(self._word_layer(tok, col or CHALK, x0 + xs[pos], y, wi))
                        wi += 1
                    pos += len(tok)
        return self

    def _word_layer(self, tok, col, x, y, idx):
        """one word, pre-rendered once : a text layer and its shadows, as RGBA tiles anchored at (x, y) (baseline-left)."""
        pad = int(self.size * 0.9)
        xs, total = self._layout(tok)
        w = int(math.ceil(total + 2 * pad)), int(math.ceil(self.size * 1.6 + 2 * pad))
        ox = x - pad
        oy = y - self.size * 1.15 - pad
        ix, iy = int(math.floor(ox)), int(math.floor(oy))
        fx, fy = ox - ix, oy - iy                            # sub-pixel remainder, kept so that the word sits where the whole line says
        mask = Image.new('L', w, 0)
        d = ImageDraw.Draw(mask)
        for i, ch in enumerate(tok):
            d.text((pad + xs[i] + fx, self.size * 1.15 + pad + fy), ch, font=self.font, fill=255, anchor='ls')
        out = Image.new('RGBA', w, (0, 0, 0, 0))
        for dy, sigma, alpha in SHADOWS:
            sh = mask.filter(ImageFilter.GaussianBlur(sigma * self.k))
            sh = sh.point(lambda v, a=alpha: int(v * a))
            sh = Image.merge('RGBA', (Image.new('L', w, SHADOW_RGB[0]), Image.new('L', w, SHADOW_RGB[1]), Image.new('L', w, SHADOW_RGB[2]), sh))
            shifted = Image.new('RGBA', w, (0, 0, 0, 0))
            shifted.paste(sh, (0, int(round(dy * self.k))))
            out = Image.alpha_composite(out, shifted)
        txt = Image.merge('RGBA', (Image.new('L', w, col[0]), Image.new('L', w, col[1]), Image.new('L', w, col[2]), mask))
        out = Image.alpha_composite(out, txt)
        return {'img': out, 'pos': (ix, iy), 'idx': idx}

    # ---- one frame --------------------------------------------------------------------------------------------------------------------------------------
    def alpha_offset(self, idx, t):
        a_in = power3_out((t - self.t0 - idx * STAGGER) / T_IN)
        a_out = 1.0 - power2_in_out((t - self.t1) / T_OUT)
        return a_in * a_out, (1 - a_in) * SLIDE_IN * self.k - (1 - a_out) * SLIDE_OUT * self.k

    def scrim_alpha(self, t):
        """the scrim follows the first word in and the last word out, so it never shows without text."""
        n = max(1, len(self.words))
        a_in = power3_out((t - self.t0) / T_IN)
        a_out = 1.0 - power2_in_out((t - self.t1) / T_OUT)
        return a_in * a_out

    def draw(self, frame, t=1e6):
        im = frame.convert('RGBA') if frame.mode != 'RGBA' else frame.copy()
        if self.scrim:
            y0f, amax = self.scrim if isinstance(self.scrim, tuple) else SCRIM
            sa = self.scrim_alpha(t)
            if sa > 0.002:
                ramp = Image.new('L', (1, self.H))
                ramp.putdata([int(255 * amax * sa * smoothstep(y0f * self.H, self.H, y)) for y in range(self.H)])
                ramp = ramp.resize((self.W, self.H))
                layer = Image.merge('RGBA', (Image.new('L', (self.W, self.H), BASALT_DEEP[0]), Image.new('L', (self.W, self.H), BASALT_DEEP[1]), Image.new('L', (self.W, self.H), BASALT_DEEP[2]), ramp))
                im = Image.alpha_composite(im, layer)
        for wl in self.words:
            a, dy = self.alpha_offset(wl['idx'], t)
            if a <= 0.002:
                continue
            tile = wl['img']
            if a < 0.999:
                tile = tile.copy()
                tile.putalpha(tile.getchannel('A').point(lambda v, a=a: int(v * a)))
            px, py = wl['pos']
            im.alpha_composite(tile, (px, int(round(py + dy))), ) if _inside(im, tile, px, int(round(py + dy))) else im.paste(tile, (px, int(round(py + dy))), tile)
        return im.convert(frame.mode if frame.mode in ('RGB', 'RGBA') else 'RGB')


def _inside(im, tile, x, y):
    return x >= 0 and y >= 0 and x + tile.width <= im.width and y + tile.height <= im.height


def _split_keep(text):
    """'One is ' -> ['One', ' ', 'is', ' '] : words and the spaces between them, in order"""
    out, cur = [], ''
    for ch in text:
        if ch == ' ':
            if cur:
                out.append(cur)
                cur = ''
            out.append(' ')
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


_CACHE = {}


def draw_caption3(frame, parts, t_rel, dur=None, centre_y=None, size=None, scrim=True):
    """Drop-in for the rough cut builder's draw_caption (same idea : the caption is a pure function of the time since it appeared).

        frame   : PIL image (RGB) of the whole frame
        parts   : [(text, colour | None), ...] one line, sentence case ; None = chalk ; a space is put between the parts, except before a part that starts with
                  punctuation, so [('One is', None), ('a tube', ACCENT_ORDINARY), ('.', None)] reads "One is a tube." with only "a tube" in the accent colour
        t_rel   : seconds since the caption appeared (the first word starts at 0)
        dur     : seconds it stays on screen before the exit starts (None = stays)
        centre_y: optional vertical centre of the caption in px (the old builder's CAP_Y = 905) ; default = the spec baseline 936
        size    : optional type size, default 84 (x min(W,H)/1080)
    Returns the frame with the caption composed.  The word tiles are rendered once and cached per (frame size, text, colours)."""
    W, H = frame.size
    key = (W, H, size, centre_y, bool(scrim), tuple((t, tuple(c) if c else None) for t, c in parts))
    cap = _CACHE.get(key)
    if cap is None:
        cap = Caption3(W, H, size=size, scrim=scrim or None)
        if centre_y is not None:
            cap.baseline = centre_y + 0.335 * cap.size                      # cap height of Bricolage Grotesque = 0.67 em : the caption's visual centre sits on centre_y
        words = [(t + (' ' if i < len(parts) - 1 and parts[i + 1][0][:1] not in '.,;:!?)' else ''), c) for i, (t, c) in enumerate(parts)]
        cap.set(words, t0=0.0, t1=dur if dur is not None else 1e9)
        _CACHE[key] = cap
    return cap.draw(frame, t_rel)


def sample(base_path, out_path, scrim=True):
    base = Image.open(base_path).convert('RGB').resize((1920, 1080), Image.LANCZOS)
    cap = Caption3(1920, 1080, scrim=scrim)
    cap.set([('One is ', None), ('a tube', ACCENT_ORDINARY), ('.', None)], t0=0.0)
    img = cap.draw(base, t=10.0)
    img.convert('RGB').save(out_path)
    return img


if __name__ == '__main__':
    src = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', '..', 'stills', 'hero_post_hewn.jpg')
    dst = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', 'out', 'style3_caption.png')
    sample(src, dst)
    print('wrote', os.path.abspath(dst))
