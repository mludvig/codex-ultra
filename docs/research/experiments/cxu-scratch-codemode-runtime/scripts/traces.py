# usage: python3 -I traces.py RUN_TRACE_DIR [--root-only] [--items]
import json, sys, os, glob
root = sys.argv[1]; root_only = '--root-only' in sys.argv; show_items = '--items' in sys.argv
T = max(glob.glob(os.path.join(root, 'trace-*')), key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
path = {}
pend = {}
for e in ev:
    p = e['payload']; t = p.get('type')
    if t == 'thread_started':
        path[p['thread_id']] = p.get('agent_path')
    elif t in ('thread_resumed', 'thread_ended'):
        print(f"  {e['wall_time_unix_ms']%10**7:>8} {t} {path.get(p['thread_id'], p['thread_id'])} {p.get('status','')}")
    elif t == 'inference_started':
        pend[p['inference_call_id']] = (e, p)
    elif t == 'inference_completed':
        e0, p0 = pend.pop(p['inference_call_id'], (None, None))
        if p0 is None: continue
        ap = path.get(p0['thread_id'], p0['thread_id'])
        if root_only and ap != '/root': continue
        req = json.load(open(os.path.join(T, p0['request_payload']['path'])))
        resp = json.load(open(os.path.join(T, p['response_payload']['path'])))
        u = resp.get('token_usage') or (resp.get('response') or {}).get('usage') or {}
        inp = req.get('input', [])
        fa = sum(1 for it in inp if 'FINAL_ANSWER' in json.dumps(it))
        print(f"{e0['wall_time_unix_ms']%10**7:>8} {ap:<14} {req.get('model','')[-12:]:<12} eff={str((req.get('reasoning') or {}).get('effort')):<6} items={len(inp):<4} in={u.get('input_tokens')} cached={u.get('cached_input_tokens')} out={u.get('output_tokens')} final_answer_items={fa}")
        if show_items:
            for i, it in enumerate(inp):
                s = json.dumps(it)
                print(f"      [{i}] {it.get('type')}/{it.get('role','')} {len(s)}B {s[:160]}")
