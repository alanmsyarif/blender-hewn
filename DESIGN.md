---
name: Hewn Documentation Site
description: Calibrated dark-viewport specimen plates stepping onto quarry-limestone documentation for Blender 5 parallax relief.
colors:
  basalt-ground: "#151618"
  basalt-elevated: "#1D1F23"
  basalt-surface: "#272A30"
  basalt-rule: "#343840"
  chalk-ink: "#F2F3F5"
  slate-muted: "#B8BCC4"
  limestone-ground: "#F1F2F4"
  limestone-sunk: "#E5E7EC"
  mount-white: "#FFFFFF"
  soot-ink: "#151618"
  graphite-muted: "#464950"
  limestone-rule: "#CBCFD6"
  iron-oxide: "#A83E1A"
  iron-oxide-deep: "#8E3212"
  iron-oxide-bright: "#EA855D"
  iron-oxide-tint: "#F5EAE5"
typography:
  display:
    fontFamily: "\"Bricolage Grotesque\", system-ui, sans-serif"
    fontSize: "3.15rem"
    fontWeight: 700
    lineHeight: 1.03
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "\"Bricolage Grotesque\", system-ui, sans-serif"
    fontSize: "2.15rem"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.02em"
  title:
    fontFamily: "\"Bricolage Grotesque\", system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 700
    lineHeight: 1.25
    letterSpacing: "0em"
  body:
    fontFamily: "\"Source Sans 3\", system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.6
    letterSpacing: "0em"
  mono:
    fontFamily: "\"JetBrains Mono\", ui-monospace, Consolas, monospace"
    fontSize: "0.9rem"
    fontWeight: 400
    lineHeight: 1.45
    letterSpacing: "0em"
rounded:
  none: "0px"
  pill-knob: "50%"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  lg: "24px"
  xl: "40px"
  band: "84px"
components:
  button-primary:
    backgroundColor: "{colors.iron-oxide}"
    textColor: "{colors.mount-white}"
    rounded: "{rounded.none}"
    padding: "10px 20px"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.iron-oxide-deep}"
    textColor: "{colors.mount-white}"
  button-ghost-dark:
    backgroundColor: "transparent"
    textColor: "{colors.chalk-ink}"
    rounded: "{rounded.none}"
    padding: "10px 20px"
    height: "44px"
  button-outline:
    backgroundColor: "transparent"
    textColor: "{colors.soot-ink}"
    rounded: "{rounded.none}"
    padding: "10px 20px"
    height: "44px"
  topbar:
    backgroundColor: "{colors.basalt-ground}"
    textColor: "{colors.chalk-ink}"
    height: "64px"
  figure-mount:
    backgroundColor: "{colors.mount-white}"
    rounded: "{rounded.none}"
    padding: "14px"
  code-box:
    backgroundColor: "{colors.basalt-ground}"
    textColor: "{colors.chalk-ink}"
    rounded: "{rounded.none}"
    padding: "16px 18px"
---

# Design System: Hewn Documentation Site

## Overview

**Creative North Star: "Stone Archive"**

Hewn's GitHub Pages site (`docs/index.html`, `docs/guide.html`, `docs/reference.html`, `docs/404.html`, styled via `docs/assets/site.css`) pairs calibrated dark-viewport specimen plates with calm, structured quarry-limestone workshop manuals. Real Blender 5 AgX stone renders sit inside neutral basalt-slate frames (`#151618`) so sunlit sand, pebbles, and shadows read at true exposure without glare or color cast; long-form setup steps, live node-input tables, and troubleshooting references step down onto bright neutral-cool limestone (`#F1F2F4`) for sustained reading alongside Blender.

The visual system explicitly rejects two category ruts: neon-accented dark SaaS dev-tool pages (gradient text, glow halos, identical 3-up icon feature cards) and sparse single-column academic stubs. The companion paper (`docs/paper.html`) retains its own Libertinus/ACM typesetting intact as a standalone archival document.

**Key Characteristics:**
- Neutral dark-slate specimen stages framing real side-by-side displacement renders at edge-to-edge scale.
- Square-cut architectural geometry (0 px radii everywhere except the circular comparison slider grip knob).
- Rigid, immovable ruled tables with tabular numerals so Plain POM, Hewn, and True Displacement scan in one gaze.
- One disciplined iron-oxide accent (`#A83E1A` on light, `#EA855D` on dark) reserved for actions, active navigation rules, and Hewn's measured column.

## Colors

A dual-register neutral stone palette anchored by basalt slate and quarry limestone, punctuated strictly by iron oxide.

### Primary
- **Iron Oxide** (`#A83E1A`): Primary download action fill on light and dark surfaces, light-mode inline link ink, active sidebar border, and Hewn's highlighted column in benchmark tables (≥ 5.8:1 contrast with white button labels and light limestone grounds).
- **Iron Oxide Deep** (`#8E3212`): Hover and focus-visible fill for primary buttons and light-mode link hover.
- **Iron Oxide Bright** (`#EA855D`): Dark-surface inline links, active topbar bottom registration rule, active specimen tab border, and dark-panel winning metric readouts (≥ 6.7:1 on `#151618`).
- **Iron Oxide Tint** (`#F5EAE5`): Subtle fill for warning callout notes on limestone pages.

### Neutral
- **Basalt Ground** (`#151618`): Sticky topbar, hero showcase stage, specimen inspector frame, code blocks, documentation mastheads, and global footer.
- **Basalt Elevated** (`#1D1F23`): Specimen tab strip, code-block header bar, and interactive comparison backdrop shell.
- **Basalt Surface** (`#272A30`): Checked baseline toggle chips, dark-surface inline code chips, and dark hover states.
- **Basalt Rule** (`#343840`): 1 px structural borders across all dark slate surfaces.
- **Chalk Ink** (`#F2F3F5`): Primary display, heading, and body ink on dark surfaces.
- **Slate Muted** (`#B8BCC4`): Secondary prose, inactive navigation links, and metadata labels on dark surfaces.
- **Limestone Ground** (`#F1F2F4`): Default documentation and landing-page reading background (zero warm-cream bias).
- **Limestone Sunk** (`#E5E7EC`): Alternating landing bands (method comparison, documentation index) and light-mode inline code fill.
- **Mount White** (`#FFFFFF`): Pure neutral mat inside figure frames, callout notes, choice guides, and active sidebar items.
- **Soot Ink** (`#151618`): Primary headings, body copy, and strong 2 px table top/bottom rules on light surfaces.
- **Graphite Muted** (`#464950`): Supporting prose, figure captions, and secondary descriptions on light surfaces.
- **Limestone Rule** (`#CBCFD6`): 1 px dividers between sections, table rows, and list items.

### Named Rules
**The Calibrated Viewport Rule.** Rendered Blender proof always sits on neutral basalt slate (`#151618`) or clean white mats (`#FFFFFF`) with zero tinted backdrops or overlays, so colour and shadow comparisons against true displacement remain visually truthful.

**The Single Accent Rule.** Iron oxide (`#A83E1A` / `#EA855D`) marks primary actions, active registration lines, and Hewn's benchmark column—never decorative badges, eyebrows, or background washes.

## Typography

**Display Font:** `Bricolage Grotesque` (self-hosted variable WOFF2 in `docs/fonts/`, weights 600–800) — chiseled, ink-trapped humanist grotesque giving headings a physical, stonework-inspired silhouette without relying on serif tropes.
**Body Font:** `Source Sans 3` (self-hosted variable WOFF2, regular and italic 400–700) — open, crisp humanist sans engineered for long technical documentation and UI parameter tables.
**Code & Data Font:** `JetBrains Mono` (self-hosted variable WOFF2, 400 & 600) — reserved strictly for file names, Blender node sockets, mesh attributes, CLI commands, BibTeX, and tabular numerical cells (`font-variant-numeric: tabular-nums`), never prose or headings.

### Hierarchy
- **Display** (`Bricolage Grotesque`, 700, `clamp(2.25rem, 3.8vw, 3.35rem)`, line-height `1.03`, tracking `-0.025em`): Landing page `<h1>` hero thesis.
- **Page Masthead** (`Bricolage Grotesque`, 700, `clamp(2rem, 3.6vw, 2.85rem)`, line-height `1.08`, tracking `-0.025em`): Documentation page `<h1>` headers (`guide.html`, `reference.html`).
- **Section Heading** (`Bricolage Grotesque`, 700, `clamp(1.75rem, 2.8vw, 2.35rem)` landing / `clamp(1.5rem, 2.3vw, 1.875rem)` docs, line-height `1.1–1.18`, tracking `-0.02em`): Major sections with generous top separation (`2.75rem+`) and tight bottom gap (`0.95rem`).
- **Subsection Title** (`Bricolage Grotesque`, 700, `1.125rem–1.25rem`, line-height `1.25`): Specimen titles, workflow steps, and documentation `<h3>` subheadings.
- **Body** (`Source Sans 3`, 400, `1.0625rem` / `17px`, line-height `1.6`, max measure `68ch`): Calm documentation prose and explanations.
- **Code & Metrics** (`JetBrains Mono`, 400/600, `0.8125rem–0.9rem`, `tabular-nums`): Measurements (`px`, `mm`, `ms`, triangle counts), Blender sockets, and commands.

## Layout

- **Outer container:** `min(100% - 2.5rem, 82rem)` (`1312px` max) on desktop, tightening to `100% - 1.75rem` below `760px`.
- **Hero grid:** Asymmetric two-zone split (`minmax(22rem, 28rem) minmax(0, 1fr)`) inside a 1 px dark slate bezel (`90rem` max), stacking cleanly below `1080px`.
- **Documentation shell (`guide.html`, `reference.html`):** Sticky `16.5rem` left table-of-contents rail beside a calm `50rem` (`68ch` prose) reading column (`3.5rem` gap); collapses into an explicit `On this page` disclosure button below `1080px`.
- **Band pacing:** Full-bleed vertical bands (`clamp(3.25rem, 6vw, 5.25rem)` vertical padding) alternating `--alabaster` (`#F1F2F4`) and `--alabaster-sunk` (`#E5E7EC`) separated by crisp 1 px `--rule` lines.

## Elevation & Depth

Flat architectural layering built on surface contrast and 1 px structural rules rather than drop shadows.

- **Shadow Vocabulary:**
  - `divider-knob`: `0 2px 10px rgba(0, 0, 0, 0.45)` — the single shadow in the system, applied strictly to the floating circular drag handle over photographic stone renders so it separates cleanly across bright sunlit sand and dark shadow pockets.
- Every other elevation step uses hairline borders (`1px solid var(--rule)` or `1px solid var(--slate-rule)`) and surface tonal shifts (`#F1F2F4` → `#FFFFFF`, `#151618` → `#1D1F23` → `#272A30`).

## Shapes

- **Square architectural cuts (`0px` radius):** Buttons, figure mounts, code boxes, tables, note callouts, search inputs, and specimen frames all use sharp 90° corners matching chiseled stone blocks and technical specification sheets.
- **Single circular affordance (`50%` radius):** Reserved exclusively for the `37.6px` comparison slider drag knob (`‹ ›`) and native radio buttons so interactive drag/toggle cues stand out immediately against the rectilinear grid.
- **Ruled booktabs tables:** `2px solid #151618` outer top/bottom rules, `1.5px` header underline, `1px solid #CBCFD6` internal row hairlines, zero vertical cell borders.

## Components

- **Primary Button (`.btn-primary`):** Solid iron-oxide action (`#A83E1A`, hover `#8E3212`), `#FFFFFF` bold text, `44px` minimum height, `0px` radius, `0.65rem 1.25rem` padding, crisp 2 px focus-visible ring.
- **Dark Ghost & Light Outline Buttons (`.btn-ghost-dark`, `.btn-outline`):** `1.5px` bordered secondary actions (`#545963` on dark, `#151618` on light), `44px` min-height, filling cleanly on hover/focus without scale shifts.
- **Sticky Topbar (`.topbar`):** `64px` calibrated basalt bar with uppercase `HEWN` wordmark, monospaced version tag, muted-slate links turning chalk-white with a 2 px iron-oxide underline on `aria-current="page"`, and mobile Menu toggle below `760px`.
- **Interactive Comparison Plate (`.compare` + `.plate-controls`):** Signature component pairing a full-bleed before/after render (`clip-path: inset(...)`), z-ordered `z-index: 2` hairline divider + circular SVG drag knob, `z-index: 3` corner specimen tags (repositioned top-left / bottom-right on mobile), `z-index: 4` full-area keyboard-accessible `<input type="range">`, damped one-shot load sweep guarded by `prefers-reduced-motion: reduce`, and baseline radio switcher updating image, alt text, tags, and caption live.
- **Specimen Inspector (`.specimen-shell`):** Dark basalt tablist (`role="tablist"`) with keyboard arrow/Home/End navigation switching between 5 full-width measured Blender plates (triptychs stacked `1fr` vertically) paired with a ruled right-hand metric ledger.
- **Ruled Comparison & Reference Tables (`table.ruled`):** Wrapped in `.table-wrap` (`overflow-x: auto`), immovable column alignment, `tabular-nums`, and `.ours` iron-oxide column highlight.
- **Code Box with Copy (`.code-box`):** Dark basalt container with `#1D1F23` header bar, language/caption label, and accessible `Copy` button confirming `"Copied"` for 1.8 s.
- **Live Troubleshooting Filter (`.filter-bar`):** `42px` high square-cut search input filtering `#msg-table` rows instantaneously with an `aria-live="polite"` counter.

## Do's and Don'ts

### Do:
- **Do** frame all Blender render plates on `#151618` basalt slate or `#FFFFFF` mats with exact natural `width` and `height` attributes.
- **Do** underline every inline prose link at rest (`text-underline-offset: 0.18em`) and keep all standalone interactive controls at least `36–44px` tall.
- **Do** use `JetBrains Mono` strictly for file paths, Blender socket/attribute names, commands, and `tabular-nums` benchmark values.
- **Do** preserve exact Blender UI labels from `__init__.py` and state technical limits plainly beside features.
- **Do** keep `docs/paper.html` untouched as the companion Libertinus/ACM paper.

### Don't:
- **Don't** place small uppercase eyebrows or kickers above headings, or decorative section numbers (`01`, `02`) on non-sequential landing sections.
- **Don't** replace ruled tables or editorial index rows with identical 3-column icon-tile card grids or nested cards.
- **Don't** use warm cream/beige page grounds, neon glow halos, gradient text, glassmorphism blur, or one-sided border stripes on rounded boxes.
- **Don't** place two wide 3-panel triptych renders side-by-side in a 2-column grid; stack wide specimen triptychs full-width (`1fr`).
- **Don't** fabricate benchmarks, FPS figures, or platform claims not backed by scripts in the repository.
