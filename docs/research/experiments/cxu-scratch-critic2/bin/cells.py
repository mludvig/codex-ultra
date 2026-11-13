# usage: python3 -I cells.py RUN...   (RUN = dir name under runs/)
# Per run: root code cells (pragma, status of initial response, ms to initial response),
# root model calls (exec/wait/other), child count, exec tool description default, whether the
# mode text arrived as a developer message, whether children saw the mode text, hook log events.
import json, sys, os, glob, re, collections
C = '/tmp/cxu-scratch-critic2'


def trace_dir(run):
    ds = glob.glob(f'{C}/runs/{run}/trace/trace-*')
    return max(ds, key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))


def analyze(run):
    T = trace_dir(run)
    ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    path, started = {}, {}
    cells, init = {}, {}
    root_calls = []
    child_saw_mode, child_reqs = 0, 0
    first_root_req = None
    root_reqs = 0; root_in = 0
    raw_input = {}  # call_id -> raw model exec input (trace source_js has the pragma line stripped)
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started':
            path[p['thread_id']] = p.get('agent_path')
        elif t == 'code_cell_started' and path.get(e.get('thread_id')) == '/root':
            src = p.get('source_js', '')
            m = re.search(r'"yield_time_ms"\s*:\s*(\d+)', src.split('\n', 1)[0]) if src.startswith('// @exec') else None
            cells[p['runtime_cell_id']] = {'t0': e['wall_time_unix_ms'], 'wf': 'cxu.main(' in src, 'call_id': p.get('model_visible_call_id'),
                                           'pragma': int(m.group(1)) if m else None,
                                           'yield_control': 'yield_control' in src}
        elif t == 'code_cell_initial_response' and p.get('runtime_cell_id') in cells:
            c = cells[p['runtime_cell_id']]
            c['status'] = p.get('status'); c['ms'] = e['wall_time_unix_ms'] - c['t0']
        elif t == 'inference_started':
            started[p['inference_call_id']] = p
            ap = path.get(p['thread_id'])
            if ap == '/root':
                root_reqs += 1
                if first_root_req is None: first_root_req = p
            elif ap:
                child_reqs += 1
                try:
                    req = json.load(open(os.path.join(T, p['request_payload']['path'])))
                    if 'codex-ultra mode is ON' in json.dumps(req.get('input')): child_saw_mode += 1
                except Exception:
                    pass
        elif t == 'inference_completed':
            p0 = started.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
            root_in += (resp.get('token_usage') or {}).get('input_tokens') or 0
            for it in resp.get('output_items') or []:
                if it.get('type') == 'custom_tool_call':
                    root_calls.append((it.get('name'), it.get('input', '')))
                    raw_input[it.get('call_id')] = it.get('input', '')
                elif it.get('type') == 'function_call': root_calls.append((it.get('name'), it.get('arguments', '')))
    desc_default = dev_mode = None
    if first_root_req:
        req = json.load(open(os.path.join(T, first_root_req['request_payload']['path'])))
        for tl in req.get('tools', []):
            d = json.dumps(tl)
            m = re.search(r'Defaults to (\d+) ms', d)
            if tl.get('name') == 'exec' and m: desc_default = int(m.group(1))
        dev_mode = [it.get('role') for it in req['input'] if 'codex-ultra mode is ON' in json.dumps(it)]
    for c in cells.values():
        raw = raw_input.get(c.get('call_id'), '')
        m = re.search(r'"yield_time_ms"\s*:\s*(\d+)', raw.split('\n', 1)[0]) if raw.startswith('// @exec') else None
        c['pragma'] = int(m.group(1)) if m else None
    wf_cells = [c for c in cells.values() if c['wf']]
    nwf = [i for i, (n, x) in enumerate(root_calls) if n == 'exec' and 'cxu.main(' in x]
    after = root_calls[nwf[0] + 1:] if nwf else []
    kids = sum(1 for v in path.values() if v not in (None, '/root'))
    final = ''
    for l in open(f'{C}/runs/{run}/events.jsonl'):
        e = json.loads(l)
        if e.get('type') == 'item.completed' and e['item'].get('type') == 'agent_message': final = e['item']['text']
    return {'run': run, 'rc': open(f'{C}/runs/{run}/rc').read().strip(), 'secs': open(f'{C}/runs/{run}/secs').read().strip(),
            'desc_default_ms': desc_default, 'mode_text_roles_first_req': dev_mode,
            'cells': [[c.get('pragma'), c.get('status'), c.get('ms'), c['wf']] for c in cells.values()], 'wf_cells': len(wf_cells),
            'first_wf': ({k: wf_cells[0].get(k) for k in ('pragma', 'yield_control', 'status', 'ms')} if wf_cells else None),
            'all_wf_blocked': bool(wf_cells) and all(c.get('status') == 'completed' for c in wf_cells),
            'root_calls': dict(collections.Counter(n for n, _ in root_calls)),
            'calls_after_first_wf': dict(collections.Counter('wait' if n == 'wait' else ('wf' if 'cxu.main(' in x else ('steer' if re.search(r'collaboration__(send_message|followup_task)', x) else 'other')) for n, x in after)),
            'native_spawn_outside_runtime': sum(1 for n, x in root_calls if 'collaboration__spawn_agent' in x and 'cxu.main(' not in x),
            'children': kids, 'child_reqs': child_reqs, 'child_reqs_with_mode_text': child_saw_mode,
            'root_reqs': root_reqs, 'root_input_tokens': root_in, 'final_chars': len(final)}


if __name__ == '__main__':
    for r in sys.argv[1:]:
        try:
            print(json.dumps(analyze(r)))
        except Exception as ex:
            print(json.dumps({'run': r, 'error': repr(ex)}))
