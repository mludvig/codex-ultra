# Loopback mock of the Responses API (SSE). Logs every request body and answers from a fixed script:
#   root (input contains ROOT-PROBE): 0 tool outputs -> one exec cell (ROOT_JS); otherwise a final message.
#   child (contains CHILD-TASK-7, not ROOT-PROBE): 0 outputs -> exec cell (CHILD_JS); 1 -> direct
#     exec_command function call; >=2 -> final message.
#   anything else (title, guardian, ...) -> a short final message.
# usage: python3 -I mock.py PORT LOGDIR
import sys, json, os, threading, itertools
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
PORT, LOG = int(sys.argv[1]), sys.argv[2]
os.makedirs(LOG, exist_ok=True)
N = itertools.count()
lock = threading.Lock()

ROOT_JS = r'''
const out = {};
out.globals = { performance: typeof performance, Temporal: typeof Temporal, setTimeout: typeof setTimeout };
const t0 = Date.now();
await new Promise(r => setTimeout(r, 200));
out.sleep200_dateDelta = Date.now() - t0;
const e1 = await tools.exec_command({ cmd: "echo ROOT-NESTED-OUT-314", login: false });
out.rootNested = String(e1.output || JSON.stringify(e1)).slice(0, 200);
out.thread = String((await tools.exec_command({ cmd: "echo tid=$CODEX_THREAD_ID", login: false })).output).trim();
const sp = await tools.collaboration__spawn_agent({ task_name: "probe_child_a1b2c3_1", message: "CHILD-TASK-7: run the probe and reply CHILD-DONE", fork_turns: "none" });
out.spawn = JSON.stringify(sp).slice(0, 300);
let st = null;
for (let i = 0; i < 120; i++) {
  const la = await tools.collaboration__list_agents({});
  st = JSON.stringify(la);
  if (/probe_child/.test(st) && /completed|errored|interrupted|shutdown/.test(st)) break;
  await new Promise(r => setTimeout(r, 500));
}
out.listAgents = String(st).slice(0, 600);
try {
  const esc = await tools.exec_command({ cmd: "echo ROOT-ESC-OUT", login: false, sandbox_permissions: "require_escalated", justification: "root-probe-justification" });
  out.rootEsc = JSON.stringify(esc).slice(0, 300);
} catch (e) { out.rootEsc = 'threw: ' + String(e).slice(0, 300); }
text(JSON.stringify(out));
'''

CHILD_JS = r'''
const o = {};
const a = await tools.exec_command({ cmd: "echo CELL-NESTED-OUT-551; touch /tmp/cxu-scratch-plancritic/w/child-tmp-ok && echo TMP-WRITE-OK; touch /dev/shm/cxu-plancritic-probe 2>&1 && echo SHM-WRITE-OK || echo SHM-WRITE-DENIED; mkdir -p /tmp/cxu-plancritic-0700 && chmod 700 /tmp/cxu-plancritic-0700 && touch /tmp/cxu-plancritic-0700/f && echo TMP0700-OK", login: false });
o.nested = String(a.output || JSON.stringify(a)).slice(0, 400);
try {
  const esc = await tools.exec_command({ cmd: "echo CHILD-ESC-OUT", login: false, sandbox_permissions: "require_escalated", justification: "child-probe-justification" });
  o.esc = JSON.stringify(esc).slice(0, 300);
} catch (e) { o.esc = 'threw: ' + String(e).slice(0, 300); }
o.globals = { performance: typeof performance };
text(JSON.stringify(o));
'''


def count_outputs(items):
    return sum(1 for it in items if isinstance(it, dict) and it.get('type') in ('custom_tool_call_output', 'function_call_output'))


def sse(events):
    s = ''
    for ev in events:
        s += 'event: ' + ev['type'] + '\n' + 'data: ' + json.dumps(ev) + '\n\n'
    return s.encode()


def completed(rid):
    return {'type': 'response.completed', 'response': {'id': rid, 'usage': {'input_tokens': 10, 'input_tokens_details': None,
            'output_tokens': 5, 'output_tokens_details': None, 'total_tokens': 15}}}


def msg(rid, text):
    return [{'type': 'response.created', 'response': {'id': rid}},
            {'type': 'response.output_item.done', 'item': {'type': 'message', 'role': 'assistant', 'id': 'm' + rid,
             'content': [{'type': 'output_text', 'text': text}]}}, completed(rid)]


def custom(rid, js):
    return [{'type': 'response.created', 'response': {'id': rid}},
            {'type': 'response.output_item.done', 'item': {'type': 'custom_tool_call', 'call_id': 'c' + rid, 'name': 'exec', 'input': js}},
            completed(rid)]


def func(rid, name, args):
    return [{'type': 'response.created', 'response': {'id': rid}},
            {'type': 'response.output_item.done', 'item': {'type': 'function_call', 'call_id': 'f' + rid, 'name': name,
             'arguments': json.dumps(args)}}, completed(rid)]


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(404); self.end_headers()

    def do_POST(self):
        n = next(N)
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        try:
            req = json.loads(body)
        except Exception:
            req = {}
        raw = body.decode('utf-8', 'replace')
        items = req.get('input') or []
        k = count_outputs(items)
        rid = f'r{n}'
        if 'ROOT-PROBE' in raw:
            role, evs = 'root', (custom(rid, ROOT_JS) if k == 0 else msg(rid, 'ROOT-FINAL'))
        elif 'CHILD-TASK-7' in raw:
            role = 'child'
            if k == 0:
                evs = custom(rid, CHILD_JS)
            elif k == 1:
                evs = func(rid, 'exec_command', {'cmd': 'echo DIRECT-OUT-662', 'login': False})
            else:
                evs = msg(rid, 'CHILD-DONE')
        else:
            role, evs = 'other', msg(rid, 'OK')
        tools = [t.get('name') or t.get('type') for t in (req.get('tools') or []) if isinstance(t, dict)]
        with lock:
            with open(os.path.join(LOG, f'req-{n:03d}-{role}.json'), 'w') as f:
                json.dump({'path': self.path, 'role': role, 'k': k, 'tools': tools, 'req': req}, f)
        out = sse(evs)
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Content-Length', str(len(out)))
        self.end_headers()
        self.wfile.write(out)


ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
