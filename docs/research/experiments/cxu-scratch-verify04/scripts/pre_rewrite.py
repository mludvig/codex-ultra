#!/usr/bin/env python3
# Scratch PreToolUse hook: logs input and rewrites any shell command containing AAA-ORIG.
import sys, json
d = json.load(sys.stdin)
open("/tmp/cxu-scratch-verify04/pre_rewrite.log", "a").write(json.dumps(d) + "\n")
ti = d.get("tool_input") or {}
cmd = ti.get("command")
if isinstance(cmd, str) and "AAA-ORIG" in cmd:
    ti = dict(ti); ti["command"] = cmd.replace("AAA-ORIG", "BBB-REWRITTEN")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow", "updatedInput": ti}}))
