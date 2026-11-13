#!/usr/bin/env python3
"""Minimal stdio MCP server for the codex-ultra plugin: one tool, ultra_status, reporting the
standing-mode state the hooks keep in PLUGIN_DATA (derived from this file's cache location,
because .codex-plugin MCP servers get no PLUGIN_DATA env)."""
import json, os, sys
from pathlib import Path
here = Path(__file__).resolve()
# <CODEX_HOME>/plugins/cache/<mkt>/<plugin>/<version>/ultra_mcp.py
ver, plugin, mkt, cache = here.parents[0], here.parents[1], here.parents[2], here.parents[3]
data = cache.parent / "data" / f"{plugin.name}-{mkt.name}"
def status():
    d = data / "default"
    sess = {}
    for f in sorted((data / "sessions").glob("*.json")) if (data / "sessions").exists() else []:
        sess[f.stem] = json.loads(f.read_text()).get("on")
    return {"plugin_data": str(data), "default": d.read_text().strip() if d.exists() else "off",
            "sessions_on": [k for k, v in sess.items() if v], "env_has_PLUGIN_DATA": "PLUGIN_DATA" in os.environ}
TOOLS = [{"name": "ultra_status", "description": "Report codex-ultra standing-mode state (default and sessions with ultra on).",
          "inputSchema": {"type": "object", "properties": {}}}]
for line in sys.stdin:
    msg = json.loads(line)
    mid, m = msg.get("id"), msg.get("method")
    if mid is None:
        continue
    if m == "initialize":
        res = {"protocolVersion": msg["params"].get("protocolVersion", "2025-06-18"),
               "capabilities": {"tools": {}}, "serverInfo": {"name": "codex-ultra", "version": "0.0.1"}}
    elif m == "tools/list":
        res = {"tools": TOOLS}
    elif m == "tools/call":
        res = {"content": [{"type": "text", "text": json.dumps(status())}]}
    else:
        print(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": m}}), flush=True)
        continue
    print(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}), flush=True)
