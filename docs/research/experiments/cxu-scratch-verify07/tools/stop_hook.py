#!/usr/bin/env python3
import json, sys, os, time
LOG = "/tmp/cxu-scratch-verify07/hookwork/stop_hook.log"
STATE = "/tmp/cxu-scratch-verify07/hookwork/stop_count"
data = sys.stdin.read()
n = int(open(STATE).read()) if os.path.exists(STATE) else 0
n += 1
open(STATE, "w").write(str(n))
with open(LOG, "a") as f:
    f.write(f"{time.time():.1f} call#{n} stdin={data}\n")
if n == 1:
    print(json.dumps({"decision": "block", "reason": "Continuation from Stop hook: now reply with exactly the word CONTINUED-ZEBRA and nothing else."}))
else:
    print(json.dumps({}))
