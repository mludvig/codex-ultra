# usage: python3 -I p4.py LABEL [KILL=SIGKILL|SIGTERM]
# P4: separately-run codex-code-mode-host (gRPC on 127.0.0.1:<free port>) + scratch stdio app-server --code-mode-host http://...
# A pragma-less cell heartbeats (tools.exec_command append to a file) every 2 s for 80 s. At +25 s the app-server is killed.
# Observe: host survives? host thread count / RSS before, during, after; heartbeat file; app-server 2 on the same host:
# thread/resume of the old thread + a new turn running a fresh cell (host still serves new sessions?).
import json, subprocess, sys, time, os, threading, queue, socket, signal
X = '/tmp/cxu-scratch-x-durability'; LABEL = sys.argv[1]; KS = getattr(signal, sys.argv[2] if len(sys.argv) > 2 else 'SIGKILL')
BD = os.path.expanduser('~/.codex/packages/app-server-daemon/releases/0.168.0-x86_64-unknown-linux-musl/bin')
H = X + '/homes/p4'; W = X + '/w/' + LABEL; OUT = X + '/runs/' + LABEL; HB = OUT + '/hb.txt'
subprocess.run(['rm', '-rf', W, OUT]); os.makedirs(W); os.makedirs(OUT); subprocess.run(['git', 'init', '-q', W])
if not os.path.exists(H):
    subprocess.run(['python3', '-I', X + '/bin/mkhome.py', H], check=True); open(H + '/hooks.json', 'w').write('{"hooks":{}}\n')
s = socket.socket(); s.bind(('127.0.0.1', 0)); PORT = s.getsockname()[1]; s.close()
env = dict(os.environ, CODEX_HOME=H, RUST_LOG='info', NO_PROXY='127.0.0.1,localhost', no_proxy='127.0.0.1,localhost')  # http_proxy is set in this shell; gRPC to the host must bypass it
T0 = time.time(); LOG = open(OUT + '/events.log', 'w')
def ev(*a):
    m = '%6.1f ' % (time.time() - T0) + ' '.join(str(x) for x in a); print(m, flush=True); LOG.write(m + '\n'); LOG.flush()
def pst(pid):
    try:
        st = dict(l.split(':', 1) for l in open(f'/proc/{pid}/status') if ':' in l); f = open(f'/proc/{pid}/stat').read().rsplit(')', 1)[1].split()
        return {'Threads': st['Threads'].strip(), 'VmRSS': st['VmRSS'].strip(), 'cpu_ticks': int(f[11]) + int(f[12])}
    except Exception as e: return 'GONE ' + str(e)[:40]
host = subprocess.Popen([BD + '/codex-code-mode-host', '--listen', f'grpc://127.0.0.1:{PORT}'], stdin=subprocess.DEVNULL,
                        stdout=open(OUT + '/host.out', 'w'), stderr=subprocess.STDOUT, env=env, start_new_session=True)
time.sleep(1.5); ev('host pid', host.pid, 'port', PORT, 'alive', host.poll() is None, pst(host.pid))
class AS:
    def __init__(self, tag):
        self.p = subprocess.Popen([BD + '/codex', '-c', 'suppress_unstable_features_warning=true', '-c', 'features.code_mode_host=true', 'app-server',
                                   '--code-mode-host', f'http://127.0.0.1:{PORT}'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=open(f'{OUT}/as{tag}.err', 'w'), text=True, env=env, cwd=W, start_new_session=True)
        self.q = queue.Queue(); self.log = open(f'{OUT}/rpc{tag}.jsonl', 'w'); self.n = 10
        threading.Thread(target=self.rd, daemon=True).start()
        self.send({'id': 0, 'method': 'initialize', 'params': {'clientInfo': {'name': 'cxu-x-durability', 'version': '0'}, 'capabilities': {'experimentalApi': True}}})
        ev('as', tag, 'init', json.dumps(self.pump(time.time() + 60, 0))[:120]); self.send({'method': 'initialized'})
    def rd(self):
        for line in self.p.stdout:
            self.log.write(json.dumps({'t': time.time(), 'm': json.loads(line)}) + '\n'); self.log.flush(); self.q.put(json.loads(line))
        self.q.put(None)
    def send(self, o): self.p.stdin.write(json.dumps(o) + '\n'); self.p.stdin.flush()
    def pump(self, until, want_id=None, want_method=None, tid=None):
        while time.time() < until:
            try: m = self.q.get(timeout=0.5)
            except queue.Empty: continue
            if m is None: return None
            if 'id' in m and 'method' in m: self.send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); continue
            if want_id is not None and m.get('id') == want_id: return m
            if want_method and m.get('method') == want_method and (tid is None or (m.get('params') or {}).get('threadId') == tid): return m
        return 'timeout'
    def rpc(self, method, params, tmo=120):
        self.n += 1; self.send({'id': self.n, 'method': method, 'params': params}); return self.pump(time.time() + tmo, self.n)
def children(pid): return subprocess.run(['ps', '--ppid', str(pid), '-o', 'pid,args'], capture_output=True, text=True).stdout.strip().splitlines()[1:]
a = AS('1'); ev('app-server 1 children', children(a.p.pid))
tid = a.rpc('thread/start', {'cwd': W, 'sandbox': 'danger-full-access', 'config': {'bypass_hook_trust': True}})['result']['thread']['id']; ev('thread', tid)
MODE = sys.argv[3] if len(sys.argv) > 3 else 'hb'
P = ('tooling test, no workflow, no sub-agents: use exactly one exec cell, with no pragma line, containing exactly:\n```js\n'
     f"for (let i = 0; i < 40; i++) {{ await tools.exec_command({{cmd: 'echo hb-' + i + ' $(date +%s) >> {HB}'}}); await new Promise(r => setTimeout(r, 2000)); }}\ntext('p4-cell-done');\n```\nThen tell me what it printed.")
if MODE == 'cpu':  # pure-JS CPU burn inside the host isolate: host cpu_ticks keep rising iff the cell keeps running
    P = ('tooling test, no workflow, no sub-agents: use exactly one exec cell, with no pragma line, containing exactly:\n```js\n'
         "for (let i = 0; i < 70; i++) { const e = Date.now() + 1000; while (Date.now() < e) {} await new Promise(r => setTimeout(r, 5)); }\ntext('p4-cpu-done');\n```\nThen tell me what it printed.")
r = a.rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': P}]}); ev('turn', json.dumps(r)[:100])
for k in range(25):
    time.sleep(1)
    if k in (5, 15, 24): ev('host', pst(host.pid), 'hb lines', len(open(HB).readlines()) if os.path.exists(HB) else 0, 'as1 children', len(children(a.p.pid)))
os.killpg(a.p.pid, KS); a.p.wait(10); ev('app-server 1 killed', KS, 'rc', a.p.returncode, 'host alive', host.poll() is None)
n0 = len(open(HB).readlines()) if os.path.exists(HB) else 0
for d in (1, 5, 15): time.sleep(d if d == 1 else d - (1 if d == 5 else 5)); ev('+%ds host' % d, pst(host.pid), 'hb lines', len(open(HB).readlines()) if os.path.exists(HB) else 0)
b = AS('2'); ev('app-server 2 children', children(b.p.pid))
rr = b.rpc('thread/resume', {'threadId': tid}); ev('resume', json.dumps(rr)[:200])
done = b.pump(time.time() + 20, None, 'turn/completed', tid); ev('old-thread turn/completed within 20s', json.dumps(done)[:200] if isinstance(done, dict) else done)
ev('hb lines after resume+20s', len(open(HB).readlines()) if os.path.exists(HB) else 0, '(at kill', n0, ')')
r = b.rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': 'tooling test: use exactly one exec cell containing exactly `text("p4-second-session-ok")` and tell me what it printed.'}]})
done = b.pump(time.time() + 120, None, 'turn/completed', tid); ev('second turn completed', isinstance(done, dict), 'host', pst(host.pid))
fin = [json.loads(l)['m']['params']['item'].get('text', '') for l in open(OUT + '/rpc2.jsonl') if json.loads(l)['m'].get('method') == 'item/completed' and json.loads(l)['m']['params']['item'].get('type') == 'agentMessage']
ev('as2 final messages', [f[:160] for f in fin])
b.p.stdin.close(); b.p.terminate(); b.p.wait(10); host.terminate(); host.wait(10); ev('host exited', host.returncode)
