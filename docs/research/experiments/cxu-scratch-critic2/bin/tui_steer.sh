#!/bin/bash
# E-G (TUI): --no-daemon TUI on a scratch home with default_exec_yield_time_ms=600000. Ask for a pragma-less
# 90 s cell, type a steer at ~30 s after submit, and log pane snapshots with timestamps.
# usage: tui_steer.sh BIN TAG
set -u
C=/tmp/cxu-scratch-critic2; BIN=$1; TAG=$2; S=cxu-critic2-tui-$TAG; H=$C/homes/tui; W=$C/w/log_P3; OUT=$C/runs/tui_$TAG
mkdir -p $OUT/trace; : > $OUT/snaps.txt
tmux new-session -d -s $S -x 200 -y 50 "cd $W && CODEX_HOME=$H CODEX_ROLLOUT_TRACE_ROOT=$OUT/trace $BIN --no-daemon --dangerously-bypass-hook-trust -c suppress_unstable_features_warning=true; sleep 120"
snap() { echo "=== $(date +%s.%N) $1" >> $OUT/snaps.txt; tmux capture-pane -p -t $S >> $OUT/snaps.txt; }
sleep 10; snap boot
tmux send-keys -t $S -l 'Without starting any workflow or sub-agents: use exactly one exec cell, with no pragma line, that does `await new Promise(r => setTimeout(r, 90000))` and then runs `echo steer-cell-done` through tools.exec_command. Then tell me what it printed.'
sleep 1; tmux send-keys -t $S Enter; T0=$(date +%s.%N); echo "submit $T0" >> $OUT/snaps.txt
sleep 30; snap pre-steer
tmux send-keys -t $S -l 'Steer: also include the word BANANA in your final answer.'; sleep 1; tmux send-keys -t $S Enter
echo "steer $(date +%s.%N)" >> $OUT/snaps.txt
for i in $(seq 1 30); do sleep 4; snap "t$i"; done
tmux send-keys -t $S C-c; sleep 1; tmux send-keys -t $S C-c; sleep 2; tmux kill-session -t $S 2>/dev/null; echo done >> $OUT/snaps.txt
