# usage: python3 -I reqdiff.py RUNDIR_A THREADPREFIX_A RUNDIR_B THREADPREFIX_B -> compare exec tool + instructions of first root request
import json, sys, os, glob, hashlib
def first(R, pre):
    for T in glob.glob(R + '/trace/trace-*'):
        for l in open(T + '/trace.jsonl'):
            p = json.loads(l)['payload']
            if p.get('type') == 'inference_started' and p['thread_id'].startswith(pre):
                return json.load(open(os.path.join(T, p['request_payload']['path'])))
a, b = first(sys.argv[1], sys.argv[2]), first(sys.argv[3], sys.argv[4])
h = lambda x: hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()[:12]
for k in sorted(set(a) | set(b)):
    if k in ('input', 'tools'): continue
    print(k, 'same' if a.get(k) == b.get(k) else 'DIFF', len(json.dumps(a.get(k))), len(json.dumps(b.get(k))))
ta = {t.get('name') or t.get('type'): t for t in a['tools']}; tb = {t.get('name') or t.get('type'): t for t in b['tools']}
for n in sorted(set(ta) | set(tb)):
    print('tool', n, 'same' if ta.get(n) == tb.get(n) else 'DIFF', len(json.dumps(ta.get(n))), len(json.dumps(tb.get(n))))
dev = lambda r: [h(it) for it in r['input'] if it.get('role') == 'developer']
print('developer items', dev(a), dev(b))
for r in (a, b):
    print('---')
    for it in r['input']:
        if it.get('role') in ('developer', 'system'):
            s = json.dumps(it); print(it.get('role'), len(s), h(it), s[:150].replace('\\n', ' '))
