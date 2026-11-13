#!/bin/bash
# log RSS of scratch-home codex-code-mode-host processes; kill only those (scratch CODEX_HOME) if > 6.5GB
OUT=/tmp/cxu-scratch-cmverify/v8-watch.log; : > $OUT
for i in $(seq 1 600); do
  for p in $(pgrep -x codex-code-mode); do
    tr '\0' '\n' < /proc/$p/environ 2>/dev/null | grep -q '^CODEX_HOME=/tmp/cxu-scratch-cmverify' || continue
    r=$(awk '/VmRSS/{print $2}' /proc/$p/status 2>/dev/null)
    [ -n "$r" ] && echo "$(date +%s) pid=$p rss_kb=$r" >> $OUT
    [ -n "$r" ] && [ "$r" -gt 6500000 ] && { echo "KILL $p" >> $OUT; kill -9 $p; }
  done
  sleep 0.5
done
