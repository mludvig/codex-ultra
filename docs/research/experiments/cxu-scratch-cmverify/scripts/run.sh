#!/bin/bash
# usage: run.sh NAME JSFILE [extra codex args...]
# runs codex exec in scratch ws with prompt instructing a verbatim exec call
set -u
NAME=$1; JS=$2; shift 2
B=/tmp/cxu-scratch-cmverify
PROMPT="This is a tooling test. Call the \`exec\` tool exactly once, passing the following JavaScript source VERBATIM as its input (no changes, no code fences). After it returns, reply with the exact output text you received from the tool, nothing else.

$(cat "$JS")"
cd $B/ws
CODEX_HOME=${CODEX_HOME_OVERRIDE:-$B/codexhome} CODEX_ROLLOUT_TRACE_ROOT=$B/trace-$NAME \
  timeout ${TMO:-300} codex exec --skip-git-repo-check ${SANDBOX:--s read-only} --json \
  -c suppress_unstable_features_warning=true "$@" "$PROMPT" </dev/null > $B/$NAME.jsonl 2> $B/$NAME.err
echo "exit=$?"
