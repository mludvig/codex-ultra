#!/usr/bin/env python3
"""g10as.py BIN HOME RUN CELLFILE [approvalPolicy|-]  -- verifier G10 driver over a stdio scratch app-server."""
import json, os, subprocess, sys, time, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asio import AS
V = "/tmp/cxu-scratch-verify-tui-codemode"
binp, home, run, cell = sys.argv[1:5]
pol = sys.argv[5] if len(sys.argv) > 5 and sys.argv[5] != "-" else None
out = f"{V}/runs/{run}"; os.makedirs(out, exist_ok=True)
ws = f"{V}/ws-{run}"
subprocess.run(f"rm -rf {ws} && mkdir -p {ws} && cd {ws} && git init -q && echo r > README.md && git add README.md && git -c user.email=v@x -c user.name=v commit -qm init", shell=True)
cfgp = f"{home}/config.toml"
if f'[projects."{ws}"]' not in open(cfgp).read():
    open(cfgp, "a").write(f'\n[projects."{ws}"]\ntrust_level = "trusted"\n')
c = AS(binp, home, ws, f"{out}/rpc.jsonl", trace=f"{out}/trace")
c.init()
p = {"cwd": ws, "sandbox": "workspace-write"}
if pol: p["approvalPolicy"] = pol
th = c.req("thread/start", p)["thread"]["id"]
src = open(f"{V}/{cell}").read().replace("__TAG__", run)
txt = ("Tooling check. Invoke the `exec` tool one time with the JavaScript program below as its exact input (raw JavaScript, not markdown, unmodified). "
       "If exec reports the script is still running with a cell ID, keep calling `wait` on it until it finishes. Then answer with the exact final text the cell produced.\n\n" + src)
t0 = time.time()
r = c.req("turn/start", {"threadId": th, "input": [{"type": "text", "text": txt}]})
m, seen = c.until(lambda m: m.get("method") == "turn/completed" and m["params"].get("threadId") == th, 500)
wall = time.time() - t0
time.sleep(2)
c.close()
final = None; revs = {}; warns = []; reqs = []
for l in open(f"{out}/rpc.jsonl"):
    e = json.loads(l); mm = e["msg"].get("method", ""); pp = e["msg"].get("params", {})
    if e["dir"] != "in": continue
    if mm == "item/completed" and pp.get("threadId") == th and pp["item"].get("type") == "agentMessage": final = pp["item"].get("text")
    if mm == "item/autoApprovalReview/completed":
        revs[pp["reviewId"]] = (pp["startedAtMs"], pp["completedAtMs"], pp["review"].get("status"), pp["threadId"][-6:])
    if mm == "guardianWarning": warns.append(json.dumps(pp)[:220])
    if "id" in e["msg"] and mm: reqs.append((mm, pp.get("threadId", "")[-6:]))
lat = sorted(b - a for a, b, _, _ in revs.values())
pts = sorted([(a, 1) for a, _, _, _ in revs.values()] + [(b, -1) for _, b, _, _ in revs.values()], key=lambda z: (z[0], z[1]))
cur = mx = 0
for _, d in pts: cur += d; mx = max(mx, cur)
st = {}
for *_, s, _ in revs.values(): st[s] = st.get(s, 0) + 1
print(f"RUN={run} status={m and m['params']['turn'].get('status')} wall={wall:.1f}")
print(f"reviews={len(revs)} statuses={st} latency_ms={lat} median={lat[len(lat)//2] if lat else None} max_concurrent_reviews={mx} threads={sorted(set(x[3] for x in revs.values()))}")
print(f"client_requests={len(reqs)} {reqs[:10]}")
for w in warns: print("guardianWarning", w)
print(f"final={final!r}")
print("ws files", sorted(f for f in os.listdir(ws) if f.startswith("g10")))
print("outside files", sorted(os.path.basename(f) for f in glob.glob(f"/var/tmp/cxu-verify-g10/{run}-*")))
