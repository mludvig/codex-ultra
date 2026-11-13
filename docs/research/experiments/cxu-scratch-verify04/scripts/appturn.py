#!/usr/bin/env python3
# Minimal app-server client: thread/start, then one turn/start with extra params; waits for turn/completed.
import subprocess, json, sys, time, select
cwd, text, extra_turn = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
extra_thread = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
wait_goal = len(sys.argv) > 5 and sys.argv[5] == "goal"
p = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open("/tmp/cxu-scratch-verify04/appturn.stderr", "w"), text=True, bufsize=1, cwd=cwd)
def send(o): p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
def pump(pred, timeout=400):
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([p.stdout], [], [], 1)
        if not r: continue
        line = p.stdout.readline()
        if not line: return None
        o = json.loads(line)
        m = o.get("method")
        if m in ("turn/started", "turn/completed", "thread/goal/updated", "error") or "error" in o:
            print("EVT", m, json.dumps(o.get("params", o))[:300], flush=True)
        if "id" in o and "method" in o:  # server request -> decline
            print("SERVER-REQ", m, json.dumps(o.get("params"))[:300], flush=True)
            send({"jsonrpc": "2.0", "id": o["id"], "result": {"decision": "decline"}})
        if pred(o): return o
send({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"clientInfo": {"name": "verify04", "version": "0"}, "capabilities": {"experimentalApi": True}}})
pump(lambda o: o.get("id") == 0)
send({"jsonrpc": "2.0", "method": "initialized"})
send({"jsonrpc": "2.0", "id": 1, "method": "thread/start", "params": dict({"cwd": cwd}, **extra_thread)})
r = pump(lambda o: o.get("id") == 1)
tid = r["result"]["thread"]["id"]; print("THREAD", tid, flush=True)
if wait_goal:
    send({"jsonrpc": "2.0", "id": 2, "method": "thread/goal/set", "params": {"threadId": tid, "objective": text}})
    print("GOALSET", json.dumps(pump(lambda o: o.get("id") == 2))[:300], flush=True)
    pump(lambda o: o.get("method") == "thread/goal/updated" and o["params"].get("goal", {}).get("status") in ("complete", "blocked"), timeout=600)
else:
    send({"jsonrpc": "2.0", "id": 2, "method": "turn/start", "params": dict({"threadId": tid, "input": [{"type": "text", "text": text}]}, **extra_turn)})
    pump(lambda o: o.get("id") == 2)
    pump(lambda o: o.get("method") == "turn/completed")
p.terminate()
