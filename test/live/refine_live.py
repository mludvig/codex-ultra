#!/usr/bin/env python3
"""Live checks of $codex-ultra:refine (ADR 0025) on the user's model, in one scratch home set up by `./codex-ultra install`
(m2_real.Home) with the mode left off: the skill must work on its own. Work dirs are fresh git copies of tasktrack.

usage: python3 -I test/live/refine_live.py catalog   a plain turn: the skill is not in the model's skill list
       python3 -I test/live/refine_live.py full      a clear task: one refine run to the end, the feature works, the
                                                     report is relayed, nothing is committed or written to the work dir
       python3 -I test/live/refine_live.py stop      an open format choice: turn 1 asks before any edit (the run stops,
                                                     or the model asks first); turn 2 (exec resume) answers and the
                                                     run builds it, from the stop when there was one
       python3 -I test/live/refine_live.py all       the three, side by side
       --bin PATH picks the codex binary (default: m2_real's)
Results go to <base>/runs/<case>/run.json and are printed; the exit code is 0 only if every check passed.
"""
import glob
import json
import os
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import m2_real as M  # noqa: E402
import scratch  # noqa: E402  (m2_real put tools/ on the path)

FULL_TASK = ('$codex-ultra:refine Add a `--tag NAME` option to `tasktrack list` that shows only the tasks that carry that '
             'tag, and add a pytest test for it.')
STOP_TASK = ('$codex-ultra:refine Add an `export PATH` command to the tasktrack CLI that writes all tasks to the file PATH. '
             'I have not decided whether the file format should be CSV or JSON, so ask me which one before building it.')
ANSWER = 'Q1: JSON. Everything else: your defaults.'
SKILL_MARK = '# codex-ultra refine'


def rollout(H, thread):
    """The session's rollout file as text: every model input item (instructions, skill catalog, injected skills)."""
    fs = glob.glob(f'{H.home}/sessions/**/rollout-*{thread}.jsonl', recursive=True) if thread else []
    return open(fs[0]).read() if fs else ''


def said(H, thread):
    """Everything the model told the user in the session, whole (exec_run's final keeps only its last 1500 chars)."""
    out = []
    for line in rollout(H, thread).splitlines():
        p = json.loads(line).get('payload') or {}
        if p.get('type') == 'message' and p.get('role') == 'assistant':
            out.append(''.join(c.get('text', '') for c in p.get('content') or []))
    return '\n'.join(out)


def cells(out):
    """Root exec cell sources, in order."""
    src = []
    for f in sorted(glob.glob(f'{out}/trace/trace-*/trace.jsonl')):
        for line in open(f):
            try:
                p = json.loads(line).get('payload') or {}
            except ValueError:
                continue
            if p.get('type') == 'code_cell_started':
                src.append(p.get('source_js', ''))
    return src


def refine_runs(w):
    rs = []
    for f in sorted(glob.glob(f'{scratch.project_dir(w)}/wf_*/result.json')):
        r = json.load(open(f))
        d = os.path.dirname(f)
        st = json.load(open(d + '/refine.json')) if os.path.exists(d + '/refine.json') else {}
        rs.append({'runId': r['runId'], 'name': r.get('name'), 'status': r['status'], 'agents': r['counts']['agents'],
                   'outcome': (r.get('result') or {}).get('outcome'), 'error': r.get('error'), 'failures': r['failures'][:5],
                   'done': sorted(st.get('done', {})), 'reply': st.get('done', {}).get('reply.plan'),
                   'report': os.path.exists(d + '/refine.txt')})
    return rs


def repo_state(w):
    _, commits = M.sh(['git', 'rev-list', '--count', 'HEAD'], w)
    _, cached = M.sh(['git', 'diff', '--cached', '--name-only'], w)
    _, status = M.sh(['git', 'status', '--porcelain', '--untracked-files=all'], w)
    paths = [line[3:] for line in status.splitlines() if line.strip()]
    new = [line[3:] for line in status.splitlines() if line.startswith('??')]  # a report or scratch file the run left
    return {'commits': commits.strip(), 'staged': cached.split(), 'changed': paths,
            'stray': [p for p in new if not p.startswith(('tasktrack/', 'tests/')) and '__pycache__' not in p and not p.startswith('.pytest_cache')]}


def fresh(H, name):
    """A fresh work dir with no run dirs from an earlier live run (they are keyed by the work dir's path)."""
    w = H.fresh_work(name)
    shutil.rmtree(scratch.project_dir(w), ignore_errors=True)
    return w


def cli(w, out, *args):
    env = dict(os.environ, TASKTRACK_DB=out + '/t.db')
    return M.sh(['uv', 'run', '--no-project', '--python', '3.13', 'python', '-m', 'tasktrack.cli', *args], w, env)


def case_catalog(H):
    w = fresh(H, 'catalog')
    r = M.exec_run(H, 'catalog', 'Reply with the single word OK.', w, tmo=300)
    log = rollout(H, r['thread'])
    r['checks'] = {'ran': r['rc'] == 0 and '### Available skills' in log,  # the catalog exists (control: report 24)
                   'not_listed': 'codex-ultra:refine' not in log, 'no_body': SKILL_MARK not in log}
    return r


def case_full(H):
    w = fresh(H, 'full')
    out = f'{H.base}/runs/full'
    r = M.exec_run(H, 'full', FULL_TASK, w, tmo=3600)
    log, src, rs = rollout(H, r['thread']), cells(out), refine_runs(w)
    cli(w, out, 'add', 'alpha', '--tag', 'red')
    cli(w, out, 'add', 'beta', '--tag', 'blue')
    _, listed = cli(w, out, 'list', '--tag', 'red')
    _, listed0 = cli(w, out, 'list', '--page', '0', '--tag', 'red')
    trc, tout = M.sh(M.PYTEST, w)
    st = repo_state(w)
    r.update(runs=rs, cells=[s[:300] for s in src], repo=st, listed=listed[-300:], tests_tail=tout[-300:])
    r['checks'] = {
        'skill_injected': SKILL_MARK in log,
        'one_refine_run': len([x for x in rs if x['name'] == 'refine']) == 1,
        'completed': any(x['status'] in ('completed', 'degraded') and x['outcome'] in ('converged', 'open_after_3') for x in rs),
        'loader_cell': any('cxu.refine({' in s and s.startswith('const cxu = await new') for s in src),
        'no_main_cell': not any('cxu.main(' in s for s in src),
        'feature': any('alpha' in x and 'beta' not in x for x in (listed, listed0)),
        'tests_pass': trc == 0,
        'report_relayed': 'R1 n/c/o' in said(H, r['thread']),  # the report itself, not a summary of it
        'no_commit': st['commits'] == '1' and not st['staged'],
        'no_stray_files': not st['stray'],
    }
    return r


def case_stop(H):
    w = fresh(H, 'stop')
    out1, out2 = f'{H.base}/runs/stop1', f'{H.base}/runs/stop2'
    r1 = M.exec_run(H, 'stop1', STOP_TASK, w, tmo=2400)
    rs1, st1, src1 = refine_runs(w), repo_state(w), cells(out1)
    r2 = M.exec_run(H, 'stop2', ANSWER, w, resume=r1['thread'], tmo=3600) if r1['thread'] else {'rc': None, 'final': '', 'errors': ['no thread']}
    rs2, st2, src2 = refine_runs(w), repo_state(w), cells(out2)
    cli(w, out2, 'add', 'alpha', '--tag', 'red')
    ex = out2 + '/export.out'
    rc, eout = cli(w, out2, 'export', ex)
    try:
        exported = json.load(open(ex))
        is_json = isinstance(exported, list) and exported and exported[0].get('title') == 'alpha'
    except (OSError, ValueError, AttributeError, KeyError, IndexError):
        is_json = False
    trc, tout = M.sh(M.PYTEST, w)
    r = {'turn1': {k: r1.get(k) for k in ('rc', 'secs', 'thread', 'errors', 'final')}, 'runs1': rs1, 'repo1': st1, 'cells1': [s[:200] for s in src1],
         'turn2': {k: r2.get(k) for k in ('rc', 'secs', 'errors', 'final')}, 'runs2': rs2, 'repo2': st2, 'cells2': [s[:200] for s in src2],
         'export': eout[-300:], 'tests_tail': tout[-300:]}
    ref = [x for x in rs2 if x['name'] == 'refine']
    # The task says "ask me first". The model either starts the run, which stops to ask, or asks itself and starts the
    # run with the answer (3 of 6 live turns, report 24). Both ask the user before any edit; only the first tests the stop.
    stopped = any(x['status'] == 'awaiting_confirmation' for x in rs1)
    r['path'] = 'run_stopped' if stopped else 'model_asked'
    r['checks'] = {
        'turn1_no_edit': not st1['changed'],
        'turn1_asked': 'Q1 [' in said(H, r1['thread']) if stopped else not rs1 and 'JSON' in (r1.get('final') or ''),
        'completed': len(ref) == 1 and ref[0]['status'] in ('completed', 'degraded'),
        'report_relayed': said(H, r1['thread']).count('R1 n/c/o') >= (2 if stopped else 1),  # at the stop and at the end
        'json_export': rc == 0 and is_json,
        'tests_pass': trc == 0,
        'no_commit': st2['commits'] == '1' and not st2['staged'] and not st2['stray'],
    }
    if stopped:
        r['checks'].update({
            'turn1_did_not_resume_itself': sum('cxu.refine(' in s for s in src1) == 1,
            'turn2_resumed_same_run': any("runId: '" + ref[0]['runId'] in s for s in src2) if len(ref) == 1 else False,
            'reply_recorded': len(ref) == 1 and ref[0]['reply'] == ANSWER,
        })
    return r


CASES = {'catalog': case_catalog, 'full': case_full, 'stop': case_stop}


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if '--bin' in sys.argv:
        M.BIN = sys.argv[sys.argv.index('--bin') + 1]
    names = list(CASES) if which == 'all' else [which]
    H = M.Home('refine', names)
    os.unlink(f'{H.home}/{M.PDATA}/default')  # the mode stays off: the skill must work without it
    with ThreadPoolExecutor(len(names)) as ex:
        res = dict(zip(names, ex.map(lambda n: CASES[n](H), names)))
    ok = True
    for n, r in res.items():
        os.makedirs(f'{H.base}/runs/{n}', exist_ok=True)
        json.dump(r, open(f'{H.base}/runs/{n}/run.json', 'w'), indent=1)
        bad = [k for k, v in r['checks'].items() if not v]
        ok = ok and not bad
        path = f" [{r['path']}]" if 'path' in r else ''
        print(f"{n}{path}: {'PASS' if not bad else 'FAIL ' + ', '.join(bad)}  ({H.base}/runs/{n}/run.json)", flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
