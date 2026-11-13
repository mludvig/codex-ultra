import json, subprocess, sys, select, time
# usage: appserver_goal.py <cwd> <objective> <timeout_s>
cwd, objective, tmo = sys.argv[1], sys.argv[2], int(sys.argv[3])
p = subprocess.Popen(["codex", "-c", "model_reasoning_effort=low", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
def send(o): p.stdin.write(json.dumps(o) + "\n"); p.stdin.flush()
def log(*a): print(time.strftime("%H:%M:%S"), *a, flush=True)
results = {}
def pump(until, want_id=None):
    while time.time() < until:
        r, _, _ = select.select([p.stdout], [], [], 1)
        if not r: continue
        line = p.stdout.readline()
        if not line: return "eof"
        m = json.loads(line)
        if "id" in m and "method" in m:  # server request
            log("SERVER-REQ", m["method"]); send({"id": m["id"], "error": {"code": -32000, "message": "declined by test"}}); continue
        if "id" in m:
            results[m["id"]] = m
            if m["id"] == want_id: return m
            continue
        meth = m.get("method"); prm = m.get("params", {})
        if meth in ("turn/started", "turn/completed"):
            t = prm.get("turn", {}); log(meth, t.get("id"), t.get("status"))
        elif meth in ("thread/goal/updated", "thread/goal/cleared"):
            g = prm.get("goal", {}); log(meth, g.get("status"), g.get("tokensUsed"))
            if g.get("status") in ("complete", "blocked"): return "goal-" + g.get("status")
        elif meth == "item/completed":
            it = prm.get("item", {})
            if it.get("type") in ("agentMessage", "commandExecution", "mcpToolCall", "dynamicToolCall"):
                log("item", it.get("type"), str(it.get("text") or it.get("command") or "")[:160])
    return "timeout"
send({"id": 0, "method": "initialize", "params": {"clientInfo": {"name": "cxu", "title": None, "version": "0"}, "capabilities": {"experimentalApi": True}}})
pump(time.time() + 60, 0); send({"method": "initialized"})
send({"id": 1, "method": "thread/start", "params": {"cwd": cwd, "approvalPolicy": "never", "sandbox": "workspace-write"}})
r = pump(time.time() + 60, 1); tid = r["result"]["thread"]["id"]; log("thread", tid)
send({"id": 2, "method": "thread/goal/set", "params": {"threadId": tid, "objective": objective}})
r = pump(time.time() + 60, 2); log("goal/set ->", json.dumps(r)[:300])
log("END", pump(time.time() + tmo))
p.stdin.close(); p.terminate()
