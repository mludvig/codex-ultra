#!/bin/bash
# 0.167.2 re-runs of key results
S=/tmp/cxu-scratch-codemode-runtime; cd $S
export BIN=$HOME/.codex/packages/app-server-daemon/releases/0.167.2-x86_64-unknown-linux-musl/bin/codex
P(){ printf 'Call the exec tool exactly once with the JavaScript below as its input, verbatim (do not change it), then reply with the exec output verbatim.\n\n%s' "$(cat cells/$1.js)"; }
( RUN=g3a_v2 H=$S/homes/g3 WD=$S/ws TMO=900 scripts/run.sh "$(cat runs/g3a/prompt.txt)" ) &
( for c in ccd1v2 ccd2v2 ccd3v2; do RUN=$c H=$S/homes/rt WD=$S/ws TMO=900 scripts/run.sh "$(P $c)"; done ) &
( RUN=g5f10v2 H=$S/homes/g5 WD=$S/ws TMO=900 scripts/run.sh "$(P g5f10v2)" ) &
wait
