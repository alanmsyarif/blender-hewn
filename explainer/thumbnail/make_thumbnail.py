"""YouTube thumbnail (1280x720) for the Hewn explainer, in the style3 look.

    python explainer/thumbnail/make_thumbnail.py -> explainer/thumbnail/thumb_{a,b}.png (+ .jpg under 2 MB)

A: the three beach posts, numbered, "Only one is real."
B: the same, with a zoomed inset of the plain post's too-smooth edge, "Spot the fake."
"""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
ST = ROOT / "explainer" / "stills"
FONTS = ROOT / "explainer" / "diagrams" / "fonts"
OUT = ROOT / "explainer" / "thumbnail"
W, H, S = 1280, 720, 2          # draw at 2x, downsample at the end
CHALK, MUTED = (242, 243, 245), (184, 188, 196)
ORANGE, SKY, BASALT = (234, 133, 93), (143, 198, 232), (21, 22, 24)

def font(name, px):
    return ImageFont.truetype(str(FONTS / name), px * S)

def base():
    im = Image.open(ST / "hero_wide_three_posts.jpg").convert("RGB")
    # slight push-in, keep all three posts; grade: a touch more contrast and warmth on the stone
    im = im.crop((60, 0, 1920 - 60, 1080 - 70)).resize((W * S, H * S), Image.LANCZOS)
    a = np.asarray(im).astype(np.float32) / 255
    a = np.clip((a - 0.5) * 1.08 + 0.5, 0, 1)
    return Image.fromarray((a * 255).astype(np.uint8)).convert("RGBA")

def scrim_top(im, h_frac=0.42, alpha=0.82):
    h = int(H * S * h_frac)
    g = np.zeros((H * S, W * S), np.float32)
    y = np.arange(h)
    g[:h] = (alpha * (1 - (y / h) ** 1.6))[:, None]
    lay = Image.new("RGBA", im.size, BASALT + (0,))
    lay.putalpha(Image.fromarray((g * 255).astype(np.uint8)))
    im.alpha_composite(lay)

def shadow_text(im, xy, parts, f, anchor_centre=True):
    """parts: [(text, colour)] on one line, centred on xy; two-layer soft shadow like caption3."""
    d = ImageDraw.Draw(im)
    widths = [d.textlength(t, font=f) for t, _ in parts]
    space = d.textlength(" ", font=f)
    total = sum(widths) + space * (len(parts) - 1)
    x = xy[0] - total / 2 if anchor_centre else xy[0]
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(sh)
    xx = x
    for (t, _), w in zip(parts, widths):
        ds.text((xx, xy[1] + 6 * S), t, font=f, fill=(0, 0, 0, 170), anchor="ls"); xx += w + space
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(10 * S)))
    xx = x
    for (t, c), w in zip(parts, widths):
        d.text((xx, xy[1]), t, font=f, fill=c, anchor="ls"); xx += w + space

def chip(im, cx, cy, text, colour=CHALK, r=34):
    d = ImageDraw.Draw(im)
    R = r * S
    d.ellipse((cx - R, cy - R, cx + R, cy + R), fill=BASALT + (225,), outline=colour + (255,), width=3 * S)
    d.text((cx, cy + 2 * S), text, font=font("JetBrainsMono-SemiBold.ttf", 36), fill=colour, anchor="mm")

def tag(im):
    d = ImageDraw.Draw(im)
    f = font("JetBrainsMono-SemiBold.ttf", 22)
    txt = "HEWN · free Blender add-on"
    w = d.textlength(txt, font=f)
    x1, y1 = W * S - 28 * S, H * S - 26 * S
    d.rounded_rectangle((x1 - w - 36 * S, y1 - 44 * S, x1, y1), 8 * S, fill=BASALT + (215,))
    d.text((x1 - 18 * S, y1 - 22 * S), txt, font=f, fill=MUTED, anchor="rm")

# post centres in the 1920x1080 still -> thumbnail coords
def to_thumb(x, y):
    return ((x - 60) * W * S / 1800, y * H * S / 1010)

POSTS = [(410, 1), (962, 2), (1517, 3)]

def numbered(im, y=575):
    for x, n in POSTS:
        cx, cy = to_thumb(x, y)
        chip(im, cx, cy, str(n))

def finish(im, name):
    out = im.convert("RGB").resize((W, H), Image.LANCZOS)
    out.save(OUT / f"{name}.png")
    out.save(OUT / f"{name}.jpg", quality=92, optimize=True)
    return out

def thumb_a():
    im = base(); scrim_top(im)
    shadow_text(im, (W * S / 2, 150 * S), [("Only one is", CHALK), ("real.", SKY)],
                font("BricolageGrotesque-ExtraBold.ttf", 118))
    numbered(im); tag(im)
    return finish(im, "thumb_a")

def thumb_b():
    im = base(); scrim_top(im, 0.40)
    shadow_text(im, (W * S / 2 - 150 * S, 150 * S), [("Spot the", CHALK), ("fake.", ORANGE)],
                font("BricolageGrotesque-ExtraBold.ttf", 118))
    numbered(im)
    # inset: the plain post's right edge, from the limb crop (left panel), magnified
    crops = Image.open(ST / "hero_post_limb_crops.jpg").convert("RGB")
    ins = crops.crop((90, 120, 410, 520)).resize((300 * S, 375 * S), Image.LANCZOS)
    x0, y0 = 930 * S, 210 * S
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle((x0 + 8 * S, y0 + 12 * S, x0 + ins.width + 8 * S, y0 + ins.height + 12 * S), fill=(0, 0, 0, 150))
    im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12 * S)))
    im.paste(ins, (x0, y0))
    d = ImageDraw.Draw(im)
    d.rectangle((x0, y0, x0 + ins.width, y0 + ins.height), outline=CHALK, width=3 * S)
    # orange rule along the smooth edge in the inset (edge sits ~180 px into the crop -> x in inset)
    ex = x0 + int((330 - 90) / 320 * ins.width)
    d.line((ex, y0 + 18 * S, ex, y0 + ins.height - 18 * S), fill=ORANGE, width=4 * S)
    f = font("JetBrainsMono-SemiBold.ttf", 24)
    lab = "too smooth?"
    lw = d.textlength(lab, font=f)
    ly = y0 + ins.height + 14 * S
    d.rounded_rectangle((x0, ly, x0 + lw + 28 * S, ly + 42 * S), 8 * S, fill=BASALT + (230,))
    d.text((x0 + 14 * S, ly + 21 * S), lab, font=f, fill=ORANGE, anchor="lm")
    tag(im)
    return finish(im, "thumb_b")

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    a, b = thumb_a(), thumb_b()
    sheet = Image.new("RGB", (W, H * 2 + 20), BASALT)
    sheet.paste(a, (0, 0)); sheet.paste(b, (0, H + 20))
    sheet.save(OUT / "thumb_compare.jpg", quality=90)
    # the small size people actually see in a feed
    small = Image.new("RGB", (2 * 336 + 20, 188), BASALT)
    small.paste(a.resize((336, 188), Image.LANCZOS), (0, 0)); small.paste(b.resize((336, 188), Image.LANCZOS), (356, 0))
    small.save(OUT / "thumb_feed_size.png")
