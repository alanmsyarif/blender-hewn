"""docs/img/guide_* figures from dev/guide_shots.py screenshots (SHOTS) and dev/guide_renders.py renders (RENDERS).

python dev/guide_figures.py SHOTS RENDERS [OUT=docs/img]     (needs Pillow)

Crop boxes are for a 1920 x 1001 Blender window (5.3, UI scale 1): re-check them if the window size changes.
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

shots, renders = sys.argv[1], sys.argv[2]
out = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'docs', 'img')


def load(folder, name):
    return Image.open(os.path.join(folder, name + '.png')).convert('RGB')


def save(im, name):
    path = os.path.join(out, name)
    im.save(path, quality=90) if name.endswith('.jpg') else im.save(path, optimize=True)
    print(path, im.size)


def labelled(images, labels, cols):
    try:
        font = ImageFont.truetype('arial.ttf', 30)
    except OSError:
        font = ImageFont.load_default()
    w, h = images[0].size
    sheet = Image.new('RGB', (w * cols, h * ((len(images) + cols - 1) // cols)))
    for i, (im, text) in enumerate(zip(images, labels)):
        x, y = (i % cols) * w, (i // cols) * h
        sheet.paste(im, (x, y))
        ImageDraw.Draw(sheet).text((x + 20, y + 16), text, fill=(235, 235, 235), font=font)
    return sheet


save(load(shots, '01_before'), 'guide_workspace_before.jpg')
save(load(shots, '05_after'), 'guide_workspace_after.jpg')
save(load(shots, '01_before').crop((1300, 530, 1576, 765)), 'guide_panel.png')
save(load(shots, '02_nodes_before').crop((420, 120, 1500, 850)), 'guide_nodes_before.png')
group = load(shots, '08_group')
save(group.crop((240, 60, 1500, 925)), 'guide_nodes_after.png')
save(group.crop((1648, 30, 1892, 795)), 'guide_group_inputs.png')

# Whole sphere (centre crop) and outline close-up, before | after
whole = [load(renders, f'whole_{t}').crop((300, 0, 980, 720)) for t in ('before', 'after')]
limb = [load(renders, f'limb_{t}').crop((200, 0, 880, 720)) for t in ('before', 'after')]
save(labelled(whole + limb, ['Before (Bump)', 'After Generate', 'Before, outline', 'After, outline'], 2)
     .resize((1020, 1080), Image.LANCZOS), 'guide_before_after.jpg')
