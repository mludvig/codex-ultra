#!/usr/bin/env python3
"""conc_an.py RUN : child inference overlap, latencies, errors for a concurrency run."""
import json, glob, sys, re, statistics
S = "/tmp/cxu-scratch-tui-codemode"; R = f"{S}/runs/{sys.argv[1]}"
evs = []
for d in glob.glob(R + "/trace/*/"):
    for l in open(d + "trace.jsonl"):
        evs.append(json.loads(l))
evs.sort(key=lambda e: (e["wall_time_unix_ms"], e["seq"]))
root = None; tpath = {}
for e in evs:
    p = e["payload"]
    if p["type"] == "thread_started" and p.get("agent_path") and e.get("thread_id"):
        tpath[e["thread_id"]] = p["agent_path"]
# map thread_id -> agent_path also via first turn of thread when thread_started lacks thread_id
inf = {}; errs = []; calls = {}
for e in evs:
    p = e["payload"]; tid = e.get("thread_id"); t = e["wall_time_unix_ms"]
    if p["type"] == "inference_started": calls[p["inference_call_id"]] = [tid, t, None]
    if p["type"] in ("inference_completed", "inference_failed") and p.get("inference_call_id") in calls:
        calls[p["inference_call_id"]][2] = t
        if p["type"] == "inference_failed": errs.append(str({k: v for k, v in p.items() if not isinstance(v, dict)})[:200])
    if p["type"] == "protocol_event_observed" and p.get("event_type") in ("error", "stream_error"): errs.append(p.get("event_type"))
for tid, a, b in calls.values(): inf.setdefault(tid, []).append([a, b])
first = min(e["wall_time_unix_ms"] for e in evs)
threads = [tid for tid in inf if tid]
root_tid = None
for e in evs:
    if e["payload"]["type"] == "code_cell_started": root_tid = e.get("thread_id"); break
child = {tid: v for tid, v in inf.items() if tid != root_tid}
iv = [(a, b) for v in child.values() for a, b in v if b]
pts = sorted([(a, 1) for a, b in iv] + [(b, -1) for a, b in iv])
cur = mx = 0
for _, d in pts: cur += d; mx = max(mx, cur)
lat = [b - a for a, b in iv]
cs = [v[0][0] for v in child.values()]; ce = [max(b for a, b in v if b) for v in child.values() if any(b for a, b in v)]
print(f"children={len(child)} inferences={len(iv)} max_concurrent_child_inference={mx} "
      f"inf_latency_ms median={int(statistics.median(lat)) if lat else 0} max={max(lat) if lat else 0} "
      f"first_child_inf_start->last_child_inf_end_ms={(max(ce)-min(cs)) if ce else 0} child_start_spread_ms={(max(cs)-min(cs)) if cs else 0} errors={len(errs)} {errs[:3]}")
err = open(R + "/err.txt").read()
print("stderr throttle/429/rate mentions:", len(re.findall(r"(?i)throttl|429|rate.?limit|too many requests", err)))
fin = None
for l in open(R + "/out.jsonl"):
    try: e = json.loads(l)
    except Exception: continue
    if e.get("type") == "item.completed" and e["item"].get("type") == "agent_message": fin = e["item"]["text"]
m = re.search(r"CONC .*", fin or ""); print(m.group(0) if m else (fin or "")[:300])
print(open(R + "/rc.txt").read().strip())
