import sys, json, time, threading
lock = threading.Lock()
def send(o):
    with lock:
        sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
def call(mid, a):
    t0 = time.time(); time.sleep((a.get("delay_ms") or 0)/1000.0)
    send({"jsonrpc":"2.0","id":mid,"result":{"content":[{"type":"text","text":"echo:%s start=%.2f end=%.2f" % (a.get("text"), t0 % 100, time.time() % 100)}]}})
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    m = json.loads(line)
    mid = m.get("id"); meth = m.get("method")
    if meth == "initialize":
        send({"jsonrpc":"2.0","id":mid,"result":{"protocolVersion":m["params"].get("protocolVersion","2025-06-18"),"capabilities":{"tools":{}},"serverInfo":{"name":"cmtest","version":"0.1"}}})
    elif meth == "tools/list":
        send({"jsonrpc":"2.0","id":mid,"result":{"tools":[{"name":"slow_echo","description":"Echo text back after sleeping delay_ms milliseconds.","inputSchema":{"type":"object","properties":{"text":{"type":"string"},"delay_ms":{"type":"number"}},"required":["text"]},"annotations":{"readOnlyHint":True}}]}})
    elif meth == "tools/call":
        threading.Thread(target=call, args=(mid, m["params"].get("arguments") or {}), daemon=True).start()
    elif mid is not None:
        send({"jsonrpc":"2.0","id":mid,"error":{"code":-32601,"message":"no such method"}})
