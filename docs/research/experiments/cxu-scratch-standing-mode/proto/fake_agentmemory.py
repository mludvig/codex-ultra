#!/usr/bin/env python3
"""Stand-in for the user's agentmemory hooks: logs each call, adds a marker context on
SessionStart / UserPromptSubmit so we can see both hooks' contexts reach the model."""
import json, os, sys, time
inp = json.load(sys.stdin)
ev = inp.get("hook_event_name")
with open(os.environ["FAKE_AM_LOG"], "a") as f:
    f.write(json.dumps({"t": time.time(), "ev": ev, "sid": inp.get("session_id"),
                        "tool": inp.get("tool_name"), "agent_id": inp.get("agent_id")}) + "\n")
if ev in ("SessionStart", "UserPromptSubmit"):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": ev,
                                             "additionalContext": f"AGENTMEMORY-FAKE-CONTEXT ({ev})"}}))
