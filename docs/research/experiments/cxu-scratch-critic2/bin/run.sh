#!/bin/bash
# usage: ARM=hp|hn|log TASK=T01 [BIN=codex] [TMO=1500] [TAG=] run.sh   -> runs/<arm>_<task><tag>
set -u
C=/tmp/cxu-scratch-critic2
BIN=${BIN:-codex}; TMO=${TMO:-1500}; TAG=${TAG:-}
H=$C/homes/$ARM; RUN=${ARM}_${TASK}${TAG}; W=$C/w/${ARM}_${TASK}; OUT=$C/runs/$RUN
rm -rf "$OUT" "$W"; mkdir -p "$OUT/trace"; git clone -q $C/repo "$W"
prompt=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])" $C/mode/tasks.json "$TASK")
printf '%s' "$prompt" > "$OUT/prompt.txt"; : > $H/hooklog.jsonl.$RUN
t0=$(date +%s.%N)
( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout "$TMO" "$BIN" exec --skip-git-repo-check -s workspace-write --json \
   --dangerously-bypass-hook-trust -c suppress_unstable_features_warning=true -c model_catalog_json="\"$C/catalogs/cm.json\"" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
rc=$?; t1=$(date +%s.%N); echo $rc > $OUT/rc
python3 -I -c "import sys;print('%.1f'%(float(sys.argv[2])-float(sys.argv[1])))" "$t0" "$t1" > "$OUT/secs"
echo "run=$RUN rc=$rc secs=$(cat $OUT/secs)"
