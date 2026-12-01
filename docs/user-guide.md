# Silhouette POM — user guide

Silhouette POM turns a PBR texture set (colour plus a height or normal map) into a parallax occlusion material. The relief
breaks the outline of the object, on flat meshes and on curved ones (spheres, cylinders, organic shapes), without adding
geometry.

Blender 5.0 or newer, EEVEE and Cycles. Screenshots: Blender 5.3 on Windows, Shading workspace, Poly Haven
`cobblestone_floor_04` (CC0) on a UV sphere.

## 1. Install

1. Get `SilhouettePOM.zip` (do not unzip it).
2. **Edit > Preferences > Add-ons**, the drop-down arrow at the top right of the list, **Install from Disk...**, pick the zip.
3. Tick **Silhouette POM** in the list. Nothing else to install: no Python packages, no model download.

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
never invented: without a roughness map the Principled's roughness stays as it is.

## 3. Select the colour image and open the SPOM tab

In the **Shader Editor**, click the colour **Image Texture** node so it is the active node (white outline), press **N**
for the sidebar and open the **SPOM** tab.

![Shading workspace before Generate: colour image node selected, SPOM tab open in the Shader Editor sidebar](img/guide_workspace_before.jpg)

![The SPOM panel](img/guide_panel.png)

| Setting | What it does |
|---|---|
| **Depth** | Relief depth in scene units, carved **below** the mesh surface (the mesh is the top of the relief). Ignored when the material has a Displacement node: then Depth = the node's Scale x the height range used (51 mm here: Scale 0.06). |
| **Quality** | Low / Medium / High = 8 / 16 / 32 ray-march steps. More is cleaner at grazing angles, slower to render. Deep relief seen edge-on (about 5 cm at 80°) needs 32 or more. Can be changed afterwards on the node (Steps). |
| **Seamless (tile)** | Relief continues across UV borders. **Tick it for closed meshes** (sphere, cylinder) and tiling textures. Unticked, rays leaving the UV square are discarded, which cuts the outline at the borders of open meshes (planes, walls). |
| **Invert relief** | For height maps where white is deep. |
| **Normal Map** | Convention of an existing normal map. Auto reads `gl` / `dx` in the file name, otherwise guesses from the height's slopes. |
| **Light** | Optional light for parallax self-shadows. Its direction is driven into the node, so moving or rotating the light updates the shadows. Empty: no self-shadows. |
| **Relief Shadows** | The shadow cast on other objects follows the relief instead of the mesh. Off by default: it costs render time (about +25 % in Cycles, +40 % in EEVEE at 16 steps), and in EEVEE a pale fringe can appear past the terminator of curved objects. |

## 4. Generate

Click **Generate Silhouette POM Material**. At 4K it takes about 15–20 s (the derived maps are computed in Python), then
the shader compiles ("Compiling shaders" in the viewport).

![Shading workspace after Generate](img/guide_workspace_after.jpg)

What changed in the material:

![After Generate: the Silhouette POM node sits between the image textures and the Principled BSDF; the Displacement link is muted (red)](img/guide_nodes_after.png)

- A **Silhouette POM** node group now feeds Base Color, Roughness, Specular, Normal and Alpha of the Principled BSDF.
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

Select the **Silhouette POM** node: its inputs are in the sidebar **Node** tab (or on the node itself). They take effect
immediately, no re-run needed.

![Silhouette POM node inputs in the sidebar Node tab](img/guide_group_inputs.png)

| Input | Use |
|---|---|
| **Depth** | Relief depth. Rescales the relief live, but AO and the wall decision were baked for the Depth at Generate: re-run for large changes. |
| UV Scale, Tile | Set from the Mapping node and the Seamless option. Re-run rather than editing them. |
| **Clip Margin** | Insets the UV square used for clipping on open meshes. |
| **Steps**, **Refine Steps** | Ray-march steps and refinement steps (Quality preset). Raise Steps if layers or bands show at grazing angles. |
| **Normal Strength**, **AO Strength** | Strength of the normal map and of the ambient occlusion. |
| **Dither** | Per-pixel ray jitter: trades step banding for noise. 0 = off. |
| **Wall Fix** | Steep relief walls (stone sides, brick joints) take their grain from the plateau above them instead of a few stretched texels. 0 = off. Not clean on every texture (see Limits). |
| **Floor Cut** | 0 = off. Every part of the relief lower than this height becomes transparent, so what lies under the mesh shows through (sand between pebbles). |
| **Shadow Steps**, **Shadow Strength**, **Shadow Softness** | Self-shadows toward the picked Light. |
| Light Direction | Driven by the Light (purple = driver). Do not edit. |

**Re-running** Generate on the same material replaces the maps, the node group and the drivers and keeps the inputs you
tweaked, except Depth, Tile, UV Scale and the step counts, which come from the panel and the Mapping node. Re-run after
changing the Mapping node. Mesh edits (extrude, unwrap, shading) need no re-run: leaving Edit or Sculpt mode
refreshes the mesh data the shader uses, in milliseconds.

## 6. Objects standing on the relief: Contact

POM writes no depth, so an object standing on a POM floor meets it on the flat mesh: it cannot sink into the joints and
the stones in front never cover its base. **Contact** fixes this where objects touch the floor.

1. In Object mode, select the objects touching the floor, then the floor last (active).
2. In the **SPOM** tab, under **Contact (objects, then floor)**, pick the method and click **Contact**.

| Setting | Use |
|---|---|
| **Object Map** (default) | No geometry. The objects' part below the floor surface (inside the relief layer) is baked into a small image in the floor's UV space (`<material>_pom_objects`, packed in the .blend, about 0.1 s). The parallax march meets it like the stones: where a ray reaches an object before a stone, the floor turns transparent there and the object's own sunk surface shows. Light reaches the sunk part between the stones the same way. |
| **Patch** | Real displaced geometry around the objects (see below). Hundreds of thousands of triangles. |
| **Margin**, **Spacing** | Patch only: how far around the objects the floor becomes geometry (in relief Depths, default 2), and one vertex every this many height-map texels (default 3). |
| **Settle objects** | First moves each object down along the floor normal until it rests on the highest stones under it. Moves your objects. |
| **Auto update** | On by default: after you move, rotate, scale or edit a contact object, or change Depth, the contact rebuilds by itself once you stop. An Object Map also follows animation, in the viewport and in Render Animation (re-baked every frame the objects moved). It does not settle again. |

- **Remove**: with objects selected, takes them out of the contact; with only the floor selected, removes it all (map
  or patch, mask, cut). The floor renders exactly as before.
- The floor's material gets **transparent shadows** while a contact exists (light must reach the sunk part through the
  floor). Elsewhere the floor still casts its mesh shadow as before.
- Patch: a mesh named `<floor> SPOM Contact`, a child of the floor (not selectable), displaced by Geometry Nodes with the
  material's own height map; Depth and the Mapping node drive it. The floor is made transparent where the patch takes
  over (mask `<material>_pom_contact`).

## 7. Tips

- **Closed meshes**: tick Seamless (tile), or the UV seam cuts the relief.
- **Planes and walls** with Seamless off: the outline also breaks at the UV square's borders.
- **Grazing views of deep relief** need more Steps (32–64). Check the outline at 100 % before a final render.
- **A patch with a ragged outline** (pebbles on sand): lower the height map outside the patch in an image editor and use
  Floor Cut. There is no mask option in the panel yet.
- **Height map inside out** (stones read as holes): Invert relief and re-run.
- **Viewport**: shown above in an EEVEE render. Viewport behaviour (speed, look at 1 sample) has not been measured.

## 8. Limits

- The relief only **cuts into** the outline, never extends it: the object looks slightly smaller than with true
  displacement.
- POM writes no depth: intersections with other objects follow the mesh, not the relief (Contact fixes this where
  objects touch the floor). So does the cast shadow, unless Relief Shadows is on.
- Contact, both methods: one contact floor per material (two floors sharing a material need their own copies); keep the
  contacts away from UV seams and island borders.
- Object Map: the part of an object **above** the floor still casts its shadow on the flat floor surface, not on the
  stones (the shadow lands a little off where the relief is deep); the stones' shadow on the object's sunk part and the
  object's sunk part's shadow on the stones are right. Under an object the relief comes out darker than with real
  geometry (it gets no ambient light either). Objects thinner than one march step (a thin pole seen at a grazing angle)
  can slip between two samples: raise Steps.
- Patch: it does not follow animation. An object's shadow lands on the real relief inside the patch but on the mesh
  surface beyond it: where it crosses the patch edge it shows a step, visible at grazing views. It adds triangles (about
  0.5 million for two small objects at the default Spacing) and render time.
- Back faces are discarded: a single-sided plane is invisible from behind.
- A Mapping node's scale is used, its rotation is not.
- Only the UV square is clipped, not UV island borders inside it. Flat faces meeting at sharp edges (a cube) don't break
  the outline at those edges.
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
| Greyed-out Contact / Remove | Object mode; the floor (with a Silhouette POM material) must be the active object. Remove also needs an existing contact. |
| `Select the objects touching the floor, then the floor (active)` | Select the objects first, the floor last. |
| `The selected objects are not near the floor` / `No floor within the margin...` | The objects are farther from the floor than Margin x Depth; move them closer or raise Margin. |
| `<floor> has no Silhouette POM attributes: run Generate on it first` | The material was generated on another object: run Generate with this floor active. |
| `<material> already has contact objects on <other floor>...` | Give this floor its own copy of the material (and Generate it). |

---

Screenshots come from `dev/guide_shots.py` (Blender with a window), the before / after renders from
`dev/guide_renders.py` (headless), figures from `dev/guide_figures.py` (see `dev/README.md`). How the shader works and
how it is measured: [development notes](development.md).
