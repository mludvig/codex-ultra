#!/bin/bash
# vt.sh start NAME HOME BIN WS   (TUI with --no-daemon, embedded app-server; trace on)
# vt.sh send NAME FILE | key NAME KEYS... | cap NAME [scrollback] | stop NAME
V=/tmp/cxu-scratch-verify-tui-codemode
cmd=$1; NAME=$2
case $cmd in
start)
  HOME_DIR=$3; BIN=$4; WS=$5; mkdir -p $V/runs/tui-$NAME $WS
  [ -d $WS/.git ] || (cd $WS && git init -q && echo r > README.md && git add README.md && git -c user.email=v@x -c user.name=v commit -qm init)
  grep -q "projects.\"$WS\"" $HOME_DIR/config.toml || printf '\n[projects."%s"]\ntrust_level = "trusted"\n' "$WS" >> $HOME_DIR/config.toml
  tmux new-session -d -s cxu-vtui-$NAME -x 220 -y 60 "cd $WS && CODEX_HOME=$HOME_DIR CODEX_ROLLOUT_TRACE_ROOT=$V/runs/tui-$NAME/trace timeout --foreground 2400 $BIN --no-daemon ${EXTRA}; echo TUI-EXIT \$?; sleep 300"
  ;;
send) tmux load-buffer -b vb-$NAME "$3"; tmux paste-buffer -p -b vb-$NAME -t cxu-vtui-$NAME; sleep 1.5; tmux send-keys -t cxu-vtui-$NAME Enter ;;
key) shift 2; tmux send-keys -t cxu-vtui-$NAME "$@" ;;
cap) tmux capture-pane -p -t cxu-vtui-$NAME -S -${3:-0} ;;
stop) tmux kill-session -t cxu-vtui-$NAME ;;
esac
