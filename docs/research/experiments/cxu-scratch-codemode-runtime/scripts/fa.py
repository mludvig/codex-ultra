# usage: python3 -I fa.py RUN_TRACE_DIR  -> for each root request: FINAL_ANSWER item payload lengths and position relative to exec output
import json, sys, os, glob
root = sys.argv[1]
T = max(glob.glob(os.path.join(root, 'trace-*')), key=lambda d: os.path.getsize(os.path.join(d, 'trace.jsonl')))
ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
path = {}
for e in ev:
    p = e['payload']
    if p.get('type') == 'thread_started': path[p['thread_id']] = p.get('agent_path')
    if p.get('type') == 'inference_started' and path.get(p['thread_id']) == '/root':
        req = json.load(open(os.path.join(T, p['request_payload']['path'])))
        inp = req.get('input', [])
        out_idx = [i for i, it in enumerate(inp) if it.get('type') == 'custom_tool_call_output']
        fas = [(i, it) for i, it in enumerate(inp) if it.get('type') == 'agent_message']
        if not fas: continue
        texts = [it['content'][0]['text'] for _, it in fas]
        pay = [t.split('\nPayload:\n', 1)[1] if '\nPayload:\n' in t else t for t in texts]
        print('request items', len(inp), 'exec_output_idx', out_idx, 'agent_message idx', [i for i, _ in fas][:3], '...', 'n', len(fas))
        print('  payload chars', [len(x) for x in pay], 'header', repr(texts[0].split('\nPayload:\n')[0]))
        if len(sys.argv) > 2: open(sys.argv[2], 'w').write(pay[0])
