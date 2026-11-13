import sys, json, time, threading
sys.path.insert(0, "/tmp/cxu-scratch-progctl/scripts")
from rpc import RPC, agent_texts
REPO = "/tmp/cxu-scratch-progctl/repo"
c = RPC(["codex", "app-server", "--listen", "stdio://"], log="/tmp/cxu-scratch-progctl/a2.log")
c.init()
ml = c.req("model/list", {})
print("MODELS:", [(m.get("id") or m.get("model"), [e.get("reasoningEffort") if isinstance(e, dict) else e for e in m.get("supportedReasoningEfforts", [])]) for m in ml.get("data", [])][:10])
tids = []
for i in range(3):
    ts = c.req("thread/start", {"cwd": REPO, "sandbox": "read-only", "approvalPolicy": "never", "ephemeral": True})
    tids.append(ts["thread"]["id"])
efforts = ["low", "medium", "minimal"]
t0 = time.time()
starts = {}
for i, tid in enumerate(tids):
    c.req("turn/start", {"threadId": tid, "effort": efforts[i],
          "input": [{"type": "text", "text": f"Run `sleep 4; echo worker{i}` in the shell, then reply with exactly the output."}]})
    starts[tid] = time.time() - t0
msgs = []
done = {}
while len(done) < 3:
    m = c.wait_for(lambda m: True, collect=msgs, timeout=240)
    if m["method"] == "turn/completed": done[m["params"]["threadId"]] = time.time() - t0
    if m["method"] == "turn/started": print("turn/started thread=%s at %.2fs" % (m["params"]["threadId"][-6:], time.time() - t0))
for i, tid in enumerate(tids):
    print("thread ...%s effort=%s start@%.2fs done@%.2fs text=%r" % (tid[-6:], efforts[i], starts[tid], done[tid], agent_texts(msgs, tid)[-1:]))
print("TOTAL %.1fs" % (time.time() - t0))
ll = c.req("thread/loaded/list", {})
print("thread/loaded/list:", json.dumps(ll)[:400])
c.close()
