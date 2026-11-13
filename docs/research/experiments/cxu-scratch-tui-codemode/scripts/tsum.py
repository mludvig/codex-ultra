#!/usr/bin/env python3
"""Summarize codex rollout traces: tsum.py TRACE_ROOT [--full]
Prints, per trace dir, the timeline of payload events (relative ms) with tool names."""
import json, os, sys, glob

root = sys.argv[1]
full = "--full" in sys.argv
evs = []
for d in sorted(glob.glob(os.path.join(root, "*/"))):
    for l in open(os.path.join(d, "trace.jsonl")):
        e = json.loads(l)
        e["_dir"] = d
        evs.append(e)
if not evs:
    sys.exit("no events")
evs.sort(key=lambda e: (e["wall_time_unix_ms"], e["seq"]))
t0 = evs[0]["wall_time_unix_ms"]
skip = {"protocol_event_observed"} if not full else set()
for e in evs:
    p = e["payload"]
    typ = p.get("type")
    if typ in skip:
        et = p.get("event_type")
        if et not in ("task_started", "task_complete", "turn_aborted", "error", "warning", "exec_approval_request", "apply_patch_approval_request", "guardian_assessment"):
            continue
    info = {k: v for k, v in p.items() if k not in ("type",) and not isinstance(v, dict)}
    extra = ""
    for k in ("tool_name", "name", "agent_path", "status", "event_type", "tool_call_id", "reason"):
        if k in p:
            extra += f" {k}={p[k]}"
    tid = (e.get("thread_id") or "")[-6:]
    print(f"{e['wall_time_unix_ms']-t0:8d} {tid:6s} {typ}{extra}")
