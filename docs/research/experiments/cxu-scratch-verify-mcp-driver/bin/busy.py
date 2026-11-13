#!/usr/bin/env python3
"""Deliveries into a busy thread: queue fired first, then socket text.  usage: busy.py HOME THREAD SESSION REPS [BIN]"""
import datetime, glob, json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deliver

ROOT = "/tmp/cxu-scratch-verify-mcp-driver"
home, tid, sess, reps = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
bin_ = sys.argv[5] if len(sys.argv) > 5 else "codex"
roll = glob.glob(os.path.join(home, "sessions", "*", "*", "*", "*%s.jsonl" % tid))[0]


def ts(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def recs(t0):
    return [r for r in map(json.loads, open(roll)) if ts(r["timestamp"]) >= t0]


for rep in range(reps):
    while deliver.status(home, tid) != "idle":
        time.sleep(0.5)
    time.sleep(1.5)
    t0 = time.time()
    subprocess.run([ROOT + "/bin/tsend.sh", sess, "Run `sleep 20` in the shell, then reply BUSY-DONE-%d plus a list of any "
                    "notification ids you have seen." % rep])
    while not [1 for r in recs(t0) if r["type"] == "response_item" and r["payload"].get("type") == "function_call"]:
        time.sleep(0.2)
    time.sleep(2)
    qtag, stag = "QFIRST-%d-%s" % (rep, os.urandom(2).hex()), "SSECOND-%d-%s" % (rep, os.urandom(2).hex())
    q = deliver.deliver(home, tid, "queue", "Notification %s (delivered via queue)." % qtag, bin_)
    time.sleep(0.5)
    s = deliver.deliver(home, tid, "socket", "Notification %s (delivered via socket)." % stag, bin_)
    time.sleep(3)
    while deliver.status(home, tid) != "idle":
        time.sleep(0.5)
    time.sleep(8)
    while deliver.status(home, tid) != "idle":
        time.sleep(0.5)
    cur, seen = None, []
    for r in recs(t0):
        p = r["payload"]
        if r["type"] == "event_msg" and p.get("type") == "task_started":
            cur = p.get("turn_id")
        if r["type"] == "response_item" and p.get("type") == "message" and p.get("role") == "user":
            txt = json.dumps(p.get("content"))
            for tag in (qtag, stag):
                if tag in txt:
                    seen.append((tag.split("-")[0], cur[-6:], round(ts(r["timestamp"]) - t0, 2)))
    turns = [r["payload"]["turn_id"][-6:] for r in recs(t0) if r["type"] == "event_msg" and r["payload"].get("type") == "task_started"]
    print(json.dumps({"rep": rep, "turns": turns, "socket_resp_turn": (json.loads(s["resp"])["turn"]["id"][-6:] if s.get("resp") else s),
                      "queue_out": q.get("out"), "arrivals(tag,turn,t)": seen}), flush=True)
