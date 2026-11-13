#!/usr/bin/env python3
"""Does a delivery wake the clock sleep tool?  usage: wake.py HOME THREAD SESSION MODES REPS [BIN]"""
import datetime, glob, json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deliver

ROOT = "/tmp/cxu-scratch-verify-mcp-driver"
home, tid, sess, modes, reps = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4].split(","), int(sys.argv[5])
bin_ = sys.argv[6] if len(sys.argv) > 6 else "codex"
roll = glob.glob(os.path.join(home, "sessions", "*", "*", "*", "*%s.jsonl" % tid))[0]
DUR = 45000


def ts(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def recs(t0):
    out = []
    for l in open(roll):
        r = json.loads(l)
        if ts(r["timestamp"]) >= t0:
            out.append(r)
    return out


for rep in range(reps):
    for mode in modes:
        while deliver.status(home, tid) != "idle":
            time.sleep(0.5)
        time.sleep(1.5)
        t_send = time.time()
        subprocess.run([ROOT + "/bin/tsend.sh", sess, "Use the clock sleep tool with duration_ms=%d and nothing else. "
                        "After it returns, reply with one line: WOKE-%s-%d plus anything you were told." % (DUR, mode, rep)])
        call = None
        while call is None and time.time() < t_send + 60:
            for r in recs(t_send):
                p = r["payload"]
                if r["type"] == "response_item" and p.get("type") == "function_call" and p.get("name") == "sleep":
                    call = (ts(r["timestamp"]), p["call_id"])
            time.sleep(0.2)
        assert call, "model did not call sleep"
        time.sleep(max(0, call[0] + 10 - time.time()))
        rid = "wake-%s-%d" % (mode, rep)
        t_fire = time.time()
        d = deliver.deliver(home, tid, mode, deliver.note_text({"run_id": rid, "status": "completed", "result": {},
                                                                 "tok": {"agents": 0}, "ms": 0}), bin_)
        out = done = None
        while done is None and time.time() < t_fire + DUR / 1000 + 60:
            for r in recs(t_send):
                p = r["payload"]
                if r["type"] == "response_item" and p.get("type") == "function_call_output" and p.get("call_id") == call[1]:
                    out = (ts(r["timestamp"]), p["output"] if isinstance(p["output"], str) else json.dumps(p["output"]))
                if r["type"] == "event_msg" and p.get("type") == "task_complete" and out:
                    done = ts(r["timestamp"])
            time.sleep(0.2)
        # did the notification land in the sleep turn, or in a later turn?
        turns = [r["payload"].get("turn_id") for r in recs(t_send) if r["type"] == "event_msg"
                 and r["payload"].get("type") == "task_started"]
        print(json.dumps({"mode": mode, "rep": rep, "fired_at_s_into_sleep": round(t_fire - call[0], 2),
                          "sleep_output": out[1][:90] if out else None,
                          "sleep_returned_s_after_fire": round(out[0] - t_fire, 3) if out else None,
                          "turns_started": len(turns), "deliver": {k: d.get(k) for k in ("resp", "error", "rc", "out")}}),
              flush=True)
