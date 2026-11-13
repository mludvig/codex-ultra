# usage: python3 -I tok.py RUNDIR... -> root/child request counts and summed input tokens from rollout traces
import json, sys, os, glob
for R in sys.argv[1:]:
    tot = {'root': [0, 0], 'child': [0, 0]}
    for T in glob.glob(R + '/trace/trace-*'):
        path, st = {}, {}
        for l in open(T + '/trace.jsonl'):
            p = json.loads(l)['payload']; t = p.get('type')
            if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
            if t == 'inference_started': st[p['inference_call_id']] = p.get('thread_id')
            if t == 'inference_completed':
                r = json.load(open(os.path.join(T, p['response_payload']['path'])))
                k = 'root' if path.get(st.get(p['inference_call_id'])) == '/root' else 'child'
                tot[k][0] += 1; tot[k][1] += (r.get('token_usage') or {}).get('input_tokens') or 0
    print(os.path.basename(R), json.dumps(tot))
