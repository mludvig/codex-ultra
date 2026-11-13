"""Loopback mock of the OpenAI Responses API (SSE) that plays the model from a script.

The script is a function (request_json, raw_body_text) -> (role_label, reply), where reply is
msg(text), custom(js) for an exec cell, func(name, args) for a direct function call, or
http_error(status, body).
Every request is logged to LOGDIR/req-NNN-<role>.json. Used by surface_check.py: it tests Codex
mechanics (tools, hooks, rollouts, sandbox) and says nothing about model behaviour.
"""
import itertools
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def msg(text):
    return [{'type': 'message', 'role': 'assistant', 'content': [{'type': 'output_text', 'text': text}]}]


def custom(js, name='exec'):
    return [{'type': 'custom_tool_call', 'name': name, 'input': js}]


def func(name, args):
    return [{'type': 'function_call', 'name': name, 'arguments': json.dumps(args)}]


def http_error(status, body):
    """An HTTP error reply instead of a stream (e.g. a 401 for the auth-path probes)."""
    return {'http_status': status, 'body': body}


def tool_outputs(req):
    """Number of tool outputs already in the request input (how far the turn has progressed)."""
    return sum(1 for it in req.get('input') or []
               if isinstance(it, dict) and it.get('type') in ('custom_tool_call_output', 'function_call_output'))


class MockModel:
    def __init__(self, logdir, script):
        self.logdir, self.script = logdir, script
        os.makedirs(logdir, exist_ok=True)
        self.n = itertools.count()
        self.lock = threading.Lock()
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                mock._serve(self)

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.httpd.server_address[1]

    def start(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.httpd.shutdown()

    def _serve(self, h):
        n = next(self.n)
        body = h.rfile.read(int(h.headers.get('Content-Length') or 0))
        raw = body.decode('utf-8', 'replace')
        try:
            req = json.loads(body)
        except ValueError:
            req = {}
        try:
            role, items = self.script(req, raw)
        except Exception as e:  # a script bug must not hang the turn
            role, items = 'script-error', msg(f'MOCK-SCRIPT-ERROR {e!r}')
        if isinstance(items, dict):  # http_error()
            self._log(n, h, role, req)
            out = json.dumps(items['body']).encode()
            h.send_response(items['http_status'])
            h.send_header('Content-Type', 'application/json')
            h.send_header('Content-Length', str(len(out)))
            h.end_headers()
            h.wfile.write(out)
            return
        rid = f'r{n}'
        events = [{'type': 'response.created', 'response': {'id': rid}}]
        for i, it in enumerate(items):
            it = dict(it)
            if it['type'] == 'message':
                it['id'] = f'm{rid}_{i}'
            else:
                it['call_id'] = f'c{rid}_{i}'
            events.append({'type': 'response.output_item.done', 'item': it})
        events.append({'type': 'response.completed', 'response': {'id': rid, 'usage': {
            'input_tokens': 10, 'input_tokens_details': None, 'output_tokens': 5,
            'output_tokens_details': None, 'total_tokens': 15}}})
        self._log(n, h, role, req)
        out = ''.join(f'event: {e["type"]}\ndata: {json.dumps(e)}\n\n' for e in events).encode()
        h.send_response(200)
        h.send_header('Content-Type', 'text/event-stream')
        h.send_header('Content-Length', str(len(out)))
        h.end_headers()
        h.wfile.write(out)

    def _log(self, n, h, role, req):
        tools = [t.get('name') or t.get('type') for t in req.get('tools') or [] if isinstance(t, dict)]
        with self.lock, open(os.path.join(self.logdir, f'req-{n:03d}-{role}.json'), 'w') as f:
            json.dump({'path': h.path, 'role': role, 'tools': tools, 'req': req}, f)
