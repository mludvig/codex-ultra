#!/usr/bin/env python3
"""Summarise measurement runs: logs/m/<cond>-<i>.jsonl + homes/h7<cond>/{sessions,hooklog.jsonl}.
Per run: secs, root spawn_agent count, SubagentStart count, grandchild spawns, CHILD/FULL text in
children, total tokens (root+children, from rollout token_count), recall of the 10 planted bugs."""
import glob, json, re, sys
P = "/tmp/cxu-scratch-standing-mode"
PLANTED = {("textutil", 6), ("textutil", 11), ("stats", 11), ("stats", 17), ("cache", 12),
           ("cache", 19), ("dates", 5), ("dates", 22), ("kvconf", 9), ("kvconf", 17)}
times = {}
for l in open(f"{P}/logs/m/times.txt"):
    c, i, rc, s = l.split()
    times[(c, i)] = (rc, int(s.split("=")[1]))

def rollout(home, tid):
    g = glob.glob(f"{home}/sessions/*/*/*/rollout-*{tid}.jsonl")
    return g[0] if g else None

FORK_MARK = "You are now a newly spawned child agent"

def scan(path):
    """Counts only the thread's own items: for forked children, items before the fork marker are
    inherited parent history and are skipped (spawns/calls); developer-text flags look at all."""
    lines = [json.loads(l) for l in open(path)]
    own_from = 0
    for n, o in enumerate(lines):
        p = o.get("payload", {})
        if o.get("type") == "response_item" and p.get("type") == "message" and FORK_MARK in json.dumps(p):
            own_from = n
    spawns, calls, child_txt, full_txt, tot = [], 0, False, False, 0
    for n, o in enumerate(lines):
        p = o.get("payload", {})
        if n >= own_from and o.get("type") == "response_item" and p.get("type") in ("function_call", "custom_tool_call"):
            calls += 1
            if p.get("name") == "spawn_agent":
                a = json.loads(p.get("arguments") or "{}")
                spawns.append((a.get("task_name"), a.get("fork_turns")))
        if o.get("type") == "response_item" and p.get("type") == "message" and p.get("role") == "developer":
            t = " ".join(c.get("text", "") for c in p.get("content", []))
            child_txt |= "You are a worker sub-agent" in t
            full_txt |= "Ultra mode is on" in t
        if o.get("type") == "event_msg" and p.get("type") == "token_count" and p.get("info"):
            tot = p["info"]["total_token_usage"]["total_tokens"]
    return spawns, calls, child_txt, full_txt, tot

sel = sys.argv[1:] or None
rows = []
for f in sorted(glob.glob(f"{P}/logs/m/*-*.jsonl")):
    c, i = f.rsplit("/", 1)[1][:-6].split("-")
    if sel and c not in sel:
        continue
    home = f"{P}/homes/h7{c}"
    tid, final = None, ""
    for l in open(f):
        o = json.loads(l)
        if o.get("type") == "thread.started":
            tid = o["thread_id"]
        if o.get("type") == "item.completed" and o["item"].get("type") == "agent_message":
            final = o["item"]["text"]
    if not tid:
        continue
    rs, rcalls, _, rfull, rtok = scan(rollout(home, tid))
    subs = [json.loads(l) for l in open(f"{home}/hooklog.jsonl")]
    subs = [s for s in subs if s["ev"] == "SubagentStart" and s["sid"] == tid]
    # descendants via session_meta.parent_thread_id (independent of the hook log)
    parent = {}
    for rp in glob.glob(f"{home}/sessions/*/*/*/rollout-*.jsonl"):
        m = json.loads(open(rp).readline())["payload"]
        if m.get("parent_thread_id"):
            parent[rp] = m["parent_thread_id"]
    ids = {rp: rp[-41:-6] for rp in parent}
    depth = {}
    def d(rp):
        pt = parent[rp]
        if pt == tid: return 1
        up = [q for q in parent if ids[q] == pt]
        return d(up[0]) + 1 if up else None
    kids = [(rp, d(rp)) for rp in parent]
    kids = [(rp, k) for rp, k in kids if k]
    gspawn, ctext, cfull, ctok = 0, 0, 0, 0
    deep = sum(1 for _, k in kids if k >= 2)
    for rp, k in kids:
        cs, _, ct, cf, tk = scan(rp)
        gspawn += len(cs); ctext += ct; cfull += cf; ctok += tk
    found = {(m, int(n)) for m, n in re.findall(r"pkg/(\w+)\.py:(\d+)", final)}
    hit = sum(1 for (m, n) in PLANTED if any(m == fm and abs(n - fn) <= 1 for fm, fn in found))
    rc, secs = times.get((c, i), ("?", 0))
    rows.append((c, i, rc, secs, len(rs), len(subs), f"{len(kids)}/{deep}", gspawn, ctext, cfull, rtok, ctok, hit,
                 ",".join(f"{t}:{ft}" for t, ft in rs)))
print("cond i rc secs root_spawns substart desc/depth>=2 desc_spawn_calls desc_has_CHILD desc_has_FULL root_tok child_tok recall/10 spawn(task:fork)")
for r in rows:
    print(*r)
