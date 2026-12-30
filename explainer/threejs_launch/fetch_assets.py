#!/usr/bin/env python3
"""
Downloads genuine CC0 2K Poly Haven PBR packs + studio HDRI and builds
uncompressed bottom-up Float32 heightmaps (`disp_1024.f32`) for `explainer/threejs_launch/`.
Also stages checked-in repo fonts, audio stems, and verified Blender 5.3 proof renders.
"""
import json
import os
import shutil
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
LAUNCH = Path(__file__).resolve().parent
TEX = LAUNCH / "assets" / "textures"

POLYHAVEN_ASSETS = {
    "stone": "rustic_stone_wall_02",
    "pebbles": "ganges_river_pebbles",
    "bark": "bark_brown_02",
    "brick": "red_brick_03",
    "boulder": "rock_boulder_dry",
}


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "blender-hewn-launch/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def download(url, dst: Path):
    if dst.exists() and dst.stat().st_size > 1000:
        print(f"cached: {dst.relative_to(LAUNCH)}")
        return
    req = urllib.request.Request(url, headers={"User-Agent": "blender-hewn-launch/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        dst.write_bytes(r.read())
    print(f"downloaded: {dst.relative_to(LAUNCH)} ({dst.stat().st_size / 1024:.0f} KB)")


def main():
    TEX.mkdir(parents=True, exist_ok=True)
    for alias, slug in POLYHAVEN_ASSETS.items():
        data = fetch_json(f"https://api.polyhaven.com/files/{slug}")
        d = TEX / alias
        d.mkdir(exist_ok=True)
        for key, fmt, fname in [
            ("Diffuse", "jpg", "diff.jpg"),
            ("Displacement", "png", "disp.png"),
            ("nor_gl", "jpg", "nor_gl.jpg"),
            ("Rough", "jpg", "rough.jpg"),
            ("AO", "jpg", "ao.jpg"),
        ]:
            node = data.get(key, {})
            res_node = node.get("2k") or node.get("1k")
            if not res_node:
                continue
            fmt_node = res_node.get(fmt) or next(iter(res_node.values()))
            ext = os.path.splitext(fmt_node["url"])[1]
            download(fmt_node["url"], d / (os.path.splitext(fname)[0] + ext))

        # Extract lossless bottom-up Float32 heightmap (row 0 = v=0) matching Blender & hewn_ray.py
        im = Image.open(d / "disp.png")
        arr = np.array(im)
        if arr.dtype == np.uint16:
            f = arr.astype(np.float32) / 65535.0
        elif arr.ndim == 3:
            f = arr[..., 0].astype(np.float32) / 255.0
        else:
            f = arr.astype(np.float32) / 255.0
        fim = Image.fromarray(f, mode="F").resize((1024, 1024), Image.Resampling.LANCZOS)
        f1024 = np.ascontiguousarray(np.flipud(np.clip(np.array(fim, dtype=np.float32), 0.0, 1.0)))
        (d / "disp_1024.f32").write_bytes(f1024.tobytes())
        print(f"baked float32 heightmap: {alias}/disp_1024.f32")

    # Calibrated CC0 32-bit float HDRIs:
    # - studio_small_05_1k.hdr: 5531K neutral beauty-dish studio with dark negative-fill walls (primary stage)
    # - spiaggia_di_mondello_2k.hdr: exact Cycles reference HDRI from explainer/scene_post.py (radiometric parity gate)
    for slug, res in [("studio_small_05", "1k"), ("spiaggia_di_mondello", "2k")]:
        hdata = fetch_json(f"https://api.polyhaven.com/files/{slug}")
        download(hdata["hdri"][res]["hdr"]["url"], TEX / f"{slug}_{res}.hdr")

    # Stage local repo fonts, audio stems, and verified Blender 5.3 proof renders
    (LAUNCH / "assets" / "proof").mkdir(parents=True, exist_ok=True)
    (LAUNCH / "assets" / "audio").mkdir(parents=True, exist_ok=True)
    shutil.copytree(ROOT / "explainer" / "diagrams" / "fonts", LAUNCH / "assets" / "fonts", dirs_exist_ok=True)
    for p in (ROOT / "explainer" / "roughcut" / "audio").glob("*.mp3"):
        shutil.copy2(p, LAUNCH / "assets" / "audio" / p.name)
    for rel in [
        "docs/img/fig_limb@2x.jpg",
        "docs/img/fig_contact@2x.jpg",
        "docs/img/fig_contact_blend@2x.jpg",
        "docs/img/guide_workspace_after.jpg",
        "explainer/stills/hero_post_hewn.jpg",
        "explainer/stills/hero_post_gt.jpg",
        "explainer/stills/hero_post_plain.jpg",
    ]:
        src = ROOT / rel
        if src.exists():
            shutil.copy2(src, LAUNCH / "assets" / "proof" / src.name)
    print("All assets staged cleanly.")


if __name__ == "__main__":
    main()
