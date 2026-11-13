#!/usr/bin/env python3
"""Esc during a blocking vx.run: measure Esc -> notifications/cancelled latency and worker cleanup.
usage: esc.py SESSION VORCH_LOG REPS [WAIT_AFTER_SPAWN]"""
import glob, json, os, subprocess, sys, time

ROOT = "/tmp/cxu-scratch-verify-mcp-driver"
sess, logf, reps = sys.argv[1], sys.argv[2], int(sys.argv[3])
wait = float(sys.argv[4]) if len(sys.argv) > 4 else 5
PROMPT = 'Call the vx run tool with workflow="fan" and args={"n": 3, "sleep": 150}. Then reply with its status only.'


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def log_after(off):
    with open(logf) as f:
        f.seek(off)
        return [json.loads(l) for l in f if l.strip()]


for rep in range(reps):
    off = os.path.getsize(logf)
    t_send = time.time()
    subprocess.run([ROOT + "/bin/tsend.sh", sess, PROMPT], check=True)
    jd, pids = None, []
    end = time.time() + 120
    while time.time() < end:
        ds = [d for d in glob.glob(ROOT + "/runs/blk-*") if os.path.getmtime(d) > t_send]
        if ds:
            jd = max(ds, key=os.path.getmtime)
            sp = [json.loads(l) for l in open(jd + "/journal.jsonl") if '"spawn"' in l]
            if len(sp) >= 3:
                pids = [s["pid"] for s in sp]
                break
        time.sleep(0.3)
    assert pids, "no workers spawned"
    time.sleep(wait)
    t_esc = time.time()
    subprocess.run(["tmux", "send-keys", "-t", sess, "Escape"], check=True)
    canc = kill = None
    end = time.time() + 20
    while time.time() < end and kill is None:
        for m in log_after(off):
            if m["kind"] == "recv" and m.get("method") == "notifications/cancelled" and canc is None:
                canc = m
            if m["kind"] in ("cancel_kill", "cancel_seen"):
                kill = m
        time.sleep(0.05)
    time.sleep(2.5)
    pane = subprocess.run(["tmux", "capture-pane", "-p", "-t", sess], capture_output=True, text=True).stdout
    tail = [l.strip() for l in pane.splitlines() if l.strip()][-9:-3]
    print(json.dumps({"rep": rep, "run": os.path.basename(jd), "esc_to_cancel_ms": round((canc["t"] - t_esc) * 1000, 1) if canc else None,
                      "cancel_params": (canc or {}).get("params"), "server_action": (kill or {}).get("kind"),
                      "killed": (kill or {}).get("killed"), "alive_after_2.5s": [p for p in pids if alive(p)],
                      "pane": tail}), flush=True)
    time.sleep(4)
