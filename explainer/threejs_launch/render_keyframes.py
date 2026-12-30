#!/usr/bin/env python3
"""
Renders keyframe contact sheets from our LIVE Three.js WebGL2 engine:
  - out/keyframes_16x9_sheet.jpg (all 14 beats + B10 sub-beats + B11b = 16 panels!)
  - out/keyframes_9x16_sheet.jpg (all 8 native 9:16 vertical short beats!)
  - out/keyframes/b01.png .. b14.png (individual full-res frames for visual inspection by our 4 critics!)
  - out/thumb_T1_live.png & out/thumb_T2_live.png (real Three.js WebGL2 thumbnails!)
Also reports exact wall-clock ms/frame with readPixels sync fence for full-movie render planning.
"""
import base64
import functools
import http.server
import json
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

LAUNCH = Path(__file__).resolve().parent
OUT = LAUNCH / "out"
KF = OUT / "keyframes"
KF.mkdir(parents=True, exist_ok=True)

# 16 representative hero moments spanning ALL 14 beats of the 72.0 s 16:9 flagship
SHOTS_16X9 = [
    ("b01",  1.05, "B01 0:01.0 Hook"),
    ("b02",  3.35, "B02 0:03.3 Wireframe Peel"),
    ("b03",  9.40, "B03 0:09.4 Plain POM Edge"),
    ("b04", 13.40, "B04 0:13.4 20M Displaced"),
    ("b05", 17.80, "B05 0:17.8 Slice + Height"),
    ("b06", 22.40, "B06 0:22.4 Usual Paint Air"),
    ("b07", 27.60, "B07 0:27.6 Ray Slips Past"),
    ("b08", 30.90, "B08 0:30.9 See-Through Volley"),
    ("b09", 36.20, "B09 0:36.2 Blender 5.3 Cycles"),
    ("b10a", 41.20, "B10a 0:41.2 Contact Off"),
    ("b10b", 45.20, "B10b 0:45.2 Sunk In"),
    ("b10c", 48.82, "B10c 0:48.8 Blend + 2 Tris"),
    ("b11a", 51.40, "B11a 0:51.4 12-Tri 90° Corner"),
    ("b11b", 53.22, "B11b 0:53.2 Material Wave"),
    ("b12", 57.60, "B12 0:57.6 Honest Catch"),
    ("b13", 63.45, "B13 1:03.4 Blender 5 UI"),
    ("b14", 69.80, "B14 1:09.8 Trio + CTA"),
]

SHOTS_9X16 = [
    ("s01",  0.90, "S01 Hook"),
    ("s02",  3.35, "S02 Wireframe"),
    ("s03",  8.20, "S03 Plain Edge"),
    ("s04", 13.60, "S04 Upward Cutaway"),
    ("s05", 19.80, "S05 Cycles Wipe"),
    ("s06", 29.48, "S06 Contact+2Tri"),
    ("s07", 32.60, "S07 3-Click UI"),
    ("s08", 35.80, "S08 Loop CTA"),
]


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def make_grid(images, cols, pad=18, bg=(12, 14, 18)):
    w, h = images[0].size
    rows = (len(images) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * w + (cols + 1) * pad, rows * h + (rows + 1) * pad), bg)
    for idx, im in enumerate(images):
        r, c = divmod(idx, cols)
        sheet.paste(im, (pad + c * (w + pad), pad + r * (h + pad)))
    return sheet


def main():
    handler = functools.partial(QuietHandler, directory=str(LAUNCH))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    W16, H16 = 1280, 720
    W9, H9 = 720, 1280
    SPP = 4

    timings = []
    errors = []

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
        page = browser.new_page(viewport={"width": W16, "height": H16})
        page.on("console", lambda m: errors.append(f"[{m.type}] {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"[pageerror] {e}"))

        page.goto(f"http://127.0.0.1:{port}/index.html?headless=1&mode=16x9&w={W16}&h={H16}", wait_until="domcontentloaded")
        page.wait_for_function("window.__READY === true", timeout=30000)

        imgs_16 = []
        for tag, t_sec, label in SHOTS_16X9:
            t0 = time.perf_counter()
            res = page.evaluate(f"window.__studio.renderFrame({t_sec}, {SPP}, '16x9')")
            b64 = page.evaluate("window.__studio.getCompositePngBase64()")
            dt = (time.perf_counter() - t0) * 1000.0
            raw = base64.b64decode(b64)
            p = KF / f"{tag}.png"
            p.write_bytes(raw)
            im = Image.open(p).convert("RGB").resize((640, 360), Image.Resampling.LANCZOS)
            imgs_16.append(im)
            timings.append({"tag": tag, "t": t_sec, "render_ms": res["ms"], "total_ms": round(dt, 1)})
            print(f"[16:9] {label:28s} render={res['ms']:6.1f}ms total={dt:6.1f}ms", flush=True)

        # Render live Three.js Thumbnails T1 & T2
        for v in ("T1", "T2"):
            page.set_viewport_size({"width": 1920, "height": 1080})
            page.evaluate(f"window.__studio.renderThumbnail('{v}')")
            b64 = page.evaluate("window.__studio.getCompositePngBase64()")
            (OUT / f"thumb_{v}_live.png").write_bytes(base64.b64decode(b64))
            print(f"[THUMB] Saved out/thumb_{v}_live.png (1920x1080)", flush=True)

        # Switch to native 9:16 portrait short rig
        page.set_viewport_size({"width": W9, "height": H9})
        page.evaluate(f"window.__studio.setViewport({W9}, {H9}, '9x16')")
        imgs_9 = []
        for tag, t_sec, label in SHOTS_9X16:
            t0 = time.perf_counter()
            res = page.evaluate(f"window.__studio.renderFrame({t_sec}, {SPP}, '9x16')")
            b64 = page.evaluate("window.__studio.getCompositePngBase64()")
            dt = (time.perf_counter() - t0) * 1000.0
            p = KF / f"{tag}.png"
            p.write_bytes(base64.b64decode(b64))
            im = Image.open(p).convert("RGB").resize((360, 640), Image.Resampling.LANCZOS)
            imgs_9.append(im)
            print(f"[9:16] {label:28s} render={res['ms']:6.1f}ms total={dt:6.1f}ms", flush=True)

        browser.close()
    server.shutdown()

    make_grid(imgs_16, cols=4).save(OUT / "keyframes_16x9_sheet.jpg", quality=93)
    make_grid(imgs_9, cols=4).save(OUT / "keyframes_9x16_sheet.jpg", quality=93)
    (OUT / "keyframe_timings.json").write_text(json.dumps({"timings": timings, "errors": errors}, indent=2))
    print(f"Done! Errors: {len(errors)}")
    if errors:
        print("\n".join(errors))


if __name__ == "__main__":
    main()
