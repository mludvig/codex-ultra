#!/usr/bin/env python3
"""codex queue --resume into a notLoaded thread.  usage: qresume.py HOME BIN"""
import glob, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deliver
from ws import Ws
h, b = sys.argv[1], sys.argv[2]
c = Ws(deliver.sock(h), "vx-r")
th = c.call("thread/start", {"cwd": "/tmp/cxu-scratch-verify-mcp-driver/repo", "sandbox": "read-only"})["thread"]["id"]
c.call("turn/start", {"threadId": th, "input": [{"type": "text", "text": "Reply with just HELLO."}]})
while deliver.status(h, th) != "idle":
    time.sleep(1)
c.close()
t_close = time.time()
while deliver.status(h, th) != "notLoaded":
    time.sleep(2)
unload = time.time() - t_close
roll = glob.glob(os.path.join(h, "sessions", "*", "*", "*", "*%s.jsonl" % th))[0]
n0 = sum(1 for _ in open(roll))
t0 = time.time()
r = subprocess.run([b, "queue", "--resume", "--thread", th, "--message", "QRES: reply with just RESUMED-OK."],
                   env=dict(os.environ, CODEX_HOME=h), capture_output=True, text=True)
done = None
while time.time() < t0 + 60 and done is None:
    lines = open(roll).read().splitlines()[n0:]
    if any('"task_complete"' in l for l in lines):
        done = time.time() - t0
    time.sleep(0.5)
lines = open(roll).read().splitlines()[n0:]
print({"thread": th, "unload_s_after_disconnect": round(unload, 1), "rc": r.returncode, "out": r.stdout.strip(),
       "turn_done_s": round(done, 2) if done else None, "reply_ok": any("RESUMED-OK" in l and '"assistant"' in l for l in lines),
       "status_after": deliver.status(h, th)}, flush=True)
