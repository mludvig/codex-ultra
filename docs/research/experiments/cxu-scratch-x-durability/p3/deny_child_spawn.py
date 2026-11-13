#!/usr/bin/env python3
"""PreToolUse hook (scratch copy for x-durability P3): log every call; deny *spawn_agent when the caller is a sub-agent (agent_id set)."""
import json, sys, os, time
data = json.loads(sys.stdin.read() or "{}")
log = os.environ.get("G9_HOOKLOG", "/tmp/cxu-scratch-x-durability/p3/hooklog.jsonl")
name = data.get("tool_name", "")
deny = name.endswith("spawn_agent") and bool(data.get("agent_id"))
with open(log, "a") as f:
    f.write(json.dumps({"t": time.time(), "tool_name": name, "agent_id": data.get("agent_id"), "deny": deny}) + "\n")
if deny:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "G9-HOOK: sub-agents may not spawn further sub-agents; do the work yourself."}}))
