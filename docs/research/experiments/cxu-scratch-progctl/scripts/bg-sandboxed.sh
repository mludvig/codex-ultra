#!/bin/sh
# scratch helper: detach a worker that writes a marker after 15 s, then return immediately
setsid nohup sh -c 'sleep 15; ls /tmp/codex-daemon-1000 >/dev/null 2>&1; echo "$(date +%T) daemon_dir_ls_exit=$? parent_gone" > /tmp/cxu-scratch-progctl/repo/bg-sandboxed.marker' >/dev/null 2>&1 < /dev/null &
echo "launched sandboxed"
