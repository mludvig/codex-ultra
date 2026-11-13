# usage: python3 -I roottok.py RUN...  -> per root inference: input_tokens (from response usage), plus FINAL_ANSWER count/chars in that request
import json, sys, os, glob
for run in sys.argv[1:]:
    root = f'/tmp/cxu-scratch-codemode-runtime/runs/{run}/trace'
    T = max(glob.glob(os.path.join(root, 'trace-*')), key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
    ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    path, st, rows = {}, {}, []
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started': path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started': st[p['inference_call_id']] = p
        elif t == 'inference_completed':
            p0 = st.get(p['inference_call_id'])
            if not p0 or path.get(p0['thread_id']) != '/root': continue
            resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
            req = json.load(open(os.path.join(T, p0['request_payload']['path'])))
            u = resp.get('token_usage') or (resp.get('response') or {}).get('usage') or {}
            fa = [it for it in req.get('input', []) if it.get('type') == 'agent_message' and 'FINAL_ANSWER' in json.dumps(it)]
            fac = sum(len(''.join(c.get('text', '') for c in it.get('content') or [] if isinstance(c, dict))) for it in fa)
            rows.append((u.get('input_tokens'), len(fa), fac))
    print(run, ' '.join(f'{a}[FA{b}/{c}c]' for a, b, c in rows))
