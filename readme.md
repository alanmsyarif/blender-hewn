# Hewn

**Parallax relief with real outlines.** A Blender 5 add-on that turns the PBR texture set you already have into relief without extra geometry: the stones look deep, the outline of a sphere breaks stone by stone, and objects standing on the floor sink in between the stones. It is parallax occlusion mapping (POM), with the outline and the contact fixed.

![Top row: the rim of a dry-stone post on a beach. Plain parallax keeps a smooth straight outline, Hewn breaks it stone by stone, true displacement on a dense mesh for reference. Bottom row: the foot of a wooden barrel on cobblestones. With Contact off it ends on a straight line above the stones; with Contact on it sinks in among them, as with true displacement.](docs/img/readme_hero.jpg)

<sub>Cycles, Blender 5.3, 768 samples, lit by the CC0 HDRI Spiaggia di Mondello. Top: Poly Haven `rustic_stone_wall_02` at 8K on a post 0.48 m across, 54 mm relief, 64 steps; true displacement takes 20,979,708 triangles, Hewn 8,316. Bottom: Poly Haven `wine_barrel_01` on `cobblestone_floor_08`, 60 mm relief. Right column: the same height map as real geometry. A plane hidden from the camera sits under the floor: in Cycles, Contact needs something below the floor (see Limits).</sub>

**[Download v0.4.6](https://github.com/alanmsyarif/blender-hewn/releases/tag/v0.4.6)** · [User guide](docs/user-guide.md) · [How it works and how it is measured](docs/development.md)

Blender 5.0 or newer, EEVEE and Cycles. Tested on Blender 5.0 and 5.3, Windows.

## Quick start

**Install**

1. Download `Hewn-v0.4.6.zip` from [Releases](https://github.com/alanmsyarif/blender-hewn/releases). Do not unzip it.
2. **Edit > Preferences > Add-ons**, drop-down arrow at the top right, **Install from Disk...**, pick the zip, tick **Hewn**. No Python packages to install.
3. If an older copy was installed, restart Blender once. Hewn was called Silhouette POM up to 0.3.1: install 0.4.6 over it (same add-on); files made with 0.3.x / 0.4.0 keep working, their node groups are upgraded in-place when opened or blended.

**Generate**

The material needs a colour Image Texture node and a height or normal map, either wired to the material (as the Poly Haven and ambientCG add-ons do) or next to the colour image with a matching name (`stone_diff.jpg` + `stone_disp.png`).

1. Object Mode, the mesh selected (it needs a UV map). In the **Shader Editor**, click the colour **Image Texture** node.
2. Press **N**, open the **Hewn** tab. Set **Depth**, the real depth of the relief in scene units: 2 to 5 cm suits cobblestones (ignored if the material has a Displacement node: its Scale is used). Tick **Seamless (tile)** when the texture repeats across the mesh, as on a sphere; leave it off on a floor or wall whose edges should cut the relief. Optional: pick a **Light** for self-shadows; raise **Quality** for deep relief seen at grazing angles.
3. Click **Generate Hewn Material**. A *Hewn* node group is inserted between your images and the Principled BSDF; your image nodes stay. Running it again replaces its own nodes and keeps the inputs you changed. A 4K set takes about 17 s; the mouse cursor counts the progress.

A 4K set takes about 17 s on the test machine (RTX 5050), then the shader compiles. Re-run after changing the Mapping node; mesh edits need no re-run.

**Contact: objects standing on the relief**

1. Generate the floor's material first (above). Then select the objects touching the floor, and the floor last (active).
2. In the Hewn tab, under **Contact (auto: objects in the relief)**: Contact bakes the objects' part inside the relief into a small Object Map (no geometry, follows animation). Optional: **Settle objects** drops each object until it rests on the relief.
3. Click **Contact**. With **Auto update** on (default) you can skip the clicks: any mesh that renders and reaches into the relief of a Hewn floor gets contact (Object Map) by itself, and the contact follows when you move, scale or animate the objects. **Remove** takes the selected objects out, or everything if only the floor is selected; removed objects stay out until you select them and click **Contact**. While a contact exists the floor's material has transparent shadows on. Upgrading changes existing scenes: objects already resting in the relief start sinking in.
4. Optional for loose floors (gravel, pebbles, soil, sand): tick **Loose floor (blend)** on the active floor to bank organic sediment collars and discrete grain-scale floor material onto upward-facing contact slopes (**Blend Height** scale-aware default `10–55 mm`, adjustable `0–250 mm`; **Coverage** `0.50`; **Slope Min** `0.35`, lower toward `0` to coat vertical posts/walls). Off by default so paving and cobbles keep a crisp seam; sliders scrub live (`< 1 ms`), non-planar / circular / UV-seamed floors auto-bake a 16-bit Floor Surface Map, `Floor Cut` voids are respected, multiple loose floors chain order-independently onto overlapping objects (3+ Hewn meshes), Hewn contact objects evaluate on the carved relief (`Hit Position` + `Cavity`, auto-upgraded on 0.3.x/0.4.x files), `Metallic` & `Coat` blend cleanly to matte dielectric sediment, shared materials stay isolated per instance, and **Remove** restores the original material identically.

![Animation, three frames of the same close-up: the foot of a barrel on cobblestones with Contact off (it meets the floor on a straight line), Contact on (it sinks in among the stones), and true displacement for reference.](docs/img/readme_contact.gif)

Every option and node input: [user guide](docs/user-guide.md).

## Why not plain parallax, or Displacement?

Plain parallax draws relief inside the mesh but keeps the mesh's outline, and an object standing on it meets the flat mesh. True displacement gets both right but needs a dense mesh. Measured against true displacement, same camera and light (first two rows: the hero image above, Cycles, Blender 5.3; the rest: EEVEE):

| | Plain parallax | Hewn | Displaced mesh |
|---|---|---|---|
| Post outline error, px | 43.0 | 2.9 | reference |
| Barrel base line, mean offset, px | 8.9 | 1.6 | reference |
| Triangles, stone post | 8,316 | 8,316 | 20,979,708 |
| Triangles, pebble patch | 2 | 2 | 1,685,268 |
| Triangles, cobble sphere | 3,968 | 3,968 | 1,046,528 |

All three start from the same height map. Plain parallax is a shader: each pixel follows the view ray into the height map and shows where it hits, on an unchanged mesh. Hewn is the same shader with the ray bending along the surface, so near the outline rays that pass under the relief miss and the pixel turns transparent; Contact does the same for objects resting on it. Displacement moves the vertices of a dense mesh: real geometry, right in every case, at a million triangles. Row by row, including render time: [user guide](docs/user-guide.md#plain-parallax-hewn-and-real-displacement).

The Object Map adds no triangles and about 16 % to the EEVEE frame time over Hewn alone. Outline error in px = pixels that differ from true displacement per pixel of its outline, about the mean offset of the outline. Base line = for each image column, the distance between the lowest visible pixel of the barrel and that of the target, averaged. Both measured on renders at twice the size of the hero image. "Plain parallax" is this add-on's own shader with the curvature term removed (post) or with Contact off (barrel): standard parallax occlusion mapping, not another product. Triangle counts: [stone post](docs/img/fig_polygons.jpg), [pebble patch](docs/img/gravel_polygons.jpg), [cobble sphere](docs/img/polygons_cobble.jpg). Sources: [For developers](#for-developers).

## Features

- **Uses your maps.** Height, normal, roughness and AO are read from the material or from files named like the colour image (Poly Haven, ambientCG, common names). 8-bit, 16-bit and float heights; OpenGL or DirectX normals. A missing AO or normal is derived from the height, a missing height from the normal map. Roughness is never invented.
- **Outline breaks on curved meshes and convex sharp edges** (spheres, cylinders, cubes, wall corners, organic shapes): rays that come back out of the relief or exit through a sharp neighbour face miss, and adjacent visible faces march into each other's relief cleanly without stretching across the corner. On open meshes the relief is also cut at the texture's border.
- **Depth in scene units**, object scale respected. With a Displacement node, Depth = its Scale x the height range.
- **Contact**: objects sink into the relief and the stones in front cover their base. Object Map: no geometry, follows moved, scaled and animated objects, including Render Animation, and handles mirrored/inverted meshes, thin vertical sheets, slab floors, non-square floors, UV seams, grazing views and **3+ overlapping Hewn meshes** (direct per-texel height blending for coplanar SPOM patches with zero border sky holes, coarse-first 3D relief budget, and rotation-invariant floor-vs-prop ranking). An object with its own Hewn material (a POM rock or cobblestone patch on a POM floor) meets the floor with its relief, not its flat mesh, so no gap opens under it. Optional **Loose floor (blend)** adds organic banked sediment collars, domain-warped clustered angular grains (auto-sized `3–18 mm`), micro contact-AO rims, SPOM `Cavity` crevice trapping, and dielectric `Metallic`/`Coat` suppression right above the carved floor relief — with automatic 16-bit Floor Surface Maps on curved/non-rectangular/UV-seamed floors, `Floor Cut` gating, `< 1 ms` live sliders, order-independent multi-floor chaining via `Hit Position` and `Base Normal`, per-instance isolation, and exact restoration on **Remove**. (The dense Contact Patch of 0.2.x is gone; files that use it get an Object Map when opened.)
- **Self-shadows** toward a light you pick (moving it updates them), **Floor Cut** (the low parts turn transparent so the ground below shows, as sand between pebbles), optional **Relief Shadows** (the cast shadow follows the relief), **Wall Fix** (steep stone sides take their grain from the top instead of a few stretched texels).
- **Live node inputs**: Depth, Steps, Dither, shadow and Wall Fix settings change without re-running.
- Generated maps are packed in the .blend. Mesh edits are re-baked when you leave Edit or Sculpt mode.

![Pebble patch bedded in sand next to a boulder: plain parallax, Hewn with Floor Cut, true displacement. The parallax patch is 2 triangles.](docs/img/gravel_three.jpg)

<sub>Floor Cut on Poly Haven `ganges_river_pebbles`: plain parallax | Hewn | true displacement (1,685,268 triangles). EEVEE, 64 steps.</sub>

## Known limits

- The relief is carved below the mesh: it cuts into the outline, never extends past it. The object looks slightly smaller than with true displacement.
- Convex sharp edges between faces of one Hewn material (> 30°, up to 4 sharp neighbours per face, no modifiers) break and interlock against neighbour relief (0.4.5; interior edge stretching and Cycles shading/SVM fixes in 0.4.6). Only the UV square is clipped, not island borders inside it.
- POM writes no depth: intersections with other objects follow the mesh (Contact fixes it where objects touch the floor). Cast shadows follow the mesh unless Relief Shadows is on.
- Contact: the shadow of an object's part above the floor lands on the flat floor surface, not on the stones. One contact floor per material. Where a Hewn object meets a Hewn floor, the outline is less exact at very grazing views.
- In Cycles, an object's sunk band can read lighter than real geometry when nothing is below the floor; a ground or a dark world below hides it.
- Blender 5.0, EEVEE: the thin sunk band of a contact object can shade differently between renders. 5.3 is consistent.
- Back faces are discarded: a single-sided plane is invisible from behind.
- A Mapping node's scale is used, its rotation is not.
- Deformation by modifiers or armatures is not followed (the bake is on the base mesh).
- Wall Fix is not clean on every scanned set: with deep relief it also changes rounded stone tops, and sides can come out paler than the tops.
- Deep relief seen edge-on: EEVEE adds steps on grazing rays by itself (Step Texels); in Cycles raise Steps to 32–64. Cycles marches at most 64 steps on Blender 5.3, 32 on older 5.x.
- macOS and Linux are untested.

## Troubleshooting

| Problem | Fix |
|---|---|
| **Generate** is greyed out | Click the colour Image Texture node in the Shader Editor so it is active, with a mesh selected, in Object Mode. |
| Panel shows old labels after installing a new zip | Restart Blender once. |
| `No height or normal map found` | Wire a height (Displacement or Bump node) or normal map (Normal Map node), or put it next to the colour image, named like it. |
| Stones look like holes | Tick **Invert relief** and generate again. |
| Lighting of the relief looks inverted | The normal map convention was guessed wrong: set **Normal Map** (Auto by default) to the other one of OpenGL / DirectX and generate again. |

More messages: [user guide, section 9](docs/user-guide.md#9-messages).

## For developers

**Layout**

| Path | What |
|---|---|
| `__init__.py` | Operators, the Hewn panel, scene properties, map loading, handlers for mesh refresh and contact auto update |
| `module_pom.py` | Map detection in the material, UV frame and curvature bake (`pom_dPdu`, `pom_dPdv`, `pom_II`), the node group (ray march in a Repeat zone, `Hit Position` and `Cavity` outputs) |
| `module_pbr_maps.py` | Pure numpy: file-name roles, height conventions, normals, AO, wall maps, normal to height integration |
| `module_contact.py` | Contact: object map bake, loose-floor contact material blending, settle, 0.2.x patch migration |
| `utils.py` | Blender image to numpy |
| `tests/pom_harness.py` | Headless render harness: the material next to a dense, truly displaced mesh; outline IoU, edge error, colour error |
| `dev/` | End-to-end tests and figure scripts, see [dev/README.md](dev/README.md) |
| `docs/` | [User guide](docs/user-guide.md), [development notes](docs/development.md), figures |

**Tests** (from the repo root; headless Blender, temp user folder: see [dev/README.md](dev/README.md))

    python module_pbr_maps.py
    blender -b --factory-startup --python tests/pom_harness.py -- --out ABS_OUT --synthetic

`dev/maps_test.py` runs the operator on a Poly Haven set against its scanned displacement, also as a zip install; `dev/contact_test.py` checks Contact against true displacement.

**Contributing.** Issues and pull requests are welcome. For a shader change, include renders next to true displacement (`tests/pom_harness.py`) and the metric lines, on Blender 5.3 and 5.0.

**Sources of the numbers above** (logs under the git-ignored `work/`, scripts in the repo):

- Post outline, 43.0 vs 2.9 px, barrel base line, 8.9 vs 1.6 px, and the stone post's 8,316 vs 20,979,708 triangles: `dev/paper_figures.py --fig 2` and `--fig 6` (Cycles, 768 samples, 8K Poly Haven sets, measured on the full-size frames: post 1056 x 1408, barrel 1600 x 960). The same script renders the paper's Figs. 2, 3, 5, 6 and 7.
- Earlier, EEVEE: outline at a sphere's edge, 37 vs 2.6 px: `tests/pom_harness.py --shapes sphere --views limb --flat --quality HIGH --depth 0.05 --res 1280x720` on `cobblestone_floor_04` 4K (cylinder edge: 33 vs 0.9 px). Box base, 48 vs 0.3 px: `dev/contact_test.py --scenes gravel --methods map --world 0.5 --res 1600x900` (Depth 101.5 mm, 16 steps).
- Pebble patch, 2 vs 1,685,268 triangles: `dev/scene_gravel.py`.
- Cobble sphere, 3,968 vs 1,046,528 triangles: `dev/polygons.py`.
- Object Map frame time, +16 % in EEVEE: `dev/contact_test.py --scenes flat --views v70 --samples 64 --perf` (cylinder and sphere on `cobblestone_floor_04`, 1280 x 720, best of 3 after a warm-up): 0.506 s without contact, 0.586 s with the map. The Cycles cost is not settled: three runs gave +15 % to +105 %, with the time without contact itself varying from 5.1 to 9.3 s.
- Generate time, about 17 s at 4K (maps 14.4 s, material 2.9 s): `dev/maps_test.py --zip` with the v0.1.0 release zip.

All on Blender 5.3, EEVEE unless stated, RTX 5050 GPU.

**Credits.** Textures, models and HDRIs in the figures are from [Poly Haven](https://polyhaven.com) (CC0): Cobblestone Floor 04, Ganges River Pebbles, Aerial Beach 01, Dense Sand, Namaqualand Boulder 06, Spiaggia di Mondello, Autumn Field Puresky.

**Licence.** [GPL-3.0](LICENSE). By Amsy3D.
