import sys, json, os, time
LOG = "/tmp/cxu-scratch-priorart/work/probe_mcp.log"
def log(m):
    with open(LOG, "a") as f: f.write(m + "\n")
env = {k: v for k, v in os.environ.items() if "CODEX" in k or "SANDBOX" in k}
log("env " + json.dumps(env))
st = open("/proc/self/status").read()
log("status " + " | ".join(l for l in st.splitlines() if l.startswith(("NoNewPrivs", "Seccomp"))))
p = os.path.expanduser("~/.cxu-mcp-probe")
try:
    open(p, "w").write("x"); os.remove(p); log("home-write OK")
except Exception as e:
    log("home-write FAIL %r" % e)
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    msg = json.loads(line); mid, method = msg.get("id"), msg.get("method")
    if method == "initialize":
        print(json.dumps({"jsonrpc":"2.0","id":mid,"result":{"protocolVersion":msg["params"].get("protocolVersion","2025-06-18"),"capabilities":{"tools":{}},"serverInfo":{"name":"probe","version":"0.1"}}}), flush=True)
    elif method == "tools/list":
        print(json.dumps({"jsonrpc":"2.0","id":mid,"result":{"tools":[]}}), flush=True)
    elif mid is not None:
        print(json.dumps({"jsonrpc":"2.0","id":mid,"result":{}}), flush=True)
