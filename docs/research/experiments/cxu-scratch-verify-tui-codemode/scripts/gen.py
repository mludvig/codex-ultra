#!/usr/bin/env python3
"""gen.py BIN HOME RUN: two threads on one stdio app-server; report each thread's yielded cell id."""
import os, subprocess, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asio import AS
V = "/tmp/cxu-scratch-verify-tui-codemode"
binp, home, run = sys.argv[1:4]
ws = f"{V}/ws-{run}"; os.makedirs(ws, exist_ok=True); os.makedirs(f"{V}/runs/{run}", exist_ok=True)
subprocess.run("git init -q 2>/dev/null; echo r > README.md", shell=True, cwd=ws)
cfgp = f"{home}/config.toml"
if f'[projects."{ws}"]' not in open(cfgp).read():
    open(cfgp, "a").write(f'\n[projects."{ws}"]\ntrust_level = "trusted"\n')
c = AS(binp, home, ws, f"{V}/runs/{run}/rpc.jsonl"); c.init()
P = "Tooling test. Call the `exec` tool exactly once with this raw JavaScript as input, verbatim:\n// @exec: {\"yield_time_ms\": 1000}\nawait new Promise(r => setTimeout(r, 4000)); text('done');\nIt yields with a cell ID. Do not call wait or any other tool. Reply with only: CELL <exact cell id string>."
for k in range(3):
    th = c.req("thread/start", {"cwd": ws, "sandbox": "workspace-write"})["thread"]["id"]
    c.req("turn/start", {"threadId": th, "input": [{"type": "text", "text": P}]})
    m, seen = c.until(lambda m: m.get("method") == "turn/completed" and m["params"].get("threadId") == th, 120)
    fin = [x["params"]["item"].get("text") for x in seen if x.get("method") == "item/completed" and x["params"]["item"].get("type") == "agentMessage"]
    print(f"thread#{k+1} {th[-6:]} final={fin}")
c.close()
