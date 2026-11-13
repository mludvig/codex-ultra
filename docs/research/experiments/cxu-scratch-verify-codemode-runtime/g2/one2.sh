#!/bin/bash
# usage: one.sh ARM TASK   ARM: D1 (dev_instructions, 0.167.1) | A2 (AGENTS.md, 0.167.2) | D2 (dev_instr, 0.167.2)
V=/tmp/cxu-scratch-verify-codemode-runtime
B2=$HOME/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex
arm=$1; t=$2; run=${arm}_$t; W=$V/g2/w/$run
mkdir -p $V/g2/locks; mkdir "$V/g2/locks/$run" 2>/dev/null || { echo "skip $run"; exit 0; }
repo=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]][0])" $V/g2/tasks.json "$t")
prompt=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]][1])" $V/g2/tasks.json "$t")
[ $repo = tasktrack ] && src=$V/repos/tasktrack-src || src=$V/repos/shopcart
rm -rf "$W"; git clone -q "$src" "$W"
case $arm in
  S2) H=$V/homes/s1; BIN=$B2;;
  D1) H=$V/homes/d1; BIN=codex;;
  D2) H=$V/homes/d1; BIN=$B2;;
  A2) H=$V/homes/n1; BIN=$B2; cp $V/g2/mode_b.md "$W/AGENTS.md"; git -C "$W" add AGENTS.md; git -C "$W" -c user.email=v@x -c user.name=v commit -qm "add AGENTS.md";;
esac
cd $V && RUN=g2_$run H=$H WD=$W TMO=${TMO:-1500} BIN=$BIN scripts/run.sh "$prompt"
