#!/usr/bin/env python3
"""Build Blender Hewn Storyboard v2 (Three.js Cinema Edition):
1. explainer/storyboard_v2/index.html        (repo-relative interactive storyboard deck)
2. Standalone self-contained HTML artifact    (base64-inlined plates + fonts, optional --artifact PATH)
3. Headless Chromium renders via Playwright   (storyboard_v2_sheet.jpg, short_9x16_sheet.jpg,
                                               thumbnails_stress_test.jpg, panels/b01..b14.jpg)
"""
import argparse
import base64
import io
import json
import os
import sys
from pathlib import Path
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
PLATES = OUT / "plates"
FONTS = REPO / "docs" / "fonts"


def img_uri(path: Path, max_w: int = 1100, quality: int = 84) -> str:
    im = Image.open(path).convert("RGB")
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def font_uri(name: str) -> str:
    data = (FONTS / name).read_bytes()
    return "data:font/woff2;base64," + base64.b64encode(data).decode("ascii")


def build_html(inline: bool = False) -> str:
    plate_names = [
        "basalt_column_hero.jpg",
        "basalt_column_plain.jpg",
        "basalt_pebble_boulder.jpg",
        "basalt_pebble_floating.jpg",
        "basalt_sharp_corner.jpg",
        "basalt_material_wave.jpg",
        "basalt_trio_stage.jpg",
        "blender_proof_hewn.jpg",
        "blender_proof_gt.jpg",
        "blender_contact_blend.jpg",
        "blender_contact_on.jpg",
    ]
    if inline:
        P = {n: img_uri(PLATES / n, max_w=960, quality=82) for n in plate_names}
        F = {
            "bric": font_uri("bricolage-grotesque-latin.woff2"),
            "mono": font_uri("jetbrains-mono-latin.woff2"),
            "sans": font_uri("source-sans-3-latin.woff2"),
        }
    else:
        P = {n: f"plates/{n}" for n in plate_names}
        F = {
            "bric": "../../docs/fonts/bricolage-grotesque-latin.woff2",
            "mono": "../../docs/fonts/jetbrains-mono-latin.woff2",
            "sans": "../../docs/fonts/source-sans-3-latin.woff2",
        }

    # --- Reusable SVG builders (viewBox 1600x900 for 16:9, 900x1600 for 9:16) ---

    def style3_cutaway_base(uid: str, zoom: bool = False) -> str:
        """Precision STYLE3 basalt ground + diagonal iron-oxide hatch pattern + beam glow filters."""
        return f"""
        <defs>
          <radialGradient id="bg_{uid}" cx="50%" cy="44%" r="76%">
            <stop offset="0%" stop-color="#1E222A"/>
            <stop offset="58%" stop-color="#16181D"/>
            <stop offset="100%" stop-color="#111317"/>
          </radialGradient>
          <pattern id="hatch_{uid}" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="14" height="14" fill="rgba(168,62,26,0.34)"/>
            <line x1="0" y1="0" x2="0" y2="14" stroke="#EA855D" stroke-opacity="0.62" stroke-width="2"/>
          </pattern>
          <linearGradient id="stone_{uid}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#766E62"/>
            <stop offset="48%" stop-color="#575148"/>
            <stop offset="100%" stop-color="#181A1F"/>
          </linearGradient>
          <linearGradient id="hmap_{uid}" gradientUnits="userSpaceOnUse" x1="380" y1="0" x2="1340" y2="0">
            <stop offset="0%" stop-color="#D8DCE2"/>
            <stop offset="10%" stop-color="#14161A"/>
            <stop offset="17%" stop-color="#1B1E24"/>
            <stop offset="31%" stop-color="#F5F7FA"/>
            <stop offset="48%" stop-color="#121418"/>
            <stop offset="56%" stop-color="#181B20"/>
            <stop offset="72%" stop-color="#F5F7FA"/>
            <stop offset="91%" stop-color="#14161A"/>
            <stop offset="100%" stop-color="#B8BCC4"/>
          </linearGradient>
          <filter id="glow_sky_{uid}" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="8" result="b"/>
            <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
          <filter id="glow_org_{uid}" x="-30%" y="-30%" width="160%" height="160%">
            <feGaussianBlur stdDeviation="7" result="b"/>
            <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
          </filter>
        </defs>
        <rect width="1600" height="900" fill="url(#bg_{uid})"/>
        """

    # Shared accurate curved smooth outer shell arc & carved inner stone profile (1600x900)
    ARC_OUTER = "M 140 760 Q 820 265 1540 430"
    STONE_PATH = (
        "M 140 820 L 245 735 L 330 685 L 395 690 L 455 768 L 520 742 L 585 595 "
        "L 680 538 L 760 555 L 820 658 L 892 645 L 950 470 L 1068 446 L 1165 480 "
        "L 1228 628 L 1300 605 L 1368 485 L 1460 495 L 1540 545 L 1540 900 L 140 900 Z"
    )
    HATCH_CRESCENT = (
        "M 140 760 Q 820 265 1540 430 L 1540 545 L 1460 495 L 1368 485 L 1300 605 "
        "L 1228 628 L 1165 480 L 1068 446 L 950 470 L 892 645 L 820 658 L 760 555 "
        "L 680 538 L 585 595 L 520 742 L 455 768 L 395 690 L 330 685 L 245 735 L 140 820 Z"
    )

    def b01_art() -> str:
        return f"""
        <img class="plate" src="{P['basalt_column_hero.jpg']}" alt="Backlit jagged volcanic stone column">
        <svg class="ov" viewBox="0 0 1600 900">
          <defs>
            <linearGradient id="scan1" gradientUnits="userSpaceOnUse" x1="80" y1="62" x2="1060" y2="62">
              <stop offset="0%" stop-color="#8FC6E8" stop-opacity="0"/>
              <stop offset="20%" stop-color="#8FC6E8" stop-opacity="0.95"/>
              <stop offset="68%" stop-color="#F2F3F5" stop-opacity="1"/>
              <stop offset="100%" stop-color="#8FC6E8" stop-opacity="0"/>
            </linearGradient>
          </defs>
          <rect x="80" y="54" width="980" height="16" fill="#8FC6E8" opacity="0.22" rx="8"/>
          <rect x="80" y="60" width="980" height="4" fill="url(#scan1)"/>
          <path d="M 1110 385 A 210 68 0 0 1 1390 420" fill="none" stroke="#B8BCC4" stroke-width="2" stroke-dasharray="6 8" opacity="0.65"/>
          <polygon points="1392,421 1375,410 1381,426" fill="#B8BCC4" opacity="0.75"/>
          <text x="1150" y="366" class="svg-mono" fill="#B8BCC4" font-size="22">10° orbit · 85mm f/2.8</text>
        </svg>"""

    def b02_art() -> str:
        import math
        cx_l, cx_r = 158, 906
        cx_m = (cx_l + cx_r) / 2
        rad = (cx_r - cx_l) / 2
        meridians = []
        for i in range(13):
            ang = -math.pi / 2 + math.pi * i / 12
            x = cx_m + rad * math.sin(ang)
            op = 0.28 + 0.52 * math.cos(ang) ** 0.7
            meridians.append(f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="472" stroke="#8FC6E8" stroke-opacity="{op:.2f}" stroke-width="1.8"/>')
        rings = [
            f'<path d="M {cx_l} {y} Q {cx_m} {y + 24} {cx_r} {y}" fill="none" stroke="#8FC6E8" stroke-opacity="0.48" stroke-width="1.6"/>'
            for y in range(44, 472, 62)
        ]
        return f"""
        <img class="plate" src="{P['basalt_column_hero.jpg']}" alt="Wireframe scanline reveal">
        <svg class="ov" viewBox="0 0 1600 900">
          <defs>
            <linearGradient id="masktop" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="#111317" stop-opacity="0.90"/>
              <stop offset="100%" stop-color="#151921" stop-opacity="0.80"/>
            </linearGradient>
            <linearGradient id="scan2" gradientUnits="userSpaceOnUse" x1="60" y1="471" x2="1080" y2="471">
              <stop offset="0%" stop-color="#8FC6E8" stop-opacity="0"/>
              <stop offset="12%" stop-color="#8FC6E8" stop-opacity="1"/>
              <stop offset="68%" stop-color="#FFFFFF" stop-opacity="1"/>
              <stop offset="100%" stop-color="#8FC6E8" stop-opacity="0"/>
            </linearGradient>
            <filter id="g2"><feGaussianBlur stdDeviation="10"/></filter>
          </defs>
          <rect x="0" y="0" width="1600" height="472" fill="url(#masktop)"/>
          <path d="M {cx_l} 0 L {cx_l} 472 Q {cx_m} 494 {cx_r} 472 L {cx_r} 0 Z" fill="rgba(143,198,232,0.06)"/>
          {''.join(meridians)}
          {''.join(rings)}
          <line x1="{cx_r}" y1="0" x2="{cx_r}" y2="472" stroke="#F2F3F5" stroke-width="2.6" opacity="0.92"/>
          <line x1="{cx_r}" y1="472" x2="{cx_r}" y2="620" stroke="#8FC6E8" stroke-width="2" stroke-dasharray="6 7" opacity="0.72"/>
          <rect x="60" y="458" width="1020" height="28" fill="#8FC6E8" opacity="0.34" filter="url(#g2)"/>
          <rect x="60" y="469" width="1020" height="5" fill="url(#scan2)"/>
          <circle cx="{cx_r}" cy="240" r="5" fill="#F2F3F5"/>
          <polyline points="{cx_r},240 995,205 1310,205" fill="none" stroke="#B8BCC4" stroke-width="1.8"/>
          <text x="1008" y="192" class="svg-mono" fill="#F2F3F5" font-size="24">smooth cylinder tube</text>
          <text x="1008" y="236" class="svg-mono" fill="#8FC6E8" font-size="21">scanline peel ↓</text>
        </svg>"""

    def b03_art() -> str:
        return f"""
        <img class="plate" src="{P['basalt_column_plain.jpg']}" alt="Ordinary parallax smooth edge failure">
        <svg class="ov" viewBox="0 0 1600 900">
          <defs>
            <filter id="g3" x="-40%" y="-10%" width="180%" height="120%"><feGaussianBlur stdDeviation="9"/></filter>
          </defs>
          <line x1="905" y1="0" x2="905" y2="900" stroke="#EA855D" stroke-width="14" opacity="0.38" filter="url(#g3)"/>
          <line x1="905" y1="0" x2="905" y2="900" stroke="#EA855D" stroke-width="4.5"/>
          <circle cx="905" cy="365" r="7" fill="#EA855D"/>
          <circle cx="905" cy="365" r="16" fill="none" stroke="#EA855D" stroke-width="2" opacity="0.7"/>
          <polyline points="921,365 1015,310 1355,310" fill="none" stroke="#EA855D" stroke-width="2.2"/>
          <text x="1025" y="296" class="svg-mono" fill="#EA855D" font-size="26" font-weight="600">dead smooth edge</text>
          <text x="1025" y="344" class="svg-mono" fill="#B8BCC4" font-size="21">interior moves · rim stays flat</text>
        </svg>"""

    def b04_art() -> str:
        return f"""
        <img class="plate" src="{P['basalt_column_hero.jpg']}" alt="Dense displaced geometry cost">
        <svg class="ov" viewBox="0 0 1600 900">
          <defs>
            <pattern id="densemesh" width="12" height="12" patternUnits="userSpaceOnUse">
              <path d="M 0 0 L 12 0 L 12 12 L 0 12 Z M 0 0 L 12 12 M 12 0 L 0 12" fill="none" stroke="#EA855D" stroke-width="1.05" stroke-opacity="0.72"/>
            </pattern>
            <linearGradient id="meshfade" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="white" stop-opacity="0.96"/>
              <stop offset="68%" stop-color="white" stop-opacity="0.85"/>
              <stop offset="100%" stop-color="white" stop-opacity="0.22"/>
            </linearGradient>
            <mask id="colmask">
              <path d="M 155 0 L 906 0 L 906 290 L 725 320 L 725 565 L 906 585 L 906 900 L 155 900 Z" fill="url(#meshfade)"/>
            </mask>
          </defs>
          <rect x="145" y="0" width="770" height="900" fill="url(#densemesh)" mask="url(#colmask)"/>
          <!-- Verified polygon explosion HUD (zero cross-asset GB guess!) -->
          <rect x="1020" y="76" width="522" height="236" rx="12" fill="rgba(16,18,22,0.90)" stroke="#343840" stroke-width="2"/>
          <text x="1054" y="122" class="svg-mono" fill="#B8BCC4" font-size="22">TRUE DISPLACEMENT COST</text>
          <text x="1054" y="182" class="svg-bric" fill="#EA855D" font-size="52">20M</text>
          <text x="1182" y="182" class="svg-bric" fill="#F2F3F5" font-size="36">triangles</text>
          <text x="1054" y="220" class="svg-mono" fill="#B8BCC4" font-size="21">20,979,708 vs 8,316 (2,523×)</text>
          <rect x="1054" y="246" width="454" height="22" rx="4" fill="#272A30"/>
          <rect x="1054" y="246" width="412" height="22" rx="4" fill="#EA855D"/>
          <text x="1054" y="294" class="svg-mono" fill="#EA855D" font-size="21">heavy RAM · viewport stall</text>
        </svg>"""

    def b05_art() -> str:
        # Ribbon path: P0=(380,412), P1=(860,220), P2=(1340,310)
        # x(t)=380+960t -> t=0.3125 -> x=680, y=318 (WHITE PEAK directly over stone peak x=680!)
        # t=0.495 -> x=855, y=290 (BLACK VALLEY directly over deep stone valley x=855!)
        # t=0.717 -> x=1068, y=282 (WHITE PEAK directly over stone peak x=1068!)
        # t=0.917 -> x=1260, y=300 (BLACK VALLEY directly over deep stone valley x=1260!)
        return f"""
        <svg class="ov" viewBox="0 0 1600 900">
          {style3_cutaway_base('b05')}
          <path d="{HATCH_CRESCENT}" fill="url(#hatch_b05)"/>
          <path d="{STONE_PATH}" fill="url(#stone_b05)"/>
          <path d="{STONE_PATH}" fill="none" stroke="#F2F3F5" stroke-width="2.4" stroke-opacity="0.92"/>
          <path d="{ARC_OUTER}" fill="none" stroke="#F2F3F5" stroke-width="2.6" stroke-opacity="0.92"/>
          <!-- Greyscale height-map ribbon SYNCED 1-to-1 with stone peaks & valleys below! -->
          <path d="M 380 412 Q 860 220 1340 310" fill="none" stroke="url(#hmap_b05)" stroke-width="34" stroke-linecap="round"/>
          <path d="M 380 412 Q 860 220 1340 310" fill="none" stroke="#F2F3F5" stroke-width="1.5" stroke-opacity="0.6"/>
          <!-- Inward radial carve arrows ONLY dropping from pitch-black valleys into deep carved valleys! -->
          <g stroke="#8FC6E8" stroke-width="3" fill="#8FC6E8">
            <line x1="482" y1="392" x2="482" y2="718"/>
            <polygon points="482,734 473,714 491,714"/>
            <line x1="856" y1="312" x2="856" y2="625"/>
            <polygon points="856,642 847,622 865,622"/>
            <line x1="1260" y1="322" x2="1260" y2="594"/>
            <polygon points="1260,610 1251,590 1269,590"/>
          </g>
          <!-- white = high anchored dead-center on bright WHITE peak (x=680, y=318)! -->
          <circle cx="680" cy="318" r="7" fill="#FFFFFF" stroke="#121417" stroke-width="2"/>
          <polyline points="680,318 625,186 245,186" fill="none" stroke="#F2F3F5" stroke-width="2.2"/>
          <text x="252" y="172" class="svg-mono" fill="#F2F3F5" font-size="28" font-weight="600">white = high</text>
          <!-- black = deep anchored dead-center on pitch-BLACK valley (x=856, y=290)! -->
          <circle cx="856" cy="290" r="7" fill="#8FC6E8" stroke="#FFFFFF" stroke-width="2"/>
          <polyline points="856,290 912,162 1218,162" fill="none" stroke="#8FC6E8" stroke-width="2.2"/>
          <text x="922" y="148" class="svg-mono" fill="#8FC6E8" font-size="28" font-weight="600">black = deep</text>
          <!-- smooth tube pulled cleanly into dark basalt void on upper-right! -->
          <circle cx="1430" cy="409" r="5.5" fill="#F2F3F5"/>
          <polyline points="1430,409 1400,252 1215,252" fill="none" stroke="#B8BCC4" stroke-width="2"/>
          <text x="1220" y="238" class="svg-mono" fill="#F2F3F5" font-size="24">smooth tube</text>
          <text x="955" y="726" class="svg-mono" fill="#D4D8E0" font-size="24">carved stone (top-down slice)</text>
        </svg>"""

    def b06_art() -> str:
        # Exact quadratic Bezier points on ARC_OUTER: P0=(140,760), P1=(820,265), P2=(1540,430)
        # Every straight chalk ray terminates TO 0.1 PX right ON the solid orange outer smooth skin!
        p0, p1, p2 = (140.0, 760.0), (820.0, 265.0), (1540.0, 430.0)
        ts = [0.56, 0.48, 0.41, 0.34, 0.27, 0.20, 0.13]
        rays = []
        cam_px = []
        for idx, t in enumerate(ts):
            mt = 1.0 - t
            xh = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
            yh = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
            # Normal tick perpendicular to curve tangent
            dx = 2 * mt * (p1[0] - p0[0]) + 2 * t * (p2[0] - p1[0])
            dy = 2 * mt * (p1[1] - p0[1]) + 2 * t * (p2[1] - p1[1])
            ln = (dx * dx + dy * dy) ** 0.5
            nx, ny = -dy / ln * 13, dx / ln * 13
            rays.append(f'<line x1="158" y1="{yh:.1f}" x2="{xh:.1f}" y2="{yh:.1f}" stroke="#F2F3F5" stroke-width="10" stroke-opacity="0.10"/>')
            rays.append(f'<line x1="158" y1="{yh:.1f}" x2="{xh:.1f}" y2="{yh:.1f}" stroke="#F2F3F5" stroke-width="2.5" stroke-opacity="0.94"/>')
            rays.append(f'<line x1="{xh - nx:.1f}" y1="{yh - ny:.1f}" x2="{xh + nx:.1f}" y2="{yh + ny:.1f}" stroke="#EA855D" stroke-width="3.4"/>')
            rays.append(f'<circle cx="{xh:.1f}" cy="{yh:.1f}" r="5.5" fill="#EA855D"/>')
            cam_px.append(f'<rect x="122" y="{yh - 11:.1f}" width="22" height="22" fill="#6E655A" stroke="#F2F3F5" stroke-width="1.6"/>')
        # Add 2 empty sky pixels above top ray so camera strip reads clearly
        for y_extra in (348, 378):
            cam_px.append(f'<rect x="122" y="{y_extra - 11}" width="22" height="22" fill="#1D222B" stroke="#B8BCC4" stroke-width="1.5"/>')
        return f"""
        <svg class="ov" viewBox="0 0 1600 900">
          {style3_cutaway_base('b06')}
          <path d="{HATCH_CRESCENT}" fill="url(#hatch_b06)"/>
          <path d="{STONE_PATH}" fill="url(#stone_b06)"/>
          <path d="{STONE_PATH}" fill="none" stroke="#F2F3F5" stroke-width="2" stroke-opacity="0.88"/>
          <!-- Solid orange smooth outer shell that stops every ray dead! -->
          <path d="{ARC_OUTER}" fill="none" stroke="#EA855D" stroke-width="4"/>
          {''.join(rays)}
          {''.join(cam_px)}
          <text x="90" y="315" class="svg-mono" fill="#F2F3F5" font-size="25">camera</text>
          <text x="275" y="385" class="svg-mono" fill="#F2F3F5" font-size="24">line of sight →</text>
          <!-- Callout pointing to painted empty air pocket -->
          <circle cx="1150" cy="415" r="6" fill="#F2F3F5"/>
          <polyline points="1150,415 1205,275 1525,275" fill="none" stroke="#EA855D" stroke-width="2.2"/>
          <text x="1215" y="260" class="svg-mono" fill="#EA855D" font-size="26" font-weight="600">painted, not there</text>
          <text x="1215" y="302" class="svg-mono" fill="#B8BCC4" font-size="21">stops at smooth shell</text>
          <!-- High-contrast bottom annotation tucked cleanly in dark stone shadow -->
          <rect x="780" y="645" width="695" height="48" rx="8" fill="rgba(16,18,22,0.82)"/>
          <text x="805" y="677" class="svg-mono" fill="#F2F3F5" font-size="23"><tspan fill="#EA855D" font-weight="600">tap · tap · tap</tspan> — every ray paints stone</text>
        </svg>"""

    def b07_art() -> str:
        # FIXED: gradientUnits="userSpaceOnUse" so the horizontal luminous chalk -> glacier-sky sight-line beam is RAZOR-BRIGHT!
        return f"""
        <svg class="ov" viewBox="0 0 1600 900">
          {style3_cutaway_base('b07')}
          <defs>
            <linearGradient id="beam7" gradientUnits="userSpaceOnUse" x1="0" y1="428" x2="1520" y2="428">
              <stop offset="0%" stop-color="#F2F3F5" stop-opacity="0.35"/>
              <stop offset="56%" stop-color="#FFFFFF" stop-opacity="1"/>
              <stop offset="72%" stop-color="#8FC6E8" stop-opacity="1"/>
              <stop offset="100%" stop-color="#8FC6E8" stop-opacity="0.18"/>
            </linearGradient>
            <!-- Orange hatch peeled cleanly away everywhere left of the escaping beam! -->
            <clipPath id="peel7"><rect x="1195" y="0" width="405" height="900"/></clipPath>
          </defs>
          <path d="{HATCH_CRESCENT}" fill="url(#hatch_b07)" clip-path="url(#peel7)"/>
          <path d="M 0 650 L 145 550 L 295 570 L 395 725 L 515 700 L 630 505 L 770 468 L 930 495 L 1015 695 L 1140 650 L 1260 520 L 1450 560 L 1600 660 L 1600 900 L 0 900 Z" fill="url(#stone_b07)"/>
          <path d="M 0 650 L 145 550 L 295 570 L 395 725 L 515 700 L 630 505 L 770 468 L 930 495 L 1015 695 L 1140 650 L 1260 520 L 1450 560 L 1600 660" fill="none" stroke="#F2F3F5" stroke-width="2.6"/>
          <!-- Old smooth edge turned faint dotted ghost -->
          <path d="M 0 490 Q 760 270 1600 480" fill="none" stroke="#B8BCC4" stroke-width="2.4" stroke-dasharray="5 10" stroke-opacity="0.78"/>
          <!-- LUMINOUS STRAIGHT SIGHT-LINE BEAM (userSpaceOnUse gradient!) -->
          <line x1="0" y1="428" x2="1520" y2="428" stroke="url(#beam7)" stroke-width="28" opacity="0.24" filter="url(#glow_sky_b07)"/>
          <line x1="0" y1="428" x2="1520" y2="428" stroke="url(#beam7)" stroke-width="10" opacity="0.32"/>
          <line x1="0" y1="428" x2="1520" y2="428" stroke="url(#beam7)" stroke-width="4.4"/>
          <!-- Clearance marker at stone shoulder -->
          <line x1="770" y1="428" x2="770" y2="468" stroke="#F2F3F5" stroke-width="2.2"/>
          <circle cx="770" cy="448" r="5" fill="#F2F3F5"/>
          <!-- Sky exit burst where beam exits curved shell into open air -->
          <circle cx="1150" cy="428" r="34" fill="none" stroke="#8FC6E8" stroke-width="2.4" opacity="0.82"/>
          <circle cx="1150" cy="428" r="12" fill="#8FC6E8" filter="url(#glow_sky_b07)"/>
          <circle cx="1150" cy="428" r="5.5" fill="#FFFFFF"/>
          <!-- Crisp STYLE3 Callouts -->
          <circle cx="320" cy="390" r="5.5" fill="#F2F3F5"/>
          <polyline points="320,390 300,256 600,256" fill="none" stroke="#B8BCC4" stroke-width="2"/>
          <text x="312" y="242" class="svg-mono" fill="#F2F3F5" font-size="25">old smooth edge</text>
          <polyline points="770,448 690,520 310,520" fill="none" stroke="#F2F3F5" stroke-width="2"/>
          <text x="320" y="506" class="svg-mono" fill="#F2F3F5" font-size="24">just clears the rock</text>
          <polyline points="1150,392 1210,272 1515,272" fill="none" stroke="#8FC6E8" stroke-width="2.4"/>
          <text x="1220" y="256" class="svg-mono" fill="#8FC6E8" font-size="30" font-weight="600">slips past →</text>
          <text x="72" y="404" class="svg-mono" fill="#F2F3F5" font-size="25" font-weight="600">line of sight</text>
        </svg>"""

    def b08_art() -> str:
        tiles = []
        for i in range(14):
            x = 76 + i * 44
            c_ord = "#5C544B" if i < 10 else "#8FC6E8"
            op_ord = "0.95" if i < 10 else "0.85"
            tiles.append(f'<rect x="{x}" y="208" width="41" height="41" fill="{c_ord}" fill-opacity="{op_ord}" stroke="#121417" stroke-width="1.5"/>')
            if i < 5:
                tiles.append(f'<rect x="{x}" y="288" width="41" height="41" fill="#5C544B" stroke="#121417" stroke-width="1.5"/>')
            elif i < 10:
                tiles.append(f'<rect x="{x}" y="288" width="41" height="41" fill="rgba(143,198,232,0.28)" stroke="#8FC6E8" stroke-width="2.2"/>')
                tiles.append(f'<line x1="{x}" y1="336" x2="{x + 41}" y2="336" stroke="#8FC6E8" stroke-width="4"/>')
            else:
                tiles.append(f'<rect x="{x}" y="288" width="41" height="41" fill="#8FC6E8" fill-opacity="0.85" stroke="#121417" stroke-width="1.5"/>')
        return f"""
        <img class="plate" src="{P['basalt_column_hero.jpg']}" alt="See-through pixels over live carved 3D column">
        <svg class="ov" viewBox="0 0 1600 900">
          <path d="M 730 295 L 906 295 L 906 575 L 730 575" fill="rgba(143,198,232,0.08)" stroke="#8FC6E8" stroke-width="2.2" stroke-dasharray="7 7"/>
          <line x1="790" y1="295" x2="790" y2="575" stroke="#8FC6E8" stroke-width="1.4" stroke-dasharray="5 7" opacity="0.65"/>
          <line x1="848" y1="295" x2="848" y2="575" stroke="#8FC6E8" stroke-width="1.4" stroke-dasharray="5 7" opacity="0.65"/>
          <line x1="730" y1="388" x2="906" y2="388" stroke="#8FC6E8" stroke-width="1.4" stroke-dasharray="5 7" opacity="0.65"/>
          <line x1="730" y1="482" x2="906" y2="482" stroke="#8FC6E8" stroke-width="1.4" stroke-dasharray="5 7" opacity="0.65"/>
          <circle cx="835" cy="435" r="6" fill="#8FC6E8"/>
          <polyline points="835,435 985,390 1440,390" fill="none" stroke="#8FC6E8" stroke-width="2.2"/>
          <text x="995" y="376" class="svg-mono" fill="#8FC6E8" font-size="26" font-weight="600">empty gap → see-through</text>
          <text x="995" y="422" class="svg-mono" fill="#B8BCC4" font-size="21">mesh unchanged · background shines through</text>
          <rect x="52" y="148" width="664" height="224" rx="12" fill="rgba(16,18,22,0.88)" stroke="#343840" stroke-width="2"/>
          <text x="76" y="192" class="svg-mono" fill="#EA855D" font-size="21">ordinary · flat edge</text>
          <text x="76" y="274" class="svg-mono" fill="#8FC6E8" font-size="21">hewn · empty pixels turn see-through</text>
          {''.join(tiles)}
          <line x1="516" y1="196" x2="516" y2="256" stroke="#F2F3F5" stroke-width="2.4"/>
          <line x1="296" y1="278" x2="296" y2="342" stroke="#8FC6E8" stroke-width="2.8"/>
        </svg>"""

    def b09_art() -> str:
        # HORIZONTAL TOP-TO-BOTTOM PIXEL-LOCKED WIPE across ONE shared stone silhouette rim!
        return f"""
        <div class="b09-stage">
          <div class="loupe-wrap">
            <div class="loupe-head">
              <span class="mono-mut">same camera · same light · pixel-locked wipe</span>
            </div>
            <div class="wipe-box" data-wipe="50">
              <img class="wipe-base" src="{P['blender_proof_gt.jpg']}" alt="True displacement 20M tris in Blender 5.3 Cycles">
              <img class="wipe-top" style="clip-path:inset(0 0 50% 0)" src="{P['blender_proof_hewn.jpg']}" alt="Hewn 8K tris in Blender 5.3 Cycles">
              <div class="wipe-hline" style="top:50%">
                <span class="wipe-pill pill-t">▲ Hewn · 8K tris</span>
                <span class="wipe-pill pill-b">▼ Real · 20M tris</span>
                <span class="wipe-knob">↕</span>
              </div>
              <input class="wipe-range" type="range" min="18" max="82" value="50" aria-label="Compare Hewn top vs Real Blender Cycles bottom">
            </div>
          </div>
        </div>"""

    def b10_art() -> str:
        return f"""
        <div class="split-frame">
          <div class="split-pane" style="width:46%">
            <img class="plate" style="object-position:50% 55%" src="{P['basalt_pebble_floating.jpg']}" alt="Contact off floating seam">
            <svg class="ov" viewBox="0 0 736 900" preserveAspectRatio="xMidYMid slice">
              <path d="M 155 568 Q 370 618 590 548" fill="none" stroke="#EA855D" stroke-width="6" stroke-dasharray="14 8"/>
              <rect x="24" y="132" width="228" height="48" rx="8" fill="rgba(16,18,22,0.92)" stroke="#EA855D" stroke-width="2.2"/>
              <text x="44" y="164" class="svg-mono" fill="#EA855D" font-size="25" font-weight="600">Contact off</text>
              <rect x="24" y="196" width="352" height="42" rx="7" fill="rgba(16,18,22,0.86)"/>
              <text x="42" y="224" class="svg-mono" fill="#EA855D" font-size="22">floating straight seam ↓</text>
            </svg>
          </div>
          <div class="split-divider"></div>
          <div class="split-pane" style="width:54%">
            <img class="plate" style="object-position:48% 55%" src="{P['basalt_pebble_boulder.jpg']}" alt="Contact on sunk into 2-triangle pebble floor with Blend into floor">
            <svg class="ov" viewBox="0 0 864 900" preserveAspectRatio="xMidYMid slice">
              <polygon points="105,365 752,365 852,790 12,790" fill="none" stroke="#8FC6E8" stroke-width="3.6" stroke-opacity="0.92"/>
              <line x1="105" y1="365" x2="852" y2="790" stroke="#8FC6E8" stroke-width="3.4" stroke-dasharray="12 8" stroke-opacity="0.92"/>
              <circle cx="105" cy="365" r="7" fill="#FFFFFF"/><circle cx="752" cy="365" r="7" fill="#FFFFFF"/>
              <circle cx="852" cy="790" r="7" fill="#FFFFFF"/><circle cx="12" cy="790" r="7" fill="#FFFFFF"/>
              <rect x="20" y="132" width="404" height="48" rx="8" fill="rgba(16,18,22,0.92)" stroke="#8FC6E8" stroke-width="2.2"/>
              <text x="40" y="164" class="svg-mono" fill="#8FC6E8" font-size="24" font-weight="600">Contact + Blend · 2 tris</text>
            </svg>
            <!-- Tight real BLENDER 5.3 Contact proof inset (barrel-on-cobbles seam!) -->
            <div class="blender-pip">
              <img src="{P['blender_contact_on.jpg']}" alt="Verified Blender 5.3 Cycles Contact proof">
              <span>BLENDER 5.3 · PROOF</span>
            </div>
          </div>
        </div>"""

    def b11_art() -> str:
        return f"""
        <div class="split-frame">
          <div class="split-pane" style="width:50%">
            <img class="plate" src="{P['basalt_sharp_corner.jpg']}" alt="12-triangle sharp 90 degree convex masonry corner">
            <svg class="ov" viewBox="0 0 800 900" preserveAspectRatio="xMidYMid slice">
              <line x1="400" y1="40" x2="400" y2="860" stroke="#8FC6E8" stroke-width="2.2" stroke-dasharray="8 9" opacity="0.82"/>
              <rect x="24" y="132" width="346" height="48" rx="8" fill="rgba(16,18,22,0.92)" stroke="#8FC6E8" stroke-width="2.2"/>
              <text x="44" y="164" class="svg-mono" fill="#8FC6E8" font-size="24" font-weight="600">12 tris · 90° corner</text>
            </svg>
          </div>
          <div class="split-divider"></div>
          <div class="split-pane" style="width:50%">
            <img class="plate" style="object-position:35% 50%" src="{P['basalt_material_wave.jpg']}" alt="Gnarled bark to brick laser scanline material sweep">
            <svg class="ov" viewBox="0 0 800 900" preserveAspectRatio="xMidYMid slice">
              <rect x="24" y="132" width="348" height="48" rx="8" fill="rgba(16,18,22,0.92)" stroke="#343840" stroke-width="2.2"/>
              <text x="44" y="164" class="svg-mono" fill="#F2F3F5" font-size="24">bark → stone → brick</text>
            </svg>
          </div>
        </div>"""

    def b12_art() -> str:
        return f"""
        <div class="b12-wrap">
          <img class="plate b12-upper" src="{P['basalt_column_hero.jpg']}" alt="True displacement pokes outward past smooth tube">
          <img class="plate b12-lower" src="{P['basalt_column_hero.jpg']}" alt="Hewn carves strictly inward inside smooth tube">
          <svg class="ov" viewBox="0 0 1600 900">
            <line x1="0" y1="430" x2="1060" y2="430" stroke="#343840" stroke-width="2.5"/>
            <line x1="865" y1="130" x2="865" y2="860" stroke="#F2F3F5" stroke-width="3.2" stroke-dasharray="9 9"/>
            <text x="720" y="112" class="svg-mono" fill="#F2F3F5" font-size="24" font-weight="600">smooth tube</text>
            <rect x="945" y="175" width="560" height="110" rx="10" fill="rgba(16,18,22,0.88)" stroke="#343840" stroke-width="2"/>
            <text x="975" y="218" class="svg-mono" fill="#F2F3F5" font-size="25" font-weight="600">True displacement → pokes out</text>
            <text x="975" y="256" class="svg-mono" fill="#B8BCC4" font-size="21">real geometry extends past smooth tube</text>
            <rect x="945" y="468" width="560" height="180" rx="10" fill="rgba(16,18,22,0.92)" stroke="#EA855D" stroke-width="2.2"/>
            <text x="975" y="514" class="svg-mono" fill="#EA855D" font-size="27" font-weight="600">1. Carves inward only</text>
            <text x="975" y="556" class="svg-mono" fill="#EA855D" font-size="27" font-weight="600">2. No rigged meshes yet</text>
            <text x="975" y="612" class="svg-mono" fill="#B8BCC4" font-size="20">Edit/Sculpt auto-refreshes · Windows tested</text>
          </svg>
        </div>"""

    def b13_art() -> str:
        return f"""
        <div class="b13-blender">
          <div class="bl-topbar">
            <span class="bl-dot"></span><span>Shading (1.5× UI)</span>
            <span class="bl-eng">EEVEE · Cycles</span>
          </div>
          <div class="bl-body">
            <div class="bl-view">
              <img src="{P['basalt_column_hero.jpg']}" alt="Blender 5.3 3D viewport showing Hewn silhouette">
              <div class="bl-node-mini">
                <span class="step-num">1</span>
                <div>
                  <div class="bn-title">Image Texture (Colour)</div>
                  <div class="bn-sub">stone_diff_4k.jpg · active</div>
                </div>
              </div>
              <div class="bl-depth-pill">Live <b>Depth</b> · 0.054 m</div>
            </div>
            <div class="bl-panel">
              <div class="bl-tabs">
                <span>Node</span><span>Tool</span><span class="active"><i class="step-num sm">2</i> Hewn</span>
              </div>
              <div class="bl-sec">
                <div class="bl-row"><span>Depth</span><b>0.054 m</b></div>
                <div class="bl-row"><span>Quality</span><b>High ▾</b></div>
                <div class="bl-chk"><i class="ck on">✓</i> Seamless (tile)</div>
                <div class="bl-btn">
                  <span class="step-num sm">3</span> Generate Hewn Material
                  <svg class="cursor-svg" viewBox="0 0 24 24"><path d="M4 2 L4 20 L9.5 15 L14 22 L17 20.5 L12.5 13.5 L19 13.5 Z" fill="#FFFFFF" stroke="#08090A" stroke-width="1.8"/></svg>
                </div>
                <div class="bl-speed">~17 s 4K bake · live preview</div>
              </div>
              <div class="bl-sec bl-sec2">
                <div class="bl-subh">Contact (auto: objects in relief)</div>
                <div class="bl-chk"><i class="ck on">✓</i> Auto update</div>
                <div class="bl-chk"><i class="ck on">✓</i> Blend into floor</div>
              </div>
            </div>
          </div>
        </div>"""

    def b14_art() -> str:
        return f"""
        <img class="plate" style="object-position:65% 50%" src="{P['basalt_trio_stage.jpg']}" alt="Wide basalt studio sculpture trio">
        <svg class="ov" viewBox="0 0 1600 900">
          <defs>
            <linearGradient id="ctaScrim" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stop-color="#111317" stop-opacity="0.94"/>
              <stop offset="46%" stop-color="#111317" stop-opacity="0.72"/>
              <stop offset="72%" stop-color="#111317" stop-opacity="0"/>
            </linearGradient>
          </defs>
          <rect width="1600" height="900" fill="url(#ctaScrim)"/>
          <line x1="930" y1="90" x2="930" y2="790" stroke="#8FC6E8" stroke-width="3" stroke-opacity="0.55" stroke-dasharray="10 8"/>
          <text x="96" y="340" class="svg-bric" fill="#F2F3F5" font-size="112" letter-spacing="-3">Hewn</text>
          <text x="100" y="422" class="svg-bric" fill="#8FC6E8" font-size="46">Free &amp; Open Source</text>
          <text x="102" y="488" class="svg-mono" fill="#B8BCC4" font-size="25">Blender 5.0+ · EEVEE &amp; Cycles · 118 KB</text>
          <rect x="100" y="530" width="380" height="58" rx="10" fill="rgba(143,198,232,0.16)" stroke="#8FC6E8" stroke-width="2.2"/>
          <text x="132" y="568" class="svg-mono" fill="#F2F3F5" font-size="25" font-weight="600">GitHub Download Below ↓</text>
        </svg>"""

    # --- 9:16 Vertical Short Artwork Builders (viewBox 900x1600) ---
    def short_slice_vertical() -> str:
        """90-degree rotated VERTICAL RAY cutaway cleanly positioned in y∈[270, 990] and x<745 (clear of right 16% UI!)"""
        return f"""
        <svg class="ov" viewBox="0 0 900 1600">
          <defs>
            <radialGradient id="sbg" cx="50%" cy="42%" r="72%">
              <stop offset="0%" stop-color="#1E222A"/><stop offset="100%" stop-color="#111317"/>
            </radialGradient>
            <pattern id="shatch" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="12" height="12" fill="rgba(168,62,26,0.34)"/>
              <line x1="0" y1="0" x2="0" y2="12" stroke="#EA855D" stroke-opacity="0.62" stroke-width="1.8"/>
            </pattern>
            <linearGradient id="vbeam" gradientUnits="userSpaceOnUse" x1="455" y1="942" x2="455" y2="280">
              <stop offset="0%" stop-color="#F2F3F5" stop-opacity="0.35"/>
              <stop offset="56%" stop-color="#FFFFFF" stop-opacity="1"/>
              <stop offset="70%" stop-color="#8FC6E8" stop-opacity="1"/>
              <stop offset="100%" stop-color="#8FC6E8" stop-opacity="0.12"/>
            </linearGradient>
          </defs>
          <rect width="900" height="1600" fill="url(#sbg)"/>
          <path d="M 0 350 Q 515 550 420 855 L 0 930 Z" fill="url(#shatch)"/>
          <path d="M 0 375 L 285 450 L 372 505 L 330 568 L 428 632 L 405 708 L 298 755 L 392 825 L 335 880 L 0 930 Z" fill="#5D564D" stroke="#F2F3F5" stroke-width="2.5"/>
          <path d="M 240 350 Q 535 580 420 890" fill="none" stroke="#B8BCC4" stroke-width="2.4" stroke-dasharray="5 9"/>
          <rect x="275" y="942" width="235" height="30" rx="4" fill="#1D222B" stroke="#B8BCC4" stroke-width="2.2"/>
          <text x="526" y="967" class="svg-mono" fill="#F2F3F5" font-size="30" font-weight="600">camera</text>
          <line x1="348" y1="942" x2="348" y2="808" stroke="#F2F3F5" stroke-width="3.2"/>
          <circle cx="348" cy="808" r="9" fill="#EA855D"/>
          <!-- Hero vertical sight-line SLIPPING UPWARD PAST THE ROCK! -->
          <line x1="455" y1="942" x2="455" y2="280" stroke="url(#vbeam)" stroke-width="22" opacity="0.24"/>
          <line x1="455" y1="942" x2="455" y2="280" stroke="url(#vbeam)" stroke-width="5"/>
          <circle cx="455" cy="455" r="26" fill="none" stroke="#8FC6E8" stroke-width="2.8"/>
          <circle cx="455" cy="455" r="8" fill="#FFFFFF"/>
          <!-- Scaled 1.3x labels tucked strictly left of x=745 (right 16% UI safe!) -->
          <text x="488" y="420" class="svg-mono" fill="#8FC6E8" font-size="36" font-weight="700">slips past ↑</text>
          <text x="486" y="655" class="svg-mono" fill="#D4D8E0" font-size="31">old edge</text>
          <text x="478" y="882" class="svg-mono" fill="#F2F3F5" font-size="30">sight-line ↑</text>
        </svg>"""

    beats = [
        dict(
            id="B01", t="0:00–0:02.0", dur=2.0, act="hook", title="Scroll-Stop Hook",
            badge="WEBGL SHADER · EXACT HEWN MATH", badge_cls="webgl",
            cap='20 million <em class="org">triangles</em>?',
            vo="Looks like twenty million triangles, right?", wc="6w · 3.0 w/s",
            art=b01_art(),
            cam="85 mm, f/2.8 · continuous 10° parallax orbit on backlit rim; scanline humming at top",
            glsl="uCurvatureWeight=1.0, uDepth=0.055, Halton 24× accumulation, 4K PMREM + 3400K amber rim",
            sfx="Dark sub-riser + subtle tactile stone room tone",
            v916="65 mm · column fills x∈[0,0.58] so jagged rim runs clean down x=0.58–0.62, clear of Shorts UI"
        ),
        dict(
            id="B02", t="0:02.0–0:05.5", dur=3.5, act="hook", title="Instant Wireframe Shock",
            badge="WEBGL SHADER · EXACT HEWN MATH", badge_cls="webgl",
            cap='Nope. One <em class="sky">smooth tube</em>.',
            vo="Nope. One smooth tube—with a texture you already have.", wc="10w · 2.8 w/s",
            art=b02_art(),
            cam="Same continuous orbit (zero cut) · 1.5s peel down → 0.8s split hold → 1.2s snap back",
            glsl="Pass 2 front-face barycentric wireframe (R+0.8 mm, depthTest:true) swept by uPeelY scanline",
            sfx="Crystalline laser sweep + punchy bass/music drop on snap-back",
            v916="Direct vertical match to Thumbnail T1; zero poly numbers on screen yet"
        ),
        dict(
            id="B03", t="0:05.5–0:10.5", dur=5.0, act="hook", title="Caught at the Edge",
            badge="WEBGL SHADER · EXACT HEWN MATH", badge_cls="webgl",
            cap='Fake 3D fails <em class="org">at the edge</em>.',
            vo="Fake 3D textures look deep from the front… until you check the edge. Dead smooth.", wc="15w · 3.0 w/s",
            art=b03_art(),
            cam="85 mm → 105 mm tight push-in; orbit continues 6° AFTER orange trace locks so interior drifts",
            glsl="Horizontal wipe uCurvatureWeight: 1 → 0 (Plain POM) + glowing #EA855D rim trace",
            sfx="Fast lens swish + crisp electronic stop on orange trace",
            v916="Rim dead-clear at x=0.58; interior parallax visibly slides behind locked orange line"
        ),
        dict(
            id="B04", t="0:10.5–0:15.0", dur=4.5, act="hook", title="Real Geometry Cost",
            badge="WEBGL SHADER · EXACT HEWN MATH", badge_cls="webgl",
            cap='Real detail <em class="org">crushes your PC</em>.',
            vo="Real geometry fixes the edge—at twenty million triangles that crush your PC.", wc="12w · 2.7 w/s",
            art=b04_art(),
            cam="Matched-velocity whip-orbit onto dense GT mesh; focus pull across dense micro-wireframe",
            glsl="Dense displaced GT reference mesh + high-frequency orange wireframe flood; verified 20,979,708 vs 8,316 tris",
            sfx="Heavy low mechanical rumble + fast ticking polygon counter",
            v916="RAM/tri counter placed top-left (y=0.17) clear of notch & right buttons"
        ),
        dict(
            id="B05", t="0:15.0–0:19.5", dur=4.5, act="cutaway", title="Live 3D Slice + Height Map",
            badge="3D SHADER CUTAWAY", badge_cls="cutaway",
            cap='Your height map carves <em class="sky">inward</em>.',
            vo="Slice it open. Your height map carves inward—white is high, black is deep.", wc="13w · 2.9 w/s",
            art=b05_art(),
            cam="Zero cut! Horizontal laser slice → FOV-compensated crane overhead (45° → 8° ortho morph)",
            glsl="vWorldPos.y > uCutY discard + real 512-vtx radially extruded cap r(θ)=mix(R,R-(1-h)d,uExtrudeT)",
            sfx="Clean glass-laser slice + tactile low stone-carve sweep",
            v916="90°-rotated vertical ray axis! Camera sits cleanly above caption band firing UPWARD"
        ),
        dict(
            id="B06", t="0:19.5–0:24.0", dur=4.5, act="cutaway", title="Why Usual Shaders Fail",
            badge="3D SHADER CUTAWAY", badge_cls="cutaway",
            cap='Usual shaders paint <em class="org">empty air</em>.',
            vo="Usual shaders stop at the smooth shell—painting empty air solid at the edge.", wc="13w · 2.9 w/s",
            art=b06_art(),
            cam="Locked overhead STYLE3 cutaway; gentle ±5 px sine camera drift",
            glsl="Plain POM (q=0) stops on outer smooth skin; verified straight sight-lines from explainer/hewn_ray.py",
            sfx="Rhythmic muted tap-tap-tap-tap as each sight-line hits smooth outer skin",
            v916="Vertical rays stop at outer orange curve; giant legible callouts left of right 16% UI"
        ),
        dict(
            id="B07", t="0:24.0–0:29.5", dur=5.5, act="cutaway", title="The Aha Flip: Slips Past",
            badge="3D SHADER CUTAWAY", badge_cls="cutaway",
            cap='Line of sight <em class="sky">slips right past</em>.',
            vo="Hewn knows the surface curves. When a sight-line misses the rock, it slips past.", wc="14w · 2.5 w/s",
            art=b07_art(),
            cam="Smooth expo push-in (1.0× → 1.75×) right into the recessed stone valley",
            glsl="Curved shell d(t)=c·t − ½q·t², t_exit=2c/q; orange hatch radial-peels away behind sky beam",
            sfx="Airy crystalline whoosh + harmonic swell the instant beam clears stone ridge",
            v916="Vertical hero beam shoots cleanly up past rock peak into top sky"
        ),
        dict(
            id="B08", t="0:29.5–0:33.5", dur=4.0, act="cutaway", title="See-Through → Live 3D",
            badge="WEBGL SHADER · EXACT HEWN MATH", badge_cls="webgl",
            cap='Empty pixels turn <em class="sky">see-through</em>.',
            vo="Those empty pixels turn see-through—letting the background shine right through.", wc="10w · 2.5 w/s",
            art=b08_art(),
            cam="Rapid pixel volley → upper column lowers back on → crane smoothly back to eye-level orbit",
            glsl="Missed pixels Alpha=0 revealing live backdrop; Pass-2 coarse outer wireframe lingers 1.0s then fades",
            sfx="Crisp tick-whoosh-whoosh volley → warm musical beat drop on 3D re-assembly",
            v916="Smooth crane down directly onto jagged rim at x=0.58"
        ),
        dict(
            id="B09", t="0:33.5–0:39.5", dur=6.0, act="blender", title="Real Blender 5 Proof Wipe",
            badge="BLENDER 5.3 · CYCLES", badge_cls="blender",
            cap='8K tube vs <em class="sky">20M real mesh</em>.',
            vo="Next to twenty million real triangles in Blender Cycles—same camera, same light. Spot the tube.", wc="15w · 2.5 w/s",
            art=b09_art(),
            cam="Primary: 2 dark-basalt Cycles stills matched to orbit. Fallback: Verified Loupe + 1.00→1.12× push",
            glsl="Real unedited Blender 5.3 Cycles plates (docs/img/fig_limb@2x.jpg: 8,316 vs 20,979,708 tris), horizontal top-to-bottom pixel-locked wipe",
            sfx="Precision shutter-lock click + soft subtle air sweep on wipe bar",
            v916="Horizontal top-to-bottom wipe across ONE shared vertical stone rim (Hewn 8K top / Real 20M bottom)"
        ),
        dict(
            id="B10", t="0:39.5–0:49.0", dur=9.5, act="escalate", title="2-Tri Floor: Contact & Blend",
            badge="WEBGL SHADER + BLENDER 5.3", badge_cls="hybrid",
            cap='Hewn <em class="sky">sinks them in</em> · 2-triangle floor.',
            vo="Objects on fake floors usually float on a straight seam. Hewn sinks them between the stones, blends grit up their slopes—on a two-triangle floor.", wc="24w · 2.5 w/s",
            art=b10_art(),
            cam="18° low macro crane onto loose wet river-pebble plinth + sloped boulder (dot(N,up)>0.35)",
            glsl="Real UV Object Map test (s_obj < s, NOT gl_FragDepth!) + slope-gated Blend + 2-tri flash + fig_contact inset; upper-body shadow stays on floor plane",
            sfx="Dry snap off → tactile wet gravel crunch on settle → crisp synth chime on 2-tri wireframe",
            v916="26° crane; boulder slides diagonally back-left → front-center settling dead-center y=0.48"
        ),
        dict(
            id="B11", t="0:49.0–0:55.5", dur=6.5, act="escalate", title="Sharp 90° Corners & Any PBR",
            badge="WEBGL SHADER + BLENDER 5.3", badge_cls="hybrid",
            cap='Curved. Sharp. <em class="sky">Any PBR texture</em>.',
            vo="Curved columns, sharp ninety-degree corners, stone, bark, or brick—any PBR texture you already own.", wc="15w · 2.3 w/s",
            art=b11_art(),
            cam="3.5s 100mm macro orbit on 12-tri 90° block → 3.0s two-pass laser material sweep (bark/stone/brick)",
            glsl="Convex sharp-edge pom_edge (>30°, 5.5 cm relief on 0.45 m block) + 2-FBO scanline wipe (<16 samplers)",
            sfx="Crisp percussive clicks aligned to corner flash and laser material scan",
            v916="Vertical 90° corner dead-center x=0.50 (75 mm lens) — natural portrait hero"
        ),
        dict(
            id="B12", t="0:55.5–0:59.5", dur=4.0, act="trust", title="Honest Catch (Trust Beat)",
            badge="WEBGL SHADER · EXACT HEWN MATH", badge_cls="webgl",
            cap='Honest catch: <em class="org">inward only</em>.',
            vo="Honest catch: carves inward only, and no rigged meshes yet.", wc="10w · 2.5 w/s",
            art=b12_art(),
            cam="Macro silhouette locked on dotted chalk smooth-tube line: upper pokes out, lower carves inward",
            glsl="Upper GT displaced beyond smooth tube vs lower Hewn strictly inward; 2 large readable pills only",
            sfx="Brief calm drop in music bed (dry, confident engineering honesty)",
            v916="Omitted from 36s Short to preserve momentum (kept in 72s flagship & pinned comment)"
        ),
        dict(
            id="B13", t="0:59.5–1:06.5", dur=7.0, act="blender", title="1-Click Blender 5 Workflow",
            badge="BLENDER 5.3 · EEVEE", badge_cls="blender",
            cap='Click texture → <em class="sky">Hewn</em> → Generate.',
            vo="Click your colour texture, open the Hewn tab, and hit Generate. EEVEE and Cycles, Blender five and up.", wc="18w · 2.6 w/s",
            art=b13_art(),
            cam="2-pane dark Blender 5.3 capture (1.5× UI scale), push 1.0×→1.65× on cursor → 2s live Depth drag",
            glsl="Verbatim __init__.py v0.4.9 labels (Hewn, Generate Hewn Material) + honest 4× speed 17s bake pill",
            sfx="Crisp tactile mouse click + soft rewarding swell as viewport snaps jagged",
            v916="Stacked vertically (clear of right 16% UI): top 42% real Viewport + middle 21% steps 1→2→3 above caption"
        ),
        dict(
            id="B14", t="1:06.5–1:12.0", dur=5.5, act="cta", title="Climax Orbit & Free CTA",
            badge="FREE · OPEN SOURCE · 118 KB", badge_cls="cta",
            cap='<em class="sky">Free.</em> Link below.',
            vo="Hewn is free, open source, and ready to try in Blender—link below.", wc="12w · 2.2 w/s",
            art=b14_art(),
            cam="Wide-medium 50 mm studio orbit uniting all 3 forms; wireframe shimmer → f/2.0 rack focus behind lockup",
            glsl="All 3 forms on damp basalt plinth with carved customDepthMaterial shadows; 2.0s clean hold + hard cut",
            sfx="Warm final musical resolve + crisp clean tail cut (-14 LUFS / ≤-1 dBTP)",
            v916="Z-depth diagonal stack pushes smoothly into B01's exact tight stone notch at 0:36 for infinite loop!"
        ),
    ]

    shorts = [
        ("0:00–0:01.8", "1.8 s", "B01", "WEBGL SHADER", f'<img class="plate" style="object-position:56% 50%" src="{P["basalt_column_hero.jpg"]}">', '20 MILLION <em class="org">TRIANGLES</em>?'),
        ("0:01.8–0:04.8", "3.0 s", "B02", "WEBGL SHADER", f'<img class="plate" style="object-position:56% 50%" src="{P["basalt_column_hero.jpg"]}"><svg class="ov" viewBox="0 0 900 1600"><rect width="900" height="760" fill="rgba(16,18,22,0.86)"/><g stroke="#8FC6E8" stroke-width="2" opacity="0.72"><line x1="70" y1="0" x2="70" y2="760"/><line x1="170" y1="0" x2="170" y2="760"/><line x1="275" y1="0" x2="275" y2="760"/><line x1="385" y1="0" x2="385" y2="760"/><line x1="480" y1="0" x2="480" y2="760"/><line x1="518" y1="0" x2="518" y2="760" stroke="#F2F3F5" stroke-width="3"/><path d="M 20 200 Q 270 235 518 200" fill="none"/><path d="M 20 380 Q 270 415 518 380" fill="none"/><path d="M 20 560 Q 270 595 518 560" fill="none"/></g><rect x="0" y="756" width="900" height="8" fill="#8FC6E8"/></svg>', 'NOPE. <em class="sky">1 SMOOTH TUBE.</em>'),
        ("0:04.8–0:09.3", "4.5 s", "B03", "WEBGL SHADER", f'<img class="plate" style="object-position:56% 50%" src="{P["basalt_column_plain.jpg"]}"><svg class="ov" viewBox="0 0 900 1600"><line x1="518" y1="0" x2="518" y2="1600" stroke="#EA855D" stroke-width="7"/><text x="542" y="610" class="svg-mono" fill="#EA855D" font-size="34" font-weight="700"><tspan x="542" dy="0">dead</tspan><tspan x="542" dy="40">smooth</tspan></text></svg>', 'FAKE 3D FAILS <em class="org">HERE.</em>'),
        ("0:09.3–0:17.3", "8.0 s", "B05–B08", "3D CUTAWAY · 90°", short_slice_vertical(), 'RAYS <em class="sky">SLIP PAST</em> THE EDGE.'),
        ("0:17.3–0:22.3", "5.0 s", "B09", "BLENDER 5.3 · CYCLES", f'<div class="s-wipe"><img class="plate" style="object-position:47% 50%" src="{P["blender_proof_gt.jpg"]}"><img class="plate s-htop" style="object-position:47% 50%;clip-path:inset(0 0 52% 0)" src="{P["blender_proof_hewn.jpg"]}"><div class="s-hline"><span class="sh-t">▲ 8K HEWN</span><span class="sh-b">▼ 20M REAL</span></div></div>', '8K TUBE VS <em class="sky">20M REAL</em>'),
        ("0:22.3–0:30.3", "8.0 s", "B10", "WEBGL + BLENDER 5.3", f'<img class="plate" style="object-position:50% 54%" src="{P["basalt_pebble_boulder.jpg"]}"><svg class="ov" viewBox="0 0 900 1600"><polygon points="65,670 835,670 880,1040 20,1040" fill="none" stroke="#8FC6E8" stroke-width="4"/><line x1="65" y1="670" x2="880" y2="1040" stroke="#8FC6E8" stroke-width="4" stroke-dasharray="14 10"/></svg>', '<em class="sky">SUNK IN.</em> 2 TRIANGLES.'),
        ("0:30.3–0:33.8", "3.5 s", "B13", "BLENDER 5.3 · EEVEE", f'<div class="s-stack"><div class="s-top"><img src="{P["basalt_column_hero.jpg"]}"></div><div class="s-mid"><div class="sm-step"><b>1</b> Click colour Image Texture</div><div class="sm-tab"><b>2</b> Hewn tab · N-panel</div><div class="sm-btn"><b>3</b> Generate Hewn Material</div></div></div>', '<em class="sky">1 CLICK</em> IN BLENDER 5.'),
        ("0:33.8–0:36.0", "2.2 s", "B14→0:00", "FREE · SEAMLESS LOOP", f'<img class="plate" style="object-position:56% 50%" src="{P["basalt_trio_stage.jpg"]}"><svg class="ov" viewBox="0 0 900 1600"><rect width="900" height="1600" fill="rgba(16,18,22,0.44)"/><text x="64" y="450" class="svg-bric" fill="#F2F3F5" font-size="116">Hewn</text><text x="66" y="524" class="svg-bric" fill="#8FC6E8" font-size="46">Free · Blender 5</text></svg>', '<em class="sky">FREE</em> · LINK IN BIO'),
    ]

    # Build Thumbnail T1 & T2 markup (zero bottom-right collisions with YouTube duration badge!)
    thumb_t1 = f"""
    <div class="thumb-frame">
      <img class="plate" style="object-position:28% 50%" src="{P['basalt_column_hero.jpg']}" alt="Thumbnail T1 Half Wireframe">
      <svg class="ov" viewBox="0 0 1280 720">
        <defs>
          <linearGradient id="t1dark" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0%" stop-color="#111317" stop-opacity="0.92"/>
            <stop offset="100%" stop-color="#141820" stop-opacity="0.72"/>
          </linearGradient>
        </defs>
        <rect x="0" y="0" width="540" height="720" fill="url(#t1dark)"/>
        <g stroke="#8FC6E8" stroke-width="2.4" opacity="0.82">
          <line x1="155" y1="0" x2="155" y2="720"/><line x1="250" y1="0" x2="250" y2="720"/>
          <line x1="355" y1="0" x2="355" y2="720"/><line x1="455" y1="0" x2="455" y2="720"/>
          <path d="M 120 120 Q 330 148 540 120" fill="none"/><path d="M 120 260 Q 330 288 540 260" fill="none"/>
          <path d="M 120 400 Q 330 428 540 400" fill="none"/><path d="M 120 540 Q 330 568 540 540" fill="none"/>
        </g>
        <rect x="537" y="0" width="6" height="720" fill="#8FC6E8"/>
        <rect x="756" y="88" width="296" height="58" rx="10" fill="#EA855D"/>
        <text x="904" y="128" text-anchor="middle" class="svg-mono" fill="#111317" font-size="32" font-weight="700">BLENDER · FREE</text>
        <text x="756" y="330" class="svg-bric" fill="#F2F3F5" font-size="130" letter-spacing="-4">SAME</text>
        <text x="756" y="458" class="svg-bric" fill="#8FC6E8" font-size="130" letter-spacing="-4">MESH?</text>
        <text x="760" y="540" class="svg-mono" fill="#E6E9EF" font-size="38" font-weight="700">8K vs 20M</text>
      </svg>
    </div>"""

    thumb_t2 = f"""
    <div class="thumb-frame">
      <div class="t2-grid">
        <div class="t2-half"><img class="plate" style="object-position:56% 50%" src="{P['basalt_column_plain.jpg']}"></div>
        <div class="t2-half"><img class="plate" style="object-position:56% 50%" src="{P['basalt_column_hero.jpg']}"></div>
      </div>
      <svg class="ov" viewBox="0 0 1280 720">
        <rect x="636" y="0" width="8" height="720" fill="#121417"/>
        <line x1="364" y1="0" x2="364" y2="720" stroke="#EA855D" stroke-width="9"/>
        <defs><linearGradient id="t2top" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#0B0C0E" stop-opacity="0.90"/><stop offset="100%" stop-color="#0B0C0E" stop-opacity="0"/></linearGradient></defs>
        <rect width="1280" height="270" fill="url(#t2top)"/>
        <rect x="44" y="40" width="296" height="56" rx="10" fill="#EA855D"/>
        <text x="192" y="79" text-anchor="middle" class="svg-mono" fill="#111317" font-size="31" font-weight="700">BLENDER · FREE</text>
        <text x="640" y="206" text-anchor="middle" class="svg-bric" fill="#F2F3F5" font-size="118" letter-spacing="-3">SPOT THE <tspan fill="#EA855D">FAKE.</tspan></text>
      </svg>
    </div>"""

    # Build HTML cards for 16:9 beats
    timeline_html = "\n".join(
        f'<a href="#{b["id"]}" class="tl-seg act-{b["act"]}" style="--d:{b["dur"]}" title="{b["id"]} {b["title"]} ({b["dur"]:.1f}s)"><span>{b["id"]}</span></a>'
        for b in beats
    )

    cards_html = []
    for b in beats:
        cards_html.append(f"""
        <article class="card act-{b['act']}" id="{b['id']}">
          <div class="frame">
            {b['art']}
            <div class="src-badge {b['badge_cls']}">{b['badge']}</div>
            <div class="cap-scrim"></div>
            <div class="cap-line">{b['cap']}</div>
          </div>
          <div class="meta">
            <span class="bid">{b['id']}</span>
            <span class="btime">{b['t']} · {b['dur']:.1f} s</span>
            <span class="bwc">{b['wc']}</span>
          </div>
          <h3 class="btitle">{b['title']}</h3>
          <p class="bvo"><b>VO</b> “{b['vo']}”</p>
          <details class="spec-drawer">
            <summary>Three.js · Camera · SFX · 9:16 Spec</summary>
            <dl>
              <dt>Camera</dt><dd>{b['cam']}</dd>
              <dt>Shader / Proof</dt><dd>{b['glsl']}</dd>
              <dt>Audio / SFX</dt><dd>{b['sfx']}</dd>
              <dt>9:16 Preset</dt><dd>{b['v916']}</dd>
            </dl>
          </details>
        </article>""")

    short_cards_html = []
    for t, dur, src, badge, art, cap in shorts:
        short_cards_html.append(f"""
        <article class="scard">
          <div class="sframe">
            {art}
            <div class="safe-top">TOP 14% SAFE</div>
            <div class="safe-right">UI</div>
            <div class="safe-bot">BOTTOM 24% UI SAFE</div>
            <div class="src-badge sm {'blender' if 'BLENDER' in badge else 'webgl'}">{badge}</div>
            <div class="s-cap">{cap}</div>
          </div>
          <div class="smeta"><b>{t}</b><span>{src} · {dur}</span></div>
        </article>""")

    return f"""<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Blender Hewn — Launch Film &amp; Explainer Storyboard v2 (Three.js Cinema Edition)</title>
<style>
@font-face{{font-family:"Bricolage Grotesque";src:url("{F['bric']}") format("woff2");font-weight:400 800;font-display:swap}}
@font-face{{font-family:"JetBrains Mono";src:url("{F['mono']}") format("woff2");font-weight:400 700;font-display:swap}}
@font-face{{font-family:"Source Sans 3";src:url("{F['sans']}") format("woff2");font-weight:400 700;font-display:swap}}
:root{{
  color-scheme:dark;
  --bg:#121417;--el:#191C21;--sf:#23272F;--rule:#313640;
  --chalk:#F2F3F5;--mut:#B8BCC4;--org:#EA855D;--orgd:#A83E1A;--sky:#8FC6E8;--ink:#08090A;
}}
*{{box-sizing:border-box;min-width:0}}
html,body{{margin:0;background:var(--bg);color:var(--chalk);font:15px/1.5 "Source Sans 3",system-ui,sans-serif;overflow-x:clip}}
h1,h2,h3,.svg-bric{{font-family:"Bricolage Grotesque",system-ui,sans-serif;font-weight:700;letter-spacing:-0.025em;margin:0}}
.svg-mono,.btime,.bwc,.src-badge,summary,dt{{font-family:"JetBrains Mono",ui-monospace,monospace}}
.wrap{{max-width:1440px;margin:0 auto;padding:28px clamp(16px,3.2vw,44px)}}
header{{border-bottom:1px solid var(--rule);background:radial-gradient(ellipse 80% 110% at 30% 0%,#1E232C 0%,#121417 70%)}}
.kicker{{font:600 12px/1 "JetBrains Mono",monospace;letter-spacing:.08em;text-transform:uppercase;color:var(--sky);margin-bottom:10px}}
header h1{{font-size:clamp(28px,4vw,46px);line-height:1.05}}
header p.lead{{color:var(--mut);max-width:78ch;margin:10px 0 0;font-size:16px}}
.pills{{display:flex;flex-wrap:wrap;gap:8px 14px;margin-top:16px}}
.pill{{background:var(--el);border:1px solid var(--rule);padding:5px 11px;border-radius:6px;font:500 12.5px/1.2 "JetBrains Mono",monospace;color:var(--mut)}}
.pill b{{color:var(--chalk)}}
.pill.sky{{border-color:rgba(143,198,232,.4);color:var(--sky)}}
.pill.org{{border-color:rgba(234,133,93,.4);color:var(--org)}}

/* Interactive mode tabs */
.tabs{{display:flex;flex-wrap:wrap;gap:8px;margin-top:20px}}
.tab{{appearance:none;background:var(--el);border:1px solid var(--rule);color:var(--mut);padding:8px 14px;border-radius:7px;font:600 13px/1 "JetBrains Mono",monospace;cursor:pointer;transition:.15s}}
.tab:hover{{border-color:var(--sky);color:var(--chalk)}}
.tab.active{{background:var(--sky);color:#0C1015;border-color:var(--sky)}}
.tab.mute-on{{background:var(--org);color:#0C1015;border-color:var(--org)}}

/* Proportional Timeline */
.tl-wrap{{margin-top:20px}}
.tl{{display:flex;gap:3px;height:26px;border-radius:6px;overflow:hidden}}
.tl-seg{{flex:var(--d) 1 0;display:flex;align-items:center;justify-content:center;text-decoration:none;font:600 10.5px/1 "JetBrains Mono",monospace;color:rgba(242,243,245,.9);background:var(--sf);transition:filter .15s}}
.tl-seg:hover{{filter:brightness(1.25)}}
.tl-seg.act-hook{{background:#5F3223;color:#FFD3C2}}
.tl-seg.act-cutaway{{background:#224257;color:#D6EFFD}}
.tl-seg.act-blender{{background:#2D4B3D;color:#C8F5DC}}
.tl-seg.act-escalate{{background:#2A394C;color:#C8E3FA}}
.tl-seg.act-trust{{background:#463129;color:#F5C8B5}}
.tl-seg.act-cta{{background:#233140;color:#8FC6E8}}
.tl-legend{{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px 18px;margin-top:8px;font:12px/1.2 "JetBrains Mono",monospace;color:var(--mut)}}
.tl-legend i{{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}}

/* Main 16:9 Grid */
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,410px),1fr));gap:26px 22px}}
.card{{background:var(--el);border:1px solid var(--rule);border-radius:12px;padding:12px;display:flex;flex-direction:column;transition:border-color .15s}}
.card:target,.card:hover{{border-color:#4B5363}}
.frame{{position:relative;aspect-ratio:16/9;background:#0F1115;border-radius:8px;overflow:hidden;border:1px solid #2A2E37}}
.frame .plate,.frame .ov{{position:absolute;inset:0;width:100%;height:100%;display:block;object-fit:cover}}
.frame .ov{{pointer-events:none}}
.src-badge{{position:absolute;top:10px;left:10px;z-index:5;font-size:10px;font-weight:700;letter-spacing:.05em;padding:4px 8px;border-radius:5px;background:rgba(11,12,14,.84);border:1px solid rgba(255,255,255,.14);color:var(--mut);backdrop-filter:blur(4px)}}
.src-badge.sm{{top:15.5%;left:10px;font-size:9px;padding:3px 7px}}
.src-badge.blender{{border-color:rgba(143,218,168,.55);color:#A8F0C0;background:rgba(14,28,20,.88)}}
.src-badge.cutaway{{border-color:rgba(143,198,232,.48);color:var(--sky)}}
.src-badge.hybrid{{border-color:rgba(143,198,232,.42);color:#D4ECFA}}
.src-badge.cta{{border-color:rgba(143,198,232,.6);color:var(--sky)}}
.cap-scrim{{position:absolute;left:0;right:0;bottom:0;height:44%;background:linear-gradient(to bottom,rgba(11,12,14,0) 0%,rgba(11,12,14,.78) 100%);pointer-events:none;z-index:3}}
.cap-line{{position:absolute;left:5%;right:5%;bottom:6.5%;z-index:4;text-align:center;font:700 clamp(15px,1.75vw,21px)/1.08 "Bricolage Grotesque",sans-serif;letter-spacing:-0.025em;color:var(--chalk);text-shadow:0 2px 4px rgba(8,9,10,.7),0 5px 18px rgba(8,9,10,.65);pointer-events:none}}
.cap-line em,.s-cap em{{font-style:normal}}
em.org{{color:var(--org)}} em.sky{{color:var(--sky)}}

.meta{{display:flex;align-items:center;gap:8px;margin-top:11px;font-size:12px}}
.bid{{font:800 13px/1 "JetBrains Mono",monospace;padding:3px 7px;border-radius:4px;background:var(--sf);color:var(--sky)}}
.act-hook .bid,.act-trust .bid{{color:var(--org)}}
.act-blender .bid{{color:#A8F0C0}}
.btime{{color:var(--mut)}}
.bwc{{margin-left:auto;color:#878E9B;font-size:11px}}
.btitle{{font-size:19px;margin-top:6px;line-height:1.15}}
.bvo{{margin:7px 0 0;font-size:14.5px;color:#DCE0E6;line-height:1.42}}
.bvo b{{font:700 11px/1 "JetBrains Mono",monospace;color:var(--mut);margin-right:6px;letter-spacing:.04em}}
body.muted-mode .bvo{{opacity:0.08;filter:blur(4px);user-select:none}}

.spec-drawer{{margin-top:10px;border-top:1px solid var(--rule);padding-top:8px}}
.spec-drawer summary{{font-size:11.5px;color:var(--mut);cursor:pointer;list-style:none}}
.spec-drawer summary::-webkit-details-marker{{display:none}}
.spec-drawer summary::before{{content:"▸ ";color:var(--sky)}}
.spec-drawer[open] summary::before{{content:"▾ "}}
.spec-drawer dl{{display:grid;grid-template-columns:108px 1fr;gap:4px 10px;margin:8px 0 0;font-size:12.5px}}
.spec-drawer dt{{color:#8E96A4;font-size:11px}}
.spec-drawer dd{{margin:0;color:#D0D5DE}}

/* B09 Verified Blender 5.3 Cycles Loupe — HORIZONTAL TOP-TO-BOTTOM PIXEL-LOCKED WIPE */
.b09-stage{{position:absolute;inset:0;background:radial-gradient(ellipse 80% 90% at 50% 45%,#1C2028 0%,#101216 100%);display:flex;align-items:center;justify-content:center;padding:34px 24px 44px}}
.loupe-wrap{{width:86%;height:100%;display:flex;flex-direction:column;gap:5px}}
.loupe-head{{display:flex;justify-content:flex-end;align-items:center;font:600 9.5px/1 "JetBrains Mono",monospace}}
.mono-mut{{color:var(--mut)}}
.wipe-box{{position:relative;flex:1;border-radius:6px;overflow:hidden;border:1px solid #3A404D;background:#0C0D10}}
.wipe-base,.wipe-top{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}}
.wipe-hline{{position:absolute;left:0;right:0;height:2px;background:#F2F3F5;z-index:4;pointer-events:none;box-shadow:0 0 8px rgba(0,0,0,.7)}}
.wipe-pill{{position:absolute;left:12px;font:700 9.5px/1 "JetBrains Mono",monospace;padding:4px 8px;border-radius:4px;background:rgba(11,12,14,.92);white-space:nowrap}}
.pill-t{{bottom:8px;color:var(--sky);border:1px solid rgba(143,198,232,.55)}}
.pill-b{{top:8px;color:var(--chalk);border:1px solid rgba(242,243,245,.45)}}
.wipe-knob{{position:absolute;top:50%;left:45%;transform:translate(-50%,-50%);width:22px;height:22px;border-radius:50%;background:#121417;border:2px solid #F2F3F5;color:#F2F3F5;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700}}
.wipe-range{{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:ns-resize;z-index:6;margin:0}}

/* Split Frames (B10, B11) */
.split-frame{{position:absolute;inset:0;display:flex}}
.split-pane{{position:relative;height:100%;overflow:hidden}}
.split-divider{{width:3px;background:#121417;z-index:4;flex:0 0 3px}}
.blender-pip{{position:absolute;top:10px;right:10px;width:38%;aspect-ratio:16/9;border-radius:6px;overflow:hidden;border:1.5px solid #A8F0C0;box-shadow:0 6px 20px rgba(0,0,0,.65);z-index:5;background:#111}}
.blender-pip img{{width:100%;height:100%;object-fit:cover;object-position:50% 60%;display:block}}
.blender-pip span{{position:absolute;left:4px;bottom:4px;font:700 8px/1 "JetBrains Mono",monospace;background:rgba(12,24,18,.92);color:#A8F0C0;padding:2px 5px;border-radius:3px}}

/* B12 Vertical Hull Split */
.b12-wrap{{position:absolute;inset:0}}
.b12-upper{{clip-path:inset(0 0 52% 0);transform:translateX(3.5%) scale(1.06)}}
.b12-lower{{clip-path:inset(48% 0 0 0);transform:translateX(-1.2%) scale(1.06)}}

/* B13 Crisp Blender 5.3 2-Pane UI Mockup */
.b13-blender{{position:absolute;inset:0;background:#1D1D1D;display:flex;flex-direction:column;font-family:"Source Sans 3",sans-serif}}
.bl-topbar{{height:24px;background:#262626;border-bottom:1px solid #141414;display:flex;align-items:center;gap:7px;padding:0 10px 0 156px;font:600 9px/1 "JetBrains Mono",monospace;color:#B8BCC4}}
.bl-dot{{width:6px;height:6px;border-radius:50%;background:#EA855D}}
.bl-eng{{margin-left:auto;color:#8FC6E8}}
.bl-body{{flex:1;display:flex;min-height:0}}
.bl-view{{flex:1;position:relative;overflow:hidden;background:#121417}}
.bl-view img{{width:100%;height:100%;object-fit:cover;display:block;object-position:35% 50%}}
.bl-node-mini{{position:absolute;left:10px;bottom:56px;background:rgba(28,31,36,.94);border:1.5px solid #EA855D;border-radius:6px;padding:5px 8px;display:flex;align-items:center;gap:7px;box-shadow:0 6px 16px rgba(0,0,0,.6)}}
.bn-title{{font:700 9.5px/1.1 "Source Sans 3",sans-serif;color:#F2F3F5}}
.bn-sub{{font:500 8px/1.2 "JetBrains Mono",monospace;color:#B8BCC4}}
.bl-depth-pill{{position:absolute;right:10px;top:10px;background:rgba(16,18,22,.88);border:1px solid #3A404D;border-radius:5px;padding:4px 8px;font:500 9px/1 "JetBrains Mono",monospace;color:#B8BCC4}}
.bl-depth-pill b{{color:#8FC6E8}}
.bl-panel{{width:38%;background:#262626;border-left:1px solid #121212;padding:5px 9px 42px;display:flex;flex-direction:column;gap:4px;font-size:9px;color:#E2E4E8}}
.bl-tabs{{display:flex;gap:4px;border-bottom:1px solid #383838;padding-bottom:3px;font-weight:700;color:#8E949E}}
.bl-tabs span{{padding:2px 6px;border-radius:3px}}
.bl-tabs span.active{{background:#3A5676;color:#FFFFFF;display:inline-flex;align-items:center;gap:4px}}
.bl-sec{{display:flex;flex-direction:column;gap:3px}}
.bl-sec2{{border-top:1px solid #383838;padding-top:3.5px;opacity:.95}}
.bl-subh{{font:600 8px/1.1 "JetBrains Mono",monospace;color:#B8BCC4}}
.bl-row{{display:flex;justify-content:space-between;background:#363636;padding:2px 6px;border-radius:3px;font-size:8.5px}}
.bl-chk{{display:flex;align-items:center;gap:5px;font-size:8.5px;color:#D6D9DF}}
.ck{{display:inline-flex;width:10px;height:10px;border-radius:2px;background:#3A3A3A;border:1px solid #555;align-items:center;justify-content:center;font-style:normal;font-size:7.5px}}
.ck.on{{background:#4772B3;border-color:#6895D8;color:#fff}}
.bl-btn{{position:relative;margin-top:2px;background:#4772B3;border:1px solid #75A5EB;color:#fff;font-weight:700;font-size:9px;padding:4.5px 6px;border-radius:4px;display:flex;align-items:center;gap:5px;box-shadow:0 0 12px rgba(143,198,232,.35)}}
.bl-speed{{font:500 7.8px/1.1 "JetBrains Mono",monospace;color:#8FC6E8;text-align:left;padding-top:1px}}
.step-num{{display:inline-flex;align-items:center;justify-content:center;width:17px;height:17px;border-radius:50%;background:#8FC6E8;color:#0B0E12;font:800 10px/1 "JetBrains Mono",monospace;flex:0 0 auto}}
.step-num.sm{{width:13px;height:13px;font-size:8.5px;font-style:normal}}
.cursor-svg{{position:absolute;right:14px;top:7px;width:15px;height:15px;filter:drop-shadow(0 2px 3px rgba(0,0,0,.7))}}

/* 9:16 Vertical Short Section */
.section-block{{display:none}}
.section-block.visible{{display:block}}
.short-grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,215px),1fr));gap:20px 16px}}
.scard{{background:var(--el);border:1px solid var(--rule);border-radius:12px;padding:10px}}
.sframe{{position:relative;aspect-ratio:9/16;border-radius:8px;overflow:hidden;background:#0F1115;border:1px solid #2A2E37}}
.sframe .plate,.sframe .ov{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}}
.safe-top,.safe-bot,.safe-right{{position:absolute;z-index:4;pointer-events:none;font:600 8px/1 "JetBrains Mono",monospace;color:rgba(242,243,245,.45);display:flex;align-items:center}}
.safe-top{{top:0;left:0;right:0;height:14%;border-bottom:1px dashed rgba(242,243,245,.26);background:rgba(8,9,10,.34);justify-content:flex-end;align-items:flex-end;padding:0 8px 5px}}
.safe-bot{{bottom:0;left:0;right:0;height:24%;border-top:1px dashed rgba(242,243,245,.26);background:rgba(8,9,10,.42);justify-content:center}}
.safe-right{{top:14%;bottom:24%;right:0;width:16%;border-left:1px dashed rgba(234,133,93,.35);background:rgba(234,133,93,.06);writing-mode:vertical-rl;justify-content:center;color:rgba(234,133,93,.55)}}
.s-cap{{position:absolute;left:7%;right:18%;top:64.5%;z-index:5;text-align:center;font:800 13.5px/1.08 "Bricolage Grotesque",sans-serif;color:#fff;text-shadow:0 2px 6px rgba(0,0,0,.9);background:rgba(11,12,14,.74);padding:5px 7px;border-radius:5px;border:1px solid rgba(255,255,255,.1)}}
.smeta{{display:flex;justify-content:space-between;margin-top:8px;font:11.5px/1.2 "JetBrains Mono",monospace;color:var(--mut)}}
.smeta b{{color:var(--sky)}}
.s-wipe{{position:absolute;inset:0}}
.s-hline{{position:absolute;left:0;right:0;top:48%;height:2px;background:#F2F3F5;z-index:5;box-shadow:0 0 8px rgba(0,0,0,.8)}}
.sh-t,.sh-b{{position:absolute;left:10px;font:700 8.5px/1 "JetBrains Mono",monospace;padding:3px 6px;border-radius:3px;background:rgba(11,12,14,.92)}}
.sh-t{{bottom:6px;color:var(--sky);border:1px solid rgba(143,198,232,.5)}}
.sh-b{{top:6px;color:#fff;border:1px solid rgba(242,243,245,.4)}}
.s-stack{{position:absolute;inset:0;display:flex;flex-direction:column;background:#1A1D22}}
.s-top{{height:42%;overflow:hidden}}.s-top img{{width:100%;height:100%;object-fit:cover;object-position:56% 50%}}
.s-mid{{height:21%;background:#262626;border-top:2px solid #121212;border-bottom:2px solid #121212;display:flex;flex-direction:column;justify-content:center;gap:4px;padding:0 18% 0 10px}}
.sm-step{{font:600 9px/1.1 "JetBrains Mono",monospace;color:#F2F3F5}}
.sm-step b,.sm-tab b,.sm-btn b{{display:inline-flex;width:13px;height:13px;border-radius:50%;background:#8FC6E8;color:#0B0E12;align-items:center;justify-content:center;font-size:8.5px;margin-right:4px}}
.sm-tab{{font:700 9.5px/1.1 "JetBrains Mono",monospace;color:#8FC6E8}}
.sm-btn{{background:#4772B3;border:1px solid #8FC6E8;color:#fff;font:700 10.5px/1 "Source Sans 3",sans-serif;padding:5.5px 6px;border-radius:4px;text-align:left}}

/* Thumbnails + 160px Stress Test */
.thumb-grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:24px}}
.thumb-card{{background:var(--el);border:1px solid var(--rule);border-radius:12px;padding:16px}}
.thumb-frame{{position:relative;aspect-ratio:16/9;border-radius:8px;overflow:hidden;border:1px solid #313640;background:#0F1115}}
.thumb-frame .plate,.thumb-frame .ov{{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}}
.t2-grid{{position:absolute;inset:0;display:grid;grid-template-columns:1fr 1fr}}
.t2-half{{position:relative;overflow:hidden}}
.feed-test{{display:flex;align-items:center;gap:18px;margin-top:14px;padding-top:14px;border-top:1px solid var(--rule)}}
.feed-160{{width:160px;flex:0 0 160px}}
.feed-160 .thumb-frame{{border-radius:4px}}
.feed-meta h4{{margin:0 0 4px;font:700 14px/1.25 "Source Sans 3",sans-serif;color:var(--chalk)}}
.feed-meta p{{margin:0;font:12px/1.35 "JetBrains Mono",monospace;color:var(--mut)}}

/* Delta / Spec table */
table.delta{{width:100%;border-collapse:collapse;background:var(--el);border:1px solid var(--rule);border-radius:10px;overflow:hidden;font-size:13.5px}}
table.delta th,table.delta td{{padding:11px 14px;text-align:left;border-bottom:1px solid var(--rule);vertical-align:top}}
table.delta th{{background:var(--sf);font:700 12px/1.2 "JetBrains Mono",monospace;color:var(--sky);text-transform:uppercase;letter-spacing:.04em}}
table.delta td:first-child{{font-weight:700;color:var(--chalk);width:22%}}

/* Clean Export Sheet Modes (used by Playwright capture) */
body.export-sheet header .tabs,body.export-sheet .spec-drawer{{display:none !important}}
body.export-sheet .wrap{{max-width:none;padding:28px 40px}}
body.export-sheet .grid{{grid-template-columns:repeat(4,1fr);gap:22px 18px}}
body.export-sheet .btitle{{font-size:17px}}
body.export-sheet .bvo{{font-size:13px}}
body.export-sheet .cap-line{{font-size:18px}}
body.export-short .short-grid{{grid-template-columns:repeat(8,1fr);gap:12px}}
body.export-short .wrap{{max-width:none;padding:26px 32px}}
body.export-thumbs .thumb-grid{{grid-template-columns:1fr 1fr}}
body.export-thumbs .wrap{{max-width:none;padding:28px 40px}}
</style>
</head>
<body>
<header>
  <div class="wrap">
    <div class="kicker">Blender Hewn v0.4.9 · Launch Film &amp; Beginner Explainer Storyboard v2</div>
    <h1>20 Million Triangles… or 1 Smooth Tube?</h1>
    <p class="lead">Three.js cinema edition ("The Sculptor's Basalt Stage"): offline Halton-supersampled WebGL2 running Hewn's exact curved ray-march &amp; Object Map math, anchored across every core pillar by verified <b>Blender 5.3 Cycles/EEVEE</b> proof renders and verbatim v0.4.9 UI.</p>
    <div class="pills">
      <span class="pill sky"><b>72.0 s</b> · 14 Beats (16:9)</span>
      <span class="pill sky"><b>36.0 s</b> · 8 Beats (9:16 Native)</span>
      <span class="pill"><b>4 Real Blender 5.3</b> Proof Anchors</span>
      <span class="pill org"><b>8K</b> vs <b>20M</b> tris · <b>2-tri</b> floor</span>
      <span class="pill"><b>−14 LUFS</b> · ≤ −1 dBTP · ~2.5 w/s VO</span>
    </div>
    <div class="tabs" role="tablist">
      <button class="tab active" data-view="flagship">16:9 Flagship (72 s)</button>
      <button class="tab" data-view="short">9:16 Vertical Short (36 s)</button>
      <button class="tab" data-view="thumbs">Thumbnails &amp; 160 px Test</button>
      <button class="tab" data-view="delta">v1 → v2 Audit Delta</button>
      <button class="tab" id="muteToggle">Muted-Only Read Test: OFF</button>
    </div>
    <div class="tl-wrap">
      <nav class="tl" aria-label="Proportional 72-second beat timeline">{timeline_html}</nav>
      <div class="tl-legend">
        <span><i style="background:#5F3223"></i>Hook &amp; Stakes (0:00–0:15)</span>
        <span><i style="background:#224257"></i>In-Engine 3D → STYLE3 Cutaway (0:15–0:33.5)</span>
        <span><i style="background:#2D4B3D"></i>Verified Blender 5.3 Proof &amp; UI (B09 · B13)</span>
        <span><i style="background:#2A394C"></i>2-Tri Contact/Blend &amp; 90° Corners (0:39.5–0:55.5)</span>
        <span><i style="background:#463129"></i>Honest Catch &amp; CTA (0:55.5–1:12)</span>
      </div>
    </div>
  </div>
</header>

<main class="wrap">
  <section id="view-flagship" class="section-block visible">
    <div class="grid">
      {''.join(cards_html)}
    </div>
  </section>

  <section id="view-short" class="section-block">
    <h2 style="margin-bottom:8px;font-size:26px">36.0 s Vertical Short / Reel / TikTok (Native 1080×1920 Three.js Rig)</h2>
    <p style="margin:0 0 20px;color:var(--mut);max-width:78ch">Re-rendered natively at 9:16 (never center-cropped). Notice the <b>90°-rotated vertical ray cutaway</b> (camera firing upward at 0:09.3), source badges seated cleanly below the top-14% danger band, right-16% UI icon clearance, pixel-locked horizontal Blender Cycles wipe, and seamless infinite loop from 0:36 back into 0:00.</p>
    <div class="short-grid">
      {''.join(short_cards_html)}
    </div>
  </section>

  <section id="view-thumbs" class="section-block">
    <h2 style="margin-bottom:8px;font-size:26px">Packaging &amp; 160×90 px Mobile Feed Stress Test</h2>
    <p style="margin:0 0 20px;color:var(--mut);max-width:78ch">Both A/B thumbnails achieve 10:1 figure-ground silhouette contrast against the localized cool slate mist halo, keep bottom-right completely clear of YouTube's duration badge, and fulfill Frame 1–2 within 2.0 seconds.</p>
    <div class="thumb-grid">
      <div class="thumb-card">
        <div class="kicker" style="margin-bottom:8px">THUMBNAIL T1 · RECOMMENDED PRIMARY ("HALF WIREFRAME")</div>
        {thumb_t1}
        <div class="feed-test">
          <div class="feed-160">{thumb_t1}</div>
          <div class="feed-meta">
            <h4>20 Million Triangles… or 1 Smooth Tube? (Free Blender Add-on)</h4>
            <p>160×90 px true mobile feed preview · Instant read: sparse cyan wireframe vs carved rock notch + "SAME MESH?"</p>
          </div>
        </div>
      </div>
      <div class="thumb-card">
        <div class="kicker" style="color:var(--org);margin-bottom:8px">THUMBNAIL T2 · A/B TEST ("SPOT THE FAKE")</div>
        {thumb_t2}
        <div class="feed-test">
          <div class="feed-160">{thumb_t2}</div>
          <div class="feed-meta">
            <h4>This 3D Stone Pillar Is Lying to You (Free Blender Fix)</h4>
            <p>160×90 px true mobile feed preview · Clean bottom-right (duration-badge safe) · Dead-straight orange edge vs carved notch</p>
          </div>
        </div>
      </div>
    </div>
  </section>

  <section id="view-delta" class="section-block">
    <h2 style="margin-bottom:14px;font-size:26px">4-Agent Adversarial Audit: What Changed (v1 → v2)</h2>
    <table class="delta">
      <thead><tr><th>Defect Caught in v1 (storyboard_tree)</th><th>Root Cause Verified in Repo</th><th>Upgrade Shipped in Storyboard v2</th></tr></thead>
      <tbody>
        <tr><td>Hook contradiction &amp; 29 s payoff lag</td><td>P01/P02 used <code>hook_hewn.jpg</code> before P03 cut to plain; wireframe waited until 0:36</td><td>B01 (2 s) opens tight on orbiting backlit rim; B02 fires wireframe scanline at 0:02.0 matching Thumbnail T1</td></tr>
        <tr><td>98,304-quad "smooth tube" credibility killer</td><td><code>scene_tree.py:93</code> built a 196K-tri trunk (only 19.8× lighter than GT)</td><td>Unified verified pair: <b>8K vs 20M triangles</b> (<code>8,316 vs 20,979,708</code> = 2,523×) + <b>2-tri</b> Contact floor</td></tr>
        <tr><td>Weak 22.5 px bark metric &amp; giant bar chart</td><td>Vertical <code>pine_bark</code> + k=2,3,5 lobes gave 22.53 px error (2.8 vs 7.5 px RMS)</td><td>Smooth-curvature quarry stone strata (1–2.9 px accuracy, 10:1 160 px read); bar chart deleted</td></tr>
        <tr><td>8/16 identical diagonal crops + WebGL forest trap</td><td>Unmotivated −24° Dutch roll, sepia soup, cardboard trunks &amp; flat sand floor</td><td>Dark Basalt Sculptor's Stage harmonized 1:1 with <code>STYLE3</code>; zero repeated compositions across 14 beats</td></tr>
        <tr><td>Physically backwards "shadow puppet"</td><td>Mixed left lamp shadow with right camera rays; drew missed ray inside shadow + outward teeth</td><td>Live in-engine 3D → <code>STYLE3</code> cutaway (512-vtx inward carve, synced height map, straight sight-line slips past → see-through)</td></tr>
        <tr><td>Missing v0.4.9 Contact, Blend &amp; 90° Corners</td><td>Sold v0.1.0 silhouette-only POM; ignored <code>module_contact.py</code> &amp; <code>pom_edge</code></td><td>B10 loose river-pebble 2-tri floor + sloped boulder (obeys <code>dot(N,up)&gt;0.35</code> + Object Map <code>s_obj&lt;s</code>); B11 12-tri 90° corner</td></tr>
        <tr><td>Three.js vs. Blender trust &amp; outdated UI</td><td>Risk of "faked in WebGL" backlash; <code>guide_panel.png</code> still showed old <code>SPOM</code> UI</td><td>Explicit source badges, 4 verified <code>BLENDER 5.3</code> proof anchors, verbatim <code>__init__.py</code> v0.4.9 UI</td></tr>
      </tbody>
    </table>
  </section>
</main>

<script>
// Tab switching + Muted-Only test + Interactive B09 Horizontal Pixel-Locked Wipe + Export modes
(function(){{
  const tabs = document.querySelectorAll('.tab[data-view]');
  const views = document.querySelectorAll('.section-block');
  function show(v){{
    tabs.forEach(t => t.classList.toggle('active', t.dataset.view === v));
    views.forEach(s => s.classList.toggle('visible', s.id === 'view-' + v));
  }}
  tabs.forEach(t => t.addEventListener('click', () => show(t.dataset.view)));

  const mt = document.getElementById('muteToggle');
  mt.addEventListener('click', () => {{
    const on = document.body.classList.toggle('muted-mode');
    mt.classList.toggle('mute-on', on);
    mt.textContent = 'Muted-Only Read Test: ' + (on ? 'ON (VO Hidden)' : 'OFF');
  }});

  // Interactive B09 Blender Cycles horizontal top-to-bottom pixel-locked wipe slider
  document.querySelectorAll('.wipe-box').forEach(box => {{
    const rng = box.querySelector('.wipe-range');
    const topImg = box.querySelector('.wipe-top');
    const line = box.querySelector('.wipe-hline');
    rng.addEventListener('input', () => {{
      const v = Number(rng.value);
      topImg.style.clipPath = `inset(0 0 ${{100 - v}}% 0)`;
      line.style.top = v + '%';
    }});
  }});

  // Query-string sheet export modes for Playwright
  const q = new URLSearchParams(location.search);
  const sheet = q.get('sheet');
  if (sheet === 'flagship') {{
    document.body.classList.add('export-sheet');
    show('flagship');
  }} else if (sheet === 'short') {{
    document.body.classList.add('export-sheet', 'export-short');
    show('short');
  }} else if (sheet === 'thumbs') {{
    document.body.classList.add('export-sheet', 'export-thumbs');
    show('thumbs');
  }}
}})();
</script>
</body>
</html>
"""


def render_sheets(html_path: Path):
    from playwright.sync_api import sync_playwright

    url = html_path.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True)
        # 1. Master 4-column 16:9 Flagship Contact Sheet
        page = browser.new_page(viewport={"width": 2200, "height": 1400}, device_scale_factor=1.5)
        page.goto(url + "?sheet=flagship", wait_until="networkidle")
        page.wait_for_timeout(350)
        page.screenshot(path=str(OUT / "storyboard_v2_sheet.jpg"), type="jpeg", quality=92, full_page=True)

        # Individual crisp panel frames (b01..b14)
        for i in range(1, 15):
            el = page.locator(f"#B{i:02d} .frame")
            el.screenshot(path=str(OUT / "panels" / f"b{i:02d}.jpg"), type="jpeg", quality=92)
        page.close()

        # 2. 9:16 Vertical Short Sheet (8 native panels side-by-side)
        page2 = browser.new_page(viewport={"width": 2200, "height": 900}, device_scale_factor=1.5)
        page2.goto(url + "?sheet=short", wait_until="networkidle")
        page2.wait_for_timeout(300)
        page2.screenshot(path=str(OUT / "short_9x16_sheet.jpg"), type="jpeg", quality=92, full_page=True)
        page2.close()

        # 3. Thumbnails + True 160px Stress Test Sheet
        page3 = browser.new_page(viewport={"width": 1680, "height": 980}, device_scale_factor=1.5)
        page3.goto(url + "?sheet=thumbs", wait_until="networkidle")
        page3.wait_for_timeout(300)
        page3.screenshot(path=str(OUT / "thumbnails_stress_test.jpg"), type="jpeg", quality=92, full_page=True)
        page3.close()
        browser.close()
    print("Rendered storyboard_v2_sheet.jpg, short_9x16_sheet.jpg, thumbnails_stress_test.jpg, and panels/b01..b14.jpg")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--artifact", default="", help="Optional path for self-contained standalone HTML artifact")
    ap.add_argument("--no-render", action="store_true")
    args = ap.parse_args()

    out_html = OUT / "index.html"
    out_html.write_text(build_html(inline=False), encoding="utf-8")
    print(f"Wrote {out_html} ({out_html.stat().st_size:,} bytes)")

    if args.artifact:
        art_path = Path(args.artifact)
        art_path.parent.mkdir(parents=True, exist_ok=True)
        art_path.write_text(build_html(inline=True), encoding="utf-8")
        print(f"Wrote standalone artifact {art_path} ({art_path.stat().st_size:,} bytes)")

    if not args.no_render:
        render_sheets(out_html)


if __name__ == "__main__":
    main()
