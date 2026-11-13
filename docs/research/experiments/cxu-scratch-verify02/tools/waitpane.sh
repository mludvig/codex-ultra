#!/bin/bash
# waitpane.sh <session> <regex> <timeout_s> : poll tmux pane until regex appears
s=$1; re=$2; t=$3; i=0
until tmux capture-pane -p -t "$s" | grep -q -E "$re"; do i=$((i+1)); [ $i -ge $((t*2)) ] && { echo TIMEOUT; exit 1; }; sleep 0.5; done; echo FOUND
