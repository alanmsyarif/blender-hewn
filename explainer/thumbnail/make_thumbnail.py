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

BLENDER_ORANGE = (232, 125, 13)

def pill(im, cx, cy, text, px=40, fill=BLENDER_ORANGE, colour=(255, 255, 255)):
    d = ImageDraw.Draw(im)
    f = font("BricolageGrotesque-ExtraBold.ttf", px)
    w = d.textlength(text, font=f)
    h = px * 1.45 * S
    d.rounded_rectangle((cx - w / 2 - 22 * S, cy - h / 2, cx + w / 2 + 22 * S, cy + h / 2), h / 2, fill=fill)
    d.text((cx, cy + 2 * S), text, font=f, fill=colour, anchor="mm")

def wireframe(im, cx=962, r=112, y_top=0, y_bot=838, horizon=630, segs=32, ring=88, half="right"):
    """Edit-mode style wireframe of the middle post's low-poly tube, drawn over its right half (source px)."""
    lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    shade = Image.new("RGBA", im.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(shade)
    sag = lambda y: 0.05 * (y - horizon)            # ellipse half-height of a ring at height y
    def P(x, y):
        return to_thumb(x, y)
    # darken the half so the wires read
    poly = [P(cx, y_top)] + [P(cx + r * np.sin(a), y_bot + sag(y_bot) * np.cos(a)) for a in np.linspace(0, np.pi / 2, 20)] + [P(cx + r, y_top)]
    poly = [P(cx, y_top), P(cx + r + 1, y_top)] + [P(cx + r * np.sin(a), y_bot + sag(y_bot) * np.cos(a)) for a in np.linspace(np.pi / 2, 0, 20)]
    ds.polygon(poly, fill=(10, 12, 16, 95))
    im.alpha_composite(shade)
    col = (235, 238, 242, 170)
    for k in range(segs // 4 + 1):                  # verticals on the front-right quarter
        a = k * 2 * np.pi / segs
        x = cx + r * np.sin(a)
        yb = y_bot + sag(y_bot) * np.cos(a)
        d.line([P(x, y_top), P(x, yb)], fill=col, width=2 * S if k else 3 * S)
    y = y_bot
    while y > y_top:                                 # rings
        pts = [P(cx + r * np.sin(a), y + sag(y) * np.cos(a)) for a in np.linspace(0, np.pi / 2, 24)]
        d.line(pts, fill=col, width=2 * S)
        for a in np.arange(0, np.pi / 2 + 1e-6, 2 * np.pi / segs):   # vertices
            vx, vy = P(cx + r * np.sin(a), y + sag(y) * np.cos(a))
            d.rectangle((vx - 3 * S, vy - 3 * S, vx + 3 * S, vy + 3 * S), fill=(0, 0, 0, 255), outline=(255, 255, 255, 230), width=1 * S)
        y -= ring
    im.alpha_composite(lay)
    # the split line down the middle of the post, in Blender's active-orange
    d2 = ImageDraw.Draw(im)
    d2.line([P(cx, y_top), P(cx, y_bot + sag(y_bot))], fill=BLENDER_ORANGE, width=4 * S)

def thumb_c():
    im = base()
    wireframe(im)
    scrim_top(im, 0.46, 0.85)
    pill(im, W * S / 2, 54 * S, "BLENDER", px=42)
    shadow_text(im, (W * S / 2, 178 * S), [("Only one is", CHALK), ("real.", SKY)],
                font("BricolageGrotesque-ExtraBold.ttf", 112))
    numbered(im)
    # mono call-out on the wire half
    d = ImageDraw.Draw(im)
    f = font("JetBrainsMono-SemiBold.ttf", 24)
    x, y = to_thumb(962 + 125, 760)
    lab = "just a tube"
    lw = d.textlength(lab, font=f)
    d.rounded_rectangle((x, y - 21 * S, x + lw + 28 * S, y + 21 * S), 8 * S, fill=BASALT + (230,))
    d.text((x + 14 * S, y), lab, font=f, fill=ORANGE, anchor="lm")
    tag(im)
    return finish(im, "thumb_c")

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    a, b = thumb_a(), thumb_b()
    c = thumb_c()
    sheet = Image.new("RGB", (W, H * 2 + 20), BASALT)
    sheet.paste(a, (0, 0)); sheet.paste(b, (0, H + 20))
    sheet.save(OUT / "thumb_compare.jpg", quality=90)
    # the small size people actually see in a feed
    small = Image.new("RGB", (3 * 336 + 40, 188), BASALT)
    small.paste(c.resize((336, 188), Image.LANCZOS), (712, 0))
    small.paste(a.resize((336, 188), Image.LANCZOS), (0, 0)); small.paste(b.resize((336, 188), Image.LANCZOS), (356, 0))
    small.paste(c.resize((336, 188), Image.LANCZOS), (712, 0))
    small.save(OUT / "thumb_feed_size.png")
