#!/usr/bin/env python3
"""reqdump.py <trace_dir> : print input items of each model request payload in a rollout trace."""
import json, sys, glob, os
for p in sorted(glob.glob(os.path.join(sys.argv[1], "payloads", "*.json")), key=lambda x: int(os.path.basename(x).split(".")[0])):
    d = json.load(open(p))
    def find(o):
        if isinstance(o, dict):
            if isinstance(o.get("input"), list) and o["input"] and isinstance(o["input"][0], dict) and "type" in o["input"][0]:
                return o["input"]
            for v in o.values():
                r = find(v)
                if r: return r
        elif isinstance(o, list):
            for v in o:
                r = find(v)
                if r: return r
    inp = find(d)
    if not inp: continue
    print("##", os.path.basename(p))
    for i, it in enumerate(inp):
        c = it.get("content")
        txt = "".join(x.get("text", "") for x in c) if isinstance(c, list) else str(c or it.get("arguments") or it.get("output") or "")
        print(i, it.get("type"), it.get("role") or it.get("name"), len(txt), repr(txt[:110]))
