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

# ---------------------------------------------------------------- sound
AUD = RC / "audio"
SFX = {  # name: (file, gain dB)  -- raw loudness: whoosh -23.5, tick -28.9, shimmer -25.4, boom -17.1, clock -26.5 LUFS
    "whoosh": ("sfx_whoosh.mp3", -3.0), "whoosh_soft": ("sfx_whoosh.mp3", -11.0),
    "tick": ("sfx_tick.mp3", -2.0), "tick_soft": ("sfx_tick.mp3", -8.0),
    "shimmer": ("sfx_shimmer.mp3", 1.0), "boom": ("sfx_boom.mp3", -4.0), "boom_soft": ("sfx_boom.mp3", -12.0),
    "clock": ("sfx_clock.mp3", -1.0),
}
AMBIENT_SCENES = ("s01_hook", "s02_reveal", "s04_busted", "s08_lookagain")  # the photoreal beach shots
MUSIC_DB, AMB_DB = -9.0, 4.0
MUSIC_SKIP = 2.6  # start the bed 2.6 s in, so its drop (9.0 s into the track) lands on the reveal boom at 6.4 s

def vo_stem(plan, t0):
    """VO slices placed per scene -> out/vo_track.wav, levelled to -16 LUFS."""
    vo = AUD / "vo_full.mp3"
    inputs, filt = [], []
    for k, p in enumerate(plan):
        a, b = p["vo"]
        inputs += ["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(vo)]
        ms = int(p["vo_at"] * 1000)
        filt.append(f"[{k}:a]aresample=48000,afade=t=in:d=0.02,afade=t=out:st={b - a - 0.04:.3f}:d=0.04,adelay={ms}|{ms}[a{k}]")
    mix = "".join(f"[a{k}]" for k in range(len(plan)))
    filt.append(f"{mix}amix=inputs={len(plan)}:normalize=0,apad,atrim=0:{t0:.3f},loudnorm=I=-16:TP=-2:LRA=11,aresample=48000[vo]")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(filt),
                    "-map", "[vo]", "-ar", "48000", "-ac", "2", str(OUT / "vo_track.wav")], check=True)

def sound_cues(plan):
    """(time s, sfx name, pitch ratio) for the whole cut, from scene cuts, hand cues and the clips' beats.json."""
    st = {p["name"]: p["start"] for p in plan}
    cues = []
    add = lambda t, n, pitch=1.0: cues.append([round(t, 3), n, pitch])
    for p in plan[2:]:                                   # a whoosh into every cut (s02 gets the boom instead)
        add(p["start"] - 0.28, "whoosh")
    s = st["s01_hook"]
    for k in range(3):                                   # the 3-2-1 countdown
        add(s + 3.0 + 0.66 * k, "clock", 1.0 + 0.06 * k)
    s = st["s02_reveal"]
    add(s + 1.40, "boom")                                # "Two are fake."
    add(s + 4.05, "tick"); add(s + 6.55, "tick")         # caption beats
    add(s + 9.0, "tick"); add(s + 11.0, "shimmer")       # 8 thousand / 6 million triangles
    add(s + 16.45, "shimmer")                            # "And it's free."
    s = st["s03_heightmap"]
    add(s + 0.7, "tick_soft"); add(s + 1.1, "tick_soft", 1.12)
    add(s + 3.3, "tick", 1.15); add(s + 4.5, "tick", 0.85)   # white is high / black is deep
    s = st["s04_busted"]
    add(s + 4.6, "boom_soft"); add(s + 4.6, "tick")      # freeze on the smooth edge
    add(s + 5.7, "whoosh_soft"); add(s + 5.8, "shimmer") # swap to real geometry
    s = st["s08_lookagain"]
    add(s + 3.25, "shimmer"); add(s + 5.4, "tick")
    s = st["s10_goodtoknow"]
    add(s + 0.4, "tick_soft")
    s = st["s11_getit"]
    add(s + 0.35, "boom_soft"); add(s + 0.35, "shimmer"); add(s + 1.0, "tick_soft"); add(s + 2.6, "tick_soft")
    cuts = [p["start"] for p in plan]
    for scene_name, fname in (("s05_why", "hero3_busted"), ("s06_fix", "hero3_fix"), ("s07_pixels", "hero3_pixels")):
        f = CLIPS / f"{fname}.beats.json"
        if not f.exists():
            continue
        s, n_pix = st[scene_name], 0
        for b in json.load(open(f))["beats"]:
            t, kind, lab = s + b["t"], b["kind"], b.get("label", "")
            if kind == "whoosh":
                if min(abs(t - c) for c in cuts) > 0.5:
                    add(t, "whoosh_soft")
            elif kind == "word":
                add(t, "tick_soft")
            elif kind == "tap":
                add(t, "tick")
            elif kind == "sparkle":
                add(t, "shimmer")
            elif kind == "pixel":
                if "sky" in lab and scene_name == "s06_fix":
                    add(t, "shimmer")
                else:                                     # a run of pixels: ticks that climb in pitch
                    add(t, "tick_soft" if scene_name == "s05_why" else "tick", round(1.0 + 0.06 * n_pix, 3))
                    n_pix += 1
        if scene_name == "s07_pixels":
            add(s + 3.3, "shimmer")                       # the whole edge has moved in
    cues.sort()
    return cues

def _loudnorm(args_in, chain, target):
    """Two-pass loudnorm: measure, then apply linearly."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-y", *args_in, "-filter_complex",
                        chain + f",loudnorm=I={target}:TP=-1.5:LRA=11:print_format=json[o]", "-map", "[o]", "-f", "null", "-"],
                       capture_output=True, text=True, check=True)
    m = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
    return (f",loudnorm=I={target}:TP=-1.5:LRA=11:linear=true:measured_I={m['input_i']}:measured_TP={m['input_tp']}"
            f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}")

SR = 48000

def _decode(path):
    """any audio file -> float32 stereo array (n, 2) at 48 kHz."""
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.float32).reshape(-1, 2).copy()

def _db(x):
    return 10 ** (x / 20)

def _ramp(n, spans, f=0.6):
    t = np.arange(n) / SR
    g = np.zeros(n, np.float32)
    for a, b in spans:
        g = np.maximum(g, np.clip(np.minimum((t - a) / f, (b - t) / f), 0, 1))
    return g

def _duck_env(vo, n, hold=0.25, att=0.08, rel=0.45):
    """0..1 envelope that is 1 while the VO speaks (50 ms RMS gate, hold, attack/release smoothing)."""
    hop = SR // 100
    mono = vo[:, 0] if vo.ndim == 2 else vo
    frames = len(mono) // hop
    rms = np.sqrt(np.mean(mono[:frames * hop].reshape(frames, hop) ** 2, axis=1) + 1e-12)
    on = (20 * np.log10(rms) > -42).astype(np.float32)
    k = int(hold * 100)
    on = np.array([on[max(0, i - k):i + 1].max() for i in range(frames)], np.float32)  # hold
    env = np.zeros(frames, np.float32); e = 0.0
    ca, cr = 1 - math.exp(-1 / (att * 100)), 1 - math.exp(-1 / (rel * 100))
    for i in range(frames):
        e += (on[i] - e) * (ca if on[i] > e else cr)
        env[i] = e
    full = np.interp(np.arange(n) / hop, np.arange(frames), env).astype(np.float32)
    return full

def _write(path, x):
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s24le", str(path)], input=np.ascontiguousarray(x, np.float32).tobytes(), check=True)

def mix_audio(t0, cues):
    """VO + music bed ducked under the VO + beach ambience under the photoreal shots + SFX -> out/mix.wav (-14 LUFS)."""
    n = int(round(t0 * SR))
    fit = lambda x: np.pad(x, ((0, max(0, n - len(x))), (0, 0)))[:n]
    vo = fit(_decode(OUT / "vo_track.wav"))
    # music: skip the first MUSIC_SKIP s, -9 dB, ducked a further 7 dB while the VO speaks, 0.4 s fade in, 3 s fade out at the end
    mus = fit(_decode(AUD / "music_bed.mp3")[int(MUSIC_SKIP * SR):]) * _db(MUSIC_DB)
    duck = _duck_env(vo, n)
    t = np.arange(n) / SR
    mus *= (1 - (1 - _db(-7)) * duck)[:, None]
    mus *= np.clip(t / 0.4, 0, 1)[:, None] * np.clip((t0 - t) / 3.0, 0, 1)[:, None]
    # ambience: the 20 s loop tiled with a 1 s crossfade, on during the photoreal scenes
    loop = _decode(AUD / "amb_beach.mp3"); xf = SR
    amb = loop.copy()
    while len(amb) < n:
        w = np.linspace(0, 1, xf, dtype=np.float32)[:, None]
        amb = np.concatenate([amb[:-xf], amb[-xf:] * (1 - w) + loop[:xf] * w, loop[xf:]])
    amb = amb[:n] * _db(AMB_DB) * _ramp(n, AMB_SPANS)[:, None]
    # sfx
    sfx = np.zeros((n, 2), np.float32)
    cache = {}
    for tc, name, pitch in cues:
        f, gain = SFX[name]
        if f not in cache:
            cache[f] = _decode(AUD / f)
        x = cache[f]
        if pitch != 1.0:  # varispeed: higher pitch, shorter
            idx = np.arange(0, len(x) - 1, pitch)
            x = np.stack([np.interp(idx, np.arange(len(x)), x[:, c]) for c in (0, 1)], 1)
        i0 = int(tc * SR)
        if i0 >= n:
            continue
        seg = x[:n - i0] * _db(gain)
        sfx[i0:i0 + len(seg)] += seg
    for nm, x in (("vo", vo), ("music", mus), ("amb", amb), ("sfx", sfx)):
        _write(OUT / f"stem_{nm}.wav", x)
    pre = OUT / "mix_pre.wav"
    _write(pre, vo + mus + amb + sfx)
    ln = _loudnorm(["-i", str(pre)], "[0:a]anull", -14)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(pre), "-filter_complex", "[0:a]anull" + ln + ",aresample=48000[o]",
                    "-map", "[o]", "-ar", "48000", "-c:a", "pcm_s24le", str(OUT / "mix.wav")], check=True)
    pre.unlink()

AMB_SPANS = []
def _merge(spans):
    out = []
    for a, b in spans:
        if out and a <= out[-1][1] + 1e-6:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out
def _amb_spans(t0):
    return AMB_SPANS

def _smooth_gate(spans, f=0.6):
    """volume expression: 1 inside each span with linear f-second ramps, 0 outside."""
    parts = [f"clip(min((t-{a:.2f})/{f},({b:.2f}-t)/{f}),0,1)" for a, b in spans]
    return "max(" * (len(parts) - 1) + parts[0] + "".join(f",{p})" for p in parts[1:]) if parts else "0"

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
    AMB_SPANS[:] = _merge([(p['start'], p['start'] + p['dur']) for p in plan if p['name'] in AMBIENT_SCENES])
    vo_stem(plan, t0)
    cues = sound_cues(plan)
    mix_audio(t0, cues)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(OUT / "video_only.mp4"), "-i", str(OUT / "mix.wav"),
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
                    str(OUT / "hewn_roughcut.mp4")], check=True)
    (OUT / "sound_cues.json").write_text(json.dumps(cues, indent=1))
    (OUT / "edl.json").write_text(json.dumps(dict(total=round(t0, 3), scenes=plan), indent=1))
    print("total", round(t0, 2), "s")

if __name__ == "__main__":
    main()
