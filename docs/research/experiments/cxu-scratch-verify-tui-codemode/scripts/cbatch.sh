#!/bin/bash
# verifier concurrency batch (sequential)
V=/tmp/cxu-scratch-verify-tui-codemode; cd $V
B2=$HOME/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex
run() { bash scripts/rx.sh "$@"; echo "CONC $(python3 -I scripts/tr.py runs/$1/trace conc)"; }
for r in r1 r2; do
  run vc8-v2-$r $V/homes/c9 js/vconc8.js $B2
  run vc12-v2-$r $V/homes/c13 js/vconc12.js $B2
  run vc16-v2-$r $V/homes/c17 js/vconc16.js $B2
done
run vc8-v1-r1 $V/homes/c9 js/vconc8.js codex
run vc16-v1-r1 $V/homes/c17 js/vconc16.js codex
run vc16-v1-r2 $V/homes/c17 js/vconc16.js codex
run vcover-v2 $V/homes/c5 js/vconc6.js $B2
run vcover-v1 $V/homes/c5 js/vconc6.js codex
run vcwave-v2 $V/homes/c5 js/vwave.js $B2
echo BATCH-DONE
