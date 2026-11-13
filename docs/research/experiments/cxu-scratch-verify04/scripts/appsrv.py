#!/usr/bin/env python3
# Minimal app-server JSON-RPC client: sends initialize then a list of requests from argv[1] (JSON list of [method, params]).
import subprocess, json, sys, os, time, select
reqs = json.loads(sys.argv[1])
extra = json.loads(sys.argv[2]) if len(sys.argv) > 2 else []
p = subprocess.Popen(["codex"] + extra + ["app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open("/tmp/cxu-scratch-verify04/appsrv.stderr", "w"), text=True, bufsize=1)
def send(o): p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
def read_until(id_, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([p.stdout], [], [], 1)
        if not r: continue
        line = p.stdout.readline()
        if not line: break
        o = json.loads(line)
        if o.get("id") == id_ and ("result" in o or "error" in o):
            return o
        else:
            print("NOTIF", json.dumps(o)[:300], file=sys.stderr)
send({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"clientInfo": {"name": "verify04", "version": "0"}, "capabilities": {"experimentalApi": True}}})
read_until(0)
send({"jsonrpc": "2.0", "method": "initialized"})
for i, (m, params) in enumerate(reqs, 1):
    send({"jsonrpc": "2.0", "id": i, "method": m, "params": params})
    print(json.dumps(read_until(i), indent=1))
p.terminate()
