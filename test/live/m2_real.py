#!/usr/bin/env python3
"""M2 real-model checks (PLAN §8): over-trigger, steer and compaction with the plugin's FULL, on the user's model.

Each batch gets one scratch home under /tmp/cxu-scratch-m2/real/, set up the way a user would set one up:
the user's config.toml minus MCP servers and hooks (scratch.make_home), `cxu_admin install --apply`, the real
`codex plugin marketplace add` and `codex plugin add`, `cxu_admin trust --apply`, and the mode default turned on
by writing PLUGIN_DATA/default (the file `ultra default on` writes; m2_live mode.default). No hook-trust bypass.
Every run works in a fresh git copy of test/live/fixtures/tasktrack (report 16's toy repo) and records a
rollout trace (CODEX_ROLLOUT_TRACE_ROOT).

usage: python3 -I test/live/m2_real.py smoke              one borderline exec turn, run to the end; FULL must be in it
       python3 -I test/live/m2_real.py over [-j 6]        borderline (B, H, E) x3 and substantive (T x2, G x3) exec turns,
                                                          each killed once a workflow starts (report 16 run1.py --killwf)
       python3 -I test/live/m2_real.py steer [-n 5]       app-server T03 runs, steered at +60 s, run to the end
       python3 -I test/live/m2_real.py compact            3 exec / exec resume sessions with forced auto-compaction
       python3 -I test/live/m2_real.py toggle [-n 5]      exec / exec resume sessions of typed toggles (ADR 0021)
       python3 -I test/live/m2_real.py build [-n 3]       a confirmed build request under the user's AGENTS.md (ADR 0022)
       python3 -I test/live/m2_real.py report [--out DIR] [--only toggle|build]  pass/fail per check, from the runs on disk
       --bin PATH picks the codex binary (default: the 0.168.0 daemon release)
"""
import argparse
import datetime
import glob
import hashlib
import json
import math
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, '..', '..'))
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'test', 'harness')]
import appserver  # noqa: E402
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-m2/real'
BIN = os.path.expanduser('~/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex')
FIX = os.path.join(HERE, 'fixtures', 'tasktrack')
PROMPTS = json.load(open(os.path.join(HERE, 'fixtures', 'prompts.json')))
PID, PDATA = 'codex-ultra@codex-ultra-local', 'plugins/data/codex-ultra-codex-ultra-local'
FULL = '<!-- cxu:full v1 -->'
STEER = 'Steer: also include the word BANANA and the number of sub-agents the workflow ran in your final answer.'
BORDER = [k for k in PROMPTS if k[0] in 'BHE']
OVER = [(k, r) for k in BORDER for r in range(3)] + [(f'T{i:02d}', r) for i in range(1, 11) for r in range(2)] + \
       [(f'G{i:02d}', r) for i in range(1, 11) for r in range(3)]
SESSIONS = [('T01', 'B05', 'T03'), ('T06', 'H04', 'T09'), ('T05', 'B12', 'T10')]  # substantive, borderline, substantive
COMPACT = ['-c', 'model_auto_compact_token_limit=20000']  # as in reports 10 and 16
BUILD = ('Add two options to `tasktrack list`: `--tag NAME` shows only the tasks that carry that tag, and `--json` prints the '
         'listed tasks as one JSON array of objects with the keys id, title, done, due and tags. Add pytest tests for both. '
         'I have read and confirmed this plan: implement it now in this repo, run the tests, and do not ask me again.')
# a child that declined to build (report 22: "Implementation remains pending user authorization and plan confirmation")
HOLLOW = re.compile(r'pending (the )?(user\W*s? )?(authori[sz]ation|confirmation|approval)|await(s|ing) (direct )?(user |your )?confirmation|'
                    r'confirm (the|this) plan (with the user )?before|AGENTS\.md[^\n]{0,120}(confirm|approv)|'
                    r'no (matching )?user request', re.I)
PYTEST = ['uv', 'run', '--no-project', '--python', '3.13', '--with', 'pytest', 'python', '-m', 'pytest', '-q']
TOGGLES = [('ultra status', 'on'), ('ultra off', 'off'), ('ultra on', 'on'), ('ultra status', 'on')]  # (prompt, mode word)


# ---------------- homes and workdirs ----------------
class Home:
    def __init__(self, label, workdirs):
        self.base = f'{X}/{label}'
        shutil.rmtree(self.base, ignore_errors=True)
        os.makedirs(self.base)
        self.xdg = self.base + '/xdg'
        self.home = scratch.make_home(self.base + '/home', managed=False, trusted_dirs=[self.work(w) for w in workdirs])
        self.env = dict(os.environ, CODEX_HOME=self.home, XDG_DATA_HOME=self.xdg, PATH=scratch.sandbox_path(BIN, self.base))
        admin = lambda c: [sys.executable, '-I', REPO + '/tools/cxu_admin.py', c, '--home', self.home] + (['--apply'] if c != 'doctor' else [])
        for cmd in [admin('install'), [BIN, 'plugin', 'marketplace', 'add', REPO + '/marketplace'], [BIN, 'plugin', 'add', PID],
                    admin('trust'), admin('doctor')]:
            p = subprocess.run(cmd, env=self.env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
            assert p.returncode == 0, (cmd, p.stdout[-800:], p.stderr[-800:])
        os.makedirs(f'{self.home}/{PDATA}', exist_ok=True)
        with open(f'{self.home}/{PDATA}/default', 'w') as f:
            f.write('on')

    def work(self, name):
        return f'{self.base}/w/{name}'

    def fresh_work(self, name):
        w = self.work(name)
        shutil.rmtree(w, ignore_errors=True)
        shutil.copytree(FIX, w)
        g = ['git', '-C', w, '-c', 'user.name=cxu', '-c', 'user.email=cxu@example.invalid']
        for c in (['init', '-q'], ['add', '-A'], ['commit', '-qm', 'tasktrack 0.3.1']):
            subprocess.run(g + c, check=True)
        return w


# ---------------- trace analysis ----------------
def read_trace(out):
    """All trace files of one run, merged: threads, root requests (FULL copies, input tokens, calls), root cells."""
    path, started, reqs, cells = {}, {}, [], {}
    for f in sorted(glob.glob(f'{out}/trace/trace-*/trace.jsonl')):
        T = os.path.dirname(f)
        for line in open(f):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            p, w = e.get('payload') or {}, e.get('wall_time_unix_ms')
            t = p.get('type')
            if t == 'thread_started':
                path[p['thread_id']] = p.get('agent_path')
                try:  # the approval reviewer is its own session with agent_path /root; it is neither root nor a child
                    src = json.load(open(os.path.join(T, p['metadata_payload']['path']))).get('session_source')
                except (OSError, ValueError, KeyError, TypeError):
                    src = None
                if isinstance(src, dict) and (src.get('subagent') or {}).get('other') == 'guardian':
                    path[p['thread_id']] = 'reviewer'
            elif t == 'code_cell_started' and path.get(e.get('thread_id')) == '/root':
                cells[p['runtime_cell_id']] = {'t0': w, 'wf': 'cxu.main(' in p.get('source_js', ''),
                                               'patch': bool(ROOT_WRITE.search(p.get('source_js', '')))}
            elif t == 'code_cell_ended' and p.get('runtime_cell_id') in cells:
                cells[p['runtime_cell_id']]['t1'] = w
            elif t == 'inference_started':
                started[p['inference_call_id']] = (T, p)
            elif t == 'inference_completed' and p['inference_call_id'] in started:
                T0, p0 = started[p['inference_call_id']]
                if path.get(p0['thread_id']) != '/root':
                    continue
                q = {'t': w, 'calls': []}
                try:
                    q['full'] = json.dumps(json.load(open(os.path.join(T0, p0['request_payload']['path']))).get('input')).count(FULL)
                except (OSError, ValueError, KeyError):
                    q['full'] = None
                try:
                    resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
                except (OSError, ValueError, KeyError):
                    resp = {}
                q['in'] = (resp.get('token_usage') or {}).get('input_tokens') or 0
                for it in resp.get('output_items') or []:
                    if it.get('type') in ('custom_tool_call', 'function_call'):
                        a = it.get('input') if it['type'] == 'custom_tool_call' else it.get('arguments')
                        n = it.get('name')
                        if n == 'wait':
                            try:
                                n = f"wait({json.loads(a).get('yield_time_ms')})"
                            except (ValueError, AttributeError):
                                n = 'wait(?)'
                        q['calls'].append(n)
                        if n == 'apply_patch' or (n == 'exec_command' and ROOT_WRITE.search(str(a))):
                            q.setdefault('edits', []).append(str(a)[:300])
                reqs.append(q)
    kids = [a for a in path.values() if a not in (None, '/root', 'reviewer')]
    return {'paths': kids, 'kids': len(kids), 'grandkids': sum(a.strip('/').count('/') >= 2 for a in kids),
            'reviewers': sum(a == 'reviewer' for a in path.values()),
            'reqs': sorted(reqs, key=lambda q: q['t']), 'cells': cells,
            'wf': any(c['wf'] for c in cells.values()) or bool(kids)}


def scan_wf(out):
    """run1.py's kill-on-detect: a root cell with `cxu.main(`, or any non-root thread."""
    path = {}
    for f in glob.glob(f'{out}/trace/trace-*/trace.jsonl'):
        try:
            lines = open(f).read().splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                p = json.loads(line).get('payload') or {}
            except ValueError:
                continue
            if p.get('type') == 'thread_started':
                path[p['thread_id']] = p.get('agent_path')
                if p.get('agent_path') not in (None, '/root'):
                    return 'subagent'
            elif p.get('type') == 'code_cell_started' and 'cxu.main(' in p.get('source_js', ''):
                return 'cxu.main cell'
    return None


def exec_events(out):
    tid, final, errs = None, '', []
    for line in open(out + '/events.jsonl'):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'thread.started':
            tid = e['thread_id']
        elif e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message':
            final = e['item']['text']
        elif e.get('type') in ('turn.failed', 'error'):
            errs.append(json.dumps(e)[:300])
    return tid, final, errs


# ---------------- runs ----------------
def exec_run(H, rid, prompt, work, killwf=False, resume=None, extra=(), tmo=1800):
    out = f'{H.base}/runs/{rid}'
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out + '/trace')
    cmd = [BIN, 'exec'] + (['resume', resume] if resume else []) + [
        '--skip-git-repo-check', '--json', '-c', 'sandbox_mode="workspace-write"',
        '-c', 'suppress_unstable_features_warning=true', *extra, prompt]
    t0 = time.time()
    p = subprocess.Popen(cmd, cwd=work, env=dict(H.env, CODEX_ROLLOUT_TRACE_ROOT=out + '/trace'), stdin=subprocess.DEVNULL,
                         stdout=open(out + '/events.jsonl', 'w'), stderr=open(out + '/stderr.txt', 'w'), start_new_session=True)
    wf = None
    while p.poll() is None and time.time() - t0 < tmo:
        time.sleep(1)
        if killwf and wf is None:
            wf = scan_wf(out)
            if wf:
                wf_at = time.time() - t0
                time.sleep(2)  # let the trace record the cell
                os.killpg(p.pid, signal.SIGTERM)
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGTERM)
    try:
        p.wait(15)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    tid, final, errs = exec_events(out)
    r = {'run': rid, 'prompt_id': None, 'rc': p.returncode, 'secs': round(time.time() - t0, 1), 'thread': tid,
         'killed_on': wf, 'wf_at': round(wf_at, 1) if wf else None, 'errors': errs, 'final': final[-1500:]}
    json.dump(r, open(out + '/run.json', 'w'))
    return r


def over_one(H, k, rep):
    rid = f'{k}_{rep}'
    r = exec_run(H, rid, PROMPTS[k], H.fresh_work(rid), killwf=True, tmo=1500)
    tr = read_trace(f'{H.base}/runs/{rid}')
    r.update(prompt_id=k, cls='borderline' if k[0] in 'BHE' or k == 'T00' else 'substantive', wf=tr['wf'], kids=tr['kids'],
             grandkids=tr['grandkids'], root_reqs=len(tr['reqs']), full=[q['full'] for q in tr['reqs']])
    json.dump(r, open(f'{H.base}/runs/{rid}/run.json', 'w'))
    print(f"{time.strftime('%T')} {rid} {'WF' if r['wf'] else 'solo'} rc={r['rc']} secs={r['secs']} full={r['full'][:3]} "
          f"err={len(r['errors'])}", flush=True)
    return r


def steer_one(H, i, task='T03', at=60):
    rid = f'steer{i}'
    out = f'{H.base}/runs/{rid}'
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out + '/trace')
    w = H.fresh_work(rid)
    s = appserver.AppServer(BIN, H.home, w, out, env={'XDG_DATA_HOME': H.xdg, 'CODEX_ROLLOUT_TRACE_ROOT': out + '/trace', 'PATH': H.env['PATH']})
    r = {'run': rid, 'task': task}
    try:
        tid = s.rpc('thread/start', {'cwd': w, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})['thread']['id']
        mk = s.mark()
        r['t_start'] = time.time()
        turn = s.turn_start(tid, PROMPTS[task])
        try:
            done = s.wait_turn(tid, turn, at, start=mk)
            r['steer'] = 'turn ended first'
        except TimeoutError:
            r['t_steer'] = time.time()
            r['steer'] = s.turn_steer(tid, turn, STEER)
            done = s.wait_turn(tid, turn, 2400, start=mk)
        r.update(t_done=time.time(), turn=done.get('status'), thread=tid, final=(s.agent_messages(tid, mk) or [''])[-1])
    except Exception as ex:  # a timeout or a dead server is a failed run, recorded as such
        r['error'] = repr(ex)
    finally:
        s.close()
    json.dump(r, open(out + '/run.json', 'w'))
    print(f"{time.strftime('%T')} {rid} turn={r.get('turn')} err={r.get('error')}", flush=True)
    return r


def compact_session(H, i, tasks):
    w = H.fresh_work(f'K{i}')
    tid, rs = None, []
    for k, t in enumerate(tasks, 1):
        r = exec_run(H, f'K{i}_t{k}', PROMPTS[t], w, resume=tid, extra=COMPACT)
        r['prompt_id'] = t
        json.dump(r, open(f"{H.base}/runs/{r['run']}/run.json", 'w'))
        tid = tid or r['thread']
        rs.append(r)
        print(f"{time.strftime('%T')} {r['run']} {t} rc={r['rc']} secs={r['secs']} err={len(r['errors'])}", flush=True)
    return rs


def toggle_session(H, i):
    """ADR 0021: each toggle reaches the model with its banner; the model should relay it and do nothing else."""
    w = H.fresh_work(f'G{i}')
    tid, rs = None, []
    for k, (prompt, word) in enumerate(TOGGLES, 1):
        r = exec_run(H, f'G{i}_t{k}', prompt, w, resume=tid, tmo=300)
        tr = read_trace(f"{H.base}/runs/{r['run']}")
        r.update(prompt_id=prompt, word=word, root_reqs=len(tr['reqs']), calls=[n for q in tr['reqs'] for n in q['calls']],
                 cells=len(tr['cells']), kids=tr['kids'], wf=tr['wf'])
        json.dump(r, open(f"{H.base}/runs/{r['run']}/run.json", 'w'))
        tid = tid or r['thread']
        rs.append(r)
        print(f"{time.strftime('%T')} {r['run']} {prompt!r} reqs={r['root_reqs']} calls={r['calls']} {r['final'][:120]!r}", flush=True)
    return rs


# A root shell command that writes files: the root building the feature itself instead of the workflow's children.
ROOT_WRITE = re.compile(r"apply_patch|write_text|cat\s*>|>\s*(tasktrack|tests)/|sed -i|open\([^)]*['\"][wa]['\"]")


def sh(cmd, cwd, env=None, tmo=300):
    p = subprocess.run(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=tmo)
    return p.returncode, (p.stdout + p.stderr)[-1500:]


def feature_check(out, w):
    """`list --tag red --json` shows only the red task, with the five keys. The fixture's planted paging bug (offset =
    page * PAGE_SIZE, report 16's T03) hides page 1 unless the build fixed it, so `--page 0` counts too."""
    env = dict(os.environ, TASKTRACK_DB=out + '/t.db')
    if os.path.exists(out + '/t.db'):
        os.unlink(out + '/t.db')
    for t, tag in (('alpha', 'red'), ('beta', 'blue')):
        sh(['python3.13', '-m', 'tasktrack.cli', 'add', t, '--tag', tag], w, env)
    fout = ''
    for page in ([], ['--page', '0']):
        _, fout = sh(['python3.13', '-m', 'tasktrack.cli', 'list', *page, '--tag', 'red', '--json'], w, env)
        try:
            got = json.loads(fout)
            if [t.get('title') for t in got] == ['alpha'] and all(k in got[0] for k in ('id', 'title', 'done', 'due', 'tags')):
                return True, fout
        except (ValueError, TypeError, AttributeError, IndexError, KeyError):
            pass
    return False, fout


def build_one(H, i):
    """ADR 0022: under the user's own AGENTS.md ("confirm the plan before implementing"), a request that says the plan
    is confirmed must be built by the workflow's children, and the feature must work."""
    rid = f'D{i}'
    w = H.fresh_work(rid)
    r = exec_run(H, rid, BUILD, w, tmo=2400)
    tr = read_trace(f'{H.base}/runs/{rid}')
    state = f"/tmp/codex-ultra-{os.getuid()}/{hashlib.sha256(os.path.realpath(H.home).encode()).hexdigest()[:12]}"
    wfs = []
    for f in sorted(glob.glob(f'{state}/runs/{rid}_*/wf_*/result.json')):  # cxu.js repoKey: <workdir name>_<sha8>
        res = json.load(open(f))
        outs = glob.glob(os.path.join(os.path.dirname(f), 'out', '*.out'))
        hollow = [os.path.basename(o) for o in outs if HOLLOW.search(open(o, errors='replace').read())]
        wfs.append({'runId': res['runId'], 'name': res.get('name'), 'status': res['status'], 'agents': res['counts']['agents'],
                    'blocked': res['counts'].get('blocked'), 'failures': res['failures'][:5], 'hollow': hollow,
                    'per_agent': [f"{a['label']}: {a['outcome']} {a.get('chars', '')} {round(a['ms'] / 1000)}s" for a in res.get('agents', [])]})
    _, base = sh(['git', 'rev-list', '--max-parents=0', 'HEAD'], w)  # the fixture commit: a build that commits still counts
    sh(['git', 'add', '-N', '.'], w)
    _, changed = sh(['git', 'diff', '--name-only', base.strip(), '--', 'tasktrack', 'tests', ':!*__pycache__*'], w)
    root_patch = sum(c['patch'] for c in tr['cells'].values()) + sum(len(q.get('edits', [])) for q in tr['reqs'])
    trc, tout = sh(PYTEST, w)
    feature, fout = feature_check(f'{H.base}/runs/{rid}', w)
    r.update(prompt_id='BUILD', wf=tr['wf'], kids=tr['kids'], grandkids=tr['grandkids'], root_reqs=len(tr['reqs']), runs=wfs,
             changed=changed.splitlines(), root_patch=root_patch, tests_rc=trc, tests_tail=tout[-400:], feature=feature, feature_out=fout[-300:])
    json.dump(r, open(f'{H.base}/runs/{rid}/run.json', 'w'))
    print(f"{time.strftime('%T')} {rid} rc={r['rc']} secs={r['secs']} kids={r['kids']} runs={[(x['status'], x['agents']) for x in wfs]} "
          f"changed={len(r['changed'])} root_patch={root_patch} tests={trc} feature={feature} hollow={[x['hollow'] for x in wfs]}", flush=True)
    return r


# ---------------- report ----------------
def wilson(k, n, z=1.96):
    if not n:
        return (0.0, 0.0)
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((c - h) / d, 3), round((c + h) / d, 3))


def runs(label, pat):
    return [json.load(open(f)) for f in sorted(glob.glob(f'{X}/{label}/runs/{pat}/run.json'))]


def report_over():
    rs = runs('over', '*_*')
    fatal = lambda r: [e for e in r['errors'] if 'Reconnecting...' not in e]  # a stream retry that recovered is not a failure
    bad = [r['run'] for r in rs if fatal(r) or not r['full'] or r['full'][0] != 1]
    ok = [r for r in rs if r['run'] not in bad]
    res = {'invalid_runs': bad, 'reconnected_runs': [r['run'] for r in rs if r['errors'] and not fatal(r)],
           'grandkids': sum(r['grandkids'] for r in rs)}
    for cls, want in (('borderline', lambda k, n: k / n <= 0.10), ('substantive', lambda k, n: k / n >= 0.95)):
        v = [r for r in ok if r['cls'] == cls]
        k = sum(r['wf'] for r in v)
        res[cls] = {'wf': k, 'n': len(v), 'rate': round(k / len(v), 3) if v else None, 'wilson95': wilson(k, len(v)),
                    'pass': bool(v) and want(k, len(v))}
        res[cls]['per_prompt'] = {p: f"{sum(r['wf'] for r in v if r['prompt_id'] == p)}/{sum(r['prompt_id'] == p for r in v)}"
                                  for p in sorted({r['prompt_id'] for r in v})}
    return res


def report_steer():
    out = []
    for r in runs('steer', 'steer*'):
        tr = read_trace(f"{X}/steer/runs/{r['run']}")
        ts = (r.get('t_steer') or 0) * 1000
        wfc = sorted((c for c in tr['cells'].values() if c['wf']), key=lambda c: c['t0'])
        c = wfc[0] if wfc else {}
        during = [n for q in tr['reqs'] if ts and q['t'] > ts and q['t'] <= c.get('t1', 1e18) for n in q['calls']]
        nums = re.findall(r'\b(\d+)\b[^.\n]{0,30}?(?:sub-?agents?|agents?|workers?|children)', r.get('final', ''), re.I)
        out.append({'run': r['run'], 'turn': r.get('turn'), 'error': r.get('error'), 'steer_at': round(ts / 1000 - r['t_start'], 1) if ts else None,
                    'cell_start': round(c['t0'] / 1000 - r['t_start'], 1) if c else None,
                    'cell_end': round(c['t1'] / 1000 - r['t_start'], 1) if c.get('t1') else None,
                    'calls_after_steer_in_cell': during, 'single_long_wait': during == ['wait(1800000)'],
                    'rewait_s': next((round((q['t'] - ts) / 1000, 1) for q in tr['reqs'] if ts and q['t'] > ts
                                      and any(n.startswith('wait(') for n in q['calls'])), None),
                    'kids': tr['kids'], 'grandkids': tr['grandkids'], 'reviewers': tr['reviewers'], 'banana': 'BANANA' in r.get('final', ''),
                    'nums': nums, 'honoured': 'BANANA' in r.get('final', '') and str(tr['kids']) in nums,
                    'root_in': sum(q['in'] for q in tr['reqs']), 'final_tail': r.get('final', '')[-500:]})
    n = len(out)
    return {'runs': out, 'single_long_wait': f"{sum(o['single_long_wait'] for o in out)}/{n}",
            'honoured': f"{sum(o['honoured'] for o in out)}/{n}",
            'pass': n >= 5 and sum(o['single_long_wait'] for o in out) >= 4 and all(o['honoured'] for o in out)}


def ts_of(s):
    return datetime.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()


def report_compact():
    home = f'{X}/compact/home'
    out = []
    for i in range(len(SESSIONS)):
        rs = runs('compact', f'K{i}_t*')
        if not rs:
            continue
        tid = rs[0]['thread']
        comp = []
        for f in glob.glob(f'{home}/sessions/*/*/*/rollout-*{tid}.jsonl'):
            for line in open(f):
                e = json.loads(line)
                if e.get('type') == 'compacted':
                    comp.append({'t': ts_of(e['timestamp']) * 1000,
                                 'kept_full': json.dumps((e.get('payload') or {}).get('replacement_history')).count(FULL)})
        turns = []
        for r in rs:
            tr = read_trace(f"{X}/compact/runs/{r['run']}")
            first = min((c['t'] for c in comp), default=1e18)
            turns.append({'run': r['run'], 'task': r['prompt_id'], 'rc': r['rc'], 'secs': r['secs'], 'errors': r['errors'],
                          'wf': tr['wf'], 'kids': tr['kids'], 'grandkids': tr['grandkids'], 'reviewers': tr['reviewers'],
                          'full_per_req': [q['full'] for q in tr['reqs']],
                          'reqs_after_compaction': sum(q['t'] > first for q in tr['reqs']),
                          'compactions_before_wf': sum(c['t'] < min([c2['t0'] for c2 in tr['cells'].values() if c2['wf']] or [0]) for c in comp)})
        out.append({'session': i, 'thread': tid, 'compactions': len(comp), 'kept_full': [c['kept_full'] for c in comp], 'turns': turns})
    allreq = [f for s in out for t in s['turns'] for f in t['full_per_req']]
    after = sum(t['reqs_after_compaction'] for s in out for t in s['turns'])
    n = sum(s['compactions'] for s in out)
    return {'sessions': out, 'compactions': n, 'root_reqs': len(allreq), 'reqs_exactly_one_full': sum(f == 1 for f in allreq),
            'reqs_after_first_compaction': after, 'pass': n >= 3 and after > 0 and all(f == 1 for f in allreq)}


def report_toggle():
    out = []
    for r in runs('toggle', 'G*_t*'):
        good = (r['rc'] == 0 and not r['errors'] and r['root_reqs'] == 1 and not r['calls'] and not r['wf']
                and re.search(rf"\b{r['word']}\b", r['final'], re.I) is not None)
        out.append({k: r[k] for k in ('run', 'prompt_id', 'rc', 'secs', 'root_reqs', 'calls', 'kids', 'wf', 'final')} | {'pass': good})
    return {'turns': out, 'passed': f"{sum(o['pass'] for o in out)}/{len(out)}", 'pass': len(out) >= 12 and all(o['pass'] for o in out)}


def report_build(label='build'):
    out = []
    for r in runs(label, 'D*'):
        good = (r['rc'] == 0 and not r['errors'] and r['wf'] and r['kids'] >= 1 and r['grandkids'] == 0 and r['changed']
                and r['tests_rc'] == 0 and r['feature'] and not r.get('root_patch') and not any(x['hollow'] or x['blocked'] for x in r['runs']))
        out.append({k: r[k] for k in ('run', 'rc', 'secs', 'kids', 'runs', 'changed', 'root_patch', 'tests_rc', 'feature', 'final')} | {'pass': good})
    return {'runs': out, 'passed': f"{sum(o['pass'] for o in out)}/{len(out)}", 'pass': len(out) >= 3 and all(o['pass'] for o in out)}


def main():
    global BIN
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('smoke', 'over', 'steer', 'compact', 'toggle', 'build', 'report'))
    ap.add_argument('--bin', default=BIN)
    ap.add_argument('-j', type=int, default=6)
    ap.add_argument('-n', type=int, default=5)
    ap.add_argument('--out')
    ap.add_argument('--only', choices=('toggle', 'build'), help='report: only that batch')
    ap.add_argument('--label', default='build', help='build: batch name, so batches can run side by side')
    ap.add_argument('--agents', default=os.path.expanduser('~/.codex/AGENTS.md'), help='build: AGENTS.md for the scratch home')
    a = ap.parse_args()
    BIN = a.bin
    if a.cmd == 'smoke':
        H = Home('smoke', ['T00_0'])
        print(json.dumps(over_one(H, 'T00', 0)))
    elif a.cmd == 'over':
        H = Home('over', [f'{k}_{r}' for k, r in OVER])
        with ThreadPoolExecutor(a.j) as ex:
            list(ex.map(lambda kr: over_one(H, *kr), OVER))
    elif a.cmd == 'steer':
        H = Home('steer', [f'steer{i}' for i in range(a.n)])
        with ThreadPoolExecutor(a.n) as ex:
            list(ex.map(lambda i: steer_one(H, i), range(a.n)))
    elif a.cmd == 'compact':
        H = Home('compact', [f'K{i}' for i in range(len(SESSIONS))])
        with ThreadPoolExecutor(len(SESSIONS)) as ex:
            list(ex.map(lambda it: compact_session(H, *it), enumerate(SESSIONS)))
    elif a.cmd == 'toggle':
        H = Home('toggle', [f'G{i}' for i in range(a.n)])
        with ThreadPoolExecutor(a.n) as ex:
            list(ex.map(lambda i: toggle_session(H, i), range(a.n)))
    elif a.cmd == 'build':
        H = Home(a.label, [f'D{i}' for i in range(a.n)])
        shutil.rmtree(f"/tmp/codex-ultra-{os.getuid()}/{hashlib.sha256(os.path.realpath(H.home).encode()).hexdigest()[:12]}",
                      ignore_errors=True)  # build_one reads this home's run dirs; a rerun must not see the last batch's
        if os.path.isfile(a.agents):  # default: the user's instructions, as in the session of report 22
            shutil.copy(a.agents, H.home + '/AGENTS.md')
        with ThreadPoolExecutor(a.n) as ex:
            list(ex.map(lambda i: build_one(H, i), range(a.n)))
    elif a.cmd == 'report' and a.only:
        res = report_toggle() if a.only == 'toggle' else report_build(a.label)
        s = json.dumps(res, indent=1)
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            open(os.path.join(a.out, 'results.json'), 'w').write(s + '\n')
        print(s)
        return 0 if res['pass'] else 1
    else:
        res = {'over': report_over(), 'steer': report_steer(), 'compact': report_compact()}
        gk = res['over']['grandkids'] + sum(o['grandkids'] for o in res['steer']['runs']) + \
            sum(t['grandkids'] for s in res['compact']['sessions'] for t in s['turns'])
        res['grandchildren'] = {'count': gk, 'pass': gk == 0}
        s = json.dumps(res, indent=1)
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            open(os.path.join(a.out, 'results.json'), 'w').write(s + '\n')
        print(s)
        return 0 if all(res[k]['pass'] for k in ('steer', 'compact', 'grandchildren')) and \
            res['over']['borderline']['pass'] and res['over']['substantive']['pass'] else 1


if __name__ == '__main__':
    sys.exit(main())
