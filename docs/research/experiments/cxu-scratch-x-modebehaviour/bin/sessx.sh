#!/bin/bash
# usage: sessx.sh HOME IDX STARTK TASK...  -> extends session K<IDX> (tid from runs/K<IDX>_t1/tid) with more
# exec-resume turns, numbered from STARTK; same flags as sess.sh (forced compaction, LIM default 20000)
X=/tmp/cxu-scratch-x-modebehaviour
B3=/home/mludvig/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex
home=$1; i=$2; k=$(( $3 - 1 )); tasks=("${@:4}"); W=$X/w/k$i; LIM=${LIM:-20000}; H=$X/homes/$home
tid=$(cat $X/runs/K${i}_t1/tid); [ -n "$tid" ] || exit 1
for t in "${tasks[@]}"; do
  k=$((k+1)); RUN=K${i}_t$k; OUT=$X/runs/$RUN; rm -rf "$OUT"; mkdir -p "$OUT/trace"
  prompt=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])" $X/mode/tasks.json "$t")
  printf '%s' "$prompt" > "$OUT/prompt.txt"; echo "$t" > "$OUT/task"; echo "$home" > "$OUT/home"
  common=(--skip-git-repo-check --json -c sandbox_mode='"workspace-write"' --dangerously-bypass-hook-trust -c suppress_unstable_features_warning=true -c model_auto_compact_token_limit=$LIM)
  t0=$(date +%s)
  ( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout 1500 $B3 exec resume "$tid" "${common[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
  echo $? > "$OUT/rc"; echo $(( $(date +%s) - t0 )) > "$OUT/secs"; echo "$tid" > "$OUT/tid"
  echo "$(date +%T) run=$RUN task=$t rc=$(cat $OUT/rc) secs=$(cat $OUT/secs) tid=$tid"
done
