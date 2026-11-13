import sys, json, os, time
sys.path.insert(0, "/tmp/cxu-scratch-progctl/scripts")
from rpc import RPC, turn_done, agent_texts
REPO = "/tmp/cxu-scratch-progctl/repo"
c = RPC(["codex", "app-server", "--listen", "stdio://"], log="/tmp/cxu-scratch-progctl/a1.log")
ir = c.init()
print("INIT:", json.dumps(ir)[:400])
ts = c.req("thread/start", {"cwd": REPO, "sandbox": "read-only", "approvalPolicy": "never", "ephemeral": False})
tid = ts["thread"]["id"]
print("THREAD/START keys:", sorted(ts.keys()), "thread.id", tid, "model", ts.get("model"), "effort", ts.get("reasoningEffort"))
schema = {"type": "object", "properties": {"answer": {"type": "string"}, "n": {"type": "integer"}},
          "required": ["answer", "n"], "additionalProperties": False}
t0 = time.time()
tr = c.req("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "Count the files in the cwd using ls, answer with the file name and count."}],
                          "outputSchema": schema, "effort": "low"})
print("TURN/START result:", json.dumps(tr)[:300])
msgs = []
done = c.wait_for(turn_done(tid), collect=msgs)
print("elapsed %.1fs" % (time.time() - t0))
seen = []
for m in msgs:
    if m["method"] not in seen: seen.append(m["method"])
print("NOTIFICATION METHODS (first-seen order):", seen)
print("ITEM TYPES:", sorted({m["params"]["item"]["type"] for m in msgs if m["method"] == "item/completed"}))
print("AGENT TEXTS:", agent_texts(msgs, tid))
print("TURN/COMPLETED:", json.dumps(done["params"])[:600])
c.close()
