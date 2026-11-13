#!/bin/bash
# usage: run1.sh <cond a|b|c|d> <i> [binary]  -- one measurement run (exec, read-only, r2 review task)
c=$1; i=$2; BIN=${3:-codex}; P=/tmp/cxu-scratch-standing-mode; H=$P/homes/h7$c
eff=(); case $c in c|d) eff=(-c model_reasoning_effort=ultra);; esac
PROMPT="Review every Python module in this repository for correctness bugs. For each bug give file:line, a one-line explanation and a fix. Do not modify any files."
cd $P/repos/r2 || exit 9
s=$(date +%s)
CODEX_HOME=$H timeout 900 $BIN exec --json -s read-only "${eff[@]}" "$PROMPT" < /dev/null > $P/logs/m/$c-$i.jsonl 2> $P/logs/m/$c-$i.err
rc=$?
echo "$c $i rc=$rc secs=$(( $(date +%s)-s ))" >> $P/logs/m/times.txt
