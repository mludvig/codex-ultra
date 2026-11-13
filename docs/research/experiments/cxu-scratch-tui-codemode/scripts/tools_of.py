#!/usr/bin/env python3
"""tools_of.py TRACE_ROOT : per agent_path, list tool names in the first inference request + collab mentions in exec description."""
import json, glob, sys, re
for d in sorted(glob.glob(sys.argv[1] + "/*/")):
    ap = None; done = set()
    for l in open(d + "trace.jsonl"):
        e = json.loads(l); p = e["payload"]
        if p["type"] == "thread_started": ap = p.get("agent_path") or ap
        if p["type"] == "inference_started" and e.get("thread_id") not in done:
            done.add(e.get("thread_id"))
            ref = [v for v in p.values() if isinstance(v, dict) and "path" in v]
            if not ref: continue
            body = json.load(open(d + ref[0]["path"]))
            req = body.get("request", body)
            tools = req.get("tools") or []
            names = []
            for t in tools:
                n = t.get("name") or t.get("type")
                if t.get("type") == "namespace": n = "ns:" + t.get("name", "") + "[" + ",".join(x.get("name", "") for x in t.get("tools", [])) + "]"
                names.append(n)
            exec_desc = " ".join(t.get("description", "") for t in tools if t.get("name") == "exec")
            nested = sorted(set(re.findall(r"collaboration__\w+", exec_desc)))
            print(ap, e.get("thread_id", "")[-6:], "tools=", names, "exec-nested-collab=", nested)
