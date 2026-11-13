# usage: python3 -I steer.py BIN LABEL on|off
# E-G2 (variant of steer.py): does a steer preempt a long WAIT on a yielded cell? Original E-G text: does a user steer (turn/steer) arriving while a pragma-less exec cell is BLOCKED under a long
# configured default yield (homes/live: default_exec_yield_time_ms=600000) preempt the cell (yield early)?
# Arm 'off' disables features.instant_interrupt for the thread. Stdio app-server, scratch home only.
import json, subprocess, sys, time, os, threading, queue
C = '/tmp/cxu-scratch-critic2'; H = C + '/homes/live'; W = C + '/w/log_P2'
BIN, LABEL, II = sys.argv[1], sys.argv[2], sys.argv[3]
OUT = C + '/runs/steerw_' + LABEL; os.makedirs(OUT + '/trace', exist_ok=True)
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
def pump(until, want_id=None, want_method=None):
    while time.time() < until:
        try: m = q.get(timeout=0.5)
        except queue.Empty: continue
        if m is None: return None
        if 'id' in m and 'method' in m: send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); continue
        if want_id is not None and m.get('id') == want_id: return m
        if want_method and m.get('method') == want_method: return m
nid = [10]
def rpc(method, params, tmo=120):
    nid[0] += 1; send({'id': nid[0], 'method': method, 'params': params}); return pump(time.time() + tmo, nid[0])
send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-critic2', 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
pump(time.time() + 60, 0); send({'method': 'initialized'})
cfg = {'bypass_hook_trust': True}
if II == 'off': cfg['features.instant_interrupt'] = False
tid = rpc('thread/start', {'cwd': W, 'config': cfg})['result']['thread']['id']
prompt = ('Without starting any workflow or sub-agents: start exactly one exec cell whose FIRST line is the pragma '
          '`// @exec: {"yield_time_ms": 2000}` and which does `await new Promise(r => setTimeout(r, 120000))` and then runs '
          '`echo steer-cell-done` through tools.exec_command. When it yields, call wait on that cell with yield_time_ms 600000. '
          'Then tell me what it printed.')
r = rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': prompt}]}); turn_id = r['result']['turn']['id']
t_start = time.time(); print('turn started', turn_id, flush=True)
pump(time.time() + 40)  # cell yields at ~2 s; the model's long wait should be in progress
t_steer = time.time()
s = rpc('turn/steer', {'threadId': tid, 'expectedTurnId': turn_id,
                       'input': [{'type': 'text', 'text': 'Steer: also include the word BANANA in your final answer.'}]})
print('steer sent at +%.1fs response %s' % (t_steer - t_start, json.dumps(s)[:160]), flush=True)
done = pump(time.time() + 400, None, 'turn/completed')  # no children here, so no threadId filter needed
print('turn completed', bool(done), 'at +%.1fs' % (time.time() - t_start), flush=True)
json.dump({'t_start': t_start, 't_steer': t_steer, 't_done': time.time(), 'thread': tid}, open(OUT + '/times.json', 'w'))
p.stdin.close(); p.terminate(); p.wait(10); print('app-server exited', p.returncode, flush=True)
