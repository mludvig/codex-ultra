import sys, json, time
sys.path.insert(0, "/tmp/cxu-scratch-progctl/scripts")
from rpc import RPC, turn_done, agent_texts
REPO = "/tmp/cxu-scratch-progctl/repo"
c = RPC(["codex", "app-server", "--listen", "stdio://"], log="/tmp/cxu-scratch-progctl/a4.log")
c.init()
calls = []
def on_tool_call(p):
    calls.append(p)
    return {"contentItems": [{"type": "inputText", "text": json.dumps({"workflow_id": p["arguments"].get("workflow_id"), "status": "completed", "findings": 3})}], "success": True}
c.handlers["item/tool/call"] = on_tool_call
approvals = []
def on_approval(p):
    approvals.append(p)
    return {"decision": "decline"}
c.handlers["item/commandExecution/requestApproval"] = on_approval
c.handlers["item/fileChange/requestApproval"] = on_approval
tools = [
  {"type": "function", "name": "get_workflow_status", "description": "Return status of a codex-ultra workflow by id.",
   "inputSchema": {"type": "object", "properties": {"workflow_id": {"type": "string"}}, "required": ["workflow_id"], "additionalProperties": False}},
  {"type": "namespace", "name": "ultra", "description": "codex-ultra orchestration tools",
   "tools": [{"type": "function", "name": "spawn", "description": "Spawn a background agent; returns an id.",
              "inputSchema": {"type": "object", "properties": {"prompt": {"type": "string"}}, "required": ["prompt"], "additionalProperties": False}}]},
]
tid = c.req("thread/start", {"cwd": REPO, "sandbox": "read-only", "approvalPolicy": "on-request", "approvalsReviewer": "user", "dynamicTools": tools})["thread"]["id"]
msgs = []
c.req("turn/start", {"threadId": tid, "effort": "low", "input": [{"type": "text", "text": "Call get_workflow_status for workflow wf-7, then call the ultra spawn tool with prompt 'hello'. Then report both results in one line."}]})
c.wait_for(turn_done(tid), collect=msgs)
print("DYNAMIC TOOL CALLS received by client:", json.dumps(calls)[:900])
print("item types:", [m["params"]["item"]["type"] for m in msgs if m["method"] == "item/completed"])
print("texts:", agent_texts(msgs, tid))
# approval: ask to write a file under read-only sandbox with on-request
msgs = []
c.req("turn/start", {"threadId": tid, "effort": "low", "input": [{"type": "text", "text": "Create a file named hello.txt containing 'hi' using the shell command `echo hi > hello.txt`. If it is declined, say DECLINED."}]})
c.wait_for(turn_done(tid), collect=msgs, timeout=240)
print("APPROVAL REQUESTS:", [(a.get("command") or a.get("reason") or list(a.keys())) for a in approvals])
print("server requests seen:", [m["params"]["method"] for m in msgs if m["method"] == "__server_request__"])
print("texts:", agent_texts(msgs, tid))
import os; print("hello.txt exists:", os.path.exists(REPO + "/hello.txt"))
c.close()
