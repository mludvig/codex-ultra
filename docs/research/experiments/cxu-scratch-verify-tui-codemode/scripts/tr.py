#!/usr/bin/env python3
"""tr.py TRACE_ROOT [timeline|conc|tools]  -- verifier's own rollout-trace analyzer."""
import glob, json, os, sys, statistics

root = sys.argv[1]
mode = sys.argv[2] if len(sys.argv) > 2 else "timeline"
evs = []
for f in glob.glob(os.path.join(root, "*", "trace.jsonl")):
    d = os.path.dirname(f)
    for l in open(f):
        e = json.loads(l); e["_d"] = d; evs.append(e)
evs.sort(key=lambda e: (e["wall_time_unix_ms"], e["seq"]))
if not evs:
    sys.exit("no events")
t0 = evs[0]["wall_time_unix_ms"]
path = {}
for e in evs:
    p = e["payload"]
    if p.get("type") == "thread_started":
        path[p["thread_id"]] = p.get("agent_path")

def who(e):
    tid = e["payload"].get("thread_id") or e.get("thread_id")
    return path.get(tid, (tid or "")[-6:])

if mode == "timeline":
    for e in evs:
        p = e["payload"]; t = p.get("type")
        if t in ("protocol_event_observed",):
            et = p.get("event_type")
            if et not in ("task_started", "task_complete", "turn_aborted", "error", "warning"):
                continue
            print(f"{e['wall_time_unix_ms']-t0:8d} {who(e)!s:14s} event:{et}")
            continue
        if t in ("history_item_accepted", "tool_call_runtime_ended"):
            continue
        extra = []
        for k in ("runtime_cell_id", "status", "agent_path"):
            if k in p: extra.append(f"{k}={p[k]}")
        if "kind" in p and isinstance(p["kind"], dict): extra.append("kind=" + str(p["kind"].get("type")))
        if "requester" in p: extra.append("req=" + str(p["requester"].get("type")))
        print(f"{e['wall_time_unix_ms']-t0:8d} {who(e)!s:14s} {t} {' '.join(extra)}")
elif mode == "conc":
    st, en, fail = {}, {}, 0
    for e in evs:
        p = e["payload"]; t = p.get("type")
        if t == "inference_started":
            st[p["inference_call_id"]] = (e["wall_time_unix_ms"], p.get("thread_id"))
        elif t in ("inference_completed", "inference_failed"):
            en[p["inference_call_id"]] = e["wall_time_unix_ms"]
            if t == "inference_failed": fail += 1
    iv = [(s, en.get(i), th) for i, (s, th) in st.items() if path.get(th) != "/root" and i in en]
    pts = sorted([(s, 1) for s, _, _ in iv] + [(x, -1) for _, x, _ in iv], key=lambda z: (z[0], z[1]))
    cur = mx = 0
    for _, d in pts:
        cur += d; mx = max(mx, cur)
    durs = [x - s for s, x, _ in iv]
    kids = {th for _, _, th in iv}
    span = (max(x for _, x, _ in iv) - min(s for s, _, _ in iv)) if iv else 0
    print(json.dumps({"children": len(kids), "child_inferences": len(iv), "max_concurrent": mx,
                      "median_ms": int(statistics.median(durs)) if durs else None,
                      "max_ms": max(durs) if durs else None, "span_ms": span, "failed": fail}))
elif mode == "tools":
    for e in evs:
        p = e["payload"]
        if p.get("type") == "inference_started":
            rp = os.path.join(e["_d"], p["request_payload"]["path"])
            try:
                req = json.load(open(rp))
            except Exception:
                continue
            body = req.get("body", req)
            names = []
            for t in body.get("tools", []):
                n = t.get("name") or t.get("type")
                if t.get("type") == "namespace":
                    n = "ns:" + t.get("name", "") + "[" + ",".join(x.get("name", "") for x in t.get("tools", [])) + "]"
                names.append(n)
            print(who(e), body.get("model"), names)
