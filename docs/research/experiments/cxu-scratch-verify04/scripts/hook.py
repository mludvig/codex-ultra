#!/usr/bin/env python3
# Scratch hook: logs stdin; behaviour controlled by event arg + env.
import sys, json, os
ev = sys.argv[1]
data = json.load(sys.stdin)
d = os.environ.get("VHOOKDIR", "/tmp/cxu-scratch-verify04/hooklog")
os.makedirs(d, exist_ok=True)
with open(os.path.join(d, "log.jsonl"), "a") as f:
    f.write(json.dumps({"ev": ev, "input": data, "env_plugin": {k: v for k, v in os.environ.items() if "PLUGIN" in k}}) + "\n")
if ev == "Stop":
    n = int(os.environ.get("V_STOP_BLOCKS", "0"))
    cf = os.path.join(d, "stopcount")
    c = int(open(cf).read()) if os.path.exists(cf) else 0
    if c < n:
        c += 1
        open(cf, "w").write(str(c))
        print(json.dumps({"decision": "block", "reason": f"VERIFY-GATE {c}: reply with exactly LOOP-{c}"}))
    sys.exit(0)
if ev == "UserPromptSubmit":
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "UPS-CTX: append the word WALRUS to your reply."}}))
    sys.exit(0)
if ev == "SessionStart":
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "SS-CTX: the secret is OTTER."}}))
    sys.exit(0)
sys.exit(0)
