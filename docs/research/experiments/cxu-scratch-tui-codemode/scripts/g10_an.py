#!/usr/bin/env python3
"""g10_an.py RUN : guardian assessments, approval requests, files, final for a G10 run."""
import json, glob, sys, os, re, statistics, collections
S = "/tmp/cxu-scratch-tui-codemode"; run = sys.argv[1]; R = f"{S}/runs/{run}"
ga = {}; appr = collections.Counter(); ev = collections.Counter()
for d in glob.glob(R + "/trace/*/"):
    for l in open(d + "trace.jsonl"):
        e = json.loads(l); p = e["payload"]
        if p["type"] != "protocol_event_observed": continue
        et = p.get("event_type"); ev[et] += 1
        if et in ("exec_approval_request", "apply_patch_approval_request", "request_permissions"): appr[et] += 1
        if et == "guardian_assessment":
            g = json.load(open(d + p["event_payload"]["path"]))
            g = g.get("msg", g)
            ga.setdefault(g["id"], []).append(g)
fin = {}
for gid, lst in ga.items():
    last = lst[-1]
    fin[gid] = (last.get("status"), last.get("started_at_ms"), last.get("completed_at_ms"), last.get("risk_level"), (last.get("review_reason") or ""), str(last.get("action", ""))[:120], last.get("rationale", "")[:160] if isinstance(last.get("rationale"), str) else "")
lat = [c - s for st, s, c, *_ in fin.values() if c and s]
print("guardian reviews:", len(fin), "statuses:", dict(collections.Counter(v[0] for v in fin.values())),
      "latency_ms:", sorted(lat), "median:", int(statistics.median(lat)) if lat else None)
for gid, v in list(fin.items())[:12]: print("  ", v[0], v[3], v[4], v[5], "|", v[6])
print("approval-request events:", dict(appr))
print("event types with approval/guardian/permission:", {k: v for k, v in ev.items() if re.search("approv|guard|permis", k or "")})
ws = f"{S}/ws-{run}"
print("ws files:", sorted(f for f in os.listdir(ws) if f.startswith("g10")) if os.path.isdir(ws) else None)
print("outside files:", sorted(f for f in os.listdir("/var/tmp/cxu-tuicm-g10") if f.startswith(run + "-")) if os.path.isdir("/var/tmp/cxu-tuicm-g10") else [])
last = None
if os.path.exists(R + "/out.jsonl"):
    for l in open(R + "/out.jsonl"):
        try: e = json.loads(l)
        except Exception: continue
        if e.get("type") == "item.completed" and e["item"].get("type") == "agent_message": last = e["item"]["text"]
    m = re.search(r"G10 .*", last or ""); print(m.group(0)[:1200] if m else (last or "")[:600])
    print(open(R + "/rc.txt").read().strip())
