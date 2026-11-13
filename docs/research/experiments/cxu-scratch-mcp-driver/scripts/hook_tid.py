import sys, json
d = json.loads(sys.stdin.read())
open("/tmp/cxu-scratch-mcp-driver/logs/hook_tid.jsonl", "a").write(json.dumps({"event": d.get("hook_event_name"), "session_id": d.get("session_id"), "turn_id": d.get("turn_id")}) + "\n")
