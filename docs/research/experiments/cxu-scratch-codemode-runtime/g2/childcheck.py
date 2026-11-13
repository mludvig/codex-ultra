# usage: python3 -I childcheck.py RUN... -> per run: children that started a workflow (cxu.main/cxu.run) or called spawn_agent themselves
import json, sys, os, glob
for run in sys.argv[1:]:
    T = max(glob.glob(f'/tmp/cxu-scratch-codemode-runtime/runs/{run}/trace/trace-*'), key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    path, st, wf, sp, kids = {}, {}, set(), set(), set()
    for l in open(os.path.join(T, 'trace.jsonl')):
        e = json.loads(l); p = e['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started': st[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = st.get(p['inference_call_id']); ap = path.get(p0['thread_id']) if p0 else None
            if not ap or ap == '/root': continue
            kids.add(ap)
            for it in json.load(open(os.path.join(T, p['response_payload']['path']))).get('output_items') or []:
                x = str(it.get('input') or it.get('arguments') or '')
                if 'cxu.main(' in x or 'cxu.run(' in x: wf.add(ap)
                if 'spawn_agent' in x or it.get('name') == 'spawn_agent': sp.add(ap)
    print(run, 'children', len(kids), 'children_running_workflows', len(wf), 'children_spawning', len(sp))
