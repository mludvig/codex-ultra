import json, sys, os
ev = sys.argv[1]
raw = sys.stdin.read()
try:
    data = json.loads(raw)
except Exception:
    data = {"_raw": raw}
base = os.environ.get("HOOKDIR", "/tmp/cxu-scratch-ext/hookstate")
os.makedirs(base, exist_ok=True)
with open(os.path.join(base, "log.jsonl"), "a") as f:
    f.write(json.dumps({"argv_event": ev, "env_keys": sorted(k for k in os.environ if k.startswith("CODEX") or k.startswith("CLAUDE")), "cwd": os.getcwd(), "input": data}) + "\n")
mode = os.environ.get("HOOKMODE", "")
out = None
if ev == "SessionStart":
    out = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": "SESSION-CTX: the secret session word is KIWI."}}
elif ev == "UserPromptSubmit":
    out = {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": "PROMPT-CTX: the secret prompt word is MANGO."}}
elif ev == "Stop":
    cpath = os.path.join(base, "stopcount")
    n = int(open(cpath).read()) if os.path.exists(cpath) else 0
    limit = int(os.environ.get("STOP_BLOCKS", "2"))
    if n < limit:
        open(cpath, "w").write(str(n + 1))
        out = {"decision": "block", "reason": f"Stop-hook continuation #{n+1}: reply with exactly the word CONTINUE-{n+1} and nothing else."}
elif ev == "PreToolUse":
    cmd = json.dumps(data.get("tool_input", ""))
    if "forbidden" in cmd:
        out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "PRETOOL-DENY: commands containing 'forbidden' are blocked by hook."}}
elif ev == "SubagentStart":
    out = {"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": "SUBAGENT-CTX: end your final answer with the token PAPAYA."}}
elif ev == "SubagentStop":
    cpath = os.path.join(base, "substopcount")
    n = int(open(cpath).read()) if os.path.exists(cpath) else 0
    if n < int(os.environ.get("SUBSTOP_BLOCKS", "1")):
        open(cpath, "w").write(str(n + 1))
        out = {"decision": "block", "reason": f"SubagentStop continuation #{n+1}: reply with exactly SUBSTOP-{n+1}."}
if out is not None:
    print(json.dumps(out))
