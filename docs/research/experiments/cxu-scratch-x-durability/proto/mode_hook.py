#!/usr/bin/env python3
"""Critic-2 hook: logs every hook event; on root UserPromptSubmit injects the
codex-ultra mode text (file from CXU_MODE) as additionalContext.
Env: CXU_LOG (jsonl log), CXU_MODE (mode text file; empty = log only)."""
import json, os, sys, time

raw = sys.stdin.read()
try:
    p = json.loads(raw)
except Exception:
    p = {"_raw": raw[:500]}
ev = p.get("hook_event_name") or p.get("hookEventName")
rec = {"t": time.time(), "event": ev, "session_id": p.get("session_id"),
       "turn_id": p.get("turn_id"), "subagent": p.get("subagent"),
       "agent_id": p.get("agent_id"), "transcript_path": p.get("transcript_path"),
       "tool_name": p.get("tool_name"), "source": p.get("source"),
       "keys": sorted(p.keys())}
ti = p.get("tool_input")
if ti is not None:
    rec["tool_input_head"] = json.dumps(ti)[:300]
log = os.environ.get("CXU_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps(rec) + "\n")
mode = os.environ.get("CXU_MODE")
if ev == "UserPromptSubmit" and mode:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                             "additionalContext": open(mode).read()}}))
