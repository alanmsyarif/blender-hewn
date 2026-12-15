# Scene breakdown

**Style: viral explainer, beginner friendly.** A hook in the first 3 seconds. An open loop by second 15 that the ending pays off. A visual change every 3–6 seconds (cut, zoom, push-in, caption pop). Big captions on screen for every key line (they also work muted). Short spoken lines. One idea, no equations or shader terms. Honest throughout: every claim is true and shown, nothing is clickbait.

**The idea:** the usual trick fakes depth on the face of a surface, but its edge stays smooth, and that gives it away. Hewn lets your line of sight slip past the stones at the edge, so the outline looks real. Same trick for objects standing on the ground.

**Length:** about 2:30 for the main video (3840×2160, 30 fps), plus a 45-second vertical Short (1080×1920) cut from the same shots.

**Words we use:** line of sight · how deep the stones go · the edge · the sky shows through · triangles = how heavy a model is · height map = a grey picture of how deep each spot is.

**Numbers:** few, big, rounded ("8 thousand", "21 million"), and only ones measured on our own new renders. Exact figures go in the description. No earlier renders from the repo are reused anywhere.

**Packaging (decided before production):**
- **Thumbnail:** the edges of two posts against the sky, side by side, one smooth and one stony, with big text "Which is fake?". Honest: one of them is the plain trick.
- **Title options:** "This stone wall is just a tube" · "Why fake 3D stone always looks fake (and the free fix)" · "21 million triangles vs 8 thousand: can you tell?"

Status key: **ready** · **in progress** · **to build** · **needs you**.

---

### 1. Hook: 0:00–0:05 (locked)

- **Picture:** three stone posts on a sunny beach, side by side. Caption pops: **"One of these is fake."** A 3-2-1 countdown ticks in the corner.
- **VO:** "One of these stone posts is fake. Can you spot it?"
- **Sound:** a short riser, a tick per count.
- **Source:** triptych render. **in progress**

### 2. Reveal: 0:05–0:15

- **Picture:** the triptych render. The middle post flashes to wireframe: a plain smooth tube. Caption: **"It's a tube. With a picture on it."** Then the weights slam in: **"8 thousand triangles"** under it, **"21 million"** under the real-geometry one.
- **VO:** "Trick question. The fake one is the middle one. It's a smooth tube with a picture on it, and it weighs almost nothing."
- **Open loop:** "By the end of this video you'll know exactly how it works, and you can use it for free."
- **Source:** triptych plus `hero_metrics.json`. **in progress**

### 3. The picture: 0:15–0:28

- **Picture:** the stone texture set slides in like photos dealt onto a table. The grey height map lifts into a 3D strip along one line. Caption: **"White = high. Black = deep."**
- **VO:** "Stone textures come with a grey picture called a height map. White is high, black is deep."
- **Source:** height-map graphic from the real `rustic_stone_wall_02` height. **in progress**

### 4. Busted: 0:28–0:45

- **Picture:** the usual trick (ordinary parallax) on the post. Looks deep from the front. A fast zoom to the edge, a freeze frame, and a red circle around the perfectly smooth line. Caption: **"The edge gives it away."** Then the same zoom on the real-geometry post: rough, stony edge.
- **VO:** "Blender's usual trick looks deep from the front. But zoom in on the edge. Perfectly smooth. Real stone doesn't look like that."
- **Sound:** zoom whoosh, a record-scratch-style stop on the freeze.
- **Source:** triptych crops. **in progress**

### 5. Why: 0:45–1:05

- **Picture (2D):** look down on a slice of the post, with lines of sight shooting in from the camera. With the usual trick, every line stops on stone, tap tap tap, all the way to the edge. Caption: **"Every line stops on stone."**
- **VO:** "Here's why. For each pixel, the trick follows your line of sight into the stone until it hits something. At the edge it always hits something. So the edge never changes."
- **Source:** world-slice diagram, ordinary parallax. **in progress**

### 6. The fix (aha): 1:05–1:30

- **Picture (2D):** the same slice. Near the edge, the lines skim past the stones and fly out the other side, whoosh, and those pixels light up as sky. Caption: **"Hewn lets it slip past."** A quick second angle: flatten the post into a strip, and the line of sight curves up and out of the stones.
- **VO:** "Hewn knows the post is round. Near the edge, your line of sight slips past the stones, and you see the sky between them. Exactly like real stone."
- **Source:** world-slice diagram (Hewn) plus the short flattened view. **in progress**. The diagram's edge is checked against the real render to within 0.05 px.

### 7. Pixel by pixel: 1:30–1:40

- **Picture:** one row of pixels at the edge filling in fast: a straight cut for the usual trick, a ragged stone edge for Hewn. Match-cut into the real render.
- **VO:** "Do that for every pixel, and the edge follows the stones."
- **Source:** pixel-row diagram plus the render. **in progress**. The 2D-to-3D line-up is **to build**.

### 8. Look again: 1:40–1:55 (pays off the hook)

- **Picture:** back to the three posts from the hook. Slow wipe between Hewn and real geometry. Caption: **"Now you know which one is the tube."**
- **VO:** "Now look again. Same light, same camera. One is 21 million triangles. One is a tube."
- **Source:** triptych. **in progress**

### 9. And it gets better: 1:55–2:12

- **Picture:** pattern break, new place. A wine barrel on cobbles. Without Contact it floats on a straight line. Caption: **"Floating?"** Toggle: it sinks in between the stones. Caption: **"Fixed."**
- **VO:** "And it gets better. Put a barrel on stones and it usually floats. Hewn sinks it in. Still no extra geometry."
- **Sound:** gravel crunch as it settles.
- **Source:** `wine_barrel_01` and `cobblestone_floor_08` are downloaded. **to build**

### 10. Good to know: 2:12–2:20

- **Picture:** three quick cards: stones go inward, not outward · no bending or rigged objects yet · tested on Windows.
- **VO:** "Quick heads-up before you try it." Then the cards, read fast.
- **Source:** `PRODUCT.md`, Known limits, in plain words. **ready**

### 11. Get it: 2:20–2:30

- **Picture:** real Blender: click the stone texture, open the `Hewn` tab, press `Generate Hewn Material`, and the stones pop out. End card: **"Free"** · Gumroad link (tracked) · GitHub.
- **VO:** "It's free. Link below. One click on the textures you already have."
- **Source:** **needs you**. Record the UI capture on your machine (the cloud machine has no display). A 20-second capture checklist comes with the animatic.

---

## The Short (45 s, vertical)

Hook (scene 1, cropped to one post's edge, "Real or fake?") → busted zoom (4) → the fix animation (6) → look again (8) → "Free, link in bio". Captions burned in, larger, centred in the safe area.

## Sound

- **Voiceover:** ElevenLabs. Best: an instant clone of your own voice. Otherwise an energetic but natural British voice, not shouty. One take per scene, with the same voice and settings throughout.
- **Sound effects (ElevenLabs):**
  - Taps as lines hit stone.
  - Whoosh as they slip past.
  - Zoom swishes and a freeze stop.
  - Riser and ticks on the hook.
  - Gravel crunch.
  - Wind and surf under the beach.
- **Music:** an upbeat, light bed with a drop on the reveal (scene 2) and on the aha (scene 6), ducked under the voice.
- **Mix:** −14 LUFS integrated, −1 dBTP.

## Assembly

The animatic and final cut are assembled in [HyperFrames](https://github.com/heygen-com/hyperframes) (HTML, CSS and JS rendered to deterministic MP4; needs Node 22.19+ and FFmpeg):
- One composition per scene, with kinetic captions as HTML.
- The Short is built from the same compositions at 1080×1920.

## Order of work

1. Approve the triptych stills and diagram stills (in progress).
2. Animatic with temporary ElevenLabs VO and captions, to lock pacing (check: no shot held longer than about 6 s without a change).
3. Final renders, VO and sound.
4. Show it to 3–5 beginners. They should spot the fake edge after watching, and say in one sentence why. Then publish.
