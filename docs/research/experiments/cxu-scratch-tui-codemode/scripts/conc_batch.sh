#!/bin/bash
# sequential concurrency runs: conc_batch.sh TAG BIN
S=/tmp/cxu-scratch-tui-codemode; TAG=$1; BIN=${2:-codex}
cd $S
for rep in 1 2 3; do
  for spec in "1 9" "8 9" "12 13" "16 17"; do
    set -- $spec; N=$1; T=$2; R=cc-$TAG-n$N-r$rep
    BIN=$BIN WS=$S/ws-$R TMO=500 bash scripts/run_exec.sh $R $S/homes/conc$T js/conc$N.js > /dev/null 2>&1
    echo "$R $(cat runs/$R/rc.txt)" >> runs/conc-$TAG.log
  done
done
echo DONE >> runs/conc-$TAG.log
