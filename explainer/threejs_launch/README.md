# Blender Hewn — Three.js Cinema Launch Film & Beginner Explainer

> **Working Title:** *20 Million Triangles… or 1 Smooth Tube? (Free Blender Add-on)*
> **Deliverables:**
> - `out/blender_hewn_launch_16x9.mp4` — **72.0 s Full HD (`1920×1080`, 24 fps, H.264 BT.709, `-14.0 LUFS` / `-1.2 dBTP` stereo AAC)**
> - `out/blender_hewn_launch_9x16.mp4` — **36.0 s Native Vertical Short (`1080×1920`, 24 fps, safe-zone native rig, seamless loop)**
> - `out/thumb_T1_live.png` & `out/thumb_T2_live.png` — **1920×1080 live WebGL2 A/B thumbnails (`SAME MESH?` / `SPOT THE FAKE.`)**
> - `index.html` — **Live interactive Three.js WebGL2 studio player** (scrub all 72 s or play in real time, toggle 16:9 / 9:16)

---

## 1. Verified Shader Math Parity (`< 0.5 px` Gate)

This Three.js WebGL2 engine (`src/hewn_shader.js`, `src/hewn_geometry.js`) is a direct mathematical port of Blender Hewn (`module_pom.py` & `module_contact.py`) rather than an approximate bump/parallax effect:
- Exact per-corner area-weighted `dPdu`, `dPdv`, and second fundamental form `II = (L, 2M, N)` (`module_pom.py:246-290`).
- Exact sharp convex edge (`> 30°`) coplanar slab baking into `1024×64` RGBA32F tables (`module_pom.py:66-184`).
- Exact UV-space Object Map Contact (`s_obj < s`, 6-step bisection, `module_pom.py:868-926`) and two-regime slope-gated `Blend into floor` (`module_contact.py:1976-2282`).
- Uncompressed 16-bit-sourced Float32 heightmaps (`disp_1024.f32`) + Halton (2, 3) sub-pixel accumulation + Blender AgX tone mapping.

Run the automated parity check against `explainer/hewn_ray.py` (itself verified to `0.049 px` against Blender 5.3.1 Cycles):
```bash
python3 explainer/threejs_launch/validate_port.py
```
**Verified result (`out/validation_report.json`):**
- Mean outline error vs. `explainer/hewn_ray.py`: **`0.0115 px`** (`95th pct: 0.0 px`, `max: 1.0 px`)
- Pixel-for-pixel coverage agreement: **`99.9964%`**

---

## 2. Commands & Workflow

```bash
# 0. Install Three.js & fetch CC0 2K Poly Haven PBR textures + Float32 heightmaps
npm --prefix explainer/threejs_launch install
python3 explainer/threejs_launch/fetch_assets.py

# 1. Interactive browser preview (live WebGL2 player & timeline scrubber)
python3 -m http.server 8088 --directory explainer/threejs_launch
# Open http://localhost:8088/index.html

# 2. Validate exact GLSL math against explainer/hewn_ray.py (< 0.5 px gate)
python3 explainer/threejs_launch/validate_port.py

# 3. Synthesize & master -14 LUFS broadcast audio tracks (16:9 + 9:16)
python3 explainer/threejs_launch/build_audio.py

# 4. Render look-dev keyframe contact sheets + 1920x1080 thumbnails
python3 explainer/threejs_launch/render_keyframes.py

# 5. Render final Full HD videos (4 parallel Chromium WebGL2 workers)
python3 explainer/threejs_launch/render_video.py --mode 16x9 --width 1920 --height 1080 --fps 24 --spp 4 --workers 4
python3 explainer/threejs_launch/render_video.py --mode 9x16 --width 1080 --height 1920 --fps 24 --spp 4 --workers 4
```

*(For 4K mastering on a workstation with a hardware GPU, pass `--width 3840 --height 2160 --fps 30 --spp 8`.)*

---

## 3. Publish-Ready YouTube / Shorts Packaging

### Title A/B Variants
1. `20 Million Triangles… or 1 Smooth Tube? (Free Blender Add-on)` *(Primary)*
2. `This 3D Stone Pillar Is Lying to You (Free Blender Add-on)` *(Curiosity gap)*
3. `Why Fake 3D Always Gets Caught at the Edge (Blender 5 Fix)` *(Search)*

### Video Description & Chapters
```text
Hewn is a free, open-source (GPL-3.0) Blender 5.0+ add-on that carves real curved silhouettes, sharp 90° corners, and grounded floor contact directly inside your shader — using the PBR height maps you already own.

Download Hewn (Free · GPL-3.0 · 118 KB):
https://github.com/alanmsyarif/blender-hewn

Chapters:
0:00 20 million triangles… or 1 smooth tube?
0:05 Why fake 3D fails at the edge
0:10 The real geometry cost (2,523× heavier)
0:15 How Hewn actually works (cross-section cutaway)
0:33 Side-by-side in Blender 5.3 Cycles (8,316 vs 20,979,708 tris)
0:39 Sinking objects & blending grit on a 2-triangle floor
0:49 Sharp 90° corners (12 tris) & any PBR texture
0:55 Honest limits (inward only, no rigged meshes yet)
0:59 3-click workflow in Blender 5.0+ (EEVEE & Cycles)
1:06 Download free (GPL-3.0)

Honest technical notes:
- Carves inward from the base mesh only (cannot protrude outward past the hull).
- Static meshes for now (Edit/Sculpt auto-refreshes; rigged/skinned deformation not supported yet).
- Works in Blender 5.0+ EEVEE and Cycles (Cycles caps raymarch steps at 64 on Blender 5.3 / 32 on 5.0–5.2). Tested on Windows.
- 3D explainer sequences rendered via an exact WebGL2/Three.js mathematical port of Hewn (verified to 0.0115 px against Hewn's Cycles reference raymarcher); side-by-side proof frames are real Blender 5.3 Cycles renders.

CC0 PBR textures via Poly Haven:
rustic_stone_wall_02, ganges_river_pebbles, rock_boulder_dry, bark_brown_02, red_brick_03, studio_small_09.
```
