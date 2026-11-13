#!/bin/bash
S=/tmp/cxu-scratch-tui-codemode; B2=/home/mludvig/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex; cd $S
run() { R=$1; H=$2; JS=$3; B=$4; BIN=$B WS=$S/ws-$R TMO=500 bash scripts/run_exec.sh $R $S/homes/$H js/$JS > /dev/null 2>&1; echo "$R $(cat runs/$R/rc.txt)" >> runs/conc-v2.log; }
for rep in 1 2 3; do run cc-v2-n8-r$rep conc9 conc8.js $B2; run cc-v2-n16-r$rep conc17 conc16.js $B2; done
run cc-v2-over16-r1 conc9 conc16.js $B2
for rep in 1 2; do run cc-v2-h16-r$rep conc17 concH16.js $B2; run cc-v1-h16-r$rep conc17 concH16.js codex; done
echo DONE >> runs/conc-v2.log
