# usage: python3 -I steer.py HOME LABEL TASK WORKDIR STEER_AT_S|none
# Adapted from /tmp/cxu-scratch-critic2/bin/steer_wf.py: stdio app-server (0.168.0) on a scratch home,
# feature-route code mode (no catalog), thread/start config bypass_hook_trust. turn/start TASK; at +STEER_AT_S
# send turn/steer (critic2's BANANA steer text); wait for the ROOT thread's turn/completed (children emit
# turn/completed on the same connection). 'none' = unsteered control through the same harness.
import json, subprocess, sys, time, os, threading, queue
X = '/tmp/cxu-scratch-x-modebehaviour'
B3 = '/home/mludvig/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin/codex'
HOME, LABEL, TASK, WN, AT = sys.argv[1:6]
H = f'{X}/homes/{HOME}'; W = f'{X}/w/{WN}'; OUT = f'{X}/runs/{LABEL}'
STEER = 'Steer: also include the word BANANA and the number of sub-agents the workflow ran in your final answer.'
subprocess.run(['rm', '-rf', W, OUT]); subprocess.run(['git', 'clone', '-q', X + '/repo', W], check=True)
os.makedirs(OUT + '/trace')
open(OUT + '/task', 'w').write(TASK); open(OUT + '/home', 'w').write(HOME)
env = dict(os.environ, CODEX_HOME=H, CODEX_ROLLOUT_TRACE_ROOT=OUT + '/trace')
p = subprocess.Popen([B3, '-c', 'suppress_unstable_features_warning=true', 'app-server'], stdin=subprocess.PIPE,
                     stdout=subprocess.PIPE, stderr=open(OUT + '/stderr.txt', 'w'), text=True, env=env, cwd=W)
q = queue.Queue(); log = open(OUT + '/rpc.jsonl', 'w')
def reader():
    for line in p.stdout:
        log.write(json.dumps({'t': time.time(), 'm': json.loads(line)}) + '\n'); log.flush(); q.put(json.loads(line))
    q.put(None)
threading.Thread(target=reader, daemon=True).start()
def send(o): p.stdin.write(json.dumps(o) + '\n'); p.stdin.flush()
def pump(until, want_id=None, want_method=None, want_thread=None):
    while time.time() < until:
        try: m = q.get(timeout=0.5)
        except queue.Empty: continue
        if m is None: return None
        if 'id' in m and 'method' in m: send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); continue
        if want_id is not None and m.get('id') == want_id: return m
        if want_method and m.get('method') == want_method and (want_thread is None or (m.get('params') or {}).get('threadId') == want_thread): return m
nid = [10]
def rpc(method, params, tmo=120):
    nid[0] += 1; send({'id': nid[0], 'method': method, 'params': params}); return pump(time.time() + tmo, nid[0])
send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-x-modebehaviour', 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
pump(time.time() + 60, 0); send({'method': 'initialized'})
tid = rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']
prompt = json.load(open(X + '/mode/tasks.json'))[TASK]
open(OUT + '/prompt.txt', 'w').write(prompt)
r = rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': prompt}]}); turn_id = r['result']['turn']['id']
t_start = time.time(); t_steer = None; print(LABEL, 'turn started', turn_id, flush=True)
done = None
if AT != 'none':
    done = pump(time.time() + float(AT), None, 'turn/completed', tid)
    if done is None:
        t_steer = time.time()
        s = rpc('turn/steer', {'threadId': tid, 'expectedTurnId': turn_id, 'input': [{'type': 'text', 'text': STEER}]})
        print(LABEL, 'steer sent at +%.1fs response %s' % (t_steer - t_start, json.dumps(s)[:160]), flush=True)
    else:
        print(LABEL, 'turn completed before steer', flush=True)
if done is None:
    done = pump(time.time() + 1500, None, 'turn/completed', tid)
t_done = time.time()
print(LABEL, 'turn completed', bool(done), 'at +%.1fs' % (t_done - t_start), flush=True)
json.dump({'t_start': t_start, 't_steer': t_steer, 't_done': t_done, 'thread': tid, 'completed': bool(done)}, open(OUT + '/times.json', 'w'))
open(OUT + '/secs', 'w').write('%.1f' % (t_done - t_start)); open(OUT + '/rc', 'w').write('0' if done else 'timeout')
p.stdin.close(); p.terminate()
try: p.wait(10)
except subprocess.TimeoutExpired: p.kill()
