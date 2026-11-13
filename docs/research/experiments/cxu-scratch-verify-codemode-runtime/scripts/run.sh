#!/bin/bash
# usage: RUN=name H=home WD=dir [BIN=codex] [TMO=600] [CAT=catalog] run.sh [extra codex exec args...] PROMPT
set -u
V=/tmp/cxu-scratch-verify-codemode-runtime
BIN=${BIN:-codex}; TMO=${TMO:-600}; CAT=${CAT:-$V/catalogs/cm.json}
OUT=$V/runs/$RUN; rm -rf "$OUT"; mkdir -p "$OUT/trace"
args=("$@"); prompt="${args[-1]}"; unset 'args[-1]'
printf '%s' "$prompt" > "$OUT/prompt.txt"
t0=$(date +%s.%N)
( cd "$WD" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout "$TMO" "$BIN" exec --skip-git-repo-check -s workspace-write --json \
   -c suppress_unstable_features_warning=true -c model_catalog_json="\"$CAT\"" "${args[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
rc=$?; t1=$(date +%s.%N); echo "$rc" > "$OUT/rc"
python3 -I -c "import sys;print('%.1f'%(float(sys.argv[2])-float(sys.argv[1])))" "$t0" "$t1" > "$OUT/secs"
echo "run=$RUN rc=$rc secs=$(cat $OUT/secs)"
