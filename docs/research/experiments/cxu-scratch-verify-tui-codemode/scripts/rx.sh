#!/bin/bash
# rx.sh RUN HOME CELLFILE [BIN] -- run one cell via codex exec --json in a fresh scratch git ws (verifier)
V=/tmp/cxu-scratch-verify-tui-codemode
RUN=$1; HOME_DIR=$2; CELL=$3; BIN=${4:-codex}; TMO=${TMO:-500}
WS=$V/ws-$RUN; rm -rf $WS; mkdir -p $WS $V/runs/$RUN
(cd $WS && git init -q && echo r > README.md && git add README.md && git -c user.email=v@x -c user.name=v commit -qm init)
grep -q "projects.\"$WS\"" $HOME_DIR/config.toml || printf '\n[projects."%s"]\ntrust_level = "trusted"\n' "$WS" >> $HOME_DIR/config.toml
P="Tooling check. Invoke the \`exec\` tool one time with the JavaScript program below as its exact input (raw JavaScript source, not markdown, unmodified). If exec reports the script is still running with a cell ID, keep calling \`wait\` on that cell ID until it finishes. Then answer with the exact final text the cell produced.

$(cat $CELL)"
cd $WS; S=$(date +%s.%N)
CODEX_HOME=$HOME_DIR CODEX_ROLLOUT_TRACE_ROOT=$V/runs/$RUN/trace timeout $TMO $BIN exec --skip-git-repo-check -s ${SBX:-workspace-write} --json "$P" </dev/null > $V/runs/$RUN/out.jsonl 2> $V/runs/$RUN/err.txt
RC=$?; E=$(date +%s.%N)
FINAL=$(python3 -I -c "
import json,sys
t=None
for l in open('$V/runs/$RUN/out.jsonl'):
    try: e=json.loads(l)
    except: continue
    it=e.get('item') or {}
    if e.get('type')=='item.completed' and it.get('type')=='agent_message': t=it.get('text')
print(t)")
echo "RUN=$RUN rc=$RC wall=$(python3 -c "print(round($E-$S,1))") final=$FINAL"
