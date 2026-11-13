#!/bin/bash
# usage: panecap.sh SESSION OUTFILE INTERVAL COUNT   -- timestamped tail of a tmux pane
for i in $(seq 1 $4); do
  { echo "=== $(date +%T.%N | cut -c1-12) ==="; tmux capture-pane -p -t "$1" | grep -v '^\s*$' | tail -12; } >> "$2"
  sleep "$3"
done
