# usage: python3 -I ksurv.py RUN...  -> per run: root requests, requests issued after a root compaction, and how many of
# ALL root requests carry the mode marker in input items / in tool descriptions / nowhere.
import json, sys, os, glob
S = '/tmp/cxu-scratch-codemode-runtime'
MARK = 'codex-ultra mode is ON'
for run in sys.argv[1:]:
    T = max(glob.glob(f'{S}/runs/{run}/trace/trace-*'), key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    path, n, post, inp, tl, none, seen_comp = {}, 0, 0, 0, 0, 0, False
    for l in open(os.path.join(T, 'trace.jsonl')):
        p = json.loads(l)['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'compaction_request_started' and path.get(p['thread_id']) == '/root': seen_comp = True
        elif t == 'inference_started' and path.get(p['thread_id']) == '/root':
            req = json.load(open(os.path.join(T, p['request_payload']['path'])))
            n += 1; post += seen_comp
            a = MARK in json.dumps(req.get('input', [])); b = MARK in json.dumps(req.get('tools', []))
            inp += a; tl += b; none += not (a or b)
    print(json.dumps({'run': run, 'root_reqs': n, 'reqs_after_a_compaction': post, 'mark_in_input': inp, 'mark_in_tools': tl, 'mark_nowhere': none}))
