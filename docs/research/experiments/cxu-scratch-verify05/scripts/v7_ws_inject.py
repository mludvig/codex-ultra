"""V7: external TCP ws client injects into a TUI attached with --remote ws://."""
import json, sys
sys.path.insert(0, "/tmp/cxu-scratch-verify05/scripts")
from wsrpc import WsRpc
c = WsRpc(host="127.0.0.1", port=47905)
ld = c.call("thread/loaded/list", {})
print("loaded:", json.dumps(ld)[:300])
tid = sys.argv[1] if len(sys.argv) > 1 else None
if tid:
    r = c.call("turn/start", {"threadId": tid, "input": [{"type": "text", "text": "[external via ws] Reply with exactly: V05-WS-EXTERNAL-OK"}]})
    print("turn/start ->", json.dumps(r)[:200])
    c.recv_until(lambda m: False, 25)
    print("methods seen:", sorted(set(n.get("method") for n in c.notes if n.get("method"))))
