# usage: python3 -I p3feat.py BIN LABEL
# P3 re-check on 0.168.0 (adapted from critic2 feat.py): stdio app-server on scratch home homes/<LABEL> built WITHOUT
# [features.code_mode]. Thread A, then append [features.code_mode] enabled=true + default yield, then thread B on the SAME
# process (no restart). Reports each thread's first-request tool list + exec default from the rollout trace. Config restored.
import json, subprocess, sys, time, os, threading, queue, glob, re
X = '/tmp/cxu-scratch-x-durability'
BIN, LABEL = sys.argv[1], sys.argv[2]; H = X + '/homes/' + LABEL; W = X + '/w/' + LABEL; OUT = X + '/runs/' + LABEL
subprocess.run(['rm', '-rf', H, W, OUT]); os.makedirs(W); os.makedirs(OUT + '/trace'); subprocess.run(['git', 'init', '-q', W])
subprocess.run(['python3', '-I', X + '/bin/mkhome.py', H], check=True)
open(H + '/hooks.json', 'w').write('{"hooks":{}}\n')
cfg = open(H + '/config.toml').read(); i = cfg.index('[features.code_mode]'); j = cfg.find('\n[', i + 1)
orig = cfg[:i] + (cfg[j + 1:] if j >= 0 else ''); open(H + '/config.toml', 'w').write(orig); assert '[features.code_mode]' not in orig and 'default_exec_yield' not in orig
env = dict(os.environ, CODEX_HOME=H, CODEX_ROLLOUT_TRACE_ROOT=OUT + '/trace')
p = subprocess.Popen([BIN, '-c', 'suppress_unstable_features_warning=true', 'app-server'], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=open(OUT + '/stderr.txt', 'w'), text=True, env=env, cwd=W)
q = queue.Queue(); log = open(OUT + '/rpc.jsonl', 'w')
def reader():
    for line in p.stdout:
        log.write(json.dumps({'t': time.time(), 'm': json.loads(line)}) + '\n'); log.flush(); q.put(json.loads(line))
    q.put(None)
threading.Thread(target=reader, daemon=True).start()
def send(o): p.stdin.write(json.dumps(o) + '\n'); p.stdin.flush()
def pump(until, want_id=None, want_method=None, tid=None):
    while time.time() < until:
        try: m = q.get(timeout=0.5)
        except queue.Empty: continue
        if m is None: return None
        if 'id' in m and 'method' in m: send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); continue
        if want_id is not None and m.get('id') == want_id: return m
        if want_method and m.get('method') == want_method and (tid is None or (m.get('params') or {}).get('threadId') == tid): return m
nid = [10]
def rpc(method, params, tmo=120):
    nid[0] += 1; send({'id': nid[0], 'method': method, 'params': params}); return pump(time.time() + tmo, nid[0])
tids = {}
def thread_turn(label):
    tid = rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']; tids[label] = tid
    rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': f'Reply with exactly: OK-{label}'}]})
    done = pump(time.time() + 300, None, 'turn/completed', tid); print('thread', label, tid, 'completed', bool(done), flush=True)
try:
    send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-x-durability', 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
    pump(time.time() + 60, 0); send({'method': 'initialized'})
    thread_turn('A')
    open(H + '/config.toml', 'w').write(orig + '\n[features.code_mode]\nenabled = true\ndefault_exec_yield_time_ms = 1800000\n'); print('edited config.toml', flush=True)
    thread_turn('B')
finally:
    open(H + '/config.toml', 'w').write(orig); p.stdin.close(); p.terminate(); p.wait(10); print('app-server exited', p.returncode, flush=True)
res = {}
for T in glob.glob(OUT + '/trace/trace-*'):
    for l in open(T + '/trace.jsonl'):
        e = json.loads(l); pl = e['payload']
        if pl.get('type') == 'inference_started' and pl['thread_id'] not in res:
            req = json.load(open(T + '/' + pl['request_payload']['path'])); names = [tl.get('name') or tl.get('type') for tl in req.get('tools', [])]
            d = [int(m.group(1)) for tl in req.get('tools', []) if tl.get('name') == 'exec' for m in [re.search(r'Defaults to (\d+) ms', json.dumps(tl))] if m]
            res[pl['thread_id']] = {'n_tools': len(names), 'exec': 'exec' in names, 'wait': 'wait' in names, 'exec_default_ms': d, 'tools': names}
warn = [json.loads(l)['m']['params'] for l in open(OUT + '/rpc.jsonl') if json.loads(l)['m'].get('method') == 'warning']
S = {lab: res.get(t) for lab, t in tids.items()}; S['warnings'] = [(w.get('threadId') == tids.get('B'), w.get('message', '')[:120]) for w in warn]
json.dump(S, open(OUT + '/summary.json', 'w')); print(json.dumps(S), flush=True)
