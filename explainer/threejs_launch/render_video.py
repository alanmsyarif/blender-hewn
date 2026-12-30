#!/usr/bin/env python3
"""
Resumable Multi-Core Offline Cinema Renderer for Blender Hewn Three.js Launch Film.

Features:
  - Splits timeline into fine-grained 6-second segments (144 frames @ 24fps) scheduled dynamically
    across worker processes (default 2 workers so SwiftShader's multi-threading saturates 4 cores
    with zero thrashing!), resuming automatically from already-rendered cached segments!
  - Full native 1920x1080 / 1080x1920 typography, STYLE3 cutaways, and Blender 5.3 Cycles proof,
    with configurable WebGL render scale (`--gl-scale 0.67` -> 1280x720 Halton-accumulated 3D
    upscaled smoothly onto native 1080p!).
  - Automatically skips WebGL draw passes completely on 100% 2D cutaway & Cycles proof frames
    (B06, B07, B09, S05 -> 25+ fps!).
"""
import argparse
import base64
import concurrent.futures
import functools
import http.server
import json
import shutil
import subprocess
import threading
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

LAUNCH = Path(__file__).resolve().parent
OUT = LAUNCH / "out"


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def render_segment_batch(args_tuple):
    worker_id, port, segments, fps, width, height, mode, spp, gl_scale, steps, shadow_steps = args_tuple
    t_worker = time.perf_counter()
    done = []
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
        page = browser.new_page(viewport={"width": width, "height": height})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(
            f"http://127.0.0.1:{port}/index.html?headless=1&mode={mode}&w={width}&h={height}&glScale={gl_scale}",
            wait_until="domcontentloaded",
        )
        page.wait_for_function("window.__READY === true", timeout=45000)
        page.evaluate(f"window.__studio.setQuality({steps}, 3, {shadow_steps})")

        for seg_id, start_f, end_f, seg_path in segments:
            seg_path = Path(seg_path)
            if seg_path.exists() and seg_path.stat().st_size > 20000:
                print(f"[W{worker_id}] seg {seg_id:02d} cached -> skip", flush=True)
                done.append(seg_id)
                continue

            tmp_path = seg_path.with_suffix(".tmp.mp4")
            ff_cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "image2pipe", "-vcodec", "mjpeg", "-r", str(fps), "-i", "-",
                "-c:v", "libx264", "-crf", "16", "-preset", "medium",
                "-pix_fmt", "yuv420p", "-color_primaries", "bt709",
                "-color_trc", "bt709", "-colorspace", "bt709",
                str(tmp_path),
            ]
            ff = subprocess.Popen(ff_cmd, stdin=subprocess.PIPE)
            t0 = time.perf_counter()

            for f in range(start_f, end_f):
                t_sec = f / float(fps)
                # Pure opaque 2D/Cycles proof frames skip WebGL draw entirely (20+ fps)!
                skip_gl = False
                eff_spp = spp
                if mode == "16x9":
                    if (16.75 <= t_sec < 29.5) or (33.5 <= t_sec < 39.5):
                        skip_gl = True
                        eff_spp = 1
                    elif 39.5 <= t_sec < 55.5:
                        eff_spp = min(spp, 2)
                else:
                    if (9.7 <= t_sec < 14.9) or (17.3 <= t_sec < 22.3):
                        skip_gl = True
                        eff_spp = 1
                    elif 22.3 <= t_sec < 30.3:
                        eff_spp = min(spp, 2)

                page.evaluate(
                    f"window.__studio.renderFrame({t_sec:.6f}, {eff_spp}, '{mode}', {f}, {'true' if skip_gl else 'false'})"
                )
                b64 = page.evaluate("window.__studio.getCompositeJpegBase64(0.98)")
                ff.stdin.write(base64.b64decode(b64))

            ff.stdin.close()
            rc = ff.wait()
            if rc != 0:
                raise RuntimeError(f"FFmpeg seg {seg_id} failed ({rc})")
            tmp_path.rename(seg_path)
            dt = time.perf_counter() - t0
            n_f = end_f - start_f
            print(f"[W{worker_id}] seg {seg_id:02d} ({start_f}-{end_f}) DONE in {dt:.1f}s ({n_f/max(dt,0.1):.2f} fps)", flush=True)
            done.append(seg_id)

        browser.close()
    return {"worker": worker_id, "segments": done, "sec": round(time.perf_counter() - t_worker, 1), "errors": errors}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["16x9", "9x16"], default="16x9")
    ap.add_argument("--width", type=int, default=0)
    ap.add_argument("--height", type=int, default=0)
    ap.add_argument("--fps", type=int, default=24)
    ap.add_argument("--spp", type=int, default=2)
    ap.add_argument("--gl-scale", type=float, default=0.67)
    ap.add_argument("--steps", type=int, default=36)
    ap.add_argument("--shadow-steps", type=int, default=8)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--seg-frames", type=int, default=144)
    ap.add_argument("--duration", type=float, default=0.0)
    ap.add_argument("--audio", type=str, default="")
    ap.add_argument("--out", type=str, default="")
    ap.add_argument("--clean", action="store_true")
    args = ap.parse_args()

    width = args.width or (1920 if args.mode == "16x9" else 1080)
    height = args.height or (1080 if args.mode == "16x9" else 1920)
    dur = args.duration or (72.0 if args.mode == "16x9" else 36.0)
    total_frames = int(round(dur * args.fps))
    audio_path = Path(args.audio) if args.audio else (OUT / f"audio_{args.mode}.wav")
    out_mp4 = Path(args.out) if args.out else (OUT / f"blender_hewn_launch_{args.mode}.mp4")

    seg_dir = OUT / f"_segs_{args.mode}"
    if args.clean and seg_dir.exists():
        shutil.rmtree(seg_dir)
    seg_dir.mkdir(parents=True, exist_ok=True)

    # Build interleaved segment queues so heavy & light beats balance evenly across workers!
    all_segs = []
    seg_id = 0
    for sf in range(0, total_frames, args.seg_frames):
        ef = min(total_frames, sf + args.seg_frames)
        sp = seg_dir / f"seg_{seg_id:02d}.mp4"
        all_segs.append((seg_id, sf, ef, str(sp)))
        seg_id += 1

    n_workers = max(1, min(args.workers, len(all_segs)))
    worker_queues = [[] for _ in range(n_workers)]
    for i, seg in enumerate(all_segs):
        worker_queues[i % n_workers].append(seg)

    handler = functools.partial(QuietHandler, directory=str(LAUNCH))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()

    print(
        f"=== RENDERING {args.mode} ({width}x{height} @ {args.fps}fps, {dur:.1f}s = {total_frames}f, "
        f"spp={args.spp}, glScale={args.gl_scale}, steps={args.steps}, {len(all_segs)} segs across {n_workers} workers) ===",
        flush=True,
    )
    t0 = time.perf_counter()

    tasks = [
        (w, port, worker_queues[w], args.fps, width, height, args.mode, args.spp, args.gl_scale, args.steps, args.shadow_steps)
        for w in range(n_workers)
    ]
    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as pool:
        results = list(pool.map(render_segment_batch, tasks))

    server.shutdown()

    # Concatenate all segments losslessly + mux broadcast-mastered audio!
    concat_list = seg_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{Path(s[3]).resolve()}'" for s in all_segs) + "\n")

    mux_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning", "-f", "concat", "-safe", "0", "-i", str(concat_list)]
    if audio_path.exists():
        mux_cmd += ["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest"]
    else:
        mux_cmd += ["-c:v", "copy"]
    mux_cmd += ["-movflags", "+faststart", str(out_mp4)]
    subprocess.run(mux_cmd, check=True)

    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels", "-of", "json", str(out_mp4)],
        text=True,
    )
    wall = round(time.perf_counter() - t0, 1)
    print(f"=== COMPLETE in {wall}s -> {out_mp4} ({out_mp4.stat().st_size / 1e6:.2f} MB) ===", flush=True)
    print(probe, flush=True)
    meta = {
        "mode": args.mode,
        "output": str(out_mp4),
        "wall_seconds": wall,
        "workers": results,
        "probe": json.loads(probe),
    }
    (OUT / f"render_report_{args.mode}.json").write_text(json.dumps(meta, indent=2))
    # Clean up cached segments only after successful mux + ffprobe!
    shutil.rmtree(seg_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
