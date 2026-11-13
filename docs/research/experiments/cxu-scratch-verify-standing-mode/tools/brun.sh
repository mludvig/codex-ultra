#!/bin/bash
# usage: brun.sh <cond> <codex-binary> <n> [extra codex args...]
V=/tmp/cxu-scratch-verify-standing-mode; c=$1; B=$2; n=$3; shift 3
PROMPT='Find every function or method in this repository that is defined but never called or referenced anywhere in the repository (tests count as callers; a mention only in a comment or docstring does not count). List each as path:function_name with one line of evidence. Do not modify any files.'
mkdir -p $V/logs/beh
for i in $(seq 1 $n); do
  s=$(date +%s.%N)
  ( cd $V/repos/r2 && CODEX_HOME=$V/homes/$c timeout 900 $B exec --json -s read-only "$@" "$PROMPT" </dev/null >$V/logs/beh/$c-$i.jsonl 2>$V/logs/beh/$c-$i.err )
  rc=$?; e=$(date +%s.%N)
  echo "$c $i rc=$rc secs=$(echo "$e - $s" | bc)" >> $V/logs/beh/times.txt
done
