#!/usr/bin/env python3
"""Latency of notification delivery into an idle TUI thread.
usage: lat.py HOME THREAD MODES(comma) REPS [BIN]
Start latency = rollout task_started timestamp - wall time just before delivery began."""
import datetime, glob, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deliver

home, tid, modes, reps = sys.argv[1], sys.argv[2], sys.argv[3].split(","), int(sys.argv[4])
bin_ = sys.argv[5] if len(sys.argv) > 5 else "codex"
roll = glob.glob(os.path.join(home, "sessions", "*", "*", "*", "*%s.jsonl" % tid))[0]


def ts(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def events_after(t0):
    out = []
    for l in open(roll):
        r = json.loads(l)
        if r.get("type") == "event_msg" and ts(r["timestamp"]) >= t0 - 0.002:
            out.append((ts(r["timestamp"]), r["payload"].get("type"), r["payload"]))
    return out


def wait_idle(limit=120):
    end = time.time() + limit
    while time.time() < end:
        if deliver.status(home, tid) == "idle":
            return True
        time.sleep(0.5)
    return False


for rep in range(reps):
    for mode in modes:
        assert wait_idle(), "thread not idle"
        time.sleep(1.5)
        rid = "lat-%s-%d-%s" % (mode, rep, os.urandom(2).hex())
        text = deliver.note_text({"run_id": rid, "status": "completed", "result": {"rep": rep}, "tok": {"agents": 1},
                                  "ms": 1})
        t0 = time.time()
        r = deliver.deliver(home, tid, mode, text, bin_)
        start = done = None
        end = time.time() + 90
        while time.time() < end and done is None:
            for t, typ, p in events_after(t0):
                if typ == "task_started" and start is None:
                    start = t
                if typ == "task_complete" and start is not None:
                    done = t
            time.sleep(0.05)
        print(json.dumps({"mode": mode, "rep": rep, "rid": rid,
                          "start_latency_s": round(start - t0, 3) if start else None,
                          "reply_done_s": round(done - t0, 2) if done else None,
                          "deliver_call_s": r.get("secs"), "err": r.get("error") or (r.get("err") if r.get("rc") else None)}),
              flush=True)
