import json, sys, os, glob
# usage: dump_inputs.py <bundle_dir> [maxchars]
b = sys.argv[1]; mx = int(sys.argv[2]) if len(sys.argv) > 2 else 600
files = sorted(glob.glob(os.path.join(b, 'payloads', '*.json')), key=lambda p: int(os.path.basename(p).split('.')[0]))
for f in files:
    try:
        d = json.load(open(f))
    except Exception as e:
        continue
    body = d.get('body', d) if isinstance(d, dict) else d
    if not isinstance(body, dict):
        continue
    if 'input' in body and 'tools' in body:
        print('=== REQUEST', os.path.basename(f), 'model=', body.get('model'), 'reasoning=', body.get('reasoning'))
        for it in body['input']:
            t = it.get('type'); r = it.get('role')
            if t == 'message':
                txt = ' | '.join(c.get('text', '') for c in it.get('content', []) if isinstance(c, dict))
                print(f'  [{r} message] {txt[:mx]!r}')
            elif t in ('function_call',):
                print(f'  [function_call {it.get("namespace","")}{"." if it.get("namespace") else ""}{it.get("name")}] {str(it.get("arguments"))[:mx]}')
            elif t in ('function_call_output',):
                print(f'  [function_call_output] {str(it.get("output"))[:mx]}')
            else:
                print(f'  [{t}] {json.dumps(it)[:200]}')
    else:
        keys = list(body.keys())[:8]
        print('--- payload', os.path.basename(f), 'keys=', keys)
