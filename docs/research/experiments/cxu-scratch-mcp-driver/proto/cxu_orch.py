#!/usr/bin/env python3
"""cxu_orch: zero-dependency stdio MCP server prototype that hosts a CC-style workflow runtime for Codex.

Tools: whoami, workflow_run (blocking), workflow_start/status/result/cancel (async + completion notification).
Workers: `codex exec --json --output-schema` per agent (transport=exec) or threads on one private
`codex app-server` (stdio) per run (transport=appserver).
Also usable from the shell:  cxu_orch.py --runner RUN_DIR   (detached async runner)
                             cxu_orch.py --bench TRANSPORT N  (transport benchmark, prints JSON)
"""
import json, os, sys, time, threading, subprocess, signal, uuid, queue as _q

BASE = "/tmp/cxu-scratch-mcp-driver"
LOG = os.environ.get("CXU_LOG", BASE + "/logs/orch.log")
RUNS = BASE + "/runs"
REPO = BASE + "/repo"
WORKER_HOME = os.environ.get("CXU_WORKER_HOME", BASE + "/homes/worker")
TUI_HOME = os.environ.get("CXU_TUI_HOME", "")
CODEX = os.environ.get("CXU_CODEX_BIN", "codex")
SELF = os.path.abspath(__file__)
_loglock = threading.Lock()


def log(kind, **kw):
    rec = {"t": round(time.time(), 3), "pid": os.getpid(), "kind": kind, **kw}
    with _loglock, open(LOG, "a") as f:
        f.write(json.dumps(rec, default=str) + "\n")


# ----------------------------------------------------------------------------------------- runtime
class Cancelled(Exception):
    pass


class Run:
    """One workflow run: journal, live worker process groups, cancellation."""

    def __init__(self, run_dir, spec):
        self.dir, self.spec = run_dir, spec
        os.makedirs(run_dir, exist_ok=True)
        self.cancel = threading.Event()
        self.procs, self.lock = set(), threading.RLock()
        self.usage = {"agents": 0, "done": 0, "error": 0, "input_tokens": 0, "output_tokens": 0}
        self.t0 = time.time()

    def journal(self, ev, **kw):
        with self.lock, open(os.path.join(self.dir, "journal.jsonl"), "a") as f:
            f.write(json.dumps({"t": round(time.time() - self.t0, 2), "ev": ev, **kw}, default=str) + "\n")

    def state(self, status, **kw):
        tmp = os.path.join(self.dir, "state.json.tmp")
        json.dump({"status": status, "pid": os.getpid(), "elapsed_s": round(time.time() - self.t0, 1),
                   "usage": self.usage, **kw}, open(tmp, "w"))
        os.replace(tmp, os.path.join(self.dir, "state.json"))

    def kill_all(self, sig=signal.SIGTERM):
        with self.lock:
            procs = list(self.procs)
        for p in procs:
            try:
                os.killpg(p.pid, sig)
            except ProcessLookupError:
                pass
        return [p.pid for p in procs]


def _worker_env():
    env = dict(os.environ)
    env["CODEX_HOME"] = WORKER_HOME
    return env


def _validate(obj, schema):
    if not schema:
        return True
    if not isinstance(obj, dict):
        return False
    return all(k in obj for k in schema.get("required", []))


def agent(run, name, prompt, schema=None, model=None, effort=None, sandbox="read-only", worktree=False,
          transport=None, retries=1):
    """CC-style agent(): returns parsed JSON (if schema) or text; None on failure (null-safe like CC)."""
    if run.cancel.is_set():
        raise Cancelled()
    cwd = REPO
    if worktree:
        cwd = os.path.join(run.dir, "wt-" + name)
        subprocess.run(["git", "-C", REPO, "worktree", "add", "-q", "--detach", cwd], check=True)
    transport = transport or run.spec.get("transport", "exec")
    with run.lock:
        run.usage["agents"] += 1
    for attempt in range(retries + 1):
        t0 = time.time()
        run.journal("agent_start", name=name, model=model, effort=effort, sandbox=sandbox, cwd=cwd,
                    transport=transport, attempt=attempt)
        try:
            if transport == "appserver":
                text, usage, tid = run.appserver().run_agent(prompt, schema, model, effort, sandbox, cwd, run, name)
            else:
                text, usage, tid = _exec_agent(run, name, prompt, schema, model, effort, sandbox, cwd)
        except Cancelled:
            run.journal("agent_cancelled", name=name)
            raise
        out = text
        ok = text is not None
        if ok and schema:
            try:
                out = json.loads(text)
                ok = _validate(out, schema)
            except ValueError:
                ok = False
        with run.lock:
            run.usage["input_tokens"] += usage.get("input_tokens", 0)
            run.usage["output_tokens"] += usage.get("output_tokens", 0)
        run.journal("agent_end", name=name, ok=ok, secs=round(time.time() - t0, 1), thread=tid, usage=usage,
                    out=out if ok else (text or "")[:500])
        if ok:
            with run.lock:
                run.usage["done"] += 1
            return out
        if run.cancel.is_set():
            raise Cancelled()
    with run.lock:
        run.usage["error"] += 1
    return None


def _exec_agent(run, name, prompt, schema, model, effort, sandbox, cwd):
    args = [CODEX, "exec", "--json", "--skip-git-repo-check", "-s", sandbox, "-C", cwd]
    if model:
        args += ["-m", model]
    if effort:
        args += ["-c", 'model_reasoning_effort="%s"' % effort]
    if schema:
        sp = os.path.join(run.dir, "schema-%s.json" % name)
        json.dump(schema, open(sp, "w"))
        args += ["--output-schema", sp]
    args.append(prompt)
    err = open(os.path.join(run.dir, "%s.stderr" % name), "a")
    p = subprocess.Popen(args, env=_worker_env(), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                         text=True, start_new_session=not os.environ.get("CXU_SAME_PGRP"))
    with run.lock:
        run.procs.add(p)
    run.journal("spawn", name=name, pid=p.pid)
    text, usage, tid = None, {}, None
    try:
        for line in p.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("type") == "thread.started":
                tid = ev.get("thread_id")
                run.journal("thread_started", name=name, thread=tid)
            elif ev.get("type") == "item.completed" and ev.get("item", {}).get("type") == "agent_message":
                text = ev["item"].get("text")
            elif ev.get("type") == "turn.completed":
                usage = ev.get("usage") or {}
        p.wait()
    finally:
        with run.lock:
            run.procs.discard(p)
    if run.cancel.is_set():
        raise Cancelled()
    if p.returncode != 0:
        text = None
    return text, usage, tid


class AppServer:
    """One private `codex app-server` (stdio JSONL) per run; agents are ephemeral threads on it."""

    def __init__(self, run):
        self.p = subprocess.Popen([CODEX, "app-server"], env=_worker_env(), stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=open(os.path.join(run.dir, "appserver.stderr"), "a"),
                                  text=True, start_new_session=True)
        with run.lock:
            run.procs.add(self.p)
        self.wlock, self.next_id = threading.Lock(), 0
        self.pending, self.subs = {}, {}
        threading.Thread(target=self._reader, daemon=True).start()
        self.call("initialize", {"clientInfo": {"name": "cxu-orch", "version": "0.1"},
                                 "capabilities": {"experimentalApi": True}})
        self._send({"method": "initialized", "params": {}})

    def _send(self, obj):
        with self.wlock:
            self.p.stdin.write(json.dumps(obj) + "\n")
            self.p.stdin.flush()

    def _reader(self):
        for line in self.p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if "id" in m and "method" not in m:
                q = self.pending.pop(m["id"], None)
                if q:
                    q.put(m)
            elif "method" in m:
                tid = (m.get("params") or {}).get("threadId")
                q = self.subs.get(tid)
                if q:
                    q.put(m)
                if "id" in m:  # server->client request (approval etc.): decline
                    self._send({"id": m["id"], "result": {"decision": "decline"}})
        for q in list(self.pending.values()) + list(self.subs.values()):
            q.put({"method": "__eof__"})

    def call(self, method, params, timeout=120):
        with self.wlock:
            self.next_id += 1
            i = self.next_id
        q = _q.Queue()
        self.pending[i] = q
        self._send({"id": i, "method": method, "params": params})
        m = q.get(timeout=timeout)
        if "error" in m:
            raise RuntimeError("%s: %s" % (method, m["error"]))
        return m.get("result")

    def run_agent(self, prompt, schema, model, effort, sandbox, cwd, run, name):
        tp = {"cwd": cwd, "sandbox": sandbox, "approvalPolicy": "never", "ephemeral": True}
        if model:
            tp["model"] = model
        tid = self.call("thread/start", tp)["thread"]["id"]
        run.journal("thread_started", name=name, thread=tid)
        q = self.subs.setdefault(tid, _q.Queue())
        params = {"threadId": tid, "input": [{"type": "text", "text": prompt}]}
        if schema:
            params["outputSchema"] = schema
        if effort:
            params["effort"] = effort
        self.call("turn/start", params)
        text, usage = None, {}
        while True:
            if run.cancel.is_set():
                raise Cancelled()
            try:
                m = q.get(timeout=1)
            except _q.Empty:
                continue
            meth, pr = m.get("method"), m.get("params") or {}
            if meth == "item/completed" and pr.get("item", {}).get("type") == "agentMessage":
                text = pr["item"].get("text")
            elif meth == "thread/tokenUsage/updated":
                last = (pr.get("tokenUsage") or {}).get("last") or {}
                usage = {"input_tokens": last.get("inputTokens", 0), "output_tokens": last.get("outputTokens", 0)}
            elif meth == "turn/completed":
                st = (pr.get("turn") or {}).get("status")
                return (text if st == "completed" else None), usage, tid
            elif meth == "__eof__":
                return None, usage, tid


def _run_appserver(self):
    with self.lock:
        if not hasattr(self, "_as"):
            self._as = AppServer(self)
    return self._as


Run.appserver = _run_appserver


def parallel(run, specs, limit=10):
    """Barrier: run agent() specs concurrently; results in order; failures -> None."""
    out = [None] * len(specs)
    sem = threading.Semaphore(limit)
    errs = []

    def one(i, s):
        with sem:
            try:
                out[i] = agent(run, **s)
            except Cancelled:
                errs.append("cancelled")
            except Exception as e:  # noqa
                run.journal("agent_exception", name=s.get("name"), err=repr(e))
    ts = [threading.Thread(target=one, args=(i, s), daemon=True) for i, s in enumerate(specs)]
    for t in ts:
        t.start()
    for t in ts:
        while t.is_alive():
            t.join(0.5)
    if run.cancel.is_set():
        raise Cancelled()
    return out


# --------------------------------------------------------------------------------------- workflows
SOL, LUNA = "global.openai.gpt-6.1-sol", "global.openai.gpt-6-luna"
FINDINGS = {"type": "object", "additionalProperties": False, "required": ["findings"],
            "properties": {"findings": {"type": "array", "items": {"type": "string"}}}}
VERDICT = {"type": "object", "additionalProperties": False, "required": ["ok", "notes"],
           "properties": {"ok": {"type": "boolean"}, "notes": {"type": "string"}}}
PAD = {"type": "object", "additionalProperties": False, "required": ["done", "marker"],
       "properties": {"done": {"type": "boolean"}, "marker": {"type": "string"}}}


def _pad_prefix(secs):
    return ("First run exactly this shell command and wait for it to finish (it takes %d seconds; if your shell "
            "tool returns before it exits, keep polling until it exits): sleep %d ; echo PADDED . Then: " % (secs, secs)
            if secs else "")


def wf_pad(run, a):
    n, secs = int(a.get("n", 2)), int(a.get("secs", 30))
    specs = [dict(name="pad%d" % i, prompt=_pad_prefix(secs) + 'Reply with done=true, marker="P%d".' % i,
                  schema=PAD, model=SOL, effort="low") for i in range(n)]
    return {"agents": parallel(run, specs)}


def wf_review(run, a):
    pad = int(a.get("pad_sec", 0))
    aspects = [("bugs", SOL, "low"), ("tests", LUNA, "medium"), ("api", SOL, "medium")]
    run.state("running", phase="research")
    res = parallel(run, [dict(name="research-" + asp, model=m, effort=e, schema=FINDINGS,
                              prompt=_pad_prefix(pad) + "Read inventory.py and test_inventory.py in the current "
                              "directory. List at most 3 concise findings about %s. Do not modify files." % asp)
                         for asp, m, e in aspects])
    found = [f for r in res if r for f in r["findings"]]
    run.state("running", phase="plan")
    plan = agent(run, "plan", model=SOL, effort="medium", schema=FINDINGS,
                 prompt="Turn these review findings into at most 4 ordered fix steps (strings):\n" + json.dumps(found))
    steps = plan["findings"] if plan else []
    run.state("running", phase="critique")
    crit = parallel(run, [dict(name="critic-%d" % i, model=m, effort="low", schema=VERDICT,
                               prompt="Critique this fix plan for inventory.py (read the file). ok=true if it is "
                               "sound. Plan: " + json.dumps(steps)) for i, m in enumerate([SOL, LUNA])])
    run.state("running", phase="verify")
    ver = agent(run, "verify", model=SOL, effort="low", schema=VERDICT,
                prompt="Check whether this plan addresses the remove() negative-stock issue in inventory.py. "
                "Plan: " + json.dumps(steps) + " Critiques: " + json.dumps(crit))
    return {"findings": found, "plan": steps, "critiques": crit, "verify": ver}


def wf_bench(run, a):
    n = int(a.get("n", 10))
    specs = [dict(name="b%d" % i, model=a.get("model", SOL), effort=a.get("effort", "low"), schema=PAD,
                  prompt=_pad_prefix(int(a.get("secs", 0))) + 'Do not use tools. Reply done=true, marker="B%d".' % i)
             for i in range(n)]
    return {"agents": parallel(run, specs, limit=n)}


WORKFLOWS = {"pad": wf_pad, "review": wf_review, "bench": wf_bench}


def execute(run):
    """Run the workflow named in run.spec; returns result dict (never raises)."""
    run.state("running")
    run.journal("run_start", spec=run.spec)
    try:
        res = WORKFLOWS[run.spec["workflow"]](run, run.spec.get("args", {}))
        status = "completed"
    except Cancelled:
        res, status = None, "cancelled"
    except Exception as e:  # noqa
        res, status = {"error": repr(e)}, "failed"
    if hasattr(run, "_as"):
        run.kill_all()
    out = {"run_id": os.path.basename(run.dir), "status": status, "duration_ms": int((time.time() - run.t0) * 1000),
           "usage": run.usage, "result": res}
    json.dump(out, open(os.path.join(run.dir, "result.json"), "w"))
    run.state(status)
    run.journal("run_end", status=status)
    return out


# ------------------------------------------------------------------------------------ notification
def notification_text(out):
    """Mimic CC's <task-notification> (01 §2.8)."""
    u = out["usage"]
    res = json.dumps(out["result"])
    if len(res) > 8000:
        res = res[:8000] + "...[truncated]"
    esc = res.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return ("[SYSTEM NOTIFICATION - NOT USER INPUT] <task-notification><task-id>%s</task-id><status>%s</status>"
            "<summary>Workflow %s %s</summary><output-file>%s/result.json</output-file><result>%s</result>"
            "<usage>agent_count=%d agents_done=%d agents_error=%d input_tokens=%d output_tokens=%d duration_ms=%d"
            "</usage></task-notification> Briefly tell the user the workflow outcome." % (
                out["run_id"], out["status"], out["run_id"], out["status"], os.path.join(RUNS, out["run_id"]), esc,
                u["agents"], u["done"], u["error"], u["input_tokens"], u["output_tokens"], out["duration_ms"]))


def _tui_env():
    env = dict(os.environ)
    env["CODEX_HOME"] = TUI_HOME
    return env


def notify(spec, out):
    mode, tid = spec.get("notify", "none"), spec.get("thread_id")
    t0 = time.time()
    if mode == "none" or not tid:
        return {"mode": mode, "skipped": True}
    text = notification_text(out)
    if mode == "auto":
        # Idle thread -> socket turn/start (immediate). Busy -> durable queue (runs after the active turn).
        st = thread_status(tid)
        mode = "socket" if st == "idle" else "queue"
    if mode == "queue":
        p = subprocess.run([CODEX, "queue", "--thread", tid, "--message", text], env=_tui_env(),
                           capture_output=True, text=True, timeout=60)
        r = {"mode": "queue", "rc": p.returncode, "stdout": p.stdout.strip()[-300:], "stderr": p.stderr.strip()[-300:]}
    else:
        sys.path.insert(0, BASE + "/scripts")
        from wsrpc import WsRpc
        c = WsRpc(unix_path=TUI_HOME + "/app-server-control/app-server-control.sock", name="cxu-orch-notify")
        params = {"threadId": tid, "input": [{"type": "text", "text": text}]}
        if spec.get("tool_output"):
            params = {"threadId": tid, "input": [], "toolOutput": {"name": "cxu_workflow_result", "output": text}}
        r = {"mode": "socket", "resp": json.dumps(c.call("turn/start", params))[:300]}
    r["notify_secs"] = round(time.time() - t0, 2)
    return r


def thread_status(tid):
    sys.path.insert(0, BASE + "/scripts")
    from wsrpc import WsRpc
    try:
        c = WsRpc(unix_path=TUI_HOME + "/app-server-control/app-server-control.sock", name="cxu-orch-status")
    except OSError:
        return None  # no daemon socket (e.g. TUI --no-daemon): caller falls back to the durable queue
    r = c.call("thread/read", {"threadId": tid})
    st = ((r or {}).get("thread") or {}).get("status") or {}
    return st.get("type") if isinstance(st, dict) else st


# ------------------------------------------------------------------------------------- async runner
def runner_main(run_dir):
    spec = json.load(open(os.path.join(run_dir, "spec.json")))
    run = Run(run_dir, spec)

    def on_term(sig, frm):
        run.cancel.set()
        run.journal("runner_sigterm", killed=run.kill_all())
    signal.signal(signal.SIGTERM, on_term)
    out = execute(run)
    r = notify(spec, out)
    run.journal("notified", **r)
    log("runner_notified", run=run_dir, **r)


# ---------------------------------------------------------------------------------------- MCP server
TOOLS = [
    {"name": "whoami", "description": "Debug: return the MCP request _meta and server environment keys.",
     "inputSchema": {"type": "object", "properties": {"note": {"type": "string"}}}},
    {"name": "workflow_run", "description": "Run a named multi-agent workflow and BLOCK until it finishes. "
     "Workflows: review (args.pad_sec), pad (args.n, args.secs), bench (args.n).",
     "inputSchema": {"type": "object", "required": ["workflow"], "properties": {
         "workflow": {"type": "string"}, "args": {"type": "object"},
         "transport": {"type": "string", "enum": ["exec", "appserver"]}}}},
    {"name": "workflow_start", "description": "Start a named workflow in the BACKGROUND and return a run_id "
     "immediately. When it finishes, a <task-notification> is delivered into this thread automatically; do not poll.",
     "inputSchema": {"type": "object", "required": ["workflow"], "properties": {
         "workflow": {"type": "string"}, "args": {"type": "object"},
         "transport": {"type": "string", "enum": ["exec", "appserver"]},
         "notify": {"type": "string", "enum": ["queue", "socket", "auto", "none"]},
         "tool_output": {"type": "boolean"},
         "thread_id": {"type": "string", "description": "Override; default is the calling thread."}}}},
    {"name": "workflow_status", "description": "Status of a background run.",
     "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "workflow_result", "description": "Result of a finished background run.",
     "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
    {"name": "workflow_cancel", "description": "Cancel a background run.",
     "inputSchema": {"type": "object", "required": ["run_id"], "properties": {"run_id": {"type": "string"}}}},
]

_out_lock = threading.Lock()
_inflight = {}  # request id -> Run (blocking calls)


def send(o):
    o["jsonrpc"] = "2.0"
    with _out_lock:
        sys.stdout.write(json.dumps(o) + "\n")
        sys.stdout.flush()


def text_result(mid, obj, is_error=False):
    send({"id": mid, "result": {"content": [{"type": "text", "text": json.dumps(obj)}], "isError": is_error}})


def handle_call(mid, params):
    name, a = params.get("name"), params.get("arguments") or {}
    meta = params.get("_meta") or {}
    try:
        if name == "whoami":
            text_result(mid, {"meta": meta, "env_keys": sorted(os.environ), "pid": os.getpid(),
                              "pgid": os.getpgid(0), "sid": os.getsid(0), "ppid": os.getppid(), "note": a.get("note")})
        elif name == "workflow_run":
            rid = "blk-" + uuid.uuid4().hex[:8]
            spec = {"workflow": a["workflow"], "args": a.get("args", {}), "transport": a.get("transport", "exec"),
                    "thread_id": meta.get("threadId")}
            run = Run(os.path.join(RUNS, rid), spec)
            _inflight[mid] = run
            out = execute(run)
            _inflight.pop(mid, None)
            if out["status"] == "cancelled":
                log("blocking_cancelled_no_reply", id=mid, run=rid)
                return  # client already gave up on this request
            text_result(mid, out)
        elif name == "workflow_start":
            rid = "bg-" + uuid.uuid4().hex[:8]
            rd = os.path.join(RUNS, rid)
            os.makedirs(rd)
            spec = {"workflow": a["workflow"], "args": a.get("args", {}), "transport": a.get("transport", "exec"),
                    "notify": a.get("notify", "auto"), "tool_output": a.get("tool_output", False),
                    "thread_id": a.get("thread_id") or meta.get("threadId"), "started": time.time()}
            json.dump(spec, open(os.path.join(rd, "spec.json"), "w"))
            # Detached runner: own session so it outlives this MCP server (TUI exit / thread unload).
            p = subprocess.Popen([sys.executable, "-I", SELF, "--runner", rd], stdin=subprocess.DEVNULL,
                                 stdout=open(rd + "/runner.log", "a"), stderr=subprocess.STDOUT,
                                 start_new_session=not os.environ.get("CXU_SAME_PGRP"))
            json.dump({"status": "starting", "pid": p.pid}, open(rd + "/state.json", "w"))
            text_result(mid, {"run_id": rid, "status": "started", "notify": spec["notify"],
                              "thread_id": spec["thread_id"], "runner_pid": p.pid,
                              "message": "Running in background; a <task-notification> will arrive. Do not poll."})
        elif name in ("workflow_status", "workflow_result"):
            rd = os.path.join(RUNS, a["run_id"])
            f = "state.json" if name == "workflow_status" else "result.json"
            text_result(mid, json.load(open(os.path.join(rd, f))) if os.path.exists(os.path.join(rd, f))
                        else {"status": "not-finished"})
        elif name == "workflow_cancel":
            st = json.load(open(os.path.join(RUNS, a["run_id"], "state.json")))
            os.kill(st["pid"], signal.SIGTERM)
            text_result(mid, {"cancelled": a["run_id"]})
        else:
            text_result(mid, {"error": "unknown tool " + str(name)}, True)
    except Exception as e:  # noqa
        log("call_error", id=mid, err=repr(e))
        text_result(mid, {"error": repr(e)}, True)


def server_main():
    log("server_start", argv=sys.argv, pgid=os.getpgid(0), sid=os.getsid(0), ppid=os.getppid(),
        env_keys=sorted(os.environ))

    def on_term(sig, frm):
        log("server_signal", sig=sig, inflight=list(_inflight))
        if not os.environ.get("CXU_IGNORE_CANCEL"):
            for run in list(_inflight.values()):
                run.cancel.set()
                run.kill_all()
        sys.exit(0)
    signal.signal(signal.SIGTERM, on_term)
    for line in sys.stdin:
        if not line.strip():
            continue
        msg = json.loads(line)
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        log("recv", method=method, id=mid, meta=params.get("_meta"), name=params.get("name"),
            args=params.get("arguments"), params=params if method and method.startswith("notifications/") else None)
        if method == "initialize":
            send({"id": mid, "result": {"protocolVersion": params.get("protocolVersion", "2025-06-18"),
                                        "capabilities": {"tools": {}},
                                        "serverInfo": {"name": "cxu-orch", "version": "0.1"}}})
        elif method == "tools/list":
            send({"id": mid, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            threading.Thread(target=handle_call, args=(mid, params), daemon=True).start()
        elif method == "notifications/cancelled":
            rid = params.get("requestId")
            run = _inflight.get(rid)
            killed = []
            if run and not os.environ.get("CXU_IGNORE_CANCEL"):
                run.cancel.set()
                killed = run.kill_all()
            log("cancel_handled", requestId=rid, found=bool(run), killed=killed)
        elif mid is not None:
            send({"id": mid, "result": {}})
    log("server_stdin_eof", inflight=list(_inflight))
    if not os.environ.get("CXU_IGNORE_CANCEL"):
        for run in list(_inflight.values()):
            run.cancel.set()
            run.kill_all()


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--runner":
        runner_main(sys.argv[2])
    elif len(sys.argv) > 3 and sys.argv[1] == "--bench":
        rd = os.path.join(RUNS, "bench-%s-%s" % (sys.argv[2], uuid.uuid4().hex[:6]))
        args = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
        args["n"] = int(sys.argv[3])
        print(json.dumps(execute(Run(rd, {"workflow": "bench", "args": args, "transport": sys.argv[2]}))))
    else:
        server_main()
