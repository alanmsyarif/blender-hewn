"""Rough cut (animatic) of the Hewn explainer.

Stills get camera moves and kinetic captions drawn with PIL; the 2D scenes are
the finished HyperFrames clips. The temporary ElevenLabs VO is cut per scene from
audio/vo_full.mp3 using word timings from an ElevenLabs Scribe transcript (scene windows below).

    python explainer/roughcut/build_roughcut.py   -> explainer/roughcut/out/hewn_roughcut.mp4
"""
import json, math, subprocess, os, shutil
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

ROOT = Path(__file__).resolve().parents[2]
RC = ROOT / "explainer" / "roughcut"
OUT = RC / "out"; SEG = OUT / "seg"
STILLS = ROOT / "explainer" / "stills"
CLIPS = ROOT / "explainer" / "diagrams" / "out"
FONTS = ROOT / "explainer" / "diagrams" / "fonts"
TEX = ROOT / "work" / "ph" / "rustic_stone_wall_02"
W, H, FPS = 1920, 1080, 30

CHALK = (242, 243, 245); INK = (21, 22, 24); RUST = (234, 133, 93); SKY = (76, 195, 234)
GOLD = (255, 205, 90); BASALT = (29, 31, 35)

def font(size, w="ExtraBold"):
    return ImageFont.truetype(str(FONTS / f"BricolageGrotesque-{w}.ttf"), size)

def ease(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)

def back_out(x, s=1.9):
    x = min(max(x, 0.0), 1.0) - 1
    return x * x * ((s + 1) * x + s) + 1

# ---------------------------------------------------------------- captions
def caption_img(parts, size):
    """parts: list of (text, colour). Returns RGBA image of the caption."""
    f = font(size)
    stroke = max(4, size // 11)
    gap = int(size * 0.28)
    widths = [f.getbbox(t, stroke_width=stroke)[2] for t, _ in parts]
    tw = sum(widths) + gap * (len(parts) - 1) + stroke * 4
    th = int(size * 1.35) + stroke * 4
    im = Image.new("RGBA", (tw + 20, th + 20), (0, 0, 0, 0))
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d, ds = ImageDraw.Draw(im), ImageDraw.Draw(sh)
    x = stroke * 2
    for (t, c), w in zip(parts, widths):
        ds.text((x + 6, stroke * 2 + 8), t, font=f, fill=(0, 0, 0, 150), stroke_width=stroke, stroke_fill=(0, 0, 0, 150))
        d.text((x, stroke * 2), t, font=f, fill=c, stroke_width=stroke, stroke_fill=INK)
        x += w + gap
    sh = sh.filter(ImageFilter.GaussianBlur(4))
    return Image.alpha_composite(sh, im)

_cap_cache = {}
def draw_caption(frame, parts, size, t_rel, centre, dur=None):
    """Pop-in caption at centre=(x,y); t_rel = time since it appeared."""
    if t_rel < 0 or (dur is not None and t_rel > dur):
        return
    key = (tuple(parts), size)
    if key not in _cap_cache:
        _cap_cache[key] = caption_img(parts, size)
    im = _cap_cache[key]
    s = back_out(t_rel / 0.28)
    a = 1.0
    if dur is not None and t_rel > dur - 0.15:
        a = max(0.0, (dur - t_rel) / 0.15)
    s = max(s, 0.05)
    w, h = max(1, int(im.width * s)), max(1, int(im.height * s))
    im2 = im.resize((w, h), Image.BILINEAR)
    if a < 1:
        im2.putalpha(im2.getchannel("A").point(lambda v: int(v * a)))
    frame.alpha_composite(im2, (int(centre[0] - w / 2), int(centre[1] - h / 2)))

# ---------------------------------------------------------------- camera
def cam_at(keys, t):
    """keys: list of (t, cx, cy, zoom); eased interpolation between keys."""
    if t <= keys[0][0]:
        return keys[0][1:]
    for a, b in zip(keys, keys[1:]):
        if t <= b[0]:
            u = ease((t - a[0]) / max(1e-6, b[0] - a[0]))
            return tuple(a[i] + (b[i] - a[i]) * u for i in (1, 2, 3))
    return keys[-1][1:]

def view(src, cx, cy, z):
    cw, ch = src.width / z, src.height / z
    cx = min(max(cx, cw / 2), src.width - cw / 2)
    cy = min(max(cy, ch / 2), src.height - ch / 2)
    box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
    return src.resize((W, H), Image.BICUBIC, box=box).convert("RGBA")

def label_tag(frame, text, xy, size=30, bg=(21, 22, 24, 215), fg=CHALK):
    f = font(size, "Bold")
    b = f.getbbox(text)
    w, h = b[2] + 36, b[3] + 22
    tag = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(tag)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=h // 2, fill=bg)
    d.text((18, 8), text, font=f, fill=fg)
    frame.alpha_composite(tag, (int(xy[0] - w / 2), int(xy[1] - h / 2)))

# ---------------------------------------------------------------- encode helpers
ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS)]

def render_frames(name, dur, draw):
    n = int(round(dur * FPS))
    p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", *ENC, str(SEG / f"{name}.mp4")],
                         stdin=subprocess.PIPE)
    for i in range(n):
        fr = draw(i / FPS)
        p.stdin.write(fr.convert("RGB").tobytes())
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
CAP_Y = 905  # caption baseline centre (landscape)

# ---------------------------------------------------------------- scenes
# Each scene: name, duration, (vo_start, vo_end) in vo_full.mp3, vo offset in the scene.
SCENES = []
def scene(name, dur, vo, off=0.2):
    def deco(fn):
        SCENES.append(dict(name=name, dur=dur, vo=vo, off=off, fn=fn))
        return fn
    return deco

@scene("s01_hook", 5.0, (0.0, 3.62))
def s01(t):
    fr = view(WIDE, 960, 540, 1.0 + 0.06 * ease(t / 5))
    draw_caption(fr, [("ONE OF THESE IS", CHALK), ("FAKE.", RUST)], 104, t - 0.25, (W / 2, CAP_Y))
    for k, n in enumerate("321"):
        draw_caption(fr, [(n, GOLD)], 120, t - (3.0 + 0.66 * k), (1800, 120), dur=0.6)
    return fr

@scene("s02_reveal", 18.6, (3.62, 21.64))
def s02(t):
    keys = [(0, 960, 540, 1.06), (2.6, 960, 540, 1.06), (3.6, 520, 420, 2.4), (5.4, 520, 430, 2.5),
            (6.3, 962, 470, 1.55), (8.4, 962, 480, 1.6), (9.2, 960, 540, 1.0), (18.6, 960, 540, 1.04)]
    fr = view(WIDE, *cam_at(keys, t))
    draw_caption(fr, [("TWO", RUST), ("ARE FAKE", CHALK)], 110, t - 1.45, (W / 2, CAP_Y), dur=1.3)
    draw_caption(fr, [("SMOOTH", RUST), ("EDGE", CHALK)], 110, t - 4.5, (W / 2, CAP_Y), dur=1.3)
    draw_caption(fr, [("A TUBE", RUST), ("WITH A PICTURE ON IT", CHALK)], 92, t - 6.6, (W / 2, CAP_Y), dur=2.3)
    if t > 9.0:
        draw_caption(fr, [("8 THOUSAND", GOLD), ("TRIANGLES", CHALK)], 54, t - 9.0, (962, 940))
    if t > 11.0:
        draw_caption(fr, [("6 MILLION", GOLD)], 54, t - 11.0, (1517, 940))
    if t > 13.1:
        draw_caption(fr, [("HOW DOES IT", CHALK), ("FOOL YOU?", SKY)], 96, t - 13.1, (W / 2, 140), dur=3.2)
    if t > 16.5:
        draw_caption(fr, [("AND IT'S", CHALK), ("FREE", SKY)], 110, t - 16.5, (W / 2, 140))
    return fr

def _tex():
    diff = load(TEX / "rustic_stone_wall_02_diff_4k.jpg")
    import numpy as np
    a = np.asarray(Image.open(TEX / "rustic_stone_wall_02_disp_4k.png")).astype(np.float64)
    if a.ndim == 3:
        a = a[..., 0]
    a = (a - a.min()) / max(1e-9, a.max() - a.min())  # 16-bit height -> 0..1 for display
    disp = Image.fromarray((a * 255).astype(np.uint8)).convert("RGB")
    box = (600, 900, 2200, 2700)  # same region of both maps
    return diff.crop(box), disp.crop(box)

@scene("s03_heightmap", 6.0, (21.64, 27.14))
def s03(t):
    diff, disp = TEXCACHE
    fr = Image.new("RGBA", (W, H), (*SKY, 255))
    tile = 760
    for k, img in enumerate((diff, disp)):
        x_end = 170 + k * 820
        x = x_end + (1 - back_out((t - 0.15 - 0.45 * k) / 0.5)) * (W + 200)
        im = img.resize((tile, int(tile * img.height / img.width)), Image.BICUBIC).crop((0, 0, tile, 620))
        card = Image.new("RGBA", (tile + 20, 640), (*INK, 255)); card.paste(im, (10, 10))
        fr.alpha_composite(card, (int(x), 120))
    if t > 0.9:
        label_tag(fr, "Colour", (170 + 390, 100))
    if t > 1.4:
        label_tag(fr, "Height map", (990 + 390, 100))
    draw_caption(fr, [("WHITE = HIGH", CHALK)], 96, t - 3.3, (W / 2 - 340, CAP_Y))
    draw_caption(fr, [("BLACK = DEEP", GOLD)], 96, t - 4.45, (W / 2 + 360, CAP_Y))
    return fr

@scene("s04_busted", 7.6, (27.14, 34.36))
def s04(t):
    keys = [(0, 960, 520, 1.0), (2.9, 960, 520, 1.0), (3.9, 1150, 520, 2.6), (7.6, 1150, 520, 2.75)]
    src = PLAIN if t < 5.7 else GT
    fr = view(src, *cam_at(keys, t))
    draw_caption(fr, [("LOOKS DEEP", CHALK)], 100, t - 0.6, (W / 2, CAP_Y), dur=2.2)
    if 4.6 <= t < 5.7:
        # freeze-frame flash and a red ring around the smooth edge
        d = ImageDraw.Draw(fr)
        cx, cy, z = cam_at(keys, t)
        ex = (1182 - cx) * z + W / 2
        d.ellipse((ex - 150, 120, ex + 150, 960), outline=(225, 50, 40), width=12)
        if t < 4.75:
            fr.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, 140)))
    draw_caption(fr, [("PERFECTLY", CHALK), ("SMOOTH", RUST)], 100, t - 4.6, (W / 2 - 200, CAP_Y), dur=1.1)
    if t >= 5.7:
        label_tag(fr, "Real geometry", (W / 2, 70), 34)
        draw_caption(fr, [("REAL STONE", SKY)], 100, t - 5.8, (W / 2 - 200, CAP_Y))
    return fr

@scene("s08_lookagain", 7.2, (55.36, 61.86))
def s08(t):
    cx, cy, z = 962, 520, 1.25 + 0.05 * ease(t / 7.2)
    a, b = view(HEWN, cx, cy, z), view(GT, cx, cy, z)
    xw = int(W / 2 + 330 * math.sin(t * 1.2))
    fr = a.copy()
    fr.paste(b.crop((xw, 0, W, H)), (xw, 0))
    ImageDraw.Draw(fr).rectangle((xw - 3, 0, xw + 3, H), fill=CHALK)
    label_tag(fr, "Hewn", (xw - 120, 70), 34)
    label_tag(fr, "Real geometry", (xw + 170, 70), 34)
    draw_caption(fr, [("SAME LIGHT.", CHALK), ("SAME CAMERA.", CHALK)], 92, t - 1.35, (W / 2, CAP_Y), dur=1.85)
    draw_caption(fr, [("6 MILLION", GOLD), ("TRIANGLES", CHALK)], 92, t - 3.25, (W / 2, CAP_Y), dur=2.1)
    draw_caption(fr, [("ONE IS", CHALK), ("A TUBE", RUST)], 100, t - 5.4, (W / 2, CAP_Y))
    return fr

def placeholder(t, title, note):
    fr = Image.new("RGBA", (W, H), (*BASALT, 255))
    d = ImageDraw.Draw(fr)
    d.rounded_rectangle((80, 80, W - 80, H - 80), radius=30, outline=(90, 94, 102), width=4)
    label_tag(fr, "PLACEHOLDER: " + note, (W / 2, 140), 30, bg=(168, 62, 26, 230))
    f = font(54, "Bold")
    tw = f.getbbox(title)[2]
    d.text(((W - tw) / 2, 230), title, font=f, fill=(184, 188, 196))
    return fr

@scene("s09_barrel", 7.4, (61.86, 68.76))
def s09(t):
    fr = placeholder(t, "Barrel on cobbles: off, then Contact on", "scene still to render")
    draw_caption(fr, [("AND IT GETS", CHALK), ("BETTER", GOLD)], 100, t - 0.1, (W / 2, 520), dur=2.6)
    draw_caption(fr, [("FLOATING?", RUST)], 130, t - 3.1, (W / 2, 520), dur=0.9)
    draw_caption(fr, [("FIXED.", SKY)], 130, t - 4.05, (W / 2, 520))
    draw_caption(fr, [("NO EXTRA GEOMETRY", CHALK)], 70, t - 5.6, (W / 2, 700))
    return fr

@scene("s10_goodtoknow", 8.6, (68.76, 77.14))
def s10(t):
    fr = Image.new("RGBA", (W, H), (*SKY, 255))
    draw_caption(fr, [("GOOD TO", CHALK), ("KNOW", GOLD)], 96, t - 0.1, (W / 2, 150))
    cards = [("Carves inward,", "never outward", 1.6), ("No bending or", "rigged objects yet", 4.2), ("Tested on", "Windows so far", 6.1)]
    for k, (l1, l2, t0) in enumerate(cards):
        s = back_out((t - t0) / 0.3)
        if t < t0:
            continue
        cw, ch = 520, 300
        card = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        d = ImageDraw.Draw(card)
        d.rounded_rectangle((0, 0, cw - 1, ch - 1), radius=34, fill=(*CHALK, 255), outline=INK, width=8)
        f = font(50)
        for j, line in enumerate((l1, l2)):
            tw = f.getbbox(line)[2]
            d.text(((cw - tw) / 2, 80 + j * 70), line, font=f, fill=INK)
        sw, sh = max(1, int(cw * s)), max(1, int(ch * s))
        card = card.resize((sw, sh), Image.BILINEAR)
        cx = 340 + k * 620
        fr.alpha_composite(card, (int(cx - sw / 2), int(560 - sh / 2)))
    return fr

@scene("s11_getit", 7.0, (77.14, 81.2))
def s11(t):
    fr = Image.new("RGBA", (W, H), (*BASALT, 255))
    label_tag(fr, "PLACEHOLDER: Blender UI capture (record on your machine) goes before this card", (W / 2, 70), 26, bg=(168, 62, 26, 230))
    draw_caption(fr, [("FREE", SKY)], 230, t - 0.35, (W / 2, 400))
    if t > 1.0:
        draw_caption(fr, [("amsy3d.gumroad.com/l/hewn", CHALK)], 70, t - 1.0, (W / 2, 640))
    if t > 1.7:
        label_tag(fr, "Also on GitHub: alanmsyarif/blender-hewn", (W / 2, 780), 34)
    if t > 2.6:
        draw_caption(fr, [("HEWN", RUST)], 80, t - 2.6, (W / 2, 930))
    return fr

CLIP_SCENES = {  # name: (clip file, duration, vo window, offset, insert-after)
    "s05_why": ("hero2d_busted.mp4", 9.9, (34.36, 43.80), 0.15),
    "s06_fix": ("hero2d_fix.mp4", 8.8, (43.80, 52.18), 0.15),
    "s07_pixels": ("hero2d_pixels.mp4", 6.2, (52.18, 55.36), 0.3),
}
ORDER = ["s01_hook", "s02_reveal", "s03_heightmap", "s04_busted", "s05_why", "s06_fix",
         "s07_pixels", "s08_lookagain", "s09_barrel", "s10_goodtoknow", "s11_getit"]

def main():
    global TEXCACHE
    TEXCACHE = _tex()
    SEG.mkdir(parents=True, exist_ok=True)
    by = {s["name"]: s for s in SCENES}
    plan, t0 = [], 0.0
    for name in ORDER:
        if name in by:
            s = by[name]
            print("render", name, flush=True)
            render_frames(name, s["dur"], s["fn"])
            dur, vo, off = s["dur"], s["vo"], s["off"]
        else:
            clip, dur, vo, off = CLIP_SCENES[name]
            print("clip", name, flush=True)
            clip_segment(name, CLIPS / clip, dur)
        plan.append(dict(name=name, start=round(t0, 3), dur=dur, vo=vo, vo_at=round(t0 + off, 3)))
        t0 += dur
    # concat video
    lst = SEG / "list.txt"
    lst.write_text("".join(f"file '{p['name']}.mp4'\n" for p in plan))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(OUT / "video_only.mp4")], check=True)
    # audio: place each VO slice at its scene offset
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
