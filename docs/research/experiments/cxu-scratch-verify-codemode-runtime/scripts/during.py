# python3 -I during.py RUN... -> root tool calls issued while the first workflow cell was still running (excluding wait)
import json, sys, os, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tr
V = '/tmp/cxu-scratch-verify-codemode-runtime'
for run in sys.argv[1:]:
    rd = run if run.startswith('/') else os.path.join(V, 'runs', run)
    s = tr.summarize(rd); T, ev = tr.load(rd)
    if not s['wf_cells']: print(os.path.basename(rd), 'no wf'); continue
    cid = s['wf_cells'][0]['id']; t0 = t1 = None; path = {}; st = {}
    for e in ev:
        p = e['payload']
        if p.get('type') == 'code_cell_started' and p.get('runtime_cell_id') == cid and t0 is None: t0 = e['wall_time_unix_ms']
        if p.get('type') == 'code_cell_ended' and p.get('runtime_cell_id') == cid: t1 = e['wall_time_unix_ms']
    c = collections.Counter()
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started': st[p['inference_call_id']] = p
        elif t == 'inference_completed' and t0 and t1 and t0 < e['wall_time_unix_ms'] < t1:
            p0 = st.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            resp = tr.jl(T, p['response_payload']['path']) or {}
            for it in resp.get('output_items', []):
                if it.get('type') in ('function_call', 'custom_tool_call'):
                    nm = (it.get('namespace') or '') + ':' + it.get('name', '')
                    if 'wait' in nm: c['wait'] += 1
                    else: c[nm] += 1
    print(os.path.basename(rd), 'wf_secs', round((t1 - t0) / 1000) if t0 and t1 else None, dict(c))
