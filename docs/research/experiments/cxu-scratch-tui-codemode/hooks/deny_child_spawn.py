#!/usr/bin/env python3
"""PreToolUse hook (scratch, written for this test): log every call; deny spawn_agent when the caller is a sub-agent."""
import json, sys, os, time
data = json.loads(sys.stdin.read() or "{}")
log = os.environ.get("G9_HOOKLOG", "/tmp/cxu-scratch-tui-codemode/hooks/log.jsonl")
name = data.get("tool_name", "")
is_spawn = name.endswith("spawn_agent")
child = bool(data.get("agent_id"))
deny = is_spawn and child
with open(log, "a") as f:
    f.write(json.dumps({"t": time.time(), "tool_name": name, "agent_id": data.get("agent_id"), "agent_type": data.get("agent_type"), "deny": deny}) + "\n")
if deny:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": "G9-HOOK: sub-agents may not spawn further sub-agents; do the work yourself."}}))
