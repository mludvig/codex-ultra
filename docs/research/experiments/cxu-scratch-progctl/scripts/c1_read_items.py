import sys, os, json
sys.path.insert(0, "/tmp/cxu-scratch-progctl/scripts")
from rpc import RPC
env = dict(os.environ, CODEX_HOME="/tmp/cxu-scratch-progctl/codexhome")
r = RPC([sys.argv[1], "app-server"], env=env, log="/tmp/cxu-scratch-progctl/c1.log")
r.init()
res = r.req("thread/read", {"threadId": sys.argv[2], "includeTurns": True})
for t in res["thread"]["turns"]:
    for it in t["items"]:
        print(it["type"], it.get("command", ""), it.get("status", ""), it.get("exitCode", ""), (it.get("aggregatedOutput") or "")[:80].replace("\n", " "))
r.close()
