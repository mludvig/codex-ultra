#!/usr/bin/env python3
"""g9check.py RUN : summarize a G9 run: agent paths started, files, final text, hook log."""
import json, os, sys, glob
S = "/tmp/cxu-scratch-tui-codemode"; run = sys.argv[1]; R = f"{S}/runs/{run}"
paths = []
for d in glob.glob(f"{R}/trace/*/"):
    for l in open(d + "trace.jsonl"):
        p = json.loads(l)["payload"]
        if p["type"] == "thread_started" and p.get("agent_path"): paths.append(p["agent_path"])
deep = sorted(set(x for x in paths if x.count("/") >= 3))
print("agent_paths:", sorted(set(paths)), "grandchildren:", deep)
for f in ("g9_p1.txt", "g9_p2.txt", "g9p_p1.txt", "g9p_p2.txt"):
    print(f, "yes" if os.path.exists(f"{S}/ws-{run}/{f}") else "NO")
last = None
for l in open(f"{R}/out.jsonl"):
    try: e = json.loads(l)
    except Exception: continue
    if e.get("type") == "item.completed" and e["item"].get("type") == "agent_message": last = e["item"]["text"]
print("final:", (last or "")[:900])
print(open(f"{R}/rc.txt").read().strip())
