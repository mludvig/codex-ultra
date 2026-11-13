import json, subprocess, sys, select, time
# usage: appserver_turn.py <cwd> <prompt> <turn_extra_json> [codex args...]
cwd, prompt, extra = sys.argv[1], sys.argv[2], json.loads(sys.argv[3])
p = subprocess.Popen(["codex", *sys.argv[4:], "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
def send(o): p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
def pump(until, want_id=None, want_method=None):
    while time.time() < until:
        r, _, _ = select.select([p.stdout], [], [], 1)
        if not r: continue
        line = p.stdout.readline()
        if not line: return None
        m = json.loads(line)
        if "id" in m and "method" in m:
            send({"id": m["id"], "error": {"code": -32000, "message": "declined"}}); continue
        if want_id is not None and m.get("id") == want_id: return m
        if want_method and m.get("method") == want_method: return m
        if m.get("method") == "item/completed" and m["params"]["item"].get("type") == "agentMessage":
            print("AGENT:", m["params"]["item"].get("text", "")[:200])
    return None
send({"id": 0, "method": "initialize", "params": {"clientInfo": {"name": "cxu", "title": None, "version": "0"}, "capabilities": {"experimentalApi": True}}})
pump(time.time() + 60, 0); send({"method": "initialized"})
send({"id": 1, "method": "thread/start", "params": {"cwd": cwd, "approvalPolicy": "never", "sandbox": "read-only"}})
tid = pump(time.time() + 60, 1)["result"]["thread"]["id"]; print("thread", tid)
send({"id": 2, "method": "turn/start", "params": {"threadId": tid, "input": [{"type": "text", "text": prompt}], **extra}})
r = pump(time.time() + 60, 2); print("turn/start ->", json.dumps(r)[:300])
r = pump(time.time() + 240, None, "turn/completed"); print("completed", json.dumps(r)[:200] if r else None)
p.stdin.close(); p.terminate()
