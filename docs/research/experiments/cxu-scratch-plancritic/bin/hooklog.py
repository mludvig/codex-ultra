# Logs every hook stdin to a JSONL file. PermissionRequest: deny (so the guardian is never consulted).
import sys, json, time
log = sys.argv[1]
raw = sys.stdin.read()
try:
    d = json.loads(raw)
except Exception:
    d = {'_raw': raw}
d['_t'] = time.time()
with open(log, 'a') as f:
    f.write(json.dumps(d) + '\n')
if d.get('hook_event_name') == 'PermissionRequest':
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PermissionRequest',
                      'decision': {'behavior': 'deny', 'message': 'CXU-PROBE-DENY: no escalation for workers'}}}))
