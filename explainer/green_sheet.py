"""contact sheet : python green_sheet.py OUT.jpg cols tile_w img1 img2 ...  (labels = file stems)"""
import sys
from PIL import Image, ImageDraw
out, cols, tw = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
ims = [Image.open(p).convert('RGB') for p in sys.argv[4:]]
th = int(tw * ims[0].height / ims[0].width)
rows = (len(ims) + cols - 1) // cols
S = Image.new('RGB', (cols * tw, rows * th))
d = ImageDraw.Draw(S)
for i, (im, p) in enumerate(zip(ims, sys.argv[4:])):
    S.paste(im.resize((tw, th), Image.LANCZOS), ((i % cols) * tw, (i // cols) * th))
    d.text(((i % cols) * tw + 6, (i // cols) * th + 4), p.split('/')[-1][:-4], fill=(255, 255, 0))
S.save(out, quality=90)
