#!/usr/bin/env python3
"""Deliver a completion notification into a Codex thread.
CLI: deliver.py HOME THREAD MODE [TEXT]   MODE = socket | tooloutput | queue | auto
"""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ws import Ws


def sock(home):
    return os.path.join(home, "app-server-control", "app-server-control.sock")


def note_text(out):
    res = json.dumps(out.get("result"))[:4000].replace("<", "&lt;")
    return ("<task-notification><task-id>%s</task-id><status>%s</status><result>%s</result>"
            "<usage>agents=%s duration_ms=%s</usage></task-notification>\n"
            "(Background workflow finished. Tell the user the task-id and status in one line.)"
            % (out["run_id"], out["status"], res, out["tok"].get("agents"), out["ms"]))


def status(home, tid):
    try:
        c = Ws(sock(home), "vx-status")
    except OSError as e:
        return "nosocket:" + type(e).__name__
    try:
        r = c.call("thread/read", {"threadId": tid})
        st = (r.get("thread") or {}).get("status")
        return st.get("type") if isinstance(st, dict) else st
    except RuntimeError as e:
        return "error:" + str(e)[:120]
    finally:
        c.close()


def deliver(home, tid, mode, text, bin_="codex"):
    t0 = time.time()
    r = {"mode": mode}
    if mode == "auto":
        st = status(home, tid)
        r["seen"] = st
        mode = "tooloutput" if st == "idle" else "queue"
        r["chosen"] = mode
    if mode == "queue":
        p = subprocess.run([bin_, "queue", "--thread", tid, "--message", text], env=dict(os.environ, CODEX_HOME=home),
                           capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
        r.update(rc=p.returncode, out=p.stdout.strip()[-200:], err=p.stderr.strip()[-300:])
    else:
        c = Ws(sock(home), "vx-deliver")
        if mode == "tooloutput":
            params = {"threadId": tid, "input": [], "toolOutput": {"name": "vorch_result", "output": text}}
        else:
            params = {"threadId": tid, "input": [{"type": "text", "text": text}]}
        try:
            r["resp"] = json.dumps(c.call("turn/start", params))[:300]
        except RuntimeError as e:
            r["error"] = str(e)[:300]
        c.close()
    r["t_sent"] = t0
    r["secs"] = round(time.time() - t0, 3)
    return r


if __name__ == "__main__":
    home, tid, mode = sys.argv[1:4]
    text = sys.argv[4] if len(sys.argv) > 4 else note_text(
        {"run_id": "manual-" + mode, "status": "completed", "result": {"x": 1}, "tok": {"agents": 0}, "ms": 0})
    print(json.dumps(deliver(home, tid, mode, text, os.environ.get("VX_BIN", "codex"))))
