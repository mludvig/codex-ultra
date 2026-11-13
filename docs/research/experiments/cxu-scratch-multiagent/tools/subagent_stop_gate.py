import json, sys
from pathlib import Path
log = Path("/tmp/cxu-scratch-multiagent/subagent_stop_log.jsonl")
p = json.load(sys.stdin)
with log.open("a") as fh:
    fh.write(json.dumps(p) + "\n")
msg = p.get("last_assistant_message") or ""
ok = False
try:
    obj = json.loads(msg)
    ok = isinstance(obj, dict) and obj.get("verdict") in ("PASS", "FAIL") and isinstance(obj.get("notes"), str)
except Exception:
    ok = False
if not ok:
    print(json.dumps({"decision": "block", "reason": "SCHEMA-GATE: your final answer must be ONLY a JSON object {\"verdict\": \"PASS\"|\"FAIL\", \"notes\": string}. Reply again with only that JSON."}))
else:
    print(json.dumps({"systemMessage": "schema gate passed"}))
