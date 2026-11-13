#!/bin/bash
# scratch: start codex exec with a long cell, SIGINT it mid-cell, check side effects
S=/tmp/cxu-scratch-codemode; W=$S/ws
cd "$W" || exit 1
rm -f early.txt late.txt "$S/exp19.rc"
export CODEX_HOME=$S/codexhome
codex exec --skip-git-repo-check -s workspace-write --json --enable code_mode -c suppress_unstable_features_warning=true "$(cat $S/p19.txt)" </dev/null > $S/exp19.jsonl 2>$S/exp19.err &
CPID=$!
echo "codex pid=$CPID start $(date +%T)"
for i in $(seq 1 90); do [ -f "$W/early.txt" ] && break; sleep 1; done
echo "early.txt seen at $(date +%T) (i=$i)"
sleep 3
echo "host procs before SIGINT:"; pgrep -a -f '^/.*codex-code-mode-host' | cut -c1-150
kill -INT $CPID; echo "SIGINT sent $(date +%T)"
wait $CPID; echo "codex exit=$? at $(date +%T)"
echo "host procs right after exit:"; pgrep -a -f '^/.*codex-code-mode-host' | cut -c1-150
sleep 35
ls -la "$W/early.txt" "$W/late.txt" 2>&1
tail -4 $S/exp19.jsonl | cut -c1-400
grep -v "PATH aliases" $S/exp19.err | tail -5
