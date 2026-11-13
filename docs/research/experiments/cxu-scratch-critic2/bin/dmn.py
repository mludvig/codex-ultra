# usage: python3 -I dmn.py BIN
# E-E: same question as live.py, but against a scratch MANAGED-STYLE daemon (`app-server --listen unix://
# --managed-daemon`) reached over its WebSocket-over-UDS control socket, then a daemon restart.
# Refuses to run unless the socket resolves to the hash computed for THIS scratch home.
import base64, json, os, socket, struct, subprocess, sys, time, hashlib, signal
C = '/tmp/cxu-scratch-critic2'; H = C + '/homes/dmn'; W = C + '/w/dmn_P2'; BIN = sys.argv[1]
OUT = C + '/runs/dmn' + (sys.argv[2] if len(sys.argv) > 2 else ''); os.makedirs(OUT + '/trace', exist_ok=True)
RV = H + '/app-server-control/app-server-control.sock'
EXP = '/tmp/codex-daemon-%d/' % os.getuid() + hashlib.sha256(RV.encode()).hexdigest()
USER = {'471d08f876700f44f2b57ce36628866b1ad309ac78b09abedf871e14ba1c1c68', '712bbf6be9621c9239f139a4399db3bd96d71b80139f06d7f0e3b7c86f0bca38'}
assert os.path.basename(EXP) not in USER
env = dict(os.environ, CODEX_HOME=H, CODEX_ROLLOUT_TRACE_ROOT=OUT + '/trace')

def start(tag):
    d = subprocess.Popen([BIN, '-c', 'suppress_unstable_features_warning=true', 'app-server', '--listen', 'unix://', '--managed-daemon'],
                         stdin=subprocess.DEVNULL, stdout=open(f'{OUT}/daemon{tag}.out', 'w'), stderr=subprocess.STDOUT, env=env, cwd=W,
                         start_new_session=True)
    for _ in range(100):
        if os.path.islink(RV) and os.path.exists(os.readlink(RV)): break
        time.sleep(0.2)
    tgt = os.readlink(RV); print('daemon', tag, 'pid', d.pid, 'socket ->', tgt, 'expected', tgt == EXP, flush=True)
    assert tgt == EXP, 'socket not keyed to scratch home; abort'
    return d

class Ws:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX); self.s.connect(path)
        k = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f'GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {k}\r\nSec-WebSocket-Version: 13\r\n\r\n'.encode())
        b = b''
        while b'\r\n\r\n' not in b: b += self.s.recv(4096)
        h, self.buf = b.split(b'\r\n\r\n', 1); assert b' 101 ' in h.split(b'\r\n')[0], h
        self.i = 100
    def _n(self, n):
        while len(self.buf) < n:
            c = self.s.recv(65536)
            if not c: raise EOFError
            self.buf += c
        o, self.buf = self.buf[:n], self.buf[n:]; return o
    def send(self, o):
        p = json.dumps(o).encode(); mk = os.urandom(4); n = len(p)
        hdr = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536 else bytes([0x80 | 127]) + struct.pack('>Q', n)))
        self.s.sendall(hdr + mk + bytes(x ^ mk[i % 4] for i, x in enumerate(p)))
    def recv(self, tmo):
        self.s.settimeout(tmo); data = b''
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
            if b1 & 0x80: return json.loads(data)
    def pump(self, until, want_id=None, want_method=None):
        while time.time() < until:
            try: m = self.recv(max(0.1, until - time.time()))
            except socket.timeout: return None
            if 'id' in m and 'method' in m: self.send({'id': m['id'], 'error': {'code': -32000, 'message': 'declined'}}); continue
            if want_id is not None and m.get('id') == want_id: return m
            if want_method and m.get('method') == want_method: return m
    def rpc(self, method, params, tmo=120):
        self.i += 1; self.send({'id': self.i, 'method': method, 'params': params}); return self.pump(time.time() + tmo, self.i)
    def init(self):
        self.rpc('initialize', {'clientInfo': {'name': 'cxu-critic2', 'version': '0'}, 'capabilities': {'experimentalApi': True}})
        self.send({'method': 'initialized', 'params': {}})
    def thread_turn(self, label):
        tid = self.rpc('thread/start', {'cwd': W, 'config': {'bypass_hook_trust': True}})['result']['thread']['id']
        hl = self.rpc('hooks/list', {'threadId': tid})
        open(f'{OUT}/hooks_list_{label}.json', 'w').write(json.dumps(hl))
        r = self.rpc('turn/start', {'threadId': tid, 'input': [{'type': 'text', 'text': f'Reply with exactly: OK-{label}'}]})
        done = self.pump(time.time() + 300, None, 'turn/completed')
        print('thread', label, tid, 'turn ok', bool(r and 'result' in r), 'completed', bool(done), flush=True)

d = start('1')
try:
    ws = Ws(RV); ws.init(); ws.thread_turn('A')
    cfg = open(H + '/config.toml').read()
    open(H + '/config.toml', 'w').write(f'model_catalog_json = "{C}/catalogs/cm.json"\n' + cfg + '\n[features.code_mode]\ndefault_exec_yield_time_ms = 1800000\n')
    hj = open(H + '/hooks.json').read().replace('CXU_MODE= ', f'CXU_MODE={C}/mode/mode_hn.md ')
    open(H + '/hooks.json', 'w').write(hj)
    print('edited config.toml + hooks.json', flush=True)
    ws.thread_turn('B'); ws.s.close()
finally:
    os.kill(d.pid, signal.SIGTERM); d.wait(90); print('daemon 1 exited', d.returncode, flush=True)
d = start('2')
try:
    ws = Ws(RV); ws.init(); ws.thread_turn('C'); ws.s.close()
finally:
    os.kill(d.pid, signal.SIGTERM); d.wait(90); print('daemon 2 exited', d.returncode, flush=True)
