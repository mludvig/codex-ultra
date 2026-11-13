#!/bin/bash
# usage: run_exec.sh NAME HOME JSFILE [codex args...]   (env: BIN, SANDBOX, TMO, PROMPT_SUFFIX)
S=/tmp/cxu-scratch-tui-codemode
NAME=$1; HOME_DIR=$2; JS=$3; shift 3
BIN=${BIN:-codex}; SANDBOX=${SANDBOX:--s workspace-write}; TMO=${TMO:-400}
P="This is a tooling test. Call the \`exec\` tool exactly once, passing the following JavaScript source VERBATIM as its input (it is raw JavaScript, not markdown). If exec returns 'Script running with cell ID ...', call \`wait\` with that cell_id (yield_time_ms 60000) until it reports completed, failed or terminated. Then reply with the exact final output text of the cell.${PROMPT_SUFFIX}

$(cat $JS)"
mkdir -p $S/runs/$NAME
WS=${WS:-$S/ws}; mkdir -p $WS; [ -d $WS/.git ] || (cd $WS && git init -q && echo r > README.md && git add README.md && git -c user.email=x@y -c user.name=x commit -qm init)
cd $WS
START=$(date +%s.%N)
CODEX_HOME=$HOME_DIR CODEX_ROLLOUT_TRACE_ROOT=$S/runs/$NAME/trace timeout $TMO $BIN exec --skip-git-repo-check $SANDBOX --json "$@" "$P" </dev/null > $S/runs/$NAME/out.jsonl 2> $S/runs/$NAME/err.txt
RC=$?
END=$(date +%s.%N)
echo "rc=$RC wall=$(python3 -c "print(round($END-$START,1))")" | tee $S/runs/$NAME/rc.txt
