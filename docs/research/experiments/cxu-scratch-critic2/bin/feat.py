# usage: python3 -I feat.py BIN LABEL
# Feature-route pickup: stdio app-server on homes/feat (NO model catalog, no code mode). Thread A, then append
# [features.code_mode] enabled=true + default_exec_yield_time_ms to config.toml, then thread B on the SAME
# app-server process (no restart). Does B get the exec tool? Config is restored afterwards.
import json, subprocess, sys, time, os, threading, queue
C = '/tmp/cxu-scratch-critic2'; H = C + '/homes/feat'; W = C + '/w/log_P4'
BIN, LABEL = sys.argv[1], sys.argv[2]
OUT = C + '/runs/feat_' + LABEL; os.makedirs(OUT + '/trace', exist_ok=True)
orig = open(H + '/config.toml').read(); assert 'features.code_mode' not in orig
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
        if want_method and m.get('method') == want_method and (tid is None or m.get('params', {}).get('threadId') == tid): return m
nid = [10]
def rpc(method, params, tmo=120):
    nid[0] += 1; send({'id': nid[0], 'method': method, 'params': params}); return pump(time.time() + tmo, nid[0])
def thread_turn(label):
    tid = rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']
    rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': f'Reply with exactly: OK-{label}'}]})
    done = pump(time.time() + 300, None, 'turn/completed', tid); print('thread', label, tid, 'completed', bool(done), flush=True)
try:
    send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-critic2', 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
    pump(time.time() + 60, 0); send({'method': 'initialized'})
    thread_turn('A')
    open(H + '/config.toml', 'w').write(orig + '\n[features.code_mode]\nenabled = true\ndefault_exec_yield_time_ms = 1800000\n')
    print('edited config.toml', flush=True)
    thread_turn('B')
finally:
    open(H + '/config.toml', 'w').write(orig)
    p.stdin.close(); p.terminate(); p.wait(10); print('app-server exited', p.returncode, flush=True)
