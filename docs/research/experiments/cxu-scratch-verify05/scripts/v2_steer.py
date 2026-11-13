"""V2: turn/start on a busy thread steers; outputSchema mismatch rejects the steer; turn/steer expectedTurnId."""
import json, sys, time
sys.path.insert(0, "/tmp/cxu-scratch-verify05/scripts")
from rpc import Rpc

def p(*a):
    print(*a, flush=True)

r = Rpc(experimental=True)
t = r.call("thread/start", {"cwd": "/tmp/cxu-scratch-verify05/repo", "sandbox": "read-only", "approvalPolicy": "never", "ephemeral": True})
tid = t["thread"]["id"]
res = r.call("turn/start", {"threadId": tid, "effort": "low", "input": [{"type": "text", "text": "Run the shell command `sleep 25; echo step1` and then reply with its output."}]})
active = res["turn"]["id"]
p("turn1 id", active)
r.wait_note(lambda n: n["method"] == "item/started" and n["params"].get("threadId") == tid and n["params"]["item"].get("type") == "commandExecution", 120)
p("command started; now steering while busy")

schema = {"type": "object", "properties": {"x": {"type": "string"}}, "required": ["x"], "additionalProperties": False}
res = r.call("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "also end with PLUM"}], "outputSchema": schema})
p("A) busy turn/start WITH outputSchema ->", json.dumps(res)[:400])

res = r.call("turn/steer", {"threadId": tid, "expectedTurnId": "bogus", "input": [{"type": "text", "text": "x"}]})
p("B) turn/steer bogus expectedTurnId ->", json.dumps(res)[:300])

res = r.call("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "When done, end your reply with the word KIWI."}]})
p("C) busy turn/start no schema ->", json.dumps(res)[:300], "same id as active?", res.get("turn", {}).get("id") == active)

res = r.call("turn/start", {"threadId": tid, "input": [], "toolOutput": {"name": "ultra_workflow_result", "output": "Background job wf-2 completed. End your reply with the word FIG."}})
p("D) busy turn/start toolOutput ->", json.dumps(res)[:300], "same id?", res.get("turn", {}).get("id") == active)

c = r.wait_turn_completed(tid, 300)
p("turn status", c["params"]["turn"]["status"])
for n in r.all_notes:
    if n["method"] == "item/completed" and n["params"].get("threadId") == tid:
        it = n["params"]["item"]
        txt = it.get("text") or (it.get("content") and json.dumps(it.get("content"))[:150]) or ""
        p("  item", it.get("type"), it.get("phase", ""), repr(txt)[:200])
r.close()
