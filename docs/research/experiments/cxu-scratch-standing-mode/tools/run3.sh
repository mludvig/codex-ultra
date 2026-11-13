#!/bin/bash
# usage: run3.sh <i>  -- cond h: mode on (default on), NO SubagentStart CHILD hook, ultra effort, r2 review task
i=$1; c=h; P=/tmp/cxu-scratch-standing-mode; H=$P/homes/h7$c
PROMPT="Review every Python module in this repository for correctness bugs. For each bug give file:line, a one-line explanation and a fix. Do not modify any files."
cd $P/repos/r2 || exit 9
s=$(date +%s)
CODEX_HOME=$H timeout 900 codex exec --json -s read-only -c model_reasoning_effort=ultra "$PROMPT" < /dev/null > $P/logs/m/$c-$i.jsonl 2> $P/logs/m/$c-$i.err
echo "$c $i rc=$? secs=$(( $(date +%s)-s ))" >> $P/logs/m/times.txt
