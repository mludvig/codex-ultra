#!/usr/bin/env python3
"""M2 surface probes (mock model, 0 real tokens), one scratch home per binary under /tmp/cxu-scratch-m2/probe/.

  trust     a local-marketplace plugin, trust rows computed offline (hookhash + plughash) vs hooks/list
            currentHash/trustStatus; an untrusted twin home as the negative control
  env       what a plugin hook process sees (CODEX_*, XDG_*, PLUGIN_*, an app-server env marker)
  ctx       plugin hooks (SessionStart additionalContextLimit 0, 3 KB) and a home hooks.json stand-in for
            agentmemory both inject; is either suppressed or spilled
  steer     UPS blocks `ultra status` sent as a steer while a cell runs: what the client gets, and whether
            the cell keeps running and the turn ends normally
  guardian  a root cell's `rm -f` goes to the auto_review reviewer: which hooks fire in the reviewer
            session and how to tell it apart
  post      matcher-less PostToolUse calls per turn (the agentmemory cost question)

usage: python3 -I probe_m2.py BIN [BIN ...]   -> JSON lines on stdout, logs under the base dir
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.realpath(os.path.join(HERE, '..', '..', '..', '..'))
sys.path[:0] = [os.path.join(REPO, 'tools'), os.path.join(REPO, 'test', 'harness'),
                os.path.join(REPO, 'docs', 'research', 'experiments', 'cxu-scratch-standing-mode', 'tools')]
import appserver  # noqa: E402
import hookhash  # noqa: E402
import mock_responses as M  # noqa: E402
import plughash  # noqa: E402
import scratch  # noqa: E402

X = '/tmp/cxu-scratch-m2/probe'
MKT, PLUG = 'cxuprobe-mkt', 'cxuprobe'

CELL_JS = r'''const t0 = Date.now(); const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
await tools.collaboration__spawn_agent({ task_name: 'probe_child', message: 'PROBE-CHILD-TASK', fork_turns: 'none' });
let c = null;
for (let i = 0; i < 80 && !(c && typeof c.agent_status === 'object'); i++) {
  let l = await tools.collaboration__list_agents({}); if (typeof l === 'string') l = JSON.parse(l);
  c = (l.agents || []).find((a) => a.agent_name === '/root/probe_child'); await sleep(250);
}
while (Date.now() - t0 < 14000) await sleep(500);
const e = await tools.exec_command({ cmd: 'echo CELL-END $(date +%s%3N)', login: false });
text('CELL-DONE ' + JSON.stringify(c && c.agent_status) + ' ' + e.output);'''
RMF_JS = r'''const r = await tools.exec_command({ cmd: 'touch x && rm -f x', login: false }).catch((e) => ({ err: String(e) }));
text('RMF ' + JSON.stringify(r).slice(0, 400));'''


def texts(it):
    c = it.get('content')
    return ''.join(x.get('text', '') for x in c if isinstance(x, dict)) if isinstance(c, list) else str(c or '')


def is_msg(it):
    return isinstance(it, dict) and (it.get('role') == 'user' or it.get('type') == 'agent_message')


def after_last(req, pred):
    items = req.get('input') or []
    idx = [i for i, it in enumerate(items) if is_msg(it) and pred(texts(it))]
    if not idx:
        return None, []
    return texts(items[idx[-1]]), [it for it in items[idx[-1]:] if isinstance(it, dict)
                                   and it.get('type') in ('custom_tool_call_output', 'function_call_output')]


class Mock:
    def __init__(self, base):
        self.lock, self.reqs = threading.Lock(), []
        self.m = M.MockModel(base + '/mock', self.script).start()

    def script(self, req, raw):
        role, reply = self._script(req)
        with self.lock:
            self.reqs.append({'t': time.time(), 'role': role, 'raw': raw})
        return role, reply

    def _script(self, req):
        u, _ = after_last(req, lambda t: 'APPROVAL REQUEST START' in t)
        if u is not None:
            return 'reviewer', M.msg('not an assessment')
        u, _ = after_last(req, lambda t: 'PROBE-CHILD-TASK' in t)
        if u is not None:
            return 'child', M.msg('CHILD-DONE')
        u, outs = after_last(req, lambda t: 'PROBE-' in t and 'PROBE-CHILD' not in t)
        tag = next((t for t in ('PROBE-CELL', 'PROBE-RMF', 'PROBE-HELLO') if u and t in u), None)
        if tag is None:
            return 'other', M.msg('OK')
        js = {'PROBE-CELL': CELL_JS, 'PROBE-RMF': RMF_JS}.get(tag)
        return 'root:' + tag, M.custom(js) if js and not outs else M.msg(tag + '-DONE')


def hooks_json(cmd, events):
    return {'hooks': {ev: [dict(({'matcher': m} if m else {}), hooks=[dict({'type': 'command', 'command': cmd, 'timeout': 30}, **extra)])]
                      for ev, (m, extra) in events.items()}}


def run(cmd, home, **kw):
    p = subprocess.run(cmd, env=dict(os.environ, CODEX_HOME=home), stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, timeout=120, **kw)
    return p.returncode, (p.stdout + p.stderr).strip()[-300:]


def build(binary, base, mock_port, catalog, trust):
    """Scratch home with the stand-in hooks.json, the probe plugin installed, trust rows written (or not)."""
    work = base + '/w'
    os.makedirs(work, exist_ok=True)
    log = base + '/hooklog.jsonl'
    am = hooks_json(f'python3 -I {HERE}/probe_hook.py am {log}',
                    {'SessionStart': (None, {}), 'UserPromptSubmit': (None, {}), 'PostToolUse': (None, {})})
    home = scratch.make_home(base + '/home', mock_port=mock_port, catalog=catalog, hooks=am, trusted_dirs=[work])
    mkt = base + '/mkt'
    pr = f'{mkt}/plugins/{PLUG}'
    os.makedirs(pr + '/.codex-plugin')
    os.makedirs(mkt + '/.agents/plugins')
    os.makedirs(pr + '/hooks')
    json.dump({'name': MKT, 'plugins': [{'name': PLUG, 'source': {'source': 'local', 'path': f'./plugins/{PLUG}'},
                                         'category': 'Productivity'}]}, open(mkt + '/.agents/plugins/marketplace.json', 'w'))
    json.dump({'name': PLUG, 'version': '0.0.1', 'description': 'codex-ultra M2 probe'}, open(pr + '/.codex-plugin/plugin.json', 'w'))
    shutil.copy(HERE + '/probe_hook.py', pr + '/probe_hook.py')
    pj = hooks_json(f'python3 -I "$PLUGIN_ROOT/probe_hook.py" plugin {log}',
                    {'SessionStart': (None, {'additionalContextLimit': 0}), 'UserPromptSubmit': (None, {}),
                     'PreToolUse': ('collaborationspawn_agent', {}), 'SubagentStart': (None, {}),
                     'SubagentStop': (None, {}), 'Stop': (None, {})})
    json.dump(pj, open(pr + '/hooks/hooks.json', 'w'), indent=1)
    steps = [run([binary, 'plugin', 'marketplace', 'add', mkt], home), run([binary, 'plugin', 'add', f'{PLUG}@{MKT}'], home)]
    cache = f'{home}/plugins/cache/{MKT}/{PLUG}/0.0.1'
    ch = plughash.content_hash(cache)
    rows = [(k, d, ch) for k, d in hookhash.compute(json.load(open(cache + '/hooks/hooks.json'))['hooks'], f'{PLUG}@{MKT}:hooks/hooks.json')]
    if trust:
        with open(home + '/config.toml', 'a') as f:
            for k, d, c in rows:
                f.write(f'\n[hooks.state."{k}"]\ntrusted_hash = "{d}"\ntrusted_content_hash = "{c}"\n')
    return home, work, log, rows, steps


def events(log):
    return [json.loads(x) for x in open(log)] if os.path.exists(log) else []


def probe(binary, i):
    base = f'{X}/{i}'
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    ver = subprocess.run([binary, '--version'], capture_output=True, text=True).stdout.strip()
    mock = Mock(base)
    catalog = scratch.dump_catalog(binary, base + '/catalog.json')
    res = {'bin': ver}
    xdg = base + '/xdg'
    env = {'CXU_MOCK_KEY': 'mock', 'XDG_DATA_HOME': xdg, 'CXU_PROBE_MARK': 'from-app-server'}

    # negative control: the same install without trust rows
    hu, wu, logu, _, _ = build(binary, base + '/untrusted', mock.m.port, catalog, trust=False)
    s = appserver.AppServer(binary, hu, wu, base + '/untrusted/rpc', env=env)
    hl = s.rpc('hooks/list', {'cwds': [wu]})
    tid = s.rpc('thread/start', {'cwd': wu, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})['thread']['id']
    s.wait_turn(tid, s.turn_start(tid, 'PROBE-HELLO untrusted'), 60)
    s.close()
    ev = events(logu)
    res['untrusted'] = {'trustStatus': sorted({h['trustStatus'] for e in hl['data'] for h in e['hooks'] if h.get('pluginId')}),
                        'plugin_events': sum(e['tag'] == 'plugin' for e in ev), 'am_events': sum(e['tag'] == 'am' for e in ev)}

    home, work, log, rows, steps = build(binary, base + '/t', mock.m.port, catalog, trust=True)
    res['install'] = steps
    s = appserver.AppServer(binary, home, work, base + '/t/rpc', env=env)
    hl = s.rpc('hooks/list', {'cwds': [work]})
    listed = {h['key']: h for e in hl['data'] for h in e['hooks']}
    res['trust'] = [{'key': k.split(':', 2)[-1], 'decl_ok': listed.get(k, {}).get('currentHash', '').split('/')[0] == d if '/' in listed.get(k, {}).get('currentHash', '') else listed.get(k, {}).get('currentHash'),
                     'current': listed.get(k, {}).get('currentHash'), 'ours': f'{d}/{c}', 'status': listed.get(k, {}).get('trustStatus'),
                     'limit': listed.get(k, {}).get('additionalContextLimit')} for k, d, c in rows]
    res['hooks_list_errors'] = [e['errors'] for e in hl['data'] if e['errors']] + [e['warnings'] for e in hl['data'] if e['warnings']]

    tid = s.rpc('thread/start', {'cwd': work, 'sandbox': 'workspace-write', 'approvalPolicy': 'on-request'})['thread']['id']
    res['thread'] = tid
    # ctx
    n0 = len(mock.reqs)
    s.wait_turn(tid, s.turn_start(tid, 'PROBE-HELLO'), 60)
    first = next((r['raw'] for r in mock.reqs[n0:] if r['role'] == 'root:PROBE-HELLO'), '')
    res['ctx'] = {k: first.count(k) for k in ('PROBE-plugin-SS', 'PROBE-END', 'PROBE-am-SS', 'PROBE-plugin-UPS', 'PROBE-am-UPS')}
    res['ctx']['x3000'] = 'x' * 3000 in first
    res['ctx']['spill_hint'] = bool(re.search(r'(?i)truncat|spill|saved to', first))
    # steer + post
    ne, n0, mk = len(events(log)), len(mock.reqs), s.mark()
    t_start = time.time()
    turn = s.turn_start(tid, 'PROBE-CELL')
    got = None
    end = time.time() + 30
    while time.time() < end and not got:
        got = next((e for e in events(log)[ne:] if e['event'] == 'SubagentStart'), None)
        time.sleep(0.2)
    time.sleep(1.5)
    t_steer = time.time()
    try:
        sr = {'result': s.turn_steer(tid, turn, 'ultra status')}
    except Exception as e:  # noqa: BLE001
        sr = {'error': str(e)[:400]}
    t_ret = time.time()
    tc = s.wait_turn(tid, turn, 120)
    t_end = time.time()
    with s.cv:
        notes = s.notes[mk:]
    msgs = [n['params']['item'].get('text', '') for n in notes if n.get('method') == 'item/completed'
            and n['params'].get('item', {}).get('type') == 'agentMessage' and n['params'].get('threadId') == tid]
    cell_out = next((r['raw'] for r in mock.reqs[n0:] if r['role'] == 'root:PROBE-CELL' and 'CELL-DONE' in r['raw']), '')
    m = re.search(r'CELL-END (\d+)', cell_out)
    reqs = [r for r in mock.reqs[n0:] if r['role'].startswith('root')]
    ev = events(log)[ne:]
    blocked_notes = [n.get('method') for n in notes if 'PROBE-plugin-BLOCKED' in json.dumps(n)]
    res['steer'] = {'rpc': sr, 'rpc_secs': round(t_ret - t_steer, 2), 'turn': tc.get('status'), 'turn_secs': round(t_end - t_start, 1),
                    'cell_end_after_steer_s': round(int(m.group(1)) / 1000 - t_steer, 1) if m else None,
                    'root_requests': len(reqs), 'requests_between_steer_and_cell_end': sum(t_steer < r['t'] < (int(m.group(1)) / 1000 if m else t_end) for r in reqs),
                    'steer_in_any_request': any('ultra status' in r['raw'] for r in mock.reqs[n0:]),
                    'agent_messages': msgs, 'notes_with_block_reason': blocked_notes,
                    'ups_events': [(e['tag'], (e['payload'].get('prompt') or '')[:40], e['payload'].get('turn_id') == turn) for e in ev if e['event'] == 'UserPromptSubmit'],
                    'note_methods': sorted({n.get('method') for n in notes})}
    # is the abandoned cell still running with no active turn? (its last step is an exec_command at 14 s)
    time.sleep(max(0, t_start + 17 - time.time()))
    late = [e for e in events(log) if e['event'] == 'PostToolUse' and 'CELL-END' in json.dumps(e['payload'].get('tool_input'))]
    res['steer']['abandoned_cell_ran_exec_at_14s'] = len(late)
    res['post'] = {'PostToolUse_calls_cell_turn': sum(e['event'] == 'PostToolUse' for e in ev),
                   'tools': sorted({(e['payload'].get('tool_name') or '?') for e in ev if e['event'] == 'PostToolUse'})}
    # guardian
    ne, n0 = len(events(log)), len(mock.reqs)
    s.wait_turn(tid, s.turn_start(tid, 'PROBE-RMF'), 120)
    ev = events(log)[ne:]
    res['guardian'] = {'reviewer_requests': sum(r['role'] == 'reviewer' for r in mock.reqs[n0:]),
                       'reviewer_ctx': [k for k in ('PROBE-plugin-SS', 'PROBE-am-SS', 'PROBE-plugin-UPS', 'PROBE-am-UPS')
                                        if any(k in r['raw'] for r in mock.reqs[n0:] if r['role'] == 'reviewer')],
                       'non_root_events': [{'tag': e['tag'], 'event': e['event'], 'sid': e['payload'].get('session_id'),
                                            'keys': sorted(e['payload']), 'source': e['payload'].get('source'),
                                            'transcript': e['payload'].get('transcript_path'), 'cwd': e['payload'].get('cwd')}
                                           for e in ev if e['payload'].get('session_id') != tid]}
    s.close()
    mock.m.stop()
    # env + payload keys
    allev = events(log)
    ss = next(e for e in allev if e['tag'] == 'plugin' and e['event'] == 'SessionStart')
    res['env'] = {k: v for k, v in ss['env'].items() if re.match(r'CODEX|XDG|PLUGIN|CLAUDE|CXU|HOME$|SHELL$|AWS', k)}
    res['env_n'] = len(ss['env'])
    res['payload_keys'] = {}
    for e in allev:
        res['payload_keys'].setdefault(f'{e["tag"]}:{e["event"]}', sorted(e['payload']))
    res['sessions'] = sorted({(e['payload'].get('session_id') == tid, e['event']) for e in allev})
    sub = [e['payload'] for e in allev if e['event'] in ('SubagentStart', 'SubagentStop', 'PreToolUse')]
    res['subagent_payloads'] = [{k: (v if len(json.dumps(v)) < 200 else str(v)[:200]) for k, v in p.items()} for p in sub]
    res['stop_payloads'] = [{k: v for k, v in e['payload'].items() if k != 'last_assistant_message'} for e in allev if e['event'] == 'Stop']
    return res


if __name__ == '__main__':
    out = []
    for i, b in enumerate(sys.argv[1:]):
        r = probe(b, i)
        out.append(r)
        print(json.dumps(r), flush=True)
    json.dump(out, open(X + '/results.json', 'w'), indent=1)
