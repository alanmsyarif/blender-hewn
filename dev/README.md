# Development scripts

Run Blender scripts from the repo root. Never point them at your real Blender user folder: use a temp one.

**Temp user scripts dir** (needed by `maps_test.py` / `detect_test.py`, which install the add-on there):

    mkdir -p TMP/addons        # create 'addons' BEFORE starting Blender, or it is not on sys.path
    export BLENDER_USER_SCRIPTS=TMP

**Test sets**: Poly Haven CC0 maps (diff, disp, nor_gl, nor_dx, rough, ao, arm) into the git-ignored `work/`:

    python dev/fetch_polyhaven.py work/ph cobblestone_floor_04 rustic_stone_wall_02 [--res 4k]

**Checks**

    python module_pbr_maps.py                                                    # self-check, no Blender
    blender -b --factory-startup --python tests/pom_harness.py -- --out OUT --synthetic   # POM vs displaced ground truth
        [--relief-shadows on --ground 0 --views v45,wide --sun=-0.8,0.15,0.55]   # cast shadows on a ground plane (no alpha metrics then)
    blender -b --factory-startup --python dev/detect_test.py -- --set work/ph/cobblestone_floor_04 --work OUT   # map detection
    blender -b --factory-startup --python dev/maps_test.py -- --color work/ph/cobblestone_floor_04/cobblestone_floor_04_diff_4k.jpg \
        --out OUT --scale 0.06 [--setup color] [--engine cycles] [--shapes plane,sphere,cylinder] [--views v45,limb] \
        [--disp 8BIT_COPY --gt-disp 16BIT_ORIGINAL] [--normal NOR_DX] [--raw-height] [--wallfix] [--check-mute] [--save FILE]

**Mesh refresh** (floor with POM, an edge extruded into a wall and unwrapped in Edit mode: leaving Edit mode must re-bake
the `pom_*` attributes; renders `wall_stale.png` / `wall_refreshed.png`; checks that moving a light or object does not
re-bake):

    blender -b --factory-startup --python dev/refresh_test.py -- --set work/ph/cobblestone_floor_04 --out ABS_OUT

**Contact auto update** (object scaled / Depth raised after the contact: the handler notices, the timer rebuilds; a
light move does not; object map: an animated object is re-baked on every frame change, and on every frame of a Render
Animation (from the render depsgraph); renders before / stale / rebuilt):

    blender -b --factory-startup --python dev/contact_auto_test.py -- --set work/ph/cobblestone_floor_04 --out ABS_OUT

**Automatic contact** (no selection: every POM floor gets an object map of the meshes in its relief layer; drop / lift-off
(untouched floor, render diff 0) / scale / light / hide_render / excluded and render-disabled collections / opt-out /
non-mesh / Remove + Contact operators / two floors on one material, then the material copy + Generate route / animation
landing and lifting / first sight of a 0.2.1 map / curved (sphere) floor drop and lift / handler time with 200 objects x
3 floors / bake time with and without the far-vertex cull; writes results.txt, renders and curved_composite.png; sets
without an AO file get a computed one):

    blender -b --factory-startup --python dev/contact_detect_test.py -- --set work/ph/cobblestone_floor_08 --out ABS_OUT

**Contact** (objects on the floor: POM only | Object Map | ground truth = the floor as a dense mesh displaced by the
material's height image; object masks (floor = holdout) give IoU / edge px vs ground truth and a 'which object did the
camera ray hit' error map (red: object only in the variant, blue: only in the ground truth); EEVEE or Cycles; `--check`
adds the functional checks: re-run / Generate re-run / remove / save -> reopen; `--perf` times POM only vs the map).
Scenes: `flat` (cylinder + sphere), `curved` (post on a sphere floor), `pole` (12 mm pole), `suzanne` (the user's case:
8 m floor, Mapping 4, subdivided Suzanne partly buried, low camera; `--depth 0.09` / `0.176`), `gravel` (tilted box
pushed into ganges_river_pebbles), `box` (1 m cube sunk 3 cm in cobblestone_floor_08, close low view of its face: asserts
no dark fringe of the floor's shadow on the face, 5.3 only), `spom` (0.3 m sphere with its own Hewn material,
rustic_stone_wall_02, sunk 3.5 cm in cobblestone_floor_08; adds a `flat` column = map baked from the sphere's flat mesh;
ground truth displaces both; asserts the map shows no black gap under the sphere, 5.3 only):

    blender -b --factory-startup --python dev/contact_test.py -- --set work/ph/cobblestone_floor_04 --out ABS_OUT \
        [--scenes flat,curved,pole,suzanne,gravel,box,spom] [--views v45,v70,v82] [--engine cycles] [--methods map|none] \
        [--depth 0.09] [--check] [--perf --views v70 --samples 64]

**0.2.x Contact Patch migration** (make a file with the released add-on from a worktree of a 0.2.x commit, in its own
temp user scripts dir; then open it with this add-on: patch, mask, Geometry Nodes group gone, Object Map of the same
objects, contact outline vs a fresh map IoU >= 0.99, no hole in the floor; writes OUT/migrate.png and results.txt):

    git worktree add work/old c7b6abe
    BLENDER_USER_SCRIPTS=TMP_OLD blender -b --factory-startup --python dev/contact_migrate_test.py -- --make work/old \
        --set work/ph/cobblestone_floor_08 --old-blend ABS_OLD.blend --out ABS_OUT_OLD
    blender -b --factory-startup --python dev/contact_migrate_test.py -- --set work/ph/cobblestone_floor_08 \
        --old-blend ABS_OLD.blend --out ABS_OUT

**Contact on the 2020 Pixel Depth Offset sample** (patch D9198's `pom-sample.blend`, Camera-1: a cube sitting in gravel on
a bumpy floor; floor raised 12 mm for its Midlevel 0.7; POM only | object map | true displacement, crops on the
cube's base with error maps):

    blender -b --factory-startup --python dev/contact_sample.py -- --blend work/pom-sample.blend --out ABS_OUT [--engine cycles]

`maps_test.py`: `--setup linked` (default) wires colour, roughness, normal (Normal Map) and height (Displacement node, Scale
`--scale`, as the Poly Haven add-on does: 0.06 cobblestone_floor_04, 0.08 rustic_stone_wall_02); `--setup color` wires only
the colour and lets the operator find the maps by file name. Ground truth = dense mesh displaced by the scanned height. On the
first shape it also checks the panel, re-run idempotence, two materials on one colour image, save -> reopen in a fresh
Blender, and the add-on disabling. See its docstring.

**Zip install** (as a user, no dependency step): `--zip` builds the add-on zip (root modules, LICENSE, readme) if missing and
installs it through Preferences; run again with `--installed` in a new Blender on the same TMP to check after a restart:

    blender -b --factory-startup --python dev/maps_test.py -- --zip OUT/Hewn.zip --color COLOR --out OUT --shapes plane --views v45
    blender -b --factory-startup --python dev/maps_test.py -- --installed --color COLOR --out OUT --shapes plane --views v45

**Comparisons** (WIP: only the Wall Fix section exists; MAPS holds `<case>_normal.png`, an OpenGL normal map of each photo,
formerly written by the removed `cli.py`)

    blender -b --factory-startup --python dev/compare.py -- --maps MAPS --out OUT --case cobble=COBBLE.jpg \
        --case stonewall=STONEWALL.jpg:invert --case brick=BRICK.jpg --only wallfix
    blender -b --factory-startup --python dev/wf_debug.py -- MAPS cobble COBBLE.jpg 0 0.03 70 0.5 0.12,-0.05 0.3,-0.7,0.5 OUT --debug fold

Test photos used before the PBR sets (not in the repo): Unsplash 1585750629540-b9d37137562a (cobble), 1763633856253-e7f6a9cbd16c
(stonewall, needs invert), 1518714049508-96a3054cdaef (brick).

**GPU cost and accuracy** (`perf.py`; EEVEE GPU time needs the OpenGL backend + `--profile-gpu`, Vulkan gives none headless;
run from OUT, profile.json lands in the CWD; RES = temp user resources dir, for the optional Parallax Node competitor zip;
then parse / score with a venv holding `flip-evaluator numpy pillow`):

    cd OUT && BLENDER_USER_SCRIPTS=TMP BLENDER_USER_RESOURCES=RES blender -b --factory-startup --gpu-backend opengl --profile-gpu \
        --python REPO/dev/perf.py -- --mode time --set work/ph/cobblestone_floor_04 --out OUT [--competitor ZIP] [--engine cycles]
    blender -b --factory-startup --python dev/perf.py -- --mode quality|flicker --set SET --scale 0.06 --out OUT [--engine cycles]
    VENV/python dev/perf.py --parse OUT \
        # GPU ms/sample per variant (Prepass / Shading / Shadow passes), wall clock
    VENV/python dev/perf.py --score OUT \
        # NVIDIA FLIP + edge px vs true displacement, flicker, composites in OUT/score

**User guide figures** (`docs/img/guide_*`): UI screenshots need a Blender window (no `-b`; covers the screen ~1.5 min,
open every PNG, frames can come out stale, re-run), before / after renders are headless:

    BLENDER_USER_SCRIPTS=TMP blender --gpu-backend vulkan --factory-startup -p 0 0 1920 1080 --python dev/guide_shots.py -- \
        --set work/ph/cobblestone_floor_04 --out ABS_SHOTS
    BLENDER_USER_SCRIPTS=TMP blender -b --factory-startup --python dev/guide_renders.py -- --set work/ph/cobblestone_floor_04 --out RENDERS
    python dev/guide_figures.py ABS_SHOTS RENDERS

**Polygon comparison** (product page figure: POM | displacement on the same mesh | displacement on a dense mesh, wireframes below; prints triangle counts)

    python dev/fetch_polyhaven.py work/ph cobblestone_floor_04
    blender -b --factory-startup --python dev/polygons.py -- --set work/ph/cobblestone_floor_04 --out work/polygons \n \
        --hdri HDRI.hdr \
        # optional: HDRI lighting (the figure uses Poly Haven autumn_field_puresky, 1k)

## Paper figures

`paper_figures.py` renders Figs. 2, 3, 5, 6 and 7 of `docs/paper.html` (Cycles, HDRI with its own sun, grey-card grade) and
composes the web JPEGs; usage in its docstring. Inputs: 8K Poly Haven sets from `fetch_polyhaven.py`
(`rustic_stone_wall_02`, `cobblestone_floor_08`, `dense_sand`), the HDRI `spiaggia_di_mondello` and the model
`wine_barrel_01`, all CC0.
