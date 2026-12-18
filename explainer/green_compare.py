"""Side-by-side sheet : render | real ref 1 | real ref 2, each tile 960x540, captioned. Used for the look-dev rounds and the
final compare_<still>.jpg.    python explainer/green_compare.py OUT.jpg render.jpg "caption" ref1.jpg "caption" ref2.jpg "caption"
"""
import sys
from PIL import Image, ImageDraw, ImageFont

out = sys.argv[1]
pairs = list(zip(sys.argv[2::2], sys.argv[3::2]))
W, H = 960, 540
S = Image.new('RGB', (W * len(pairs), H + 0), (20, 20, 20))
d = ImageDraw.Draw(S)
try:
    f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 15)
except Exception:
    f = ImageFont.load_default()
for i, (p, cap) in enumerate(pairs):
    im = Image.open(p).convert('RGB').resize((W, H), Image.LANCZOS)
    S.paste(im, (i * W, 0))
    tw = d.textlength(cap, font=f)
    d.rectangle([i * W + 6, 6, i * W + 14 + tw, 28], fill=(0, 0, 0))
    d.text((i * W + 10, 8), cap, fill=(255, 235, 120) if i == 0 else (170, 230, 255), font=f)
S.save(out, quality=92)
