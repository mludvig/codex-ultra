#!/usr/bin/env python3
import json, os, sys
d = json.load(sys.stdin)
with open("/tmp/cxu-scratch-verify-mcp-driver/logs/hooktid.jsonl", "a") as f:
    f.write(json.dumps({"event": d.get("hook_event_name"), "session_id": d.get("session_id"), "turn_id": d.get("turn_id"),
                        "env_tid": os.environ.get("CODEX_THREAD_ID")}) + "\n")
