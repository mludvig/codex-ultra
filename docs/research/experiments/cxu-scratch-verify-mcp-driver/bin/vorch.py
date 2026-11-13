#!/usr/bin/env python3
"""vorch: independent verification MCP server (stdlib only, JSON-RPC over stdio).

Tools
  probe(note)                      -> _meta, env keys, pid/pgid/ppid/sid
  run(workflow, args)              -> BLOCKING multi-agent workflow (codex exec workers)
  start(workflow, args, deliver)   -> async: detached runner, returns run id immediately
  status(run_id) / result(run_id) / cancel(run_id)
Workflows
  audit: phase A 3 parallel workers (sleep S then review), phase B planner, phase C 2 parallel critics (sleep S)
  nap:   server-side sleep only (no workers)  args.secs
  fan:   N parallel trivial schema workers     args.n
Env
  VX_LOG          jsonl log path
  VX_WORKER_HOME  CODEX_HOME for workers
  VX_TUI_HOME     CODEX_HOME of the TUI/daemon (for notifications)
  VX_BIN          codex binary for workers + queue (default codex)
  VX_IGNORE_CANCEL=1   ignore notifications/cancelled and EOF
  VX_SAME_PGRP=1       keep workers in the server's process group (no setsid)
  VX_PROGRESS=1        send notifications/progress every 5 s during blocking calls
"""
import json, os, sys, time, threading, subprocess, signal, uuid

ROOT = "/tmp/cxu-scratch-verify-mcp-driver"
LOG = os.environ.get("VX_LOG", ROOT + "/logs/vorch.log")
RUNS = ROOT + "/runs"
REPO = ROOT + "/repo"
BIN = os.environ.get("VX_BIN", "codex")
SELF = os.path.abspath(__file__)
SOL, LUNA = "global.openai.gpt-6.1-sol", "global.openai.gpt-6-luna"
_wl, _ol = threading.Lock(), threading.Lock()


def log(kind, **kw):
    with _wl, open(LOG, "a") as f:
        f.write(json.dumps({"t": round(time.time(), 3), "pid": os.getpid(), "kind": kind, **kw}, default=str) + "\n")


class Stop(Exception):
    pass


class Job:
    def __init__(self, rid, spec):
        self.rid, self.spec = rid, spec
        self.dir = os.path.join(RUNS, rid)
        os.makedirs(self.dir, exist_ok=True)
        self.stop = threading.Event()
        self.procs, self.lk = {}, threading.Lock()
        self.t0 = time.time()
        self.tok = {"in": 0, "out": 0, "agents": 0, "ok": 0, "bad": 0}

    def j(self, ev, **kw):
        with self.lk, open(self.dir + "/journal.jsonl", "a") as f:
            f.write(json.dumps({"dt": round(time.time() - self.t0, 2), "ev": ev, **kw}, default=str) + "\n")

    def kill(self):
        with self.lk:
            ps = list(self.procs.values())
        out = []
        for p in ps:
            try:
                if os.environ.get("VX_SAME_PGRP"):
                    p.terminate()
                else:
                    os.killpg(p.pid, signal.SIGTERM)
                out.append(p.pid)
            except ProcessLookupError:
                pass
        return out


def worker(job, name, prompt, schema, model, effort, sandbox="read-only"):
    if job.stop.is_set():
        raise Stop()
    sp = os.path.join(job.dir, "schema-%s.json" % name)
    json.dump(schema, open(sp, "w"))
    cmd = [BIN, "exec", "--json", "--skip-git-repo-check", "-s", sandbox, "-C", REPO, "-m", model,
           "-c", 'model_reasoning_effort="%s"' % effort, "--output-schema", sp, prompt]
    env = dict(os.environ, CODEX_HOME=os.environ.get("VX_WORKER_HOME", ROOT + "/homes/worker"))
    t0 = time.time()
    p = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=open(job.dir + "/%s.err" % name, "a"), text=True,
                         start_new_session=not os.environ.get("VX_SAME_PGRP"))
    with job.lk:
        job.procs[name] = p
        job.tok["agents"] += 1
    job.j("spawn", name=name, pid=p.pid, model=model, effort=effort)
    text, usage = None, {}
    for line in p.stdout:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "item.completed" and (ev.get("item") or {}).get("type") == "agent_message":
            text = ev["item"].get("text")
        elif ev.get("type") == "turn.completed":
            usage = ev.get("usage") or {}
    p.wait()
    with job.lk:
        job.procs.pop(name, None)
        job.tok["in"] += usage.get("input_tokens", 0)
        job.tok["out"] += usage.get("output_tokens", 0)
    if job.stop.is_set():
        job.j("worker_stopped", name=name, rc=p.returncode)
        raise Stop()
    out = None
    try:
        out = json.loads(text) if text else None
        ok = isinstance(out, dict) and all(k in out for k in schema.get("required", []))
    except ValueError:
        ok = False
    with job.lk:
        job.tok["ok" if ok else "bad"] += 1
    job.j("end", name=name, rc=p.returncode, ok=ok, secs=round(time.time() - t0, 1), usage=usage)
    return out if ok else None


def gather(job, specs):
    res = [None] * len(specs)

    def one(i, s):
        try:
            res[i] = worker(job, **s)
        except Stop:
            pass
    ts = [threading.Thread(target=one, args=(i, s), daemon=True) for i, s in enumerate(specs)]
    [t.start() for t in ts]
    for t in ts:
        while t.is_alive():
            t.join(0.5)
    if job.stop.is_set():
        raise Stop()
    return res


LIST = {"type": "object", "additionalProperties": False, "required": ["items"],
        "properties": {"items": {"type": "array", "items": {"type": "string"}}}}
OKS = {"type": "object", "additionalProperties": False, "required": ["ok", "why"],
       "properties": {"ok": {"type": "boolean"}, "why": {"type": "string"}}}


def nap_prefix(s):
    return ("Step 1: run the shell command `sleep %d && echo NAPPED` and wait until it has printed NAPPED "
            "(it takes %d s; if the tool returns early, keep polling the same session until it exits). Step 2: " % (s, s)
            if s else "")


def wf_audit(job, a):
    s = int(a.get("sleep", 300))
    job.j("phase", p="A")
    found = gather(job, [dict(name="a-" + k, model=m, effort=e, schema=LIST,
                              prompt=nap_prefix(s) + "Read calc.py. Give at most 2 short items about %s. Do not edit files." % k)
                         for k, m, e in [("errors", SOL, "low"), ("naming", LUNA, "medium"), ("tests", SOL, "medium")]])
    items = [x for r in found if r for x in r["items"]]
    job.j("phase", p="B")
    plan = worker(job, "b-plan", "Turn these into at most 3 fix steps: " + json.dumps(items), LIST, SOL, "low")
    job.j("phase", p="C")
    crit = gather(job, [dict(name="c-%d" % i, model=m, effort="low", schema=OKS,
                             prompt=nap_prefix(s) + "Read calc.py. Is this plan sound? " + json.dumps(plan))
                        for i, m in enumerate([SOL, LUNA])])
    return {"items": items, "plan": plan, "critiques": crit}


def wf_nap(job, a):
    end = time.time() + float(a.get("secs", 30))
    while time.time() < end:
        if job.stop.is_set():
            raise Stop()
        time.sleep(0.2)
    return {"napped": a.get("secs", 30)}


def wf_fan(job, a):
    n = int(a.get("n", 3))
    return {"r": gather(job, [dict(name="f%d" % i, model=a.get("model", SOL), effort="low", schema=OKS,
                                   prompt=nap_prefix(int(a.get("sleep", 0))) + "No tools. Reply ok=true why=\"F%d\"." % i)
                              for i in range(n)])}


WF = {"audit": wf_audit, "nap": wf_nap, "fan": wf_fan}


def execute(job):
    job.j("start", spec=job.spec)
    st = "completed"
    try:
        res = WF[job.spec["workflow"]](job, job.spec.get("args") or {})
    except Stop:
        res, st = None, "cancelled"
    except Exception as e:  # noqa
        res, st = {"error": repr(e)}, "failed"
    out = {"run_id": job.rid, "status": st, "ms": int((time.time() - job.t0) * 1000), "tok": job.tok, "result": res}
    json.dump(out, open(job.dir + "/result.json", "w"))
    job.j("finish", status=st)
    return out


# ------------------------------------------------------------------ async runner + delivery
def runner(rid):
    spec = json.load(open(os.path.join(RUNS, rid, "spec.json")))
    job = Job(rid, spec)
    signal.signal(signal.SIGTERM, lambda *_: (job.stop.set(), job.j("runner_term", killed=job.kill())))
    out = execute(job)
    sys.path.insert(0, ROOT + "/bin")
    import deliver
    r = deliver.deliver(spec.get("home") or os.environ.get("VX_TUI_HOME"), spec["thread"], spec.get("deliver", "auto"),
                        deliver.note_text(out), bin_=BIN)
    job.j("delivered", **r)
    log("runner_delivered", rid=rid, **r)


# ------------------------------------------------------------------ MCP stdio
TOOLS = [
    {"name": "probe", "description": "Diagnostics: returns request _meta and process info.",
     "inputSchema": {"type": "object", "properties": {"note": {"type": "string"}}}},
    {"name": "run", "description": "Run a workflow (audit|nap|fan) and BLOCK until done.",
     "inputSchema": {"type": "object", "required": ["workflow"],
                     "properties": {"workflow": {"type": "string"}, "args": {"type": "object"}}}},
    {"name": "start", "description": "Start a workflow in the background; returns run_id at once. A completion "
     "notification arrives in this thread later; do not poll.",
     "inputSchema": {"type": "object", "required": ["workflow"],
                     "properties": {"workflow": {"type": "string"}, "args": {"type": "object"},
                                    "deliver": {"type": "string", "enum": ["auto", "socket", "tooloutput", "queue"]}}}},
    {"name": "status", "description": "Status of a background run.",
     "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "result", "description": "Result of a background run.",
     "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "cancel", "description": "Cancel a background run.",
     "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
]
INFLIGHT = {}


def send(o):
    o["jsonrpc"] = "2.0"
    with _ol:
        sys.stdout.write(json.dumps(o) + "\n")
        sys.stdout.flush()


def reply(mid, obj, err=False):
    send({"id": mid, "result": {"content": [{"type": "text", "text": json.dumps(obj)}], "isError": err}})


def progress_pump(job, token):
    k = 0
    while not job.done.is_set():
        job.done.wait(5)
        k += 1
        send({"method": "notifications/progress", "params": {"progressToken": token, "progress": k,
                                                            "message": "vorch progress tick %d" % k}})
        log("progress_sent", n=k)


def call(mid, p):
    name, a, meta = p.get("name"), p.get("arguments") or {}, p.get("_meta") or {}
    try:
        if name == "probe":
            reply(mid, {"meta": meta, "env": sorted(os.environ), "pid": os.getpid(), "pgid": os.getpgid(0),
                        "ppid": os.getppid(), "sid": os.getsid(0), "note": a.get("note")})
        elif name == "run":
            job = Job("blk-" + uuid.uuid4().hex[:6], {"workflow": a["workflow"], "args": a.get("args"),
                                                     "thread": meta.get("threadId")})
            job.done = threading.Event()
            INFLIGHT[mid] = job
            if os.environ.get("VX_PROGRESS") and meta.get("progressToken") is not None:
                threading.Thread(target=progress_pump, args=(job, meta["progressToken"]), daemon=True).start()
            out = execute(job)
            job.done.set()
            INFLIGHT.pop(mid, None)
            log("run_done", id=mid, rid=job.rid, status=out["status"], ms=out["ms"])
            reply(mid, out)
            log("replied", id=mid)
        elif name == "start":
            rid = "bg-" + uuid.uuid4().hex[:6]
            os.makedirs(os.path.join(RUNS, rid))
            spec = {"workflow": a["workflow"], "args": a.get("args"), "deliver": a.get("deliver", "auto"),
                    "thread": meta.get("threadId"), "home": os.environ.get("VX_TUI_HOME"), "t": time.time()}
            json.dump(spec, open(os.path.join(RUNS, rid, "spec.json"), "w"))
            pr = subprocess.Popen([sys.executable, "-I", SELF, "--runner", rid], stdin=subprocess.DEVNULL,
                                  stdout=open(os.path.join(RUNS, rid, "runner.out"), "a"), stderr=subprocess.STDOUT,
                                  start_new_session=True)
            json.dump({"pid": pr.pid}, open(os.path.join(RUNS, rid, "pid.json"), "w"))
            log("started", rid=rid, runner=pr.pid, thread=spec["thread"])
            reply(mid, {"run_id": rid, "status": "running", "note": "Notification will arrive; do not poll."})
        elif name in ("status", "result"):
            d = os.path.join(RUNS, a["run_id"])
            f = d + "/result.json"
            reply(mid, json.load(open(f)) if os.path.exists(f) else {"status": "running"})
        elif name == "cancel":
            pid = json.load(open(os.path.join(RUNS, a["run_id"], "pid.json")))["pid"]
            os.kill(pid, signal.SIGTERM)
            reply(mid, {"cancelled": a["run_id"]})
        else:
            reply(mid, {"error": "no such tool"}, True)
    except Exception as e:  # noqa
        log("err", id=mid, e=repr(e))
        reply(mid, {"error": repr(e)}, True)


def stop_all(why):
    if os.environ.get("VX_IGNORE_CANCEL"):
        log(why + "_ignored", inflight=list(INFLIGHT))
        return
    for job in list(INFLIGHT.values()):
        job.stop.set()
        log(why + "_kill", rid=job.rid, killed=job.kill())


def main():
    log("server_start", argv=sys.argv, pgid=os.getpgid(0), ppid=os.getppid(), sid=os.getsid(0),
        env=sorted(os.environ))

    def term(sig, _):
        log("signal", sig=sig, inflight=list(INFLIGHT))
        stop_all("sig")
        os._exit(0)
    signal.signal(signal.SIGTERM, term)
    signal.signal(signal.SIGHUP, term)
    for line in sys.stdin:
        if not line.strip():
            continue
        m = json.loads(line)
        mid, meth, p = m.get("id"), m.get("method"), m.get("params") or {}
        log("recv", method=meth, id=mid, name=p.get("name"), meta=p.get("_meta"),
            params=p if (meth or "").startswith("notifications/") else None,
            proto=p.get("protocolVersion") if meth == "initialize" else None)
        if meth == "initialize":
            send({"id": mid, "result": {"protocolVersion": p.get("protocolVersion", "2025-06-18"),
                                        "capabilities": {"tools": {}}, "serverInfo": {"name": "vorch", "version": "1"}}})
        elif meth == "tools/list":
            send({"id": mid, "result": {"tools": TOOLS}})
        elif meth == "tools/call":
            threading.Thread(target=call, args=(mid, p), daemon=True).start()
        elif meth == "notifications/cancelled":
            job = INFLIGHT.get(p.get("requestId"))
            if job and not os.environ.get("VX_IGNORE_CANCEL"):
                job.stop.set()
                log("cancel_kill", rid=job.rid, killed=job.kill())
            else:
                log("cancel_seen", found=bool(job))
        elif mid is not None and meth:
            send({"id": mid, "result": {}})
    log("stdin_eof", inflight=list(INFLIGHT))
    stop_all("eof")


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--runner":
        runner(sys.argv[2])
    else:
        main()
