#!/bin/bash
# usage: ksess.sh ARM IDX "T05 T01 T09 T10"  -> one multi-turn session with forced auto-compaction; runs/g2K_ARMIDX_t<k>
S=/tmp/cxu-scratch-codemode-runtime
arm=$1; i=$2; tasks=("${@:3}"); W=$S/g2/w/K$arm$i; LIM=${LIM:-20000}
rm -rf "$W"; git clone -q "$S/repo" "$W"
CATX=$S/catalogs/cm.json
case $arm in
  bS) H=$S/homes/g2s;;
  bA) H=$S/homes/g2n; cp $S/g2/mode_b.md "$W/AGENTS.md"; git -C "$W" add AGENTS.md; git -C "$W" commit -qm "add AGENTS.md";;
  bD) H=$S/homes/g2d;;
  dC) H=$S/homes/g2n; CATX=$S/catalogs/cm_d.json;;
esac
tid=
k=0
for t in "${tasks[@]}"; do
  k=$((k+1)); RUN=g2K_$arm${i}_t$k; OUT=$S/runs/$RUN; rm -rf "$OUT"; mkdir -p "$OUT/trace"
  prompt=$(python3 -I -c "import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]])" $S/g2/tasks.json "$t")
  printf '%s' "$prompt" > "$OUT/prompt.txt"; echo "$t" > "$OUT/task"
  common=(--skip-git-repo-check --json -c sandbox_mode='"workspace-write"' -c suppress_unstable_features_warning=true -c model_catalog_json="\"$CATX\"" -c model_auto_compact_token_limit=$LIM)
  t0=$(date +%s)
  if [ -z "$tid" ]; then
    ( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout 1500 codex exec "${common[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
  else
    ( cd "$W" && CODEX_HOME="$H" CODEX_ROLLOUT_TRACE_ROOT="$OUT/trace" timeout 1500 codex exec resume "$tid" "${common[@]}" "$prompt" </dev/null >"$OUT/events.jsonl" 2>"$OUT/stderr.txt" )
  fi
  echo $? > "$OUT/rc"; echo $(( $(date +%s) - t0 )) > "$OUT/secs"
  [ -z "$tid" ] && tid=$(python3 -I -c "import json,sys
for l in open(sys.argv[1]):
    e=json.loads(l)
    if e.get('type')=='thread.started': print(e['thread_id']); break" "$OUT/events.jsonl")
  echo "$tid" > "$OUT/tid"
  echo "run=$RUN rc=$(cat $OUT/rc) secs=$(cat $OUT/secs) tid=$tid"
done
