"""Drawing kit of the explainer diagrams : Hewn palette (DESIGN.md), the site's fonts, easing, a thin skia wrapper, an
ffmpeg writer and the beat log. Everything is drawn in screen pixels : geometry is transformed with numpy before it
reaches skia, so strokes keep their width whatever the zoom.
"""
import json
import math
import os
import subprocess

import numpy as np
import skia

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, 'fonts')

# ------------------------------------------------------------------------ palette (DESIGN.md) + two diagram tones


def hexrgb(h):
    h = h.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


PAL = dict(
    ground='#151618', elevated='#1D1F23', surface='#272A30', rule='#343840', chalk='#F2F3F5', muted='#B8BCC4',
    oxide='#A83E1A', oxide_deep='#8E3212', oxide_bright='#EA855D',
    sky='#C4D6E8',  # the one tone the brand has no name for : sky seen through the edge, pale and cool
    slate='#7B818C',  # between muted and rule, for secondary linework
)
RGB = {k: hexrgb(v) for k, v in PAL.items()}


def C(name_or_rgb, a=1.0):
    """skia colour int from a palette name / '#rrggbb' / (r, g, b), alpha 0..1."""
    if isinstance(name_or_rgb, str):
        rgbv = RGB[name_or_rgb] if name_or_rgb in RGB else hexrgb(name_or_rgb)
    else:
        rgbv = tuple(int(round(float(x))) for x in name_or_rgb)
    return skia.ColorSetARGB(int(round(max(0.0, min(1.0, a)) * 255)), *[max(0, min(255, int(v))) for v in rgbv])


def mix(c0, c1, t):
    a = np.array(RGB[c0] if isinstance(c0, str) else c0, float)
    b = np.array(RGB[c1] if isinstance(c1, str) else c1, float)
    return tuple(a + (b - a) * t)


# ------------------------------------------------------------------------ easing


def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def lerp(a, b, t):
    return a + (b - a) * t


def bezier(x1, y1, x2, y2):
    """CSS cubic-bezier easing."""
    def f(x):
        x = clamp01(x)
        if x in (0.0, 1.0):
            return x
        t = x
        for _ in range(8):  # Newton
            cx = 3 * x1 * t * (1 - t) ** 2 + 3 * x2 * t * t * (1 - t) + t ** 3 - x
            d = 3 * x1 * (1 - t) ** 2 + 6 * (x2 - x1) * t * (1 - t) + 3 * (1 - x2) * t * t
            if abs(d) < 1e-6:
                break
            t = clamp01(t - cx / d)
        return 3 * y1 * t * (1 - t) ** 2 + 3 * y2 * t * t * (1 - t) + t ** 3
    return f


IN_OUT = bezier(0.65, 0.0, 0.35, 1.0)  # slow start, slow end (camera moves, the unroll)
SOFT_IO = bezier(0.45, 0.0, 0.25, 1.0)
OUT = bezier(0.16, 1.0, 0.3, 1.0)  # quick start, long settle (things arriving)
IN = bezier(0.7, 0.0, 0.84, 0.0)  # slow start, quick end (things leaving)
LINEAR = lambda x: clamp01(x)  # noqa: E731


def seg(t, t0, t1, ease=IN_OUT):
    """Progress 0..1 of a move that runs from t0 to t1 (seconds)."""
    if t1 <= t0:
        return 1.0 if t >= t1 else 0.0
    return ease(clamp01((t - t0) / (t1 - t0)))


def back_out(x, s=2.2):
    """Overshoots 1 then settles : the 'tap' pop."""
    x = clamp01(x) - 1.0
    return x * x * ((s + 1) * x + s) + 1.0


def pulse(t, t0, dur):
    """0..1..0 bump (sin^2) between t0 and t0+dur."""
    x = (t - t0) / dur
    return math.sin(math.pi * x) ** 2 if 0 <= x <= 1 else 0.0


# ------------------------------------------------------------------------ fonts


class Fonts:
    _tf = {}
    _cache = {}
    FILES = dict(display='BricolageGrotesque-Bold.ttf', display_x='BricolageGrotesque-ExtraBold.ttf',
                 ui='SourceSans3-SemiBold.ttf', ui_reg='SourceSans3-Regular.ttf', ui_bold='SourceSans3-Bold.ttf',
                 ui_it='SourceSans3Italic-Italic.ttf', mono='JetBrainsMono-Regular.ttf', mono_b='JetBrainsMono-SemiBold.ttf')

    @classmethod
    def get(cls, name, size):
        key = (name, round(size, 2))
        if key not in cls._cache:
            if name not in cls._tf:
                cls._tf[name] = skia.Typeface.MakeFromFile(os.path.join(FONT_DIR, cls.FILES[name]))
            f = skia.Font(cls._tf[name], size)
            f.setSubpixel(True)
            f.setEdging(skia.Font.Edging.kSubpixelAntiAlias)
            f.setHinting(skia.FontHinting.kNone)
            f.setLinearMetrics(True)
            cls._cache[key] = f
        return cls._cache[key]


# ------------------------------------------------------------------------ canvas wrapper


class Gfx:
    def __init__(self, w, h, scale=1.0):
        """Logical size w x h; 'scale' < 1 renders a smaller preview of the same drawing."""
        self.w, self.h, self.scale = w, h, scale
        self.surface = skia.Surface(int(round(w * scale)), int(round(h * scale)))
        self.c = self.surface.getCanvas()
        self.c.scale(scale, scale)

    # paints
    @staticmethod
    def stroke(col, width, cap='round', join='round', dash=None, blur=0.0):
        p = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=float(width), Color=col)
        p.setStrokeCap({'round': skia.Paint.kRound_Cap, 'butt': skia.Paint.kButt_Cap, 'square': skia.Paint.kSquare_Cap}[cap])
        p.setStrokeJoin({'round': skia.Paint.kRound_Join, 'miter': skia.Paint.kMiter_Join, 'bevel': skia.Paint.kBevel_Join}[join])
        if dash:
            p.setPathEffect(skia.DashPathEffect.Make(list(dash), 0.0))
        if blur:
            p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
        return p

    @staticmethod
    def fill(col, blur=0.0):
        p = skia.Paint(AntiAlias=True, Style=skia.Paint.kFill_Style, Color=col)
        if blur:
            p.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, blur))
        return p

    def clear(self, col):
        self.c.clear(col)

    @staticmethod
    def path(pts, closed=False):
        return skia.Path.Polygon([skia.Point(float(x), float(y)) for x, y in pts], closed)

    def polyline(self, pts, col, width, **kw):
        if len(pts) < 2:
            return
        self.c.drawPath(self.path(pts), self.stroke(col, width, **kw))

    def polygon(self, pts, col, blur=0.0):
        if len(pts) < 3:
            return
        self.c.drawPath(self.path(pts, True), self.fill(col, blur))

    def line(self, p0, p1, col, width, **kw):
        self.c.drawLine(float(p0[0]), float(p0[1]), float(p1[0]), float(p1[1]), self.stroke(col, width, **kw))

    def circle(self, c, r, col, blur=0.0):
        if r > 0:
            self.c.drawCircle(float(c[0]), float(c[1]), float(r), self.fill(col, blur))

    def ring(self, c, r, col, width, **kw):
        if r > 0:
            self.c.drawCircle(float(c[0]), float(c[1]), float(r), self.stroke(col, width, **kw))

    def rect(self, x, y, w, h, col, radius=0.0):
        r = skia.Rect.MakeXYWH(float(x), float(y), float(w), float(h))
        if radius > 0:
            self.c.drawRoundRect(r, radius, radius, self.fill(col))
        else:
            self.c.drawRect(r, self.fill(col))

    def rect_stroke(self, x, y, w, h, col, width, radius=0.0):
        r = skia.Rect.MakeXYWH(float(x), float(y), float(w), float(h))
        p = self.stroke(col, width, join='miter')
        if radius > 0:
            self.c.drawRoundRect(r, radius, radius, p)
        else:
            self.c.drawRect(r, p)

    def text(self, s, x, y, font, col, anchor='l', tracking=0.0):
        """Baseline at y. anchor l / c / r. 'tracking' in px between glyphs."""
        if tracking:
            glyphs = font.textToGlyphs(s)
            widths = font.getWidths(glyphs)
            total = sum(widths) + tracking * (len(widths) - 1)
            x0 = x - (total / 2 if anchor == 'c' else total if anchor == 'r' else 0)
            blob = skia.TextBlob.MakeFromPosTextH(s.encode('utf-8'), [x0 + sum(widths[:i]) + tracking * i for i in range(len(widths))], y, font) \
                if False else None
            xx = x0
            p = skia.Paint(AntiAlias=True, Color=col)
            for ch, wd in zip(s, widths):
                self.c.drawString(ch, float(xx), float(y), font, p)
                xx += wd + tracking
            return total
        w = font.measureText(s)
        x0 = x - (w / 2 if anchor == 'c' else w if anchor == 'r' else 0)
        self.c.drawString(s, float(x0), float(y), font, skia.Paint(AntiAlias=True, Color=col))
        return w

    def text_width(self, s, font):
        return font.measureText(s)

    def vertices_strip(self, top, bottom, top_cols, bottom_cols):
        """Triangle strip between two polylines with a colour per vertex (ints)."""
        n = len(top)
        pos = np.empty((2 * n, 2), np.float32)
        pos[0::2], pos[1::2] = top, bottom
        cols = [0] * (2 * n)
        cols[0::2], cols[1::2] = list(top_cols), list(bottom_cols)
        v = skia.Vertices.MakeCopy(skia.Vertices.kTriangleStrip_VertexMode, [skia.Point(float(x), float(y)) for x, y in pos], None, cols)
        self.c.drawVertices(v, skia.Paint(AntiAlias=True), skia.BlendMode.kDst)

    def linear_gradient_line(self, p0, p1, col0, col1, width, cap='round'):
        shader = skia.GradientShader.MakeLinear([(float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1]))], [col0, col1])
        p = self.stroke(col0, width, cap=cap)
        p.setShader(shader)
        p.setAlpha(255)  # a shader is modulated by the paint's alpha : the gradient carries the fade
        self.c.drawLine(float(p0[0]), float(p0[1]), float(p1[0]), float(p1[1]), p)

    def additive(self):
        """Context for additive glows : returns a paint modifier."""
        return skia.BlendMode.kPlus

    def clip_rect(self, x, y, w, h):
        self.c.save()
        self.c.clipRect(skia.Rect.MakeXYWH(float(x), float(y), float(w), float(h)), doAntiAlias=True)

    def restore(self):
        self.c.restore()

    def bgra(self):
        """Pixels as a (h, w, 4) uint8 BGRA array (premultiplied, opaque here)."""
        return np.ascontiguousarray(self.surface.makeImageSnapshot().toarray())

    def save_png(self, path):
        self.surface.makeImageSnapshot().save(path, skia.kPNG)


# ------------------------------------------------------------------------ video + beats


class Writer:
    """H.264 (yuv420p, BT.709, CRF), through an ffmpeg pipe."""

    def __init__(self, path, w, h, fps, crf=15, preset='slow', tune='animation', extra=()):
        self.path, self.w, self.h, self.fps = path, w, h, fps
        cmd = ['ffmpeg', '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'bgra', '-s', f'{w}x{h}', '-r', str(fps), '-i', '-',
               '-vf', 'scale=out_color_matrix=bt709:out_range=tv:flags=lanczos,format=yuv420p',
               '-c:v', 'libx264', '-preset', preset, '-crf', str(crf), '-profile:v', 'high', '-pix_fmt', 'yuv420p',
               '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
               '-movflags', '+faststart']
        if tune:
            cmd += ['-tune', tune]
        cmd += list(extra) + [path]
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    def write(self, gfx):
        self.proc.stdin.write(gfx.bgra().tobytes())

    def close(self):
        self.proc.stdin.close()
        rc = self.proc.wait()
        if rc != 0:
            raise RuntimeError(f'ffmpeg failed ({rc})')


class Beats:
    """Frame-accurate log of the sound beats : 'tap' (a line of sight lands on stone), 'whoosh' (one slips past) and the
    other cues (cut, zoom, label)."""

    def __init__(self, fps):
        self.fps = fps
        self.items = []

    def add(self, kind, t, **info):
        self.items.append(dict(kind=kind, time=round(float(t), 4), frame=int(round(float(t) * self.fps)), **info))

    def dump(self, path, **extra):
        items = sorted(self.items, key=lambda d: (d['frame'], d['kind']))
        out = dict(fps=self.fps, **extra)
        out['taps'] = [i for i in items if i['kind'] == 'tap']
        out['whooshes'] = [i for i in items if i['kind'] == 'whoosh']
        out['cues'] = [i for i in items if i['kind'] not in ('tap', 'whoosh')]
        with open(path, 'w') as f:
            json.dump(out, f, indent=1)
        return out
