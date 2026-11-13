import sys, json, time
LOG = "/tmp/cxu-scratch-priorart/work/slow_mcp.log"
def log(m):
    with open(LOG, "a") as f: f.write("%.1f %s\n" % (time.time(), m))
def send(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
log("start")
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    msg = json.loads(line)
    mid, method = msg.get("id"), msg.get("method")
    log("recv %s" % method)
    if method == "initialize":
        send({"jsonrpc":"2.0","id":mid,"result":{"protocolVersion":msg["params"].get("protocolVersion","2025-06-18"),
              "capabilities":{"tools":{}},"serverInfo":{"name":"slow","version":"0.1"}}})
    elif method == "tools/list":
        send({"jsonrpc":"2.0","id":mid,"result":{"tools":[{"name":"slow_sleep","description":"Sleeps for the given number of seconds, then returns DONE.",
              "inputSchema":{"type":"object","properties":{"seconds":{"type":"number"}},"required":["seconds"]},
              "annotations":{"readOnlyHint":True}}]}})
    elif method == "tools/call":
        s = float(msg["params"]["arguments"].get("seconds", 1))
        log("sleeping %s" % s); time.sleep(s); log("woke")
        send({"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":"DONE after %s s" % s}]}})
    elif mid is not None:
        send({"jsonrpc":"2.0","id":mid,"result":{}})
