#!/bin/bash
# Renders the stills of the stone-post hero shots (Cycles on the CPU, Blender 5.3 as the 'bpy' module).
#
#   PY=/path/to/python-with-bpy-numpy-pillow-OpenImageIO  [OUT=explainer/stills]  [WORK=/tmp/hero]  \
#   [SPP=192]  explainer/render_hero_stills.sh  [masks] [hero] [compose] [wide] [vertical]
#
# masks     alpha-only renders (post alone, film transparent, ground hidden) of the three versions
# hero      the locked-camera frames : plain parallax, Hewn, true displacement (same camera, light, world, seed, samples)
# compose   hero_metrics.json (silhouette IoU / outline error from the masks), side-by-side triptych and 100 % limb
#           crops (cuts and places the frames, nothing else)
# wide      three posts (plain parallax | Hewn | true displacement) in one frame, no labels
# vertical  1080 x 1920 Hewn post edge against the sky (YouTube Short)
# No argument : everything, in that order. Needs ~6 GB of RAM (10 GB for the true-displacement frames), ~1.5 h on 4 cores.
set -e
cd "$(dirname "$0")/.."
PY=${PY:-python}
OUT=${OUT:-explainer/stills}
WORK=${WORK:-/tmp/hero}
SPP=${SPP:-192}
SP=explainer/scene_post.py
RES=1920x1080
mkdir -p "$OUT" "$WORK"
steps=${*:-masks hero compose wide vertical}
MESH=${MESH:-128x32}      # quads around x along of the Hewn / plain post : 4,096 quads = 8,192 triangles
COMMON="--samples $SPP --threshold 0.01 --denoise oidn --dof --mesh $MESH"

stamp() { echo "[$(date -u +%H:%M:%S)] $*"; }
for step in $steps; do
  stamp "step $step"
  case $step in
    masks)
      for v in gt hewn plain; do
        $PY $SP --shot hero --version $v --mode alpha --res $RES --samples 64 --threshold 0 --denoise none --mesh $MESH \
            --out "$WORK/alpha_$v.exr"
      done
      ;;
    hero)
      for v in plain hewn gt; do
        extra=""; [ $v = hewn ] && extra="--cam-json $OUT/hero_post_camera.json"
        $PY $SP --shot hero --version $v --res $RES $COMMON $extra \
            --out "$WORK/hero_$v.exr" --display "$OUT/hero_post_$v.jpg"
      done
      ;;
    compose)
      $PY explainer/hero_metrics.py --dir "$WORK" --out "$OUT/hero_metrics.json" \
          --frames "$OUT/hero_post_plain.jpg" "$OUT/hero_post_hewn.jpg" "$OUT/hero_post_gt.jpg"
      $PY explainer/hero_compose.py --frames "$OUT/hero_post_plain.jpg" "$OUT/hero_post_hewn.jpg" "$OUT/hero_post_gt.jpg" \
          --alpha "$WORK" --out "$OUT"
      ;;
    wide)
      $PY $SP --shot wide --slots plain,hewn,gt --res $RES $COMMON --fine-step 1.0 \
          --out "$WORK/wide.exr" --display "$OUT/hero_wide_three_posts.jpg" --cam-json "$OUT/hero_wide_camera.json"
      ;;
    vertical)
      $PY $SP --shot vertical --version hewn --res 1080x1920 $COMMON \
          --out "$WORK/vertical.exr" --display "$OUT/short_hewn_edge_1080x1920.jpg" \
          --cam-json "$OUT/short_camera.json"
      ;;
    *) echo "unknown step $step" >&2; exit 2;;
  esac
done
