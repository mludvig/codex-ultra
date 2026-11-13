# usage: python3 -I dr.py BIN LABEL [RUNTIME_JS] [K_RESULTS_BEFORE_SIGTERM] [GRACE_S] [RESUME_STEP:yes|no]
# P1: daemon restart in the middle of a blocked code-mode workflow cell (cxu-rt runtime, 4 children 20/40/120/120 s).
# Scratch MANAGED daemon (app-server --listen unix:// --managed-daemon) on its own CODEX_HOME; refuses to run
# unless the control socket resolves to sha256(<that home>/app-server-control/app-server-control.sock) and is not
# one of the user's daemon sockets. Emulates the updater: SIGTERM (drain), SIGKILL after GRACE_S.
import base64, glob, hashlib, json, os, queue, signal, socket, struct, subprocess, sys, threading, time
X = '/tmp/cxu-scratch-x-durability'
BIN, LABEL = sys.argv[1], sys.argv[2]
RT = sys.argv[3] if len(sys.argv) > 3 else X + '/proto/runtime.js'
K = int(sys.argv[4]) if len(sys.argv) > 4 else 2
GRACE = float(sys.argv[5]) if len(sys.argv) > 5 else 60
RESUME = (sys.argv[6] if len(sys.argv) > 6 else 'yes') == 'yes'
H = X + '/homes/' + LABEL; W = X + '/w/' + LABEL; OUT = X + '/runs/' + LABEL
subprocess.run(['rm', '-rf', H, W, OUT]); os.makedirs(W); os.makedirs(OUT + '/trace')
subprocess.run(['git', 'init', '-q', W]); open(W + '/README.md', 'w').write('durability probe workdir\n')
subprocess.run(['python3', '-I', X + '/bin/mkhome.py', H], check=True)
RV = H + '/app-server-control/app-server-control.sock'
EXP = '/tmp/codex-daemon-%d/' % os.getuid() + hashlib.sha256(RV.encode()).hexdigest()
USER = {'471d08f876700f44f2b57ce36628866b1ad309ac78b09abedf871e14ba1c1c68', '712bbf6be9621c9239f139a4399db3bd96d71b80139f06d7f0e3b7c86f0bca38'}
assert os.path.basename(EXP) not in USER
env = dict(os.environ, CODEX_HOME=H, CODEX_ROLLOUT_TRACE_ROOT=OUT + '/trace')
T0 = time.time()
LOG = open(OUT + '/events.log', 'w')
def ev(*a):
    s = '%7.1f ' % (time.time() - T0) + ' '.join(str(x) for x in a)
    print(s, flush=True); LOG.write(s + '\n'); LOG.flush()

import atexit
DAEMONS = []
atexit.register(lambda: [x.kill() for x in DAEMONS if x.poll() is None])
def start(tag):
    d = subprocess.Popen([BIN, '-c', 'suppress_unstable_features_warning=true', 'app-server', '--listen', 'unix://', '--managed-daemon'],
                         stdin=subprocess.DEVNULL, stdout=open(f'{OUT}/daemon{tag}.out', 'w'), stderr=subprocess.STDOUT, env=env, cwd=W,
                         start_new_session=True)
    DAEMONS.append(d)
    for _ in range(300):  # a SIGKILLed daemon leaves a stale socket file: wait until a connect succeeds
        if os.path.islink(RV) and os.readlink(RV) == EXP and os.path.exists(EXP):
            try:
                c = socket.socket(socket.AF_UNIX); c.connect(EXP); c.close(); break
            except OSError: pass
        time.sleep(0.2)
    tgt = os.readlink(RV)
    ev('daemon', tag, 'pid', d.pid, 'socket ->', tgt, 'expected', tgt == EXP)
    assert tgt == EXP, 'socket not keyed to scratch home; abort'
    return d

class Ws:
    def __init__(self, path, tag):
        self.s = socket.socket(socket.AF_UNIX); self.s.connect(path)
        k = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f'GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {k}\r\nSec-WebSocket-Version: 13\r\n\r\n'.encode())
        b = b''
        while b'\r\n\r\n' not in b: b += self.s.recv(4096)
        h, self.buf = b.split(b'\r\n\r\n', 1); assert b' 101 ' in h.split(b'\r\n')[0], h
        self.i = 100; self.q = queue.Queue(); self.lock = threading.Lock()
        self.log = open(f'{OUT}/rpc{tag}.jsonl', 'w')
        threading.Thread(target=self._reader, daemon=True).start()
    def _n(self, n):
        while len(self.buf) < n:
            c = self.s.recv(65536)
            if not c: raise EOFError
            self.buf += c
        o, self.buf = self.buf[:n], self.buf[n:]; return o
    def _reader(self):
        try:
            data = b''
            while True:
                b1, b2 = self._n(2); ln = b2 & 0x7F
                if ln == 126: ln = struct.unpack('>H', self._n(2))[0]
                elif ln == 127: ln = struct.unpack('>Q', self._n(8))[0]
                mk = self._n(4) if b2 & 0x80 else None; d = self._n(ln)
                if mk: d = bytes(x ^ mk[i % 4] for i, x in enumerate(d))
                op = b1 & 0x0F
                if op == 9: continue
                if op == 8: raise EOFError('close')
                data += d
                if b1 & 0x80:
                    m = json.loads(data); data = b''
                    self.log.write(json.dumps({'t': time.time(), 'm': m}) + '\n'); self.log.flush()
                    if 'id' in m and 'method' in m:  # server request (approval etc): decline
                        self.send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); ev('SERVER-REQUEST declined', m['method'])
                    self.q.put(m)
        except Exception as e:
            self.log.write(json.dumps({'t': time.time(), 'eof': str(e)}) + '\n'); self.log.flush(); self.q.put(None)
    def send(self, o):
        p = json.dumps(o).encode(); mk = os.urandom(4); n = len(p)
        hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536 else bytes([0x80 | 127]) + struct.pack('>Q', n)))
        with self.lock: self.s.sendall(hdr + mk + bytes(x ^ mk[i % 4] for i, x in enumerate(p)))
    def pump(self, until, want_id=None, pred=None):
        while time.time() < until:
            try: m = self.q.get(timeout=0.5)
            except queue.Empty:
                if pred and pred(None): return 'pred'
                continue
            if m is None: return None
            if want_id is not None and m.get('id') == want_id: return m
            if pred and pred(m): return m
        return 'timeout'
    def rpc(self, method, params, tmo=120):
        self.i += 1; self.send({'id': self.i, 'method': method, 'params': params}); return self.pump(time.time() + tmo, self.i)
    def init(self):
        self.rpc('initialize', {'clientInfo': {'name': 'cxu-x-durability', 'version': '0'}, 'capabilities': {'experimentalApi': True}})
        self.send({'method': 'initialized', 'params': {}})

def journals():
    out = {}
    for j in sorted(glob.glob(W + '/.cxu/runs/*/journal.jsonl')):
        rid = j.split('/')[-2]; c = {'started': 0, 'result': 0, 'failed': 0, 'launched': 0}
        for line in open(j):
            try: e = json.loads(line)
            except Exception: continue
            c[e.get('type')] = c.get(e.get('type'), 0) + 1
        out[rid] = c
    return out

def psnap(tag):
    r = subprocess.run(['ps', '-eo', 'pid,ppid,pgid,etimes,args'], capture_output=True, text=True).stdout
    keep = [l for l in r.splitlines() if 'TOKEN-' in l and 'ps -eo' not in l]
    open(f'{OUT}/ps_{tag}.txt', 'w').write('\n'.join(keep) + '\n'); ev('ps', tag, 'TOKEN-procs', len(keep))
    return keep

CELL = open(X + '/mode/cell_probe.js').read().replace('@RUNTIME@', RT)
PROMPT = ('Run this codex-ultra workflow exactly as written, as ONE exec cell (do not change it), then report its result in one short paragraph.\n\n```js\n' + CELL + '\n```')
is_turn_done = lambda tid: (lambda m: m is not None and m.get('method') == 'turn/completed' and (m.get('params') or {}).get('threadId') == tid)

# ---------------- phase A: run the workflow, then emulate an update restart ----------------
d = start('1')
ws = Ws(RV, 'A'); ws.init()
r = ws.rpc('thread/start', {'cwd': W, 'sandbox': 'workspace-write', 'config': {'bypass_hook_trust': True}})
tid = r['result']['thread']['id']; ev('root thread', tid)
r = ws.rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': PROMPT}]})
turnA = r['result']['turn']['id']; ev('turn A', turnA)
def enough(m):
    js = journals(); return any(c['result'] >= K for c in js.values())
res = ws.pump(time.time() + 600, None, lambda m: enough(m) or is_turn_done(tid)(m))
ev('phase A trigger', 'turn-completed-early' if isinstance(res, dict) else res, json.dumps(journals()))
psnap('before_sigterm')
t_term = time.time(); os.kill(d.pid, signal.SIGTERM); ev('SIGTERM daemon 1')
killed = False
while d.poll() is None:
    if time.time() - t_term > GRACE:
        os.kill(d.pid, signal.SIGKILL); killed = True; ev('SIGKILL daemon 1 (grace expired)'); break
    time.sleep(0.5)
d.wait(30); ev('daemon 1 exited rc', d.returncode, 'after %.1fs' % (time.time() - t_term), 'killed', killed, json.dumps(journals()))
rf = H + '/app-server-daemon/loaded-threads.json'
if os.path.exists(rf): subprocess.run(['cp', rf, OUT + '/loaded-threads.json']); ev('snapshot', open(rf).read()[:600])
else: ev('no snapshot file')
psnap('after_exit'); time.sleep(5); psnap('after_exit_5s')

# ---------------- phase B: restart, observe recovery ----------------
d = start('2')
ws2 = Ws(RV, 'B'); ws2.init()
ev('loaded/list', json.dumps(ws2.rpc('thread/loaded/list', {})))
time.sleep(3)
ev('loaded/list +3s', json.dumps(ws2.rpc('thread/loaded/list', {})))
rd = ws2.rpc('thread/read', {'threadId': tid}); ev('thread/read status', json.dumps((rd.get('result') or {}).get('thread', {}).get('status')) if isinstance(rd, dict) else rd)
rr = ws2.rpc('thread/resume', {'threadId': tid}); ev('thread/resume', json.dumps(rr)[:300])
res = ws2.pump(time.time() + 900, None, is_turn_done(tid))
ev('recovery turn completed', isinstance(res, dict), json.dumps(journals()))
psnap('after_recovery')
time.sleep(10)
ev('loaded/list end-B', json.dumps(ws2.rpc('thread/loaded/list', {})))

# ---------------- phase C: explicit resume with the first runId ----------------
if RESUME:
    rid0 = sorted(glob.glob(W + '/.cxu/runs/*/journal.jsonl'), key=os.path.getmtime)[0].split('/')[-2]
    # the first run = the one whose journal has the earliest 'launched' line
    firsts = []
    for j in glob.glob(W + '/.cxu/runs/*/journal.jsonl'):
        l0 = open(j).readline(); firsts.append((os.path.getctime(j), j.split('/')[-2]))
    rid0 = sorted(firsts)[0][1]
    cellR = CELL.replace("name: 'durability-probe',", "name: 'durability-probe', runId: '" + rid0 + "',")
    assert cellR != CELL
    PR = ('Resume the interrupted durability-probe workflow: run this exec cell exactly as written (it resumes run ' + rid0 + ' from its journal), then report its result in one short paragraph.\n\n```js\n' + cellR + '\n```')
    r = ws2.rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': PR}]}); ev('turn C', json.dumps(r)[:200])
    res = ws2.pump(time.time() + 900, None, is_turn_done(tid))
    ev('turn C completed', isinstance(res, dict), json.dumps(journals()))
    rj = W + '/.cxu/runs/' + rid0 + '/result.json'
    if os.path.exists(rj): ev('resumed result', open(rj).read()[:1500])

os.kill(d.pid, signal.SIGTERM)
try: d.wait(90)
except Exception: os.kill(d.pid, signal.SIGKILL); d.wait(10)
ev('daemon 2 exited', d.returncode); psnap('end')
json.dump({'tid': tid, 'H': H, 'W': W}, open(OUT + '/meta.json', 'w'))
