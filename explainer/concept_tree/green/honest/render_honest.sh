#!/bin/bash
cd /home/user/blender-hewn
P=/tmp/claude-0/s/113507982874/scratchpad/venv/bin/python
O=explainer/concept_tree/work/honest
for v in hewn gt; do
  [ -f $O/edge4k_$v.jpg ] && continue
  env GREEN_DICING=8 $P explainer/scene_tree.py --shot edge --version $v --res 3840x2160 --samples 64 --threshold 0.02 \
    --budget 0.4 --extra-trees 6 --border 0.2995,0.1204,0.5495,0.6204 --out $O/edge4k_$v.exr > $O/$v.log 2>&1
done
echo HONESTDONE
