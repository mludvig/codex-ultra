#!/usr/bin/env python3
"""Queue delivery right after an Esc interrupt.  usage: qesc.py HOME THREAD SESSION REPS [BIN] [WATCH_S]"""
import datetime, glob, json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deliver
from ws import Ws

ROOT = "/tmp/cxu-scratch-verify-mcp-driver"
home, tid, sess, reps = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
bin_ = sys.argv[5] if len(sys.argv) > 5 else "codex"
watch = float(sys.argv[6]) if len(sys.argv) > 6 else 30
roll = glob.glob(os.path.join(home, "sessions", "*", "*", "*", "*%s.jsonl" % tid))[0]


def ts(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def evs(t0, kind):
    return [ts(r["timestamp"]) for r in map(json.loads, open(roll))
            if ts(r["timestamp"]) >= t0 and r["type"] == "event_msg" and r["payload"].get("type") == kind]


def qlen():
    c = Ws(deliver.sock(home), "vx-q")
    try:
        return len(c.call("thread/queue/list", {"threadId": tid})["data"]), deliver.status(home, tid)
    finally:
        c.close()


for rep in range(reps):
    while deliver.status(home, tid) != "idle":
        time.sleep(0.5)
    time.sleep(1.5)
    t_send = time.time()
    subprocess.run([ROOT + "/bin/tsend.sh", sess, "Run `sleep 30` in the shell, then reply DONE30-%d." % rep])
    while not [1 for r in map(json.loads, open(roll)) if ts(r["timestamp"]) >= t_send and r["type"] == "response_item"
               and r["payload"].get("type") in ("function_call", "custom_tool_call")]:
        time.sleep(0.2)
    time.sleep(4)
    subprocess.run(["tmux", "send-keys", "-t", sess, "Escape"])
    time.sleep(1.5)
    st_before = deliver.status(home, tid)
    t_q = time.time()
    d = deliver.deliver(home, tid, "queue", deliver.note_text({"run_id": "qesc-%d" % rep, "status": "completed",
                                                               "result": {}, "tok": {"agents": 0}, "ms": 0}), bin_)
    samples = []
    while time.time() < t_q + watch:
        time.sleep(3)
        n, st = qlen()
        samples.append((round(time.time() - t_q), n, st))
    started_before_unstick = len(evs(t_q, "task_started"))
    t_u = time.time()
    deliver.deliver(home, tid, "socket", "UNSTICK-%d: reply with just OK." % rep, bin_)
    drained = None
    while time.time() < t_u + 60 and drained is None:
        time.sleep(0.5)
        if qlen()[0] == 0:
            drained = round(time.time() - t_u, 1)
    time.sleep(1)
    print(json.dumps({"rep": rep, "status_after_esc": st_before, "queue_rc": d.get("rc"), "queue_out": d.get("out"),
                      "samples(t,queue_len,status)": samples, "turns_started_during_watch": started_before_unstick,
                      "drained_s_after_socket_unstick": drained,
                      "turns_after_unstick": len(evs(t_u, "task_started"))}), flush=True)
