# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Static HTML, CSS, and vanilla JavaScript served directly from `docs/` on GitHub Pages with no build step or framework dependencies.

## Users

1. **Blender 5 environment and 3D artists** working in EEVEE and Cycles who want stone, pebble, brick, and terrain materials with broken silhouettes and grounded object contact without multi-million-triangle displacement meshes.
2. **Technical artists and shader developers** evaluating parallax occlusion accuracy against true displacement, inspecting Blender 5 node-group inputs, mesh attribute bakes, Contact/Blend internals, and headless verification scripts.

## Product Purpose

**Hewn** (v0.4.9, GPL-3.0, by Alan Syarif / Amsy3D) turns an existing PBR texture set into a silhouette parallax occlusion material for Blender 5.0+ (EEVEE and Cycles) in one click. The GitHub Pages site serves both as a detailed landing page demonstrating real rendered proof and as full browsable HTML documentation (`index.html`, `guide.html`, `reference.html`), while keeping the companion academic paper (`paper.html`) intact.

Success means a visitor can verify the silhouette and contact results visually in seconds, download `Hewn-v0.4.9.zip`, and complete installation, material generation, node tweaking, Contact / Blend setup, and troubleshooting directly on the site without hunting through raw GitHub Markdown files.

## Positioning

Unlike plain parallax shaders (which keep smooth mesh outlines and flat straight seams around resting objects) and unlike true displacement (which requires millions of triangles), Hewn curves view rays along baked surface curvature and sharp-edge neighbour slabs so silhouettes break stone by stone, and bakes an automatic Object Map so touching objects sink into the relief with zero added geometry. Every metric on the site is measured against a dense truly displaced mesh under the same camera and light using public scripts in the repository.

## Operating Context

- Used inside Blender 5.0+ (developed on 5.3, Windows; macOS/Linux untested), Shader Editor sidebar (`Hewn` tab) and 3D Viewport / F12 renders in EEVEE and Cycles.
- Visitors typically view the site on desktop alongside Blender (or inspect visual comparisons on mobile), scanning comparison crops, Blender panel settings, node inputs, limits, and troubleshooting fixes.
- Existing Markdown docs (`docs/user-guide.md`, `docs/development.md`, `readme.md`) and `docs/paper.html` remain in the repo; `docs/index.html` preserves legacy `#hero-setup`, `#contact`, `#contact-blend`, `#research` redirect behaviour or clean navigation.

## Capabilities and Constraints

- **Current release:** `v0.4.9` (`Hewn-v0.4.9.zip`, `0.118 MB`, zero external Python dependencies).
- **Core features:** 1-click Generate from wired or sibling PBR maps (Poly Haven, ambientCG, common names; 8/16-bit/float heights; OpenGL/DirectX normals; derived missing normal/AO/height, never invents roughness); silhouette breaking on curved meshes (spheres, cylinders, organic forms) and convex sharp edges (> 30°, up to 4 sharp neighbours per face, interior edge march and Cycles fixes in 0.4.6); per-pixel adaptive `Step Texels` in EEVEE; self-shadows toward a driven Light; optional `Relief Shadows`; `Floor Cut`; `Wall Fix`; automatic Object Map `Contact` with `Settle objects`, `Auto update`, mutual Hewn-on-Hewn contact, 3+ overlapping Hewn surfaces, and per-floor `Blend into floor` (loose-floor sediment/grains with `Blend Height` 10–55 mm auto-scaled / 0–1 m range, `Coverage` 0.50, `Slope Min` 0.35, `< 1 ms` live sliders, 16-bit Floor Surface Maps on curved/seamed floors, `Floor Cut` gating, plus experimental `Smooth` mode).
- **Known limits (must be stated honestly):** Relief carves inward only (never extends past mesh); Cycles caps at 64 steps on 5.3 / 32 on older 5.x (32 for sharp edges and object map); no modifier/armature deformation; single-sided back faces discarded; Mapping scale and Z rotation supported (3D X/Y rotation not); UV square clipped, not inner island borders; `Wall Fix` not clean on every scanned set; Cycles contact needs ground or dark world beneath the floor; macOS/Linux untested.
- **Hard constraints:** Zero fabricated benchmarks, testimonials, or features; preserve exact Blender UI labels (`Generate Hewn Material`, `Seamless (tile)`, `Invert relief`, `Normal Map`, `Relief Shadows`, `Settle objects`, `Auto update`, `Blend into floor`, `Smooth`, `Blend Height`, `Coverage`, `Slope Min`, `Contact`, `Remove`); keep `docs/paper.html` intact.

## Brand Commitments

- **Name & voice:** **Hewn** (formerly Silhouette POM through 0.3.1) by Alan Syarif (Amsy3D). British English (`colour`, `metre`, `licence`, `recognised`), direct, dry, concrete, zero marketing hype.
- **Assets on hand:** Self-hosted Libertinus Serif & Sans `.woff2` fonts in `docs/fonts/`; 50+ real Blender renders, before/after comparison crops, Blender UI screenshots, and research plots in `docs/img/`.

## Evidence on Hand

- Interactive teaser renders: `docs/img/page_hero_spom.jpg`, `docs/img/page_hero_plain.jpg`, `docs/img/page_hero_displacement.jpg` (2 triangles vs 1,685,268 triangles; 98.7% IoU / 0.19 px edge error vs 69.6% / 5.93 px).
- High-res @2x comparisons: `fig_limb.jpg`, `fig_engines.jpg`, `fig_polygons.jpg` (8,316 vs 20,979,708 triangles; 2.9 px vs 43.0 px rim error), `fig_contact.jpg` (1.6 px vs 8.9 px barrel base line; 0 triangles added, +16% EEVEE frame time), `fig_contact_blend.jpg`, `fig_contact_blend_materials.jpg`, `fig_wallfix.jpg`, `readme_contact.gif`, `dev_contact_blend_diagnostics.jpg`.
- Step-by-step Blender UI captures: `guide_nodes_before.png`, `guide_workspace_before.jpg`, `guide_panel.png`, `guide_workspace_after.jpg`, `guide_nodes_after.png`, `guide_before_after.jpg`, `guide_group_inputs.png`.
- Ground-truth research plots (`6,274` rays across `72` rocks in Poly Haven `Rocks Ground 05` & `06`): `research_contact_outlines.jpg`, `research_contact_edge.jpg`, `research_contact_closeups.jpg`, `research_contact_profile.png`, `research_contact_misreg.jpg`, `research_contact_falsefade.png`, `research_contact_bollards.jpg`.
- **Absences (do not fabricate):** No macOS/Linux test data, no interactive 1-sample viewport FPS benchmark, no user testimonials, no paid tier.

## Product Principles

1. **Proof before prose:** Real side-by-side renders against true displacement carry the page; every numeric claim traces to a repo script.
2. **Honesty about limits:** Caveats, engine caps, and unfinished areas (`Wall Fix`, `Smooth` blend, Cycles ground plane) sit visibly alongside capabilities.
3. **One click to install, zero hunting to troubleshoot:** Artists should move from download to working material, Contact/Blend settings, and error recovery without leaving the site.
4. **Match Blender's actual UI:** Every panel label, slider range, and node socket name matches `__init__.py` and `module_pom.py` verbatim.
5. **Fast, self-contained, zero-build:** Pure static HTML/CSS/JS with local assets, keyboard-accessible interactive controls, and crisp legibility on desktop and mobile.
