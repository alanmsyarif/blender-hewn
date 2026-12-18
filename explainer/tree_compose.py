"""Wipe compositions of the tree's close edge shot : one locked camera, two renders, one frame split by a clean
vertical line at the centre (left : A, right : B). Needs Pillow.

    python explainer/tree_compose.py --a edge_plain.jpg --b edge_hewn.jpg --label-a "PLAIN PARALLAX" --label-b "HEWN" --out frame2.jpg
"""
import argparse

from PIL import Image, ImageDraw, ImageFont

FONT = '/usr/share/fonts/opentype/inter/Inter-SemiBold.otf'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--a', required=True)
    ap.add_argument('--b', required=True)
    ap.add_argument('--label-a', default='')
    ap.add_argument('--label-b', default='')
    ap.add_argument('--out', required=True)
    ap.add_argument('--x', type=float, default=0.5, help='position of the wipe (0..1)')
    args = ap.parse_args()
    a, b = Image.open(args.a).convert('RGB'), Image.open(args.b).convert('RGB')
    w, h = a.size
    x = int(round(w * args.x))
    out = a.copy()
    out.paste(b.crop((x, 0, w, h)), (x, 0))
    d = ImageDraw.Draw(out, 'RGBA')
    d.rectangle((x - 1, 0, x, h), fill=(255, 255, 255, 235))
    try:
        font = ImageFont.truetype(FONT, 26)
    except OSError:
        font = ImageFont.load_default()
    m = 36
    for text, right in ((args.label_a, False), (args.label_b, True)):
        if not text:
            continue
        tw = d.textlength(text, font=font) + 2 * 3 * len(text) * 0.0
        spaced = ' '.join(text) if False else text
        bbox = d.textbbox((0, 0), spaced, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        px = (w - m - tw) if right else m
        py = h - m - th
        d.rounded_rectangle((px - 14, py - 10, px + tw + 14, py + th + 14), radius=6, fill=(12, 10, 8, 150))
        d.text((px, py - bbox[1]), spaced, font=font, fill=(255, 244, 228, 255))
    out.save(args.out, quality=95, subsampling=0)


if __name__ == '__main__':
    main()
