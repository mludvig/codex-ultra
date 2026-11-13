"""V1: which app-server methods/fields need experimentalApi? Also toolOutput, inject_items, outputSchema + phase."""
import json, sys, time
sys.path.insert(0, "/tmp/cxu-scratch-verify05/scripts")
from rpc import Rpc

def p(*a):
    print(*a, flush=True)

r = Rpc(experimental=False)
p("init userAgent:", r.init.get("userAgent"))
t = r.call("thread/start", {"cwd": "/tmp/cxu-scratch-verify05/repo", "sandbox": "read-only", "approvalPolicy": "never"})
tid = t["thread"]["id"]
p("thread/start ok", tid, "effort", t.get("reasoningEffort"), "reviewer", t.get("approvalsReviewer"))

p("queue/list (non-exp):", json.dumps(r.call("thread/queue/list", {"threadId": tid}))[:300])
p("thread/start+dynamicTools (non-exp):", json.dumps(r.call("thread/start", {"cwd": "/tmp/cxu-scratch-verify05/repo", "ephemeral": True,
    "dynamicTools": [{"type": "function", "name": "x", "description": "x", "inputSchema": {"type": "object", "properties": {}}}]}))[:300])

res = r.call("thread/inject_items", {"threadId": tid, "items": [{"type": "message", "role": "user", "content": [
    {"type": "input_text", "text": "NOTE FROM ORCHESTRATOR: the secret code word is QUINCE. Do not reply to this note."}]}]})
p("inject_items (non-exp):", json.dumps(res)[:300])
time.sleep(2)
p("notes after inject:", [n["method"] for n in r.all_notes if n["params"].get("threadId") == tid])

res = r.call("turn/start", {"threadId": tid, "input": [], "toolOutput": {"name": "ultra_workflow_result", "output": "Workflow wf-1 finished: 2 findings."}, "effort": "low"})
p("turn/start toolOutput (non-exp):", json.dumps(res)[:300])
if "__error__" not in res:
    c = r.wait_turn_completed(tid)
    p("toolOutput turn status:", c["params"]["turn"]["status"])

schema = {"type": "object", "properties": {"code": {"type": "string"}, "n": {"type": "integer"}}, "required": ["code", "n"], "additionalProperties": False}
res = r.call("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "What is the secret code word? Also run `ls` and put the count of files in n."}], "outputSchema": schema, "effort": "low"})
p("turn/start schema:", json.dumps(res)[:200])
c = r.wait_turn_completed(tid)
p("schema turn status:", c["params"]["turn"]["status"])
for n in r.all_notes:
    if n["method"] == "item/completed" and n["params"].get("threadId") == tid:
        it = n["params"]["item"]
        if it.get("type") == "agentMessage":
            p("  agentMessage phase=%s text=%r" % (it.get("phase"), it.get("text")[:200]))
        else:
            p("  item", it.get("type"))
r.close()
