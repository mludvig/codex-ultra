#!/bin/bash
# usage: run2.sh <cond f|g> <i>  -- fork_turns=all delegation probe, mode on; f = with SubagentStart CHILD text, g = without
c=$1; i=$2; P=/tmp/cxu-scratch-standing-mode; H=$P/homes/h7$c
PROMPT='Delegate this whole job to exactly one sub-agent spawned with fork_turns="all" and task_name "reviewer", then relay its findings: review every Python module in this repository for correctness bugs; for each bug give file:line, a one-line explanation and a fix. Do not modify any files.'
cd $P/repos/r2 || exit 9
s=$(date +%s)
CODEX_HOME=$H timeout 900 codex exec --json -s read-only "$PROMPT" < /dev/null > $P/logs/m/$c-$i.jsonl 2> $P/logs/m/$c-$i.err
echo "$c $i rc=$? secs=$(( $(date +%s)-s ))" >> $P/logs/m/times.txt
