# usage: python3 -I p3as.py BIN HOME_LABEL RUN JSFILE [TMO_S]
# P3 re-checks on 0.168.0: stdio app-server (scratch CODEX_HOME = homes/HOME_LABEL, cwd = w/RUN fresh git repo),
# one thread, one turn asking the model to run JSFILE verbatim as one exec cell. Logs guardian reviews,
# guardianWarnings, client approval requests (declined), root turn status, final text, child/grandchild paths.
import glob, json, os, queue, subprocess, sys, threading, time
X = '/tmp/cxu-scratch-x-durability'
BIN, HL, RUN, JS = sys.argv[1:5]; TMO = float(sys.argv[5]) if len(sys.argv) > 5 else 600
H = X + '/homes/' + HL; W = X + '/w/' + RUN; OUT = X + '/runs/' + RUN
subprocess.run(['rm', '-rf', W, OUT]); os.makedirs(W); os.makedirs(OUT + '/trace')
subprocess.run('cd %s && git init -q && echo r > README.md && git add README.md && git -c user.email=x@y -c user.name=x commit -qm init' % W, shell=True, check=True)
env = dict(os.environ, CODEX_HOME=H, CODEX_ROLLOUT_TRACE_ROOT=OUT + '/trace', CXU_RUN=RUN)
p = subprocess.Popen([BIN, '-c', 'suppress_unstable_features_warning=true', 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=open(OUT + '/stderr.txt', 'w'), text=True, env=env, cwd=W)
q = queue.Queue(); log = open(OUT + '/rpc.jsonl', 'w'); T0 = time.time()
def reader():
    for line in p.stdout:
        m = json.loads(line); log.write(json.dumps({'t': time.time(), 'm': m}) + '\n'); log.flush(); q.put(m)
    q.put(None)
threading.Thread(target=reader, daemon=True).start()
def send(o): p.stdin.write(json.dumps(o) + '\n'); p.stdin.flush()
reqs, revs, warns = [], {}, []
def pump(until, want_id=None, pred=None):
    while time.time() < until:
        try: m = q.get(timeout=0.5)
        except queue.Empty: continue
        if m is None: return None
        if 'id' in m and 'method' in m:
            reqs.append((round(time.time() - T0, 1), m['method'], (m.get('params') or {}).get('threadId', '')[-6:]))
            send({'id': m['id'], 'result': {'decision': 'decline'}} if 'requestApproval' in m['method'] else {'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); continue
        meth = m.get('method', ''); pr = m.get('params') or {}
        if meth == 'item/autoApprovalReview/started': revs.setdefault(pr.get('reviewId'), {})['s'] = time.time()
        if meth == 'item/autoApprovalReview/completed':
            r = revs.setdefault(pr.get('reviewId'), {}); r['e'] = time.time(); r['status'] = json.dumps(pr.get('review', pr))[:200]; r['thread'] = pr.get('threadId', '')[-6:]
        if meth == 'guardianWarning' or meth.endswith('/warning'): warns.append((round(time.time() - T0, 1), pr.get('threadId', '')[-6:], json.dumps(pr)[:220]))
        if want_id is not None and m.get('id') == want_id: return m
        if pred and pred(m): return m
    return 'timeout'
nid = [10]
def rpc(method, params, tmo=120):
    nid[0] += 1; send({'id': nid[0], 'method': method, 'params': params}); return pump(time.time() + tmo, nid[0])
send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-x-durability-p3', 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
pump(time.time() + 60, 0); send({'method': 'initialized'})
src = open(JS).read().replace('__RUN__', RUN)
P = ("This is a tooling test. Call the `exec` tool exactly once, passing the following JavaScript source VERBATIM as its input (it is raw JavaScript, not markdown). "
     "If exec returns 'Script running with cell ID ...', call `wait` with that cell_id (yield_time_ms 60000) until it reports completed, failed or terminated. Then reply with the exact final output text of the cell.\n\n" + src)
tid = rpc('thread/start', {'cwd': W, 'sandbox': 'workspace-write', 'config': {'bypass_hook_trust': True}})['result']['thread']['id']
rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': P}]})
done = pump(time.time() + TMO, None, lambda m: m.get('method') == 'turn/completed' and (m.get('params') or {}).get('threadId') == tid)
st = done['params'].get('turn', {}).get('status') if isinstance(done, dict) else done
wall = round(time.time() - T0, 1)
time.sleep(2); p.stdin.close(); p.terminate()
try: p.wait(10)
except Exception: p.kill()
# cell output text(s) + final message from the root rollout
paths, cellouts, final = [], [], ''
for f in sorted(glob.glob(H + '/sessions/**/*.jsonl', recursive=True)):
    rows = [json.loads(x) for x in open(f) if x.strip()]
    meta = rows[0]['payload']
    if meta.get('session_id') != tid and meta.get('id') != tid: continue
    if meta.get('agent_path'): paths.append(meta['agent_path'])
    if meta.get('id') == tid:
        for o in rows:
            pl = o.get('payload', {})
            if pl.get('type') == 'custom_tool_call_output':
                out = pl.get('output'); cellouts.append((''.join(x.get('text', '') for x in out) if isinstance(out, list) else str(out))[:1500])
            if pl.get('type') == 'task_complete': final = (pl.get('last_agent_message') or '')[:1500]
lat = sorted(round((r['e'] - r['s']) * 1000) for r in revs.values() if 'e' in r and 's' in r)
summ = {'run': RUN, 'home': HL, 'tid': tid, 'status': st, 'wall': wall, 'agent_paths': sorted(paths),
        'grandchildren': sorted(x for x in paths if x.count('/') >= 3), 'reviews': len(revs),
        'review_status': [r.get('status', '')[:140] for r in revs.values()], 'review_ms': lat, 'client_requests': reqs,
        'warnings': warns, 'cell_out': cellouts, 'final': final}
json.dump(summ, open(OUT + '/summary.json', 'w'), indent=1)
print(json.dumps({k: summ[k] for k in ('run', 'status', 'wall', 'agent_paths', 'grandchildren', 'reviews', 'review_ms', 'client_requests')}))
print('warnings', len(warns)); [print('  ', w) for w in warns[:12]]
print('cell_out', [c[:700] for c in cellouts]); print('final', final[:600])
