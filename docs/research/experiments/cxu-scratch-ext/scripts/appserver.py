import json, subprocess, sys, os, select, time
# usage: appserver.py '<json list of [method, params]>' [extra codex args...]
reqs = json.loads(sys.argv[1])
p = subprocess.Popen(["codex", *sys.argv[2:], "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
def send(o): p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
def recv(want_id, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([p.stdout], [], [], 1)
        if not r: continue
        line = p.stdout.readline()
        if not line: break
        m = json.loads(line)
        if m.get("id") == want_id and ("result" in m or "error" in m): return m
        print("NOTIF", line.strip()[:300], file=sys.stderr)
    return None
send({"id": 0, "method": "initialize", "params": {"clientInfo": {"name": "cxu", "title": None, "version": "0"}, "capabilities": {"experimentalApi": True}}})
recv(0)
send({"method": "initialized"})
for i, (m, params) in enumerate(reqs, start=1):
    send({"id": i, "method": m, "params": params})
    print(json.dumps(recv(i), indent=1))
p.stdin.close(); p.terminate()
