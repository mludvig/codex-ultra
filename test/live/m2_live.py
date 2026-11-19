#!/usr/bin/env python3
"""M2 live checks: the codex-ultra plugin in real Codex sessions (stdio app-server, mock model).

usage: python3 -I test/live/m2_live.py --bin PATH [--bin PATH ...] [--only CASE ...] [--out FILE]

Each binary gets a scratch home set up the way a user sets one up: `cxu_admin install`, the real
`codex plugin marketplace add` and `plugin add`, then `cxu_admin trust`. A home hooks.json with a matcher-less
PostToolUse hook stands in for agentmemory and logs every call. Workflow cells load the runtime the installer
put under XDG_DATA_HOME, with the loader line from FULL.md.
The mock plays the root and the children (ADR 0017) and follows the hook texts literally: it runs the cancel
cell the hook hands it, and on `ultra resume` it re-runs the workflow cell with the runId. A turn ends while
its cell is alive the way ADR 0018 describes: the mock acks a plain steer without waiting on the cell again.
These checks test mechanics, not model behaviour. Homes live under /tmp/cxu-scratch-m2/live/.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, '..', '..'))
sys.path[:0] = [HERE, os.path.join(REPO, 'test', 'harness'), os.path.join(REPO, 'tools')]
import appserver  # noqa: E402
import m1_live as L  # noqa: E402
import mock_responses as M  # noqa: E402
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-m2/live'
PID = 'codex-ultra@codex-ultra-local'
FULL = open(os.path.join(REPO, 'marketplace', 'plugins', 'codex-ultra', 'text', 'FULL.md')).read()
LOADER = next(ln for ln in FULL.splitlines() if ln.startswith('const cxu = await'))
ROOT, FRAME = 'CXU-M2-ROOT', L.FRAME
STEER_CTX = 'is a codex-ultra command and is already handled'
TOGGLE_CTX = STEER_CTX + ': '  # ADR 0021: a typed toggle reaches the model with its banner and this note
TOGGLE_END = 'take no other action this turn'
STOP_REASON = 'but you are ending your turn'
MARKS = {'FULL': '<!-- cxu:full v1 -->', 'EXIT': 'codex-ultra mode is now OFF', 'SPARSE': 'codex-ultra mode is still ON',
         'KEYWORD': 'opting this turn into', 'CHILD': 'You are a worker sub-agent started by a codex-ultra workflow',
         'STOP': STOP_REASON}
TYPED = re.compile(r'\[codex-ultra hook\] The user typed `ultra (resume|cancel)`')
WF = {'wf': ['w0 SLEEP=6', 'w1 SLEEP=6 TRYSPAWN', 'w2 SLEEP=6'], 'stopwait': ['a0 SLEEP=8', 'a1 SLEEP=8'],
      'stopleave': ['b0 SLEEP=20', 'b1 SLEEP=20', 'b2 SLEEP=20'], 'stopcancel': ['c0 SLEEP=20', 'c1 SLEEP=20', 'c2 SLEEP=20'],
      'ro': ['r0']}
OUTS = ('custom_tool_call_output', 'function_call_output')
BANNER = {'ultra status': 'codex-ultra: mode ', 'ultra on': 'mode ON for this session',
          'ultra off': 'mode OFF for this session', 'ultra default on': 'start with the mode on',
          'ultra default off': 'start with the mode off'}
STANDIN = '''import json, sys, time
p = json.load(sys.stdin)
with open(sys.argv[1], 'a') as f:
    f.write(json.dumps({'t': time.time(), 'agent': p.get('agent_id'), 'tool': p.get('tool_name')}) + '\\n')
'''
js = json.dumps
ok = L.ok


def wf_cell(name, run_id=None):
    opts = f'runId: {js(run_id)}, ' if run_id else ''
    return (f'{LOADER}\ntext(await cxu.main({{ name: {js(name)}, {opts}fn: async ({{ agent, parallel, pipeline, phase, log, args }}) => {{\n'
            f"phase('Work');\nreturn await parallel({js(WF[name])}.map((t) => () => agent(t)));\n}} }}));")


def spawn_js(name, message):
    return (f"await tools.collaboration__spawn_agent({{ task_name: {js(name)}, message: {js(message)}, fork_turns: 'none' }})"
            ".then((r) => 'RESOLVED ' + JSON.stringify(r), (e) => 'REJECTED ' + String(e))")


def child_cell(name, f, task, log):
    """M1's child work cell; a TRYSPAWN task first tries to start a grandchild (lever B)."""
    s = float((re.search(r'SLEEP=([\d.]+)', task) or [0, '0.2'])[1])
    w = f'printf %s {shlex.quote("R(" + task + ")")} > {shlex.quote(f + ".tmp")} && mv {shlex.quote(f + ".tmp")} {shlex.quote(f)}'
    stamp = lambda k: js(f'echo {k} $(date +%s%3N) {name} >> {shlex.quote(log)}')
    sp = spawn_js('gc_m2', 'CXU-M2-GRANDCHILD') if 'TRYSPAWN' in task else "''"
    return (f'const sh = async (cmd) => (await tools.exec_command({{ cmd, login: false }})).output;\n'
            f'await sh({stamp("start")});\nconst sp = {sp};\n'
            f'await new Promise((r) => setTimeout(r, {int(s * 1000)}));\n'
            f'await sh({js(w)});\nawait sh({stamp("end")});\ntext("done " + sp);')


def itext(it):
    return L.out_text(it) if it.get('type') in OUTS else L.texts(it)


def marks(items):
    s = '\n'.join(L.texts(it) for it in items if it.get('type') not in OUTS)
    return {k: s.count(v) for k, v in MARKS.items()}


def line_with(txt, key):
    return next((ln for ln in txt.splitlines() if key in ln), '')[:1500]


class Mock:
    def __init__(self, base):
        self.base, self.lock = base, threading.Lock()
        self.reqs, self.reviews, self.spawns = [], [], []
        self.out, self.cells, self.first, self.tasks, self.child_out, self.steer_ctx, self.stop_reason = {}, {}, {}, {}, {}, {}, {}
        self.m = M.MockModel(base + '/mock', self.script).start()

    def script(self, req, raw):
        items = [it for it in req.get('input') or [] if isinstance(it, dict)]
        role, tag, reply = self.route(req, items)
        with self.lock:
            self.reqs.append({'t': time.time(), 'role': role, 'tag': tag, 'marks': marks(items)})
        return role, reply

    def route(self, req, items):
        msgs = [(i, L.texts(it)) for i, it in enumerate(items) if it.get('type') not in OUTS]
        if any('APPROVAL REQUEST START' in t for _, t in msgs):
            with self.lock:
                self.reviews.append(msgs[-1][1][-400:])
            return 'reviewer', None, M.msg('not an assessment')
        anchors = [(i, t) for i, t in msgs if ROOT in t or TYPED.search(t) or TOGGLE_END in t]
        if anchors and TOGGLE_END in anchors[-1][1]:  # a typed toggle: relay the banner, start nothing
            return 'root', 'toggle', M.msg(line_with(anchors[-1][1], TOGGLE_CTX).split(TOGGLE_CTX, 1)[1])
        if anchors:  # the root: the latest prompt of ours, or the hook's resume/cancel directive
            i, t = anchors[-1]
            m = TYPED.search(t)
            if m:
                return self.typed(m.group(1), t, items[i + 1:])
            m = re.search(ROOT + r' (\S+)(?: (\S+))?', t)
            return self.root(m.group(1), m.group(2), items[i + 1:])
        alltxt = '\n'.join(t for _, t in msgs)
        if 'CXU-M2-GRANDCHILD' in alltxt:
            return 'grandchild', None, M.msg('GC-DONE')
        m = re.search(r'CXU-M2-ADHOC (\S+)', alltxt)
        if m:
            with self.lock:
                self.first.setdefault(m.group(1), marks(items))
            return 'adhoc', m.group(1), M.msg('ADHOC-DONE')
        frame = next((t for _, t in msgs if FRAME in t), None)
        if frame is None:
            return 'other', None, M.msg('OK')
        name = re.search(r'\| task (\S+)\]', frame).group(1)
        f = re.search(r'RESULT_FILE (\S+)', frame).group(1)
        task = re.sub(r'(?m)^  ', '', frame.split('\nTask:\n', 1)[1]).strip()
        _, outs = L.after_last(req, lambda t: FRAME in t or 'RESULT_FILE' in t)
        with self.lock:
            if name not in self.first:
                self.first[name], self.tasks[name] = marks(items), task
            if not outs:  # a fresh child conversation: one spawn (a re-spawn reuses the task name)
                self.spawns.append((time.time(), name))
            else:
                self.child_out[name] = L.out_text(outs[-1])
        if outs or os.path.exists(f):
            return 'child', name, M.msg('RESULT_FILE ' + f)
        return 'child', name, M.custom(child_cell(name, f, task, self.base + '/conc.log'))

    def done(self, tag, out):
        with self.lock:
            self.out.setdefault(tag, out)
        return 'root', tag, M.msg('ROOT-DONE ' + tag)

    def root(self, tag, arg, tail):
        outs = [L.out_text(o) for o in tail if o.get('type') in OUTS]
        txt = '\n'.join(itext(o) for o in tail)
        kind = tag.split('#')[0]
        if kind == 'hello':
            return 'root', tag, M.msg('HELLO ' + tag)
        if kind in ('adhoc', 'waitorphan'):
            if outs:
                return self.done(tag, outs[-1])
            if kind == 'adhoc':
                return 'root', tag, M.custom(f"text('ADHOC ' + {spawn_js(arg, 'CXU-M2-ADHOC ' + arg)});")
            return 'root', tag, M.func('wait', {'cell_id': arg, 'yield_time_ms': 20000})
        if not outs:
            return 'root', tag, M.custom(wf_cell(kind))
        if not outs[-1].startswith('Script running'):
            return self.done(tag, outs[-1])
        cell = re.search(r'cell ID (\S+)', outs[-1]).group(1)
        wait = M.func('wait', {'cell_id': cell, 'yield_time_ms': 1800000})
        with self.lock:
            self.cells.setdefault(kind, cell)
        if STOP_REASON in txt:
            with self.lock:
                self.stop_reason.setdefault(tag, line_with(txt, STOP_REASON))
            return 'root', tag, wait if kind == 'stopwait' else M.msg('IGNORING-STOP ' + tag)
        if STEER_CTX in txt:
            with self.lock:
                self.steer_ctx.setdefault(tag, line_with(txt, STEER_CTX))
            return 'root', tag, wait
        return 'root', tag, M.msg('ACK ' + tag)  # a plain steer: ack it and do not wait again (ADR 0018)

    def typed(self, kind, t, tail):
        tag = 'typed:' + kind
        outs = [L.out_text(o) for o in tail if o.get('type') in OUTS]
        if outs:
            return self.done(tag, outs[-1])
        if kind == 'cancel':
            return 'root', tag, M.custom(re.search(r'```js\n(.*?)\n```', t, re.S).group(1))
        run_id, name = re.search(r'workflow run (\S+) \(([^)]+)\)', t).groups()
        return 'root', tag, M.custom(wf_cell(name, run_id))


def strings(o):
    if isinstance(o, str):
        yield o
    elif isinstance(o, dict):
        for v in o.values():
            yield from strings(v)
    elif isinstance(o, list):
        for v in o:
            yield from strings(v)


class Env:
    def __init__(self, binary, label):
        self.binary, self.base = binary, f'{X}/{label}'
        shutil.rmtree(self.base, ignore_errors=True)
        self.work, self.xdg, self.post = self.base + '/w', self.base + '/xdg', self.base + '/post.jsonl'
        os.makedirs(self.work)
        subprocess.run(['git', 'init', '-q', self.work], check=True)
        with open(self.base + '/standin.py', 'w') as f:
            f.write(STANDIN)
        hooks = {'hooks': {'PostToolUse': [{'hooks': [{'type': 'command', 'timeout': 30,
                                                       'command': f'python3 -I {self.base}/standin.py {self.post}'}]}]}}
        self.mock = Mock(self.base)
        self.home = scratch.make_home(self.base + '/home', mock_port=self.mock.m.port, trusted_dirs=[self.work], managed=False,
                                      hooks=hooks, catalog=scratch.dump_catalog(binary, self.base + '/catalog.json'))
        admin = lambda c: [sys.executable, '-I', REPO + '/tools/cxu_admin.py', c, '--home', self.home] + (['--apply'] if c != 'doctor' else [])
        self.setup = {}
        for k, cmd in [('install', admin('install')), ('marketplace add', [binary, 'plugin', 'marketplace', 'add', REPO + '/marketplace']),
                       ('plugin add', [binary, 'plugin', 'add', PID]), ('trust', admin('trust')), ('doctor', admin('doctor'))]:
            p = subprocess.run(cmd, env=dict(os.environ, CODEX_HOME=self.home, XDG_DATA_HOME=self.xdg), stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=120)
            self.setup[k] = p.returncode if p.returncode == 0 else [p.returncode, (p.stdout + p.stderr)[-600:]]
        self.state = L.state_dir(self.home)
        for d in (self.state, scratch.project_dir(self.work)):
            shutil.rmtree(d, ignore_errors=True)
        self.toggles, self.nsrv = [], 0
        self.srv = self.server()

    def server(self):
        self.nsrv += 1
        return appserver.AppServer(self.binary, self.home, self.work, f'{self.base}/rpc{self.nsrv}',
                                   env={'CXU_MOCK_KEY': 'mock', 'XDG_DATA_HOME': self.xdg,
                                        'PATH': scratch.sandbox_path(self.binary, self.base)})

    def thread(self):
        return self.srv.rpc('thread/start', {'cwd': self.work, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})['thread']['id']

    def turn(self, tid, text, timeout=120):
        mk = self.srv.mark()
        return self.srv.wait_turn(tid, self.srv.turn_start(tid, text), timeout, start=mk)

    def ask(self, tid, tag, timeout=120):
        return self.turn(tid, f'{ROOT} {tag}', timeout)

    def toggle(self, tid, cmd):
        """A codex-ultra command typed as a new turn: the banner the client gets, and what reached the model."""
        n0, mk = len(self.mock.reqs), self.srv.mark()
        tu = self.srv.wait_turn(tid, self.srv.turn_start(tid, cmd), 60, start=mk)
        with self.srv.cv:
            notes = self.srv.notes[mk:]
        hits = [(n.get('method'), s) for n in notes for s in strings(n.get('params')) if 'codex-ultra:' in s]
        new = self.mock.reqs[n0:]
        r = {'cmd': cmd, 'turn': tu.get('status'), 'requests': sum(q['role'] == 'root' for q in new),
             'toggle_requests': sum(q['tag'] == 'toggle' for q in new),
             'banner': hits[-1][1] if hits else None, 'via': sorted({m for m, _ in hits})}
        self.toggles.append(r)
        return r

    def rec(self, tid):
        try:
            return json.load(open(f'{self.state}/threads/{tid}.json'))
        except (OSError, ValueError):
            return {}

    def running(self, tid, n):
        try:
            p = json.load(open(self.rec(tid)['runDir'] + '/progress.json'))
        except (OSError, ValueError, KeyError):
            return None
        return p if (p.get('counts') or {}).get('running', 0) >= n else None

    def last_marks(self, tag):
        return next((r['marks'] for r in reversed(self.mock.reqs) if r['tag'] == tag), {})

    def spawned(self, t0, t1=None):
        return [n for t, n in self.mock.spawns if t >= t0 and (t1 is None or t <= t1)]

    def close(self):
        self.srv.close()
        self.mock.m.stop()


def brief(text):
    return L.brief_of(text or '')


def case_mode(E):
    """Toggles, and what the model sees: FULL from `ultra on`, resume de-dupe, EXIT, keyword, default, SPARSE."""
    tid = E.thread()
    E.toggle(tid, 'ultra status')
    E.toggle(tid, 'ultra on')
    E.ask(tid, 'hello#1')
    E.srv.close()
    E.srv = E.server()
    E.srv.rpc('thread/resume', {'threadId': tid, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})
    E.ask(tid, 'hello#2')
    E.toggle(tid, 'ultra off')
    for tag in ('hello#3', 'hello#4 ultracode', 'hello#5'):
        E.ask(tid, tag)
    E.toggle(tid, 'ultra default on')
    tid2 = E.thread()
    for i in range(6, 17):
        E.ask(tid2, f'hello#{i}')
    E.toggle(tid2, 'ultra default off')
    m = {i: E.last_marks(f'hello#{i}') for i in range(1, 17)}
    want = {1: {'FULL': 1, 'EXIT': 0}, 2: {'FULL': 1}, 3: {'FULL': 1, 'EXIT': 1}, 4: {'FULL': 2, 'KEYWORD': 1, 'EXIT': 1},
            5: {'FULL': 2, 'EXIT': 2}, 6: {'FULL': 1, 'EXIT': 0}, 15: {'SPARSE': 0}, 16: {'SPARSE': 1, 'FULL': 1}}
    good = lambda i: bool(m[i]) and all(m[i].get(k) == v for k, v in want[i].items())
    show = lambda *ii: '; '.join(f'#{i} {({k: m[i].get(k) for k in want[i]})}' for i in ii)
    return {'mode.on': ok(good(1), 'after `ultra on`: ' + show(1)),
            'mode.resume': ok(good(2), 'after app-server restart + thread/resume: ' + show(2)),
            'mode.off': ok(good(3), show(3)),
            'mode.keyword': ok(good(4) and good(5), 'mode off, keyword turn then a plain turn: ' + show(4, 5)),
            'mode.default': ok(good(6), 'new thread after `ultra default on`: ' + show(6)),
            'mode.sparse': ok(good(15) and good(16), 'FULL at SessionStart, then the 10th and 11th prompt: ' + show(15, 16))}


def case_spawn(E):
    """Root rule, mid-run `ultra status` steer, CHILD text, lever B, PostToolUse count, ad-hoc spawn with the mode off."""
    tid = E.thread()
    E.toggle(tid, 'ultra on')
    E.ask(tid, 'adhoc#on adhoc_on')
    time.sleep(2)
    deny = E.mock.out.get('adhoc#on', '')
    t0, p0, n0, mk = time.time(), len(L.jsonl(E.post)), len(E.mock.reqs), E.srv.mark()
    turn = E.srv.turn_start(tid, f'{ROOT} wf')
    prog = L.wait_for(lambda: E.running(tid, 3), 60)
    t_steer = time.time()
    E.srv.turn_steer(tid, turn, 'ultra status')
    tu = E.srv.wait_turn(tid, turn, 120, start=mk)
    t1 = time.time()
    b = brief(E.mock.out.get('wf'))
    full = json.load(open(b['resultPath'])) if 'resultPath' in b else {}
    ctx = E.mock.steer_ctx.get('wf', '')
    names = E.spawned(t0, t1)
    gc = [r for r in E.mock.reqs[n0:] if r['role'] == 'grandchild']
    w1 = next((E.mock.child_out.get(n, '') for n in names if 'TRYSPAWN' in E.mock.tasks.get(n, '')), '')
    after = [r for r in E.mock.reqs[n0:] if r['role'] == 'root' and r['t'] > t_steer]
    posts = [p for p in L.jsonl(E.post)[p0:] if p['t'] <= t1 + 1]
    by = {}
    for p in posts:
        k = f"{'child' if p['agent'] else 'root'}:{p['tool']}"
        by[k] = by.get(k, 0) + 1
    E.toggle(tid, 'ultra off')
    E.ask(tid, 'adhoc#off adhoc_off')
    L.wait_for(lambda: 'adhoc_off' in E.mock.first, 30)
    allow, am = E.mock.out.get('adhoc#off', ''), E.mock.first.get('adhoc_off')
    want = [f'R({t})' for t in WF['wf']]
    return {'spawn.root_rule': ok('codex-ultra mode is on' in deny and 'adhoc_on' not in E.mock.first,
                                  f'mode on, ad-hoc spawn: {deny[-260:]!r}; child requests {int("adhoc_on" in E.mock.first)}'),
            'steer.status': ok(tu.get('status') == 'completed' and b.get('status') == 'completed' and full.get('result') == want
                               and all(s in ctx for s in ("running", "phase 'Work'", 'agents 3')) and len(after) == 2,
                               f'turn={tu.get("status")} run={b.get("status")} progress at steer={prog}; model saw: {ctx[:400]!r}; '
                               f'root requests after the steer {len(after)} (wait, final)'),
            'child.text': ok(len(names) == 3 and all(E.mock.first[n]['CHILD'] == 1 and E.mock.first[n]['FULL'] == 0 for n in names),
                             f'{[(n, E.mock.first[n]["CHILD"], E.mock.first[n]["FULL"]) for n in names]} (name, CHILD, FULL)'),
            'leverB': ok('may not spawn further sub-agents' in w1 and not gc,
                         f'grandchild requests {len(gc)}; child spawn result {w1[-240:]!r}'),
            'post.count': ok(len(posts) > 0, f'{len(posts)} PostToolUse calls in a 3-agent run: {by}'),
            'spawn.adhoc_off': ok('ADHOC RESOLVED' in allow and am is not None and am['CHILD'] == 0,
                                  f'mode off: {allow[-160:]!r}; ad-hoc child CHILD={am and am["CHILD"]}'),
            '_spawn': {'steer_ctx': ctx, 'deny': deny, 'w1': w1, 'post': by, 'brief': b}}


def stop_turn(E, tid, kind, n):
    """A workflow turn; once n children run, a plain steer that the mock acks without waiting on the cell again."""
    t0, mk = time.time(), E.srv.mark()
    turn = E.srv.turn_start(tid, f'{ROOT} {kind}')
    L.wait_for(lambda: E.running(tid, n), 60)
    E.srv.turn_steer(tid, turn, 'CXU-M2-STEER a note for later')
    return E.srv.wait_turn(tid, turn, 120, start=mk), t0


def case_stop(E):
    """Stop guard, model obeys: it blocks once, the model waits on the cell, the run completes in the same turn."""
    tid = E.thread()
    E.toggle(tid, 'ultra on')
    tu, _ = stop_turn(E, tid, 'stopwait', 2)
    rec, b = E.rec(tid), brief(E.mock.out.get('stopwait'))
    reason = E.mock.stop_reason.get('stopwait', '')
    return {'stop.guard': ok(tu.get('status') == 'completed' and b.get('status') == 'completed' and rec.get('status') == 'completed'
                             and E.last_marks('stopwait').get('STOP') == 1 and rec.get('runId', '?') in reason
                             and '&lt;' not in reason,
                             f'turn={tu.get("status")} run={b.get("status")} blocks={E.last_marks("stopwait").get("STOP")}; '
                             f'model saw: {reason[:300]!r}'),
            '_stop': {'reason': reason}}


def case_orphan(E):
    """Stop guard, model ignores it: blocks once, the turn ends with the run running. Then `ultra status`,
    `ultra resume` (a new cell adopts the run while the old cell lives) and the old cell's own output."""
    tid = E.thread()
    E.toggle(tid, 'ultra on')
    tu, t0 = stop_turn(E, tid, 'stopleave', 3)
    rec = E.rec(tid)
    st = E.toggle(tid, 'ultra status')
    tu2 = E.turn(tid, 'ultra resume')
    b = brief(E.mock.out.get('typed:resume'))
    full = json.load(open(b['resultPath'])) if 'resultPath' in b else {}
    j = L.jsonl(rec.get('runDir', '/nonexistent') + '/journal.jsonl')
    names = E.spawned(t0)
    cell = E.mock.cells.get('stopleave')
    E.ask(tid, f'waitorphan#e {cell}', 60)
    o = E.mock.out.get('waitorphan#e', '')
    types = [e['type'] for e in j]
    want = [f'R({t})' for t in WF['stopleave']]
    return {'stop.once': ok(tu.get('status') == 'completed' and rec.get('status') == 'running' and E.last_marks('stopleave').get('STOP') == 1,
                            f'turn={tu.get("status")} run={rec.get("status")} blocks={E.last_marks("stopleave").get("STOP")}'),
            'status.midrun': ok(st['requests'] == 1 and all(s in (st['banner'] or '') for s in ('running', "phase 'Work'", 'agents 3')),
                                f'{st["banner"]!r}'),
            'resume.adopt': ok(tu2.get('status') == 'completed' and b.get('status') == 'completed' and b.get('runId') == rec.get('runId')
                               and full.get('result') == want and len(names) == 3 and types.count('started') == 3,
                               f'run={b.get("status")} same run={b.get("runId") == rec.get("runId")} spawns={len(names)} '
                               f'journal started={types.count("started")} adopted={types.count("adopted")} results={types.count("result")}'),
            'owner.guard': ok('"status":"superseded"' in o, f'old cell {cell}: {o[-300:]!r}'),
            '_orphan': {'banner': st, 'brief': b, 'types': types, 'orphan_out': o[-1500:]}}


def case_cancel(E):
    """`ultra cancel` while the old cell lives: the hook's cell cancels the run and interrupts its children."""
    tid = E.thread()
    E.toggle(tid, 'ultra on')
    tu, t0 = stop_turn(E, tid, 'stopcancel', 3)
    rec = E.rec(tid)
    tu2 = E.turn(tid, 'ultra cancel')
    out = E.mock.out.get('typed:cancel', '')
    i = out.find('{"runId"')
    c = json.JSONDecoder().raw_decode(out[i:])[0] if i >= 0 else {}
    rec2 = E.rec(tid)
    try:
        result = json.load(open(rec['runDir'] + '/result.json'))
    except (OSError, ValueError, KeyError):
        result = {}
    st = E.toggle(tid, 'ultra status')
    names = E.spawned(t0)
    time.sleep(max(0, t0 + 27 - time.time()))  # the children sleep 20 s: an end stamp now means one was not stopped
    ends = [ln.split()[2] for ln in open(E.base + '/conc.log') if ln.startswith('end ') and ln.split()[2] in names]
    cell = E.mock.cells.get('stopcancel')
    E.ask(tid, f'waitorphan#f {cell}', 60)
    o = E.mock.out.get('waitorphan#f', '')
    return {'cancel.cell': ok(tu2.get('status') == 'completed' and c.get('status') == 'cancelled' and c.get('interrupted') == 3
                              and rec2.get('status') == 'cancelled' and result.get('status') == 'cancelled'
                              and 'cancelled' in (st['banner'] or '') and E.last_marks('typed:cancel').get('STOP') == E.last_marks('stopcancel').get('STOP'),
                              f'cell={c} thread={rec2.get("status")} result.json={result.get("status")} status banner={st["banner"]!r}'),
            'cancel.children': ok(len(names) == 3 and not ends, f'{len(names)} children, {len(ends)} reached their end stamp'),
            'cancel.orphan': ok('"status":"superseded"' in o, f'old cell {cell}: {o[-300:]!r}')}


def case_readonly(E):
    """Report 23: in Codex's read-only sandbox `ultra on` warns, and a workflow cell fails fast with the trust hint."""
    tid = E.srv.rpc('thread/start', {'cwd': E.work, 'sandbox': 'read-only', 'approvalPolicy': 'on-request'})['thread']['id']
    b = E.toggle(tid, 'ultra on')['banner'] or ''
    t0 = time.time()
    E.ask(tid, 'ro')
    o = E.mock.out.get('ro') or ''
    return {'readonly.warn': ok("sandbox is read-only" in b and '/permissions' in b, repr(b[-200:])),
            'readonly.fail': ok('"status":"failed"' in o and 'read-only' in o and 'trusted' in o and not E.spawned(t0),
                                f'{len(E.spawned(t0))} spawned; {o[-300:]!r}')}


CASES = {'mode': case_mode, 'spawn': case_spawn, 'stop': case_stop, 'orphan': case_orphan, 'cancel': case_cancel,
         'readonly': case_readonly}


def run_binary(binary, label, only):
    res, extra = {}, {}
    E = Env(binary, label)
    try:
        res['setup'] = ok(all(v == 0 for v in E.setup.values()), json.dumps(E.setup)[:600])
        for key, fn in CASES.items():
            if only and key not in only:
                continue
            try:
                r = fn(E)
            except Exception as e:  # report and go on
                r = {f'{key}.error': (False, f'{type(e).__name__}: {e}')}
            for k, v in r.items():
                (extra if k.startswith('_') else res)[k] = v
        tg = E.toggles
        res['toggle.one'] = ok(tg and all(x['requests'] == 1 and x['toggle_requests'] == 1 and x['turn'] == 'completed' for x in tg),
                               f'{len(tg)} toggles; root requests {[x["requests"] for x in tg]}, answered as a toggle '
                               f'{sum(x["toggle_requests"] for x in tg)}, turns {sorted({x["turn"] for x in tg})}, '
                               f'banner via {sorted({m for x in tg for m in x["via"]})}')
        res['toggle.banner'] = ok(all(x['banner'] and BANNER[x['cmd']] in x['banner'] for x in tg),
                                  '; '.join(f'{x["cmd"]}: {(x["banner"] or "")[:70]!r}' for x in tg[:5]))
        res['noapproval'] = ok(not E.mock.reviews, f'{len(E.mock.reviews)} escalated')
        extra['_toggles'] = tg
    finally:
        E.close()
    return res, extra


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bin', action='append', required=True)
    ap.add_argument('--only', action='append', choices=sorted(CASES))
    ap.add_argument('--out')
    a = ap.parse_args()
    # the loader falls back to ~/.local/share when XDG_DATA_HOME does not reach the cell: make that fail loudly
    assert not os.path.exists(os.path.expanduser('~/.local/share/codex-ultra')), 'a real codex-ultra runtime is installed'
    all_ok, dump = True, {}
    for i, b in enumerate(a.bin):
        v = subprocess.run([b, '--version'], capture_output=True, text=True).stdout.strip()
        res, extra = run_binary(b, f'{v.split()[-1]}-{i}', a.only)
        dump[v] = {'checks': {k: list(x) for k, x in res.items()}, 'detail': extra}
        print(f'== {v} ({b})')
        for k, (good, detail) in res.items():
            all_ok &= good
            print(f'  {"PASS" if good else "FAIL"}  {k:16s} {detail}')
    if a.out:
        with open(a.out, 'w') as f:
            json.dump(dump, f, indent=1, ensure_ascii=False)
    print('ALL PASS' if all_ok else 'FAILURES')
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main())
