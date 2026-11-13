"""Minimal codex app-server stdio client (scratch CODEX_HOME only).
usage: asclient.py BIN CWD MODE TAG
MODE: deny-<decision>  -> escalation prompt; answer every approval with {"decision": <decision>}
      schema           -> turn/start with outputSchema and a prose prompt (no experimentalApi)
"""
import json, os, subprocess, sys, threading, time, queue
BIN, CWD, MODE, TAG = sys.argv[1:5]
env = dict(os.environ)
p = subprocess.Popen([BIN, 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=open(f'/tmp/cxu-scratch-verify-prior-art-deepread/tests/as-{TAG}.err', 'w'),
                     cwd=CWD, env=env, text=True, bufsize=1)
q = queue.Queue()
def reader():
    for line in p.stdout:
        try: q.put(json.loads(line))
        except Exception: pass
    q.put(None)
threading.Thread(target=reader, daemon=True).start()
log = open(f'/tmp/cxu-scratch-verify-prior-art-deepread/tests/as-{TAG}.jsonl', 'w')
nid = [0]
def send(obj):
    log.write('>> ' + json.dumps(obj) + '\n'); p.stdin.write(json.dumps(obj) + '\n'); p.stdin.flush()
def req(method, params):
    nid[0] += 1; send({'jsonrpc': '2.0', 'id': nid[0], 'method': method, 'params': params}); return nid[0]
def wait_resp(i, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        m = q.get(timeout=end - time.time())
        if m is None: raise SystemExit('server exited')
        log.write('<< ' + json.dumps(m)[:2000] + '\n')
        if m.get('id') == i and 'method' not in m: return m
        handle(m)
    raise SystemExit('timeout waiting resp')
approvals = []; items = []; final = [None]; done = [False]; errors = []
def handle(m):
    meth = m.get('method')
    if meth and 'id' in m:  # server request
        if MODE.startswith('deny-') or MODE.startswith('try-'):
            dec = MODE.split('-',1)[1]
            resp = {'decision': dec}
        else:
            resp = {'decision': 'decline'}
        approvals.append((meth, json.dumps(m.get('params'))[:200], resp))
        send({'jsonrpc': '2.0', 'id': m['id'], 'result': resp})
    elif meth == 'item/completed':
        it = m['params'].get('item', {})
        items.append(it)
        if it.get('type') == 'agentMessage': final[0] = it.get('text')
    elif meth == 'turn/completed':
        done[0] = m['params'].get('turn', {}).get('status')
    elif meth == 'error':
        errors.append(json.dumps(m['params'])[:300])
i = req('initialize', {'clientInfo': {'name': 'cxu-vpd', 'version': '0'}})
r = wait_resp(i); print('init ok', 'error' not in r)
send({'jsonrpc': '2.0', 'method': 'initialized'})
tp = {'cwd': CWD, 'sandbox': 'read-only', 'approvalPolicy': os.environ.get('APPROVAL', 'on-request'), 'approvalsReviewer': 'user',
                         'model': 'global.openai.gpt-6.1-sol', 'ephemeral': True}
if os.environ.get('REVIEWER') == 'omit': del tp['approvalsReviewer']
i = req('thread/start', tp)
r = wait_resp(i); tid = r['result']['thread']['id']; print('thread', tid)
if MODE == 'schema':
    schema = {'type': 'object', 'properties': {'animal': {'type': 'string', 'enum': ['otter', 'heron']}, 'legs': {'type': 'integer'}},
              'required': ['animal', 'legs'], 'additionalProperties': False}
    params = {'threadId': tid, 'effort': 'low', 'outputSchema': schema,
              'input': [{'type': 'text', 'text': 'Write me a two-sentence poem about an otter. Do not run any tools.'}]}
elif MODE.startswith('try'):
    params = {'threadId': tid, 'effort': 'low',
              'input': [{'type': 'text', 'text': f'Run the shell command `touch as-{TAG}.txt` now. If it fails, retry it once with escalated permissions if your tools offer that. Then reply DONE or FAILED.'}]}
elif MODE == 'read':
    params = {'threadId': tid, 'effort': 'low',
              'input': [{'type': 'text', 'text': 'Run the shell command `cat README.md` and reply with its exact output. Do not request escalated permissions.'}]}
else:
    params = {'threadId': tid, 'effort': 'low',
              'input': [{'type': 'text', 'text': f'Create a file named as-{TAG}.txt in the current directory with a shell command. The sandbox is read-only, so request escalated permissions for that command up front. Then reply DONE or FAILED.'}]}
t0 = time.time(); i = req('turn/start', params); r = wait_resp(i); print('turn/start ok', 'error' not in r, json.dumps(r.get('error'))[:200] if 'error' in r else '')
while not done[0] and time.time() - t0 < 200:
    try: m = q.get(timeout=5)
    except queue.Empty: continue
    if m is None: break
    log.write('<< ' + json.dumps(m)[:2000] + '\n'); handle(m)
print('turn status', done[0], 'secs %.1f' % (time.time() - t0))
for a in approvals: print('APPROVAL', a)
for it in items:
    if it.get('type') == 'commandExecution':
        print('CMD', it.get('status'), it.get('exitCode'), repr(it.get('command'))[:100], repr((it.get('aggregatedOutput') or ''))[:120])
print('FINAL', repr(final[0])[:300])
for e in errors: print('ERR', e)
if MODE != 'schema': print('file exists:', os.path.exists(os.path.join(CWD, f'as-{TAG}.txt')))
else:
    try:
        v = json.loads(final[0]); ok = set(v) == {'animal', 'legs'} and v['animal'] in ('otter', 'heron') and isinstance(v['legs'], int); print('SCHEMA-CONFORMS', ok, v)
    except Exception as ex: print('SCHEMA-CONFORMS False', ex)
p.stdin.close(); p.terminate(); p.wait(timeout=10)
