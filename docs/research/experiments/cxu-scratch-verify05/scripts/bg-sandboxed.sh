#!/bin/sh
setsid nohup sh -c 'sleep 12; ls /tmp/codex-daemon-1000 >/dev/null 2>&1; e=$?; echo "$(date +%T) daemon_dir_ls_exit=$e" > /tmp/cxu-scratch-verify05/repo/bg-sandboxed.marker' >/dev/null 2>&1 &
echo "launched sandboxed"
