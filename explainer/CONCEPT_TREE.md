# New concept: "The tree that gives itself away"

Replaces the stone-post storyboard. Shares nothing with the repo's docs imagery: no walls, brick, cobbles,
gravel, bollards/posts, beach, no three-up triptych, no triangle-count figures.

## 1. Raw material (what real people say, before anything was digested)

| Source | What it says | What we take from it |
|---|---|---|
| [Blender dev task #68477, "Parallax Occlusion Mapping"](https://developer.blender.org/T68477) | A native POM node needs *silhouette clipping* to fix flat edges: still a request, not a feature | The problem is real and unsolved in Blender itself |
| [Blender Artists, Super Parallax thread](https://blenderartists.org/t/super-parallax-0-3-release/1291691) | Users: the edges "still look flat and polygonal"; a plane's edges stay flat even with displacement-like parallax | The exact pain, in users' words: **the edge gives it away** |
| [Blender issue #100915](https://projects.blender.org/blender/blender/issues/100915), [#73564](https://projects.blender.org/blender/blender/issues/73564), [#63972](https://developer.blender.org/T63972) | Adaptive subdivision for real displacement: huge memory, crashes, long renders (one report: a scene wanting 87 GB) | The other way out hurts: **real geometry melts your machine** |
| [CRYENGINE Silhouette POM docs](https://cryengine.com/docs/static/engines/cryengine-3/categories/1114113/pages/1048726) | Game engines solved this ("affects the silhouette as a tessellated object would") | Credibility: a known pro technique, now free in Blender |

**The viewer's dilemma, in one line:** fake detail gets caught at the edge; real detail eats your computer.
**The promise:** the edge stays honest and the mesh stays light.

## 2. Packaging first

**Titles** (pick one; A/B the top two with YouTube Test & Compare)
1. **This Tree Is Lying to You** (Blender), curiosity: recommended
2. **Fake 3D Always Gets Caught Here**: names the place to look
3. **The Free Blender Add-on That Fixes Fake Edges**: search-friendly, for the description and the Short

**Thumbnails** (sketches; the style frames become the plates)
- **T1 "Look at the edge"** (recommended): close, backlit bark edge glowing against fog, filling the right
  two-thirds. A thin orange ring around a 1-inch stretch of edge. Text: "LOOK AT THE EDGE". Orange BLENDER
  pill, top-left.
- **T2 "Half tube"**: the trunk split down the middle. The left half is the edit-mode wireframe of the smooth
  tube; the right half is photoreal bark with a ridged edge. Text: "Same tube?" BLENDER pill.
- **T3 "Caught"**: wide misty forest; one trunk's outline is traced in orange and is perfectly smooth.
  Text: "One tree is fake."

## 3. The one image only Hewn can make

**A backlit tree trunk edge, in motion.** The low sun sits behind the trunk in morning fog, so the edge is a
bright rim against haze. The camera slides or orbits, and the edge keeps changing.
- With ordinary parallax, the rim stays a smooth, clean tube line while the bark *inside* moves: the giveaway.
- With Hewn, the ridges and cracks of the bark break the rim, exactly as real bark does.

Every scene below either sets that shot up or pays it off.

## 4. Story beat sheet (about 80 s, no visual held longer than 4 s)

| Time | Beat | Picture | Voice (draft) |
|---|---|---|---|
| 0:00 | **Hook** | Misty forest at dawn; slow push in on the backlit trunk | "This tree is lying to you." |
| 0:03 | | Camera starts to orbit; the rim of the trunk glows | "Don't look at the bark. Look at the *edge*." |
| 0:07 | **Caught** | Orbit continues (plain parallax): the bark slides, the edge stays a perfect tube line. Freeze, orange trace along the rim | "See it? Perfectly smooth. Real bark isn't." |
| 0:12 | **Stakes** | Quick cut: the same trunk as real geometry; a memory meter climbs, the render timer runs | "The real way? Millions of tiny polygons. Your computer will hate you." |
| 0:17 | | Back to the parallax trunk | "The cheap way? It's painted on, and paint can't change a shape." |
| 0:21 | **2D: the shadow puppet** | Style3 2D: the trunk becomes a shadow puppet on fog. Bark painted *inside* the puppet changes nothing about its outline | "Your eye reads the outline first. Like a shadow puppet: paint the puppet all you want, the shadow stays the same." |
| 0:29 | **Second hook** | Back to 3D: the same orbit with Hewn. The edge is ridged and cracked | "So what if the paint could *bend the outline*?" |
| 0:33 | | Edge close-up, rim breaking around the bark plates | "That's Hewn. Same smooth tube underneath..." |
| 0:36 | **Reveal** | Wireframe wipe over the trunk: it really is a smooth tube | "...but the edge now looks like real bark." |
| 0:40 | **2D: how** | Shadow puppet again: the outline grows ridges, as light paths now bend at the edge (no ray-limb diagram from the docs) | "Hewn works out, for every pixel at the edge, whether a line of sight really hits bark or slips past into the fog." |
| 0:48 | **Proof** | Wipe: Hewn ↔ real geometry, same camera | "Next to the real thing..." |
| 0:52 | | Measured outline difference on screen, in px (from metrics.json) | "...much closer to the real edge." Measured on the first style frames: ordinary 74 px off, Hewn 23 px off (3.3x closer, not yet "within a pixel"; see concept_tree/metrics.json). Do not claim a match until the edge is fixed. |
| 0:56 | **Honest limit** | Macro close-up where real geometry still wins (or a grazing angle) | "Push the camera right up against it and real geometry still wins. For everything else, this is free." |
| 1:02 | **Payoff** | Wide forest, several trunks, all Hewn, orbit | "A whole forest of honest edges, on a light mesh." |
| 1:08 | **How to get it** | Blender UI: one click on the panel (your screen recording) | "One button in Blender." |
| 1:13 | **CTA** | Card: "Free.", Gumroad link, GitHub | "It's free. Link below." |

## 5. Honest limits to show (pick one, from the stress tests)
- Extreme close-up: relief depth versus the camera distance
- Grazing angles: steps or swimming
- The other known limits in `docs/guide.html` (no modifier deformation, Mapping X/Y rotation)

## 6. Tests that decide it's right (other than you or me)
1. **Blind "which is real?" test**: about 20 Blender users (r/blender, a Blender Discord). Show 6 short
   orbit clips, a random mix of Hewn and real geometry. **Pass:** correct guesses near chance (40–60 %).
2. **One-sentence retell**: 3 people who don't do 3D watch the cut, then explain it in one sentence.
   **Pass:** 2 of 3 mention "the edge/outline".
3. **Thumbnail CTR**: YouTube Test & Compare across T1, T2 and T3.
4. **Short pilot (30–45 s, vertical)**: hook, caught, Hewn edge, "free". Read its retention graph: if most
   viewers drop before 0:07, the hook changes before the long version is made.
5. **Measured truth**: outline IoU and mean outline error against real geometry, same camera
   (`explainer/concept_tree/metrics.json`). The number shown on screen comes from there.

## 7. Production
- **Style frames:** `explainer/concept_tree/` (Cycles CPU, Poly Haven CC0 bark, forest floor and HDRI)
- **3D:** Blender Cycles; 2D: HyperFrames, in the style3 look; voice: your ElevenLabs clone
- **Music and sound:** the existing bed and effects carry over (`explainer/roughcut/audio/`)
