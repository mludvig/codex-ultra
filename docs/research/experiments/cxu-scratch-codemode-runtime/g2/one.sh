#!/bin/bash
# usage: one.sh ARM TASK   (ARM in bS bA bD aD cD dC) -> runs/g2_ARM_TASK
S=/tmp/cxu-scratch-codemode-runtime
arm=$1; t=$2; run=${arm}_$t; W=$S/g2/w/$run
mkdir "$S/g2/locks/${1}_$2" 2>/dev/null || { echo "skip ${1}_$2 (locked)"; exit 0; }
rm -rf "$W"; git clone -q "$S/repo" "$W"
CATX=$S/catalogs/cm.json
case $arm in
  bS) H=$S/homes/g2s;;
  bA) H=$S/homes/g2n; cp $S/g2/mode_b.md "$W/AGENTS.md"; git -C "$W" add AGENTS.md; git -C "$W" commit -qm "add AGENTS.md";;
  bD) H=$S/homes/g2d;;
  aD) H=$S/homes/g2a;;
  cD) H=$S/homes/g2c;;
  dC) H=$S/homes/g2n; CATX=$S/catalogs/cm_d.json;;
esac
prompt=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])" $S/g2/tasks.json "$t")
cd $S && RUN=g2_$run H=$H WD=$W TMO=${TMO:-1500} CAT=$CATX BIN=${BIN:-codex} scripts/run.sh "$prompt"
