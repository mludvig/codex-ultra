"""Minimal stdio JSONL JSON-RPC client for `codex app-server --listen stdio://` (verification scratch)."""
import json, os, subprocess, threading, time, queue

CODEX_HOME = "/tmp/cxu-scratch-verify05/codexhome"


class Rpc:
    def __init__(self, experimental=True, cwd="/tmp/cxu-scratch-verify05/repo", on_request=None, log=None):
        env = dict(os.environ, CODEX_HOME=CODEX_HOME)
        self.p = subprocess.Popen(["codex", "app-server", "--listen", "stdio://"], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, cwd=cwd,
                                  text=True, bufsize=1)
        self.next_id = 100
        self.pending = {}
        self.notes = queue.Queue()
        self.all_notes = []
        self.on_request = on_request
        self.log = log or (lambda s: None)
        self.lock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()
        r = self.call("initialize", {"clientInfo": {"name": "cxu-verify05", "version": "0.0.1"},
                                     "capabilities": {"experimentalApi": experimental}})
        self.init = r
        self.notify("initialized", {})

    def _reader(self):
        for line in self.p.stdout:
            line = line.strip()
            if not line:
                continue
            msg = json.loads(line)
            if "method" in msg and "id" in msg:  # server request
                self.log("<<REQ " + json.dumps(msg)[:600])
                result = self.on_request(msg) if self.on_request else {"decision": "decline"}
                self._send({"id": msg["id"], "result": result})
            elif "method" in msg:
                self.all_notes.append(msg)
                self.notes.put(msg)
            else:
                ev = self.pending.get(msg.get("id"))
                if ev:
                    ev[1] = msg
                    ev[0].set()

    def _send(self, obj):
        with self.lock:
            self.p.stdin.write(json.dumps(obj) + "\n")
            self.p.stdin.flush()

    def notify(self, method, params):
        self._send({"method": method, "params": params})

    def call(self, method, params, timeout=120):
        self.next_id += 1
        i = self.next_id
        ev = [threading.Event(), None]
        self.pending[i] = ev
        self._send({"id": i, "method": method, "params": params})
        if not ev[0].wait(timeout):
            raise TimeoutError(method)
        msg = ev[1]
        if "error" in msg:
            return {"__error__": msg["error"]}
        return msg["result"]

    def wait_note(self, pred, timeout=300):
        end = time.time() + timeout
        while time.time() < end:
            try:
                n = self.notes.get(timeout=max(0.1, end - time.time()))
            except queue.Empty:
                break
            if pred(n):
                return n
        raise TimeoutError("note")

    def wait_turn_completed(self, thread_id, timeout=300):
        return self.wait_note(lambda n: n["method"] == "turn/completed" and n["params"].get("threadId") == thread_id,
                              timeout)

    def close(self):
        try:
            self.p.stdin.close()
            self.p.wait(10)
        except Exception:
            self.p.kill()
