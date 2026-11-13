# usage: python3 -I live.py BIN
# E-D: does a RUNNING app-server pick up config.toml / hooks.json edits for new threads?
# Phase A: thread A, turn 1 with the base home (no catalog, no code-mode default, log-only hooks).
# Edit: insert model_catalog_json + [features.code_mode] default_exec_yield_time_ms, switch hooks to inject mode text.
# Phase B: thread A turn 2 (same thread) and thread B turn 1 (new thread) on the SAME app-server process.
# Only scratch home /tmp/cxu-scratch-critic2/homes/live is touched; stdio app-server, no daemon socket.
import json, subprocess, sys, select, time, os
C = '/tmp/cxu-scratch-critic2'
H = C + '/homes/live'
BIN = sys.argv[1]
OUT = C + '/runs/live' + (sys.argv[2] if len(sys.argv) > 2 else '')
os.makedirs(OUT + '/trace', exist_ok=True)
W = C + '/w/log_P2'
env = dict(os.environ, CODEX_HOME=H, CODEX_ROLLOUT_TRACE_ROOT=OUT + '/trace')
p = subprocess.Popen([BIN, '--dangerously-bypass-hook-trust', '-c', 'suppress_unstable_features_warning=true', 'app-server'],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(OUT + '/stderr.txt', 'w'), text=True, env=env, cwd=W)
log = open(OUT + '/rpc.jsonl', 'w')
def send(o): p.stdin.write(json.dumps(o) + '\n'); p.stdin.flush()
def pump(until, want_id=None, want_method=None):
    while time.time() < until:
        r, _, _ = select.select([p.stdout], [], [], 1)
        if not r: continue
        line = p.stdout.readline()
        if not line: return None
        log.write(line); m = json.loads(line)
        if 'id' in m and 'method' in m:
            send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); continue
        if want_id is not None and m.get('id') == want_id: return m
        if want_method and m.get('method') == want_method: return m
    return None
nid = [10]
def rpc(method, params, tmo=120):
    nid[0] += 1; send({'id': nid[0], 'method': method, 'params': params}); return pump(time.time() + tmo, nid[0])
def turn(tid, text):
    r = rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': text}]})
    done = pump(time.time() + 300, None, 'turn/completed')
    print('turn', tid[:8], 'start_ok', bool(r and 'result' in r), 'completed', bool(done), flush=True)
send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-critic2', 'title': None, 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
pump(time.time() + 60, 0); send({'method': 'initialized'})
ta = rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']; print('thread A', ta, flush=True)
turn(ta, 'Reply with exactly: OK-A1')
# --- edit the scratch home while the app-server keeps running ---
cfg = open(H + '/config.toml').read()
cfg = f'model_catalog_json = "{C}/catalogs/cm.json"\n' + cfg + '\n[features.code_mode]\ndefault_exec_yield_time_ms = 1800000\n'
open(H + '/config.toml', 'w').write(cfg)
hj = open(H + '/hooks.json').read().replace('CXU_MODE= ', f'CXU_MODE={C}/mode/mode_hn.md ')
open(H + '/hooks.json', 'w').write(hj)
print('edited config.toml + hooks.json at', time.time(), flush=True)
turn(ta, 'Reply with exactly: OK-A2')
tb = rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']; print('thread B', tb, flush=True)
turn(tb, 'Reply with exactly: OK-B1')
p.stdin.close(); p.terminate(); p.wait(10)
print('app-server 1 exited', p.returncode, flush=True)
p = subprocess.Popen([BIN, '-c', 'suppress_unstable_features_warning=true', 'app-server'],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(OUT + '/stderr2.txt', 'w'), text=True, env=env, cwd=W)
send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-critic2', 'title': None, 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
pump(time.time() + 60, 0); send({'method': 'initialized'})
tc = rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']; print('thread C', tc, flush=True)
turn(tc, 'Reply with exactly: OK-C1')
cfg = open(H + '/config.toml').read().replace('default_exec_yield_time_ms = 1800000', 'default_exec_yield_time_ms = 600000')
open(H + '/config.toml', 'w').write(cfg); print('edited default yield -> 600000 at', time.time(), flush=True)
td = rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']; print('thread D', td, flush=True)
turn(td, 'Reply with exactly: OK-D1')
p.stdin.close(); p.terminate(); p.wait(10)
print('app-server 2 exited', p.returncode)
