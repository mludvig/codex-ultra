# usage: python3 -I yieldcheck.py RUN...  -> for the root's first workflow cell: pragma yield, yield_control in source,
# initial response status (yielded/completed) and ms from cell start to initial response, and what the cell did just before.
import json, sys, os, glob, re
S = '/tmp/cxu-scratch-codemode-runtime'
for run in sys.argv[1:]:
    T = max(glob.glob(f'{S}/runs/{run}/trace/trace-*'), key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    path = {}
    for e in ev:
        p = e['payload']
        if p.get('type') == 'thread_started': path[p['thread_id']] = p.get('agent_path')
    start = None; out = None
    for i, e in enumerate(ev):
        p = e['payload']
        if path.get(e.get('thread_id')) != '/root': continue
        if p.get('type') == 'code_cell_started' and start is None and ('cxu.main(' in p.get('source_js', '') or 'cxu.run(' in p.get('source_js', '')):
            start = (e['wall_time_unix_ms'], p['runtime_cell_id'], p['model_visible_call_id'], p['source_js'], i)
        elif start and p.get('type') == 'code_cell_initial_response' and p.get('runtime_cell_id') == start[1]:
            prev = [x['payload'] for x in ev[start[4]:i] if x['payload'].get('type') == 'tool_call_started' and (x['payload'].get('requester') or {}).get('runtime_cell_id') == start[1]]
            out = {'run': run, 'status': p['status'], 'ms_to_initial': e['wall_time_unix_ms'] - start[0], 'yield_control_in_src': 'yield_control' in start[3],
                   'nested_calls_before': len(prev), 'last_nested_kind': (prev[-1].get('kind') or {}).get('type') if prev else None}
            break
    if out is None: out = {'run': run, 'status': None}
    # pragma from the model's custom_tool_call input
    for f in sorted(glob.glob(os.path.join(T, 'payloads', '*.json')), key=lambda f: int(os.path.basename(f)[:-5])):
        pass
    print(json.dumps(out))
