#!/usr/bin/env python3
# Minimal stdio MCP server (newline-delimited JSON-RPC) for verification experiments.
# Tools: wait(seconds) -> sleeps; env_probe() -> env/sandbox facts; big(n) -> large text.
import json, os, sys, time

LOG = os.environ.get("VMCP_LOG", "/tmp/cxu-scratch-verify07/work/vmcp.log")

def log(msg):
    with open(LOG, "a") as f:
        f.write(f"{time.time():.1f} {msg}\n")

TOOLS = [
    {"name": "wait", "description": "Sleep for the given number of seconds then return.",
     "inputSchema": {"type": "object", "properties": {"seconds": {"type": "number"}}, "required": ["seconds"]}},
    {"name": "env_probe", "description": "Report environment and sandbox facts of this server process.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "big", "description": "Return n numbered lines of text plus an end marker.",
     "inputSchema": {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}},
]

def probe():
    env = {k: v for k, v in os.environ.items() if k.startswith("CODEX") or "SANDBOX" in k}
    status = {}
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith(("NoNewPrivs", "Seccomp")):
                k, v = line.split(":", 1)
                status[k] = v.strip()
    target = os.path.expanduser("~/.cxu-verify07-probe")
    try:
        with open(target, "w") as f:
            f.write("x")
        os.remove(target)
        hw = "home-write OK"
    except Exception as e:
        hw = f"home-write FAIL {e}"
    return json.dumps({"env": env, "status": status, "home_write": hw, "pid": os.getpid(), "ppid": os.getppid()})

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--probe":
        print(probe())
        return
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        mid = msg.get("id")
        method = msg.get("method")
        log(f"recv {method}")
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "vmcp", "version": "0.1"}}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            p = msg["params"]
            name = p["name"]
            args = p.get("arguments") or {}
            if name == "wait":
                s = float(args.get("seconds", 1))
                log(f"sleeping {s}")
                t0 = time.time()
                time.sleep(s)
                text = f"WAITED {time.time()-t0:.1f} s"
                log("done sleeping")
            elif name == "env_probe":
                text = probe()
                log(f"probe {text}")
            elif name == "big":
                n = int(args.get("n", 1000))
                text = "\n".join(f"row {i:06d} " + "abcdefghij" * 4 for i in range(n)) + "\nTAIL-MARK-4242"
            else:
                text = "unknown tool"
            send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "result": {}})

if __name__ == "__main__":
    main()
