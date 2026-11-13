#!/bin/bash
# killhome.sh HOME_DIR : kill every process whose CODEX_HOME is HOME_DIR (scratch only)
H=$1; case $H in /tmp/cxu-scratch-tui-codemode/homes/*) ;; *) echo refuse; exit 1;; esac
for p in $(ls /proc | grep -E "^[0-9]+$"); do [ -O /proc/$p ] || continue;
  if { tr "\0" "\n" < /proc/$p/environ; } 2>/dev/null | grep -qx "CODEX_HOME=$H"; then echo "kill $p $(cat /proc/$p/comm)"; kill $p 2>/dev/null; fi
done
