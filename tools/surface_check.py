#!/usr/bin/env python3
"""Contract probe: does this Codex binary still behave the way codex-ultra relies on? (ADRs 0015, 0017)

usage: python3 -I tools/surface_check.py --bin PATH [--bin PATH ...] [--out FILE]

Each binary runs two `codex exec` turns in fresh scratch homes under /tmp/cxu-scratch-surface/,
against a loopback mock model (tools/mock_responses.py) that scripts every tool call. The probe
therefore tests mechanics: tool surface, hook payloads and channels, rollout records and sandbox.
It says nothing about model behaviour, uses no credentials, and never touches ~/.codex.
Exit status 0 means every check passed on every binary.

Internal: `surface_check.py --hook LOG [--tag T]` is the probe hook command.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys
import time

ROOT_MARK, CHILD_MARK, FOLLOW_MARK = 'CXU-SURFACE-ROOT', 'CXU-SURFACE-CHILD', 'CXU-SURFACE-FOLLOWUP'
CTX = {'SessionStart': 'CXU-CTX-SESSIONSTART', 'UserPromptSubmit': 'CXU-CTX-UPS', 'SubagentStart': 'CXU-CTX-CHILD'}
STOP_REASON, LEVER_B = 'CXU-STOP-REASON', 'CXU-LEVER-B-DENY'
CHILD_TASK = 'cxu_probe_a1b2c3_1'
X = '/tmp/cxu-scratch-surface'


def hook_main(log, tag):
    """Probe hook: log the payload; inject markers; deny child spawns; block the first root Stop."""
    raw = sys.stdin.read()
    try:
        d = json.loads(raw)
    except ValueError:
        d = {'_raw': raw}
    d['_tag'], d['_t'] = tag, time.time()
    with open(log, 'a') as f:
        f.write(json.dumps(d) + '\n')
    ev, child = d.get('hook_event_name'), bool(d.get('agent_id'))
    out = {}
    if ev in CTX and (ev == 'SubagentStart' or not child):
        out['hookSpecificOutput'] = {'hookEventName': ev, 'additionalContext': CTX[ev]}
    elif ev == 'PreToolUse' and tag == 'spawn' and child:  # lever B (ADR 0007)
        out['hookSpecificOutput'] = {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                     'permissionDecisionReason': LEVER_B}
    elif ev == 'Stop' and not d.get('stop_hook_active'):
        out = {'decision': 'block', 'reason': STOP_REASON}
    if out:
        print(json.dumps(out))


ROOT_JS = r'''
const out = {};
out.globals = { performance: typeof performance, setTimeout: typeof setTimeout };
out.collab = Object.keys(tools).filter(k => k.startsWith('collaboration__')).sort();
const t0 = Date.now(); await new Promise(r => setTimeout(r, 200)); out.sleepMs = Date.now() - t0;
const sh = async cmd => { const r = await tools.exec_command({ cmd, login: false }); return String(r.output ?? JSON.stringify(r)); };
out.nested = await sh("echo CXU-ROOT-NESTED-314");
out.thread = (await sh("echo tid=$CODEX_THREAD_ID")).trim();
out.spawn = await tools.collaboration__spawn_agent({ task_name: "TASK", message: "CHILD_MARK: run the probe", fork_turns: "none" });
const poll = async pred => {
  for (let i = 0; i < 240; i++) {
    const la = await tools.collaboration__list_agents({});
    if ((la.agents || []).some(a => a.agent_name.includes("TASK") && pred(a.agent_status))) return la;
    await new Promise(r => setTimeout(r, 500));
  }
  return null;
};
out.list1 = await poll(s => s && typeof s === 'object' && 'completed' in s);
out.followup = await tools.collaboration__followup_task({ target: "TASK", message: "FOLLOW_MARK: reply again" });
out.list2 = await poll(s => s && typeof s === 'object' && /FOLLOWUP-DONE/.test(s.completed || ''));
text(JSON.stringify(out));
'''.replace('TASK', CHILD_TASK).replace('CHILD_MARK', CHILD_MARK).replace('FOLLOW_MARK', FOLLOW_MARK)

CHILD_JS = r'''
const o = {};
const sh = async cmd => { const r = await tools.exec_command({ cmd, login: false }); return String(r.output ?? JSON.stringify(r)); };
o.nested = await sh("echo CXU-CHILD-NESTED-551");
o.tmp = await sh("mkdir -p STATE && chmod 700 STATE && touch STATE/f && stat -c %a STATE && echo TMP-OK");
try {
  o.grand = await tools.collaboration__spawn_agent({ task_name: "cxu_grand_x", message: "CXU-SURFACE-GRAND", fork_turns: "none" });
} catch (e) { o.grand = 'threw: ' + String(e).slice(0, 300); }
text(JSON.stringify(o));
'''


def outputs(req):
    return [it for it in req.get('input') or [] if isinstance(it, dict)
            and it.get('type') in ('custom_tool_call_output', 'function_call_output')]


def script(req, raw):
    k = len(outputs(req))
    if ROOT_MARK in raw:
        if STOP_REASON in raw:
            return 'root', M.msg('ROOT-AFTER-STOP')
        return 'root', (M.custom(ROOT_JS) if k == 0 else M.msg('ROOT-FINAL'))
    if 'CXU-SURFACE-GRAND' in raw and CHILD_MARK not in raw:
        return 'grandchild', M.msg('GRAND-DONE')
    if CHILD_MARK in raw:
        if FOLLOW_MARK in raw:
            return 'child', M.msg('CHILD-FOLLOWUP-DONE')
        if k == 0:
            return 'child', M.custom(CHILD_JS.replace('STATE', STATE))
        if k == 1:
            return 'child', M.func('exec_command', {'cmd': 'echo CXU-CHILD-DIRECT-662', 'login': False})
        return 'child', M.msg('CHILD-DONE')
    return 'other', M.msg('OK')


def probe_hooks(log):
    me = os.path.abspath(__file__)
    h = lambda tag: {'type': 'command', 'command': f'python3 -I {me} --hook {log} --tag {tag}', 'timeout': 10}
    evs = ['SessionStart', 'UserPromptSubmit', 'SubagentStart', 'SubagentStop', 'Stop']
    hooks = {ev: [{'hooks': [h('log')]}] for ev in evs}
    hooks['PreToolUse'] = [{'matcher': 'collaborationspawn_agent', 'hooks': [h('spawn')]}, {'hooks': [h('log')]}]
    return {'hooks': hooks}


def run_exec(binary, home, work, prompt, logf):
    env = dict(os.environ, CODEX_HOME=home, CXU_MOCK_KEY='mock')
    cmd = [binary, 'exec', '--skip-git-repo-check', '-s', 'workspace-write', '--json', prompt]
    with open(logf + '.stdout', 'w') as so, open(logf + '.stderr', 'w') as se:
        p = subprocess.run(cmd, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=so, stderr=se, timeout=240)
    return p.returncode


def jsonl(path):
    out = []
    if os.path.exists(path):
        for line in open(path):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def find_dicts(obj, pred):
    if isinstance(obj, dict):
        if pred(obj):
            yield obj
        for v in obj.values():
            yield from find_dicts(v, pred)
    elif isinstance(obj, list):
        for v in obj:
            yield from find_dicts(v, pred)


def cell_json(reqs, prefix):
    """The JSON object a cell printed via text(), found in the tool outputs of later requests."""
    for r in reqs:
        for o in outputs(r['req']):
            txt = o.get('output')
            txt = ''.join(c.get('text', '') for c in txt if isinstance(c, dict)) if isinstance(txt, list) else str(txt)
            i = txt.find(prefix)
            if i >= 0:
                try:
                    return json.JSONDecoder().raw_decode(txt[i:])[0]
                except ValueError:
                    return {'_unparsed': txt[i:i + 500]}
    return {}


def check_binary(binary, label):
    global STATE
    base = f'{X}/{label}'
    subprocess.run(['rm', '-rf', base], check=True)
    work = f'{base}/w'
    os.makedirs(work)
    subprocess.run(['git', 'init', '-q', work], check=True)
    STATE = f'{base}/state-0700'
    catalog = S.dump_catalog(binary, f'{base}/catalog.json')
    version = subprocess.run([binary, '--version'], capture_output=True, text=True).stdout.strip()
    res = {'binary': binary, 'version': version, 'checks': {}}

    def ok(cid, passed, detail):
        res['checks'][cid] = {'pass': bool(passed), 'detail': detail}

    # Run A: trusted probe hooks, full scripted workflow.
    mock = M.MockModel(f'{base}/mockA', script).start()
    log = f'{base}/hooksA.jsonl'
    home = S.make_home(f'{base}/homeA', mock_port=mock.port, catalog=catalog, hooks=probe_hooks(log), trusted_dirs=[work])
    t0 = time.time()
    rc = run_exec(binary, home, work, f'{ROOT_MARK}: run the surface probe', f'{base}/execA')
    mock.stop()
    res['secsA'], res['rcA'] = round(time.time() - t0, 1), rc
    reqs = [json.load(open(p)) for p in sorted(glob.glob(f'{base}/mockA/req-*.json'))]
    roots = [r for r in reqs if r['role'] == 'root']
    childs = [r for r in reqs if r['role'] == 'child']
    hk = jsonl(log)
    by = lambda ev, **kw: [h for h in hk if h.get('hook_event_name') == ev and all(h.get(a) == b for a, b in kw.items())]

    tools0 = roots[0]['req'].get('tools', []) if roots else []
    exec_t = next((t for t in tools0 if t.get('name') == 'exec'), {})
    ok('code_mode_exec_tool', exec_t.get('type') == 'custom' and 'Defaults to 1800000 ms' in exec_t.get('description', ''),
       'exec custom tool with the 1800000 ms default yield' if exec_t else f'tools: {[t.get("name") for t in tools0]}')
    ns = next((t for t in tools0 if t.get('name') == 'collaboration'), {})
    names = sorted(t.get('name') for t in ns.get('tools', []))
    need = {'followup_task', 'interrupt_agent', 'list_agents', 'send_message', 'spawn_agent'}
    ok('collaboration_namespace', need <= set(names), f'namespace tools: {names}')
    fl = subprocess.run([binary, 'features', 'list'], env=dict(os.environ, CODEX_HOME=home), capture_output=True, text=True).stdout
    feats = {m[0]: (m[1], m[2]) for m in re.findall(r'(?m)^(\w+)\s+(\S.*?\S)\s+(true|false)\s*$', fl)}
    used = ('code_mode', 'multi_agent_v2', 'hooks', 'plugins')
    ok('feature_stages', all(feats.get(f, ('', ''))[1] == 'true' and feats[f][0] != 'removed' for f in used),
       '; '.join(f'{f}={feats.get(f)}' for f in used + ('instant_interrupt', 'multi_agent')))

    cell = cell_json(roots, '{"globals"')
    g = cell.get('globals', {})
    ok('cell_timers', g.get('setTimeout') == 'function' and cell.get('sleepMs', 0) >= 150,
       f'globals={g} (the runtime must not rely on performance); 200 ms sleep took {cell.get("sleepMs")} ms')
    ok('cell_collab_tools', {'collaboration__' + n for n in need} <= set(cell.get('collab', [])), f'{cell.get("collab")}')

    root_ss = by('SessionStart', _tag='log')
    root_sid = next((h.get('session_id') for h in root_ss if not h.get('agent_id')), None)
    bash = [h for h in by('PreToolUse', _tag='log') if h.get('tool_name') == 'Bash' and not h.get('agent_id')]
    ok('pretool_bash_payload', bash and all(set(h.get('tool_input', {})) == {'command'} for h in bash)
       and any('CXU-ROOT-NESTED-314' in h['tool_input']['command'] for h in bash),
       f'{len(bash)} root Bash PreToolUse; tool_input keys {[sorted(h.get("tool_input", {})) for h in bash][:2]}')
    ok('codex_thread_id', root_sid and cell.get('thread') == f'tid={root_sid}', f'{cell.get("thread")} vs session {root_sid}')
    rs = [h for h in by('PreToolUse', _tag='spawn') if not h.get('agent_id')]
    ti = rs[0].get('tool_input', {}) if rs else {}
    ok('pretool_root_spawn', len(rs) == 1 and ti.get('task_name') == CHILD_TASK and ti.get('fork_turns') == 'none' and 'message' in ti,
       f'matcher collaborationspawn_agent fired {len(rs)}x for the root; tool_input keys {sorted(ti)}')
    l1 = (cell.get('list1') or {}).get('agents', [])
    st = next((a.get('agent_status') for a in l1 if CHILD_TASK in a.get('agent_name', '')), None)
    ok('list_agents_shape', isinstance(st, dict) and st.get('completed') == 'CHILD-DONE',
       f'list1={json.dumps(l1)[:300]}')

    sa = by('SubagentStart')
    stop = by('SubagentStop')
    tp = stop[0].get('agent_transcript_path') if stop else None
    roll = jsonl(tp) if tp else []
    meta = next((r.get('payload', {}) for r in roll if r.get('type') == 'session_meta'), {})
    ok('subagent_start', len(sa) == 1 and sa[0].get('agent_id') and str(meta.get('agent_path', '')).endswith(CHILD_TASK),
       f'{len(sa)} SubagentStart; agent_id={sa[0].get("agent_id") if sa else None}; rollout agent_path={meta.get("agent_path")}')
    fields = {'agent_id', 'agent_type', 'agent_transcript_path', 'last_assistant_message', 'stop_hook_active'}
    ok('subagent_stop_fields', stop and fields <= set(stop[0]) and tp and os.path.exists(tp),
       f'{len(stop)} SubagentStop; agent_type={stop[0].get("agent_type") if stop else None}; missing {sorted(fields - set(stop[0])) if stop else "all"}')

    raw_child = ''.join(json.dumps(r['req']) for r in childs)
    raw_root = json.dumps(roots[0]['req']) if roots else ''
    ok('hook_context_channels', CTX['SessionStart'] in raw_root and CTX['UserPromptSubmit'] in raw_root
       and CTX['SubagentStart'] in raw_child,
       f"root: SS={CTX['SessionStart'] in raw_root} UPS={CTX['UserPromptSubmit'] in raw_root}; child: SubagentStart={CTX['SubagentStart'] in raw_child}")
    ok('no_root_text_in_child', childs and CTX['SessionStart'] not in raw_child and CTX['UserPromptSubmit'] not in raw_child,
       f'{len(childs)} child requests; root hook events seen for the child: '
       f'{sorted({h.get("hook_event_name") for h in hk if h.get("agent_id") and h.get("hook_event_name") in ("SessionStart", "UserPromptSubmit")})}')

    ctmp = cell_json(childs, '{"nested"')
    cs = [h for h in by('PreToolUse', _tag='spawn') if h.get('agent_id')]
    grand = [r for r in reqs if r['role'] == 'grandchild']
    ok('lever_b_child_spawn', len(cs) == 1 and not grand and len(sa) == 1,
       f'child spawn PreToolUse with agent_id: {len(cs)}; grandchild requests {len(grand)}; SubagentStart {len(sa)}; '
       f'child saw: {str(ctmp.get("grand"))[:160]}')

    ce = list(find_dicts(roll, lambda d: 'CXU-CHILD-NESTED-551' in str(d.get('aggregated_output', ''))))
    c0 = ce[0] if ce else {}
    ok('command_execution_record', c0.get('exit_code') == 0 and isinstance(c0.get('command'), list)
       and c0['command'][:2] == ['/bin/bash', '-c'] and 'CXU-CHILD-NESTED-551' in c0['command'][-1],
       f'{len(ce)} record(s); keys {sorted(c0)[:12]}; command={c0.get("command")}')
    ok('child_tmp_0700', 'TMP-OK' in str(ctmp.get('tmp')) and '700' in str(ctmp.get('tmp')), f'{str(ctmp.get("tmp"))[:200]}')

    l2 = (cell.get('list2') or {}).get('agents', [])
    ok('followup_task', any(CHILD_TASK in a.get('agent_name', '') and 'FOLLOWUP-DONE' in str(a.get('agent_status')) for a in l2),
       f'followup={cell.get("followup")}; list2={json.dumps(l2)[:200]}')
    stops = by('Stop')
    final = open(f'{base}/execA.stdout').read()
    ok('stop_block_once', len(stops) == 2 and not stops[0].get('stop_hook_active') and stops[1].get('stop_hook_active')
       and any(STOP_REASON in json.dumps(r['req']) for r in roots) and 'ROOT-AFTER-STOP' in final,
       f'{len(stops)} Stop events; stop_hook_active={[s.get("stop_hook_active") for s in stops]}; '
       f'reason fed back={any(STOP_REASON in json.dumps(r["req"]) for r in roots)}; final ROOT-AFTER-STOP={"ROOT-AFTER-STOP" in final}')

    # Run B: same hooks without trust rows. Untrusted hooks must not run.
    mockb = M.MockModel(f'{base}/mockB', lambda req, raw: ('root', M.msg('UNTRUSTED-FINAL'))).start()
    logb = f'{base}/hooksB.jsonl'
    homeb = S.make_home(f'{base}/homeB', mock_port=mockb.port, catalog=catalog, hooks=probe_hooks(logb), trust_hooks=False, trusted_dirs=[work])
    rcb = run_exec(binary, homeb, work, f'{ROOT_MARK}-B: untrusted control', f'{base}/execB')
    mockb.stop()
    ok('untrusted_hooks_inert', rcb == 0 and not os.path.exists(logb) and hk,
       f'untrusted: rc={rcb}, hook log exists={os.path.exists(logb)}; trusted run fired {len(hk)} hooks')
    res['rcB'] = rcb
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--bin', action='append', default=[])
    ap.add_argument('--out', default=f'{X}/results.json')
    ap.add_argument('--hook')
    ap.add_argument('--tag', default='log')
    a = ap.parse_args()
    if a.hook:
        return hook_main(a.hook, a.tag)
    assert a.bin, '--bin is required'
    results, all_ok = [], True
    for i, b in enumerate(a.bin):
        label = re.sub(r'[^A-Za-z0-9.]+', '-', subprocess.run([b, '--version'], capture_output=True, text=True).stdout.strip()) + f'-{i}'
        r = check_binary(b, label)
        results.append(r)
        print(f'\n== {r["version"]}  ({b})  run A {r["secsA"]}s rc={r["rcA"]}')
        for cid, c in r['checks'].items():
            all_ok &= c['pass']
            print(f'  {"PASS" if c["pass"] else "FAIL"}  {cid:26s} {" ".join(str(c["detail"]).split())}')
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(results, open(a.out, 'w'), indent=1)
    print(f'\n{"ALL PASS" if all_ok else "FAILURES"}; results in {a.out}')
    return 0 if all_ok else 1


if __name__ == '__main__':
    if '--hook' not in sys.argv:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import mock_responses as M  # noqa: E402
        import scratch as S  # noqa: E402
    sys.exit(main())
