# Hewn — user guide

Hewn turns a PBR texture set (colour plus a height or normal map) into a parallax occlusion material. The relief
breaks the outline of the object, on flat meshes and on curved ones (spheres, cylinders, organic shapes), without adding
geometry.

Blender 5.0 or newer, EEVEE and Cycles. Screenshots: Blender 5.3 on Windows, Shading workspace, Poly Haven
`cobblestone_floor_04` (CC0) on a UV sphere. Hewn was called Silhouette POM up to 0.3.1 and the screenshots predate the
rename: they show the tab **SPOM**, the panel and node **Silhouette POM** and the button **Generate Silhouette POM
Material**, which are now **Hewn**, **Hewn** and **Generate Hewn Material**.

## Plain parallax, Hewn and real displacement

Three ways to turn a height map into relief:

- **Plain parallax occlusion mapping (POM)** is a shader trick. For every pixel the shader follows the view ray into
  the height map and shows the texel where the ray first hits the relief. The mesh does not change: the relief looks
  deep from the front, but the outline stays the smooth outline of the mesh and anything standing on it meets the flat
  surface.
- **Hewn** is the same shader trick with the missing parts added. The ray bends with the surface: near the
  outline of a sphere the ray passes under the stones and comes back out without hitting one, and that pixel turns
  transparent, so the outline breaks stone by stone. Depth is in scene units, the relief is cut at the border of open
  meshes, and Contact makes objects sink in between the stones. The mesh still does not change.
- **Real displacement** moves the vertices of a dense mesh (Subdivision + Displace, or the material's Displacement
  output). The relief is real geometry, so everything is right, at the price of hundreds of thousands to millions of
  triangles.

| | Plain POM | Hewn | Real displacement |
|---|---|---|---|
| Extra geometry | none | none | dense mesh: 1,046,528 triangles for the cobble sphere (3,968 without) |
| Relief seen from the front | yes | yes | yes |
| Outline of curved meshes | smooth, the mesh's | breaks, cut inward only (the object looks slightly smaller) | breaks, inward and outward |
| Outline at a sharp edge (cube) | straight | breaks, cut inward (0.4.5) | breaks |
| Objects resting on the surface | meet the flat mesh on a straight line | sink in with Contact | right |
| Other intersections, cast shadow on other objects | follow the mesh | follow the mesh (cast shadow follows the relief with Relief Shadows) | right |
| Self-shadow of the relief | not part of the technique | toward one picked light | every light |
| Grazing views | layers or blur unless Steps is high | EEVEE adds steps on grazing rays by itself; Cycles: raise Steps | right, up to the mesh density |
| Steep walls stretch the texture | yes | yes (Wall Fix softens it) | yes |
| Cost | per pixel, grows with Steps | per pixel, a little more | per triangle: memory, scene build time |

Measured against real displacement, same camera and light (EEVEE, Blender 5.3): sphere outline 37 px off with plain POM,
2.6 px with Hewn; contact outline of a box on pebbles 48 px vs 0.3 px. Render time depends on the engine: on
the pebble scene (1920x1080) EEVEE took 13.7 s for Hewn and 18.2 s for the 1.7 M-triangle displaced mesh,
while Cycles took 54 s and 28 s: in Cycles a displaced mesh can be the faster option when it fits in memory.

When to use which: Hewn for large or curved surfaces seen at mid distance, EEVEE, scenes where millions of
triangles are too heavy, and objects that move on the floor. Real displacement for hero close-ups where the relief must
stick out past the outline, objects cut through it, or cube edges must break. Plain POM is enough on flat surfaces
whose outline is never seen.

## 1. Install

1. Download `Hewn-v0.4.6.zip` from the
   [Releases page](https://github.com/alanmsyarif/blender-hewn/releases) (do not unzip it).
2. **Edit > Preferences > Add-ons**, the drop-down arrow at the top right of the list, **Install from Disk...**, pick the zip.
3. Tick **Hewn** in the list. Nothing else to install: no Python packages, no model download.
4. If an older copy was installed, restart Blender once after installing the new one.

Upgrading from Silhouette POM 0.3.x (the add-on's name before 0.4.0): install the new zip over it and restart
Blender. It is the same add-on; files made with 0.3.x keep working, their node groups are renamed to Hewn when
opened.

## 2. Prepare the object and the material

- A **mesh with a UV map** (the sphere here is a UV Sphere, shaded smooth).
- **Object mode** (the button is greyed out in Edit mode).
- A material with the colour map in an **Image Texture** node wired to the Principled BSDF, as the Poly Haven or
  ambientCG add-ons set it up:

![The material before Generate: colour, roughness, normal map and displacement wired to the Principled BSDF](img/guide_nodes_before.png)

The add-on needs a **height (displacement) map or a normal map**. It finds the maps in this order:

1. What is wired to the material: height into a Displacement or Bump node, normal through a Normal Map node, roughness
   (directly or one channel of an ARM / ORM map through Separate Color), AO multiplied into the base colour.
2. Otherwise the files **next to the colour image, named like it**:
   - Poly Haven: `diff` / `disp` / `nor_gl` / `nor_dx` / `rough` / `ao` / `arm`
   - ambientCG: `Color` / `Displacement` / `NormalGL` / `NormalDX` / `Roughness` / `AmbientOcclusion`
   - generic: `albedo`, `basecolor`, `height`, `bump`, `normal`, `nrm`, `roughness`, `ao`

   The same resolution token (`4k`) is preferred. So a material with only the colour image wired works too, if its
   siblings are in the same folder.

Missing maps are derived: AO from the height, the normal from the height, the height from the normal map. Roughness is
never invented: without a roughness map the Principled's roughness stays as it is. A colour image with neither a
height nor a normal map is refused and nothing is created.

How the maps are read:

- **Height**: 8-bit, 16-bit or float. 8-bit terraces are smoothed away (never more than half a level from the file).
  The file range used runs from its 0.1 % to its 99.99 % percentile: the deepest pits are clipped, the tops kept.
- **Displacement node**: Depth = its Scale x that range. Its Midlevel is ignored (it only moves a truly displaced
  surface; for POM the mesh is the top of the relief). Its link to the Material Output is muted, as true displacement
  or bump would add the relief a second time.
- **Normal map**: OpenGL or DirectX from the file name (`gl` / `dx`), else from the height's slopes, or set in the
  panel (**Normal Map**). Without a normal map, one is derived from the height, consistent with Depth.
- **AO**: a sibling AO file is used even if it is not wired to the material.

## 3. Select the colour image and open the Hewn tab

In the **Shader Editor**, click the colour **Image Texture** node so it is the active node (white outline), press **N**
for the sidebar and open the **Hewn** tab.

![Shading workspace before Generate: colour image node selected, Hewn tab open in the Shader Editor sidebar](img/guide_workspace_before.jpg)

![The Hewn panel, upper part: Depth, Quality, Seamless, Invert relief, Normal Map, Light, Relief Shadows and the Generate button](img/guide_panel.png)

The screenshot predates the **Contact (auto: objects in the relief)** section, which sits below the Generate button (see
[section 6](#6-objects-standing-on-the-relief-contact)).

| Setting | What it does |
|---|---|
| **Depth** | Relief depth in scene units, carved **below** the mesh surface (the mesh is the top of the relief). Ignored when the material has a Displacement node: then Depth = the node's Scale x the height range used (51 mm here: Scale 0.06). |
| **Quality** | How densely rays are marched. EEVEE: a step every 32 / 16 / 8 texels of the height map along each ray (Low / Medium / High, **Step Texels**), so grazing rays get many steps and near-normal ones 8 / 16 / 32 (**Steps**). Cycles: 8 / 16 / 32 steps per ray (**Steps**). Higher is cleaner at grazing angles, slower to render. Can be changed afterwards on the node. |
| **Seamless (tile)** | Relief continues across UV borders. **Tick it for closed meshes** (sphere, cylinder) and tiling textures. Unticked, rays leaving the UV square are discarded, which cuts the outline at the borders of open meshes (planes, walls). |
| **Invert relief** | For height maps where white is deep. |
| **Normal Map** | Convention of an existing normal map. Auto reads `gl` / `dx` in the file name, otherwise guesses from the height's slopes. |
| **Light** | Optional light for parallax self-shadows. Its direction is driven into the node, so moving or rotating the light updates the shadows. Empty: no self-shadows. |
| **Relief Shadows** | The shadow cast on other objects follows the relief instead of the mesh. Off by default: it costs render time (about +25 % in Cycles, +40 % in EEVEE at 16 steps), and in EEVEE a pale fringe can appear past the terminator of curved objects. |

## 4. Generate

Click **Generate Hewn Material**. At 4K it takes about 15–20 s (the derived maps are computed in Python), then
the shader compiles ("Compiling shaders" in the viewport).

![Shading workspace after Generate](img/guide_workspace_after.jpg)

What changed in the material:

![After Generate: the Hewn node sits between the image textures and the Principled BSDF; the Displacement link is muted (red)](img/guide_nodes_after.png)

- A **Hewn** node group now feeds Base Color, Roughness, Specular, Normal and Alpha of the Principled BSDF.
- The **Displacement link to the Material Output is muted** (red). True displacement or bump would add the relief a second
  time. Unmute it to go back to the original material.
- Nodes between the colour image and the BSDF (Hue/Saturation...) are bypassed.
- The derived maps are packed in the .blend (named `<material>_pom_<map>`), and the mesh gets three attributes
  (`pom_dPdu`, `pom_dPdv`, `pom_II`: the UV frame and the curvature).

What was found and derived is printed in the status bar and the system console, for this material:

```
height = cobblestone_floor_04_disp_4k.png (Displacement node) | roughness = cobblestone_floor_04_rough_4k.jpg (linked) |
normal = cobblestone_floor_04_nor_gl_4k.png (linked) | ao = cobblestone_floor_04_ao_4k.jpg (file name) |
Depth = Displacement Scale 0.06 x height range 0.102..0.952 used | normal map convention OPENGL |
Material Output Displacement link muted (unmute it to go back to true displacement) | Depth 51.0 mm, maps 16.0 s, material 2.7 s
```

The result, EEVEE render of the same sphere: before (Principled with Blender's default Bump) and after Generate. Bottom:
close-up of the right edge. The stones now break the outline.

![Before / after Generate, whole sphere and close-up of its outline (EEVEE renders)](img/guide_before_after.jpg)

## 5. Tweak on the node

Select the **Hewn** node: its inputs are in the sidebar **Node** tab (or on the node itself). They take effect
immediately, no re-run needed.

![Hewn node inputs in the sidebar Node tab](img/guide_group_inputs.png)

| Input | Use |
|---|---|
| **Depth** | Relief depth. Rescales the relief live, but AO and the wall decision were baked for the Depth at Generate: re-run for large changes. |
| UV Scale, Tile | Set from the Mapping node (including linked `Value` / `Combine XYZ` Scale) and the Seamless option. Re-run rather than editing them. |
| **Clip Margin** | Insets the UV square used for clipping on open meshes. |
| **Step Texels** | EEVEE: one march step per this many texels of the height map crossed by the ray (Quality preset: 32 / 16 / 8), never fewer than **Steps**. Lower = cleaner grazing views, slower. 0 = off: EEVEE then marches the fixed **Steps** like Cycles. |
| **Max Steps** | EEVEE, Step Texels on: most steps one ray may take (default 128; at least **Steps** are always taken). Caps the cost of rays that skim the surface. |
| **Steps**, **Refine Steps** | Cycles (and EEVEE with Step Texels 0): march steps per ray (Quality preset 8 / 16 / 32); EEVEE with Step Texels on: the fewest steps of a ray; raise it if layers or bands show at grazing angles. Cycles runs at most 64 on Blender 5.3 and 32 on older 5.x (more overflows its shader stack; the panel says so), and with an Object Map its object test at most 32. Refine Steps: refinement steps after the first hit, both engines. |
| **Normal Strength**, **AO Strength** | Strength of the normal map and of the ambient occlusion. |
| **Dither** | Per-pixel ray jitter: trades step banding for noise. 0 = off. |
| **Wall Fix** | Steep relief walls (stone sides, brick joints) take their grain from the plateau above them, folded over the wall's edge, and their tone from the colour image blurred along the wall, instead of a few stretched texels. 3 extra texture samples. 0 = off. Not clean on every texture (see Limits). |
| **Floor Cut** | 0 = off, range 0 to 1. Every part of the relief lower than this height becomes transparent, so what lies under the mesh shows through (sand between pebbles). The cut lies (1 - Floor Cut) x Depth below the mesh surface. |
| **Shadow Steps**, **Shadow Strength**, **Shadow Softness** | Self-shadows toward the picked Light. |
| Light Direction | Driven by the Light (purple = driver). Do not edit. |

The **Hewn** node also outputs **Hit Position** (world position on the carved relief surface) and **Cavity** (`clamp(1 - hit_height, 0, 1)` crevice depth at zero extra texture fetches), which Contact Blend wires automatically on Hewn contact objects so loose sediment and grains register to the carved stones and settle naturally into recessed joints rather than the flat outer mesh.

**Re-running** Generate on the same material replaces the maps, the node group and the drivers and keeps the inputs you
tweaked, except Depth, Tile, UV Scale and the step counts, which come from the panel and the Mapping node. Re-run after
changing the Mapping node. Mesh edits (extrude, unwrap, shading) need no re-run: leaving Edit or Sculpt mode
refreshes the mesh data the shader uses, in milliseconds.

## 6. Objects standing on the relief: Contact

POM writes no depth, so an object standing on a POM floor meets it on the flat mesh: it cannot sink into the joints and
the stones in front never cover its base. **Contact** fixes this where objects touch the floor.

With **Auto update** on (default) there is nothing to click: every mesh that reaches into the relief of a Hewn
floor gets contact by itself, with the Object Map. Objects that do not render (Disable in Renders on the object or
on one of its collections, or an excluded collection) are ignored. To pick objects by hand (or with Auto update off):

1. In Object mode, select the objects touching the floor, then the floor last (active).
2. In the **Hewn** tab, under **Contact (auto: objects in the relief)**, click **Contact**.

Contact uses an **Object Map**: no geometry. The objects' part below the floor surface (inside the relief layer) is
baked into a small image in the floor's UV space (`<material>_pom_objects`, packed in the .blend, about 0.1 s). The
parallax march meets it like the stones: where a ray reaches an object before a stone, the floor turns transparent there
and the object's own sunk surface shows. Light reaches the sunk part between the stones the same way.

| Setting | Use |
|---|---|
| **Settle objects** | First moves each object down along the floor normal until it rests on the highest stones under it. Moves your objects. |
| **Auto update** | On by default. Any mesh that renders and reaches into the floor's relief gets contact, and one that leaves it is taken out; no selection needed. The map rebuilds once you stop moving, rotating, scaling or editing an object, or changing Depth, and follows animation in the viewport, in F12 renders and in Render Animation (re-baked every frame the objects moved). It does not settle again. Off: nothing changes by itself. |
| **Blend into floor** | Off by default (hard paving, cobbles and set stone stay crisp). Stored per floor (selecting a floor shows its own state; selecting a contact prop resting on a floor shows `Contact on: <floor>` instead of editing the prop). Turn on for loose floors (gravel, pebbles, soil, sand) to bank organic sediment collars and discrete grain-scale floor colour, AO, roughness, specular, dielectric `Metallic`/`Coat` suppression, and front-hemisphere grain normal onto upward-facing slopes of touching objects right above the floor's carved relief. |
| **Smooth** | Shown when **Blend into floor** is ticked. Experimental (0.4.5). Instead of banked sediment and grains, each object is dusted with the floor's colour towards the seam (its own detail kept, lit there as the floor), and the floor takes the object's colour next to it (its own texture kept), so the two meet half way. Works on any floor, also paving. **Blend Height** then sets the width (default 5 cm; **Coverage** and **Slope Min** do not apply) and each change re-bakes a small field (about 0.4 s for one 10 m object), so the slider is not live. It softens the seam from mid distance; it is not a screen-space mesh blend: in close-ups the contact line stays, most of all a light floor against a dark rock. The floor's half needs a flat floor; on curved floors only the objects change. |
| **Blend Height**, **Coverage**, **Slope Min** | Shown when **Blend into floor** is ticked; all sliders scrub live (`< 1 ms`, no map or group rebuild). **Blend Height** (scale-aware default `clamp(0.24 × Depth, 10..55 mm)`, range `0–250 mm`, soft max `80 mm`): how high above the carved floor relief banked sediment and grains can climb (crevices boost reach via `Cavity`). **Coverage** (default `0.50`): density of the banked collar and clustered angular grains (grain diameter auto-estimated `3–18 mm`). **Slope Min** (default `0.35`): minimum upward `dot(Base Normal, floor normal)` to hold grains — vertical walls (`0`) and overhangs (`< 0`) shed dry gravel cleanly; lowering **Slope Min** toward `0` coats vertical posts and walls (e.g. wet mud/sediment). |

![Pale granite outcrop resting in Hewn loose gravel (Rocks Ground 05): Contact only (Blend off), Contact Blend default (13.2 mm), and Contact Blend high (26 mm).](img/fig_contact_blend.jpg)

![Contact Blend across materials and slopes. Top: Hewn SPOM carved stone boulder on Hewn river pebbles (Blend off, default 14.4 mm, deep 32 mm). Bottom: vertical brushed-chrome clearcoated post on gravel (Blend off, default Slope Min 0.35 shedding the vertical wall, and Slope Min 0.0 coating the base with matte dielectric soil).](img/fig_contact_blend_materials.jpg)

- **Two Hewn objects that touch** (a Hewn wall, cliff or rock standing in a Hewn floor) each take the other as a contact since 0.4.5. Their relief is carved behind their faces, so the floor has to show in that gap: before, the object's flat mesh cut the floor off along a straight line. Seen from above the seam now follows both reliefs; at grazing angles little changes. Costs: one more object map (about 2 to 4 s for a 10 m cliff), and a rock's outline in the floor is up to two map texels tighter than with a one-way contact. A file from 0.4.4 changes look at such seams when it is opened with Auto update on. A Hewn node whose Mapping was scaled after Generate has its `UV Scale` brought back in step when the map is built.
- **Contact Blend, in detail**: splices a per-floor `Hewn Contact Blend (<floor>)` group node before every active `Principled BSDF` in each touching object's material (including multi-BSDF `Mix Shader` trees), keeping all existing texture links intact across rebuilds, re-running **Generate**, and F12 renders (including `Subdivision` and Geometry Nodes modifiers). Flat affine rectangular floors use zero-image analytic projection; curved, sculpted, non-rectangular (e.g. circles), or UV-seamed floors automatically bake a packed 16-bit RGBA Floor Surface Map (`<floor_mat>_pom_blend_surf`, `Closest`-sampled across UV seams) so the blend tracks the exact relief contour and never leaks outside the floor silhouette. `Floor Cut` voids are gated cleanly (`0%` ghost blending over open cutouts). When an object touches two or more loose floors (3+ overlapping Hewn meshes), their blend nodes chain order-independently via an unmodified `Base Normal` input and can be removed in any order. On a Hewn contact object (SPOM-on-SPOM), `Position` and `Cavity` are wired from `Hewn.Hit Position` and `Hewn.Cavity` (0.3.x / 0.4.x Hewn groups are upgraded in-place automatically). Floor colour blends toward the floor's interstitial matrix palette over high cobble peaks (`h_floor > 0.55..0.85`), applies floor AO, adds micro contact-AO rims around coarse grains, and drives `Metallic` and `Coat Weight` toward `0` for matte dielectric sediment. Each floor is gated by its own per-instance object attribute (`spom_cb_*`, summarized by `spom_contact_blend`), so another object sharing the same material elsewhere stays completely untouched even at floor level. Files save and reopen without the add-on installed, user sliders are preserved across toggle off/on, and **Remove** unsplices only that floor's node and restores the original material identically when the last floor leaves.
- **Remove**: with objects selected, takes them out of the contact (and removes contact blending on them); with only the floor selected, removes it all (the object map and contact blend). The floor and objects render exactly as before. Removed objects stay out: Auto update does not bring them back. Select them and click **Contact** to bring them back; the objects already in are kept. Deleting a contact object clears it from the map by itself.
- **Upgrading from 0.2.1 or older** changes existing scenes: with Auto update on, objects already resting in the
  relief of a Hewn floor start sinking in when the file is opened and rendered. Click **Remove** (or turn
  Auto update off) to keep the old look.
- **Files with a Contact Patch** (0.2.x had a second method, a dense displaced mesh around the objects; removed after
  0.2.1: hundreds of thousands of triangles, not more accurate than the Object Map): when such a file is opened, the
  patch object, its mask and its Geometry Nodes group are deleted and the floor gets an Object Map of the same objects
  (not settled again). Run Generate once on the material to drop the old patch nodes from its node group (they do
  nothing any more).
- Object Map, in detail: per texel of the floor's UV space (square in world units even on rectangular floors) it stores
  the top and bottom of the objects inside the relief layer and the distance to their outline (16-bit), read with smooth
  (Cubic) filtering so the contact line stays smooth in close-ups; maps made by 0.2.1 keep a texel-stepped outline until
  the next Contact or auto update. Mirrored (negative-scale) objects, inverted-normal closed meshes, open vertical
  sheets, flattened cube/slab floors and contacts straddling a floor UV seam are handled automatically (UV seams fall
  back to exact 3D raycast baking). Shadow rays crossing the floor meet the stones, so light reaches the
  object's sunk part only between them. The floor's own self-shadow (toward the panel Light) ignores the objects:
  their real cast shadow already darkens the floor.
- A contact object with its own Hewn material (a POM rock or a coplanar cobblestone patch on a POM sand floor) is baked from its relief, not its flat mesh, so the floor does not open a dark gap where the surface is carved in. Upward-facing planar SPOM patches on flat floors evaluate their height map directly per object-map texel (stone-by-stone height blending with zero triangle-budget starvation and an alpha edge guard that prevents border sky holes when 3+ Hewn meshes overlap). Changing a contact object's Depth or Mapping rebuilds the map. When multiple Hewn objects touch, floor-vs-prop ranking compares rotation-invariant intrinsic dimensions (wide flat sheets outrank bulky rotated 3D props, then larger principal 2D footprint area), so a rotated 3D prop cannot outrank a flat floor patch underneath it.
- After editing the **floor** mesh, click Contact again: Auto update watches the contact objects and Depth, not the
  floor.
- The floor's material gets **transparent shadows** while a contact exists, also an automatic one (light must reach
  the sunk part through the floor). Elsewhere the floor still casts its mesh shadow as before. They are switched off
  again when the last contact object leaves.

## 7. Tips

- **Closed meshes**: tick Seamless (tile), or the UV seam cuts the relief.
- **Planes and walls** with Seamless off: the outline also breaks at the UV square's borders.
- **Grazing views of deep relief**: EEVEE spends more steps there by itself (Step Texels); lower Step Texels if the
  outline still looks soft. In Cycles raise Steps (32–64). Check the outline at 100 % before a final render.
- **A patch with a ragged outline** (pebbles on sand): lower the height map outside the patch in an image editor and use
  Floor Cut. There is no mask option in the panel yet.
- **Height map inside out** (stones read as holes): Invert relief and re-run.
- **Viewport**: shown above in an EEVEE render. Viewport behaviour (speed, look at 1 sample) has not been measured.

## 8. Limits

- Cycles marches at most 32 steps on Blender 5.0 to 5.2 (64 on 5.3): more makes the shader too big for Cycles. The cap is
  fixed when you Generate: re-run Generate when a file made on 5.3 is rendered with Cycles on an older 5.x.
- The relief only **cuts into** the outline, never extends it: the object looks slightly smaller than with true
  displacement.
- POM writes no depth: intersections with other objects follow the mesh, not the relief (Contact fixes this where
  objects touch the floor). So does the cast shadow, unless Relief Shadows is on.
- Contact: one contact floor per material. For a second floor with objects on it, give it its own copy
  of the material (Material tab: click the number next to the material name), select that floor, then run **Generate**
  on the copy's colour image: the copy gets its own maps.
- Contact: the part of an object **above** the floor still casts its shadow on the flat floor surface, not on the
  stones (the shadow lands up to Depth x tan(sun angle) off where the relief is deep). In EEVEE (`Step Texels > 0`),
  solid contact objects are marched per-pixel (box-culled outside the object box, at least 0.5 step per object-map
  texel) so thin planks and poles stay intact at grazing angles; in Cycles (and for carved SPOM-on-SPOM contacts) the
  object map is sampled at `Steps`, so very thin objects seen edge-on in Cycles may need higher `Steps`.
- Contact in Cycles: with nothing below the floor, the sunk band of an object can read lighter than real geometry
  (its bounce rays going down meet nothing). A ground or a dark world below the floor hides it.
- Blender 5.0, EEVEE: the thin sunk band of a contact object can shade differently from one render to the next (5.3 is
  consistent). The contact outline is the same.
- Back faces are discarded: a single-sided plane is invisible from behind.
- Mesh edits are picked up when you leave Edit or Sculpt mode. Deformation by modifiers or armatures is not (the bake
  is on the base mesh).
- AO and the wall map's wall / no-wall decision are baked for the panel Depth. The node's Depth input rescales the
  relief and the wall fold, not the AO: re-run Generate after a large Depth change.
- A Mapping node's scale is used, its rotation is not.
- Sharp edges (a cube, a wall's corner; 0.4.5, interior edge stretching and Cycles fixes in 0.4.6): where two faces of
  one Hewn material meet at more than 30°, each is also cut by the other's relief, as real displacement carved inward
  would be: the outline breaks there, and between two faces seen together rays continue into the neighbour's relief
  without stretching along the edge. Stone tops of two faces still meet in a ridge along the edge (they do with real
  displacement too; bevel the mesh itself for round corners). Costs render time on these meshes only: about +20 % in
  EEVEE, +85 % in Cycles on a cube (Cycles sharp-edge march is capped at 32 steps). Not through modifiers (apply them),
  not across two materials, 4 neighbours per face. Re-run Generate after adding the first sharp edge to a mesh,
  removing a modifier, or upgrading a file from 0.4.5. With a shallow Depth the break is small: 3 cm on a 2 m cube
  moves the outline by a few pixels, also with real displacement.
- Only the UV square is clipped, not UV island borders inside it.
- Wall Fix is not clean on every set: on scanned sets with deep relief it also changes rounded stone tops, and sides can
  come out paler than the tops.
- Tested on Windows. macOS and Linux are not tested yet.

## 9. Messages

| Message | Fix |
|---|---|
| Greyed-out Generate button | Select a colour **Image Texture** node in the Shader Editor, on a mesh, in Object mode. |
| `Selected image node must have an image assigned to it.` | Load an image into the node. |
| `Active object must have a UV map.` | Unwrap the mesh. |
| `No height or normal map found for <image>...` | Wire a height map (Displacement or Bump node) or a normal map (Normal Map node), or put it next to the colour image, named like it (`stone_diff.jpg` + `stone_disp.png`). Nothing is created. |
| `normal map convention unclear from its slopes ... : OpenGL assumed` | Set **Normal Map** to OpenGL or DirectX in the panel and re-run if the lighting looks inverted. |
| Greyed-out Contact / Remove | Object mode; the floor (with a Hewn material) must be the active object. Remove also needs an existing contact. |
| Panel shows old labels after installing a new zip over an old one | Restart Blender once. |
| `Select the objects touching the floor, then the floor (active)` | Select the objects first, the floor last. |
| `The selected objects are not near the floor` | The objects are not over the floor's relief; move them onto the floor. |
| `<floor> has no Hewn attributes: run Generate on it first` | The material was generated on another object: run Generate with this floor active. |
| `<material> already has contact objects on <other floor>...` | Give this floor its own copy of the material (Material tab: click the number next to its name), then run Generate on the copy with this floor active. |
| `<material>: height map <material>_pom_height not found (run Generate on this material)` | The material is a copy of a Hewn material: run Generate on it with this floor active. |

---

Screenshots come from `dev/guide_shots.py` (Blender with a window), the before / after renders from
`dev/guide_renders.py` (headless), figures from `dev/guide_figures.py` (see `dev/README.md`). How the shader works and
how it is measured: [development notes](development.md).
