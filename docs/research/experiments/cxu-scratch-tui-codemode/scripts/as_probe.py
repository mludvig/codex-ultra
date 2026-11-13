#!/usr/bin/env python3
"""as_probe.py SOCK SCENARIO OUTDIR : drive a scratch codex app-server over JSON-RPC with code-mode prompts.
Scenarios: long | boundary | interrupt. Scratch use only."""
import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wsuds import WSRPC
S = "/tmp/cxu-scratch-tui-codemode"
sock, scen, out = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out, exist_ok=True)
c = WSRPC(sock, log=f"{out}/rpc.log")
c.handlers["item/commandExecution/requestApproval"] = lambda p: {"decision": "accept"}
c.handlers["item/fileChange/requestApproval"] = lambda p: {"decision": "accept"}
c.init()
T0 = time.time()
def ts(): return f"{time.time()-T0:7.2f}"
th = c.req("thread/start", {"cwd": f"{S}/ws"})["thread"]["id"]
print(ts(), "thread", th)
def show(m):
    meth = m.get("method", "")
    p = m.get("params", {})
    if meth in ("item/started", "item/completed"):
        it = p.get("item", {})
        extra = it.get("command") or it.get("tool") or it.get("text", "")[:80] or ""
        print(ts(), meth, it.get("type"), str(extra)[:120], it.get("status", ""), "thread=" + p.get("threadId", "")[-6:])
    elif meth in ("turn/started", "turn/completed"):
        print(ts(), meth, p.get("turn", {}).get("status"), "thread=" + p.get("threadId", "")[-6:])
    elif "arn" in meth or "rror" in meth or meth == "__server_request__":
        print(ts(), meth, json.dumps(p)[:300])
def turn(text, until="turn/completed", timeout=400, on_note=None):
    r = c.req("turn/start", {"threadId": th, "input": [{"type": "text", "text": text}]})
    tid = r["turn"]["id"]
    print(ts(), "turn/start ->", tid)
    end = time.time() + timeout
    while time.time() < end:
        m = c.notes.get(timeout=max(0.1, end - time.time()))
        show(m)
        if on_note and on_note(m, tid): pass
        if m.get("method") == until and m["params"].get("threadId") == th:
            return tid, m
    raise TimeoutError
def drain(sec):
    end = time.time() + sec
    while time.time() < end:
        try: show(c.notes.get(timeout=max(0.1, end - time.time())))
        except Exception: pass
P = lambda f: open(f"{S}/js/{f}").read()
if scen == "long":
    turn(P("t1.prompt"))
    tid, m = None, None
elif scen == "boundary":
    turn(P("t2.prompt"))
    print(ts(), "idle 40s; marker:", os.path.exists(f"{S}/ws/t2_marker.txt"))
    drain(40)
    print(ts(), "after idle marker:", os.path.exists(f"{S}/ws/t2_marker.txt"))
    turn(P("t2b.prompt").replace('"2"', '"%s"' % sys.argv[4] if len(sys.argv) > 4 else '"1"'))
    print(ts(), "marker:", open(f"{S}/ws/t2_marker.txt").read().strip())
elif scen == "interrupt":
    state = {"spawned": 0, "sent": False}
    def on(m, tid):
        if m.get("method") == "item/started" and m["params"]["item"].get("type") == "commandExecution" and m["params"].get("threadId") == th and not state["sent"]:
            time.sleep(5); state["sent"] = True
            print(ts(), "turn/interrupt", c.req("turn/interrupt", {"threadId": th, "turnId": tid}))
    turn(P("t4.prompt"), on_note=on)
    print(ts(), "drain 65s")
    drain(65)
    for f in ("t4_cell.txt", "t4_d1.txt", "t4_d2.txt"):
        p = f"{S}/ws/{f}"; print(f, time.strftime("%T", time.localtime(os.path.getmtime(p))) if os.path.exists(p) else "MISSING")
    turn('Tooling test continued. Call the `wait` tool exactly once with the cell_id of the exec cell you started earlier in this thread (use the exact id string) and yield_time_ms 5000. Then reply with the exact raw text that the wait tool returned (including any error). Do not call any other tool.')
print(ts(), "done")
