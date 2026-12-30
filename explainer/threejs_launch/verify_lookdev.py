#!/usr/bin/env python3
"""
Objective External Look-Dev & Radiometric Verification Suite for `explainer/threejs_launch/`.

Runs all 4 external Look-Dev falsification gates:
  1. Neutral Calibration Turntable Gate (Macbeth 24-patch + 18% grey/chrome/roughness/furnace spheres)
  2. Blender 5.3 Cycles Radiometric Parity Gate (`spiaggia_di_mondello` vs `docs/img/fig_limb@2x.jpg`)
  3. Hero-Shot Micro-Contrast, Zero-Wash & Zero-Bloom-Leak Gate (`B01`, `B03`, `B10c`, `B11a`, `B14`, `T1`, `T2`)
     + 6-panel AOV splits (`Albedo`, `Direct Key`, `Diffuse IBL`, `Specular IBL`, `Shadow*AO`, `Beauty`)
     + Blender AgX False Color EV Stop maps
  4. Broadcast FFmpeg RGB Parade Waveform & Vectorscope strip

Outputs diagnostic contact sheets into `out/lookdev/` and machine-readable JSON report `out/lookdev/lookdev_report.json`.
"""
import argparse
import functools
import http.server
import json
import os
import socketserver
import subprocess
import threading
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

LAUNCH = Path(__file__).resolve().parent
ROOT = LAUNCH.parents[1]
OUT = LAUNCH / "out" / "lookdev"
OUT.mkdir(parents=True, exist_ok=True)


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server(directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def sample_box_rgb(arr: np.ndarray, cx: float, cy: float, half: int = 10):
    h, w, _ = arr.shape
    x0 = max(0, int(round(cx)) - half)
    x1 = min(w, int(round(cx)) + half + 1)
    y0 = max(0, int(round(cy)) - half)
    y1 = min(h, int(round(cy)) + half + 1)
    roi = arr[y0:y1, x0:x1, :3]
    return roi.mean(axis=(0, 1))


def roi_metrics(arr: np.ndarray, x0f, y0f, x1f, y1f, mask_fg=False):
    h, w, _ = arr.shape
    roi = arr[int(h * y0f):int(h * y1f), int(w * x0f):int(w * x1f), :3]
    r, g, b = roi[..., 0], roi[..., 1], roi[..., 2]
    luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
    if mask_fg:
        # Exclude pure studio void / bright mist background if requested
        fg = (r + g + b) > 0.015
        if fg.sum() > 200:
            r, g, b, luma = r[fg], g[fg], b[fg], luma[fg]
    p5, p25, p50, p75, p95, p99 = [float(x) for x in np.percentile(luma, [5, 25, 50, 75, 95, 99])]
    rm, gm, bm = float(r.mean()), float(g.mean()), float(b.mean())
    rb = rm / max(bm, 1e-4)
    return {
        "mean_rgb": [round(rm, 4), round(gm, 4), round(bm, 4)],
        "R_over_B": round(rb, 3),
        "p5": round(p5, 4),
        "p25": round(p25, 4),
        "p50": round(p50, 4),
        "p75": round(p75, 4),
        "p95": round(p95, 4),
        "p99": round(p99, 4),
        "iqr": round(p75 - p25, 4),
        "span_p5_p95": round(p95 - p5, 4),
    }


def make_label_bar(im: Image.Image, text: str) -> Image.Image:
    out = im.copy()
    d = ImageDraw.Draw(out)
    d.rectangle([0, 0, min(out.width, 16 + len(text) * 8), 28], fill=(10, 12, 16))
    d.text((8, 7), text, fill=(240, 244, 248))
    return out


def build_ffmpeg_scopes(img_paths: list, labels: list, out_path: Path):
    """Generates broadcast RGB Parade Waveform + Color Vectorscope strip via real FFmpeg filters."""
    tiles = []
    for p, lbl in zip(img_paths, labels):
        wf_p = OUT / f"_wf_{p.stem}.png"
        vs_p = OUT / f"_vs_{p.stem}.png"
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(p),
            "-vf", "scale=640:360,format=gbrp,waveform=filter=lowpass:display=parade:components=7:graticule=green:flags=numbers,format=rgb24,scale=640:320",
            "-frames:v", "1", str(wf_p)
        ], check=True)
        subprocess.run([
            "ffmpeg", "-y", "-v", "error", "-i", str(p),
            "-vf", "scale=640:360,format=yuv444p,vectorscope=mode=color3:envelope=instant:graticule=green,format=rgb24,scale=320:320",
            "-frames:v", "1", str(vs_p)
        ], check=True)
        src = Image.open(p).convert("RGB").resize((568, 320), Image.Resampling.LANCZOS)
        wf = Image.open(wf_p).convert("RGB").resize((640, 320), Image.Resampling.LANCZOS)
        vs = Image.open(vs_p).convert("RGB").resize((320, 320), Image.Resampling.LANCZOS)
        row = Image.new("RGB", (568 + 640 + 320, 320), (10, 12, 16))
        row.paste(make_label_bar(src, f"{lbl} · Beauty"), (0, 0))
        row.paste(make_label_bar(wf, "FFmpeg RGB Parade (0-100 IRE)"), (568, 0))
        row.paste(make_label_bar(vs, "FFmpeg Vectorscope (BT.709)"), (568 + 640, 0))
        tiles.append(row)
        wf_p.unlink(missing_ok=True)
        vs_p.unlink(missing_ok=True)

    sheet = Image.new("RGB", (tiles[0].width, tiles[0].height * len(tiles)), (10, 12, 16))
    for i, r in enumerate(tiles):
        sheet.paste(r, (0, i * r.height))
    sheet.save(out_path, quality=92)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exposure", type=float, default=None, help="Override studioConfig.exposure")
    ap.add_argument("--ibl", type=float, default=None, help="Override studioConfig.iblIntensity")
    ap.add_argument("--key", type=float, default=None, help="Override studioConfig.keyScale")
    ap.add_argument("--look", type=float, default=None, help="Override studioConfig.agxLook")
    ap.add_argument("--spp", type=int, default=4)
    args = ap.parse_args()

    httpd, port = start_server(LAUNCH)
    base_url = f"http://127.0.0.1:{port}"
    report = {"gates": {}, "ibl_stats": {}, "calibration": {}, "cycles_parity": {}, "heroes": {}}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=[
                "--use-gl=angle",
                "--use-angle=swiftshader-webgl",
                "--enable-webgl",
                "--enable-unsafe-swiftshader",
                "--ignore-gpu-blocklist",
                "--no-sandbox",
            ],
        )
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.on("pageerror", lambda e: print("PAGEERROR:", e))
        page.on("console", lambda m: print("CONSOLE:", m.text) if m.type == "error" else None)

        # ================================================================
        # GATE 1 & GATE 2: Calibration Turntable + Cycles Parity Harness
        # ================================================================
        page.goto(f"{base_url}/lookdev_calibrate.html", wait_until="networkidle")
        page.wait_for_function("window.__calibReady === true", timeout=60000)
        stats = page.evaluate("window.__calib.getStats()")
        report["ibl_stats"] = stats
        print("Studio HDRI stats:", json.dumps(stats["studio"]))
        print("Mondello HDRI stats:", json.dumps(stats["mondello"]))

        # Read calibrated studioConfig defaults (sculpted negative-fill studio) or CLI overrides
        cal_exp = args.exposure if args.exposure is not None else 0.56
        cal_ibl = args.ibl if args.ibl is not None else 0.36
        cal_key = args.key if args.key is not None else 1.25
        cal_look = args.look if args.look is not None else 1.0

        # 1a. Calibration Beauty
        cal_info = page.evaluate(
            f"window.__calib.renderCalibration({{exposure:{cal_exp}, iblIntensity:{cal_ibl}, keyScale:{cal_key}, agxLook:{cal_look}, debugMode:0, spp:{args.spp}}})"
        )
        cal_beauty_path = OUT / "calib_turntable.png"
        page.locator("#c").screenshot(path=str(cal_beauty_path))

        # 1b. Calibration False Color EV
        page.evaluate(
            f"window.__calib.renderCalibration({{exposure:{cal_exp}, iblIntensity:{cal_ibl}, keyScale:{cal_key}, agxLook:{cal_look}, debugMode:1, spp:2}})"
        )
        cal_fc_path = OUT / "calib_false_color.png"
        page.locator("#c").screenshot(path=str(cal_fc_path))

        cal_arr = np.asarray(Image.open(cal_beauty_path).convert("RGB"), dtype=np.float32) / 255.0
        neutral_patches = [pt for pt in cal_info["patches"] if pt["row"] == 3]
        neutral_names = ["White", "N8", "N6.5", "N5_18pct", "N3.5", "N2_Black"]
        neutral_meas = {}
        max_chroma_err = 0.0
        for name, pt in zip(neutral_names, neutral_patches):
            rgb = sample_box_rgb(cal_arr, pt["x"], pt["y"], half=9)
            luma = float(0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2])
            chroma = abs(float(rgb[0]) - float(rgb[2])) / max(float(rgb[1]), 1e-4)
            if name in ("White", "N8", "N6.5", "N5_18pct"):
                max_chroma_err = max(max_chroma_err, chroma)
            neutral_meas[name] = {
                "rgb": [round(float(x), 4) for x in rgb],
                "luma": round(luma, 4),
                "abs_R_minus_B_over_G": round(chroma, 4),
            }

        # Sample lit midtone of 18% grey sphere (shifted slightly toward key light)
        gc = cal_info["greyCenter"]
        grey_lit = sample_box_rgb(cal_arr, gc["x"] + 26, gc["y"] - 20, half=10)
        grey_lit_luma = float(0.2126 * grey_lit[0] + 0.7152 * grey_lit[1] + 0.0722 * grey_lit[2])
        grey_lit_chroma = abs(float(grey_lit[0]) - float(grey_lit[2])) / max(float(grey_lit[1]), 1e-4)

        # Sample dark shadow anchor on the black chart board border (0.008 linear albedo)
        n2_pt = neutral_patches[-1]
        dark_border = sample_box_rgb(cal_arr, n2_pt["x"] + 40, n2_pt["y"] + 40, half=4)
        dark_border_luma = float(0.2126 * dark_border[0] + 0.7152 * dark_border[1] + 0.0722 * dark_border[2])

        n5_luma = neutral_meas["N5_18pct"]["luma"]
        n2_luma = neutral_meas["N2_Black"]["luma"]
        n_lumas = [neutral_meas[k]["luma"] for k in neutral_names]
        monotonic = all(n_lumas[i] > n_lumas[i + 1] for i in range(len(n_lumas) - 1))

        gate1_pass = (
            max_chroma_err < 0.05
            and grey_lit_chroma < 0.05
            and (0.43 <= n5_luma <= 0.51 or 0.43 <= grey_lit_luma <= 0.51)
            and n2_luma <= 0.21
            and dark_border_luma <= 0.07
            and monotonic
        )
        report["calibration"] = {
            "neutral_patches": neutral_meas,
            "grey_sphere_lit": {"rgb": [round(float(x), 4) for x in grey_lit], "luma": round(grey_lit_luma, 4), "chroma": round(grey_lit_chroma, 4)},
            "dark_border_luma": round(dark_border_luma, 4),
            "max_neutral_chroma_err": round(max_chroma_err, 4),
            "monotonic": monotonic,
        }
        report["gates"]["gate1_calibration"] = gate1_pass
        print(f"GATE 1 (Calibration): {'PASS' if gate1_pass else 'FAIL'} | N5={n5_luma:.3f} GreySphere={grey_lit_luma:.3f} N2={n2_luma:.3f} Border={dark_border_luma:.3f} maxChroma={max_chroma_err:.4f} sphereChroma={grey_lit_chroma:.4f}")

        # Build side-by-side Calibration Sheet (Beauty + False Color)
        im_cb = Image.open(cal_beauty_path).convert("RGB")
        im_cf = Image.open(cal_fc_path).convert("RGB")
        cw, ch = im_cb.size
        cal_sheet = Image.new("RGB", (cw * 2, ch))
        cal_sheet.paste(make_label_bar(im_cb, f"Calibration Turntable · studio_small_05 Auto-D65 · N5={n5_luma:.3f} Chroma={max_chroma_err:.4f}"), (0, 0))
        cal_sheet.paste(make_label_bar(im_cf, "Blender AgX False Color EV Stop Map (Green = 0 EV / 18% Middle Grey)"), (cw, 0))
        cal_sheet.save(OUT / "calibration_sheet.jpg", quality=92)

        # 2. Cycles Radiometric Parity (`spiaggia_di_mondello` + `rustic_stone_wall_02` vs `explainer/stills/hero_post_hewn.jpg`)
        # Exact `scene_post.py:45,50,225,1130-1131` & `module_pom.py:950,1272`: 1.5m tile, HDRI_VIEW_U=0.205, AgX - Medium High Contrast, -0.5 EV!
        par_info = page.evaluate(f"window.__calib.renderCyclesParity({{targetSunAz: 0.6538, exposureEv: -0.50, agxLook: 1.0, cavityStrength: 0.0, spp: {args.spp}}})")
        par_path = OUT / "cycles_parity_threejs.png"
        page.locator("#c").screenshot(path=str(par_path))
        par_arr = np.asarray(Image.open(par_path).convert("RGB"), dtype=np.float32) / 255.0

        cy_ref_path = ROOT / "explainer" / "stills" / "hero_post_hewn.jpg"
        cy_arr = np.asarray(Image.open(cy_ref_path).convert("RGB"), dtype=np.float32) / 255.0
        ch_r, cw_r, _ = cy_arr.shape
        # Exact post body ROI in hero_post_hewn.jpg: x=0.40..0.60, y=0.12..0.82
        cy_roi = cy_arr[int(ch_r * 0.12):int(ch_r * 0.82), int(cw_r * 0.40):int(cw_r * 0.60), :3]
        cy_r, cy_g, cy_b = cy_roi[..., 0], cy_roi[..., 1], cy_roi[..., 2]
        cy_luma = 0.2126 * cy_r + 0.7152 * cy_g + 0.0722 * cy_b
        cy_rb = float(cy_r.mean() / max(cy_b.mean(), 1e-4))
        cy_p5, cy_p50, cy_p95 = [float(x) for x in np.percentile(cy_luma, [5, 50, 95])]
        cy_span = cy_p95 - cy_p5

        # Centered Three.js parity cylinder ROI (at z=2.05, post spans x=0.40..0.60)
        tj_m = roi_metrics(par_arr, 0.40, 0.12, 0.60, 0.88)
        rb_diff = abs(tj_m["R_over_B"] - cy_rb)
        span_rel_diff = abs(tj_m["span_p5_p95"] - cy_span) / max(cy_span, 1e-4)
        luma_diff = abs(tj_m["p50"] - cy_p50)
        gate2_pass = (rb_diff < 0.15) and (span_rel_diff < 0.15) and (luma_diff < 0.08)
        report["cycles_parity"] = {
            "reference_file": "explainer/stills/hero_post_hewn.jpg",
            "cycles_ref": {"R_over_B": round(cy_rb, 3), "p5": round(cy_p5, 4), "p50": round(cy_p50, 4), "p95": round(cy_p95, 4), "span": round(cy_span, 4)},
            "threejs_parity": tj_m,
            "abs_RB_diff": round(rb_diff, 4),
            "rel_span_diff": round(span_rel_diff, 4),
            "abs_p50_diff": round(luma_diff, 4),
        }
        report["gates"]["gate2_cycles_parity"] = gate2_pass
        print(f"GATE 2 (Cycles Parity): {'PASS' if gate2_pass else 'FAIL'} | Cycles R/B={cy_rb:.2f} p50={cy_p50:.3f} span={cy_span:.3f} vs Three.js R/B={tj_m['R_over_B']:.2f} p50={tj_m['p50']:.3f} span={tj_m['span_p5_p95']:.3f}")

        # Save side-by-side Cycles A/B comparison (matched center post crop)
        cy_im = Image.open(cy_ref_path).crop((420, 0, 1500, 1080)).resize((720, 720), Image.Resampling.LANCZOS)
        tj_im = Image.open(par_path).crop((280, 0, 1000, 720)).resize((720, 720), Image.Resampling.LANCZOS)
        ab = Image.new("RGB", (1440, 720))
        ab.paste(make_label_bar(cy_im, f"Blender 5.3 Cycles (hero_post_hewn.jpg) · R/B={cy_rb:.2f} p50={cy_p50:.3f} span={cy_span:.3f}"), (0, 0))
        ab.paste(make_label_bar(tj_im, f"Three.js Hewn + Mondello HDRI + OCIO AgX · R/B={tj_m['R_over_B']:.2f} p50={tj_m['p50']:.3f} span={tj_m['span_p5_p95']:.3f}"), (720, 0))
        ab.save(OUT / "cycles_parity_ab.jpg", quality=92)

        # ================================================================
        # GATE 3: Hero Shots + AOV Splits + False Color + Zero-Bloom-Leak
        # ================================================================
        page.set_viewport_size({"width": 1280, "height": 720})
        page.goto(f"{base_url}/index.html?headless=1&mode=16x9&w=1280&h=720&glScale=1.0", wait_until="networkidle")
        page.wait_for_function("window.__READY === true", timeout=60000)

        cfg = {}
        if args.exposure is not None: cfg["exposure"] = args.exposure
        if args.ibl is not None: cfg["iblIntensity"] = args.ibl
        if args.key is not None: cfg["keyScale"] = args.key
        if args.look is not None: cfg["agxLook"] = args.look
        if cfg:
            page.evaluate(f"window.__studio.setStudioConfig({json.dumps(cfg)})")

        hero_specs = [
            # name, t_or_thumb, roi (x0,y0,x1,y1), check_rb_sandstone
            ("B01_col", 1.2, (0.14, 0.12, 0.48, 0.88), True),
            ("B03_col", 6.2, (0.16, 0.12, 0.50, 0.88), True),
            ("B10c_boulder", 47.0, (0.28, 0.34, 0.72, 0.82), False),
            ("B11a_left", 50.6, (0.18, 0.12, 0.56, 0.86), True),
            ("B11a_right", 50.6, (0.64, 0.12, 0.80, 0.86), True),
            ("B14_trio", 70.5, (0.44, 0.15, 0.90, 0.88), False),
            ("T1_thumb", "T1", (0.36, 0.12, 0.62, 0.88), True),
            ("T2_thumb", "T2", (0.58, 0.12, 0.90, 0.88), True),
        ]

        captured_paths = {}
        fc_paths = {}
        scope_imgs = []
        scope_lbls = []
        gate3_ok = True

        for name, spec, roi, is_sandstone in hero_specs:
            base_key = "B11a_corner" if name.startswith("B11a_") else name
            if base_key not in captured_paths:
                p_beauty = OUT / f"hero_{base_key}.png"
                p_fc = OUT / f"fc_{base_key}.png"
                if isinstance(spec, str):
                    page.evaluate(f"window.__studio.renderThumbnail('{spec}', {{spp:{args.spp}, glScale:0.6667, hideHud:true}})")
                    page.locator("#glCanvas").screenshot(path=str(p_beauty))
                    page.evaluate(f"window.__studio.renderThumbnail('{spec}', {{spp:2, glScale:0.6667, debugMode:1, hideHud:true}})")
                    page.locator("#glCanvas").screenshot(path=str(p_fc))
                    # Restore 1280x720 viewport
                    page.evaluate("window.__studio.setViewport(1280, 720, '16x9', 1.0)")
                else:
                    page.evaluate(f"window.__studio.renderDiagnostic({spec}, {{spp:{args.spp}, debugMode:0, hideHud:true}})")
                    page.locator("#glCanvas").screenshot(path=str(p_beauty))
                    page.evaluate(f"window.__studio.renderDiagnostic({spec}, {{spp:2, debugMode:1, hideHud:true}})")
                    page.locator("#glCanvas").screenshot(path=str(p_fc))
                captured_paths[base_key] = p_beauty
                fc_paths[base_key] = p_fc
                if base_key in ("B01_col", "B03_col", "B10c_boulder", "B11a_corner", "B14_trio"):
                    scope_imgs.append(p_beauty)
                    scope_lbls.append(base_key)

            arr = np.asarray(Image.open(captured_paths[base_key]).convert("RGB"), dtype=np.float32) / 255.0
            m = roi_metrics(arr, *roi)
            checks = {
                "p5_dark_ok": m["p5"] <= 0.065,
                "iqr_ok": m["iqr"] >= 0.14 if name != "B14_trio" else True,
                "p99_noclip_ok": m["p99"] <= 0.90,
            }
            if is_sandstone:
                checks["rb_natural_ok"] = 1.35 <= m["R_over_B"] <= 1.85
            m["checks"] = checks
            m["pass"] = all(checks.values())
            if not m["pass"]:
                gate3_ok = False
            report["heroes"][name] = m
            print(f"  {name:13s} R/B={m['R_over_B']:.2f} p5={m['p5']:.3f} p25={m['p25']:.3f} p50={m['p50']:.3f} p75={m['p75']:.3f} p99={m['p99']:.3f} IQR={m['iqr']:.3f} -> {'PASS' if m['pass'] else 'FAIL'} {checks}")

        # Bloom-Leak Test on B03_col & B11a_corner (bloomStrength=0.16 vs 0.0)
        bloom_deltas = {}
        for bname, bt, broi in [("B03_col", 6.2, (0.16, 0.12, 0.50, 0.88)), ("B11a_corner", 50.6, (0.18, 0.12, 0.80, 0.86))]:
            p_on = OUT / f"_bl_on_{bname}.png"
            p_off = OUT / f"_bl_off_{bname}.png"
            page.evaluate(f"window.__studio.renderDiagnostic({bt}, {{spp:2, bloomStrength:0.16, grainAmount:0.0, hideHud:true}})")
            page.locator("#glCanvas").screenshot(path=str(p_on))
            page.evaluate(f"window.__studio.renderDiagnostic({bt}, {{spp:2, bloomStrength:0.0, grainAmount:0.0, hideHud:true}})")
            page.locator("#glCanvas").screenshot(path=str(p_off))
            a_on = np.asarray(Image.open(p_on).convert("RGB"), dtype=np.float32) / 255.0
            a_off = np.asarray(Image.open(p_off).convert("RGB"), dtype=np.float32) / 255.0
            h, w, _ = a_on.shape
            x0, y0, x1, y1 = int(w * broi[0]), int(h * broi[1]), int(w * broi[2]), int(h * broi[3])
            delta = float(np.abs(a_on[y0:y1, x0:x1] - a_off[y0:y1, x0:x1]).mean())
            max_delta = float(np.abs(a_on[y0:y1, x0:x1] - a_off[y0:y1, x0:x1]).max())
            bloom_deltas[bname] = {"mean_delta_pct": round(delta * 100.0, 4), "max_delta_pct": round(max_delta * 100.0, 4)}
            if delta * 100.0 >= 0.5:
                gate3_ok = False
            p_on.unlink(missing_ok=True)
            p_off.unlink(missing_ok=True)

        report["bloom_leak"] = bloom_deltas
        report["gates"]["gate3_heroes_and_bloom"] = gate3_ok
        print("Bloom leak deltas (%):", bloom_deltas)

        # Build 6-Panel AOV Split Sheets for B03_col and B11a_corner
        for aname, at in [("B03_col", 6.2), ("B11a_corner", 50.6)]:
            aov_panels = []
            for aov_id, dbg, lbl in [
                (1, 2, "AOV 1 · Raw Linear Albedo"),
                (2, 0, "AOV 2 · Direct Key Only (Shadowed)"),
                (3, 0, "AOV 3 · Diffuse IBL (L2 SH)"),
                (4, 0, "AOV 4 · Specular IBL (PMREM + Lagarde AO)"),
                (5, 2, "AOV 5 · Relief Shadow * AO Mask"),
                (0, 0, "Final · Blender OCIO AgX"),
            ]:
                p_tmp = OUT / f"_aov_{aname}_{aov_id}.png"
                page.evaluate(f"window.__studio.renderDiagnostic({at}, {{spp:2, aovMode:{aov_id}, debugMode:{dbg}, bloomStrength:0.0, hideHud:true}})")
                page.locator("#glCanvas").screenshot(path=str(p_tmp))
                im = Image.open(p_tmp).convert("RGB").resize((640, 360), Image.Resampling.LANCZOS)
                aov_panels.append(make_label_bar(im, f"{aname} | {lbl}"))
                p_tmp.unlink(missing_ok=True)
            sheet = Image.new("RGB", (640 * 3, 360 * 2))
            for i, im in enumerate(aov_panels):
                sheet.paste(im, ((i % 3) * 640, (i // 3) * 360))
            sheet.save(OUT / f"aov_sheet_{aname}.jpg", quality=92)

        # Build Hero Beauty + False Color Contact Sheet
        hero_keys = ["B01_col", "B03_col", "B10c_boulder", "B11a_corner", "B14_trio", "T1_thumb", "T2_thumb"]
        grid = Image.new("RGB", (640 * 2, 360 * len(hero_keys)))
        for idx, k in enumerate(hero_keys):
            b_im = Image.open(captured_paths[k]).convert("RGB").resize((640, 360), Image.Resampling.LANCZOS)
            f_im = Image.open(fc_paths[k]).convert("RGB").resize((640, 360), Image.Resampling.LANCZOS)
            grid.paste(make_label_bar(b_im, f"{k} · Beauty (Studio 5531K IBL + OCIO AgX)"), (0, idx * 360))
            grid.paste(make_label_bar(f_im, f"{k} · AgX False Color EV"), (640, idx * 360))
        grid.save(OUT / "hero_lookdev_sheet.jpg", quality=92)

        browser.close()

    httpd.shutdown()

    # ================================================================
    # GATE 4: Broadcast FFmpeg RGB Parade + Vectorscope Diagnostic Strip
    # ================================================================
    build_ffmpeg_scopes(scope_imgs, scope_lbls, OUT / "scopes_strip.jpg")
    report["gates"]["gate4_scopes_generated"] = (OUT / "scopes_strip.jpg").exists()

    (OUT / "lookdev_report.json").write_text(json.dumps(report, indent=2))
    print("\nSaved Look-Dev report and sheets to:", OUT)
    all_pass = all(report["gates"].values())
    print("OVERALL GATES:", report["gates"], "->", "ALL PASS" if all_pass else "NEEDS CALIBRATION")


if __name__ == "__main__":
    main()
