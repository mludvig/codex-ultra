#!/bin/bash
# time box: once g2K_bA2_t2 finishes, stop the bA2 session so turns t3/t4 do not run
S=/tmp/cxu-scratch-codemode-runtime
until [ -f $S/runs/g2K_bA2_t2/rc ]; do sleep 2; done
pkill -f 'ksess.sh bA 2 ' ; sleep 1
for p in $(pgrep -f 'codex|timeout'); do [ "$(readlink /proc/$p/cwd 2>/dev/null)" = "$S/g2/w/KbA2" ] && kill $p && echo "killed $p $(tr '\0' ' ' </proc/$p/cmdline 2>/dev/null | cut -c1-60)"; done
for t in t3 t4; do [ -d $S/runs/g2K_bA2_$t ] && [ ! -f $S/runs/g2K_bA2_$t/rc ] && echo aborted_timebox > $S/runs/g2K_bA2_$t/rc && echo "marked g2K_bA2_$t aborted"; done
date; echo done
