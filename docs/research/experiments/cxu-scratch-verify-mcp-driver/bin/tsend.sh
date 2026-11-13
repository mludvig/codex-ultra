#!/bin/bash
# tsend.sh SESSION "text"  -> types literal text then Enter
tmux send-keys -t "$1" -l "$2"; sleep 0.4; tmux send-keys -t "$1" Enter
