#!/usr/bin/env python3
"""Minimal stdio JSON-RPC client for a scratch `codex app-server` (verifier's own; scratch homes only).

Spawns `BIN app-server` (stdio transport) with CODEX_HOME=<scratch>, logs every message with a
relative timestamp to LOG, auto-answers server requests via a policy callable.
"""
import itertools, json, os, queue, subprocess, threading, time


class AS:
    def __init__(self, binpath, home, cwd, log, trace=None, approve="decline", extra_env=None):
        env = dict(os.environ)
        env["CODEX_HOME"] = home
        if trace:
            env["CODEX_ROLLOUT_TRACE_ROOT"] = trace
        if extra_env:
            env.update(extra_env)
        self.t0 = time.time()
        self.log = open(log, "w")
        self.p = subprocess.Popen([binpath, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=open(log + ".stderr", "w"), cwd=cwd, env=env, start_new_session=True)
        self.ids = itertools.count(1)
        self.pending = {}
        self.notes = queue.Queue()
        self.server_requests = []
        self.approve = approve
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def ts(self):
        return round(time.time() - self.t0, 3)

    def _w(self, obj):
        with self.lock:
            self.log.write(json.dumps({"t": self.ts(), "dir": "out", "msg": obj}) + "\n"); self.log.flush()
            self.p.stdin.write((json.dumps(obj) + "\n").encode()); self.p.stdin.flush()

    def _reader(self):
        for line in self.p.stdout:
            try:
                msg = json.loads(line)
            except Exception:
                continue
            t = self.ts()
            with self.lock:
                self.log.write(json.dumps({"t": t, "dir": "in", "msg": msg}) + "\n"); self.log.flush()
            if "method" in msg and "id" in msg:  # server -> client request
                self.server_requests.append((t, msg))
                dec = self.approve(msg) if callable(self.approve) else {"decision": self.approve}
                self._w({"id": msg["id"], "result": dec})
                self.notes.put({"method": "__server_request__", "t": t, "params": msg})
            elif "id" in msg:
                q = self.pending.pop(msg["id"], None)
                if q:
                    q.put(msg)
            else:
                msg["t"] = t
                self.notes.put(msg)
        self.notes.put({"method": "__eof__", "t": self.ts(), "params": {}})

    def req(self, method, params, timeout=120):
        i = next(self.ids); q = queue.Queue(); self.pending[i] = q
        self._w({"id": i, "method": method, "params": params})
        r = q.get(timeout=timeout)
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r["result"]

    def notify(self, method, params=None):
        o = {"method": method}
        if params is not None:
            o["params"] = params
        self._w(o)

    def init(self):
        r = self.req("initialize", {"clientInfo": {"name": "cxu-verify", "version": "0.0.1"},
                                    "capabilities": {"experimentalApi": True}})
        self.notify("initialized")
        return r

    def until(self, pred, timeout):
        end = time.time() + timeout
        seen = []
        while True:
            left = end - time.time()
            if left <= 0:
                return None, seen
            try:
                m = self.notes.get(timeout=left)
            except queue.Empty:
                return None, seen
            seen.append(m)
            if pred(m):
                return m, seen

    def close(self):
        try:
            os.killpg(self.p.pid, 15)
        except Exception:
            pass
        try:
            self.p.wait(timeout=10)
        except Exception:
            try:
                os.killpg(self.p.pid, 9)
            except Exception:
                pass
