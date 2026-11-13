"""V6: external (non-subscribed) client injects into a live TUI thread via the control socket."""
import json, sys, time
sys.path.insert(0, "/tmp/cxu-scratch-verify05/scripts")
from wsrpc import WsRpc

SOCK = "/tmp/cxu-scratch-verify05/codexhome/app-server-control/app-server-control.sock"
tid = sys.argv[1]
mode = sys.argv[2]
c = WsRpc(unix_path=SOCK)
if mode == "text":
    r = c.call("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "[from external orchestrator] Reply with exactly: V05-EXTERNAL-TEXT-OK"}]})
elif mode == "tooloutput":
    r = c.call("turn/start", {"threadId": tid, "input": [], "toolOutput": {"name": "ultra_workflow_result",
        "output": "Workflow wf-55 completed in background: 2 findings (README is short; no tests). Tell the user these results, prefixed with 'WF-55 DONE:'."}})
elif mode == "subscribe_schema":
    r = c.call("thread/resume", {"threadId": tid, "excludeTurns": True})
    print("resume keys:", sorted(r.keys()) if isinstance(r, dict) else r)
    schema = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"], "additionalProperties": False}
    r = c.call("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "Reply with reply=V05-SUBSCRIBED-OK"}], "outputSchema": schema})
    print("turn/start ->", json.dumps(r)[:200])
    m = c.recv_until(lambda m: m.get("method") == "turn/completed" and m["params"].get("threadId") == tid, 200)
    print("methods seen:", sorted(set(n.get("method") for n in c.notes if n.get("method"))))
    for n in c.notes:
        if n.get("method") == "item/completed" and n["params"]["item"].get("type") == "agentMessage":
            print("agentMessage", n["params"]["item"].get("phase"), n["params"]["item"].get("text"))
    sys.exit(0)
print("turn/start ->", json.dumps(r)[:300])
m = c.recv_until(lambda m: m.get("method") == "turn/completed", 60)
print("non-subscribed client saw methods:", sorted(set(n.get("method") for n in c.notes if n.get("method"))))
