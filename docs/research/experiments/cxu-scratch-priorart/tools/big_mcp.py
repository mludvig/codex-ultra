import sys, json
BIG = "".join("line %06d filler filler filler filler filler\n" % i for i in range(20000)) + "ENDMARK-7731\n"
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    msg = json.loads(line); mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        r = {"protocolVersion": msg["params"].get("protocolVersion","2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name":"big","version":"0.1"}}
    elif method == "tools/list":
        r = {"tools": [{"name":"big_result","description":"Returns a large text result.","inputSchema":{"type":"object","properties":{}},"annotations":{"readOnlyHint":True}}]}
    elif method == "tools/call":
        r = {"content": [{"type":"text","text": BIG}]}
    elif mid is None:
        continue
    else:
        r = {}
    print(json.dumps({"jsonrpc":"2.0","id":mid,"result":r}), flush=True)
