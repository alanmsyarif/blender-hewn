# Concept: "The tree that gives itself away"

An old pine trunk in a misty forest at dawn, **backlit** : the low sun is behind the trunk, so its edge reads against bright
fog. That edge is where ordinary parallax fails (a smooth tube outline) and where Hewn breaks the outline with the real
bark plates. Nothing here repeats `docs/img` or `explainer/stills` (no stone, brick, cobble, gravel, posts, beach, no
three-up).

## Deliverables

| file | what |
|---|---|
| `frame1_hook.jpg` | 1920x1080, wide establishing shot, the **Hewn** trunk, backlit (`renders/hook_hewn.jpg` is the same file) |
| `frame2_edge_plain_vs_hewn.jpg` | close, locked camera on the lit limb, **left plain parallax / right Hewn**, one vertical wipe |
| `frame3_hewn_vs_real.jpg` | same camera, **left Hewn / right true displacement** (dense mesh), same wipe |
| `renders/edge_{plain,hewn,gt}.jpg`, `renders/hook_hewn.jpg` | the raw individual renders (no wipe, no labels) |
| `renders/edge_camera.json`, `renders/hook_camera.json` | the cameras (Blender matrix, lens, shift, DOF, roll) |
| `renders/*.json`, `*.log` | render sidecars (args, seconds, quad counts) and Blender logs |
| `alpha/alpha_{plain,hewn,gt}_mask.png`, `alpha/*.json` | the silhouette masks the metrics are computed from (trunk alone, film transparent, same camera, alpha > 0.5) |
| `metrics.json` | IoU / outline error, plain vs GT and Hewn vs GT |
| `work/exr/` | the linear EXRs (git-ignored by the `work/` rule) ; `work/diag/` the diagnostics below |

Code : `explainer/scene_tree.py` (scene), `explainer/tree_metrics.py` (metrics, reuses `hero_metrics.mask_metrics`),
`explainer/tree_compose.py` (wipe + labels). `scene_post.py` is only imported for helpers, not edited.

## Assets (Poly Haven, CC0), in `work/ph/` and `work/hdri/`

* Bark : **pine_bark**, 4k diff / disp (16 bit PNG) / nor_gl / rough / ao, 2 m tile. https://polyhaven.com/a/pine_bark
  Chosen over knotted_pine_bark, bark_brown_02, jolcham_oak_bark_01, japanese_zelkova_bark, tree_bark_03 (compared on
  1k diff + disp) : its height map is large irregular plates separated by deep fissures with strong contrast, so the
  silhouette gets big chunks missing, not just ridges ; I expected the vertical-furrow barks (bark_brown_02, tree_bark_03) to give a
  straighter limb because the furrows run along it (judged from the height maps, not rendered). Used at 6.5 cm relief (Depth 0.065 m), one tile round the trunk.
* Ground : **forrest_ground_03** (pine needles, leaf litter), 4k diff / disp / rough, 2 m tile, two scales blended.
  https://polyhaven.com/a/forrest_ground_03 (the needle litter matches a pine forest ; the leaf/moss grounds do not).
* HDRI : **misty_pines** 4k. https://polyhaven.com/a/misty_pines  A pine forest in mist, so the far trunks and the soft
  bright haze come with it. It has no sun, so the sun is a lamp (below) and the HDRI is rotated to put its brightest
  mist behind the trunk, and dimmed overhead (canopy) so the fog is not lit like an overcast sky.

## Scene (`scene_tree.py`)

* Trunk : one analytic surface, 384 x ~290 quads (98k), with UVs, **Seamless (tile)** on, **no modifiers**, built exactly as
  scene_post's post : `module_pom.find_maps -> existing_maps -> generate`. Tapered (r 0.317 m at 1.3 m, circumference 2 m =
  one tile), leaning and bending (1.3 m off axis at 14 m), non-circular (lobes k = 2, 3, 5 : 3.0 %, 1.2 %, 0.4 %), a
  soft 5-lobe root flare. Versions : `hewn` = the add-on's path ; `plain` = same object with the `pom_II` attribute removed ;
  `gt` = dense mesh (0.6 mm node spacing where the camera looks, 1.95 M quads, graded elsewhere) pushed inward along the
  normal by (1 - h) x depth with h the generated `<material>_pom_height` image, Depth 0 material (as scene_post).
* Light : a real sun lamp, 6 W/m2, warm (1, 0.74, 0.50), 9 deg above the horizon, azimuth 64 deg (ahead and slightly right
  of the hook camera, ahead of the edge camera) ; it also drives Hewn's relief shadows. A soft hazy sun glow is added to the
  world shader. HDRI strength 0.5.
* Fog : a 260 m volume box (Volume Scatter, g = 0.55, density 0.010 /m at the centre, falling with distance and height,
  slow noise streaks), 1 volume bounce.
* Forest : ground plane with adaptive-subdivision displacement (undulations, litter mounds) + needle bump + AO darkening ;
  14 simple background trunks (same bark, bump only, no Hewn), 5 fallen branches. Same in every version.
* Cameras : `hook` 30 mm, 5.2 m away, f/3.2. `edge` 85 mm, 1.70 m from the limb at 1.95 m height (0.375 mm per pixel
  at the limb), f/9, **rolled 24 deg** so the limb crosses the frame diagonally (see "wipe" below).
* Render : Cycles CPU (4 cores), Blender 5.3.1, AgX "Medium High Contrast", exposure -0.2 EV, OIDN (RGB + albedo + normal,
  accurate prefilter), adaptive threshold 0.01, seed 3.

## Times

| render | res | samples (max) | render time |
|---|---|---|---|
| hook, Hewn | 1920x1080 | 192 | 1255 s (20.9 min) |
| edge, plain | 1920x1080 | 160 | 1152 s |
| edge, Hewn | 1920x1080 | 160 | 1193 s |
| edge, GT | 1920x1080 | 160 | 1081 s (8.6 GB peak) |
| 3 alpha masks | 1920x1080 | 64 | 153 / 161 / 168 s |

Scene build 20-30 s each (Hewn generate ~20 s).

Commands : `python explainer/scene_tree.py --shot edge --version {plain,hewn,gt} --res 1920x1080 --samples 160 --dof
--fog 0.010 --fog-height 7 --world 0.5 --sun 6 --glow 10 --exposure -0.2 --flare sharp --out X.exr` ; hook the same with
`--shot hook --samples 192` (default `--flare soft`) ; masks : `--mode alpha --samples 64` (no `--dof`) ;
`python explainer/tree_metrics.py --dir alpha --out metrics.json` ;
`python explainer/tree_compose.py --a A.jpg --b B.jpg --label-a .. --label-b .. --x 0.46 --out F.jpg`.

## Metrics (edge camera, alpha masks, 1920x1080; as `hero_metrics.py`)

| | IoU vs GT | outline error (px per GT outline px ~ mean outline distance) | limb offset vs GT, mean / max | limb roughness (RMS of the limb about its line) |
|---|---|---|---|---|
| plain | 0.9192 | **73.98 px** | 77.6 / 100 px | 0.61 px |
| Hewn | 0.9739 | **22.53 px** | 23.6 / 45 px | 2.83 px |
| GT | - | - | - | 7.49 px |

(1 px = 0.375 mm at the limb : plain is 2.9 cm out, Hewn 0.9 cm, because the GT is carved inward by (1 - h) x 6.5 cm.)
Hewn is **3.3x closer to the true outline than plain**, but it is **not** at the sub-pixel / 1 px agreement of the repo's post
hero (`stills/hero_metrics.json` : plain 10.0, Hewn 1.02 px). Its limb is still smoother than the real one (2.8 vs 7.5 px
RMS) and sits slightly proud of it (signed offset = +23.6 px everywhere : always outside GT, i.e. not enough carved).

Why (diagnostics, `work/diag`, 960x540, 16 spp, same camera, outline error plain -> Hewn) :
plain tapered cylinder 33.5 -> 3.3 px (10x) ; + bend, root flare, lobes k = 2,3 37.5 -> 10.3 ; + k = 5 (the final trunk)
37.5 -> 11.4 ; my first trunk, with lobes up to k = 9 and 3.4 % amplitude (1920 px) 75.9 -> 36.4 (2x). So the match degrades
as the trunk gets less cylindrical (curvature varying fast along the circumference) ; I softened the trunk to the "gentle
lobes" above and kept the numbers as they are rather than going back to a cylinder. Treat this as a real limit of the
method on strongly non-circular forms (or something in my trunk worth a look), not as noise.

## Does Hewn beat plain visibly here ? Honest answer

**Yes at this camera, but you have to be close and the relief has to be deep.** In frame 2 the plain half has a ruler-straight
limb (0.6 px RMS) with bark texture inside it ; the Hewn half has a ragged edge with notches where plates are missing and lit
flakes standing against the fog (frame 2, upper right). What made it visible : a 6.5 cm relief (5 cm in the first previews gave a gentler edge), 1.7 m camera distance with an 85 mm lens (0.375 mm/px), the limb lit by a raking backlight so the rim of the
plates catches orange against bright haze, and a rolled camera so the limb is diagonal and the wipe crosses it.
**At the wide hook shot (5.2 m, 30 mm, 3.2 mm/px) the Hewn limb's notches are small and subtle next to a plain one**; there the shot
sells the trunk through light and fog, not through the relief ; do not claim the silhouette effect from frame 1.
Against ground truth (frame 3) Hewn is clearly the same bark but the true displacement's limb is visibly more ragged.

The wipe : the limb is diagonal, so the left half shows the lower part of the limb and the right half the upper part of the
SAME limb (same render pair, same camera) ; they are not the same stretch of edge, and the wipe is at x = 0.46 so that each
side gets about half of it. A viewer comparing the halves directly is comparing plates at two heights.

## Things that look off / not done

* **Ground** : reads a little like sand, not leaf litter : the needle texture is under-resolved at 3-10 m, the litter has no
  twigs, cones, ferns or moss clumps. Biggest realism gap in frame 1.
* **Background** : trunks are procedural cylinders (bump only, no Hewn, all the same bark), and the HDRI's own pines show behind
  them as flat soft silhouettes. Fine in fog, but the left-hand ones look like cardboard tubes at full res.
* **Sun glow is partly faked** (analytic glow in the world shader, no sun disc) ; the god rays are subtle. The fog is
  homogeneous-ish with only a coarse noise.
* **GT frame** : a streaky band at x ~ 430-500, y ~ 500-700 (texture stretched on the dense mesh at grazing angle, a mesh/UV
  artefact of the ground-truth side, not of Hewn). 
* Edge frames were rendered with `--flare sharp` (my first root flare, which makes thin fins at the foot in the hook shot : see
  `work/hook_v1.log`, fixed by `--flare soft` for the hook) ; at the edge height (1.95 m) the flare adds < 3 mm, identical in
  all three versions, but the exact command above is needed to reproduce them.
* Hook trunk foot has no Contact blend into the floor (not used) ; a soft AO on the ground and the sunk base stand in.
* The roll (-24 deg) is a deliberate dutch angle ; `effective.horizon_*` in the camera JSON assume a level camera, use `matrix_world`.
* Labels on frames 2 and 3 (Inter) are a placeholder ; use the raw renders if the video adds its own typography.
