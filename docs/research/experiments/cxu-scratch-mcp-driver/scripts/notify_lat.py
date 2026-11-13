#!/usr/bin/env python3
"""Measure completion-notification delivery latency into an idle TUI thread.
usage: notify_lat.py TUI_HOME THREAD_ID MODES(comma: queue,socket,tooloutput) REPEATS
Runs the async runner directly (same code path as workflow_start), then reads the thread rollout:
latency = turn task_started timestamp - result.json mtime."""
import json, os, subprocess, sys, time, uuid, glob, datetime

B = "/tmp/cxu-scratch-mcp-driver"
home, tid, modes, reps = sys.argv[1], sys.argv[2], sys.argv[3].split(","), int(sys.argv[4])


def rollout():
    return glob.glob(home + "/sessions/**/*%s.jsonl" % tid, recursive=True)[0]


def events():
    out = []
    for l in open(rollout()):
        d = json.loads(l)
        p = d.get("payload", {})
        if d.get("type") == "event_msg" and p.get("type") in ("task_started", "task_complete"):
            ts = datetime.datetime.fromisoformat(d["timestamp"].replace("Z", "+00:00")).timestamp()
            out.append((ts, p["type"], (p.get("last_agent_message") or "")[:60]))
    return out


for r in range(reps):
    for mode in modes:
        n0 = len(events())
        rid = "lat-%s-%s" % (mode, uuid.uuid4().hex[:6])
        rd = os.path.join(B, "runs", rid)
        os.makedirs(rd)
        spec = {"workflow": "pad", "args": {"n": 1, "secs": 0}, "transport": "exec",
                "notify": "queue" if mode == "queue" else "socket", "tool_output": mode == "tooloutput",
                "thread_id": tid}
        json.dump(spec, open(rd + "/spec.json", "w"))
        env = dict(os.environ, CXU_TUI_HOME=home, CXU_LOG=B + "/logs/notify_lat.log",
                   CXU_WORKER_HOME=B + "/homes/worker")
        subprocess.run([sys.executable, "-I", B + "/proto/cxu_orch.py", "--runner", rd], env=env, timeout=300,
                       stdout=open(rd + "/runner.log", "w"), stderr=subprocess.STDOUT)
        done = os.stat(rd + "/result.json").st_mtime
        end = time.time() + 120
        while time.time() < end:
            ev = events()[n0:]
            if any(e[1] == "task_complete" for e in ev):
                break
            time.sleep(0.5)
        ev = events()[n0:]
        st = [e for e in ev if e[1] == "task_started"]
        cp = [e for e in ev if e[1] == "task_complete"]
        print(json.dumps({"mode": mode, "rep": r, "run": rid,
                          "start_latency_s": round(st[0][0] - done, 3) if st else None,
                          "reply_done_s": round(cp[0][0] - done, 2) if cp else None,
                          "reply": cp[0][2] if cp else None}), flush=True)
        time.sleep(3)
