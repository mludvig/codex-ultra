#!/bin/bash
# tui.sh start NAME HOME [BIN] [extra codex args]  -> scratch app-server + TUI (daemon-attached)
# tui.sh startnd NAME HOME [BIN] [extra args]      -> TUI with --no-daemon (embedded)
# tui.sh paste NAME FILE ; tui.sh key NAME KEYS... ; tui.sh cap NAME [lines] ; tui.sh stop NAME
S=/tmp/cxu-scratch-tui-codemode
cmd=$1; NAME=$2
case $cmd in
start|startnd)
  HOME_DIR=$3; BIN=${4:-codex}; shift 4; EXTRA="$*"
  mkdir -p $S/runs/tui-$NAME
  if [ $cmd = start ]; then
    tmux new-session -d -s cxu-tuicm-srv-$NAME -x 200 -y 50 "cd $S/ws && CODEX_HOME=$HOME_DIR CODEX_ROLLOUT_TRACE_ROOT=$S/runs/tui-$NAME/trace timeout 3600 $BIN app-server --listen unix:// 2> $S/runs/tui-$NAME/server.err; echo SERVER-EXIT \$? >> $S/runs/tui-$NAME/server.err"
    for i in $(seq 1 30); do [ -L $HOME_DIR/app-server-control/app-server-control.sock ] && break; sleep 0.5; done
    sleep 1
    tmux new-session -d -s cxu-tuicm-$NAME -x 220 -y 60 "cd $S/ws && CODEX_HOME=$HOME_DIR timeout --foreground 3600 $BIN $EXTRA; sleep 600"
  else
    tmux new-session -d -s cxu-tuicm-$NAME -x 220 -y 60 "cd $S/ws && CODEX_HOME=$HOME_DIR CODEX_ROLLOUT_TRACE_ROOT=$S/runs/tui-$NAME/trace timeout --foreground 3600 $BIN --no-daemon $EXTRA; sleep 600"
  fi
  ;;
paste)
  tmux load-buffer -b cxu-$NAME "$3"; tmux paste-buffer -p -b cxu-$NAME -t cxu-tuicm-$NAME; sleep 1; tmux send-keys -t cxu-tuicm-$NAME Enter ;;
key) shift 2; tmux send-keys -t cxu-tuicm-$NAME "$@" ;;
cap) tmux capture-pane -p -t cxu-tuicm-$NAME -S -${3:-0} ;;
stop) tmux kill-session -t cxu-tuicm-$NAME 2>/dev/null; tmux kill-session -t cxu-tuicm-srv-$NAME 2>/dev/null; [ -n "$3" ] && { sleep 1; $S/scripts/killhome.sh "$3"; } ;;
esac
