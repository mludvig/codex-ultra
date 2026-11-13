import sys, json
sys.path.insert(0, "/tmp/cxu-scratch-mcp-driver/scripts")
from wsrpc import WsRpc
c = WsRpc(unix_path=sys.argv[1] + "/app-server-control/app-server-control.sock", name="cxu-qlist")
r = c.call("thread/read", {"threadId": sys.argv[2]})
print("status:", json.dumps(r.get("thread", {}).get("status")))
print("queue:", json.dumps(c.call("thread/queue/list", {"threadId": sys.argv[2]}))[:300])
