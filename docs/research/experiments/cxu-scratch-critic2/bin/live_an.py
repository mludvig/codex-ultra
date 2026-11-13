# usage: python3 -I live_an.py RUNDIR   -> per root request: thread, tool names, exec default ms, mode-text roles
import json, sys, os, glob, re
R = sys.argv[1]
for T in sorted(glob.glob(R + '/trace/trace-*')):
    ev = [json.loads(l) for l in open(os.path.join(T, 'trace.jsonl'))]
    path = {}
    for e in ev:
        p = e['payload']; t = p.get('type')
        if t == 'thread_started':
            path[p['thread_id']] = p.get('agent_path')
        elif t == 'inference_started':
            req = json.load(open(os.path.join(T, p['request_payload']['path'])))
            names, dflt = [], None
            for tl in req.get('tools', []):
                names.append(tl.get('name') or tl.get('type'))
                m = re.search(r'Defaults to (\d+) ms', json.dumps(tl))
                if tl.get('name') == 'exec' and m: dflt = int(m.group(1))
            roles = [it.get('role') for it in req['input'] if 'codex-ultra mode is ON' in json.dumps(it)]
            users = [json.dumps(it)[:80] for it in req['input'] if it.get('role') == 'user']
            print(json.dumps({'trace': os.path.basename(T), 'thread': p['thread_id'][:13], 'path': path.get(p['thread_id']),
                              'model': req.get('model'), 'tools': names, 'exec_default_ms': dflt,
                              'mode_roles': roles, 'last_user': users[-1] if users else None}))
