#!/usr/bin/env python3
"""Compare worker transports: N parallel agents via `codex exec` vs threads on one app-server.
usage: bench.py N REPEATS  -> prints per-run stats JSON lines, then a summary."""
import json, os, subprocess, sys, time, statistics as st

ORCH = "/tmp/cxu-scratch-mcp-driver/proto/cxu_orch.py"
RUNS = "/tmp/cxu-scratch-mcp-driver/runs"


def descendants(root):
    kids = {}
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                f = open("/proc/%s/stat" % p).read()
                ppid = int(f.rsplit(")", 1)[1].split()[1])
                kids.setdefault(ppid, []).append(int(p))
            except Exception:
                pass
    out, todo = [], [root]
    while todo:
        x = todo.pop()
        for c in kids.get(x, []):
            out.append(c)
            todo.append(c)
    return out


def rss_kb(pids):
    tot = 0
    for p in pids:
        try:
            for line in open("/proc/%d/status" % p):
                if line.startswith("VmRSS:"):
                    tot += int(line.split()[1])
        except Exception:
            pass
    return tot


def one(transport, n):
    before = set(os.listdir(RUNS))
    t0 = time.time()
    p = subprocess.Popen([sys.executable, "-I", ORCH, "--bench", transport, str(n)], stdout=subprocess.PIPE, text=True)
    peak_rss, peak_procs = 0, 0
    while p.poll() is None:
        d = descendants(p.pid)
        peak_procs = max(peak_procs, len(d))
        peak_rss = max(peak_rss, rss_kb(d))
        time.sleep(0.25)
    out = json.loads(p.stdout.read().strip().splitlines()[-1])
    wall = time.time() - t0
    rd = [x for x in set(os.listdir(RUNS)) - before][0]
    j = [json.loads(l) for l in open(os.path.join(RUNS, rd, "journal.jsonl"))]
    start = {e["name"]: e["t"] for e in j if e["ev"] == "agent_start"}
    ts = {e["name"]: e["t"] for e in j if e["ev"] == "thread_started"}
    ends = [e for e in j if e["ev"] == "agent_end"]
    lat = sorted(ts[k] - start[k] for k in ts)
    return {"transport": transport, "n": n, "status": out["status"], "ok": sum(1 for e in ends if e["ok"]),
            "wall_s": round(wall, 2), "duration_s": out["duration_ms"] / 1000,
            "thread_start_lat_s": {"min": round(lat[0], 2), "median": round(st.median(lat), 2), "max": round(lat[-1], 2)},
            "agent_secs_median": round(st.median(e["secs"] for e in ends), 2),
            "input_tokens": out["usage"]["input_tokens"], "output_tokens": out["usage"]["output_tokens"],
            "peak_rss_mb": round(peak_rss / 1024), "peak_procs": peak_procs, "run": rd}


if __name__ == "__main__":
    n, reps = int(sys.argv[1]), int(sys.argv[2])
    res = []
    for r in range(reps):
        for tr in ("exec", "appserver"):
            x = one(tr, n)
            res.append(x)
            print(json.dumps(x), flush=True)
    for tr in ("exec", "appserver"):
        xs = [x for x in res if x["transport"] == tr]
        print(tr, "n=%d" % len(xs), "wall median %.2f" % st.median(x["wall_s"] for x in xs),
              "thread_start median-of-medians %.2f" % st.median(x["thread_start_lat_s"]["median"] for x in xs),
              "max-lat median %.2f" % st.median(x["thread_start_lat_s"]["max"] for x in xs),
              "peak_rss_mb median %d" % st.median(x["peak_rss_mb"] for x in xs),
              "input_tokens median %d" % st.median(x["input_tokens"] for x in xs))
