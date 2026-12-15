# Scene breakdown

One idea: **plain parallax only paints relief inside the mesh, so the outline stays smooth. Hewn lets the surface bend away under the view ray, so rays near the edge come back out through the top and the outline breaks stone by stone.** Contact is the same idea where an object meets the floor. Anything that does not serve this idea is cut.

Target length about 3:50, delivered at 3840×2160, 30 fps. The voiceover is a draft: British English, dry, no hype. It is recorded with ElevenLabs once the animatic locks (see [Sound](#sound)).

**On-screen numbers rule.** A number appears on screen only if it was measured on the shot it sits on, by a script in this repo. The readme's figures (43.0 / 2.9 px, 20,979,708 triangles) belong to the readme's 8K hero render. They are shown only over that image, or replaced by `explainer/stills/hero_metrics.json` when the shot is ours.

Status key: **ready** (source exists and is verified) · **in progress** (being built now) · **to build** (not started) · **needs you** (needs a decision or your machine).

---

### 1. Cold open: 0:00–0:12

- **Picture:** a slow 15° orbit around the stone post on the beach, in late sun. It ends with the outline against the sky, broken stone by stone. No titles.
- **VO:** "Every stone on the edge of this post is cut out of the sky. The post has eight thousand triangles."
- **Source:** the triptych scene `explainer/scene_post.py`, Hewn version, as an orbit animation. **in progress** (stills first; the orbit comes after the stills are approved).
- **Why:** the payoff comes first, so the viewer has a reason to stay for the explanation.

### 2. The problem: 0:12–0:40

- **Picture:** locked camera, plain parallax. Push in to the outline: the inside looks deep, but the edge is a smooth line. Wipe to true displacement: the edge breaks. Then the triangle counts appear side by side.
- **VO:** "Parallax mapping fakes depth inside the surface, but the edge gives it away: the outline is still the smooth mesh. Real displacement fixes the edge, at twenty million triangles."
- **Source:** triptych stills plus `hero_metrics.json` (outline px, triangles). **in progress**

### 3. How parallax works: 0:40–1:10

- **Picture (2D):** a slice through the post at eye height. It shows the circle with its real carved relief, the camera, and a fan of that pixel row's rays. Plain parallax: each ray walks down until it meets stone, and every ray finds the floor sooner or later. The whole row is opaque, so the outline stays smooth.
- **VO:** "For each pixel, parallax walks the view ray down into the height map until it hits stone. Near the edge it always finds some, so the edge never moves."
- **Source:** diagram 1, drawn by `hewn_ray.py` on the processed `rustic_stone_wall_02` height. **in progress**

### 4. The turn: 1:10–1:50 (the core of the video)

- **Picture (2D):** one ray at the limb. Morph from the world slice to the surface's own frame: the circle unrolls into a straight line, and the straight ray curves into `d(t) = c·t − ½·q·t²`. The ray rises back out through the top before it reaches full depth, and the pixel turns transparent. The linear step dots and secant refinement dots are the port's own samples.
- **VO:** "In the world the ray is straight; it is the surface that curves away beneath it. Seen from the surface, the ray bends. Close to the edge it climbs back out before it touches anything, so that pixel shows the sky."
- **Source:** diagram 2, the hero morph. **in progress**
- **Check:** the outline crossing in the diagram matches `check_port.py`'s Cycles render of the same row to within 0.05 px.

### 5. The outline emerges: 1:50–2:10

- **Picture:** sweep pixel by pixel across the row, plotting plain against Hewn coverage, then match-cut to the same row in the Cycles render. Then the whole image builds up row by row, with the 2D slice line registered on the 3D frame through `hero_post_camera.json`.
- **VO:** "Do that for every pixel, and the edge follows the stones."
- **Source:** diagram 3, plus the check render. **in progress**. The 2D-to-3D registration is **to build** once the hero camera JSON exists.

### 6. Proof: 2:10–2:35

- **Picture:** locked triptych of plain, Hewn and displacement, with a slow wipe between Hewn and displacement. Then a difference heatmap of each against displacement, each with its measured outline error.
- **VO:** "Same camera, same light, same height map. Against real displacement, the outline lands within a few pixels."
- **Source:** triptych plus metrics. **in progress**

### 7. VFX breakdown: 2:35–2:55

- **Picture:** classic layer peel on the hero frame, locked camera: wireframe (the base mesh, triangle count ticking) → the height map projected on it → Hewn relief with no lighting → lighting → final grade. Then the same peel for true displacement: the wireframe goes solid white with 20 M triangles.
- **VO:** none, or one line: "Nothing was added to the mesh."
- **Source:** the triptych scene, extended with per-layer render variants (wireframe via Freestyle or a wire shader, height emission, clay pass). **to build** after the stills are approved.

### 8. Contact: 2:55–3:20

- **Picture:** a wine barrel on cobbles. Contact off: the barrel ends on a straight line above the stones. Contact on: it sinks in between them. Displacement for reference. Then a short 2D slice of the same idea: the object map, and the ray meeting the object before the stone.
- **VO:** "The same trick works where objects meet the ground. Hewn bakes what sits inside the relief into a small map, and the stones close around it. No extra geometry."
- **Source:** `wine_barrel_01` and `cobblestone_floor_08` are downloaded. **to build**: a scene script like `scene_post.py`, and the readme's 1.6 px vs 8.9 px base-line metric re-measured on our shot. The 2D slice needs the object-map march, which `hewn_ray.py` doesn't port yet. **to build**.

### 9. Limits: 3:20–3:35

- **Picture:** four quiet cards over a dimmed hero frame: relief carves inward only · Cycles caps the steps at 64 · no modifier or armature deformation · tested on Windows only.
- **VO:** "It has limits." Then each line read plainly.
- **Source:** `PRODUCT.md`, Known limits. **ready**

### 10. Getting it: 3:35–3:50

- **Picture:** real Blender UI: select the colour Image Texture node, `Hewn` tab, `Generate Hewn Material`, and the relief appears. Clean capture at 4K with UI scale 1.5 and smoothed cursor moves. End card: Gumroad link (tracked) and GitHub.
- **VO:** "Hewn is free. The link is below. One click on the texture you already have."
- **End card:** "Free on Gumroad" (primary, tracked link) · GitHub (source and the scripts that measured every number in this video) · Blender 5.0+, EEVEE and Cycles.
- **Why Gumroad first:** it's the same free add-on, and a Gumroad download leaves you a way to reach the people who got it. The end card only says "Free". Any update emails get promised only if you actually send them.
- **Source:** **needs you**. The UI capture needs Blender with a window. The cloud machine has no display, so record it on your machine. A 20-second capture script and settings checklist can come with the animatic.

---

## Sound

- **Voiceover:** ElevenLabs. Best for trust: an instant clone of your own voice, from 1–2 minutes of clean speech. Otherwise a calm British library voice. Generate per scene, so retiming one scene doesn't re-render the rest. Use the same voice and settings for every take.
- **Sound design (ElevenLabs sound effects):**
  - A soft stone tick on each linear march step in scenes 3–4, pitched by depth, with a lighter tick on each secant refinement.
  - A low airy swell for the unroll morph.
  - Gravel crunch for the barrel settling in scene 8.
  - Wind and distant surf room tone under the beach shots (Mondello HDRI).
- **Music:** a sparse bed that ducks under the VO.
- **Mix:** −14 LUFS integrated, −1 dBTP.

## Order of work

1. Approve the triptych stills and diagram stills: the shots in progress now.
2. Animatic: all scenes as stills or rough motion, with temporary ElevenLabs VO, to lock timing.
3. Final renders: the orbit, the breakdown layers and the Contact scene, then the final VO and sound.
4. Test the cut on 3–5 Blender users who haven't seen Hewn, then fix and publish.
