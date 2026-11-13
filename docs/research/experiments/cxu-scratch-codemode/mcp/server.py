import sys, json, time
def send(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    m = json.loads(line)
    mid = m.get("id"); meth = m.get("method")
    if meth == "initialize":
        send({"jsonrpc":"2.0","id":mid,"result":{"protocolVersion":m["params"].get("protocolVersion","2025-06-18"),"capabilities":{"tools":{}},"serverInfo":{"name":"cmtest","version":"0.1"}}})
    elif meth == "tools/list":
        send({"jsonrpc":"2.0","id":mid,"result":{"tools":[{"name":"slow_echo","description":"Echo text back after sleeping delay_ms milliseconds.","inputSchema":{"type":"object","properties":{"text":{"type":"string"},"delay_ms":{"type":"number"}},"required":["text"]}}]}})
    elif meth == "tools/call":
        a = m["params"].get("arguments") or {}
        t0 = time.time(); time.sleep((a.get("delay_ms") or 0)/1000.0)
        send({"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":"echo:" + str(a.get("text")) + " slept=%.2f" % (time.time()-t0)}],"structuredContent":{"echo":a.get("text")}}})
    elif mid is not None:
        send({"jsonrpc":"2.0","id":mid,"error":{"code":-32601,"message":"no such method"}})
