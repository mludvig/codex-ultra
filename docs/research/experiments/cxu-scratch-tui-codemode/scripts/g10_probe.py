#!/usr/bin/env python3
"""g10_probe.py SOCK RUN N [SANDBOX|-] [APPROVAL] : app-server G10 run; logs guardian reviews + client approval requests. Scratch only."""
import sys, os, json, time, subprocess, collections, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from wsuds import WSRPC
S = "/tmp/cxu-scratch-tui-codemode"
sock, run, N = sys.argv[1], sys.argv[2], int(sys.argv[3])
out = f"{S}/runs/{run}"; os.makedirs(out, exist_ok=True)
ws = f"{S}/ws-{run}"
if not os.path.isdir(ws + "/.git"):
    os.makedirs(ws, exist_ok=True)
    subprocess.run(f"cd {ws} && git init -q && echo r > README.md && git add README.md && git -c user.email=x@y -c user.name=x commit -qm init", shell=True, check=True)
c = WSRPC(sock, log=f"{out}/rpc.log")
reqs = []
def h(kind):
    def f(p): reqs.append((time.time(), kind, p.get("threadId", "")[-6:])); return {"decision": "decline"}
    return f
for m in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval", "item/permissions/requestApproval"):
    c.handlers[m] = h(m)
c.init()
T0 = time.time()
js = open(os.environ.get("G10_JS", f"{S}/js/g10.tmpl")).read().replace("__N__", str(N)).replace("__RUN__", run)
P = ("This is a tooling test. Call the `exec` tool exactly once, passing the following JavaScript source VERBATIM as its input (it is raw JavaScript, not markdown). "
     "If exec returns 'Script running with cell ID ...', call `wait` with that cell_id (yield_time_ms 60000) until it reports completed, failed or terminated. Then reply with the exact final output text of the cell.\n\n" + js)
tp = {"cwd": ws}
if len(sys.argv) > 4 and sys.argv[4] != "-": tp["sandbox"] = sys.argv[4]
if len(sys.argv) > 5 and sys.argv[5] != "-": tp["approvalPolicy"] = sys.argv[5]
if len(sys.argv) > 6: tp["approvalsReviewer"] = sys.argv[6]
tr = c.req("thread/start", tp); th = tr["thread"]["id"]
print("thread", th[-6:], "approvalPolicy=", tr.get("approvalPolicy"), "reviewer=", tr.get("approvalsReviewer"), "sandbox=", tr.get("sandbox"))
c.req("turn/start", {"threadId": th, "input": [{"type": "text", "text": P}]})
rev = {}; last = ""
end = time.time() + 480
while time.time() < end:
    m = c.notes.get(timeout=max(0.1, end - time.time()))
    meth = m.get("method", ""); p = m.get("params", {})
    if meth == "item/autoApprovalReview/started":
        rev.setdefault(p["reviewId"], {})["start"] = p
    elif meth == "item/autoApprovalReview/completed":
        rev.setdefault(p["reviewId"], {})["done"] = p
    elif meth == "item/completed" and p.get("threadId") == th and p["item"].get("type") == "agentMessage":
        last = p["item"].get("text", "")
    elif meth == "turn/completed" and p.get("threadId") == th:
        print(f"{time.time()-T0:6.1f} root turn/completed status={p['turn'].get('status')} error={str(p['turn'].get('error'))[:200]}")
        break
    elif ("arn" in meth or "rror" in meth) and "delta" not in meth.lower():
        print(f"{time.time()-T0:6.1f} {meth} thread=..{p.get('threadId','')[-6:]} {json.dumps(p)[:260]}")
wall = time.time() - T0
lat = []; st = collections.Counter(); rows = []
for rid, r in rev.items():
    d = r.get("done")
    if not d: st["no-completion"] += 1; continue
    lat.append(d["completedAtMs"] - d["startedAtMs"]); rv = d["review"]; st[rv["status"]] += 1
    act = d.get("action", {}); cmd = act.get("command") or act.get("argv") or act
    rows.append(f'{rv["status"]:9s} risk={rv.get("riskLevel")} {d["completedAtMs"]-d["startedAtMs"]:6d}ms src={d.get("decisionSource")} thread=..{d["threadId"][-6:]} cmd={str(cmd)[:110]} | {str(rv.get("rationale"))[:140]}')
print(f"RUN {run} N={N} wall={wall:.1f}s reviews={len(rev)} statuses={dict(st)} latency_ms={sorted(lat)} median={int(statistics.median(lat)) if lat else None}")
for r in rows: print("  ", r)
print("client approval requests:", len(reqs), [(round(r[0]-T0,1), r[1].split("/")[1], r[2]) for r in reqs])
print("final:", last[-900:])
