#!/usr/bin/env python3
"""Verifier probe hook (stand-in for agentmemory): logs the full payload + parent process exe,
emits a marker context for context-capable events. Log path from argv[1]."""
import json, os, sys, time
inp = json.load(sys.stdin)
ev = inp.get("hook_event_name")
try:
    pexe = os.readlink(f"/proc/{os.getppid()}/exe")
except OSError:
    pexe = "?"
with open(sys.argv[1], "a") as f:
    f.write(json.dumps({"t": time.time(), "ev": ev, "pexe": pexe, "payload": inp}) + "\n")
if ev in ("SessionStart", "UserPromptSubmit", "SubagentStart"):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": ev,
                      "additionalContext": f"PROBE-AM-CTX-{ev}"}}))
