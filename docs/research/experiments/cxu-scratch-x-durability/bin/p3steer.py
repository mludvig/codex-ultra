# usage: python3 -I p3steer.py BIN LABEL on|off [STEER_AT_S=30]
# P3 re-check on 0.168.0 (adapted from critic2 steer.py/steer_an.py): stdio app-server on scratch home homes/p3st
# (features.code_mode enabled, default_exec_yield_time_ms=1800000). One pragma-less 90 s cell; turn/steer at +STEER_AT.
# 'on' = default instant_interrupt; 'off' = thread config features.instant_interrupt=false. Analysis from rollout trace.
import json, subprocess, sys, time, os, threading, queue, glob
X = '/tmp/cxu-scratch-x-durability'; H = X + '/homes/p3st'
BIN, LABEL, II = sys.argv[1], sys.argv[2], sys.argv[3]; AT = float(sys.argv[4]) if len(sys.argv) > 4 else 30
W = X + '/w/' + LABEL; OUT = X + '/runs/' + LABEL
subprocess.run(['rm', '-rf', W, OUT]); os.makedirs(W); os.makedirs(OUT + '/trace'); subprocess.run(['git', 'init', '-q', W])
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
send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-x-durability', 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
pump(time.time() + 60, 0); send({'method': 'initialized'})
cfg = {'bypass_hook_trust': True}
if II == 'off': cfg['features.instant_interrupt'] = False
tid = rpc('thread/start', {'cwd': W, 'config': cfg})['result']['thread']['id']
prompt = ('Without starting any workflow or sub-agents: use exactly one exec cell, with no pragma line, that does '
          '`await new Promise(r => setTimeout(r, 90000))` and then runs `echo steer-cell-done` through tools.exec_command. '
          'Then tell me what it printed.')
r = rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': prompt}]}); turn_id = r['result']['turn']['id']
t_start = time.time(); print('turn started', turn_id, flush=True)
pump(time.time() + AT)
t_steer = time.time()
s = rpc('turn/steer', {'threadId': tid, 'expectedTurnId': turn_id, 'input': [{'type': 'text', 'text': 'Steer: also include the word BANANA in your final answer.'}]})
print('steer sent at +%.1fs response %s' % (t_steer - t_start, json.dumps(s)[:160]), flush=True)
done = pump(time.time() + 400, None, 'turn/completed', tid)
t_done = time.time(); print('turn completed', bool(done), 'at +%.1fs' % (t_done - t_start), flush=True)
p.stdin.close(); p.terminate(); p.wait(10)
# ---- analysis (root thread only) ----
T = max(glob.glob(OUT + '/trace/trace-*'), key=lambda d: os.path.getsize(d + '/trace.jsonl'))
path, st, out, reqs, calls, dflt = {}, {}, [], [], [], []
import re
for l in open(T + '/trace.jsonl'):
    e = json.loads(l); pl = e['payload']; t = pl.get('type'); w = e['wall_time_unix_ms'] / 1000
    if t == 'thread_started': path[pl['thread_id']] = pl.get('agent_path')
    if path.get(e.get('thread_id')) != '/root' and t != 'inference_completed': continue
    if t == 'code_cell_started': out.append(('cell_started', round(w - t_start, 1)))
    if t in ('code_cell_initial_response', 'code_cell_ended'): out.append((t, pl.get('status'), round(w - t_start, 1)))
    if t == 'inference_started':
        st[pl['inference_call_id']] = pl; reqs.append(round(w - t_start, 1))
        req = json.load(open(T + '/' + pl['request_payload']['path']))
        for tl in req.get('tools', []):
            m = re.search(r'Defaults to (\d+) ms', json.dumps(tl))
            if tl.get('name') == 'exec' and m: dflt.append(int(m.group(1)))
    if t == 'inference_completed' and pl['inference_call_id'] in st:
        rr = json.load(open(T + '/' + pl['response_payload']['path']))
        for it in rr.get('output_items') or []:
            if it.get('type') in ('custom_tool_call', 'function_call'): calls.append((it.get('name'), round(w - t_start, 1)))
final = ''
for l in open(OUT + '/rpc.jsonl'):
    m = json.loads(l)['m']
    if m.get('method') == 'item/completed' and m['params'].get('threadId') == tid and m['params']['item'].get('type') == 'agentMessage': final = m['params']['item']['text']
S = {'run': LABEL, 'arm': II, 'steer_at': round(t_steer - t_start, 1), 'steer_resp_ok': bool(s and 'result' in s), 'done_at': round(t_done - t_start, 1),
     'exec_default_ms': sorted(set(dflt)), 'cells': out, 'root_reqs_at': reqs, 'root_calls': calls, 'BANANA': 'BANANA' in final,
     'cell_done_text': 'steer-cell-done' in final, 'final': final[:200]}
json.dump(S, open(OUT + '/summary.json', 'w')); print(json.dumps(S), flush=True)
