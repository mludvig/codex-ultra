"""Minimal JSON-RPC (JSONL over stdio) client for `codex app-server`. Scratch experiment helper."""
import json, subprocess, threading, queue, time, sys, os, itertools

class RPC:
    def __init__(self, argv, env=None, log=None, name="c"):
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=open(log + ".stderr", "w") if log else subprocess.DEVNULL,
                                  text=True, bufsize=1, env=env)
        self.ids = itertools.count(1)
        self.pending = {}
        self.notes = queue.Queue()
        self.handlers = {}          # server-request method -> fn(params) -> result
        self.log = open(log, "w") if log else None
        self.name = name
        self.t0 = time.time()
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def _w(self, obj):
        line = json.dumps(obj)
        if self.log: self.log.write(f"{time.time()-self.t0:7.2f} >> {line}\n"); self.log.flush()
        with self.lock:
            self.p.stdin.write(line + "\n"); self.p.stdin.flush()

    def _reader(self):
        for line in self.p.stdout:
            line = line.strip()
            if not line: continue
            if self.log: self.log.write(f"{time.time()-self.t0:7.2f} << {line}\n"); self.log.flush()
            msg = json.loads(line)
            if "id" in msg and "method" in msg:      # server -> client request
                fn = self.handlers.get(msg["method"])
                if fn is None:
                    self._w({"id": msg["id"], "error": {"code": -32601, "message": "unhandled by test client"}})
                else:
                    try:
                        self._w({"id": msg["id"], "result": fn(msg["params"])})
                    except Exception as e:
                        self._w({"id": msg["id"], "error": {"code": -32000, "message": str(e)}})
                self.notes.put({"method": "__server_request__", "params": msg})
            elif "id" in msg:
                q = self.pending.pop(msg["id"], None)
                if q: q.put(msg)
            else:
                self.notes.put(msg)
        self.notes.put({"method": "__eof__"})

    def req(self, method, params, timeout=120):
        i = next(self.ids)
        q = queue.Queue(); self.pending[i] = q
        self._w({"id": i, "method": method, "params": params})
        r = q.get(timeout=timeout)
        if "error" in r: raise RuntimeError(f"{method}: {r['error']}")
        return r["result"]

    def req_async(self, method, params):
        i = next(self.ids)
        q = queue.Queue(); self.pending[i] = q
        self._w({"id": i, "method": method, "params": params})
        return q

    def notify(self, method, params=None):
        o = {"method": method}
        if params is not None: o["params"] = params
        self._w(o)

    def init(self, name="cxu-test", experimental=True):
        r = self.req("initialize", {"clientInfo": {"name": name, "version": "0.0.1"},
                                    "capabilities": {"experimentalApi": experimental}})
        self.notify("initialized")
        return r

    def wait_for(self, pred, timeout=240, collect=None):
        end = time.time() + timeout
        while True:
            m = self.notes.get(timeout=max(0.1, end - time.time()))
            if collect is not None: collect.append(m)
            if pred(m): return m

    def close(self):
        try: self.p.stdin.close()
        except Exception: pass
        try: self.p.wait(timeout=10)
        except Exception: self.p.kill()

def turn_done(thread_id):
    return lambda m: m.get("method") == "turn/completed" and m["params"].get("threadId") == thread_id

def agent_texts(msgs, thread_id=None):
    out = []
    for m in msgs:
        if m.get("method") == "item/completed":
            it = m["params"]["item"]
            if it.get("type") == "agentMessage" and (thread_id is None or m["params"].get("threadId") == thread_id):
                out.append(it.get("text"))
    return out
