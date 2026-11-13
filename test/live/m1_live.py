#!/usr/bin/env python3
"""M1 live checks: runtime/cxu.js inside real Codex exec cells (stdio app-server, mock model).

usage: python3 -I test/live/m1_live.py --bin PATH [--bin PATH ...] [--only CASE ...] [--n N]

The mock plays both the root and the children (ADR 0017), so these checks test mechanics: real
code-mode cells, real collaboration tools, real thread caps, Esc, SIGTERM and resume. They say nothing
about model behaviour. The root cell is the PLAN §3.1 bootstrap, loading this repo's runtime/cxu.js.
Homes live under /tmp/cxu-scratch-m1/; `--bedrock` adds the 0-token auth-string probes.
"""
import argparse
import glob
import hashlib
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
sys.path.insert(0, os.path.join(REPO, 'test', 'harness'))
sys.path.insert(0, os.path.join(REPO, 'tools'))
import appserver  # noqa: E402
import mock_responses as M  # noqa: E402
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-m1'
RT = os.path.join(REPO, 'runtime', 'cxu.js')
ROOT, R401, FRAME = 'CXU-M1-ROOT', 'CXU-M1-R401', '[codex-ultra worker | run '
js = json.dumps
BIG = 'a' * 199999 + '漢' * 70000 + '\n🦀ż\n' * 20000 + 'END'


def boot(name, body, opts=''):
    """PLAN §3.1 bootstrap cell; `cxu` stays in scope for the workflow body."""
    return ('const cxu = await new (async () => {}).constructor((await tools.exec_command({ cmd: '
            + js('cat ' + RT) + ', login: false, max_output_tokens: 200000 })).output)();\n'
            f'text(await cxu.main({{ name: {js(name)}, {opts}fn: async ({{ agent, parallel, pipeline, phase, log, args }}) => {{\n'
            f'{body}\n}} }}));')


CELLS = {
    'fan': boot('fan', "return await parallel(Array.from({ length: 12 }, (_, i) => () => agent('fan ' + i + ' SLEEP=3')));"),
    'esc': boot('esc', "return await parallel(['e0 SLEEP=1', 'e1 SLEEP=1', 'e2 SLEEP=5', 'e3 SLEEP=5', 'e4 SLEEP=12', "
                       "'e5 SLEEP=12'].map((t) => () => agent(t)));"),
    'sig': boot('sig', "return await parallel(['s0 SLEEP=1', 's1 SLEEP=1', 's2 SLEEP=1', 's3 SLEEP=12', 's4 SLEEP=12', "
                       "'s5 SLEEP=12'].map((t) => () => agent(t)));"),
    'big': boot('big', "const r = await agent('BIG=" + X + "/big.txt'); return { len: r.length, sha: cxu._test.sha256hex(r) };"),
    'auth': boot('auth', "return await parallel([() => agent('AUTH401 a'), () => agent('a2 SLEEP=8')]);"),
    'exit': "const r = []; for (const cmd of ['echo out; echo err >&2; exit 3', 'true']) "
            "r.push(await tools.exec_command({ cmd, login: false })); text(JSON.stringify(r));",
}


def texts(it):
    c = it.get('content')
    return ''.join(x.get('text', '') for x in c if isinstance(x, dict)) if isinstance(c, list) else str(c or '')


def is_msg(it):
    """A user message, or an inter-agent message (a child's task and follow-ups arrive this way; report 18)."""
    return isinstance(it, dict) and (it.get('role') == 'user' or it.get('type') == 'agent_message')


def after_last(req, pred):
    """(text of the last user/agent message matching pred, tool outputs after it)."""
    items = req.get('input') or []
    idx = [i for i, it in enumerate(items) if is_msg(it) and pred(texts(it))]
    if not idx:
        return None, []
    return texts(items[idx[-1]]), [it for it in items[idx[-1]:] if isinstance(it, dict)
                                   and it.get('type') in ('custom_tool_call_output', 'function_call_output')]


def out_text(o):
    v = o.get('output')
    return v if isinstance(v, str) else json.dumps(v) if not isinstance(v, list) else ''.join(
        x.get('text', '') for x in v if isinstance(x, dict))


class Mock:
    """Scripted model. Root: the scenario cell, then a closing message. Child: one work cell that writes
    the result file the frame names, then RESULT_FILE (or RESULT_FILE at once if the file already exists)."""

    def __init__(self, base):
        self.base, self.lock, self.ev, self.out, self.reviews = base, threading.Lock(), [], {}, []
        self.m = M.MockModel(base + '/mock', self.script).start()

    def script(self, req, raw):
        # The approval reviewer (approvals_reviewer = auto_review) quotes the root transcript, ROOT marker included:
        # answer it first. Any request here means the runtime ran a command Codex escalates; the reply is not a
        # valid assessment, so Codex rejects the action.
        u, _ = after_last(req, lambda t: 'APPROVAL REQUEST START' in t)
        if u is not None:
            m = re.search(r'Planned action JSON:\n(\{.*?\n\})', u, re.S)
            with self.lock:
                self.reviews.append(json.loads(m.group(1)).get('command') if m else u[-400:])
            return 'reviewer', M.msg('not an assessment')
        u, outs = after_last(req, lambda t: R401 in t)
        if u is not None:
            return 'root401', M.http_error(401, {'error': {'message': 'Incorrect API key provided: cxu-mock',
                                                           'type': 'invalid_request_error', 'code': 'invalid_api_key'}})
        u, outs = after_last(req, lambda t: ROOT in t)
        if u is not None:
            tag = re.search(ROOT + r' (\S+)', u).group(1)
            if not outs:
                return 'root', M.custom(CELLS[tag.split('#')[0]])
            with self.lock:
                self.out.setdefault(tag, out_text(outs[-1]))
            return 'root', M.msg('ROOT-DONE ' + tag)
        u, outs = after_last(req, lambda t: FRAME in t or 'RESULT_FILE' in t)
        if u is None:
            return 'other', M.msg('OK')
        frame = next(texts(it) for it in req['input'] if is_msg(it) and FRAME in texts(it))
        name = re.search(r'\| task (\S+)\]', frame).group(1)
        f = re.search(r'RESULT_FILE (\S+)', frame).group(1)
        task = re.sub(r'(?m)^  ', '', frame.split('\nTask:\n', 1)[1]).strip()
        nuser = sum(1 for it in req['input'] if is_msg(it) and (FRAME in texts(it) or 'RESULT_FILE' in texts(it)))
        with self.lock:
            self.ev.append({'t': time.time(), 'name': name, 'nuser': nuser, 'k': len(outs), 'task': task})
        if 'AUTH401' in task:
            return 'child401', M.http_error(401, {'error': {'message': 'Incorrect API key provided: cxu-mock',
                                                            'type': 'invalid_request_error', 'code': 'invalid_api_key'}})
        if outs or os.path.exists(f):
            return 'child', M.msg('RESULT_FILE ' + f)
        return 'child', M.custom(child_cell(name, f, task, self.base + '/conc.log'))

    def spawns(self):
        """First request of each child conversation = one spawn, by task name."""
        with self.lock:
            return [e['name'] for e in self.ev if e['nuser'] == 1 and e['k'] == 0]


def child_cell(name, f, task, log):
    s = float((re.search(r'SLEEP=([\d.]+)', task) or [0, '0.2'])[1])
    big = re.search(r'BIG=(\S+)', task)
    w = f'cp {shlex.quote(big.group(1))} {shlex.quote(f + ".tmp")}' if big else \
        f'printf %s {shlex.quote("R(" + task + ")")} > {shlex.quote(f + ".tmp")}'
    w += f' && mv {shlex.quote(f + ".tmp")} {shlex.quote(f)}'
    stamp = lambda k: js(f'echo {k} $(date +%s%3N) {name} >> {shlex.quote(log)}')
    return (f'const sh = async (cmd) => (await tools.exec_command({{ cmd, login: false }})).output;\n'
            f'await sh({stamp("start")});\nawait new Promise((r) => setTimeout(r, {int(s * 1000)}));\n'
            f'await sh({js(w)});\nawait sh({stamp("end")});\ntext("done");')


def state_dir(home):
    return f'/tmp/codex-ultra-{os.getuid()}/' + hashlib.sha256(os.path.realpath(home).encode()).hexdigest()[:12]


def jsonl(p):
    return [json.loads(x) for x in open(p) if x.strip()] if os.path.exists(p) else []


def brief_of(text):
    i = text.find('{"runId"')
    if i < 0:
        i = text.find('{"status"')
    return json.JSONDecoder().raw_decode(text[i:])[0] if i >= 0 else {'_raw': text[-600:]}


def wait_for(pred, timeout, step=0.2):
    end = time.time() + timeout
    while time.time() < end:
        v = pred()
        if v:
            return v
        time.sleep(step)
    return None


def overlap(log):
    ev = []
    for line in open(log) if os.path.exists(log) else []:
        k, t, n = line.split()
        ev.append((int(t), 0 if k == 'end' else 1, n))
    cur = best = 0
    for _, d, _ in sorted(ev):
        cur += 1 if d else -1
        best = max(best, cur)
    return best, ev


class Env:
    def __init__(self, binary, label):
        self.binary, self.base = binary, f'{X}/{label}'
        shutil.rmtree(self.base, ignore_errors=True)
        self.work = self.base + '/w'
        os.makedirs(self.work)
        subprocess.run(['git', 'init', '-q', self.work], check=True)
        self.mock = Mock(self.base)
        self.home = scratch.make_home(self.base + '/home', mock_port=self.mock.m.port, trusted_dirs=[self.work],
                                      catalog=scratch.dump_catalog(binary, self.base + '/catalog.json'))
        self.state = state_dir(self.home)
        shutil.rmtree(self.state, ignore_errors=True)
        self.nsrv = 0
        self.srv = self.server()

    def server(self):
        self.nsrv += 1
        return appserver.AppServer(self.binary, self.home, self.work, f'{self.base}/rpc{self.nsrv}', env={'CXU_MOCK_KEY': 'mock'})

    def thread(self):
        return self.srv.rpc('thread/start', {'cwd': self.work, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})['thread']['id']

    def turn(self, tid, tag, timeout=180):
        t = self.srv.turn_start(tid, f'{ROOT} {tag}')
        return t, self.srv.wait_turn(tid, t, timeout)

    def thread_run(self, tid):
        return json.load(open(f'{self.state}/threads/{tid}.json'))

    def close(self):
        self.srv.close()
        self.mock.m.stop()


def ok(cond, detail):
    return bool(cond), detail


def case_fan(E):
    tid = E.thread()
    t0, n0 = time.time(), len(E.mock.spawns())
    _, turn = E.turn(tid, 'fan', 240)
    b = brief_of(E.mock.out.get('fan', ''))
    full = json.load(open(b['resultPath'])) if 'resultPath' in b else {}
    res = full.get('result') or []
    best, ev = overlap(E.base + '/conc.log')
    sp = E.mock.spawns()[n0:]
    want = [f'R(fan {i} SLEEP=3)' for i in range(12)]
    return {'fan.results': ok(res == want, f'status={b.get("status")} results={sum(r == w for r, w in zip(res, want))}/12 '
                                           f'turn={turn.get("status")} wall={time.time() - t0:.1f}s'),
            'fan.cap': ok(b.get('counts', {}).get('maxActive') == 8 and best <= 8,
                          f'runtime maxActive={b.get("counts", {}).get("maxActive")} observed overlap={best} (cap 8)'),
            'fan.spawns': ok(len(sp) == 12 and len(set(sp)) == 12, f'{len(sp)} spawns, {len(set(sp))} distinct'),
            '_fan': {'brief': b, 'logs': full.get('logs'), 'overlap': best, 'turn': turn}}


def case_esc(E, i):
    tag = f'esc#{i}'
    tid = E.thread()
    n0 = len(E.mock.spawns())
    t1 = E.srv.turn_start(tid, f'{ROOT} {tag}')
    got = wait_for(lambda: len(E.mock.spawns()) - n0 >= 6, 60)
    time.sleep(2.5)  # e0/e1 done, e2-e5 mid-work
    t_esc = time.time()
    E.srv.turn_interrupt(tid, t1)
    turn1 = E.srv.wait_turn(tid, t1, 30)
    run = E.thread_run(tid)
    j1 = jsonl(run['runDir'] + '/journal.jsonl')
    time.sleep(1.0)
    _, turn2 = E.turn(tid, tag + '-again', 180)
    b = brief_of(E.mock.out.get(tag + '-again', ''))
    full = json.load(open(b['resultPath'])) if 'resultPath' in b else {}
    j = jsonl(run['runDir'] + '/journal.jsonl')
    sp = E.mock.spawns()[n0:]
    res_keys = [e['key'] for e in j if e['type'] == 'result']
    want = [f'R({t})' for t in ['e0 SLEEP=1', 'e1 SLEEP=1', 'e2 SLEEP=5', 'e3 SLEEP=5', 'e4 SLEEP=12', 'e5 SLEEP=12']]
    after_esc = [e for e in E.mock.ev if e['t'] > t_esc and e['name'] in sp]
    return {f'{tag}.adopt': ok(full.get('result') == want and b.get('runId') == run['runId'] and turn1.get('status') == 'interrupted',
                               f'turn1={turn1.get("status")} status={b.get("status")} same run={b.get("runId") == run["runId"]} '
                               f'adoptVia={b.get("counts", {}).get("adoptVia")} cached={b.get("counts", {}).get("cached")}'),
            f'{tag}.nodup': ok(got and len(sp) == 6 and len(set(sp)) == 6 and len(res_keys) == len(set(res_keys)) == 6,
                               f'{len(sp)} spawns ({len(set(sp))} distinct), result records {len(res_keys)} ({len(set(res_keys))} keys); '
                               f'journal at Esc: {[e["type"] for e in j1].count("started")} started, '
                               f'{[e["type"] for e in j1].count("result")} results; child requests after Esc {len(after_esc)}'),
            f'_{tag}': {'brief': b, 'logs': full.get('logs'), 'turn1': turn1, 'turn2': turn2,
                        'types': [e['type'] for e in j], 'adopted': [e for e in j if e['type'] == 'adopted']}}


def case_sig(E, i):
    tag = f'sig#{i}'
    tid = E.thread()
    n0 = len(E.mock.spawns())
    E.srv.turn_start(tid, f'{ROOT} {tag}')
    run = wait_for(lambda: os.path.exists(f'{E.state}/threads/{tid}.json') and E.thread_run(tid), 60)
    jp = run['runDir'] + '/journal.jsonl'
    wait_for(lambda: sum(e['type'] == 'result' for e in jsonl(jp)) >= 3 and sum(e['type'] == 'started' for e in jsonl(jp)) >= 6, 90)
    t_kill = time.time()
    rc = E.srv.close()  # SIGTERM
    j1 = jsonl(jp)
    E.srv = E.server()
    r = E.srv.rpc('thread/resume', {'threadId': tid, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})
    _, turn2 = E.turn(tid, tag + '-again', 180)
    b = brief_of(E.mock.out.get(tag + '-again', ''))
    full = json.load(open(b['resultPath'])) if 'resultPath' in b else {}
    j = jsonl(jp)
    sp = E.mock.spawns()[n0:]
    base = [re.sub(r'_\d+$', '', n) for n in sp]
    want = [f'R({t})' for t in ['s0 SLEEP=1', 's1 SLEEP=1', 's2 SLEEP=1', 's3 SLEEP=12', 's4 SLEEP=12', 's5 SLEEP=12']]
    # SIGTERM kills in-flight child cells; a CONTINUE follow-up re-runs the cell in the same thread (same name)
    rerun = sorted({n for t, d, n in overlap(E.base + '/conc.log')[1] if d == 1 and t / 1000 > t_kill and n in sp[:6]})
    return {f'{tag}.resume': ok(full.get('result') == want and b.get('runId') == run['runId'],
                                f'server rc={rc} resumed={r.get("thread", {}).get("id") == tid} status={b.get("status")} '
                                f'cached={b.get("counts", {}).get("cached")} adoptVia={b.get("counts", {}).get("adoptVia")} '
                                f'respawned={b.get("counts", {}).get("respawned")}'),
            f'{tag}.names': ok(all(n.endswith('_1') for n in sp[:6]) and all(not n.endswith('_1') for n in sp[6:])
                               and len(set(sp)) == len(sp),
                               f'spawns={len(sp)} ({len(set(base))} lanes) n>1 names={[n[-2:] for n in sp[6:]]}; journal at kill: '
                               f'{[e["type"] for e in j1].count("result")} results; cells re-run in the same thread after resume: {len(rerun)}'),
            f'_{tag}': {'brief': b, 'logs': full.get('logs'), 'types': [e['type'] for e in j],
                        'adopted': [e for e in j if e['type'] == 'adopted'], 'turn2': turn2}}


def case_big(E):
    with open(X + '/big.txt', 'w', encoding='utf-8') as f:
        f.write(BIG)
    tid = E.thread()
    E.turn(tid, 'big', 120)
    b = brief_of(E.mock.out.get('big', ''))
    full = json.load(open(b['resultPath'])) if 'resultPath' in b else {}
    want = {'len': len(BIG.encode('utf-16-le')) // 2, 'sha': hashlib.sha256(BIG.encode()).hexdigest()}
    return {'big.read': ok(full.get('result') == want, f'bytes={len(BIG.encode())} got={full.get("result")} want={want}')}


def case_exit(E):
    tid = E.thread()
    E.turn(tid, 'exit', 60)
    r = json.loads(E.mock.out.get('exit', '').split('Output:\n', 1)[-1].strip() or '[]')
    codes = [x.get('exit_code') for x in r]
    return {'exit.codes': ok(codes == [3, 0], f'exit codes {codes}; output {[x.get("output") for x in r]}; keys {sorted(r[0]) if r else None}')}


def case_auth(E):
    tid = E.thread()
    _, turn = E.turn(tid, 'auth', 120)
    b = brief_of(E.mock.out.get('auth', ''))
    full = json.load(open(b['resultPath'])) if 'resultPath' in b else {}
    tid2 = E.thread()
    t = E.srv.turn_start(tid2, R401 + ' root')
    turn2 = E.srv.wait_turn(tid2, t, 60)
    errs = [n['params'] for n in E.srv.notes if n.get('method') == 'error' and n['params'].get('threadId') == tid2]
    halt = [x for x in full.get('logs') or [] if x.startswith('halt:')]
    return {'auth.child': ok(b.get('status') == 'paused' and 'failed' not in [e['type'] for e in jsonl(full.get('journalPath', ''))],
                             f'status={b.get("status")} halt={halt} failures={full.get("failures")}'),
            'auth.root': ok(turn2.get('status') == 'failed', f'turn={turn2.get("status")} error={turn2.get("error")} notes={errs}')}


def bedrock_probe(binary, label):
    """0-token auth strings from the user's real provider: no credentials of the user are reachable."""
    out = {}
    for case, prof, creds in [('noprofile', 'cxu-nonexistent-profile', ''),
                              ('badkeys', 'cxu-bogus', '[cxu-bogus]\naws_access_key_id = AKIAIOSFODNN7EXAMPLE\n'
                               'aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\n'),
                              ('badtoken', 'cxu-bogus', '[cxu-bogus]\naws_access_key_id = ASIAIOSFODNN7EXAMPLE\n'
                               'aws_secret_access_key = wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY\naws_session_token = cxu-bogus-token\n')]:
        base = f'{X}/{label}/bedrock-{case}'
        shutil.rmtree(base, ignore_errors=True)
        os.makedirs(base + '/w')
        home = scratch.make_home(base + '/home', trusted_dirs=[base + '/w'])
        cfg = open(home + '/config.toml').read()
        m = re.search(r'(?ms)^\[model_providers\.amazon-bedrock-runtime\.aws\]\s*\n(.*?)(?=^\[|\Z)', cfg)
        assert m, 'no bedrock aws table in the user config'
        block = re.sub(r'(?m)^(\s*profile\s*=\s*).*$', lambda g: g.group(1) + f'"{prof}"', m.group(1), count=1)
        assert re.search(r'(?m)^\s*profile\s*=\s*"' + prof + '"', block), 'scratch profile not set: the user profile would be used'
        open(home + '/config.toml', 'w').write(cfg[:m.start(1)] + block + cfg[m.end(1):])
        open(base + '/aws_config', 'w').write('')
        open(base + '/aws_creds', 'w').write(creds)
        env = {k: v for k, v in os.environ.items() if not k.startswith('AWS_')}
        env.update(CODEX_HOME=home, AWS_CONFIG_FILE=base + '/aws_config', AWS_SHARED_CREDENTIALS_FILE=base + '/aws_creds',
                   AWS_EC2_METADATA_DISABLED='true')
        t0 = time.time()
        p = subprocess.run([binary, 'exec', '--skip-git-repo-check', '--json', '-s', 'read-only', 'CXU-M1-BEDROCK-PROBE reply OK'],
                           cwd=base + '/w', env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=300)
        evs = []
        for line in p.stdout.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get('type') in ('error', 'turn.failed'):
                evs.append(e)
        out[case] = {'rc': p.returncode, 'secs': round(time.time() - t0, 1), 'events': evs, 'stderr': p.stderr[-1500:]}
    return out


def run_binary(binary, label, only, n, bedrock):
    res, extra = {}, {}
    E = Env(binary, label)
    try:
        steps = [('exit', lambda: case_exit(E)), ('big', lambda: case_big(E)), ('fan', lambda: case_fan(E))]
        steps += [('esc', (lambda i: lambda: case_esc(E, i))(i)) for i in range(1, n + 1)]
        steps += [('sig', (lambda i: lambda: case_sig(E, i))(i)) for i in range(1, n + 1)]
        steps += [('auth', lambda: case_auth(E))]
        for key, fn in steps:
            if only and key not in only:
                continue
            try:
                r = fn()
            except Exception as e:  # report and go on
                r = {f'{key}.error': (False, f'{type(e).__name__}: {e}')}
            for k, v in r.items():
                (extra if k.startswith('_') else res)[k] = v
        res['noapproval'] = ok(not E.mock.reviews, f'{len(E.mock.reviews)} escalated: {json.dumps(E.mock.reviews)[:600]}')
    finally:
        E.close()
    if bedrock:
        extra['_bedrock'] = bedrock_probe(binary, label)
    return res, extra


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bin', action='append', required=True)
    ap.add_argument('--only', action='append')
    ap.add_argument('--n', type=int, default=3)
    ap.add_argument('--bedrock', action='store_true')
    ap.add_argument('--out')
    a = ap.parse_args()
    all_ok, dump = True, {}
    for i, b in enumerate(a.bin):
        v = subprocess.run([b, '--version'], capture_output=True, text=True).stdout.strip()
        res, extra = run_binary(b, f'{v.split()[-1]}-{i}', a.only, a.n, a.bedrock)
        dump[v] = {'checks': {k: list(x) for k, x in res.items()}, 'detail': extra}
        print(f'== {v} ({b})')
        for k, (good, detail) in res.items():
            all_ok &= good
            print(f'  {"PASS" if good else "FAIL"}  {k:14s} {detail}')
        if '_bedrock' in extra:
            for case, r in extra['_bedrock'].items():
                print(f'  INFO  bedrock.{case:9s} rc={r["rc"]} {r["secs"]}s {json.dumps(r["events"])[:400]}')
    if a.out:
        with open(a.out, 'w') as f:
            json.dump(dump, f, indent=1, ensure_ascii=False)
    print('ALL PASS' if all_ok else 'FAILURES')
    return 0 if all_ok else 1


if __name__ == '__main__':
    sys.exit(main())
