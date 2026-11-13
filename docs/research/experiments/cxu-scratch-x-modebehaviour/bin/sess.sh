#!/bin/bash
# usage: sess.sh HOME IDX TASK...  -> one multi-turn session (codex exec, then exec resume <tid>) with forced
# auto-compaction (-c model_auto_compact_token_limit=$LIM, default 20000, as in report 10 §2.5); runs/K<IDX>_t<k>
X=/tmp/cxu-scratch-x-modebehaviour
B3=/home/mludvig/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex
home=$1; i=$2; tasks=("${@:3}"); W=$X/w/k$i; LIM=${LIM:-20000}; H=$X/homes/$home
rm -rf "$W"; git clone -q "$X/repo" "$W"
tid=; k=0
for t in "${tasks[@]}"; do
  k=$((k+1)); RUN=K${i}_t$k; OUT=$X/runs/$RUN; rm -rf "$OUT"; mkdir -p "$OUT/trace"
  prompt=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])" $X/mode/tasks.json "$t")
  printf '%s' "$prompt" > "$OUT/prompt.txt"; echo "$t" > "$OUT/task"; echo "$home" > "$OUT/home"
  common=(--skip-git-repo-check --json -c sandbox_mode='"workspace-write"' --dangerously-bypass-hook-trust -c suppress_unstable_features_warning=true -c model_auto_compact_token_limit=$LIM)
  t0=$(date +%s)
  if [ -z "$tid" ]; then
    ( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout 1500 $B3 exec "${common[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
  else
    ( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout 1500 $B3 exec resume "$tid" "${common[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
  fi
  echo $? > "$OUT/rc"; echo $(( $(date +%s) - t0 )) > "$OUT/secs"
  [ -z "$tid" ] && tid=$(python3 -I -c "import json,sys
for l in open(sys.argv[1]):
    e=json.loads(l)
    if e.get('type')=='thread.started': print(e['thread_id']); break" "$OUT/events.jsonl")
  echo "$tid" > "$OUT/tid"
  echo "$(date +%T) run=$RUN task=$t rc=$(cat $OUT/rc) secs=$(cat $OUT/secs) tid=$tid"
done
