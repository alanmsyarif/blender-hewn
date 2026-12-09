# Hewn — development notes

Maintainer : Amsy3D. Target : Blender 5.0+ (developed on 5.3), EEVEE first, Cycles supported.

This document explains how the add-on works, how it is verified, and how it compares to the alternatives.

Two generations of figures are mixed here, and each is labelled :

- **Scanned sets** : Poly Haven CC0 texture sets, through the current code.
- **Photo figures** : older renders of three Unsplash photos whose height was integrated from a predicted normal map. That prediction step is no longer part of the add-on. The shader is the same; the maps and the Wall Fix code are older.

Contents :

- [Result](#result)
- [Pipeline](#pipeline)
- [Maps](#maps)
- [Shader](#shader)
- [Comparisons](#comparisons)
- [Verification](#verification)
- [Measurements](#measurements)
- [Development setup](#development-setup)
- [Limits](#limits)
- [Open work](#open-work)

## Result

### Pebble patch on sand (scanned sets)

A granite boulder on a patch of river pebbles bedded in rippled sand. Left to right : ordinary parallax with an alpha mask, Hewn, and the same height as true displacement on a dense mesh (ground truth). Same camera, sun and sky. EEVEE, 1920×1080, 256 samples.

![pebble patch, three versions](img/gravel_three.jpg)

Near edge at 100 %, Hewn left, ground truth right :

![near edge, POM and ground truth](img/gravel_crop_near.jpg)

Parallax with an alpha mask left, Hewn right :

![near edge, alpha mask and POM](img/gravel_crop_near_plain.jpg)

The mesh behind each version, edges one pixel wide :

![polygons](img/gravel_polygons.jpg)

| Part | Triangles |
|---|---|
| Pebble patch, Hewn | 2 |
| Pebble patch, ground truth (2 mm grid) | 1,685,268 |
| Sand (real geometry, identical in every version) | 6,013,512 |
| Boulder (scan, identical in every version) | 109,114 |

What this scene uses that one click does not give :

- **The patch outline is data prepared by the scene script.** The scanned height is lowered outside a hand-made mask (`h' = clip(h − (1 − mask), 0, 1)`), and `Floor Cut` then removes everything below the sand level. The add-on has the `Floor Cut` input; it has no mask option yet.
- **`Relief Shadows` is on** (off by default, see [Relief shadows](#relief-shadows)), so pebbles at the fringe cast their own shadows on the sand.
- **64 steps, 4 refines, 16 shadow steps** : twice the High preset.
- The scan's undulation wider than 15 cm was removed, so the pebbles sit on flat sand (9.9 cm of relief kept).

Script : `dev/scene_gravel.py`. Numbers are under [Pebble patch against two baselines](#pebble-patch-against-two-baselines).

### Sphere and plane (photo figures)

Top to bottom : colour + normal map only, Hewn, true displacement on a dense mesh.

![cobblestone](img/hero_cobble.jpg)

![stone wall](img/hero_stonewall.jpg)

![brick](img/hero_brick.jpg)

The relief is carved below the mesh, so the sphere is slightly smaller than in the first row. That is expected.

## Pipeline

```mermaid
flowchart LR
    mat[Material and files<br/>next to the colour image] --> find[find_maps]
    find --> height[Height]
    find --> normal[Normal]
    find --> other[Roughness, AO]
    normal -. no height .-> height
    height -. no normal / no AO .-> derived[Derived normal, AO]
    height --> wall[Wall, base, detail maps]
    mesh[Active mesh] --> bake[Bake per corner<br/>pom_dPdu, pom_dPdv, pom_II]
    height & normal & other & derived & wall & bake --> group[Hewn<br/>node group]
    light[Light object] -. drivers .-> group
    group --> bsdf[Principled BSDF]
```

| Step | File | Entry point |
|---|---|---|
| Find the user's maps | `module_pom.py`, `module_pbr_maps.py` | `find_maps(material, color_node)`, `map_role`, `sibling_maps` |
| Height conventions, derived maps | `module_pbr_maps.py` | `height_from_file`, `maps_from_height`, `apply` (sets without a height) |
| Mesh bake, images, node group, wiring | `module_pom.py` | `generate(obj, material, color_node, maps, depth, quality, tile, light, relief_shadows)` |
| UI | `__init__.py` | operator `spom.generate`, properties `scene.spom` |

The add-on has no dependency beyond what Blender ships. The zip is 0.113 MB.

## Maps

All of `module_pbr_maps.py` is numpy.

**Detection.** In this order :

1. What is wired in the material : a height into a Displacement or Bump node, a normal through a Normal Map node, roughness directly or as a channel of an ARM / ORM map through Separate Color, AO multiplied into the base colour.
2. Files next to the colour image named like it : Poly Haven (`diff/disp/nor_gl/nor_dx/rough/ao/arm`), ambientCG (`Color/Displacement/NormalGL/NormalDX/Roughness/AmbientOcclusion`) and common names (`albedo/basecolor/height/bump/normal/nrm/roughness/ao`), same resolution token preferred.

The sources are remembered on the group node, so a re-run finds them again. A colour image with neither a height nor a normal map is refused and nothing is created.

**Height.**

- 8-bit, 16-bit or float. 8-bit terraces are smoothed away, never by more than half a level.
- The file range used is its 0.1 % to 99.99 % percentiles : the deepest pits are clipped, the tops kept.
- With a Displacement node, Depth = its Scale × that range, and its link to the Material Output is muted (displacement would add the relief twice). Mid-level is ignored : the mesh is the top of the relief.
- Height 1.0 is the top of the surface (the mesh), 0.0 the deepest point. `Invert relief` is for maps where white is deep.
- It is packed in the .blend as a 16-bit PNG : 8-bit height terraces under parallax.

**Normal.** OpenGL or DirectX from the file name (`gl` / `dx`), else decided by comparing with the height's slopes, or forced in the panel. A missing normal map is derived from the height at the panel depth.

**No height map.** The normal map is integrated (`apply`) : a screened Poisson solve, long wavelengths damped and tilt removed, crevices separated from the top surface by a morphological closing, steepest gradients sharpened. This is the fallback, not the main path; a scanned height is always better.

**AO** is taken from the set. If the set has none it is computed from the height (horizon based, 8 directions). **Roughness is never invented** : without a roughness map the Principled's value is left alone.

**Wall**, **base** and **detail** maps serve the Wall Fix (see [Wall fix](#wall-fix)). They are computed at 2K for larger sets (`WALL_MAX_SIZE`).

Images are named `<material>_pom_<map>`, so two materials using one colour image keep separate maps.

`python module_pbr_maps.py` runs an assert self-check.

## Shader

### Mesh bake

Blender shader nodes have no screen-space derivative, so everything the ray march needs from the surface is baked per face corner on the active mesh :

- `pom_dPdu`, `pom_dPdv` : position derivatives with respect to the UV map, object space. They give the tangent frame (mirrored UVs included) and the size of the texture in world units, which is why **Depth is a real length** and object scale behaves.
- `pom_II` = (L, 2M, N) : the second fundamental form in UV coordinates, i.e. how fast the surface bends away below its tangent plane in each UV direction.

Values are area-weighted per triangle and averaged over corners that share vertex, UV, normal and UV orientation. That keeps UV seams, sharp edges and mirrored islands separate (flat faces get zero curvature).

The bake is on the base mesh. A `depsgraph_update_post` handler (`__init__.py`) re-bakes it whenever a mesh carrying these attributes changes in Object mode (leaving Edit / Sculpt mode included), compared by a fingerprint of positions, corners, corner normals and the render UV map, so light or object moves cost no re-bake. Deformation by modifiers is not covered. Check: `dev/refresh_test.py`.

### Ray march

The view ray is expressed in the (dP/du, dP/dv, N) basis : a UV velocity (a, b) and a depth rate c per world unit. With `q = (a², ab, b²)·pom_II` the normal curvature along the ray, the depth of the ray below the curved surface after a distance t is

```
d(t) = c·t − ½·q·t²
```

On a flat surface (q = 0) this is ordinary parallax occlusion mapping. On a convex surface the ground bends away under the ray, so near the outline the ray comes back out through the top of the relief volume before reaching `Depth`. Those rays are discarded : this is what breaks the silhouette on spheres and cylinders. Concave and saddle directions clamp q to 0 and fall back to plain POM.

- **Loop** : a Repeat zone, so `Steps` is a live group input and all qualities share one compiled shader. It compiles to a real `for` loop with one count for the whole pixel and no early exit, so every step costs a height fetch even after the hit (37–72 % of march fetches come after the first hit at grazing views).
- **Step count, EEVEE** : with `Step Texels` > 0 each pixel takes `n = clamp(texels crossed by the ray / Step Texels, Steps, Max Steps)` steps (presets 32 / 16 / 8 texels, `Max Steps` 128), and the height is sampled Closest in this march. A ray skimming the surface at 82° crosses hundreds of texels and gets many steps; one at 45° gets `Steps`. A fixed count wastes steps on the second and starves the first. Most of the gain on grazing planes comes from the Closest sampling: with Linear the per-pixel march only matches the fixed-Steps curve. `Step Texels` 0 gives the fixed count (render identical to before).
- **Step count, Cycles** : Cycles runs a Repeat zone whose count varies per pixel 0 times (seen on 5.0.1 and 5.3.0, not documented). The group uses this as an engine switch: a detector zone with a non-constant count tells EEVEE from Cycles, and Cycles marches the constant `min(Steps, 64)` (32 below Blender 5.3) (the object-map test `min(Steps, 32)`). Larger counts overflow Cycles' SVM stack ("out of SVM stack space", console only, the material renders without its shader).
- **Object-map march (EEVEE vs Cycles)** : `_object_march` splits into two Repeat zones. Zone 1 (`SPOM Objects March`) runs constant `min(Steps, 32)` in Cycles (0 in EEVEE when `Step Texels > 0`). Zone 2 (`SPOM Objects Per Pixel March`) is skipped in Cycles (zero SVM nodes added) and box-culled in EEVEE (`ray_in_box` against `[0, 1]^2`), stepping solid contact objects at `clamp(0.5 × obj_len, Steps, Max Steps)` (at least 0.5 step per object-map texel, catching 8 mm planks and 12 mm poles at 82°) and carved SPOM-on-SPOM relief objects at `Steps` (so the floor does not over-detect 1 mm grazing overhangs that the object's own POM carves). When a floor bakes a coplanar open SPOM sheet, the object map packs a 4th Alpha channel (`0.0` outside sheet mesh, `0.5` inside 1-texel-eroded sheet mesh, `1.0` on 3D hits and 3-channel maps), sampled `Closest` at `s = 0` and `s = s_obj` (`SPOM Objects Mask`, auto-upgraded on legacy groups via `ensure_planar_guard`) so oblique rays entering outside the sheet never open border sky holes.
- **Hit Position output** : `Hewn` exposes `Position − view × (s × t_max)`, the marched world hit point on the carved relief surface, used automatically by loose-floor Contact Blend on SPOM-on-SPOM objects (`ensure_hit_position` upgrades 0.3.x / 0.4.0 groups in-place without breaking links).
- **Refinement** : `Refine Steps` secant (regula falsi) samples between the last sample above and the first below the height field. This removes stair-stepping far more cheaply than more linear steps.
- **Dither** : a per-pixel random start offset. Render sample accumulation turns step banding into fine noise.
- **Clip** : in Clip mode, rays whose displaced mesh UV leaves the unit square (minus `Clip Margin`) are discarded, which cuts the silhouette at the borders of open meshes. `Tile` disables this for seamless textures.
- **Floor Cut** : a hit whose height is below `Floor Cut` is transparent, so whatever lies under the mesh shows through. The test is made at the displaced UV (where the ray lands), not where it enters the mesh. At 0, the default, the render is pixel-identical to a material without it. Cost : one height sample. The floor is at `(Floor Cut − 1) × Depth` below the mesh.
- Back faces are discarded, and the material has back-face culling on: EEVEE marches the material twice (depth prepass for the dithered alpha, then shading) and otherwise marched the back faces in the prepass. Sphere frame −13 % at 16 steps, −21 % at 64, EEVEE render identical.

### Shading

Colour, normal, roughness and AO are all sampled at the displaced UV. AO multiplies the base colour and the specular level.

**Self-shadow** : from the hit point a short march goes toward the light and compares against the height field, weighting near occluders more (soft edge controlled by `Shadow Softness`). Shader nodes expose no light direction, so the operator adds drivers from the picked light to the `Light Direction` input (sun : its axis; other lights : direction from the object origin). Without a light the shadow nodes are not built.

Material settings : dithered render method (binary alpha, no sorting).

### Relief shadows

By default the mesh casts the shadow (`use_transparent_shadow` off), so the shadow outline on other objects follows the mesh, not the relief.

With `Relief Shadows` on, shadow rays run the march too. A shadow ray reaches the layer from behind, so on back faces the incoming direction and the normal are flipped back, and back faces stay opaque for shadow rays only. Camera rays are unchanged : outline metrics and limb frames are identical on and off.

Measured on a cobble sphere on a ground plane, cast shadow edge against ground truth (Blender 5.3, scanned set) :

| | Off | On |
|---|---|---|
| Sphere at 45°, EEVEE | 3.26 px | 0.37 px |
| Sphere at 45°, Cycles | 3.28 px | 0.19 px |

Why it is off by default :

- **EEVEE, curved meshes** : stone edges just past the terminator come out too pale. Colour error against ground truth rises by about 3 % (0.0272 → 0.0278 on the sphere at 45°). It also appears with the material flag alone, so it comes from EEVEE's transparent shadow maps, probably looked up at the mesh surface and not at the displaced hit point.
- **Cost** at 16 steps, 1280×720, 128 samples, plane and sphere on a ground : Cycles about +24 %, EEVEE about +40 %.

On a flat patch (the pebble scene) no such fringe was seen.

### Wall fix

A relief wall a few centimetres deep covers one to three texels, which get smeared down the whole wall. This is independent of the view and of the step count : true displacement shows the same streaks. The fix gives walls their own texture coordinate and transfers detail instead of replacing colour :

- `wall_map` : a pixel is wall where `slope · depth_px > 0.3` and the total drop exceeds 3 px. Each wall pixel walks uphill until the slope is gentle and records the distance to the wall's top edge and the height climbed. RG = uphill direction × (edge distance + 1) / `WALL_RANGE`, B = height climbed. Orientation is smoothed as a doubled angle so the facing walls of a narrow groove do not cancel.
- `detail_maps` : `base` is the colour blurred **along** the walls only, so the profile across the wall survives and dark mortar stays dark. `detail` is the colour over its blurred luminance (high-frequency grain), stored ÷2.
- Shader : `fold = uv + up · (edge + climb · Depth / texel)` lands on the plateau past the wall's top edge, at matched texel density. `colour = lerp(colour, base(uv) · 2 · detail(fold), mask)`, with `mask = smoothstep(WALL_SLOPES)` of drop / edge × `Wall Fix`. The wall normal comes from the height field, tilt clamped at `MAX_WALL_SLOPE`. Fold, mask and normal follow the live `Depth` input. Cost : 3 extra texture samples.

Photo figures, rendered before the `MAX_WALL_SLOPE` clamp. `Wall Fix` 0 on the left, 1 on the right. One stone close-up, depth 0.03 (top) and 0.06 (bottom) :

![wall fix cobble close-up](img/wallfix_cobble_userframing.jpg)

![wall fix cobble](img/wallfix_cobble.jpg)

Brick keeps its dark joints :

![wall fix brick](img/wallfix_brick.jpg)

Stone wall is only partly clean : the large pit wall is fixed, but some small walls keep vertical structure and a few patches come out whitish and glossy.

![wall fix stonewall](img/wallfix_stonewall.jpg)

**On scanned sets it is not clean.** With 5 cm of scanned relief, rounded stone tops count as walls too : seen head-on, 33 % (cobble) and 28 % (stone wall) of pixels differ by more than 2/255 between `Wall Fix` 0 and 1. Cobble flanks get stone grain but come out paler and smoother than the tops, with a pale band on some lower flanks. Stone wall faces are cleaner but blurrier, and thin ledges keep streaks. There is no figure of this yet. See [Open work](#open-work).

### Group inputs

| Input | Meaning |
|---|---|
| Vector | Texture coordinates (same as the colour image node) |
| Depth | Relief depth in world units |
| UV Scale | Scale of the Mapping node feeding the image, if any |
| Tile | 1 : relief wraps across UV borders. 0 : clip at the UV square |
| Clip Margin | Inset of the clip rectangle, in UV units |
| Steps, Refine Steps | Linear march steps and secant refinements (Low 8+3, Medium 16+2, High 32+3). EEVEE with Step Texels on: fewest steps of a ray. Cycles: at most 64 |
| Step Texels, Max Steps | EEVEE per-pixel step count: one step per this many height texels crossed (Low 32, Medium 16, High 8; 0 = fixed Steps), at most Max Steps (128) |
| Normal Strength, AO Strength | Shading controls |
| Dither | Ray start jitter, 0 to disable |
| Wall Fix | Re-texturing of steep walls, 0 to disable |
| Floor Cut | Heights below it are transparent, 0 to disable |
| Shadow Steps, Shadow Strength, Shadow Softness, Light Direction | Self-shadow, present when a light was picked (Low 4, Medium 6, High 8 steps) |

Re-running the operator keeps tweaked inputs, except Depth, Tile, UV Scale and the step counts, which come from the panel and the Mapping node.

## Comparisons

### Pebble patch against two baselines

Patch coverage against ground truth, 1920×1080. Coverage is the alpha of the patch alone, so it counts the outline **and** the gaps between pebbles. IoU is the coverage both have in common over the coverage either has.

| | IoU | Edge error |
|---|---|---|
| EEVEE, Hewn | 0.9868 | 0.19 px |
| EEVEE, alpha mask | 0.6957 | 5.93 px |
| EEVEE, entry cut | 0.6116 | 6.74 px |
| Cycles, Hewn | 0.9850 | 0.20 px |
| Cycles, alpha mask | 0.6949 | 5.62 px |
| Cycles, entry cut | 0.6101 | 6.40 px |

- **Alpha mask** is what a plain parallax user can build today : the same masked height and maps, no floor cut, and the same mask (thresholded at 0.5) as alpha on the mesh. It keeps this add-on's self-shadowing, Wall Fix and AO, which favours it. Its error is the outline plus the missing gaps between pebbles.
- **Entry cut** isolates the one idea : everything identical to Hewn, except that the Floor Cut test reads the height where the ray enters the mesh instead of where it lands.

![entry cut, POM, ground truth](img/gravel_isolated.jpg)

![near edge, entry cut and POM](img/gravel_crop_near_entry.jpg)

Entry cut scores below the alpha mask because it puts every hole in the wrong place, which counts twice : a missing hole and a false one. Wrongly opaque / wrongly transparent pixels, EEVEE : entry cut 80,312 / 88,269, alpha mask 133,098 / 15,027, Hewn 2,453 / 2,258.

Over the patch area, Hewn differs from ground truth by 3.6/255 on average in EEVEE (5.7 % of pixels above 16/255) and 2.8/255 in Cycles (3.9 %).

Cycles, same three versions :

![pebble patch in Cycles](img/gravel_three_cycles.jpg)

### Plain POM against Hewn (photo figures)

Close-ups of the outline of a sphere and a cylinder. Plain POM (no curvature term) keeps the smooth mesh outline; Hewn cuts it where the relief does.

![limb](img/limb_plain_vs_silhouette.jpg)

Mismatched outline pixels per outline pixel against ground truth (Blender 5.3, EEVEE, Medium, three photo textures) :

| Case | Hewn | Plain POM |
|---|---|---|
| Sphere and cylinder limb close-ups | 1.4–2.9 px | 5.2–13.5 px |
| Synthetic sphere, limb close-up | 2.4 px | 23.9 px |
| Synthetic sphere at 0° / 45° / 80° | 0.6 / 0.9 / 0.8 px | 4.5 / 5.0 / 5.7 px |

### Scanned sets against their own displacement

`dev/maps_test.py` runs the operator on a Poly Haven set and compares with a dense mesh displaced by the set's scanned height. 4K sets, Medium, EEVEE, Blender 5.3 :

| View | Outline error |
|---|---|
| Sphere limb | 2.2–2.6 px |
| Cylinder limb | 0.9–1.1 px |
| Plane at 45° | 0.04–0.07 px |
| Plane edge at 80° | 0.5–1.7 px |

Cycles is equal or slightly better. **16 steps are too few for about 5 cm of scanned relief at grazing angles** : stone wall edge at 80°, 1.72 / 0.76 / 0.45 px at 16 / 32 / 64 steps.

### Against the reference shader (photo figure)

The starting reference was the Blender Artists "Parallax shader with silhouette clipping" (Evandro Costa, after Binary and Zelouille). Its node graph is nine chained offset passes (`uv += (h·scale + bias)·view`) with alpha cut where the shifted UV leaves `[m, 1−m]`. There is no occlusion march, no refinement, no curvature and no shadow, and its other maps do not follow the parallax. Rebuilt in the harness (`--reference`) and rendered at a plane edge seen at 80° :

![reference](img/reference_vs_spom.jpg)

| Synthetic plane | Hewn | Reference-style |
|---|---|---|
| Edge at 80°, outline error | 0.0 px | 21.6 px |
| 80° view, colour MAE | 0.007 | 0.072 |

(The reference panel above was rendered in Blender 4.4 during the first development round; the other two in 5.3.)

### EEVEE against Cycles (photo figure)

The same material, generated through the operator, in both engines :

![eevee vs cycles](img/eevee_vs_cycles.jpg)

Ground-truth metrics are the same within noise.

### Dither at 1 and 16 samples (photo figure)

![dither](img/dither_1_vs_16_samples.jpg)

At one sample the ray jitter shows as dotted outlines on relief edges; at EEVEE's default 16 viewport samples it has converged.

### Step and refinement split

Mean error against a 256+4 reference, 16 AA samples :

| Steps + refines | 8+1 | 8+3 | 12+3 | 16+2 | 32+3 |
|---|---|---|---|---|---|
| Mean error | 3.35 | 2.43 | 1.13 | 0.82 | 0.35 |

## Verification

`tests/pom_harness.py` builds materials through `module_pom.generate` (the operator's own path) and renders them next to ground truth : a densely subdivided mesh actually displaced by the same height map, with the same material at Depth 0. It writes PNGs and composites and prints silhouette IoU, outline error in pixels and colour MAE for a plane, a sphere and a cylinder at 0°, 45°, 80° plus limb and edge close-ups.

```
blender -b --factory-startup --python tests/pom_harness.py -- --out DIR --synthetic
```

Options : `--engine cycles`, `--quality`, `--depth`, `--shapes`, `--views`, `--flat` (plain POM), `--reference`, `--timing`, `--sun x,y,z`, `--relief-shadows off|on|flag`, `--ground GAP` (a ground plane to receive the cast shadow; alpha metrics mean nothing then). Give `--out` as an absolute path.

`dev/maps_test.py` is the end-to-end test on a PBR set : operator through the panel, re-run idempotence (tweaked inputs kept, no extra nodes or images), two materials on one colour image, save → reopen, zip install and restart. `dev/detect_test.py` covers map detection. Commands are in `dev/README.md`.

**Synthetic sign test.** A hemisphere bump, a pit and an "F" with a matching normal map. It proves the parallax direction, the height / normal sign agreement and the V flip : inverted or mirrored relief is the most likely bug and no metric on a texture catches it.

![synthetic](img/synthetic_sign_test.jpg)

Metrics are not enough on their own. Every change to the shader was also judged by opening the renders, at 100% crops for artefacts.

Cases checked against ground truth : UVs rotated 90° (0.44 px), mirrored UV islands (0.43 px EEVEE, 0.30 px Cycles), a sphere rotated, translated and scaled non-uniformly (0.38 px whole view, 1.14 px at the limb), orthographic camera (0.78 px). Looked at and fine : triangulated mesh, flat shading, n-gon caps, Subdivision modifier, camera very close, cube.

## Measurements

Measured on an RTX 5050.

- Shader compile on 5.3 : about 1.3–1.5 s, one shader for every quality. Changing `Steps` does not recompile.
- Generate at 4K on scanned Poly Haven sets : about 13 s for the maps and 2.4 s for the material.
- `.blend` with two 4K materials : 95 MB.
- Pebble scene, 1920×1080, first render of each version, shader compile included. EEVEE, 256 samples : Hewn 13.7 s, ground truth 18.2 s. Cycles, 128 samples and denoise : Hewn 54.0 s, ground truth 27.9 s. An earlier Cycles run of this scene took far longer and the difference is unexplained, so treat the Cycles figures as provisional.
- Per-sample GPU cost (`dev/perf.py`; GPU events from `--gpu-backend opengl --profile-gpu`, Vulkan gives none headless; Vulkan wall-clock slope agrees within ~10 %). EEVEE, 1920×1080, cobble plane at a grazing view, fixed Steps : plain Principled 7.8 ms, Steps 16 11.5 ms, 64 18.1 ms, 128 24.6 ms, 512 71 ms. Linear in Steps : about 0.12 ms per step on a plane, 0.20 on a sphere.
- Per-pixel step count against fixed Steps (`dev/perf.py`, 3 scanned sets × plane / sphere / cylinder × 45° / 70° / 82°, error vs true displacement against GPU time) : with the final code (the `Steps` floor), below the fixed-Steps curve on 23 of the 25 views with valid timing. Stone wall plane at 82° : outline 3.58 → 0.38 px at about the old Medium cost; spheres and cylinders about 10 % cheaper and sharper. The two misses are the pebble cylinder at 45° / 70° (its error against true displacement grows with Steps, unexplained; below the curve against a 256-step reference). Timing noise of up to 1.4 ms between rounds on this machine: single views can swap.

## Development setup

- Never test against the real user scripts folder. Set `BLENDER_USER_SCRIPTS` to a temp directory and create its `addons` folder **before** starting Blender, otherwise it is not on `sys.path`.
- Driving the operator headless : switch an area to `NODE_EDITOR`, set `space.node_tree` to the material tree, and call `bpy.ops.spom.generate()` inside `bpy.context.temp_override(window=, area=, region=, material=)`.
- Wire nodes by socket name. Socket order changes between Blender versions (Vector Transform gained an input at index 0 in 5.x, which silently removed all parallax).
- Generated images must be packed, or they come back blank after save and reopen. Blender's own `pack()` stores the float height as uncompressed EXR (15.7 MB); `module_pom._png` writes a 16-bit PNG instead (2.1 MB).
- `bpy_prop_array` step slicing fails on Blender 5.0. `np.array(img.pixels)` takes about 10 s at 4K : use `foreach_get`.
- Test sets : `python dev/fetch_polyhaven.py work/ph cobblestone_floor_04 rustic_stone_wall_02`. `work/` is git-ignored.

Scripts under `dev/` are documented in `dev/README.md`.

## Limits

- POM writes no depth : intersections with other objects follow the mesh, not the relief. So does the cast shadow, unless `Relief Shadows` is on.
- Cycles marches at most 64 steps (the object-map test 32); more overflows the SVM stack. On Blender 5.0 the ceiling is lower (Steps 64 overflows, the material renders black; 32 works; 48 not tested), so `CYCLES_MAX_STEPS` is 32 below 5.3 (5.1 / 5.2 untested). The cap is fixed in the graph at Generate.
- The relief can only cut into the silhouette, never extend it.
- Back faces are discarded : a single-sided plane is invisible from behind.
- A Mapping node's scale and Z rotation are used (`POINT`, `VECTOR`, `TEXTURE`, since 0.4.8); 3D X/Y UV rotations are not.
- Only the UV square is clipped, not island borders inside it. Convex sharp edges (> 30°, same Hewn material, up to 4 sharp neighbours per face, no modifiers) break since 0.4.5 (with interior edge stretching and Cycles fixes in 0.4.6); other sharp boundaries stay straight.
- UV sphere poles pinch as the texture does; non-seamless textures show their tile seam.
- Self-shadow darkens the base colour, so it also darkens ambient light slightly. Turning the shading normal away from the light instead was tried and was no closer to ground truth.
- AO and the wall / no-wall decision are baked for the panel Depth. The `Depth` input rescales the relief, the wall fold and its fade, but not the AO.

## Research: what a real contact looks like

Before blending the floor's material onto objects that stand in it, we measured what real contacts look like, so the blend copies something real instead of a guess. The study was done in December 2026 and now drives the opt-in **Blend (loose floor)** implementation below.

**Sources.**
- Two Poly Haven ground scans where rocks and gravel were captured together, **Rocks Ground 05** and **Rocks Ground 06** (Rob Tuytel, CC0). Both are 3 × 3 m, with delit albedo and 16-bit height; read at 4K, 0.73 mm per pixel.
  - Heights use Poly Haven's own displacement scale of 0.2 m, so millimetre heights are only as good as that value.
  - The rocks are flat slabs and outcrops in dry soil and gravel, with no vertical sides.
- Photos of posts and bollards in cobbles from Wikimedia Commons, only used to judge each case yes or no. Most of them are not CC0, so they are not shown here.

**Method.**
1. Find each rock's outline from what is visible: a two-class linear classifier on colour and local texture, trained on rock and floor seeds. It agrees with the seeds 92–94 % of the time.
2. Cast a ray every 8 mm along the outline, from 40 mm out on the floor to 70 mm onto the rock. That gives 6,274 rays on 72 rocks.
3. Along each ray, measure how much each point looks like rock or like floor, in brightness and separately in colour, and read the height above the floor from the scan.

![Three rocks from Rocks Ground 05 with the visible edge in red and the rays in yellow; below each, the rock-likeness across the edge and the height above the floor.](img/research_contact_edge.jpg)

*Three rocks from Rocks Ground 05 (CC0). Red: edge found from what is visible. Yellow: measuring rays. Cyan: contact taken from the height map. Below: rock-likeness across the edge (blue, median and spread), height above the floor (green).*

![Rock-likeness against distance from the edge for all rays, Rocks Ground 05 left and 06 right: in 05 colour reaches rock at the edge while brightness creeps up over 20–30 mm.](img/research_contact_profile.png)

*All rays, Rocks Ground 05 (left, 2,659) and 06 (right, 2,516). Orange: colour. Blue: brightness. Green: median height above the floor. In 06 rock and gravel have almost the same colour, so its colour curve is weak evidence.*

**Findings.**
- **Floor material stops at a step at the visible edge.** In Rocks Ground 05 the colour is 90 % of the way to the rock's at the edge and 97 % at 2 mm. Half to 71 % of rays make at least 70 % of the change within 2–5 mm.
- **Brightness creeps up over another 20–30 mm, but the colour does not.** That tail is the rock's own darker lower margin (shading, weathering, moisture), not floor material. The renderer's occlusion and the object's own texture already give it.
- **Grains sit on the foot of the rock.** In the first 2–15 mm onto the rock, 18–27 % of pixels look like floor, against about 5 % deeper in. The pixels are either rock or floor, not in between: scattered grains and fines, not a soft blend.
- **The height they reach is small.** At the point where brightness reaches 90 % of the rock, the median height above the floor is 1.3–3.3 mm (75th percentile 7–10 mm), against a floor grain of about 15–18 mm.
- **No darkening of the floor next to the rock.** Rocks Ground 05 gets slightly paler towards the rock, from rock debris lying on the floor.
- **Posts, bollards and walls in cobbles show a hard seam** (joint, grout or soil ring) and no paving material on the object. Old stone posts get a darker, sometimes green base a few cm high: grime and moss, a different effect, not measured. A clean basalt boulder in washed pebbles also has a crisp edge.

**A trap worth knowing.** A first pass took the contact from the height map. It averaged into a smooth fade over 60–80 mm, which looked like a strong blend band. Taking the contact from the visible edge showed that the height map places it 10 to 40 mm off, in both directions.

![Rocks Ground 05 crops: red marks (contact from the height map) often sit out on the gravel, away from the rock's visible edge.](img/research_contact_misreg.jpg)

*Contact from the height map (red) and 30 mm further onto the rock (green). The red marks often sit out on the gravel.*

**What this means for the blend.**
- On by default only for loose floors (gravel, soil, sand). Off for paving, cobbles and set stone.
- Floor colour and roughness on the object, up to a small height above the floor relief: the scan study pointed to a few millimetres on flat slabs (median 1.3–3.3 mm, 75th percentile 7–10 mm). A fixed 3 mm band read weakly on 50–60 mm relief in practice, so the 0.4.4+ implementation scales the default from floor Depth (`clamp(0.24 × Depth, 10..55 mm)`, panel range `0–1 m`, soft max `0.3 m`).
- Hard edged and patchy, about a fifth to a quarter coverage, at grain scale.
- No extra darkening band.

**Limits of the study.**
- Two scans of the same kind of site, by the same photographer.
- No vertical faces in loose fill.
- No CC0 albedo scan of paving contacts.
- The classifier's seeds came from the height map, so some dusty rock in Rocks Ground 06 counts as floor.

### Contact fixes and loose-floor Contact Blend (implemented)

**Object Map Contact pipeline fixes (`module_contact.py`, `module_pom.py`, `__init__.py`):**
- Mirrored objects (`det < 0`) flip triangle winding while keeping `M^{-T}` outward normals; closed inverted-normal cross-sections auto-orient positive interior winding; open rows suppress scanline leaks and single-sided vertical sheets stamp as thin ridges (`_stamp_vertical_sheets`).
- Flattened cube/slab floors filter out non-contact side and opposite faces (`_filter_near`); singular Newton Jacobians are guarded; UV seams under contact fall back to exact 3D `_bake_by_raycast` (unculled `full_bvh` for `+n` inside parity, relief `bvh` for `-n` depth crossings).
- Per-axis `_world_per_uv_xy` keeps object-map texels square in world units on rectangular floors, and linked `Mapping.Scale` (`Value` / `CombineXYZ`) is evaluated. Overlapping Hewn meshes rank by rotation-invariant intrinsic dimensions (`_boxes` / `_candidates`: wide flat sheets outrank bulky 3D props unless the prop's principal area is > 4× larger, then principal 2D footprint area `ext[0]*ext[1]`), and manual contacts survive F12 (`spom_manual_contacts`).
- **3+ SPOM multi-floor height blending (0.4.2):** upward-facing planar SPOM relief sheets on flat floors rasterise directly per object-map texel (`_rasterize_planar_relief`, zero triangle-budget cost, respecting `Tile`, `Clip Margin`, `Floor Cut` and overhang-preserving union with 3D objects). `_relief_surface` allocates remaining 3D triangles coarse-first without T-junctions. 4-channel RGBA object maps (`_png` / `new_image`) carry a `Closest`-sampled Alpha edge guard (`ensure_planar_guard`) to prevent open-sheet border sky holes, and glancing single-crossing clamping is gated to closed bodies (`inside.any() or (second <= depth).any()`).
- **In-place packed image updates (0.4.3):** `module_pom.new_image` updates existing packed maps (`*_pom_objects`, `*_pom_height`, etc.) in-place (`pack(data=...)` + `buffers_free()` + `update_tag()`) instead of `old.user_remap(bl_img)` + `bpy.data.images.remove(old)`, and `module_contact.remove` tags every material referencing the `Hewn` group before removing 0-user object maps. Fixes a Blender 5.3 Vulkan EEVEE `EXCEPTION_ACCESS_VIOLATION` in `image_acquire_ibuf` (`NULL + 0x28` reading freed `ima->tiles.first->tile_number`) when rebuilding contacts in `RENDERED` viewport mode.
- `_refresh_viewport` tags the node tree, material, object-map image and floor object for live 3D Viewport parity.

**Sharp edges (0.4.5, interior edge march & Cycles fixes 0.4.6 — `module_pom.bake_edges`, `build_group`):**

- **Cause:** next to a convex sharp edge the inward-carved solid also ends where the face across the edge is carved. A face's march reads its own relief only, so it drew up to the mesh's straight edge. And if the march still stops at this face's depth (`t_base = Depth / c`), rays entering inside a front-facing neighbour's relief layer (where the neighbour faces the camera more obliquely than this face) never reach the neighbour's relief before `s = 1`, clamping at a constant depth and stretching a 1D ribbon of the neighbour's texture along the edge.
- **Measured first:** ground truth is the intersection of the six carved slabs of a cube, ray-marched in numpy from the render's camera and height map (`dev/edge_test.py`). Discarding rays that leave the face before a hit closes 62 % of the outline error; testing the hit against the relief of the neighbours that face away closes it (11 px of 14,107 at 51 mm, 252 of 45,242 at 170 mm, simulated). Testing neighbours that face the viewer without marching further opens holes (826 to 3,278 px); extending the march through active neighbour relief slabs closes both the interior stretching and the grazing silhouette discontinuity across `rate = 0`.
- **Built:** per material a float image `<mat>_pom_edges` (1024 x 64, 4 texels per neighbour face: plane, UV mapping in object space, and connected-coplanar UV bounds) and corner attribute `pom_edge` (up to 4 rows per face, 0 = none, a blend of rows = none). Before the march, 4 Closest reads per row compute each neighbour's depth, depth rate, UV mapping, and ray exit distance `t_box` from its coplanar UV bounds. `t_max` extends past `t_base` while still inside any neighbour's relief slab (bounded by `t_box`, away-facing exits, curved `t_exit`, and `Depth / MIN_COS`), with quadratic step warping keeping dense steps near `[0, t_base]` and EEVEE's adaptive `Step Texels` scaled to active neighbour UV travel. `_ray_f` takes the minimum over this face and its neighbours; rays that never hit the solid and end outside any neighbour are transparent; hits on a neighbour use its texture and frame. To prevent face-transition artefacts, `wall` is sampled `Closest` (eliminating 2×2 quad mipmap seams) and a Cycles-only geometric-hemisphere normal push (`EDGE_CYCLES_NORMAL_PUSH = 0.25`) stops Cycles BSDF blackouts when a neighbour normal tilts behind this face's geometric normal. `_linear` ties `jitter` to `state['Found']` and caps sharp-edge Cycles steps to `CYCLES_MAX_EDGE_STEPS = 32` so Cycles compiles sequentially without SVM stack overflow on Blender 5.0 and 5.3. Nothing is built without the image.
- **Result (Blender 5.3 & 5.0.1, 2 m cube, `cobblestone_floor_04`, 960x720, 170 mm):** symmetric outline against ground truth 851/51,579 px (EEVEE 5.3), 840 (EEVEE 5.0.1), 925 (Cycles 5.3), 913 (Cycles 5.0.1); asymmetric front-dominant interior view (`dev/edge_test.py`): outline 1,181/41,690 px (EEVEE 5.3), 3D hit MAE across the 33,128 px past-`t_base` edge band 34.4 mm (`0.202 Depth`, EEVEE) / 32.4 mm (`0.190 Depth`, Cycles), matching 6-slab ground truth with no stretched ribbon.
- **Limits:** no modifiers (attribute zeroed by the mesh handler); one material on both sides; up to 4 sharp neighbours per face; Cycles sharp-edge march capped at 32 steps.

**Mutual Hewn-on-Hewn contact and smooth blend (0.4.5 — `module_contact.py`, `module_pom.py`, `__init__.py`):**

- **Cause of the straight seam:** `_candidates` gave a contact only to the larger of two touching Hewn objects. A cliff's relief lies up to its Depth behind its mesh, and that mesh hid the floor there.
- **Mutual maps:** each takes an object map of the other (`_candidates`; not two sheets lying in one plane, not a prop whose material already carries another floor's map). `outranks` moved to `module_contact`; a Hewn object that outranks the map's host is baked as solid ground behind its relief (`_side`).
- **No holes:** the two maps never agree to the texel. Each map's alpha is a guard read at the ray's entry (`Objects Mask`, Extend outside the map's box): a fragment inside or behind the other's mesh never gives way. On the line where the meshes cross, each map also bakes the other's relief `GUARD_SINK` texels deeper; only between mutual pairs (`spom_mutual`, `build_map` re-bakes the first of a pair once).
- **Also:** `sync_uv_scale` (Mapping scaled after Generate), meshes without faces skipped in `bake_surface_attributes`.
- **Measured (Blender 5.3, RTX 4060 Laptop):** demo cliff on cobbles, hole pixels over five 1280x720 views 4,037 with naive mutual maps, 0 full / 3 partial with the guard (EEVEE), 0 in Cycles (two views). `dev/contact_test.py --scenes wall` against displaced ground truth at 45 degrees: IoU 0.762 one way, 0.910 mutual, 0 holes; the same test on 0.4.4 code fails with 9,044 hole pixels. One-way `spom` numbers unchanged. A rock made mutual loses outline IoU at grazing angles (0.957 to 0.945 at 82 degrees, 0.873 to 0.833 close up).
- **Limits:** at 70 and 82 degrees from the normal mutual maps add nothing (the wall assertions are scoped to the 45 degree view for that reason); a deep wall seen at 82 degrees shows a dark band of about 500 px from the floor's own map, as before.
- **Smooth blend (experimental):** `spom_blend_smooth`. Object side in `_build_blend_group` (inputs `Smooth`, `Fill Color`): mask from the height above the floor's stone-top level (90th percentile of its height map), broken by noise and the object's Cavity; colour `SMOOTH_COLOR` of the way to the floor's mean colour times the object's own detail (Base Color luminance against its Fill Color), darkened at the junction; face normal swapped for the floor's with the relief kept. Floor side `_floor_side`: field of the distance to the objects baked in the floor's UV (`<mat>_pom_blend_field`, 512 texels, flat floors, 1.5 s first bake and 0.4 s per re-bake in the demo) and a `Hewn Floor Blend` group after the Hewn node, the floor's colour times the ratio of the two fills. Two dead ends on the way: reading the floor's texture on the object (stones show through it like glass, or smear up a wall), and judging by albedo alone (the seam shows mostly by light: an upright face against a lit floor). Check: `dev/blend_seam_check.py`. Five blind reviews against MeshBlend image pairs scored it between 2 and 6 out of 10; it softens the seam at mid distance and is not a screen-space mesh blend. The grains look renders pixel-identical with Smooth off.

**Contact Material Blending (0.4.4 — `module_contact.py`, `module_pom.py`, `__init__.py`):**

- **Root causes found from 32-bit EXR AOVs and geometric residuals (0.4.3):**
  - *Unscaled `Voronoi.Position` normal bug:* Blender's `ShaderNodeTexVoronoi` outputs `Position` in unscaled input space `P`, not `P * scale`. Computing `P * scale - Voronoi.Position` added a radial world-origin vector scaled by `1 / grain_size` (~100×), flipping `6–40%` of blended grain normals into the back hemisphere (`dot(N, N_geom)` down to `-0.98`) whenever an object sat away from the world origin.
  - *Global quadratic & affine UV drift:* A single quadratic surface fit plus affine UV projection held only on flat affine rectangular planes. On carved frustum / circular floors (`Circle → Suzanne`), height MAE reached `5.19 mm` (`34.36 mm` Max) with `20.97%` exterior silhouette bleed outside the disk. On undulating `4 × 4 m` hilly terrain, MAE reached `24.27–31.36 mm`; on UV-seamed spheres ($R = 0.8\text{ m}$), UV lookup drifted by `922 px` MAE (`2,119 px` Max); `Mapping.vector_type = 'TEXTURE'` drifted by `1,801 px`, warped UVs by `16.7 px`, and 2-island UV seams by `360 px`.
  - *`Floor Cut` ghosting:* Blending did not gate against `Hewn.Floor Cut`, causing `95.64%` ghost blending onto objects resting inside transparent floor cutouts.
  - *Pipeline, UI & latency issues:* Dragging sliders rebuilt the entire node group and re-read 4K height maps (`324–332 ms` per update). Selecting a contact prop (`Suzanne`) or non-Hewn mesh leaked `spom_blend` state instead of referring to the host floor; re-running `Generate` broke spliced Contact Blend chains; chained 2-floor `Slope Min` depended on floor order because Floor 1's perturbed grain normal fed Floor 2's slope test; `ensure_hit_position` inverted signs (`57.4 mm` error) on legacy `0.3.x` groups lacking backface `sign` flip; multi-BSDF (`Mix Shader`) materials, 0-face material slots, and `_pom_blend_surf` orphan cleanup were uncovered.
  - *Look issues:* Fixed `3 mm` default height and uniform `0.25` polka-dot Voronoi discs read weakly on `50–60 mm` relief, frosted dark objects with bright cobble tops, left `Metallic` and `Coat Weight` glossy through sediment, lacked crevice trapping, and hardcoded `no_overhang` blocked vertical coating even when `Slope Min` was lowered to `0.0`.

![Raw Shading Normal AOV and curved terrain / Floor Cut diagnostics comparing 0.4.3 against 0.4.4.](img/dev_contact_blend_diagnostics.jpg)

*0.4.3 vs 0.4.4 diagnostics (Cycles, Blender 5.3). Top: raw world-space Shading Normal AOV (`0.5·N + 0.5`, crimson where `dot(N, N_geom) < 0`) on an outcrop at `(-1.4, -0.9, 0)`. 0.4.3's unscaled `Voronoi.Position` bug flips the blended collar into backfacing crimson; 0.4.4's tangent-projected `Geometry.Normal` grain domes yield `0.000%` backfacing pixels. Bottom: 4 × 4 m hilly terrain with `Floor Cut = 0.30` over sunlit sand. 0.4.3's global quadratic fit floats ~30 mm above the hillside on the left rock and ignores `Floor Cut`; 0.4.4's 16-bit packed Floor Surface Map locks to the terrain contour (`0.44 mm` MAE) with `0.000%` void ghosting.*

- **0.4.4 implementation:**
  - *Auto-triggered 16-bit Floor Surface Map (`_bake_blend_surface`):* Flat affine rectangular floors keep zero-image analytic projection. When a floor exceeds `0.25 mm` non-planarity, `0.5 px` UV non-affinity, or `rect_fill < 0.985` (circular/irregular footprints), Hewn bakes a packed 16-bit RGBA Floor Surface Map (`<floor_mat>_pom_blend_surf`, `512` px or `768` px on UV seams, updated in-place via `module_pom.new_image`). It stores normalised `z_mesh`, mapped `(u_tex, v_tex)` (`Closest`-sampled when `has_uv_seam`), and local `cos_n = dot(N_local, n_floor)` silhouette mask (`0` outside), with `_fill` outward RGB carry to keep border filtering clean. `_mapped` and `_floor_projection` handle `POINT`, `TEXTURE`, and `VECTOR` `Mapping.vector_type` modes.
  - *Front-hemisphere grain normals & SPOM `Cavity`:* Coarse and fine grain normal offsets compute `d = (P_warp - Voronoi.Position) * scale` and project tangentially onto `n_ref` anchored to `Geometry.Normal`, giving `0.000%` backfacing normals even inside normal-mapped crevices. `module_pom.build_group` and `ensure_hit_position` expose `'Cavity'` (`clamp(1 - hit_height, 0, 1)`) at zero extra texture fetches and fix legacy `0.3.x` `Hit Position` sign inversion by matching only `SCALE` nodes downstream of `geo.Incoming` whose `Scale` socket is linked.
  - *Collar, grains & material mixing:* `default_blend_height(floor)` scales from Depth (`clamp(0.24 × Depth, 10..55 mm)`; panel range `0–1 m`, soft max `0.3 m`), with defaults `Coverage 0.50`, `Slope Min 0.35`, cached autocorrelation grain size (`3–18 mm`), and cached interstitial `matrix_col` (median linear RGB of lowest 35% height pixels, sRGB→linear). The shader combines a fine-sediment collar (gated by `collar_on` so overhangs remain `0.000` even at `h_above <= 0`) with warped angular Voronoi grains, anti-aliased `1.8×` fine grit, micro contact-AO rims (`ring_ao`), SPOM `Cavity` reach boost, and `no_overhang` tied to `Slope Min` (sheds walls at `0.35`, coats vertical posts at `0.0`). It gates on `Floor Cut` and `Clip Margin`, applies floor `AO`, mixes `matrix_col` over high stone peaks (`h_floor > 0.55..0.85`), falls back to packed `pom_base * (pom_detail * 2)` + `0.82` roughness when external maps are unpacked, and drives `Metallic` and `Coat Weight` toward `0`.
  - *Live sliders, chaining & cleanup:* `update_blend_params(floor, ...)` writes group node sockets directly (`0.43 ms` median on 4K scenes, no map reads or shader rebuilds). An unmodified `Base Normal` socket keeps chained multi-floor `Slope Min` order-independent (`0.00e+00` max diff). `_active_floor()` and `SPOM_PT_Panel` show `"Contact on: <floor> / Select floor to edit blend"` on contact props and disable non-Hewn meshes. `module_pom.find_maps` and `generate` preserve spliced blend chains across `Generate` re-runs (with a `seen` guard against duplicate `"bypassed"` notes and dirty-sentinel rebuilds). `_find_object_bsdfs`, `_splice_blend`, `_unsplice_blend`, and `remove_blend` support multi-BSDF trees, skip disconnected BSDFs, preserve sliders across toggle off/on (`reset_params=False`), track `spom_blend_mat`, guard 0-face material slots, clear module caches in `_migrate` (`load_post`), expand `_contact_fingerprint` (`Tile`, `Floor Cut`, `Clip Margin`, `Mapping.vector_type`), refresh viewports without mutating `floor.location`, and delete 0-user `_pom_blend_surf` images on slot switches or `remove()`.

![Pale granite outcrop resting in Hewn Rocks Ground 05 gravel: Contact only, default Contact Blend (13.2 mm), and higher Blend Height (26 mm).](img/fig_contact_blend.jpg)

*Loose-floor Contact Material Blending on a pale granite outcrop resting in Hewn gravel (`rocks_ground_05`, 55 mm relief). Left: Contact only (Blend off). Middle: Contact Blend default (`13.2 mm`, `Coverage 0.50`, `Slope Min 0.35`). Right: deeper gravel bank (`26 mm`, `Coverage 0.64`). Cycles, 96 samples, Nishita daylight, AgX.*

![Contact Blend across materials and slopes: SPOM-on-SPOM carved stone boulder on river pebbles (top) and vertical brushed-chrome clearcoated post on gravel (bottom).](img/fig_contact_blend_materials.jpg)

*Top: Hewn SPOM carved stone boulder (`rustic_stone_wall_02`, 28 mm relief) on Hewn `ganges_river_pebbles` (60 mm relief) — Blend off, default `14.4 mm` (`Slope Min 0.35`), and deep `32 mm` (`Slope Min 0.22`), with `Hit Position` and `Cavity` settling grains into carved joints. Bottom: vertical brushed-chrome clearcoated post (`Metallic = 1.0`, `Coat = 1.0`) on `rocks_ground_05` — Blend off, default `Slope Min = 0.35` (vertical wall sheds dry gravel), and `Slope Min = 0.0` (wet soil collar adheres to the vertical shaft while suppressing `Metallic` and `Coat` to matte dielectric `~0.001`). Cycles, 96 samples.*

**External-oracle verification (0.4.3 → 0.4.4, RTX 4060 Laptop, Blender 5.3 EEVEE & Cycles, Blender 5.0.1 Cycles):**

| Oracle / check | 0.4.3 | 0.4.4 |
|---|---|---|
| `Circle → Suzanne` carved SPOM registration (`h_above` / `d_mesh`) | 5.19 mm MAE (34.36 mm Max) | **0.77 mm MAE** (`d_mesh` 0.001 mm MAE / 0.011 mm Max) |
| Circular floor exterior silhouette bleed | 20.97% | **0.000%** |
| Curved 4 × 4 m hilly terrain (2 rocks) | 24.27–31.36 mm MAE | **0.44 mm MAE** |
| Sphere ($R = 0.8\text{ m}$) UV seam lookup error | 922 px MAE (2,119 px Max) | **2.26 px MAE** (0.39 mm MAE) |
| `Mapping TEXTURE` / warped UVs / 2-island UV seam | 1,801 / 16.7 / 360 px | **0.00 / 0.003 / 0.47 px** |
| `Floor Cut = 0.65` void ghost blending (Python & Cycles EXR) | 95.64% | **0.000%** |
| Orthographic displaced-mesh seam oracle (flat / frustum / SPOM) | — | **IoU 0.9913 / 0.9933 / 0.9829** (SPOM 1.00 px median / 1.18 px MAE) |
| Backfacing masked grain normals (`dot(N, N_geom) < 0`) | 6–40% (`min -0.98`) | **0.000%** (`min +0.52..+0.99`, `max_n_len_err = 0.0`) |
| Chrome post (`Metallic=1, Coat=1`, `Slope Min=0.0`) | metallic/coat glossy leak | **`Metallic 0.0015`, `Coat 0.0015`, `Roughness 0.856`** |
| Live slider drag latency (4K `scene_suzanne.blend`) | 324–332 ms | **0.43 ms median** (0.95 ms max) |
| Chained 2-floor `Slope Min` order diff (`A→B` vs `B→A` vs `B`, Cycles EXR) | order-dependent | **0.00e+00 max diff** |
| Legacy 0.3.x `ensure_hit_position` sign-inversion oracle | 57.4 mm inverted | **0.000 mm** (exposes `Hit Position` + `Cavity`) |
| EEVEE EXR conservation (twin isolation / `Remove` / `--factory-startup`) | — | **0.0 / 0.0 / 0.0 max diff** |
| Slot-switch, 0-face slot & `remove()` cleanup (`_pom_blend_surf` / groups) | leaked orphans / crash | **0 orphans, 0 crashes** |
| `--debug-gpu` (EEVEE 5.3) & `--debug-cycles` (5.3 `Steps=32,64`; 5.0.1 `Steps=32`; 3 chained floors) | — | **0 SVM errors, 0 GLSL warnings, 0.0% black** |

**Baseline Object Map & multi-SPOM verification (0.4.1–0.4.4, Blender 5.3 & 5.0.1):**
- Analytical SPOM-on-SPOM seam height (`Hit Position` vs broken `Geometry.Position`): **0.004 mm MAE** (`max 0.009 mm`) vs **31.925 mm** across all three engine/version cells.
- **3+ SPOM multi-floor oracle (0.4.2, EEVEE 5.3, Cycles 5.3, Cycles 5.0.1):** rotated 3D SPOM boulder + coplanar SPOM cobblestone patch + SPOM pebble/sand host floor — exact floor-vs-prop hierarchy, direct planar rasterizer active, **0 sky-hole pixels** along open planar patch borders (`film_transparent` alpha), 2-floor chained Contact Blend with **zero** `--debug-cycles` SVM warnings on 5.3 and 5.0.1, arbitrary-order byte-exact BSDF restoration, and Subdivision modifier integrity across sequential EEVEE renders.
- Live GUI 3D Viewport Rendered vs F12 parity (Blender 5.3 EEVEE): `mean_diff = 0.00010`, `p95_diff = 0.00000`.
- EEVEE `--perf` (`1280×720`, 32 samples, `cobblestone_floor_08`): POM-only `0.253 s`, transparent shadows `0.274 s`, box-culled adaptive object map `0.323 s` (`+1.5 ms/sample`) with contact mask **IoU 0.9995 / 0.03 px** vs dense displaced ground truth (`pole v82` IoU **0.9978 / 0.04 px**, 8 mm plank grazing IoU **0.9988 / 0.13 px**, `spom` IoU **0.9926 / 0.9851 / 0.9556** at 45° / 70° / 82°).
- Regression suite (`module_pbr_maps.py`, `tests/pom_harness.py --synthetic`, `dev/contact_auto_test.py`, `dev/contact_detect_test.py`, `dev/contact_test.py --scenes flat,spom --views v45,v70 --check`): **all PASS** (`_refresh_meshes 1.11 ms`, `_watch_contacts 1.13 ms`).

## Open work

- **Patch mask.** `Floor Cut` is in the add-on, the mask that shapes a patch is not : the pebble scene lowers the height outside a mask in its own script.
- **Relief shadows in EEVEE** : pale fringe past the terminator on curved meshes. Cost at 64 steps not measured. Tried on one scanned set only (cobble).
- **Wall fix.** Not clean on scanned sets (see [Wall fix](#wall-fix)). On photo heights : faint smear on some lower cobble walls, dark specks in narrow crevices, whitish glossy patches on stone wall. Ideas not tried yet : clamp the detail ratio to about 0.5–1.5 or take its square root, cap the fold length on small stones.
- **Performance.** Interactive 1-sample viewport FPS not measured (live EEVEE viewport vs F12 parity is verified). Not built : cone stepping (simulated, no gain at 82°, 31–33 s precompute per 4K map), an early exit (the Repeat zone has none).
- **Figures.** `dev/compare.py` only renders the wall-fix comparison. The photo figures are not reproducible from the repo and should be redone on scanned sets : limb close-ups, reference shader (its panel is a Blender 4.4 render), quality presets, EEVEE against Cycles, Wall Fix.
- Not tested : normal-only sets at 4K, macOS and Linux.
- UV island border clipping.

## Credits

Scanned sets, models and HDRIs, all from [Poly Haven](https://polyhaven.com) (CC0) : Ganges River Pebbles, Aerial Beach 01, Dense Sand, Namaqualand Boulder 06, Spiaggia di Mondello, Cobblestone Floor 04, Rustic Stone Wall 02, Rocks Ground 05 and Rocks Ground 06 (research figures).

Photo figures : Unsplash photos by Gareth David (cobblestone), Wolfgang Weiser (stone wall) and Bernard Hermant (brick wall), with height maps integrated from normal maps predicted from the photos by an earlier version of the pipeline.
