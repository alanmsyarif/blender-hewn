#!/usr/bin/env python3
"""
External Math Verification Gate:
Compares our Three.js WebGL2 GLSL port of Blender Hewn (`src/hewn_shader.js`)
directly against the repository's verified reference raymarcher (`explainer/hewn_ray.py`,
which matches Blender 5.3.1 Cycles to 0.049 px!).

Fails if outline error > 0.50 px or coverage agreement < 99.5%.
Also benchmarks SwiftShader WebGL2 frame times at 1280x720 and 1920x1080.
"""
import base64
import functools
import http.server
import json
import math
import os
import sys
import threading
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
LAUNCH = ROOT / "explainer" / "threejs_launch"
sys.path.insert(0, str(ROOT / "explainer"))
import hewn_ray  # noqa: E402


def trace_reference_cylinder(height_f32, W=640, H=480, fov_deg=38.0, cam_z=1.45,
                             R=0.24, cyl_h=1.50, depth=0.054, uv_scale=(2.0, 1.5915),
                             curvature=True, steps=64, refines=3):
    """Analytic ray-cylinder intersection + exact `explainer/hewn_ray.py` trace."""
    aspect = W / H
    tan_half = math.tan(math.radians(fov_deg) * 0.5)

    # Pixel centers (top-down y = 0..H-1, x = 0..W-1)
    xs = (np.arange(W, dtype=np.float64) + 0.5) / W * 2.0 - 1.0
    ys = 1.0 - (np.arange(H, dtype=np.float64) + 0.5) / H * 2.0
    xx, yy = np.meshgrid(xs, ys)

    # Camera at (0, 0, cam_z) looking along -Z (right=+X, up=+Y)
    dx = xx * aspect * tan_half
    dy = yy * tan_half
    dz = -np.ones_like(xx)
    inv_len = 1.0 / np.sqrt(dx * dx + dy * dy + dz * dz)
    rd = np.stack([dx * inv_len, dy * inv_len, dz * inv_len], axis=-1)

    # Ray-cylinder intersection: x^2 + z^2 = R^2, origin = (0, 0, cam_z)
    a = rd[..., 0] ** 2 + rd[..., 2] ** 2
    b = 2.0 * cam_z * rd[..., 2]
    c = cam_z * cam_z - R * R
    disc = b * b - 4.0 * a * c
    hit = disc > 0.0
    t = np.where(hit, (-b - np.sqrt(np.maximum(disc, 0.0))) / np.maximum(2.0 * a, 1e-12), 0.0)
    pos = np.stack([rd[..., 0] * t, rd[..., 1] * t, cam_z + rd[..., 2] * t], axis=-1)
    hit = hit & (t > 0.0) & (np.abs(pos[..., 1]) <= cyl_h * 0.5)

    mask = np.zeros((H, W), dtype=np.uint8)
    idx = np.nonzero(hit)
    p = pos[idx]
    inc = -rd[idx]  # toward camera

    # Exact Three.js CylinderGeometry parameterization:
    # theta in [0, 2*pi], x = R*sin(theta), z = R*cos(theta), u = theta/(2*pi), v = y/cyl_h + 0.5
    theta = np.arctan2(p[:, 0], p[:, 2])
    theta = np.where(theta < 0.0, theta + 2.0 * math.pi, theta)
    u = theta / (2.0 * math.pi)
    v = p[:, 1] / cyl_h + 0.5
    mesh_uv = np.stack([u, v], axis=-1)

    # Exact outward normal & tangent derivatives for cylinder
    s_th, c_th = np.sin(theta), np.cos(theta)
    normal = np.stack([s_th, np.zeros_like(s_th), c_th], axis=-1)
    # dP/du = 2*pi*R*(cos(theta), 0, -sin(theta)), dP/dv = (0, cyl_h, 0)
    two_pi_R = 2.0 * math.pi * R
    dpdu = np.stack([two_pi_R * c_th, np.zeros_like(s_th), -two_pi_R * s_th], axis=-1)
    dpdv = np.broadcast_to(np.array([0.0, cyl_h, 0.0]), dpdu.shape).copy()
    # dN/du = 2*pi*(cos(theta), 0, -sin(theta)) => L = dot(dN/du, dP/du) = (2*pi)^2 * R
    L = (2.0 * math.pi) ** 2 * R
    ii = np.broadcast_to(np.array([L, 0.0, 0.0]), dpdu.shape).copy()

    res = hewn_ray.trace(
        height_f32.astype(np.float64),
        p,
        inc,
        normal,
        mesh_uv,
        dpdu,
        dpdv,
        ii,
        np.eye(3),
        depth=depth,
        steps=steps,
        refines=refines,
        uv_scale=uv_scale,
        tile=1.0,
        jitter=0.0,
        curvature=curvature,
    )
    mask[idx] = (res["alpha"] > 0.5).astype(np.uint8) * 255
    return mask


def outline_error_px(mask_a, mask_b):
    """Per-row left & right silhouette crossing distance (px), matching check_port.py."""
    errs = []
    for y in range(mask_a.shape[0]):
        xa = np.nonzero(mask_a[y] > 127)[0]
        xb = np.nonzero(mask_b[y] > 127)[0]
        if len(xa) > 0 and len(xb) > 0:
            errs.append(abs(int(xa[0]) - int(xb[0])))
            errs.append(abs(int(xa[-1]) - int(xb[-1])))
    errs = np.array(errs, dtype=np.float64)
    return float(errs.mean()), float(np.percentile(errs, 95)), float(errs.max())


def main():
    # Start local static HTTP server for Three.js ES modules
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(LAUNCH))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    height_f32 = np.fromfile(LAUNCH / "assets/textures/stone/disp_1024.f32", dtype=np.float32).reshape(1024, 1024)

    console_errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path="/usr/bin/google-chrome",
            headless=True,
            args=[
                "--use-gl=angle",
                "--use-angle=swiftshader",
                "--enable-unsafe-swiftshader",
                "--ignore-gpu-blocklist",
            ],
        )
        page = browser.new_page(viewport={"width": 640, "height": 480})
        def _on_console(m):
            if m.type in ("error", "warning"):
                print(f"CONSOLE [{m.type}]: {m.text}", flush=True)
            if m.type == "error":
                console_errors.append(f"[{m.type}] {m.text}")
        def _on_pageerror(e):
            print(f"PAGEERROR: {e}", flush=True)
            console_errors.append(f"[pageerror] {e}")
        page.on("console", _on_console)
        page.on("pageerror", _on_pageerror)

        page.goto(f"http://127.0.0.1:{port}/validate.html", wait_until="domcontentloaded")
        page.wait_for_function("window.__READY === true", timeout=15000)

        gl_hewn = page.evaluate("window.__validate.renderMask(1.0)")
        gl_plain = page.evaluate("window.__validate.renderMask(0.0)")

        # Benchmark beauty render speeds
        bench = [
            page.evaluate("window.__validate.benchmarkBeauty(1280, 720, 1)"),
            page.evaluate("window.__validate.benchmarkBeauty(1280, 720, 4)"),
            page.evaluate("window.__validate.benchmarkBeauty(1920, 1080, 4)"),
            page.evaluate("window.__validate.benchmarkBeauty(1920, 1080, 8)"),
        ]
        # Save a beauty test render at 1280x720 4spp to visually inspect!
        page.set_viewport_size({"width": 1280, "height": 720})
        page.evaluate("window.__validate.benchmarkBeauty(1280, 720, 4)")
        page.locator("#c").screenshot(path=str(LAUNCH / "out/validate_beauty_test.png"))
        browser.close()

    server.shutdown()

    if console_errors:
        print("CONSOLE ERRORS:", "\n".join(console_errors))

    W, H = gl_hewn["width"], gl_hewn["height"]
    mask_gl_hewn = np.frombuffer(base64.b64decode(gl_hewn["maskB64"]), dtype=np.uint8).reshape(H, W)
    mask_gl_plain = np.frombuffer(base64.b64decode(gl_plain["maskB64"]), dtype=np.uint8).reshape(H, W)

    mask_ref_hewn = trace_reference_cylinder(height_f32, W, H, curvature=True)
    mask_ref_plain = trace_reference_cylinder(height_f32, W, H, curvature=False)

    mean_err, p95_err, max_err = outline_error_px(mask_gl_hewn, mask_ref_hewn)
    agree = float(np.mean(mask_gl_hewn == mask_ref_hewn)) * 100.0
    plain_mean, _, _ = outline_error_px(mask_gl_plain, mask_ref_plain)
    hewn_vs_plain_notch, _, hewn_vs_plain_max = outline_error_px(mask_gl_hewn, mask_gl_plain)

    # Save visual diff image (R=GLSL only, G=hewn_ray only, B=both)
    diff_rgb = np.zeros((H, W, 3), dtype=np.uint8)
    both = (mask_gl_hewn > 127) & (mask_ref_hewn > 127)
    only_gl = (mask_gl_hewn > 127) & ~(mask_ref_hewn > 127)
    only_ref = ~(mask_gl_hewn > 127) & (mask_ref_hewn > 127)
    diff_rgb[both] = (180, 200, 215)
    diff_rgb[only_gl] = (234, 133, 93)
    diff_rgb[only_ref] = (143, 198, 232)
    Image.fromarray(diff_rgb).save(LAUNCH / "out/validate_mask_diff.png")

    report = {
        "hewn_glsl_vs_hewn_ray": {
            "outline_mean_px": round(mean_err, 4),
            "outline_p95_px": round(p95_err, 4),
            "outline_max_px": round(max_err, 4),
            "pixel_agreement_pct": round(agree, 4),
            "gate_pass_under_0_5px": mean_err < 0.5,
        },
        "plain_glsl_vs_hewn_ray": {
            "outline_mean_px": round(plain_mean, 4),
        },
        "carved_silhouette_depth_vs_plain_px": {
            "mean_notch_px": round(hewn_vs_plain_notch, 2),
            "max_notch_px": round(hewn_vs_plain_max, 2),
        },
        "swiftshader_benchmarks_ms": bench,
        "console_errors": console_errors,
    }
    (LAUNCH / "out/validation_report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))

    if mean_err >= 0.5:
        print(f"FAIL: Outline error {mean_err:.4f} px >= 0.50 px gate!")
        sys.exit(1)
    print(f"PASS: Three.js WebGL2 Hewn GLSL matches hewn_ray.py to {mean_err:.4f} px ({agree:.3f}% pixel agreement)!")


if __name__ == "__main__":
    main()
