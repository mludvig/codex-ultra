#!/usr/bin/env python3
"""Worker transport bench: N parallel schema tasks via `codex exec` processes vs one `codex app-server` (stdio) with N threads.
usage: bench.py exec|app N BIN
Prints one JSON line: wall, per-worker first-token-free timings, peak RSS (MB) of the transport process trees, tokens, schema ok."""
import json, os, subprocess, sys, threading, time

ROOT = "/tmp/cxu-scratch-verify-mcp-driver"
mode, n, BIN = sys.argv[1], int(sys.argv[2]), sys.argv[3]
HOME = ROOT + "/homes/worker"
MODEL = "global.openai.gpt-6.1-sol"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["ok", "why"],
          "properties": {"ok": {"type": "boolean"}, "why": {"type": "string"}}}
env = dict(os.environ, CODEX_HOME=HOME)
roots, peak, stop = [], [0], threading.Event()


def tree_rss():
    out = subprocess.run(["ps", "-eo", "pid=,ppid=,rss="], capture_output=True, text=True).stdout.split()
    rows = [(int(out[i]), int(out[i + 1]), int(out[i + 2])) for i in range(0, len(out), 3)]
    kids = {}
    for p, pp, r in rows:
        kids.setdefault(pp, []).append((p, r))
    rss = {p: r for p, _, r in rows}
    tot, st = 0, list(roots)
    seen = set()
    while st:
        p = st.pop()
        if p in seen:
            continue
        seen.add(p)
        tot += rss.get(p, 0)
        st += [c for c, _ in kids.get(p, [])]
    return tot


def sampler():
    while not stop.is_set():
        peak[0] = max(peak[0], tree_rss())
        time.sleep(0.2)


res = [None] * n
t0 = time.time()
threading.Thread(target=sampler, daemon=True).start()
if mode == "exec":
    sp = ROOT + "/runs/bench-schema.json"
    json.dump(SCHEMA, open(sp, "w"))

    def one(i):
        s = time.time()
        p = subprocess.Popen([BIN, "exec", "--json", "--skip-git-repo-check", "-s", "read-only", "-C", ROOT + "/repo",
                              "-m", MODEL, "-c", 'model_reasoning_effort="low"', "--output-schema", sp,
                              'No tools. Reply ok=true why="W%d".' % i], env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        roots.append(p.pid)
        first, text, usage = None, None, {}
        for line in p.stdout:
            ev = json.loads(line)
            if ev.get("type") == "thread.started" and first is None:
                first = time.time() - s
            if ev.get("type") == "item.completed" and ev["item"].get("type") == "agent_message":
                text = ev["item"]["text"]
            if ev.get("type") == "turn.completed":
                usage = ev["usage"]
        p.wait()
        ok = False
        try:
            ok = json.loads(text)["why"] == "W%d" % i
        except Exception:  # noqa
            pass
        res[i] = {"secs": round(time.time() - s, 2), "start": round(first or -1, 3), "ok": ok,
                  "in": usage.get("input_tokens"), "out": usage.get("output_tokens")}
    ts = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
else:
    p = subprocess.Popen([BIN, "app-server"], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, bufsize=1)
    roots.append(p.pid)
    lk = threading.Lock()
    waiters, notes = {}, []
    ids = [0]

    def rd():
        for line in p.stdout:
            m = json.loads(line)
            if "id" in m and "method" not in m:
                waiters[m["id"]] = m
            else:
                with lk:
                    notes.append((time.time(), m))

    threading.Thread(target=rd, daemon=True).start()

    def call(method, params):
        with lk:
            ids[0] += 1
            me = ids[0]
            p.stdin.write(json.dumps({"id": me, "method": method, "params": params}) + "\n")
            p.stdin.flush()
        while me not in waiters:
            time.sleep(0.01)
        m = waiters.pop(me)
        if "error" in m:
            raise RuntimeError(json.dumps(m["error"]))
        return m["result"]

    call("initialize", {"clientInfo": {"name": "vx-bench", "version": "1"}})
    p.stdin.write(json.dumps({"method": "initialized", "params": {}}) + "\n")
    p.stdin.flush()
    ready = time.time() - t0

    def one(i):
        s = time.time()
        th = call("thread/start", {"cwd": ROOT + "/repo", "sandbox": "read-only", "model": MODEL})["thread"]["id"]
        first = time.time() - s
        tu = call("turn/start", {"threadId": th, "effort": "low", "outputSchema": SCHEMA,
                                 "input": [{"type": "text", "text": 'No tools. Reply ok=true why="W%d".' % i}]})
        turn = tu["turn"]["id"]
        text, usage = None, {}
        while True:
            with lk:
                mine = [m for _, m in notes if (m.get("params") or {}).get("threadId") == th]
            done = [m for m in mine if m.get("method") == "turn/completed"]
            if done:
                for m in mine:
                    if m.get("method") == "item/completed" and m["params"]["item"].get("type") == "agentMessage":
                        text = m["params"]["item"].get("text")
                    if m.get("method") == "thread/tokenUsage/updated":
                        usage = m["params"]["tokenUsage"]["total"]
                break
            time.sleep(0.05)
        ok = False
        try:
            ok = json.loads(text)["why"] == "W%d" % i
        except Exception:  # noqa
            pass
        res[i] = {"secs": round(time.time() - s, 2), "start": round(first, 3), "ok": ok,
                  "in": usage.get("inputTokens"), "out": usage.get("outputTokens"), "turn": turn[:8]}
    ts = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    p.stdin.close()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        p.kill()
wall = time.time() - t0
stop.set()
secs = sorted(r["secs"] for r in res)
print(json.dumps({"mode": mode, "n": n, "bin": os.path.basename(os.path.dirname(os.path.dirname(BIN))) or BIN,
                  "wall": round(wall, 2), "median_worker": secs[len(secs) // 2], "max_worker": secs[-1],
                  "median_start": sorted(r["start"] for r in res)[n // 2], "ok": sum(r["ok"] for r in res),
                  "in_med": sorted((r["in"] or 0) for r in res)[n // 2], "out_med": sorted((r["out"] or 0) for r in res)[n // 2],
                  "peak_rss_mb": round(peak[0] / 1024), **({"ready": round(ready, 3)} if mode == "app" else {})}))
