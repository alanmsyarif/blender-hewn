# Hewn explainer : 2D hero animations : review notes

Three animations (Busted, The fix, Pixel by pixel), each in landscape (1920x1080) and vertical (1080x1920, recomposed, not cropped).
Every verdict, hit and outline crossing in them is the output of `explainer/hewn_ray.py` run on the real Poly Haven `rustic_stone_wall_02`
height map, on the `limb_level` view of the open cylinder (radius 0.24 m, Depth 54 mm, Tile on, Steps 32, Refine 3, Dither 0), slice = the image's
middle row. The port, the add-on and `check_port.py` are untouched. I committed nothing.

## 1. What is here

| animation | landscape | vertical | length | beats | one sentence |
|---|---|---|---|---|---|
| Busted | `out/hero2d_busted.mp4` | `out/hero2d_busted_vertical.mp4` | 7.1 s, 213 frames | 38 | Ordinary parallax stops every line of sight on the smooth skin and paints it stone, so the outline stays smooth: fake. |
| The fix | `out/hero2d_fix.mp4` | `out/hero2d_fix_vertical.mp4` | 7.4 s, 222 frames | 24 | Hewn's line goes in through the skin, comes back out through the top of the relief before it reaches full depth, and the pixel turns sky: the real edge. |
| Pixel by pixel | `out/hero2d_pixels.mp4` | `out/hero2d_pixels_vertical.mp4` | 6.0 s, 180 frames | 21 | The picture's row at the limb: seven pixels (342 to 348) go from stone to sky, so the edge moves in. |

All six: H.264, yuv420p, 30 fps, CRF 16 (read back from the x264 header), 6 to 15 MB each. Rendered by HyperFrames (`-q looks`).
Also in `explainer/diagrams/out/` (all in the same folder):

- `hero2d_<name>.beats.json` x6 : the frame of every tap, whoosh, sparkle, pixel change and kinetic word (`frame = round(t * 30)`, halves up).
  Taken from the same event list that draws the particles and the words, so sound and picture cannot drift. Unlabelled decoration (dust, extra
  sparks, speed lines) is not listed. `kind` is `word | tap | whoosh | sparkle | pixel`; `pixel` beats carry the pixel number across the limb.
- `style2d_busted.png`, `style2d_the_fix.png`, `style2d_pixel_by_pixel.png` (1920x1080) and `style2d_busted_vertical.png`,
  `style2d_the_fix_vertical.png`, `style2d_pixel_by_pixel_vertical.png` (1080x1920) : frames of the animations themselves, captured through
  HyperFrames (not separate artwork).
- `motion2d_test.mp4` (+ beats) : the approved first motion test. Superseded by `hero2d_fix.mp4`, kept as the record.

Story beats (full list in the JSON files; times in seconds):

- Busted : 0.1 title THE USUAL TRICK | 0.55 Ray launches | 1.10 bonk on the skin | 1.2 FAKE EDGE | 1.7 tag "Paint, not stone" | 2.45 Ray back to the
  eye | 2.75 to 4.08 volley of eleven lines (pixels 338 to 348), each stops on the skin and stamps a stone-coloured pixel (EVERY LINE STOPS) |
  4.35 camera swings back to the eye | 4.9 ON | 4.95 pixel 345 painted stone | 5.07 STONE, held to 7.1.
- The fix : 0.2 THE FIX, the fake paint peels away | 0.62 Ray launches | 1.25 tag "Old smooth edge" | 1.55 through the skin | 2.38 near miss, SLIPS PAST
  (2.34 / 2.62) | 3.15 out through the top, sky shows | 4.3 REAL EDGE, the real edge lights up (sparkle sweep to 5.3) | 5.58 Ray back to the eye |
  6.15 pixel 345 appears as stone | 6.5 and turns sky.
- Pixel by pixel : 0.1 PIXEL BY PIXEL, the rows pop in (0.3) | 0.9 Ray zips in | 0.95 sticker "Edge" | 1.5 to 2.28 the seven Hewn tiles flip stone to
  sky (342 to 348, one every 0.13 s) | 3.05 EDGE MOVES IN | 4.2 the changed pixels dance.

Nothing on screen is a number. The brief allowed "54 mm deep"; the clips do not need it. Pixel numbers (338 to 348, 345) are only in the beat labels.

## 2. What is drawn from the maths, what is story

Drawn from the port (checked, see section 6):

- the skin circle (R = 240 mm) and the real carved outline r(theta) = R - (1 - h) * Depth, from the height map along the slice (1 mm = 10 world px);
- each line of sight as a straight line, where it enters and leaves the skin, and the verdict of every pixel (hits up to 341, slips 342 to 348,
  349 and beyond miss the mesh; ordinary parallax never discards a mesh pixel);
- the hero line is pixel 345, level with the camera; it goes in at X_IN, passes the last stone's left shoulder, and leaves through the top at X_OUT;
- the Hewn outline crossing (342.3889 px against check_port's 342.389) and the ordinary one (349.0, the mesh edge);
- tile colours in the Pixels rows: the colour the port returns for each pixel (stone) or the sky.

Story and look, not measured:

- Ray (the line's face), the eye (a cut-away: the real camera is about 1.9 m from the post's axis) and the tile that stands for the pixel;
- the lines of sight are drawn parallel (the real ones fan out of one camera point; across the eleven pixels of the volley that is about 0.4 degrees
  with the 85 mm lens on a 36 mm sensor at 640 px), and the ordinary-parallax line is drawn stopping where it meets the smooth skin, with the dab where the port puts the
  pixel; the real march goes a little way into the relief first, but the pixel it paints and the outline it keeps are the port's;
- the drawn outline is smoothed by about 1 mm so it draws cleanly; the verdicts of the drawn outline agree with the port's for pixels 300 to 352 (section 6);
- stone colours boosted (`pop(1.25, 1.35)`), cartoon forms, dark-sand grooves, sun, clouds, grain, vignette, colour of the "paint" stripes
  (iron-oxide from DESIGN.md). Stylised how it looks, not what happens.

## 3. The review notes and how each was applied

1. Ray approved : unchanged (comet body, face, moods).
2. Plan-view concept kept.
   - Near miss was too busy : now one effect per landing. Through the skin = a small ring. Near miss (2.38 s) = six chalk ticks and a 7 % zoom punch,
     no ring, no sparkles. Out of the top (3.15 s) = a small ring and sky sparkles with a 3 % punch. (`makeFix` in `assets/scenes.js`, near line 165.)
   - Thin dashed curves unexplained : the dashed curve is the old smooth edge. A tag "Old smooth edge" pins to it (1.25 to 2.35 s), the line is
     thicker while the tag is up, the dashes fade out at 3.5 to 4.1 s, and the solid skin outline does not come back after the paint peels off.
3. Pixels now sit in the same sunny world: darker sky band (gradient), sun and clouds, stone strip low in the frame behind the words, dark rounded
   lanes for the rows. Rows, labels, lift and pop kept; Ray reacts at the boundary (smiles). A small sticker "Edge" names the white bar on the
   Ordinary row once (0.95 to 2.2 s), because the bar was unexplained.
4. Grain : light and static (no shifting). Tested on a 7.4 s 1080p clip at CRF 16 : shifting 0.55 = 58.8 MB, static 0.55 = 18.5 MB, shifting 0.3 =
   40.3 MB, none = 5.7 MB. Shipped : static, soft-light, opacity 0.4 (about 15 MB). It is why the files are 6 to 15 MB and not 60.
5. Busted slits : the thin black slits are now narrow dark-sand leaf-shaped grooves, with the same 9 px basalt outline as the rest of the stone.
   (`GROOVE` in `assets/world.js`.)

## 4. Creative calls (veto any of them)

- One continuous sunny 2D world for all three animations (sky gradient, sun, clouds, a stone silhouette from the real height map), so they cut
  together; the plan view of the post is a slice, the same slice in every clip.
- Every landing gets exactly one kind of juice (ring, ticks, or sparkles) plus a camera punch or a shake. Words slam in on the beat with an
  overshoot. Inside each clip a beat lands at least every 1.1 s; the closing holds are 2.0 s (Busted), 0.9 s (The fix) and 1.4 s (Pixels).
- The two-step reveal at the end of The fix : pixel 345 first appears as stone (what ordinary parallax gives), then turns sky (what Hewn gives).
- Vertical layouts are recomposed per clip (stacked words, tighter camera, different pans), not cropped from the landscape. Top 346 px (18 %) holds
  no text and no key actor, checked with HyperFrames' caption-zone audit at five times per clip.
- Labels are sentence case and short; at most two in-place labels at a time, with one judgement call: Pixels shows "Ordinary", "Hewn" and the
  sticker "Edge" together for 1.25 s (the two row names are fixed, only the sticker comes and goes).

## 5. Storylines not built

- The unrolled side-view of the curving ground (the earlier concept; a rough draft is in `out/legacy_2d/unroll_surface_view.mp4`).
- Split-screen ordinary against Hewn with one camera; a POM layer ladder (how the 32 steps stack); a "54 mm deep" chip; sound.
- Cutting to the photoreal stills as a payoff : not in these clips.

## 6. Measured, looked at, not checked

Measured (all by `explainer/diagrams/verify_diagrams.py`, 56 checks, ALL PASSED; run it again after any change):

- A, the data : Hewn crossing 342.3889 vs check_port 342.389 (|dx| = 0.0001 px, limit 0.05; Cycles 342.371); ordinary 349.0 = first pixel off the mesh;
  alpha_plain = 1 for all 349 mesh pixels; first slipping pixel 342; changed pixels 342 to 348 (7).
- B, the geometry : the skin is the circle R = 240 mm (matches the port's t_in / t_out, worst 0.0007 mm); cutting the straight line of sight with the real
  carved ring gives the port's verdict for 349 / 349 mesh pixels. Along the line the port's hit and the exact hit differ by median 0.087 mm, p95 2.05 mm,
  max 19.95 mm (342 hits; the port marches 32 steps and 3 refinements, as Cycles' shader does).
- C, the drawn outline (smoothed about 1 mm) gives the port's verdict for pixels 300 to 352 (49 / 49).
- D, the deliverables : six PNG sizes, six MP4s (H.264, yuv420p, 30 fps, CRF <= 16, frames = round(duration * 30)), six beats files (frame inside the video,
  half-up rounding), each page's `data-duration` and size equal `assets/beats.js`, the Pixels pixel beats are exactly the port's slips (342 to 348), the
  Busted volley pixels are mesh pixels that ordinary parallax paints (alpha_plain = 1), the Fix pixel beat (345) is one of the slips.
- HyperFrames `check` on all six pages : ok, lint 0 / 0, runtime 0 / 0, layout errors 0; vertical caption-zone audit (top 18 %) clean.

Looked at (by eye, on contact sheets cut from the finished MP4s and on the six stills; one phone-width, 360 px, look at the near miss):
composition, readability, collisions, timing of each landing, the grooves, the sunny Pixels scene.

Not checked by anyone: sound (the films are silent; `beats.json` is the hand-off to the sound designer), a real phone screen with the real
TikTok / Reels / Shorts overlays (only the audit's ad-spec safe areas), burned-in captions (none), colours on a calibrated or phone display.

## 7. Weakest shot

The near miss, The fix at about 2.38 s (both formats). Six thin chalk ticks and a 7 % punch are all that marks it, on a light sky, with SLIPS landing
in the same instant and drawing the eye. At 360 px wide the ticks are about 8 px long. The tap on the sound track has to carry it.
Change, if wanted : in `assets/scenes.js`, `sparks` at `T_NEAR` : `scale 0.65` to `0.9`, `n 6` to `8`; `punch(t, T_NEAR, 0.07, 12)` to `0.09`.
What stays : one effect type for this landing (ticks plus the punch), no ring, no sparkles.

## 8. Warnings kept on purpose

- `outside_safe_zone` on the three verticals : see P1 below.
- `text_over_line` (warning and info) : the big outlined words sit over the stone's outline; they have a basalt outline and shadow and stay readable.
  The audit counts any stroke under text.
- `container_overflow` : the world is larger than the frame on purpose (the camera pans and zooms inside it).
- `rotation_pivot_drift` (Busted vertical, last frame) : the camera roll turns the whole world about the frame centre, not about its own centre.
- `content_overlap`, `canvas_overflow`, `text_box_overflow` (mostly info) : the kinetic slam-in. A word lands at about 1.6 times its size and settles in
  about 0.12 s, so for three or four frames it covers the row above or passes the frame edge (STOPS at 3.08 s, STONE at 5.07 s, EDGE at 4.45 s). That
  is the effect; the settled layout has no overlap (checked on frames at 3.2 s and later). The one warning-level line, ON / STONE at
  5.107 to 5.128 s, lasts less than one frame.
- `audio_none` : no sound track by design.

## 9. Notes for the next pass

Format : t=4.2s · where · problem → exact change · what stays.

P0 : none known.

- **P1** · t=2.34 to 6.3 s (The fix), 2.75 to 7.1 s (Busted), 0.1 to 6.0 s (Pixels) · the three verticals · the big words sit in the bottom third (about
  y 1150 to 1800 of 1920), inside the area TikTok, Reels and Shorts cover with their own buttons and captions; the brief reserves only the top 18 %, so I put
  them where the type is largest, and HyperFrames flags it as `outside_safe_zone` → a decision for the coordinator. If the platform bar matters: in
  `assets/beats.js` reduce `ty` of `VB`, `VF`, `VP` by about 250 px (the words move up) and `ts` by 15 %, and move the actors up with them (`cy0 / cy1 / cy2`
  of `VB`, the camera of `VF`, `yA / yB / stripY` of `VP`) so Ray, the eye and the tile stay above the words; it is a re-layout, so re-render and re-check
  afterwards · the top 346 px stay empty, the beats and the order of the words stay.
- **P2** · t=1.10 s · Busted, both formats · the bonk dust is seven plain circles with a basalt outline: they read as dust at full size and as beads at phone size →
  in `assets/fx.js`, kind `puff`, draw each as a three-lobed cloud (three overlapping circles) instead of one circle · the sand colours, the starburst and the
  timing stay.
- **P2** · t=1.0 to 5.0 s · Pixels vertical · the 78 px tiles are about 26 px on a 360 px phone: the stone-to-sky flip reads by colour more than by shape → to try
  (not tested) `n: 9`, `p0: 341`, `pitch: 110` in `VP` (tiles 98 px, same lane width) · the sparkles, the rows and the flip order stay.

## 10. Regenerate

Everything is a pure function of time (`frame(t)`), driven by one GSAP timeline per page; the six pages are `busted`, `busted_vertical`, `fix`, `fix_vertical`,
`pixels`, `pixels_vertical` (`.html` in this folder); one config, `assets/beats.js`, holds size, duration and layout for all of them.

```
# preview any beat at any time (serve this folder over HTTP, then open)
python3 -m http.server -d explainer/diagrams/hf2d 8123      # http://localhost:8123/dev.html?beat=fix_vertical&t=3.3

# render (HyperFrames CLI, v0.10.45 here; `-q looks` is CRF 16)
export PUPPETEER_EXECUTABLE_PATH=/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell
cd /home/user/heygen-com/hyperframes
node skills/hyperframes/scripts/plugin-cli.mjs render /home/user/blender-hewn/explainer/diagrams/hf2d -c fix.html \
     -o /home/user/blender-hewn/explainer/diagrams/out/hero2d_fix.mp4 -q looks -w 2 --fps 30 --no-wait

# beats.json for all six (needs puppeteer-core; PUPPETEER_CORE=/path/to/puppeteer-core/lib/puppeteer/puppeteer-core.js if it is not installed next to it)
node explainer/diagrams/hf2d/make_beats.mjs [outDir]

# every number above
python3 explainer/diagrams/verify_diagrams.py
```

HyperFrames' `check` and `snapshot` want a project folder with an `index.html` (a copy of the page and an `assets` link), not a bare page. The data the
pictures use, `assets/data/row_data.js` and `ring_data.js`, are copies of what `explainer/diagrams/export_hf_data.py` writes to `hf/assets/data/` (it reads the
cache `hewn_data.py` builds with `bpy` from the real post); `verify_diagrams.py` needs only numpy, pillow and ffprobe and re-derives the port's numbers from that cache.

## 11. Left in place

The 3D scratch work (`hf/`, `proto_world.py`, the three still PNGs of the beach world and the glass tube) is untouched, as asked. `out/legacy_2d/` holds the
earlier 2D drafts. `motion_test.html`, `style2d.html` and `dev.html` are kept (the motion test, the style stills and the preview page).
