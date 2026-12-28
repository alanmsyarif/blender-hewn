"""Blind-test kit : 3 renders + 3 real photographs (perspective views of Poly Haven HDRIs, same colour pipeline), same size,
same finish (green_post), shuffled to A..F, with an answer key and instructions.

    python explainer/green_blind.py --cg hook.exr payoff.exr payoff.exr@320,180 --real REF1.exr REF2.exr REF3.exr \
        --outdir explainer/concept_tree/green/blind_test [--ev-cg -0.2] [--ev-real 0.0]

A '@x,y' suffix crops a 1280x720 window (top-left x,y) out of the 1920x1080 EXR at native pixel scale ; otherwise the full
frame is resized to 1280x720.  Every image goes through green_post.process() with its own grain seed, saved as JPEG q92 with
no metadata beyond the JFIF header, so file size / EXIF cannot give anything away.
"""
import argparse
import hashlib
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import green_post  # noqa: E402

INSTR = """# Blind test : which of these six pictures are real photographs?

Six pictures, A to F, 1280 x 720. Some are real photographs of forests, some are computer renders (Blender / Cycles). They
went through exactly the same camera finish (glare, vignette, lens softness, film grain), the same colour pipeline
(AgX tone mapping) and the same JPEG settings. Nothing is labelled.

For each picture write REAL or RENDER, and how sure you are (50-100 %). Please view each at full size on a normal
monitor, spend no more than a minute on each, and do not search for the sources. If you spot the tell, write it down:
the tells are the useful part.

How to read the result (the key is in KEY.md, keep it hidden until everyone has answered) :
* 3 of the 6 are real, 3 are renders. A tester who guesses gets 3 of 6 right on average ; one tester says almost nothing
  (6/6 right has p = 1/64 = 0.016, 5 or 6 right p = 0.11). Pool several testers.
* Pooled answers, exact binomial against chance (0.5) : 18 answers (3 testers) 13+ right p = 0.048 ; 30 answers (5 testers)
  20+ right p = 0.049 ; 60 answers (10 testers) 37+ right p = 0.046, 40+ right p = 0.0067.
* PASS = the pooled accuracy is not significantly above chance (p > 0.05) AND the renders are called 'real' about as often as
  the photographs are. FAIL = significantly above chance (20+/30 or 37+/60). The more testers the stricter the test : with
  10 testers anything above 60 % (36/60) is already a detectable tell. Ask the testers for their tell, it is the useful part.

Caveats, stated honestly (they make the test easier for the testers than a real viewing, not harder) : the 'photographs' are
panoramas stitched from several exposures (HDRI) viewed through a virtual camera, so they carry stitching softness and have
no sensor noise of their own (the grain is the same synthetic grain as on the renders) ; the render stills are single frames
without motion.
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cg', nargs=3, required=True)
    ap.add_argument('--real', nargs=3, required=True)
    ap.add_argument('--outdir', required=True)
    ap.add_argument('--ev-cg', type=float, default=-0.2)
    ap.add_argument('--ev-real', type=float, default=0.0)
    ap.add_argument('--seed', type=int, default=20261218)
    a = ap.parse_args()
    items = [('RENDER', p, a.ev_cg) for p in a.cg] + [('REAL', p, a.ev_real) for p in a.real]
    rnd = random.Random(a.seed)
    rnd.shuffle(items)
    os.makedirs(a.outdir, exist_ok=True)
    key = []
    for letter, (kind, src, ev) in zip('ABCDEF', items):
        crop = None
        path = src
        if '@' in src:
            path, xy = src.split('@')
            x, y = (int(v) for v in xy.split(','))
            crop = (x, y, x + 1280, y + 720)
        out = green_post.process(path, a.outdir, ev=ev, seed=int(hashlib.md5(letter.encode()).hexdigest()[:6], 16), tag=letter,
                                 size=(1280, 720), crop=crop)
        key.append((letter, kind, src, ev))
        print(letter, kind, out, flush=True)
    with open(os.path.join(a.outdir, 'KEY.md'), 'w') as f:
        f.write('# KEY (hide until the answers are in)\n\n| picture | is | source |\n|---|---|---|\n')
        for l, k, s, e in key:
            f.write(f'| {l} | **{k}** | `{os.path.relpath(s)}` (ev {e:+.1f}) |\n')
        f.write('\nPass criterion and caveats: see INSTRUCTIONS.md.\n')
    with open(os.path.join(a.outdir, 'INSTRUCTIONS.md'), 'w') as f:
        f.write(INSTR)


if __name__ == '__main__':
    main()
