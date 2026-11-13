"""V3: dynamic tools (function + namespace) with a slow (45 s) client reply; approvals routed to the client."""
import json, sys, time
sys.path.insert(0, "/tmp/cxu-scratch-verify05/scripts")
from rpc import Rpc

T0 = time.time()
def p(*a):
    print("[%5.1fs]" % (time.time() - T0), *a, flush=True)

def on_request(msg):
    m = msg["method"]
    p("SERVER REQUEST", m, json.dumps(msg.get("params"))[:400])
    if m == "item/tool/call":
        if msg["params"]["tool"] == "get_workflow_status":
            p("  sleeping 45 s before replying to the dynamic tool call")
            time.sleep(45)
        return {"contentItems": [{"type": "inputText", "text": "workflow wf-7 status: COMPLETE, 3 findings"}], "success": True}
    if m == "item/commandExecution/requestApproval":
        return {"decision": "decline"}
    return {"decision": "decline"}

r = Rpc(experimental=True, on_request=on_request)
tools = [
    {"type": "function", "name": "get_workflow_status", "description": "Return the status of a codex-ultra workflow.",
     "inputSchema": {"type": "object", "properties": {"workflow_id": {"type": "string"}}, "required": ["workflow_id"], "additionalProperties": False}},
    {"type": "namespace", "name": "ultra", "description": "codex-ultra orchestrator tools", "tools": [
        {"type": "function", "name": "spawn", "description": "Spawn a worker.",
         "inputSchema": {"type": "object", "properties": {"prompt": {"type": "string"}}, "required": ["prompt"], "additionalProperties": False}}]},
]
t = r.call("thread/start", {"cwd": "/tmp/cxu-scratch-verify05/repo", "sandbox": "read-only", "approvalPolicy": "never", "ephemeral": True, "dynamicTools": tools})
tid = t["thread"]["id"]
r.call("turn/start", {"threadId": tid, "effort": "low", "input": [{"type": "text", "text": "Call get_workflow_status with workflow_id wf-7, then call the ultra spawn tool with prompt 'hello'. Then reply with the status text you got."}]})
c = r.wait_turn_completed(tid, 400)
p("dyn turn status", c["params"]["turn"]["status"])
for n in r.all_notes:
    if n["method"] == "item/completed" and n["params"].get("threadId") == tid:
        it = n["params"]["item"]
        p("  item", it.get("type"), it.get("phase", ""), (it.get("text") or json.dumps({k: it.get(k) for k in ("namespace", "tool", "status", "success") if k in it}))[:200])

t2 = r.call("thread/start", {"cwd": "/tmp/cxu-scratch-verify05/repo", "sandbox": "read-only", "approvalPolicy": "on-request", "approvalsReviewer": "user", "ephemeral": True})
tid2 = t2["thread"]["id"]
p("thread2 reviewer", t2.get("approvalsReviewer"), "policy", t2.get("approvalPolicy"))
r.call("turn/start", {"threadId": tid2, "effort": "low", "input": [{"type": "text", "text": "Create a file hello.txt containing hi using the shell (echo hi > hello.txt). If the sandbox blocks it, request escalated permissions. If declined, reply with exactly DECLINED."}]})
c = r.wait_turn_completed(tid2, 400)
p("approval turn status", c["params"]["turn"]["status"])
for n in r.all_notes:
    if n["method"] == "item/completed" and n["params"].get("threadId") == tid2:
        it = n["params"]["item"]
        p("  item", it.get("type"), it.get("phase", ""), (it.get("text") or it.get("command") or "")[:200], it.get("status", ""))
import os
p("hello.txt exists?", os.path.exists("/tmp/cxu-scratch-verify05/repo/hello.txt"))
r.close()
