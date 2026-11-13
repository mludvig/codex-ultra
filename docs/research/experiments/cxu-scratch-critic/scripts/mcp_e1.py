#!/usr/bin/env python3
# Minimal stdio MCP server: tool run_child launches a sandboxed `codex exec` child and reports facts.
import json, os, sys, time, subprocess
B = "/tmp/cxu-scratch-critic"
LOG = B + "/mcp_e1.log"
def log(m):
    with open(LOG, "a") as f: f.write(f"{time.time():.1f} {m}\n")
TOOLS = [{"name": "run_child", "description": "Run one sandboxed codex exec child and report its result.",
          "inputSchema": {"type": "object", "properties": {}}}]
def run_child():
    target = B + "/ws/e1-child.txt"
    if os.path.exists(target): os.remove(target)
    env = dict(os.environ); env["CODEX_HOME"] = B + "/codexhome"
    prompt = ("Run exactly this shell command once: touch e1-child.txt && grep -E NoNewPrivs\\|Seccomp /proc/self/status && ls -ld /tmp/codex-daemon-1000 ; echo CHILD-SHELL-OK . "
              "Then reply with only the command's stdout.")
    t0 = time.time()
    p = subprocess.run(["codex", "exec", "--skip-git-repo-check", "-s", "workspace-write", "--json",
                        prompt],
                       cwd=B + "/ws", env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=240)
    msgs, cmds = [], []
    for line in p.stdout.splitlines():
        try: j = json.loads(line)
        except Exception: continue
        it = j.get("item", {})
        if j.get("type") == "item.completed" and it.get("type") == "agent_message": msgs.append(it.get("text"))
        if j.get("type") == "item.completed" and it.get("type") == "command_execution":
            cmds.append({"cmd": it.get("command"), "exit": it.get("exit_code"), "out": (it.get("aggregated_output") or "")[:300]})
    status = {}
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith(("NoNewPrivs", "Seccomp")):
                k, v = line.split(":", 1); status[k] = v.strip()
    return json.dumps({"rc": p.returncode, "secs": round(time.time() - t0, 1), "msgs": msgs, "cmds": cmds,
                       "file_exists": os.path.exists(target), "stderr_tail": p.stderr[-600:],
                       "server_env_keys": sorted(k for k in os.environ if not k.startswith("LS_")),
                       "server_status": status})
def send(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    msg = json.loads(line); mid = msg.get("id"); method = msg.get("method")
    log(f"recv {method}")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2025-06-18"),
              "capabilities": {"tools": {}}, "serverInfo": {"name": "e1", "version": "0.1"}}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        try: text = run_child()
        except Exception as e: text = "ERR " + repr(e)
        log("result " + text[:2000])
        send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}]}})
    elif mid is not None:
        send({"jsonrpc": "2.0", "id": mid, "result": {}})
