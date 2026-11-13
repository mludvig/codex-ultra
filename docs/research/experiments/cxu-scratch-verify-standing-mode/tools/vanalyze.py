#!/usr/bin/env python3
"""vanalyze.py <cond>... : per-run metrics for logs/beh/<cond>-<i>.jsonl using <home>/sessions rollouts."""
import json, glob, os, re, sys, statistics as st
V = "/tmp/cxu-scratch-verify-standing-mode"
DEAD = ["slugify_legacy", "legacy_total", "void", "restock_all", "_rebuild_index", "handle_debug", "to_html"]
ALIVE = ["handle_ping", "handle_search", "handle_order", "to_csv", "to_json", "truncate", "normalize_ws", "title_case",
         "format_money", "parse_money", "seed", "low_stock_report", "dispatch", "make_invoice", "tax_for", "price_of",
         "register", "low_stock", "from_cents", "to_cents", "amount", "render", "slugify", "search", "level", "add", "remove", "main"]
times = {}
for l in open(f"{V}/logs/beh/times.txt"):
    c, i, rc, s = l.split(); times[(c, int(i))] = float(s.split("=")[1])
def load(f):
    return [json.loads(l) for l in open(f)]
def last_total(rows):
    t = 0
    for r in rows:
        p = r.get("payload", {})
        if r.get("type") == "event_msg" and p.get("type") == "token_count" and p.get("info"):
            t = p["info"]["total_token_usage"]["total_tokens"]
    return t
def calls(rows, name, after_marker=False):
    out = []
    start = 0
    if after_marker:
        for idx, r in enumerate(rows):
            p = r.get("payload", {})
            if r.get("type") == "response_item" and p.get("type") == "message" and "newly spawned child agent" in "".join(x.get("text", "") for x in p.get("content", []) if isinstance(x, dict)):
                start = idx; break
    for r in rows[start:]:
        p = r.get("payload", {})
        if r.get("type") == "response_item" and p.get("type") == "function_call" and p.get("name") == name:
            try: out.append(json.loads(p.get("arguments") or "{}"))
            except Exception: out.append({})
    return out
for cond in sys.argv[1:]:
    home = f"{V}/homes/{cond}"
    metas = {}
    for f in glob.glob(f"{home}/sessions/*/*/*/*.jsonl"):
        rows = load(f); m = rows[0]["payload"]; metas[m["id"]] = (m, rows)
    res = []
    for i in range(1, 20):
        jf = f"{V}/logs/beh/{cond}-{i}.jsonl"
        if not os.path.exists(jf): break
        ev = load(jf)
        tid = ev[0]["thread_id"]
        final = [x["item"]["text"] for x in ev if x.get("type") == "item.completed" and x["item"].get("type") == "agent_message"]
        final = final[-1] if final else ""
        listed = set(re.findall(r"\.py:(?:[A-Za-z_]\w*\.)?([A-Za-z_]\w*)[\]`]", final))
        rec = sum(1 for d in DEAD if d in listed); fp = sorted(a for a in ALIVE if a in listed)
        m, rows = metas[tid]
        sp = calls(rows, "spawn_agent")
        kids = [(mm, rr) for k, (mm, rr) in metas.items() if mm.get("parent_thread_id") == tid]
        others = [k for k, (mm, rr) in metas.items() if mm.get("session_id") == tid and k != tid and not mm.get("parent_thread_id")]
        gk = sum(len(calls(rr, "spawn_agent", True)) for mm, rr in kids)
        # descendants at depth >=2
        kid_ids = {mm["id"] for mm, rr in kids}
        gkids = [mm for k, (mm, rr) in metas.items() if mm.get("parent_thread_id") in kid_ids]
        tok_root = last_total(rows); tok_kids = sum(last_total(rr) for mm, rr in kids)
        names = [s.get("task_name") for s in sp]; forks = sorted({str(s.get("fork_turns")) for s in sp})
        ver = any(re.search(r"verif|audit|check|review", n or "", re.I) and not re.search(r"_audit$", n or "") for n in names)
        crit = any(re.search(r"critic|complete", n or "", re.I) for n in names)
        res.append(dict(i=i, spawns=len(sp), names=names, forks=forks, gk=gk, gkids=len(gkids), others=len(others),
                        secs=times.get((cond, i)), tok_root=tok_root, tok_kids=tok_kids, rec=rec, fp=fp, ver=ver, crit=crit,
                        ver_field=m.get("cli_version")))
    print(f"### {cond} n={len(res)}")
    for r in res:
        print(f"  {r['i']} v{r['ver_field']} spawns={r['spawns']} forks={r['forks']} names={r['names']} grandkid_spawns={r['gk']} depth2={r['gkids']} "
              f"secs={r['secs']:.0f} tok={r['tok_root']//1000}k+{r['tok_kids']//1000}k recall={r['rec']}/7 fp={r['fp']}")
    s = [r['secs'] for r in res]; t = [r['tok_root'] + r['tok_kids'] for r in res]
    print(f"  median secs {st.median(s):.0f} ({min(s):.0f}-{max(s):.0f}); median total tok {st.median(t)/1000:.0f}k; "
          f"runs with spawns {sum(1 for r in res if r['spawns'])}/{len(res)}; spawns {[r['spawns'] for r in res]}; recall {[r['rec'] for r in res]}")
