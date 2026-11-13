"""Stdio JSON-RPC driver for `codex app-server` in a scratch CODEX_HOME (live smoke tests, M1/M2/M6).

The stdio app-server is a child process of the test, not the managed daemon, so it never touches a
daemon socket. Server-initiated requests (approvals, elicitations) are declined, so a test cannot
hang on one. Every message is logged to LOGDIR/rpc.jsonl with a monotonic timestamp.
"""
import json
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'tools'))
import scratch  # noqa: E402


class AppServer:
    def __init__(self, binary, home, cwd, logdir, env=None):
        home = scratch.assert_scratch_home(home)
        os.makedirs(logdir, exist_ok=True)
        self.log = open(os.path.join(logdir, 'rpc.jsonl'), 'w')
        self.p = subprocess.Popen(
            [binary, '-c', 'suppress_unstable_features_warning=true', 'app-server'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(os.path.join(logdir, 'stderr.txt'), 'w'),
            text=True, cwd=cwd, env=dict(os.environ, CODEX_HOME=home, **(env or {})))
        self.cv = threading.Condition()
        self.wlock = threading.Lock()
        self.responses, self.notes, self.next_id, self.closed = {}, [], 0, False
        threading.Thread(target=self._read, daemon=True).start()
        self.rpc('initialize', {'clientInfo': {'name': 'cxu-test', 'version': '0'},
                                'capabilities': {'experimentalApi': True}})
        self._send({'method': 'initialized'})

    def _send(self, obj):
        with self.wlock:
            self.log.write(json.dumps({'t': time.monotonic(), 'out': obj}) + '\n')
            self.p.stdin.write(json.dumps(obj) + '\n')
            self.p.stdin.flush()

    def _read(self):
        for line in self.p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            with self.wlock:
                self.log.write(json.dumps({'t': time.monotonic(), 'in': m}) + '\n')
                self.log.flush()
            if 'id' in m and 'method' in m:  # server request: decline
                self._send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined by cxu test driver'}})
                continue
            with self.cv:
                if 'id' in m:
                    self.responses[m['id']] = m
                else:
                    self.notes.append(m)
                self.cv.notify_all()
        with self.cv:
            self.closed = True
            self.cv.notify_all()

    def rpc(self, method, params, timeout=60):
        """Send a request; return its result. Raises on an error response, timeout or exit."""
        with self.cv:
            self.next_id += 1
            rid = self.next_id
        self._send({'id': rid, 'method': method, 'params': params})
        end = time.monotonic() + timeout
        with self.cv:
            while rid not in self.responses:
                left = end - time.monotonic()
                if left <= 0 or self.closed:
                    raise TimeoutError(f'{method}: no response ({"exited" if self.closed else "timeout"})')
                self.cv.wait(left)
            m = self.responses.pop(rid)
        if 'error' in m:
            raise RuntimeError(f'{method}: {m["error"]}')
        return m['result']

    def wait_note(self, method, pred=lambda params: True, timeout=120, start=0):
        """First notification at index >= start with this method whose params satisfy pred."""
        end = time.monotonic() + timeout
        with self.cv:
            i = start
            while True:
                while i < len(self.notes):
                    n = self.notes[i]
                    i += 1
                    if n.get('method') == method and pred(n.get('params') or {}):
                        return n['params']
                left = end - time.monotonic()
                if left <= 0 or self.closed:
                    raise TimeoutError(f'{method}: not seen ({"exited" if self.closed else "timeout"})')
                self.cv.wait(left)

    def mark(self):
        """Index to pass as wait_note(start=...) so only later notifications match."""
        with self.cv:
            return len(self.notes)

    def thread_start(self, cwd, config=None):
        return self.rpc('thread/start', {'cwd': cwd, 'config': config or {}})['thread']['id']

    def turn_start(self, thread_id, text):
        return self.rpc('turn/start', {'threadId': thread_id, 'input': [{'type': 'text', 'text': text}]})['turn']['id']

    def turn_steer(self, thread_id, turn_id, text):
        return self.rpc('turn/steer', {'threadId': thread_id, 'expectedTurnId': turn_id,
                                       'input': [{'type': 'text', 'text': text}]})

    def turn_interrupt(self, thread_id, turn_id):
        return self.rpc('turn/interrupt', {'threadId': thread_id, 'turnId': turn_id})

    def wait_turn(self, thread_id, turn_id, timeout=300, start=0):
        """Wait for turn/completed of this turn (events are filtered by threadId); return the turn."""
        return self.wait_note('turn/completed', lambda p: p.get('threadId') == thread_id
                              and (p.get('turn') or {}).get('id') == turn_id, timeout, start)['turn']

    def agent_messages(self, thread_id, start=0):
        with self.cv:
            return [n['params']['item'].get('text', '') for n in self.notes[start:]
                    if n.get('method') == 'item/completed' and n['params'].get('threadId') == thread_id
                    and n['params'].get('item', {}).get('type') == 'agentMessage']

    def close(self):
        try:
            self.p.stdin.close()
        except OSError:
            pass
        self.p.terminate()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self.log.close()
        return self.p.returncode
