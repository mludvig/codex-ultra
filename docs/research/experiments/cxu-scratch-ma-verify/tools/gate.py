import json, sys
inp = json.load(sys.stdin)
with open("/tmp/cxu-scratch-ma-verify/gate-log.jsonl", "a") as f:
    f.write(json.dumps({k: inp.get(k) for k in ("hook_event_name", "stop_hook_active", "agent_type", "agent_id", "last_assistant_message", "transcript_path", "agent_transcript_path", "model", "permission_mode")}) + "\n")
msg = (inp.get("last_assistant_message") or "").strip()
ok = False
try:
    j = json.loads(msg)
    ok = isinstance(j, dict) and set(j) == {"verdict", "notes"} and j["verdict"] in ("PASS", "FAIL")
except Exception:
    ok = False
if not ok:
    print(json.dumps({"decision": "block", "reason": "GATE-V: your final answer must be ONLY a JSON object {\"verdict\": \"PASS\"|\"FAIL\", \"notes\": string}, no other text."}))
