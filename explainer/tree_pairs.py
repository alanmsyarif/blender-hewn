"""Same-stretch edge comparisons for the tree concept (pairs, not a triptych).
Crops the identical 960x1080 window from two locked-camera renders and sets them side by side."""
import sys
from PIL import Image, ImageDraw, ImageFont
R = 'concept_tree/renders/'
F = 'diagrams/fonts/'
X0 = 500  # crop window x0 (limb runs ~x740..1210 across the frame)
ORANGE, SKY, CHALK = (234, 133, 93), (143, 198, 232), (242, 243, 245)

def pair(a, b, la, lb, ca, cb, out):
    ims = [Image.open(R + f'edge_{k}.jpg').convert('RGB').crop((X0, 0, X0 + 960, 1080)) for k in (a, b)]
    can = Image.new('RGB', (1920, 1080), (21, 22, 24))
    can.paste(ims[0], (0, 0)); can.paste(ims[1], (960, 0))
    d = ImageDraw.Draw(can)
    d.rectangle((958, 0, 961, 1080), fill=(21, 22, 24))
    f = ImageFont.truetype(F + 'BricolageGrotesque-Bold.ttf', 44)
    for x, t, c in ((48, la, ca), (1008, lb, cb)):
        tw = d.textlength(t, font=f)
        d.rounded_rectangle((x - 18, 960, x + tw + 18, 1030), 14, fill=(21, 22, 24))
        d.rectangle((x - 18, 1024, x + tw + 18, 1030), fill=c)
        d.text((x, 966), t, font=f, fill=CHALK)
    can.save(out, quality=92)

pair('plain', 'hewn', 'Ordinary parallax', 'Hewn', ORANGE, SKY, 'concept_tree/frame2b_same_edge_plain_vs_hewn.jpg')
pair('hewn', 'gt', 'Hewn', 'Real geometry', SKY, CHALK, 'concept_tree/frame3b_same_edge_hewn_vs_real.jpg')
