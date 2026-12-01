# Silhouette POM

Blender add-on (5.0+, EEVEE & Cycles) : one click turns a PBR texture set (color + height or normal map) into a parallax occlusion material whose relief breaks the silhouette of the object, on flat and curved meshes.

By Amsy3D.

# Installation

Zip this folder, then in Blender : **_Edit -> Preferences -> Add-ons -> Install from disk_**, and enable the add-on. Nothing else to install.

# Usage

Step by step with screenshots: [docs/user-guide.md](docs/user-guide.md).

In the **_Shader Editor_** side bar, **_SPOM_** tab : select a color image node of the active object's material (object mode), then click _Generate Silhouette POM Material_.

The maps are taken from the material (height into a Displacement or Bump node, normal through a Normal Map node, roughness, possibly a channel of an ARM / ORM map through Separate Color, AO multiplied into the base colour), else from the files next to the color image named like it (Poly Haven `diff/disp/nor_gl/nor_dx/rough/ao/arm`, ambientCG `Color/Displacement/NormalGL/NormalDX/Roughness/AmbientOcclusion`, and `albedo/basecolor/height/bump/normal/nrm/roughness/ao`, same resolution token preferred). What was found and derived is reported in the status bar and the console.
- Height : 8-bit, 16-bit or float; 8-bit terraces are smoothed away (never more than half a level from the file). The file range used is its 0.1 % to 99.99 % percentiles (the deepest pits are clipped, the tops kept). With a Displacement node, **Depth = its Scale x that range** (mid-level only moves a truly displaced surface, POM's top is the mesh) and its link to the Material Output is muted, as true displacement or bump would add the relief twice; otherwise the panel Depth is used.
- Normal map : OpenGL or DirectX from the file name (`gl` / `dx`), else from the height's slopes, or forced in the panel (**Normal Map**). Missing : derived from the height (consistent with Depth).
- Missing AO is computed from the height, a missing height is integrated from the normal map. Roughness is never invented : without a roughness map the Principled's roughness is left as it is.
- Nodes between the color image and the BSDF (Hue/Saturation...) are bypassed (reported).
- A color image with neither a height nor a normal map is refused (nothing is created).

It generates the missing maps plus wall, base & detail maps (packed in the .blend), bakes the object's UV frame & curvature (mesh attributes `pom_dPdu`, `pom_dPdv`, `pom_II`) and inserts a _Silhouette POM_ node group between the image and the Principled BSDF. Re-running replaces the maps, group & drivers and keeps the group inputs you tweaked (except Depth, Tile, UV Scale & the step counts, which come from the panel / Mapping node).

- **Depth** : relief depth (world units), carved below the mesh surface (the mesh is the top of the relief).
- **Quality** : 8 / 16 / 32 ray march steps. Sets the _Steps_, _Refine Steps_ & _Shadow Steps_ group inputs, which can be changed afterwards without re-running.
- **Seamless (tile)** : relief continues across UV borders. Off : rays leaving the UV square are discarded, which cuts the silhouette at the borders of open meshes (planes, walls).
- **Invert relief** : for height maps where white is deep.
- **Normal Map** : Auto / OpenGL / DirectX convention of an existing normal map.
- **Light** : optional light for parallax self-shadows (its direction is driven into the node group).
- **Relief Shadows** : the shadow cast on other objects follows the relief, not the mesh. Off by default : it costs render time (about +25 % in Cycles, +40 % in EEVEE at 16 steps) and in EEVEE a pale fringe can appear past the terminator of curved objects.

Rays also exit the relief at the outline of curved meshes (spheres, cylinders...), giving a broken silhouette there too. Steep relief walls (stone sides, brick joints) take their grain from the plateau above them, folded over the wall's edge, and their tone from the color image blurred along the wall, instead of a few stretched texels (_Wall Fix_ input, 0 to disable; 3 extra texture samples). _Floor Cut_ (0 to 1, 0 = off) makes every part of the relief lower than that height transparent, so what lies under the mesh shows through (sand between pebbles). The floor is at (Floor Cut - 1) x Depth below the mesh. To shape a patch with a ragged outline, lower the height map outside the patch yourself : there is no mask option yet.

Other group inputs : _Clip Margin_, _Normal Strength_, _AO Strength_, _Dither_ (per pixel ray jitter, trades step banding for noise), _Shadow Strength_, _Shadow Softness_.

**Contact** (panel, under Generate) : select the objects standing on the floor, then the floor (active), click _Contact_. The objects then sink into the joints and the stones in front cover their base. Two methods :
- _Object Map_ (default, no geometry) : the objects' part inside the relief layer (below the floor surface, down to Depth) is baked into a small image in the floor's UV space (`<material>_pom_objects`, packed; top and bottom of the objects per texel and where they are). The parallax march meets it along with the stones : where a ray reaches an object before a stone, the floor turns transparent there and the object's own sunk surface shows; the floor's self-shadow march meets it too, and light reaches the sunk part between the stones (transparent shadows). Bake about 0.05-0.15 s.
- _Patch_ : within _Margin_ x Depth of the objects the floor becomes real geometry : a child mesh of the floor (`<floor> SPOM Contact`) displaced by Geometry Nodes with the material's own height map, Depth and Mapping (driven), shaded by the floor's material with the march off. The floor is made transparent where its rays hit the relief inside the patch (distance-field mask `<material>_pom_contact`). _Spacing_ : one vertex every N height texels. Hundreds of thousands of triangles.

_Settle objects_ : first moves each object down along the floor normal until it rests on the relief. _Auto update_ (on by default) rebuilds the contact once contact objects stop being moved, rotated, scaled or edited, or the Depth changes (no settle); an object map also follows animation (frame change, including Render Animation). Click again to add objects (the ones already in are kept); _Remove_ takes the selected objects out, or everything if only the floor is selected (the floor then renders exactly as before). While a contact exists the floor's material has transparent shadows.

# Limits

- POM does not write depth : intersections with other objects follow the mesh, not the relief (use Contact where objects touch it). So does the cast shadow, unless Relief Shadows is on.
- The relief can only cut into the silhouette, never extend it.
- Back faces are discarded (a single sided plane is invisible from behind).
- Mesh edits (extrude, unwrap, shading) are picked up automatically when you leave Edit / Sculpt mode: no re-run needed. Deformation by modifiers or armatures is not (the bake is on the base mesh). Click Contact again after editing the floor.
- Wall Fix is not clean on every set : on scanned sets with deep relief it also changes rounded stone tops, and sides can come out paler than the tops.
- AO and the wall map's wall/no-wall decision are baked for the panel Depth; the Depth input of the node rescales the relief, the wall fold and its fade, but not the AO (re-run for large changes).
- A Mapping node's scale is used, its rotation is not.
- Contact, Object Map : the part of an object above the floor casts its shadow on the flat mesh surface, not on the stones (off by up to Depth x tan(sun angle) where the relief is deep); under an object the relief renders darker than real geometry (the self-shadow darkens its colour, ambient included); an object thinner than one march step at a grazing view can fall between two samples (raise Steps). One contact floor per material; keep contacts away from UV seams.
- Contact, Patch : it does not follow animation; it stops at UV seams and island borders (keep the contacts away from them); one patched floor per material (two floors sharing a material: give each its own copy); an object's cast shadow lands on the real relief inside the patch and on the mesh surface beyond it, so where it crosses the patch edge it shows a step, visible at grazing views; at grazing views the floor can still hide the sunk base of a thin object when its rays travel past the margin under it (raise Margin). Cost, measured on a 4K Poly Haven cobble set (1.5 m), a 10 cm cylinder and a 15 cm sphere, default Margin 2 / Spacing 3 : 513 k triangles, operator 0.5-1 s, render +0.22 s per frame in EEVEE (64 spp, 1280 x 720, +54 % in that small scene, mostly the triangles) and +12 % in Cycles.
- Only the UV square is clipped, not UV island borders inside it; flat faces meeting at sharp edges (a cube) don't break the silhouette at those edges.

# Tests

        python module_pbr_maps.py
        blender -b --factory-startup --python tests/pom_harness.py -- --out DIR --synthetic

The harness renders the material next to a truly displaced dense mesh and prints silhouette / color errors. `dev/README.md` lists the end-to-end tests on PBR sets.

# License

[GPL](LICENSE).
