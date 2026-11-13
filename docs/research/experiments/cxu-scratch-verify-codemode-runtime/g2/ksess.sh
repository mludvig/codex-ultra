#!/bin/bash
# usage: ksess.sh NAME ARM(D2|A2) REPO TASK...  -> one multi-turn session, auto-compaction at $LIM; runs/k_<NAME>_t<k>
V=/tmp/cxu-scratch-verify-codemode-runtime
B2=$HOME/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex
name=$1; arm=$2; repo=$3; shift 3; tasks=("$@"); LIM=${LIM:-40000}
W=$V/g2/w/K_$name; rm -rf "$W"; git clone -q "$V/repos/$repo" "$W"
case $arm in
  D2) H=$V/homes/d1; BIN=$B2;;
  D1) H=$V/homes/d1; BIN=codex;;
  A2) H=$V/homes/n1; BIN=$B2; cp $V/g2/mode_b.md "$W/AGENTS.md"; git -C "$W" add AGENTS.md; git -C "$W" commit -qm "add AGENTS.md";;
esac
grep -q "K_$name" $H/config.toml || printf '\n[projects."%s"]\ntrust_level = "trusted"\n' "$W" >> $H/config.toml
tid=; k=0
for t in "${tasks[@]}"; do
  k=$((k+1)); RUN=k_${name}_t$k; OUT=$V/runs/$RUN; rm -rf "$OUT"; mkdir -p "$OUT/trace"
  prompt=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]][1])" $V/g2/tasks.json "$t")
  printf '%s' "$prompt" > "$OUT/prompt.txt"; echo "$t" > "$OUT/task"
  common=(--skip-git-repo-check --json -c sandbox_mode='"workspace-write"' -c suppress_unstable_features_warning=true -c model_catalog_json="\"$V/catalogs/cm.json\"" -c model_auto_compact_token_limit=$LIM)
  t0=$(date +%s)
  if [ -z "$tid" ]; then
    ( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout 1500 "$BIN" exec "${common[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
  else
    ( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout 1500 "$BIN" exec resume "$tid" "${common[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
  fi
  echo $? > "$OUT/rc"; echo $(( $(date +%s) - t0 )) > "$OUT/secs"
  [ -z "$tid" ] && tid=$(python3 -I -c "import json,sys
for l in open(sys.argv[1]):
    e=json.loads(l)
    if e.get('type')=='thread.started': print(e['thread_id']); break" "$OUT/events.jsonl")
  echo "$tid" > "$OUT/tid"
  echo "run=$RUN task=$t rc=$(cat $OUT/rc) secs=$(cat $OUT/secs) tid=$tid"
done
