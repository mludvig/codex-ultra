#!/bin/bash
B=/tmp/cxu-scratch-cmverify
H=$B/codexhome
cd $B/ws
echo "v9 start $(date +%T)"
CODEX_HOME=$H CODEX_ROLLOUT_TRACE_ROOT=$B/trace-v9-store timeout 300 codex exec --skip-git-repo-check -s read-only --json -c suppress_unstable_features_warning=true --enable code_mode -c features.multi_agent_v2.non_code_mode_only=false "$(cat $B/scripts/p9.txt)" </dev/null > $B/v9-store.jsonl 2> $B/v9-store.err; echo "v9 exit=$? $(date +%T)"
CODEX_HOME=$H CODEX_ROLLOUT_TRACE_ROOT=$B/trace-v10-cmo timeout 120 codex exec --skip-git-repo-check -s read-only --json -c suppress_unstable_features_warning=true --enable code_mode_only "Reply with exactly OK and do not call any tools." </dev/null > $B/v10-cmo.jsonl 2> $B/v10-cmo.err; echo "v10 exit=$? $(date +%T)"
CODEX_HOME=$H CODEX_ROLLOUT_TRACE_ROOT=$B/trace-v10-nohost timeout 120 codex exec --skip-git-repo-check -s read-only --json -c suppress_unstable_features_warning=true --enable code_mode --disable code_mode_host "Reply with exactly OK and do not call any tools." </dev/null > $B/v10-nohost.jsonl 2> $B/v10-nohost.err; echo "v10n exit=$? $(date +%T)"
rm -f $B/ws/early.txt $B/ws/late.txt
PROMPT="This is a tooling test. Call the \`exec\` tool exactly once, passing the following JavaScript source VERBATIM as its input (no changes, no code fences). After it returns, reply with the exact output text you received from the tool, nothing else.

$(cat $B/scripts/v11.js)"
CODEX_HOME=$H CODEX_ROLLOUT_TRACE_ROOT=$B/trace-v11-sigint codex exec --skip-git-repo-check -s workspace-write --json -c suppress_unstable_features_warning=true --enable code_mode "$PROMPT" </dev/null > $B/v11-sigint.jsonl 2> $B/v11-sigint.err &
CPID=$!
for i in $(seq 1 120); do [ -e $B/ws/early.txt ] && break; sleep 0.5; done
echo "early seen $(date +%T.%N) exists=$([ -e $B/ws/early.txt ] && echo y || echo n)"
sleep 3
echo "hosts before: $(for p in $(pgrep -x codex-code-mode); do tr '\0' '\n' < /proc/$p/environ 2>/dev/null | grep -q "^CODEX_HOME=$H" && echo $p; done | tr '\n' ' ')"
kill -INT $CPID; echo "SIGINT $(date +%T.%N)"
wait $CPID; echo "codex exit=$? $(date +%T.%N)"
sleep 1
echo "hosts after: $(for p in $(pgrep -x codex-code-mode); do tr '\0' '\n' < /proc/$p/environ 2>/dev/null | grep -q "^CODEX_HOME=$H" && echo $p; done | tr '\n' ' ')"
echo "sleeps after: $(pgrep -af 'sleep 25' | grep -v pgrep)"
sleep 35
echo "late exists after 35s: $([ -e $B/ws/late.txt ] && echo y || echo n) $(date +%T)"
