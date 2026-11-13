"""Minimal WebSocket client over a Unix domain socket speaking codex app-server JSON-RPC. Scratch helper."""
import socket, os, base64, struct, json, threading, queue, itertools, time

class WSRPC:
    def __init__(self, path, log=None):
        if path.startswith("tcp:"):
            host, port = path[4:].rsplit(":", 1)
            self.s = socket.create_connection((host, int(port)))
        else:
            self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.s.connect(path)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.s.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.s.recv(4096)
            if not chunk: raise RuntimeError("closed during handshake: %r" % buf)
            buf += chunk
        head, self.rest = buf.split(b"\r\n\r\n", 1)
        self.handshake = head.decode(errors="replace")
        if " 101 " not in self.handshake.splitlines()[0]:
            raise RuntimeError("handshake failed: " + self.handshake)
        self.ids = itertools.count(1); self.pending = {}; self.notes = queue.Queue(); self.handlers = {}
        self.log = open(log, "w") if log else None; self.t0 = time.time(); self.wlock = threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def _recvn(self, n):
        while len(self.rest) < n:
            c = self.s.recv(65536)
            if not c: raise EOFError
            self.rest += c
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def _send_frame(self, op, payload):
        mask = os.urandom(4)
        n = len(payload)
        hdr = bytes([0x80 | op])
        if n < 126: hdr += bytes([0x80 | n])
        elif n < 65536: hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else: hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self.wlock: self.s.sendall(hdr + mask + masked)

    def _reader(self):
        frag = b""
        try:
            while True:
                b1, b2 = self._recvn(2)
                op = b1 & 0x0F; fin = b1 & 0x80; n = b2 & 0x7F
                if n == 126: n = struct.unpack(">H", self._recvn(2))[0]
                elif n == 127: n = struct.unpack(">Q", self._recvn(8))[0]
                if b2 & 0x80: mk = self._recvn(4)
                data = self._recvn(n)
                if op == 9: self._send_frame(10, data); continue
                if op == 8: break
                if op in (1, 2, 0):
                    frag += data
                    if not fin: continue
                    line, frag = frag.decode(), b""
                    self._dispatch(line)
        except EOFError:
            pass
        self.notes.put({"method": "__eof__"})

    def _w(self, obj):
        line = json.dumps(obj)
        if self.log: self.log.write(f"{time.time()-self.t0:7.2f} >> {line}\n"); self.log.flush()
        self._send_frame(1, line.encode())

    def _dispatch(self, line):
        if self.log: self.log.write(f"{time.time()-self.t0:7.2f} << {line}\n"); self.log.flush()
        msg = json.loads(line)
        if "id" in msg and "method" in msg:
            fn = self.handlers.get(msg["method"])
            if fn is None: self._w({"id": msg["id"], "error": {"code": -32601, "message": "unhandled by test client"}})
            else: self._w({"id": msg["id"], "result": fn(msg["params"])})
            self.notes.put({"method": "__server_request__", "params": msg})
        elif "id" in msg:
            q = self.pending.pop(msg["id"], None)
            if q: q.put(msg)
        else:
            self.notes.put(msg)

    def req(self, method, params, timeout=120):
        i = next(self.ids); q = queue.Queue(); self.pending[i] = q
        self._w({"id": i, "method": method, "params": params})
        r = q.get(timeout=timeout)
        if "error" in r: raise RuntimeError(f"{method}: {r['error']}")
        return r["result"]

    def notify(self, method, params=None):
        o = {"method": method}
        if params is not None: o["params"] = params
        self._w(o)

    def init(self, name="cxu-ext", experimental=True):
        r = self.req("initialize", {"clientInfo": {"name": name, "version": "0.0.1"}, "capabilities": {"experimentalApi": experimental}})
        self.notify("initialized"); return r

    def wait_for(self, pred, timeout=240, collect=None):
        end = time.time() + timeout
        while True:
            m = self.notes.get(timeout=max(0.1, end - time.time()))
            if collect is not None: collect.append(m)
            if pred(m): return m
