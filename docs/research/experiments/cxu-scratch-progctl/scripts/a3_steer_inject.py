import sys, json, time
sys.path.insert(0, "/tmp/cxu-scratch-progctl/scripts")
from rpc import RPC, turn_done, agent_texts
REPO = "/tmp/cxu-scratch-progctl/repo"
c = RPC(["codex", "app-server", "--listen", "stdio://"], log="/tmp/cxu-scratch-progctl/a3.log")
c.init()
tid = c.req("thread/start", {"cwd": REPO, "sandbox": "read-only", "approvalPolicy": "never"})["thread"]["id"]
print("thread", tid)
# 1. steer during active turn
tr = c.req("turn/start", {"threadId": tid, "effort": "low", "input": [{"type": "text", "text": "Run `sleep 8; echo step1` in the shell and then reply with a one-line summary of the output."}]})
turn_id = tr["turn"]["id"]
msgs = []
c.wait_for(lambda m: m["method"] == "item/started" and m["params"]["item"]["type"] == "commandExecution", collect=msgs)
try:
    c.req("turn/steer", {"threadId": tid, "expectedTurnId": "bogus-turn-id", "input": [{"type": "text", "text": "x"}]})
except Exception as e:
    print("STEER bogus expectedTurnId ->", str(e)[:300])
sr = c.req("turn/steer", {"threadId": tid, "expectedTurnId": turn_id, "input": [{"type": "text", "text": "Additional instruction: end your final reply with the word BANANA."}]})
print("STEER result:", json.dumps(sr)[:300])
# 2. turn/start while a turn is active -> should join (steer)
tr2 = c.req("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "Also: put the word KIWI at the start of your final reply."}]})
print("TURN/START during active turn -> returned turn id same as active?", tr2["turn"]["id"] == turn_id, tr2["turn"]["id"])
done = c.wait_for(turn_done(tid), collect=msgs)
print("turn1 status:", done["params"]["turn"]["status"], "| agent texts:", agent_texts(msgs, tid))
print("userMessage items in turn1:", [m["params"]["item"].get("content") for m in msgs if m["method"] == "item/completed" and m["params"]["item"]["type"] == "userMessage"])
# 3. toolOutput (ExternalMessage) on idle thread
msgs = []
tr3 = c.req("turn/start", {"threadId": tid, "input": [], "toolOutput": {"name": "workflow_result", "output": "Background workflow wf-42 finished. Findings: (1) README.md exists, (2) repo has 1 commit. Report these to the user in one sentence starting with 'WORKFLOW:'."}})
print("TOOLOUTPUT turn/start ->", tr3["turn"]["id"] != turn_id, tr3["turn"]["status"])
done = c.wait_for(turn_done(tid), collect=msgs)
print("toolOutput turn status:", done["params"]["turn"]["status"], "| items:", [m["params"]["item"]["type"] for m in msgs if m["method"] == "item/completed"], "| texts:", agent_texts(msgs, tid))
# 4. thread/inject_items on idle thread, then ask about it
ir = c.req("thread/inject_items", {"threadId": tid, "items": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": "NOTE FROM ORCHESTRATOR: the secret code word is PAPAYA."}]}]})
print("INJECT result:", json.dumps(ir)[:200])
time.sleep(1)
# did injection start a turn?
started = []
while not c.notes.empty():
    m = c.notes.get(); started.append(m["method"])
print("notifications right after inject:", started)
msgs = []
c.req("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "What is the secret code word from the orchestrator note? Reply with just the word."}]})
c.wait_for(turn_done(tid), collect=msgs)
print("after inject texts:", agent_texts(msgs, tid))
c.close()
