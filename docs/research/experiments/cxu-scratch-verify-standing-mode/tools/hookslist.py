#!/usr/bin/env python3
"""Spawn a stdio `codex app-server` for a SCRATCH CODEX_HOME and call hooks/list.
usage: CODEX_HOME=<scratch> hookslist.py <codex-binary> <cwd>"""
import json, os, subprocess, sys
assert "/tmp/cxu-scratch-verify-standing-mode/" in os.environ["CODEX_HOME"], "scratch only"
binp, cwd = sys.argv[1], sys.argv[2]
p = subprocess.Popen([binp, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.DEVNULL, text=True, cwd=cwd)
def send(o): p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
def wait(i):
    for line in p.stdout:
        o = json.loads(line)
        if o.get("id") == i: return o
send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "vtest", "version": "0"}}})
wait(1)
send({"jsonrpc": "2.0", "method": "initialized"})
send({"jsonrpc": "2.0", "id": 2, "method": "hooks/list", "params": {"cwds": [cwd]}})
r = wait(2)
p.terminate()
print(json.dumps(r["result"] if "result" in r else r))
