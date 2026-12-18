# STYLE3 : the premium look ("precise and cinematic")

The explainer's second look. Same story, same beats, same data and honesty as the first look (`REVIEW.md`, `scenes.js`, `world.js`, `fx.js` : untouched);
only the look and the camera work change. Closer to a high-end product film than to a cartoon : a quiet basalt ground, thin precise lines, one soft light,
type that does not shout, motion that carries the energy.

**Removed for good** : Ray's face/eyes and the dizzy stars, cartoon sun and clouds, hazard-stripe paint, thick black outlines, chunky stroked type, back-ease
overshoot and bounces, screen shake, saturated toy colours.

Everything below is what the three style frames, the Fix motion test and the caption sample actually use. Code : `assets/p3/` (`look.js` palette / beam / marks /
type / callouts, `world3.js` the limb drawing, `scenes3.js` the three scenes, `boot3.js` the finish), `caption3.py` (PIL, for the rough-cut builder).

---

## 1. Palette

| role | hex | notes |
|---|---|---|
| ground (centre → edge) | `#1d1f23` → `#181a1d` (55 %) → `#151618` | `radial-gradient(ellipse 78% 86% at 50% 42%, …)`; brand basalt |
| surface / rule | `#272a30` / `#343840` | panels, hairlines (little used) |
| **chalk** (headlines, rims, beam core) | `#F2F3F5` | |
| **muted** (labels, leaders, ghost lines) | `#B8BCC4` | |
| **iron oxide** (the painted band) | `#A83E1A` at **35 %** + 1 px hatch `#EA855D` at 62 % | "painted, not there" |
| **accent : fake / ordinary** | `#EA855D` | iron-oxide bright; ticks, "ordinary" labels, accent words about ordinary parallax |
| **accent : Hewn / real** | `#8FC6E8` | cool desaturated sky; the slip, the sweep, the pixel that turns sky, accent words about Hewn |
| shadow ink / scrim | `#08090A` / `#0B0C0E` | |
| stone | the **real albedo, graded** | luminance 85..175 → 64..123, 50 % of the chroma kept (`grade()` in `look.js`). Stone fill and pixel tiles use the same grade, so a tile looks like the stone it stands for |

One accent per line of type, at most one accent **word**. Orange talks about the ordinary / the fake, sky talks about Hewn / the real; never both on one word.

## 2. The finish (all scenes)

* ground as above; **vignette** `radial-gradient(ellipse at 50% 46%, rgba(8,9,10,0) 54%, rgba(8,9,10,.36) 100%)`;
* **grain** : a seeded 256 px noise tile (128 ± 36 ± 14), `mix-blend-mode: soft-light`, opacity 0.30, **static** (not animated: it costs nothing in the encoder and
  reads as film stock, not as noise);
* no outlines anywhere; lines are 1–2.6 px; light is a soft bloom made of stacked low-alpha strokes (no blur filters, so it is cheap and deterministic).

## 3. Type

### 3.1 Headlines (diagram clips, HTML)

* **Bricolage Grotesque Bold 700**, sentence case, **84 px** (range 64–96), `line-height 1.08`, `letter-spacing −0.025em`, chalk `#F2F3F5`, **no outline**.
* shadow only : `text-shadow: 0 1px 2px rgba(8,9,10,.55), 0 3px 22px rgba(8,9,10,.45)` (on the basalt ground this is enough; over footage use the caption pair, 3.3).
* position : top-left, left edge **x = 120**, box top **y = 84** (cap top y 100, baseline y 156, descender y 169 at 1080p). One accent word (sky or orange as in 1).
* entrance **per word** : fade + **14 px** slide up, `power3.out`, **340 ms**, stagger **75 ms**. Exit : fade + 6 px up, `power2.inOut`, 260 ms. Never a back-ease, never a scale pop.
* minimum hold ≥ **1.4 s** for a three-word headline (≈ 0.5 s + 0.3 s per word, the reading floor HyperFrames' check uses); two headlines never overlap on screen (≥ 0.25 s gap).

### 3.2 Labels (HTML, mono)

* **JetBrains Mono Regular 400, 26 px** (range 22–26), `letter-spacing 0.02em`, muted `#B8BCC4`, same shadow as the headline. Row labels may take the accent colour of their row
  (`ordinary` `#EA855D`, `hewn` `#8FC6E8`).
* a **callout** = anchor dot (r 2.6, chalk) in a thin ring (r 6, 1 px, 55 %), a **1 px** leader (`#B8BCC4` at 80 %) that bends once and ends in a short horizontal **rule** under the
  label (rule length = label width + 14 px, the label sits 9 px above it). No boxes, no pills, no arrows.
* entrance : the leader draws on (`expo.out`, 420 ms), the label fades in over its last 60 % with a 10 px slide (`power3.out`); exit 300 ms `power2.inOut`.
* hold ≥ 0.5 s + 0.3 s per word (a 3-word label ≥ 1.4 s, a 2-word one ≥ 1.1 s). 26 px is below HyperFrames' 28 px "phone" floor : the check warns (`text_below_floor`) on purpose,
  labels are secondary annotation, the message is carried by the 84 px headline.

### 3.3 Captions over footage (PIL : `caption3.py`) — the treatment the rough-cut builder reuses

Sample : `out/style3_caption.png` ("One is **a tube**." over `explainer/stills/hero_post_hewn.jpg`).

| | value (1920×1080; everything scales with the short side / 1080) |
|---|---|
| font | `explainer/diagrams/fonts/BricolageGrotesque-Bold.ttf` (Bold, **not** ExtraBold), RAQM layout (kerning) |
| size | **84 px** (`SIZE`) ; headline-sized, sentence case (never all caps) |
| tracking | **−0.025 em** (`TRACKING`), applied glyph by glyph on top of the font's kerning |
| colour | chalk **#F2F3F5**; the accent word(s) **#EA855D** (fake / ordinary) or **#8FC6E8** (Hewn / real); no outline, no stroke |
| shadow (two layers, no outline) | (a) dy 2 px, σ 2 px, α .55 ; (b) dy 6 px, σ 14 px, α .50 ; colour `#08090A`. CSS equivalent `0 2px 4px rgba(8,9,10,.55), 0 6px 28px rgba(8,9,10,.5)` |
| position | centred horizontally; **baseline y = 936** (86.7 % of the height). Two lines : line height 1.1 em, last line on the baseline. Portrait 1080×1920 : baseline at 76 % of the height |
| scrim (bright footage) | a bottom gradient `#0B0C0E` from **52 %** of the height (α 0) to the bottom (α **0.72**), smoothstep. Measured on the hero still : chalk 10.6 : 1, the orange accent 3.7 : 1 (3.1 : 1 with a 0.64 scrim, 1.3 : 1 without one : the orange needs it on sand). The scrim enters and leaves with the text |
| entrance (per word) | fade + **14 px** slide up, `power3.out`, **320 ms**, stagger **70 ms** per word (spaces are not words) |
| exit | fade over **240 ms** `power2.inOut`, drifting **6 px** up; the scrim follows |
| hold | ≥ 1.4 s for three words, ≥ 0.5 s + 0.3 s per word |

```python
# explainer/diagrams/hf2d/caption3.py
from caption3 import draw_caption3, ACCENT_ORDINARY, ACCENT_HEWN
frame = draw_caption3(frame, [("One is", None), ("a tube", ACCENT_ORDINARY), (".", None)], t_rel, dur=2.4, centre_y=905)   # t_rel = seconds since it appeared
# or Caption3(w, h).set(words, t0, t1) / .draw(frame, t) for a caption that lives in a timeline
```

`draw_caption3` is shaped like the builder's `draw_caption` (parts, time since appearing, duration, vertical centre); word tiles are rendered once and cached. Write the
text in sentence case ("One is a tube.", not "ONE IS A TUBE"), and take **one** accent word per caption.

## 4. The drawing (the limb of the post, plan view)

All geometry is the port's (`assets/geo.js`, `data/row_data.js`, `data/ring_data.js`); this file only styles it. World unit : 1 mm = 10 px.

* **stone** : one soft horizontal gradient sampled from the real albedo along the outline (smoothed over ±260 samples, 60 % smoothed + 40 % mean, graded), ×0.95;
  light from the surface = 15 thin strokes of width 7·1.4ᵏ world px at 3.4 % each, using the same gradient ×1.5 (clipped to the stone), so the fall-off is smooth, not stepped;
  a **dark hairline seam** from each valley (1.6 px, `#08090A` 70 % → 0, 150–290 px long); fades into the ground far below (basalt 0 → 32 % → 92 %).
* **rim** : chalk **2 px** non-scaling line along the real outline, 95 %.
* **painted band** (what ordinary parallax paints : the zone between the smooth skin and the carved outline) : `#A83E1A` at **35 %** + an 8 px diagonal hatch, 1 px `#EA855D` at
  62 % (the pattern is scaled by 1/zoom so it stays 1 px at any zoom). Labelled **"painted, not there"**. It peels away from where the line crosses the skin (a soft-edged
  radial wipe, feather 420 px, `power1.inOut` over 3.0 s), so the band is "erased" by the truth.
* **skin** (the mesh's smooth circle, R = 240 mm) : chalk **1.5 px** hairline at 90 % (draws on left to right); once it no longer stops the line it becomes a **dotted ghost**
  (`2 7` dash, muted 1.25 px, 70 %), labelled "old smooth edge".
* **beam** : 4 stacked non-scaling strokes **30 / 15 / 7 / 1.8 px** at α **.035 / .06 / .12 / 1** on one gradient (chalk, alpha ramping 0.22 → 1 along its length; **sky tone after
  the line leaves the stone**, fading out). Core 1.8 px + soft bloom. **Head** = radial glow (r 30, white or sky) + core dot r 3.3.
* **hit** (ordinary) : a crisp small **flash** (core dot + ring, 0.22 s, `expo.out`) and a short **tick** (2 px, 15–18 px, `#EA855D`) across the skin, along its normal; it stays.
  **slip** (Hewn) : the beam simply continues, turns sky tone and fades into the dark; a sky ring marks where it leaves. **crossing** : a thin ring (1.5 px, r 5 → 26–30, 0.55 s, `power3.out`).
* **real-edge sweep** : a sky line (2.6 px core, 9 px and 22 px bloom, plus six wider low-alpha glows inside the stone) running along the carved outline, head `#E6F3FB`.
* **camera marker** : a column of small squares = the picture's pixels (338..351), 3.6–9.5 px, hairline `#B8BCC4`; the active pixel lights chalk. No eye, no face. Label "camera".
* **pixel tile** (Fix / Busted, 76 px) : flat square, hairline chalk rim 1.5 px, **no bevel, no gloss, no radius**; the colour is `grade(col_plain)` of the hero pixel (what ordinary paints).
  On Hewn it flips to **#8FC6E8** (crossfade 120–140 ms, `power3.out`) with a thin **2.5 px sky underline** wiping in (`expo.out`, 340 ms) and a quick radial glow (sky 55 % → 0 over 0.55 s).
* **pixel rows** (Pixels clip) : square tiles, **pitch 60, tile 59** (1 px gap), 28 tiles = 1680 px = the 120 px margins of the headline; same flat style, same flip, an underline
  per changed tile, a chalk 1.5 px hairline at each row's edge (348|349 ordinary, 341|342 Hewn) and a thin dimension bracket between the two edges.

## 5. Motion

* eases : entrances `power3.out` / `expo.out`, 250–420 ms; camera `power2.inOut` / `power3.inOut` 0.6–1.0 s; holds `sine.inOut`. **No `back`, no `elastic`, no bounce, no overshoot, no screen shake, no roll.**
* the camera is always slowly moving : a **±7 / ±5 px sine drift** on top of the tracks, expo/power push-ins into the moment (z .62 → 1.0 → 1.75 for the near miss), a pull-back for the sweep,
  a pan to the camera for the answer. Cuts between ideas are **match-cuts or dissolves**, not wipes with props.
* nothing moves without a reason : motion follows the light (the beam head, the sweep, the pulse back).

## 6. The Fix : the opening match-cut (read this before captioning it)

The scene opens **on the real render** (`hero_post_hewn.jpg`, a slow push-in 1 → 1.06 about (1180, 300), a soft top grade so the headline reads over the sky). Its right silhouette
(extracted by `make_edge.py` : sky mask, sub-pixel crossing, 301 points) is **traced** top to bottom (0.32–0.94 s), the render dims and desaturates (−72 % / −85 % over 0.95–1.6 s)
while the traced line **lies down** (1.0–1.7 s, `expo.inOut`, interpolated in a frame that rotates ≈ −98°) into the outline of the slice we study, and the drawing fades in under it.

**This is a device, not a registration.** The traced edge is the picture's *vertical* silhouette; the outline it becomes is the *horizontal slice* through the stone at the hero pixel's
row (`limb_level`), seen from above. They are two different sections of the same object. Do not say or caption "this is the same line"; "let's slice it" / "from above" is true.

## 7. Timelines (what happens when)

**Fix 8.0 s** (`motion3_fix.mp4`; cues in `out/motion3_fix.beats.json`) : 0.25 headline "The fix" · 0.32 trace starts · 1.0 edge lies down · 1.8 the line leaves the camera ·
2.54 enters the skin (paint peels) · 3.13 "Slips past" · 3.23 clears the last stone (4.2 mm clearance) · 3.86 leaves through the top · 4.65 "The real edge" · 4.7 sweep ·
5.5 the pixel, shown as ordinary paints it (stone) · 5.7 the answer travels back · 6.24 **pixel 345 turns sky**. Last label held 1.5 s.
**Busted 7.1 s** : first line stops on the skin 1.25 · volley of 11 lines (pixels 338..348, one every 0.1 s from 2.78, each accelerates and stops, flash + tick) · 4.75 the pixel is painted with stone.
**Pixels 6.0 s** : two rows of 28 tiles; Hewn's seven changed pixels (342..348) flip sky one after the other from 1.5 s (0.13 s apart), the edge hairlines and bracket, a push-in on the changed tiles.

## 8. What is data, what is stylised

* **Data (the port's, asserted by `verify_diagrams.py`)** : positions of every beam, the skin circle, the carved outline and its 11 stones, the verdicts (pixels ≤ 341 hit stone, 342..348 slip, 349+ miss the mesh),
  the clearance at the last shoulder (4.2 mm), the colours the tiles stand for (`col_plain` / `col_hewn`).
* **Stylised (not asserted)** : the grade of the stone and tiles (muted, not the exact albedo), iron-oxide band and hatch, the sky tone (a flat `#8FC6E8`, not the render's sky), bloom, grain,
  the camera marker at x = −1350 px (a cut-away, the real camera is far further), the render→diagram match-cut (6). **No numbers appear on screen.**

## 9. Files, render, checks

| file | what |
|---|---|
| `hf2d/fix3.html`, `busted3.html`, `pixels3.html` | the three pages (1920×1080; ids `hero3-fix` 8.0 s, `hero3-busted` 7.1 s, `hero3-pixels` 6.0 s); `dev3.html?scene=fix\|busted\|pixels&d=<s>` for development |
| `hf2d/assets/p3/*.js` | `look.js`, `world3.js`, `scenes3.js`, `boot3.js`, `edge_hewn.js` (generated by `make_edge.py`) |
| `hf2d/caption3.py` | the caption treatment in PIL (3.3) |
| `hf2d/make_beats3.mjs` | cue lists → `out/*.beats.json` (default `fix3`) |
| `out/style3_busted.png`, `style3_fix.png`, `style3_pixels.png`, `style3_caption.png` | the style frames (t = 4.1 / 3.5 / 1.95 s of the pages; the caption sample) |
| `out/motion3_fix.mp4` (+ `.beats.json`) | the 8 s motion test: H.264 yuv420p 1920×1080 30 fps, `-q looks` (≈ 14.7 Mbit/s) |

```
export PUPPETEER_EXECUTABLE_PATH=/opt/pw-browsers/chromium_headless_shell-1243/chrome-headless-shell-linux64/chrome-headless-shell
cd /home/user/heygen-com/hyperframes && node skills/hyperframes/scripts/plugin-cli.mjs render /home/user/blender-hewn/explainer/diagrams/hf2d \
    -c fix3.html -o /home/user/blender-hewn/explainer/diagrams/out/motion3_fix.mp4 -q looks -w 2 --fps 30 --no-wait
python3 explainer/diagrams/hf2d/caption3.py                                   # out/style3_caption.png
node explainer/diagrams/hf2d/make_beats3.mjs                                  # out/motion3_fix.beats.json
python3 explainer/diagrams/verify_diagrams.py                                 # data + deliverable checks
```

HyperFrames `check` (lint, runtime, layout, contrast) on the three pages : 0 errors. Remaining warnings, all by design : `text_below_floor` (26 px mono labels, 3.2),
Fix `line_unread` (the clip's last label "hewn · sky" is held 1.5 s; in the cut another scene follows).

Not yet in this look : sound, and a vertical Busted opening on a real vertical *plain* render (it is cut from the landscape still, see 10). The old look (`*.html`, `assets/scenes.js`, …)
is untouched and still renders.

## 10. The final clips of the cut (landscape and vertical)

The pages of sections 1-9 are the style frames and the motion test; the clips of the rough cut are their full-length versions, in the same look, at the exact slot lengths :

| clip | slot | pages (`hf2d/`) | files (`out/`) |
|---|---|---|---|
| Busted | 9.9 s | `hero3_busted.html`, `hero3_busted_vertical.html` | `hero3_busted.mp4`, `hero3_busted_vertical.mp4` (+ `.beats.json`) |
| Fix | 8.8 s | `hero3_fix.html`, `hero3_fix_vertical.html` | `hero3_fix.mp4`, `hero3_fix_vertical.mp4` (+ `.beats.json`) |
| Pixels | 6.2 s | `hero3_pixels.html` | `hero3_pixels.mp4` (+ `.beats.json`) |

All H.264 yuv420p, 30 fps, `-q looks` (CRF 16); landscape 1920×1080, vertical 1080×1920. The clip plays from t = 0, the voice-over starts 0.15-0.3 s in, and the cues land on the words :
**Busted** first line stops on the skin 2.9 s ("line of sight"), last tick 7.2 s, "Every line stops on stone" at 6.6 s ("always hits"), the edge never changes from 8.12 s;
**Fix** "Slips past" 3.87 s ("slips"), the tile flips to sky 5.79 s ("sky"), "Like real stone" 7.05 s; **Pixels** the seven changed pixels flip 2.35-3.19 s, the row is through by 3.3 s, the last frame is clean.
The Busted opening is the plain render's smooth edge, traced and laid down into the skin (the same device as 6).

**The vertical cuts** tell the same story at the same times (their `.beats.json` carry the same word / pixel / tap cues as the landscape clips; `verify_diagrams.py` asserts it, so one voice-over serves both).
Only the layout changes, for a phone :

* the opening is a vertical still (Fix : the repository's `short_hewn_edge_1080x1920.jpg`; Busted : a 607×1080 window of the plain still scaled 1.7778× (Lanczos), because there is no vertical plain render
  and Blender is not part of this machine), under a portrait grade; the traced edge is `edge_hewn_v.js` / `edge_plain_v.js` (`make_edge.py hewn_v plain_v`);
* the diagram sits in the lower middle (the camera's centre is at y = 1040), the camera's wide view is wider (0.5-0.55× where the landscape clips' is 0.62-0.66×) and it follows the line more, the labels are 32 px;
* headlines : Bricolage Grotesque Bold **100 px, x = 120, y = 480**, line height 1.04, two lines when long ("Sky between / the stones", "Every line stops / on stone", "The edge / never changes") : text y 474-701.
* **safe zones** : nothing in the top 18 % (y < 346) or the bottom 25 % (y > 1440), headlines inside y 380-900, headlines inside x 120-888 and labels inside x 120-772 (a callout's elbow slides along to keep its
  label inside, the side never flips) : the intersection of the clear areas TikTok, Instagram Reels and YouTube Shorts use (HyperFrames' `safeAreas.ts`), the labels being narrower because they sit low
  (TikTok's lower band is 120-780). `make_beats3.mjs` runs each vertical page frame by frame and writes the measured boxes to `out/*.layout.json`; `verify_diagrams.py` (G) asserts them.

HyperFrames `check` on the final pages : 0 errors. Remaining warnings, all by design : the 26 px label floor (landscape mono labels), `line_unread` for the short callouts (0.5-0.9 s, the voice-over says the same)
and for the closing lines (1.7 s, they land with the voice-over's last words).
