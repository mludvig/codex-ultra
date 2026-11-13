#!/usr/bin/env python3
# Minimal stdio MCP server (newline-delimited JSON-RPC) for verification experiments.
import sys, json, time, os
LOG = os.environ.get("VMCP_LOG", "/tmp/cxu-scratch-verify04/mcp.log")
STATE = os.environ.get("VMCP_STATE", "/tmp/cxu-scratch-verify04/mcp.state")
def log(o):
    with open(LOG, "a") as f: f.write(json.dumps(o) + "\n")
def out(o): sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
TOOLS = [
 {"name": "v_state", "description": "Return the verification state token.", "inputSchema": {"type": "object", "properties": {}}},
 {"name": "v_slow", "description": "Sleep for N seconds then echo.", "inputSchema": {"type": "object", "properties": {"seconds": {"type": "number"}}, "required": ["seconds"]}},
 {"name": "v_gate", "description": "Stop gate used by hooks.", "inputSchema": {"type": "object", "properties": {"turn": {"type": "string"}, "last": {"type": "string"}}}},
]
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    msg = json.loads(line); log({"in": msg})
    mid, m = msg.get("id"), msg.get("method")
    if m == "initialize":
        out({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {"listChanged": True}}, "serverInfo": {"name": "vmcp", "version": "0"}}})
    elif m == "tools/list":
        out({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif m == "tools/call":
        name = msg["params"]["name"]; args = msg["params"].get("arguments") or {}
        if name == "v_state":
            txt = "STATE-TOKEN-QUOKKA"
        elif name == "v_slow":
            time.sleep(float(args.get("seconds", 1))); txt = "SLOW-DONE"
        elif name == "v_gate":
            c = int(open(STATE).read()) if os.path.exists(STATE) else 0
            n = int(os.environ.get("VMCP_BLOCKS", "2"))
            if c < n:
                c += 1; open(STATE, "w").write(str(c))
                txt = json.dumps({"decision": "block", "reason": f"MCPV-GATE {c}: reply with exactly MCPV-{c}"})
            else:
                txt = "{}"
        else:
            txt = "unknown"
        out({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": txt}]}})
    elif mid is not None:
        out({"jsonrpc": "2.0", "id": mid, "result": {}})
