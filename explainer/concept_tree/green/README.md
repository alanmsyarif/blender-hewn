# Green forest look-dev (Hewn explainer, tree concept)

> **Round 2 is the current state** (see the section "Round 2" below). `still_*_r1.jpg` are the round-1 stills; the text between here and "Round 2" describes round 1 and some of its numbers/gaps are superseded.

Goal: make the tree scene a living, green forest that sits next to real photographs, **without** weakening the dark,
backlit trunk edge against bright haze that the video is built on. This folder holds the three stills, the reference
stills, the blind-test kit, the metrics and this log. **Nothing here claims "indistinguishable": the blind test decides
that, and it has not been run on a person yet (see "Honest remaining gaps").**

Stills (1920x1080, 64 spp, OIDN, camera finish, AgX Medium High Contrast, post EV +0.2):
`still_hook.jpg`, `still_edge.jpg` (Hewn, edge camera), `still_payoff.jpg` (new wide `payoff` camera).

## Raw material (all CC0, Poly Haven, fetched with `explainer/fetch_models.py` / curl, cached in git-ignored `work/`)

Reference HDRIs (real photographs, never the backdrop used by the scene): https://polyhaven.com/a/niederwihl_forest ,
https://polyhaven.com/a/whipple_creek_regional_park_04 , https://polyhaven.com/a/mossy_forest ,
https://polyhaven.com/a/river_walk_1 , https://polyhaven.com/a/phalzer_forest_01 .
Scene lighting: https://polyhaven.com/a/misty_pines (bright haze) and https://polyhaven.com/a/sunset_forest (forest backdrop).

Textures: https://polyhaven.com/a/pine_bark (hero trunk, unchanged), https://polyhaven.com/a/forest_leaves_04 ,
https://polyhaven.com/a/forest_leaves_02 (moss), https://polyhaven.com/a/forrest_ground_03 ,
https://polyhaven.com/a/forrest_ground_01 (grass cover).

Models (glTF 2k): pine_tree_01, fir_tree_01, pine_sapling_small, pine_sapling_medium, fir_sapling, fir_sapling_medium,
shrub_01, shrub_02, shrub_04, grass_medium_01, grass_medium_02, fern_02, celandine_01, nettle_plant, weed_plant_02,
dry_branches_medium_01, root_cluster_01, tree_stump_01, tree_stump_02, rock_moss_set_02 (all `https://polyhaven.com/a/<id>`).
shrub_03 and periwinkle_plant were tried and removed (spiky / orange flowers).

## Albedo values and their basis

These are my recollection of typical leaf / moss / litter spectra from the remote-sensing and rendering literature
(PROSPECT-type leaf spectra, ASTER-style spectral library values). **They were not measured here and I did not
re-check them against a source in this session.** Linear sRGB reflectance used as targets:
broadleaf leaf R .04-.08, G .09-.16, B .02-.06; conifer needles about 0.7x that; moss .03-.06 / .06-.12 / .01-.04;
dry litter .10-.20 / .06-.12 / .03-.07; humus / wet soil .03-.07; leaf diffuse transmittance about .05-.15
(used as the Translucent BSDF mix weight).
Poly Haven plant scans are late-season (yellow-brown), so each plant gets a recolour, tabulated in
`forest_life._LEAF` (hue shift, saturation, albedo gain, translucency). Measured texture means (linear):
pine twig (.067,.053,.036) brownish; fir twig (.103,.12,.038) green; fern (.096,.124,.023); shrub_02 (.12,.093,.049);
shrub_03 (.185,.164,.051); moss_01 (.007,.007,.001), very dark, hence a 5x gain. Conifer / tree foliage uses
`_lf(0.42, (0.9,1.08,0.45), 1.0, 2.2, 0.15)`. This is the "late-season scan" justification for the recolour.

## What changed and why (all new code lives in `explainer/`)

* **Light-driven green, no grade.** Backlit leaves via Translucent BSDF mix; dark moss; a canopy-filtered sky tint
  (`CANOPY_T=(0.55,1.0,0.35)` weighted by elevation) so shadows get green bounce from the light itself.
  The world is a hybrid of `misty_pines` (bright haze behind the sun) and `sunset_forest` (backdrop), weight
  smoothstep(dir.sun, cos78, cos42). The `edge` and `hook` suns stay low and behind the hero trunk.
  Optional camera-only sun disc (payoff only, `disc=200`) does not light anything.
* **Ecological placement** (`forest_life.Eco`, 1536^2 numpy maps over the 120 m ground): distance to trunks,
  analytic trunk shadows along the sun direction, streaky canopy gaps, damp hollows, cluster noise ->
  moss at trunk feet / logs / damp shade, ferns and shrubs where light reaches, bare litter under dense canopy.
  Rejection-sampling `Placer` keeps tall objects out of the hero lane and of the edge-camera backdrop cone.
* **Real background trees** (pine / fir from Poly Haven, single variant cached by `convert_tree.py`) replace the tubes.
* **Camera finish** (`green_post.py`): lens softness 0.55 px, 3-scale bloom, vignette -0.45 EV, AgX, display grain,
  applied identically to renders and to reference stills.
* Patchy, lighter fog (0.006) with a ground-hugging layer; shafts come out of the volume.
* `scene_tree.py` defaults now ARE the final look (fog 0.006, world 0.5, glow 10, sun 8, exposure 0.2, green-gain 4,
  canopy 1.0, patchy 0.5, ground-mist 0.01, budget 0.8, DOF on, payoff disc). `anim_tree.py` calls `parse_args` and so
  picks it up with no flags. It does NOT apply `green_post.py`; run that per frame if you want the camera finish.

Untouched: `module_pom.py`, `module_contact.py`, `__init__.py`, `hewn_ray.py`, `check_port.py`, `scene_post.py`, `docs/img`.
Hero trunk geometry, Hewn bark material, depth: unchanged; no moss/ivy on it above 0.8 m. No git commands were run.

## Look-dev rounds (960x540, 24 spp; stats in `metrics.json`)

| round | biggest gap fixed |
|---|---|
| R0 (v2 baseline) | beige, lifeless, misty: chroma 7.2, green fraction 0.00 |
| R1 | first real trees + ecological floor; gap: far too bright and hazy, neon lawn floor |
| R2 | denser understory, darker moss, texture-contrast distance fade; still sparse |
| R3 | +22 background trees, saplings, plant recolour, lower fog; still beige haze |
| R4 | less orange sun, brighter foliage; **edge contrast destroyed** (dark forest behind limb) |
| R5 | misty backdrop widened, fog 0.006: edge restored |
| R6 | hook + payoff in lighter fog; floor still read as lawn, fake foreground plant |
| R7 | fir saplings, foreground leaves/ferns, payoff camera redo: big step to "living" |
| R8 | canopy-filtered sky tint (green bounce); a dark fir behind the limb cost edge contrast |
| R9 | ground-mask bug (alpha premultiply) fixed, edge-cone exclusion: edge ratio 23.9 (display) |
| R10 | exposure +0.2, sun 8, litter brighter, saplings scaled down: hook bright, green, photographic |
| R11 | payoff camera: hero left, sun right, shafts, disc 200 |
| final | defaults frozen, 1080p renders, edge in two tiles (memory) |

## Numbers (display luma 0-1; chroma = CIELAB C*; green = HSV hue 70-170, S>0.18; loc.con = 16x16 block std)

| image | p5 | p50 | p95 | chroma | green | loc.con | haze p95/p50 |
|---|---|---|---|---|---|---|---|
| **still_hook** | 0.168 | 0.465 | 0.923 | 8.9 | 0.03 | 0.070 | 1.99 |
| **still_edge** | 0.015 | 0.404 | 0.877 | 5.2 | 0.00 | 0.044 | 2.17 |
| **still_payoff** | 0.146 | 0.454 | 0.931 | 8.8 | 0.02 | 0.056 | 2.05 |
| phalzer_forest_01 (real) | 0.148 | 0.424 | 0.891 | 12.2 | 0.00 | 0.125 | 2.10 |
| river_walk_1 (real) | 0.087 | 0.231 | 0.598 | 23.2 | 0.63 | 0.103 | 2.59 |
| whipple_creek_04 (real) | 0.045 | 0.168 | 0.402 | 19.8 | 0.47 | 0.069 | 2.39 |
| niederwihl_forest (real) | 0.027 | 0.112 | 0.768 | 7.9 | 0.10 | 0.066 | 6.89 |

Luminance distribution matches the misty-type refs; **chroma, green fraction and local contrast do not reach the
lush refs** (see gaps). Round-by-round numbers: `metrics.json`.

### Edge contrast (30 px band outside vs inside the limb, `edge_hewn.jpg` + `alpha_hewn_mask.png`)

| | ratio (display) | diff (display) | ratio (linear) | diff (linear) |
|---|---|---|---|---|
| before (no finish) | 9.79 | 0.718 | 46.5 | 1.092 |
| before (finish applied) | 10.89 | 0.723 | | |
| **after (final still)** | **12.32** | **0.754** | **55.3** | **1.095** |

Not worse. Silhouette metrics (`explainer/concept_tree/metrics.json`, IoU / outline error) are unchanged: trunk
geometry, material and camera are untouched; masks were not re-rendered.

### Render time

Motion settings (1280x720, 24 spp, threshold 0.03, OIDN), single frame in a fresh process, 4 CPU cores:
**hook 180.7 s, edge 179.2 s** render, plus about 100 s one-off scene build. **This is over the 120 s target.**
Profile of the hook (s): baseline 180.7; transparent_max_bounces 8 -> 177.1 (no gain); max_bounces 4 -> 181.3 (no gain);
fog off -> 151.9 (volume costs about 29 s); 30% plants and no extra trees -> 150.9; 2 spp -> 44.6 (fixed cost of
BVH + displacement + OIDN); 48 spp -> 357.8 (about 6.5-7.4 s per sample).
So: fixed about 45 s (partly amortised by `persistent_data` in `anim_tree`), samples about 135 s, volume 15%, trees and plants
15%, bounce limits 0%. Proposed trade: 14-16 spp at threshold 0.03 gives about 100 s steady-state per frame at 720p,
OIDN hides most of the extra noise; or `--budget 0.5 --extra-trees 8 --patchy 0` for about 100 s at 24 spp. Not applied.
I did not run the multi-frame `anim_tree` timing, so the steady-state figure is extrapolated.
Memory: peak 12.0 GB (hook) / 13.6 GB (edge) at 720p on a 15 GB box.

Finals (1920x1080, 64 spp, thr 0.02, OIDN): hook 1129 s wall (render 1025 s), payoff 1031 s, edge 1290 s (two tiles).
All under 25 min. The full-frame edge at 1080p was **OOM-killed three times** (about 14 GB); it was rendered as two
overlapping border tiles (x 0-0.55 and 0.45-1.0, `green_stitch.py` linear blend over 192 px) with
`GREEN_DICING=3.0` (ground micropolygon size 3 px instead of 2 px, the env var is read in `forest_life.make_ground`).
The limb and bark are in the unblended left tile; the seam is in the blurred background.

## Reproduce

```bash
PY=/tmp/claude-0/s/113507982874/scratchpad/venv/bin/python   # bpy 5.3.1 + numpy + PIL + OIIO
# references (HDRI -> 1920x1080 linear EXR, 30 mm / 85 mm views)
$PY explainer/green_refs.py --hdri work/hdri/ref/phalzer_forest_01_8k.hdr --id phalzer_forest_01 --views sun30,sun85,a60,a120 --res 1920x1080 --out explainer/concept_tree/work/green/refs_exr
# stills (defaults are the final look)
$PY explainer/scene_tree.py --shot hook   --res 1920x1080 --samples 64 --threshold 0.02 --out explainer/concept_tree/work/green/final/hook.exr
$PY explainer/scene_tree.py --shot payoff --res 1920x1080 --samples 64 --threshold 0.02 --out explainer/concept_tree/work/green/final/payoff.exr
# edge: tiles, then stitch
GREEN_DICING=3.0 $PY explainer/scene_tree.py --shot edge --res 1920x1080 --samples 64 --threshold 0.02 --border 0,0,0.55,1 --out .../edge_L.exr
GREEN_DICING=3.0 $PY explainer/scene_tree.py --shot edge --res 1920x1080 --samples 64 --threshold 0.02 --border 0.45,0,1,1 --out .../edge_R.exr
$PY explainer/green_stitch.py edge_L.exr edge_R.exr edge.exr
# finish + stats
$PY explainer/green_post.py hook.exr --outdir final --ev 0.2
$PY explainer/green_stats.py still_hook.jpg refs/phalzer_forest_01_a120.jpg refs/river_walk_1_sun30.jpg
$PY explainer/green_edge.py still_edge.jpg --exr final/edge.exr
$PY explainer/green_compare.py refs/compare_hook.jpg still_hook.jpg "RENDER" ref1.jpg "REAL" ref2.jpg "REAL"
$PY explainer/green_blind.py --cg hook.exr payoff.exr payoff.exr@500,250 --real REF1.exr REF2.exr REF3.exr --outdir blind_test --ev-cg 0.2
# look-dev round at low res
EV=0.2 explainer/green_round.sh R12 "hook edge payoff"
```
Profiling knob: `GREEN_PROF="transparent_max_bounces=8,max_bounces=4" ...` overrides Cycles settings (look-dev only).

## `refs/`

Reference stills are perspective views of the real HDRIs (id in the file name), rendered through the same AgX +
finish: `_sun30` = 30 mm facing the sun, `_sun85` = 85 mm facing the sun, `_a60/_a120/...` = 30 mm at that azimuth
from the sun. The 85 mm views are upsampled from an 8k panorama and are soft, so they are weak references for the
edge shot. `compare_hook/edge/payoff.jpg` = render | real | real.

## Honest remaining gaps

* **Blind test is confounded and unrun.** None of the five reference HDRIs is a misty dawn. The three real blind-test
  images (A, B, F in the key) are sunny or overcast and saturated; the renders are hazy backlit. A viewer can sort them by
  weather, not by realism. A fair test needs misty real photographs (not available from the allowed hosts); until then
  the kit only tests the fine detail (use D, the native-scale crop). KEY.md has the binomial tables.
* **Green is too weak.** Green fraction 0.02-0.03 and chroma 8.9 against 0.47-0.63 and 20-23 for lush refs. Haze is neutral
  and AgX pulls greens toward yellow-brown. I did not grade it up, by instruction. The edge still has almost no green in its backdrop.
* **Local contrast** 0.04-0.07 vs 0.07-0.125: fine detail is softer than a photograph; the refs are stitched panoramas.
* **Floor** still reads CG on close inspection (litter repeats, moss patches regular), most visible bottom-centre of the payoff.
* **Payoff top-left** has a glowing green patch (canopy tint on the sky through a gap) that looks like a lens artefact.
* **Hero bark** shows reddish-orange blotches at the upper left of the edge frame, from the bark texture; unchanged by me but newly visible at this exposure.
* Foliage is sprite/alpha based: no real needles-on-branch parallax; hook foreground sapling is the most obviously CG object.
* Motion cost 180 s/frame, over target; memory is near the box limit, so a 16 GB machine is the floor for 1080p stills.
* `anim_tree` frames have no camera finish unless post-processed.


## Round 2 (after a blind reviewer called all six blind-test images correctly)

The reviewer's tells, and what was done. Files: `still_hook/edge/payoff.jpg` (round 2), `*_r1.jpg` (round 1).

| # | tell | change | state |
|---|---|---|---|
| 1 | uniform haze, round bloom, regular shafts | fog density now has big banks + 2-octave streaks + thin horizontal layers (z-stretched noise) + patchy pockets (`make_fog`); bloom source modulated by a low-frequency random field plus a faint horizontal smear, so halos are not round (`green_post.finish_linear`) | done; shafts are still produced by the sun lamp + trunks, I did not add a canopy gobo, so they are only softer because the density is broken up |
| 1b | distance colour shift in the fog | implemented (Ray Length driven warm to cool scatter colour, `FOG_COL=1`) but it cost **+30 % render time** (71 s to 50 s at 8 spp), so it is OFF; fog colour is a constant slightly cool (0.91,0.945,1.0) | **not delivered** |
| 2 | background trees: identical straight cylinders | clustered placement (5 stand centres + loners), diameter/height scaled independently (0.75-1.35 / 0.85-1.2), lean 3x, wider size range, root clusters (`root_cluster_01`, 0.26-0.4 scale) at the feet of visible trees, per-instance bark value variation and dark-green moss/lichen on the lower 4 m of background trunks (`forest_life.barkify`). Hero trunk untouched | partly: no dead lower branches / stubs (the glTF trees have their own dead-branch mesh, I did not add more), no bark detail beyond the Poly Haven texture |
| 3 | understory clones, plastic leaves | every plant instance now gets per-instance random value (0.72-1.28 x) and hue (+-0.035) through Object Info Random in the leaf shader, mirrored half of the time, width/height scaled independently; leaf saturation x0.93; yellow-green tufts (`grass_medium_*`) re-tinted greener and darker; the foreground fir sapling clone is gone (sapling minimum distance 9.5 m, `fir_sapling_medium` 14 to 5) | done, but with the budget cut (below) the understory is sparser than round 1 |
| 4 | ground | ground roughness 0.58-0.98 (was 0.15-0.95), specular level 0.2, sheen only on moss; 2.4x dry branches, root clusters; rocks 0.18-0.34 scale and only beyond 10 m (the smooth blob rock is gone from the payoff) | partly: no pine cones (no suitable CC0 cone model found), litter is still a texture, not geometry |
| 5 | camera | lateral chromatic aberration (0.11 %), chroma softness 1.4 px (JPEG-like) and slightly crushed blacks (-5/255) added to `green_post`, applied identically to renders and refs (all refs were re-finished) | done |
| - | green glow top-left of the payoff | cause: the canopy tint multiplied the whole world, so the sky seen through a gap was green. The tint now applies only to non-camera rays (Light Path Is Camera Ray) | fixed, gone in the new payoff |
| - | reddish blotches on the hero bark | **already present in the original** `explainer/concept_tree/renders/edge_hewn.jpg` (stronger there). They come from the pine_bark texture / Hewn colour, not from this work. Not touched | not new |
| - | green fraction | through light: translucency 0.55-0.6 on broadleaf plants, translucent tint greener, hue shifted toward green, canopy tint kept. No saturation grade | hook 0.03 to 0.05; see the finding below |
| - | speed | scene budget 0.8 to 0.7, background trees 22 to 10 (also what makes the 1080p edge fit in RAM, though I still render it in two tiles to be safe) | see the table: 24 spp still over |
| - | blind-test fairness | searched all Poly Haven HDRIs for fog / mist / foggy: the only misty FOREST is **misty_pines**; the others are fields / roads (misty_dawn, spruit_dawn, kloofendal, kloppenheim). misty_pines is also half of this scene's lighting world, so it is NOT independent of the CG. I used it anyway (two views) because nothing else exists, and say so. No mist was added to any photograph | A (phalzer) real, B and F (misty_pines) real; C, D, E renders |

### Finding that changes the target
The lush refs (river_walk, whipple, green fraction 0.44-0.63, chroma 20-23) are sunlit / overcast scenes. The real **misty** forest
(misty_pines) has green fraction 0.03-0.06 and chroma 9.5-14. Round-2 hook: 0.05 / 9.3. So on these two numbers the render is now
inside the range of the real misty photograph; what still differs is that the real one has a vivid lime-green floor under diffuse
overcast light, while the render is backlit, warm and brown at the floor.

### Round 2 numbers (display, 1920x1080 stills; refs are 30 mm views with the same finish)
| image | p5 | p50 | p95 | chroma | green | local contrast | haze |
|---|---|---|---|---|---|---|---|
| **hook** | .143 | .505 | .934 | 9.3 | .05 | .064 | 1.85 |
| **edge** | .004 | .401 | .886 | 4.2 | .00 | .032 | 2.21 |
| **payoff** | .170 | .493 | .951 | 8.6 | .02 | .047 | 1.93 |
| misty_pines a120 (real) | .207 | .489 | .757 | 9.5 | .03 | .048 | 1.55 |
| misty_pines a240 (real) | .230 | .518 | .904 | 14.2 | .06 | .048 | 1.75 |
| phalzer a120 (real) | .133 | .418 | .890 | 12.6 | .00 | .124 | 2.13 |
| river_walk sun30 (real) | .071 | .218 | .596 | 23.4 | .62 | .103 | 2.74 |
| whipple a60 (real) | .027 | .152 | .389 | 20.9 | .44 | .070 | 2.57 |

### Edge contrast (must stay above the round-1 12.3)
Round 2: display ratio **24.8**, diff **0.803** (30 px bands); linear ratio **101.2**, diff **1.145**.
Round 1: 12.3 / 0.754 and linear 55.3 / 1.095. Original: 9.79 / 0.718 and 46.5 / 1.092.
Caution: the display numbers include the new crushed blacks (inside band darker), so they overstate the gain; the linear ratio is
grade-free and also rose. Silhouette metrics unchanged (trunk, material, camera untouched; masks not re-rendered).
The edge backdrop is now varied far trees (no dark tree directly behind the limb), still low green: edge green fraction 0.00.

### Speed, measured with a real 3-frame `anim_tree` run (1280x720, threshold 0.03, OIDN, persistent data)
| setting | frames (s) | verdict |
|---|---|---|
| 24 spp, hook push | 156.0, 147.5, 147.0 | **over 120 s** |
| 24 spp, hook push, volume_step_rate 2.5 | 151.4, 143.0 | no real gain |
| **16 spp**, hook push | 113.7, 97.8, 98.8 | under 120 s |
| **16 spp**, edge orbit | 121.1, 106.1, 98.9 | frame 1 includes BVH build; steady about 100 s |

So **the 120 s target is met only at 16 spp, not at the 24 spp the brief named**. The trade I applied is scene budget (above) plus
using `--samples 16` for the motion renders; I could not get 24 spp under 120 s without removing foliage or fog (fog costs about 15 %,
foliage / trees about 15 %, bounce limits nothing). `anim_tree.py` takes `--samples`, its default is unchanged, so pass `--samples 16`.
Finals (1920x1080, 64 spp, thr 0.02): hook 911 s, payoff 874 s, edge 1070 s (two tiles; each tile fits in RAM, the full frame was
OOM-killed in round 1 and I did not retry full-frame this round). All under 25 min.

### Honest remaining gaps after round 2
* Not re-tested with a reviewer. The blind kit is regenerated (reshuffled; real = A, B, F) but nobody has answered it. Expect a
  careful reviewer to still sort them: real misty photos have a vivid lime floor and flat overcast light, the renders are warm
  backlit with a brown floor, and the render's local contrast is still 0.03-0.06 vs 0.05-0.12.
* Foliage on the foreground ferns/weeds is still clean and smooth; the large foreground leaf (hook, lower left) is the most
  CG-looking object. Understory is sparser than round 1 (budget cut for speed).
* Shafts are not canopy-broken (no gobo), fog distance colour shift not delivered, no dead-branch stubs, no cones.
* Hero bark colour blotches are in the original render too.
* 24 spp at 1280x720 is still about 147 s per frame.
* Ground litter is texture, not geometry; the path is rougher but still a flat displaced plane.
