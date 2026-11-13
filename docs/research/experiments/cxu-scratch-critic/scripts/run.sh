#!/bin/bash
set -u
NAME=$1; JS=$2; HOME_DIR=$3; shift 3
B=/tmp/cxu-scratch-critic
PROMPT="This is a tooling test. Call the \`exec\` tool exactly once, passing the following JavaScript source VERBATIM as its input (no changes, no code fences). After it returns, reply with the exact output text you received from the tool, nothing else.

$(cat "$JS")"
cd $B/ws
CODEX_HOME=$HOME_DIR CODEX_ROLLOUT_TRACE_ROOT=$B/trace-$NAME \
  timeout 300 codex exec --skip-git-repo-check -s read-only --json \
  -c suppress_unstable_features_warning=true "$@" "$PROMPT" </dev/null > $B/$NAME.jsonl 2> $B/$NAME.err
echo "exit=$?"
