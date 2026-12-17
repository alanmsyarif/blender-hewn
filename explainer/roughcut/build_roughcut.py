"""Rough cut (animatic) of the Hewn explainer, in the "precise and cinematic" look
(explainer/diagrams/hf2d/STYLE3.md).

Stills get slow camera moves and the style3 captions (caption3.py); the diagram scenes are the
HyperFrames clips (hero3_*.mp4, falling back to the older clips while those are rendering).
The temporary ElevenLabs VO is cut per scene from audio/vo_full.mp3, using word timings from an
ElevenLabs Scribe transcript (the scene windows below).

    python explainer/roughcut/build_roughcut.py   -> explainer/roughcut/out/hewn_roughcut.mp4
"""
import json, math, subprocess, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
RC = ROOT / "explainer" / "roughcut"
OUT = RC / "out"; SEG = OUT / "seg"
STILLS = ROOT / "explainer" / "stills"
CLIPS = ROOT / "explainer" / "diagrams" / "out"
FONTS = ROOT / "explainer" / "diagrams" / "fonts"
TEX = ROOT / "work" / "ph" / "rustic_stone_wall_02"
sys.path.insert(0, str(ROOT / "explainer" / "diagrams" / "hf2d"))
from caption3 import draw_caption3, ACCENT_ORDINARY as ORANGE, ACCENT_HEWN as SKYT  # noqa: E402

W, H, FPS = 1920, 1080, 30
CHALK = (242, 243, 245); MUTED = (184, 188, 196)

def bold(size):
    return ImageFont.truetype(str(FONTS / "BricolageGrotesque-Bold.ttf"), size)

def mono(size):
    return ImageFont.truetype(str(FONTS / "JetBrainsMono-Regular.ttf"), size)

def clamp(x):
    return min(max(x, 0.0), 1.0)

def p3(x):  # power3.out
    return 1 - (1 - clamp(x)) ** 3

def inout(x):  # cubic in-out, for the camera
    x = clamp(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2

# ---------------------------------------------------------------- ground (basalt, vignette, static grain)
def _ground():
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - 0.46 * H) / (H / 2)) ** 2) / math.sqrt(2)
    v = np.clip((r - 0.38) / 0.62, 0, 1) * 0.36
    base = np.array([29, 31, 35], np.float32) * (1 - v[..., None]) + np.array([8, 9, 10], np.float32) * v[..., None]
    base = base + np.random.default_rng(7).normal(0, 3.0, (H, W, 1)).astype(np.float32)
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")

GROUND = _ground()

_SCRIM = None
def scrim(fr, a):
    """bottom scrim of the caption spec (#0B0C0E, 52 % -> 0.72), for labels over bright footage."""
    global _SCRIM
    if _SCRIM is None:
        y = np.linspace(0, 1, H)
        u = np.clip((y - 0.52) / 0.48, 0, 1); u = u * u * (3 - 2 * u) * 0.72
        al = np.repeat((u * 255).astype(np.uint8)[:, None], W, 1)
        _SCRIM = Image.merge("RGBA", [Image.new("L", (W, H), c) for c in (11, 12, 14)] + [Image.fromarray(al)])
    if a > 0.01:
        m = _SCRIM.copy(); m.putalpha(m.getchannel("A").point(lambda v: int(v * a)))
        fr.alpha_composite(m)

# ---------------------------------------------------------------- type helpers
def cap(fr, parts, t_rel, dur=None, scrim=True, centre_y=None, size=None):
    if t_rel < 0 or (dur is not None and t_rel > dur + 0.3):
        return fr
    out = draw_caption3(fr.convert("RGB"), parts, t_rel, dur=dur, scrim=scrim, centre_y=centre_y, size=size)
    return out.convert("RGBA")

def text_in(fr, text, xy, f, colour, t_rel, dur=None, anchor="la"):
    """fade + 14 px slide up (power3.out, 320 ms); fade out over 240 ms after dur."""
    if t_rel < 0:
        return
    a = p3(t_rel / 0.32)
    dy = 14 * (1 - a)
    if dur is not None and t_rel > dur:
        a *= 1 - clamp((t_rel - dur) / 0.24)
        dy = -6 * clamp((t_rel - dur) / 0.24)
    if a <= 0.01:
        return
    layer = Image.new("RGBA", fr.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((xy[0], xy[1] + dy + 2), text, font=f, fill=(8, 9, 10, int(140 * a)), anchor=anchor)
    d.text((xy[0], xy[1] + dy), text, font=f, fill=(*colour, int(255 * a)), anchor=anchor)
    fr.alpha_composite(layer)

def label(fr, text, xy, t_rel, colour=MUTED, dur=None, rule=True, size=26):
    """JetBrains Mono label with a thin rule under it (STYLE3 3.2)."""
    if t_rel < 0:
        return
    f = mono(size)
    text_in(fr, text, xy, f, colour, t_rel, dur)
    if rule:
        a = p3(t_rel / 0.42)
        if dur is not None and t_rel > dur:
            a *= 1 - clamp((t_rel - dur) / 0.3)
        w = f.getlength(text) + 14
        layer = Image.new("RGBA", fr.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).line((xy[0] - 7, xy[1] + size + 10, xy[0] - 7 + w * a, xy[1] + size + 10),
                                   fill=(*MUTED, int(200 * min(1, a * 1.5))), width=1)
        fr.alpha_composite(layer)

# ---------------------------------------------------------------- camera
def cam_at(keys, t):
    if t <= keys[0][0]:
        return keys[0][1:]
    for a, b in zip(keys, keys[1:]):
        if t <= b[0]:
            u = inout((t - a[0]) / max(1e-6, b[0] - a[0]))
            return tuple(a[i] + (b[i] - a[i]) * u for i in (1, 2, 3))
    return keys[-1][1:]

def view(src, cx, cy, z):
    cw, ch = src.width / z, src.height / z
    cx = min(max(cx, cw / 2), src.width - cw / 2)
    cy = min(max(cy, ch / 2), src.height - ch / 2)
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return src.resize((W, H), Image.BICUBIC, box=box).convert("RGBA")

def to_screen(x, y, cam):
    cx, cy, z = cam
    return (x - cx) * z + W / 2, (y - cy) * z + H / 2

# ---------------------------------------------------------------- encode helpers
ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS)]

def render_frames(name, dur, draw):
    n = int(round(dur * FPS))
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", *ENC, str(SEG / f"{name}.mp4")],
                         stdin=subprocess.PIPE)
    for i in range(n):
        p.stdin.write(draw(i / FPS).convert("RGB").tobytes())
    p.stdin.close(); p.wait()
    assert p.returncode == 0, name

def clip_segment(name, clip, dur):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(clip),
                    "-vf", f"scale={W}:{H},fps={FPS},tpad=stop_mode=clone:stop_duration=10",
                    "-t", f"{dur:.3f}", "-an", *ENC, str(SEG / f"{name}.mp4")], check=True)

# ---------------------------------------------------------------- assets
def load(p):
    return Image.open(p).convert("RGB")

WIDE = load(STILLS / "hero_wide_three_posts.jpg")
PLAIN = load(STILLS / "hero_post_plain.jpg")
HEWN = load(STILLS / "hero_post_hewn.jpg")
GT = load(STILLS / "hero_post_gt.jpg")

def _tex():
    diff = load(TEX / "rustic_stone_wall_02_diff_4k.jpg")
    a = np.asarray(Image.open(TEX / "rustic_stone_wall_02_disp_4k.png")).astype(np.float64)
    if a.ndim == 3:
        a = a[..., 0]
    a = (a - a.min()) / max(1e-9, a.max() - a.min())  # 16-bit height -> 0..1 for display
    disp = Image.fromarray((a * 255).astype(np.uint8)).convert("RGB")
    box = (600, 900, 2200, 2700)  # same region of both maps
    return diff.crop(box), disp.crop(box)

# ---------------------------------------------------------------- scenes
SCENES = []
def scene(name, dur, vo, off=0.2):
    def deco(fn):
        SCENES.append(dict(name=name, dur=dur, vo=vo, off=off, fn=fn))
        return fn
    return deco

@scene("s01_hook", 5.0, (0.0, 3.62))
def s01(t):
    fr = view(WIDE, 960, 540, 1.0 + 0.06 * inout(t / 5))
    fr = cap(fr, [("One of these is", None), ("fake", ORANGE), (".", None)], t - 0.25)
    for k, n in enumerate("321"):
        label(fr, n, (1800, 70), t - (3.0 + 0.66 * k), colour=CHALK, dur=0.42, rule=False, size=40)
    return fr

@scene("s02_reveal", 18.6, (3.62, 21.64))
def s02(t):
    keys = [(0, 960, 540, 1.06), (2.6, 960, 540, 1.06), (3.8, 520, 420, 2.3), (5.6, 525, 430, 2.4),
            (6.6, 962, 470, 1.55), (8.4, 962, 480, 1.6), (9.4, 960, 540, 1.0), (18.6, 960, 540, 1.04)]
    cam = cam_at(keys, t)
    fr = view(WIDE, *cam)
    fr = cap(fr, [("Two", ORANGE), ("are fake.", None)], t - 1.45, dur=1.5)
    fr = cap(fr, [("Look at that", None), ("smooth edge", ORANGE), (".", None)], t - 4.1, dur=1.6)
    fr = cap(fr, [("The middle one is", None), ("a tube", ORANGE), ("too.", None)], t - 6.6, dur=2.0)
    if 9.0 <= t < 13.4:
        scrim(fr, p3((t - 9.0) / 0.3) * (1 - clamp((t - 13.0) / 0.3)))
        for x, txt, t0, col in ((962, "8 thousand triangles", 9.0, ORANGE), (1517, "6 million triangles", 11.0, SKYT)):
            sx, sy = to_screen(x, 870, cam)
            label(fr, txt, (sx - mono(40).getlength(txt) / 2, sy), t - t0, colour=col, dur=13.0 - t0, size=40)
    fr = cap(fr, [("How does it", None), ("fool you", SKYT), ("?", None)], t - 13.3, dur=2.9)
    fr = cap(fr, [("And it's", None), ("free", SKYT), (".", None)], t - 16.5)
    return fr

@scene("s03_heightmap", 6.0, (21.64, 27.14))
def s03(t):
    diff, disp = TEXCACHE
    fr = GROUND.copy()
    tile = 700
    for k, img in enumerate((diff, disp)):
        x_end = 190 + k * 840
        a = p3((t - 0.1 - 0.35 * k) / 0.6)
        if a <= 0:
            continue
        im = img.resize((tile, int(tile * img.height / img.width)), Image.BICUBIC).crop((0, 0, tile, 560)).convert("RGBA")
        im.putalpha(int(255 * a))
        x = x_end + 40 * (1 - a)
        fr.alpha_composite(im, (int(x), 190))
        ImageDraw.Draw(fr).rectangle((x - 1, 189, x + tile, 190 + 560), outline=(*CHALK, int(150 * a)), width=2)
    label(fr, "colour", (190, 140), t - 0.7)
    label(fr, "height map", (1030, 140), t - 1.1)
    fr = cap(fr, [("White is", None), ("high", SKYT), (".", None)], t - 3.3, dur=1.05, scrim=False)
    fr = cap(fr, [("Black is", None), ("deep", ORANGE), (".", None)], t - 4.5, scrim=False)
    return fr

@scene("s04_busted", 7.6, (27.14, 34.36))
def s04(t):
    keys = [(0, 960, 520, 1.0), (2.9, 960, 520, 1.0), (4.0, 1150, 520, 2.6), (7.6, 1150, 520, 2.75)]
    cam = cam_at(keys, t)
    src = PLAIN if t < 5.7 else GT
    fr = view(src, *cam)
    fr = cap(fr, [("Looks deep from the front.", None)], t - 0.6, dur=2.0)
    if 4.6 <= t < 5.7:
        # freeze accent: two thin orange rules along the smooth edge
        ex, _ = to_screen(1182, 0, cam)
        a = p3((t - 4.6) / 0.3)
        lay = Image.new("RGBA", fr.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
        for dx in (-26, 26):
            d.line((ex + dx, 150, ex + dx, 150 + 650 * a), fill=(*ORANGE, 230), width=3)
        fr.alpha_composite(lay)
        if t < 4.72:
            fr.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, 50)))
        label(fr, "perfectly smooth", (ex + 50, 160), t - 4.75, colour=ORANGE)
    fr = cap(fr, [("Perfectly", None), ("smooth", ORANGE), (".", None)], t - 4.6, dur=0.9)
    if t >= 5.7:
        label(fr, "real geometry", (120, 90), t - 5.75, colour=CHALK)
        fr = cap(fr, [("Real stone", SKYT), ("doesn't look like that.", None)], t - 5.8)
    return fr

@scene("s08_lookagain", 7.2, (55.36, 61.86))
def s08(t):
    cx, cy, z = 962, 520, 1.25 + 0.05 * inout(t / 7.2)
    a, b = view(HEWN, cx, cy, z), view(GT, cx, cy, z)
    xw = int(W / 2 + 330 * math.sin(t * 1.1))
    fr = a.copy()
    fr.paste(b.crop((xw, 0, W, H)), (xw, 0))
    ImageDraw.Draw(fr).line((xw, 0, xw, H), fill=(*CHALK, 230), width=2)
    label(fr, "hewn", (xw - 120, 70), t - 0.2, colour=SKYT)
    label(fr, "real geometry", (xw + 40, 70), t - 0.35, colour=CHALK)
    fr = cap(fr, [("Same light. Same camera.", None)], t - 1.35, dur=1.7)
    fr = cap(fr, [("One is", None), ("6 million", SKYT), ("triangles.", None)], t - 3.25, dur=1.95)
    fr = cap(fr, [("One is", None), ("a tube", ORANGE), (".", None)], t - 5.4)
    return fr

def placeholder(note):
    fr = GROUND.copy()
    d = ImageDraw.Draw(fr)
    d.rectangle((120, 120, W - 120, H - 120), outline=(*MUTED, 90), width=1)
    d.text((150, 150), "placeholder: " + note, font=mono(24), fill=(*ORANGE, 220))
    return fr

@scene("s09_barrel", 7.4, (61.86, 68.76))
def s09(t):
    fr = placeholder("barrel on cobbles, Contact off -> on (scene still to render)")
    fr = cap(fr, [("And it gets", None), ("better", SKYT), (".", None)], t - 0.1, dur=2.6, scrim=False, centre_y=540)
    fr = cap(fr, [("Floating", ORANGE), ("?", None)], t - 3.1, dur=0.8, scrim=False, centre_y=540)
    fr = cap(fr, [("Sunk in.", SKYT)], t - 4.05, dur=1.4, scrim=False, centre_y=540)
    fr = cap(fr, [("No extra geometry.", None)], t - 5.7, scrim=False, centre_y=540)
    return fr

@scene("s10_goodtoknow", 8.6, (68.76, 77.14))
def s10(t):
    fr = GROUND.copy()
    text_in(fr, "Good to know", (120, 100), bold(84), CHALK, t - 0.1)
    items = [("01", "Stones carve inward, never outward.", 1.6),
             ("02", "No bending or rigged objects yet.", 4.2),
             ("03", "Tested on Windows so far.", 6.1)]
    for k, (n, line, t0) in enumerate(items):
        y = 360 + k * 170
        label(fr, n, (120, y + 14), t - t0, colour=ORANGE, rule=False, size=30)
        text_in(fr, line, (230, y), bold(60), CHALK, t - t0 - 0.05)
        a = p3((t - t0) / 0.5)
        if a > 0:
            lay = Image.new("RGBA", fr.size, (0, 0, 0, 0))
            ImageDraw.Draw(lay).line((120, y + 110, 120 + 1500 * a, y + 110), fill=(*MUTED, 70), width=1)
            fr.alpha_composite(lay)
    return fr

@scene("s11_getit", 7.0, (77.14, 81.2))
def s11(t):
    fr = GROUND.copy()
    label(fr, "placeholder: the Blender UI capture (record on your machine) goes before this card", (120, 70), 0.5, colour=ORANGE, rule=False, size=22)
    text_in(fr, "Free.", (W / 2, 330), bold(220), SKYT, t - 0.35, anchor="mm")
    text_in(fr, "amsy3d.gumroad.com/l/hewn", (W / 2, 560), mono(52), CHALK, t - 1.0, anchor="mm")
    text_in(fr, "also on github  ·  alanmsyarif/blender-hewn", (W / 2, 650), mono(28), MUTED, t - 1.7, anchor="mm")
    text_in(fr, "Hewn", (W / 2, 900), bold(72), ORANGE, t - 2.6, anchor="mm")
    return fr

def clip(primary, fallback):
    p = CLIPS / primary
    return p if p.exists() else CLIPS / fallback

CLIP_SCENES = {  # name: (clip file, duration, vo window, vo offset)
    "s05_why": (clip("hero3_busted.mp4", "hero2d_busted.mp4"), 9.9, (34.36, 43.80), 0.15),
    "s06_fix": (clip("hero3_fix.mp4", "motion3_fix.mp4"), 8.8, (43.80, 52.18), 0.15),
    "s07_pixels": (clip("hero3_pixels.mp4", "hero2d_pixels.mp4"), 6.2, (52.18, 55.36), 0.3),
}
ORDER = ["s01_hook", "s02_reveal", "s03_heightmap", "s04_busted", "s05_why", "s06_fix",
         "s07_pixels", "s08_lookagain", "s09_barrel", "s10_goodtoknow", "s11_getit"]

def main():
    global TEXCACHE
    only = set(sys.argv[1:])  # optional: render only these scene names (others reuse their segments)
    TEXCACHE = _tex()
    SEG.mkdir(parents=True, exist_ok=True)
    by = {s["name"]: s for s in SCENES}
    plan, t0 = [], 0.0
    for name in ORDER:
        redo = not only or name in only or not (SEG / f"{name}.mp4").exists()
        if name in by:
            s = by[name]
            if redo:
                print("render", name, flush=True)
                render_frames(name, s["dur"], s["fn"])
            dur, vo, off, src = s["dur"], s["vo"], s["off"], "builder"
        else:
            c, dur, vo, off = CLIP_SCENES[name]
            if redo:
                print("clip", name, c.name, flush=True)
                clip_segment(name, c, dur)
            src = c.name
        plan.append(dict(name=name, start=round(t0, 3), dur=dur, vo=vo, vo_at=round(t0 + off, 3), source=src))
        t0 += dur
    lst = SEG / "list.txt"
    lst.write_text("".join(f"file '{p['name']}.mp4'\n" for p in plan))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(OUT / "video_only.mp4")], check=True)
    vo = RC / "audio" / "vo_full.mp3"
    inputs, filt = [], []
    for k, p in enumerate(plan):
        a, b = p["vo"]
        inputs += ["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(vo)]
        ms = int(p["vo_at"] * 1000)
        filt.append(f"[{k}:a]aresample=48000,afade=t=in:d=0.02,afade=t=out:st={b - a - 0.04:.3f}:d=0.04,adelay={ms}|{ms}[a{k}]")
    mix = "".join(f"[a{k}]" for k in range(len(plan)))
    filt.append(f"{mix}amix=inputs={len(plan)}:normalize=0,apad,atrim=0:{t0:.3f},loudnorm=I=-14:TP=-1.5:LRA=11[vo]")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(filt),
                    "-map", "[vo]", "-ar", "48000", str(OUT / "vo_track.wav")], check=True)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(OUT / "video_only.mp4"), "-i", str(OUT / "vo_track.wav"),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                    str(OUT / "hewn_roughcut.mp4")], check=True)
    (OUT / "edl.json").write_text(json.dumps(dict(total=round(t0, 3), scenes=plan), indent=1))
    print("total", round(t0, 2), "s")

if __name__ == "__main__":
    main()
