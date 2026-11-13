#!/usr/bin/env python3
"""g1as.py BIN HOME RUN SCENARIO [args] -- verifier G1 scenarios over a stdio scratch app-server.
Scenarios: long SLEEP_MS | bound | int | wake | warn"""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asio import AS

V = "/tmp/cxu-scratch-verify-tui-codemode"
binp, home, run, scen = sys.argv[1:5]
rest = sys.argv[5:]
out = f"{V}/runs/{run}"; os.makedirs(out, exist_ok=True)
ws = f"{V}/ws-{run}"
if not os.path.isdir(ws):
    os.makedirs(ws)
    subprocess.run("git init -q && echo r > README.md && git add README.md && git -c user.email=v@x -c user.name=v commit -qm init", shell=True, cwd=ws)
cfgp = f"{home}/config.toml"
if f'[projects."{ws}"]' not in open(cfgp).read():
    open(cfgp, "a").write(f'\n[projects."{ws}"]\ntrust_level = "trusted"\n')
c = AS(binp, home, ws, f"{out}/rpc.jsonl", trace=f"{out}/trace")
c.init()
th = c.req("thread/start", {"cwd": ws, "sandbox": "workspace-write"})["thread"]["id"]
P = lambda s: print(f"{c.ts():8.2f} {s}", flush=True)
P(f"thread {th}")

def js(name, **kw):
    s = open(f"{V}/js/{name}").read()
    for k, v in kw.items():
        s = s.replace(f"__{k}__", str(v))
    return s

WRAP = ("This is a tooling test. Call the `exec` tool exactly once, passing the JavaScript below as its input "
        "verbatim (it is raw JavaScript, not markdown). ")

def turn(text, timeout=400):
    r = c.req("turn/start", {"threadId": th, "input": [{"type": "text", "text": text}]})
    tid = r["turn"]["id"]; P(f"turn/start {tid}")
    m, seen = c.until(lambda m: m.get("method") == "turn/completed" and m["params"].get("threadId") == th, timeout)
    final = None
    for x in seen:
        if x.get("method") == "item/completed" and x["params"].get("threadId") == th and x["params"]["item"].get("type") == "agentMessage":
            final = x["params"]["item"].get("text")
    st = m["params"]["turn"].get("status") if m else "TIMEOUT"
    P(f"turn/completed status={st} final={final!r}")
    return tid, st, final, seen

def mt(p):
    try:
        return open(p).read().strip()
    except Exception:
        return None

def files(prefix):
    return {f: mt(f"{ws}/{f}") for f in sorted(os.listdir(ws)) if f.startswith(prefix)}

try:
    if scen == "long":
        sl = int(rest[0]) if rest else 50000
        _, st, final, _ = turn(WRAP + "If exec returns that the script is still running with a cell ID, call `wait` with that cell id until it completes. Then reply with the exact final output text of the cell.\n\n" + js("vlong.js", SLEEP=sl, TAG=run))
        P(f"marker={mt(f'{ws}/vl_marker_{run}.txt')}")
    elif scen == "bound":
        _, st, final, _ = turn(WRAP + "The cell yields after about 2 seconds and returns a cell ID. Do NOT call `wait` or any other tool afterwards. As soon as exec returns, end your turn by replying with only: CELL <id> (the exact cell id string).\n\n" + js("vbound.js", TAG=run))
        t_end1 = time.time()
        for i in range(9):
            time.sleep(5); P(f"idle +{5*(i+1)}s files={files('vb_')}")
        tsend = time.time()
        _, st2, f2, _ = turn("Reply with exactly the word PONG. Do not call any tool.")
        P(f"after PONG turn files={files('vb_')} (PONG turn sent at epoch {tsend:.3f})")
        for i in range(4):
            time.sleep(5); P(f"idle2 +{5*(i+1)}s files={files('vb_')}")
        cid = (final or "").replace("CELL", "").strip().strip('`"')
        t3 = time.time()
        _, st3, f3, _ = turn(f"Tooling test continued. Call the `wait` tool with cell_id \"{cid}\" and yield_time_ms 30000 (repeat if it is still running). Then reply with the exact final output text of the cell, or the exact error text. Do not call any other tool.")
        P(f"turn3 sent at epoch {t3:.3f}; files={files('vb_')}")
    elif scen == "int":
        r = c.req("turn/start", {"threadId": th, "input": [{"type": "text", "text": WRAP + "If exec returns a cell ID because the script is still running, call `wait` on it until done. Then reply with the exact final output text of the cell.\n\n" + js("vint.js", TAG=run)}]})
        tid = r["turn"]["id"]; P(f"turn/start {tid}")
        m, seen = c.until(lambda m: m.get("method") == "item/started" and m["params"].get("threadId") == th and m["params"]["item"].get("type") == "commandExecution", 120)
        P(f"root commandExecution started: {bool(m)}")
        time.sleep(6)
        tint = time.time()
        P(f"turn/interrupt -> {c.req('turn/interrupt', {'threadId': th, 'turnId': tid})} epoch={tint:.3f}")
        m, seen = c.until(lambda m: m.get("method") == "turn/completed" and m["params"].get("threadId") == th, 60)
        P(f"turn/completed status={m and m['params']['turn'].get('status')}")
        time.sleep(18)
        _, st2, f2, _ = turn("Reply with exactly the word PONG. Do not call any tool.")
        for i in range(8):
            time.sleep(5); P(f"after-int +{5*(i+1)}s files={files('vi_')}")
        _, st3, f3, _ = turn("Tooling test continued. Call the `wait` tool exactly once with the cell id of the exec cell you started earlier in this thread (exact id string) and yield_time_ms 5000. Then reply with the exact raw text that wait returned, including any error. Do not call any other tool.")
        P(f"interrupt epoch={tint:.3f} files={files('vi_')}")
    elif scen == "wake":
        _, st, final, _ = turn(WRAP + "The cell yields after about 2 seconds and returns a cell ID. Do NOT call `wait` or any other tool afterwards. As soon as exec returns, end your turn by replying with only: CELL <id>.\n\n" + js("vwake.js", TAG=run))
        P("idle; watching for automatic turns")
        m, seen = c.until(lambda m: m.get("method") == "turn/started" and m["params"].get("threadId") == th, 70)
        P(f"auto turn started on root: {bool(m)} marker={mt(f'{ws}/vw_marker_{run}.txt')}")
        if m:
            m2, _ = c.until(lambda m: m.get("method") == "turn/completed" and m["params"].get("threadId") == th, 120)
            P(f"auto turn completed: {m2 and m2['params']['turn'].get('status')} marker={mt(f'{ws}/vw_marker_{run}.txt')}")
        time.sleep(3)
        P(f"end marker={mt(f'{ws}/vw_marker_{run}.txt')}")
    elif scen == "warn":
        _, st, final, _ = turn("Reply with exactly the word PONG. Do not call any tool.")
        _, st, final, _ = turn("Reply with exactly the word PING. Do not call any tool.")
finally:
    time.sleep(1)
    c.close()
    meths = {}
    for l in open(f"{out}/rpc.jsonl"):
        e = json.loads(l)
        if e["dir"] == "in" and "method" in e["msg"]:
            meths[e["msg"]["method"]] = meths.get(e["msg"]["method"], 0) + 1
    P("methods " + json.dumps(meths))
    for l in open(f"{out}/rpc.jsonl"):
        e = json.loads(l)
        mm = e["msg"].get("method", "")
        if e["dir"] == "in" and ("arning" in mm or mm == "error"):
            P(f"WARN {mm} {json.dumps(e['msg'].get('params'))[:300]}")
