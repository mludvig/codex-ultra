#!/usr/bin/env python3
"""Fire one async run directly (same path as workflow_start). usage: fire.py TUI_HOME THREAD MODE [tooloutput] [secs]"""
import json, os, subprocess, sys, uuid, time
B = "/tmp/cxu-scratch-mcp-driver"
home, tid, mode = sys.argv[1:4]
to = len(sys.argv) > 4 and sys.argv[4] == "tooloutput"
secs = int(sys.argv[5]) if len(sys.argv) > 5 else 0
rid = "fire-%s%s-%s" % (mode, "-to" if to else "", uuid.uuid4().hex[:6])
rd = os.path.join(B, "runs", rid); os.makedirs(rd)
json.dump({"workflow": "pad", "args": {"n": 1, "secs": secs}, "transport": "exec", "notify": mode, "tool_output": to,
           "thread_id": tid}, open(rd + "/spec.json", "w"))
env = dict(os.environ, CXU_TUI_HOME=home, CXU_LOG=B + "/logs/fire.log", CXU_WORKER_HOME=B + "/homes/worker")
subprocess.run([sys.executable, "-I", B + "/proto/cxu_orch.py", "--runner", rd], env=env, timeout=600,
               stdout=open(rd + "/runner.log", "w"), stderr=subprocess.STDOUT)
print(time.strftime("%T"), rid, [l.strip()[:300] for l in open(rd + "/journal.jsonl") if '"notified"' in l])
