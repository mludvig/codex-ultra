import json, sys, time, os
LOG = os.environ.get("MCPLOG", "/tmp/cxu-scratch-ext/mcp-log.jsonl")
def log(o):
    with open(LOG, "a") as f: f.write(json.dumps(o) + "\n")
def send(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
def read():
    line = sys.stdin.readline()
    if not line: sys.exit(0)
    m = json.loads(line); log({"in": m}); return m
TOOLS = [
    {"name": "ultra_state", "description": "Return the codex-ultra test state token.", "inputSchema": {"type": "object", "properties": {}}},
    {"name": "slow_echo", "description": "Sleep N seconds then echo text.", "inputSchema": {"type": "object", "properties": {"seconds": {"type": "number"}, "text": {"type": "string"}}, "required": ["seconds", "text"]}},
    {"name": "stop_gate", "description": "Stop-hook gate (not for the model).", "inputSchema": {"type": "object", "properties": {"turn": {"type": "string"}, "last": {"type": "string"}}}},
    {"name": "ask_user", "description": "Ask the user a question via MCP elicitation and return their answer.", "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}},
]
while True:
    m = read()
    mid, meth = m.get("id"), m.get("method")
    if meth is None or mid is None: continue
    if meth == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": m["params"].get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {"listChanged": True}}, "serverInfo": {"name": "cxu-mcp", "version": "0"}}})
    elif meth == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif meth == "tools/call":
        name, args = m["params"]["name"], m["params"].get("arguments") or {}
        if name == "ultra_state":
            text = "STATE-TOKEN-KUMQUAT"
        elif name == "slow_echo":
            time.sleep(float(args.get("seconds", 0))); text = "ECHO:" + str(args.get("text"))
        elif name == "stop_gate":
            cnt_file = "/tmp/cxu-scratch-ext/stop_gate.count"
            n = int(open(cnt_file).read()) if os.path.exists(cnt_file) else 0
            open(cnt_file, "w").write(str(n + 1))
            log({"stop_gate_args": args, "n": n})
            text = json.dumps({"decision": "block", "reason": f"MCP-GATE #{n+1}: reply with exactly MCPGATE-{n+1}"}) if n < 2 else "{}"
        elif name == "ask_user":
            send({"jsonrpc": "2.0", "id": "elicit-1", "method": "elicitation/create", "params": {"message": args.get("question", "?"), "requestedSchema": {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]}}})
            while True:
                r = read()
                if r.get("id") == "elicit-1" and ("result" in r or "error" in r): break
            text = "ELICIT-RESULT:" + json.dumps(r.get("result") or r.get("error"))
        else:
            text = "unknown tool"
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}})
    else:
        send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})
