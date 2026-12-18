#!/bin/bash
# one look-dev round :  explainer/green_round.sh R1 "hook edge" "extra scene args"   (960x540, 24 spp by default)
set -e
R=$1; SHOTS=${2:-hook}; EXTRA=${3:-}
RES=${RES:-960x540}; SPP=${SPP:-24}; THR=${THR:-0.05}
PY=${PY:-/tmp/claude-0/s/113507982874/scratchpad/venv/bin/python}
cd "$(dirname "$0")/.."
D=explainer/concept_tree/work/green/$R; mkdir -p $D
for S in $SHOTS; do
  $PY explainer/scene_tree.py --shot $S --res $RES --samples $SPP --threshold $THR --dof $EXTRA --out $D/$S.exr > $D/$S.log 2>&1
  grep -E "forest floor|render [0-9]|peak RSS|Traceback|Error" $D/$S.log | tail -5
  $PY explainer/green_post.py $D/$S.exr --outdir $D --ev ${EV:--0.2} > /dev/null 2>&1
done
