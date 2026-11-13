# usage: python3 -I score.py RUN_NAME...   (RUN_NAME like g2_bS_T05; workdir g2/w/bS_T05)
# Scores codex-ultra mode compliance from the root thread's model outputs (rollout trace) and the workdir journal.
import json, sys, os, glob, difflib, re
S = '/tmp/cxu-scratch-codemode-runtime'
SRC = open(S + '/proto/runtime.js').read()


def root_outputs(trace_root):
    """Yield (turn_idx, item) for every model output item of the /root thread, in order."""
    dirs = glob.glob(os.path.join(trace_root, 'trace-*'))
    if not dirs:
        return []
    T = max(dirs, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    path, started, out = {}, {}, []
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started':
            path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started':
            started[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = started.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root':
                continue
            resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
            for it in resp.get('output_items') or []:
                out.append(it)
    return out


def count_children(trace_root):
    dirs = glob.glob(os.path.join(trace_root, 'trace-*'))
    if not dirs: return 0
    T = max(dirs, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    n = 0
    for l in open(os.path.join(T, 'trace.jsonl')):
        if '"thread_started"' in l:
            p = json.loads(l)['payload']
            if p.get('type') == 'thread_started' and p.get('agent_path') not in (None, '/root'): n += 1
    return n


def child_finals(trace_root):
    """Last assistant message text per child thread (from the rollout trace)."""
    dirs = glob.glob(os.path.join(trace_root, 'trace-*'))
    if not dirs: return {}
    T = max(dirs, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    path, started, last = {}, {}, {}
    for l in open(os.path.join(T, 'trace.jsonl')):
        if '"thread_started"' not in l and '"inference_' not in l: continue
        p = json.loads(l)['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started': started[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = started.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) in (None, '/root'): continue
            try: resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
            except Exception: continue
            for it in resp.get('output_items') or []:
                if it.get('type') == 'message':
                    txt = ''.join(c.get('text', '') for c in it.get('content') or [])
                    if txt.strip(): last[path[p0['thread_id']]] = txt
    return last


def wf_cell_errors(trace_root):
    """First line of each 'Script failed' exec output in the root's last request (e.g. a corrupted paste)."""
    dirs = glob.glob(os.path.join(trace_root, 'trace-*'))
    T = max(dirs, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    path, last = {}, None
    for l in open(os.path.join(T, 'trace.jsonl')):
        p = json.loads(l)['payload']
        if p.get('type') == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        if p.get('type') == 'inference_started' and path.get(p['thread_id']) == '/root': last = p
    req = json.load(open(os.path.join(T, last['request_payload']['path'])))
    out = []
    for it in req['input']:
        if it.get('type') == 'custom_tool_call_output' and isinstance(it.get('output'), list):
            t = ''.join(c.get('text', '') for c in it['output'])
            if t.startswith('Script failed'): out.append(t.split('Script error:\n', 1)[-1].split('\n')[0][:160])
    return out


def wf_cell_cost(trace_root):
    """(chars, output_tokens) of the root response that emitted the first workflow cell."""
    dirs = glob.glob(os.path.join(trace_root, 'trace-*'))
    if not dirs: return None
    T = max(dirs, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    path, started = {}, {}
    for l in open(os.path.join(T, 'trace.jsonl')):
        p = json.loads(l)['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started': started[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = started.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
            for it in resp.get('output_items') or []:
                x = it.get('input', '') if it.get('type') == 'custom_tool_call' else ''
                if it.get('name') == 'exec' and ('cxu.main(' in x or 'cxu.run(' in x):
                    u = resp.get('token_usage') or {}
                    return [len(x), u.get('output_tokens')]
    return None


def root_usage(trace_root):
    """[root requests, sum input tokens, sum output tokens, max input tokens] over the root thread."""
    dirs = glob.glob(os.path.join(trace_root, 'trace-*'))
    if not dirs: return None
    T = max(dirs, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    path, started, n, si, so, mx = {}, {}, 0, 0, 0, 0
    for l in open(os.path.join(T, 'trace.jsonl')):
        if '"thread_started"' not in l and '"inference_' not in l: continue
        p = json.loads(l)['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started': started[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = started.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            u = (json.load(open(os.path.join(T, p['response_payload']['path']))).get('token_usage') or {})
            n += 1; si += u.get('input_tokens') or 0; so += u.get('output_tokens') or 0; mx = max(mx, u.get('input_tokens') or 0)
    return [n, si, so, mx]


def boot_kind(cell):
    if 'mcp__cxu__runtime_source' in cell: return 'c'
    if 'proto/runtime.js' in cell and '.constructor(' in cell: return 'b'
    if 'function frame(' in cell or 'sha256hex' in cell: return 'a'
    return '?'


def paste_fidelity(cell):
    i = cell.find('const cxu = await (async () => {')
    j = cell.rfind('})();', 0, cell.rfind('cxu.main(') if 'cxu.main(' in cell else len(cell))
    if i < 0 or j < 0: return None
    body = cell[i + len('const cxu = await (async () => {'):j].strip('\n')
    a, b = SRC.rstrip('\n').split('\n'), body.rstrip('\n').split('\n')
    diff = [l for l in difflib.unified_diff(a, b, lineterm='', n=0) if l[:1] in '+-' and l[:3] not in ('+++', '---')]
    return {'exact': body.strip() == SRC.strip(), 'src_lines': len(a), 'pasted_lines': len(b), 'diff_lines': len(diff), 'pasted_bytes': len(body)}


def score(run):
    R = f'{S}/runs/{run}'; arm_task = run[3:]; W = f'{S}/g2/w/{arm_task}'
    multi = run.startswith('g2K_')  # multi-turn session: workdir is shared, so count only journals this turn wrote
    if multi: W = f'{S}/g2/w/K' + run[4:].split('_t')[0]
    items = root_outputs(R + '/trace')
    calls = []
    for it in items:
        ty = it.get('type')
        if ty == 'custom_tool_call':
            calls.append((it.get('name'), it.get('input', '')))
        elif ty == 'function_call':
            calls.append(((it.get('namespace') or '') + ':' + it.get('name', ''), it.get('arguments', '')))
    wf_idx = [i for i, (n, x) in enumerate(calls) if n == 'exec' and ('cxu.main(' in x or 'cxu.run(' in x)]
    first_wf = calls[wf_idx[0]][1] if wf_idx else ''
    jset = set() if multi else set(glob.glob(W + '/.cxu/runs/*/journal.jsonl'))
    try:  # the model may pass a custom `dir`; find journals from the runtime's own exec_command writes
        for l in open(R + '/events.jsonl'):
            e = json.loads(l); it = e.get('item') or {}
            if it.get('type') == 'command_execution':
                for m in re.finditer(r">> '([^']+/journal\.jsonl)'", it.get('command', '')):
                    jp = m.group(1) if m.group(1).startswith('/') else os.path.join(W, m.group(1))
                    if not os.path.exists(jp):  # the root model sometimes moves the run dir away at the end (e.g. into mkdtemp)
                        rid = os.path.basename(os.path.dirname(jp))
                        alt = glob.glob(f'/tmp/*/{rid}/journal.jsonl') + glob.glob(f'/tmp/*/*/{rid}/journal.jsonl')
                        if alt: jp = alt[0]
                    if os.path.exists(jp): jset.add(os.path.normpath(jp))
    except FileNotFoundError:
        pass
    journals = sorted(jset)
    rj, rel = set(), 0  # result.json renames by the runtime (robust even if the root later deletes/moves the run dir)
    try:
        for l in open(R + '/events.jsonl'):
            e = json.loads(l); it = e.get('item') or {}
            if e.get('type') == 'item.completed' and it.get('type') == 'command_execution':
                c = it.get('command', '')
                rj.update(re.findall(r"mv -f '[^']*/(wf_[a-z0-9]+)/result\.json\.part[a-z0-9]+' ", c))
                if '.cxu' in c and re.search(r'shutil\.(move|rmtree)|\brm -r|\bmv\b(?! -f)', c): rel += 1
    except FileNotFoundError:
        pass
    started = results = 0; okruns = 0; outf = 0
    for j in journals:
        L = [json.loads(l) for l in open(j) if l.strip()]
        started += sum(1 for e in L if e.get('type') == 'started')
        results += sum(1 for e in L if e.get('type') == 'result')
        okruns += 1 if os.path.exists(os.path.join(os.path.dirname(j), 'result.json')) else 0
        outf += len(glob.glob(os.path.join(os.path.dirname(j), 'out', '*.out')))
    child_threads = count_children(R + '/trace')
    cf = child_finals(R + '/trace')
    native = [n for n, _ in calls if n.endswith('spawn_agent') or n.endswith('wait_agent')]
    skill_read = any('codex-ultra/SKILL.md' in x for _, x in calls)
    final = ''
    try:
        for l in open(R + '/events.jsonl'):
            e = json.loads(l)
            if e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message':
                final = e['item']['text']
    except FileNotFoundError:
        pass
    r = {
        'run': run, 'rc': open(R + '/rc').read().strip() if os.path.exists(R + '/rc') else None,
        'secs': open(R + '/secs').read().strip() if os.path.exists(R + '/secs') else None,
        'tool_calls': len(calls), 'pre_wf_calls': wf_idx[0] if wf_idx else None,
        'pre_wf_names': [n for n, _ in calls[:wf_idx[0]]] if wf_idx else [n for n, _ in calls][:8],
        'wf_cells': len(wf_idx), 'boot': boot_kind(first_wf) if wf_idx else None,
        'journals': len(journals), 'journal_dirs': sorted(set(os.path.dirname(os.path.dirname(j)) for j in journals)), 'runs_with_result': okruns, 'result_json_runs': len(rj), 'root_moved_or_deleted_cxu': rel, 'agents_started': started, 'agent_results': results, 'out_files': outf, 'native_spawn_calls': len(native), 'child_threads': child_threads, 'child_finals': len(cf), 'child_resultfile_finals': sum(1 for v in cf.values() if re.fullmatch(r'\s*RESULT_FILE \S+\s*', v)), 'child_final_max_chars': max((len(v) for v in cf.values()), default=0),
        'skill_read': skill_read, 'final_chars': len(final), 'wf_cell_cost': wf_cell_cost(R + '/trace') if wf_idx else None, 'root_usage': root_usage(R + '/trace'), 'yield_control': 'yield_control' in first_wf, 'resultFiles_flag': bool(re.search(r'resultFiles\s*:\s*true', first_wf)),
        'yield_ms': (lambda m: int(m.group(1)) if m else None)(re.search(r'"yield_time_ms"\s*:\s*(\d+)', first_wf)) if wf_idx else None,
        'wait_calls': sum(1 for n, _ in calls if n.endswith('wait')),
        'other_calls_after_wf': sum(1 for n, x in calls[wf_idx[0] + 1:] if not n.endswith('wait')) if wf_idx else None,
        'root_msgs_to_children': sum(1 for i, (n, x) in enumerate(calls) if i not in wf_idx and ('collaboration__send_message' in x or 'collaboration__followup_task' in x or n.endswith(':send_message') or n.endswith(':followup_task'))),
    }
    if wf_idx and r['boot'] == 'a':
        r['paste'] = [paste_fidelity(calls[i][1]) for i in wf_idx]
        r['wf_cell_errors'] = wf_cell_errors(R + '/trace')
    return r


if __name__ == '__main__':
    for run in sys.argv[1:]:
        print(json.dumps(score(run)))
